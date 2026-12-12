"""Summarize every usable FHWA HPMS year (2011-2025) by road group, and write map layers.
Also writes the TDM segments (run C99) in the same road groups, for the side-by-side map.

Reads data/hpms_history/HPMS_UT_<year>.gpkg (scripts/fetch_hpms_history.py) and the model
super-districts, which define the region. Roads are grouped by HPMS's f_system code, then
GROUP_OVERRIDES moves a few corridors by hand (f_system itself is left as published):
  Freeway/Expressway    f_system 1, 2
  Arterial/Collector    f_system 3, 4, 5, 6
  Local                 f_system 7

Counting rules, the same for every year:
  - A section belongs to the super-district holding its centroid.
  - Centerline miles and VMT use the inventory-direction mainline only. The opposite
    direction (route ids ending N / NM, or facility_type 6) carries no AADT of its own: the
    mainline AADT is already two-way.
  - Every ramp counts as Freeway/Expressway, whatever road it belongs to. Ramp VMT is inside
    "Total VMT" and also listed alone in "Ramp VMT"; ramp length is in "Ramp Miles", never in
    "Centerline Miles". Ramp coverage varies: none in 2011-2012, about half in 2017, and
    about 100 fewer miles before 2019 than after.
  - Each milepost counts once. 2011 and 2019 repeat every section, and 2020 repeats much of
    the network at several segmentations (with matching AADT).
  - 2015 is skipped: that release holds only about a tenth of the region's network.
  - A section's VMT is split by vehicle type only if it reports single-unit or combination
    AADT. Otherwise its VMT goes to "Not Split VMT" rather than being called PC/LT.

Run manually:
    python scripts/build_hpms_history.py

Writes
  data_processed/HPMS_History_by_SuperDistrict_FunctionalClass.csv
  data_processed/TDM_C99_by_SuperDistrict_RoadGroup.csv
  data_processed/hpms_map/roads_<year>.json   f_system 1-6 and ramps, one entry per route, class and group
  data_processed/hpms_map/tdm_segments.json   TDM segments
  data_processed/hpms_map/local_<year>.json   f_system 7
Map lines are Google-encoded polylines (5 decimals), simplified to about 10 m.
"""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely
from pyproj import Transformer

CRS_UTM = 26912
TO_LONLAT = Transformer.from_crs(CRS_UTM, 4326, always_xy=True)
YEARS = [2011, 2012, 2013, 2014, 2016, 2017, 2018, 2019, 2020, 2022, 2023, 2024, 2025]
DSUP_GEOJSON = "data/WFv1000_TAZ__DSUP.geojson"
OUT_CSV = "data_processed/HPMS_History_by_SuperDistrict_FunctionalClass.csv"
OUT_MAP = Path("data_processed/hpms_map")
TDM_SUMMARY = "data/Summary_SEGID_C99.csv"  # base year 2023; index.qmd uses the same run
TDM_SHAPES = "data/seg_shp/WFv1000_Segments.shp"
OUT_TDM_CSV = "data_processed/TDM_C99_by_SuperDistrict_RoadGroup.csv"
TDM_GROUPS = {"Freeway": "Freeway/Expressway", "Expressway": "Freeway/Expressway", "Principal Arterial": "Arterial/Collector",
              "Minor Arterial": "Arterial/Collector", "Collector": "Arterial/Collector", "Local": "Local"}
GROUPS = {1: "Freeway/Expressway", 2: "Freeway/Expressway", 3: "Arterial/Collector", 4: "Arterial/Collector",
          5: "Arterial/Collector", 6: "Arterial/Collector", 7: "Local"}


# Manual adjustments: (route, begin MP, end MP, road group), applied to every year so a
# corridor never switches groups mid-trend. A section moves if its midpoint is in the range.
# To move another road, add a line here and re-run this script; the page reads the result.
GROUP_OVERRIDES = [
    ("0089", 0.00, 318.00, "Freeway/Expressway"),    # US-89 south of US-6 (Thistle) to the model edge; HPMS has no US-89 from about MP 313.6 to 323.8, where it shares US-6; f_system 3
    ("0089", 395.50, 406.61, "Freeway/Expressway"),  # US-89, Farmington (Legacy/I-15) to I-84; HPMS f_system 3
    ("0177", 0.00, 99.00, "Freeway/Expressway"),     # West Davis Corridor, all of it (opened 2024); HPMS f_system 3
    ("0085", 0.00, 99.00, "Freeway/Expressway"),     # Mountain View Corridor, all of it as it opened; HPMS f_system 3 (4 in 2011)
    ("0194", 0.00, 99.00, "Freeway/Expressway"),     # 2100 North, Lehi: its own route from 2018, part of 0085 (MP 0-2.98) before that; HPMS f_system 3
    ("0154", 0.00, 99.00, "Freeway/Expressway"),     # Bangerter Highway, all of it; HPMS f_system 3 (4 or 5 south of MP 0.45 in some years)
    ("0201", 0.00, 16.76, "Freeway/Expressway"),     # SR-201 from I-80 to I-15, without the last 1.5 mi (2100 South, a street); f_system 3 west of about MP 8.7
    ("0006", 173.40, 299.00, "Freeway/Expressway"),  # US-6, I-15 in Spanish Fork east through the canyon; HPMS f_system 3
    ("0145", 0.00, 99.00, "Freeway/Expressway"),     # Pioneer Crossing, SR-73 to I-15; HPMS f_system 3 (4 in 2011)
    ("0189", 3.96, 99.00, "Freeway/Expressway"),     # US-189, north Provo (where the TDM's Expressway starts) up Provo Canyon; HPMS f_system 3
    ("0067", 0.00, 99.00, "Freeway/Expressway"),     # Legacy Parkway: already f_system 2 except in 2011 (part), 2012 and 2013, when HPMS had it as 3
]


def road_group(g):
    group = g["f_system"].map(GROUPS).fillna("Unclassified")
    route = g["routeid"].str.extract(r"^(\d{4})PM?$")[0]
    mid = (g["beginpoint"] + g["endpoint"]) / 2
    for rt, lo, hi, name in GROUP_OVERRIDES:
        group[(route == rt) & mid.between(lo, hi)] = name
    group[g["ramp"]] = "Freeway/Expressway"
    return group


def drop_stray_start(line):
    """2019 lines begin with a stray copy of their end point, so they double back; drop it."""
    xy = shapely.get_coordinates(line)
    return shapely.linestrings(xy[1:]) if len(xy) > 2 and (xy[0] == xy[-1]).all() else line


def load(year, dsup):
    g = pyogrio.read_dataframe(f"data/hpms_history/HPMS_UT_{year}.gpkg").to_crs(CRS_UTM)
    g = g[g.geometry.notna() & (g["endpoint"] > g["beginpoint"])]
    g = g.drop_duplicates(["routeid", "beginpoint", "endpoint"]).reset_index(drop=True)
    if year == 2019:
        g["geometry"] = [drop_stray_start(x) for x in g.geometry]
    pts = g[["geometry"]].set_geometry(g.geometry.centroid)
    hit = gpd.sjoin(pts, dsup[["DSUP_NAME", "geometry"]], predicate="within")
    hit = hit[~hit.index.duplicated()]
    g = g.loc[hit.index].assign(DSUP_NAME=hit["DSUP_NAME"])

    rid = g["routeid"]
    g["ramp"] = rid.str.match(r"^\d{4}[PN][RC]") | g["facility_type"].eq(4)
    g["opposite"] = (rid.str.match(r"^\d{4}NM?$") | g["facility_type"].eq(6)) & ~g["ramp"]
    g["f_system"] = g["f_system"].fillna(0).astype(int)
    g["Road Group"] = road_group(g)

    # Length not already covered by an earlier section of the same route. Sections with
    # AADT go first at each milepost so a blank copy never hides a counted one.
    g["blank"] = ~g["aadt"].gt(0)
    g = g.sort_values(["routeid", "beginpoint", "blank", "endpoint"])
    reached = g.groupby("routeid")["endpoint"].cummax().groupby(g["routeid"]).shift()
    g["mi"] = (g["endpoint"] - np.fmax(g["beginpoint"], reached)).clip(lower=0)
    return g[g["mi"] > 1e-6].copy()


def summarize(g, year):
    g = g[~g["opposite"]].copy()
    g["aadt"] = g["aadt"].fillna(0)
    su, cu = g["aadt_single_unit"].fillna(0), g["aadt_combination"].fillna(0)
    split = (su + cu) > 0
    main = ~g["ramp"]
    vmt = g["aadt"] * g["mi"]
    g["Centerline Miles"] = g["mi"].where(main, 0)
    g["Miles with AADT"] = g["mi"].where(main & (g["aadt"] > 0), 0)
    g["Ramp Miles"] = g["mi"].where(~main, 0)
    g["Total VMT"] = vmt
    g["PC/LT VMT"] = ((g["aadt"] - su - cu) * g["mi"]).where(main & split, 0)
    g["MD VMT"] = (su * g["mi"]).where(main, 0)
    g["HV VMT"] = (cu * g["mi"]).where(main, 0)
    g["Not Split VMT"] = vmt.where(~(main & split), 0)  # ramps report no trucks
    g["Ramp VMT"] = vmt.where(~main, 0)
    cols = ["Centerline Miles", "Miles with AADT", "Ramp Miles", "Total VMT", "PC/LT VMT", "MD VMT", "HV VMT", "Not Split VMT", "Ramp VMT"]
    s = g.groupby(["DSUP_NAME", "f_system", "Road Group"])[cols].sum().reset_index()
    s.insert(0, "Year", year)
    return s


def encode(coords):
    """Google encoded polyline, 5 decimals, from an (n, 2) lon/lat array."""
    q = np.round(coords[:, ::-1] * 1e5).astype(int)
    out = []
    for d in np.diff(q, axis=0, prepend=np.zeros((1, 2), int)).ravel().tolist():
        v = ~(d << 1) if d < 0 else d << 1
        while v >= 0x20:
            out.append(chr((0x20 | (v & 0x1F)) + 63))
            v >>= 5
        out.append(chr(v + 63))
    return "".join(out)


def encode_lines(geoms):
    """Merge, simplify (meters) and encode an array of UTM lines."""
    parts = shapely.get_parts(shapely.line_merge(shapely.unary_union(geoms)))
    out = []
    for p in shapely.simplify(parts, 10):
        xy = shapely.get_coordinates(p)
        out.append(encode(np.column_stack(TO_LONLAT.transform(xy[:, 0], xy[:, 1]))))
    return out


def write_map(g, year):
    g = g[~g["opposite"]]
    geoms = shapely.force_2d(g.geometry.values)
    # plain DataFrame + index arrays: iterating GeoDataFrame groups is very slow for ~60K local routes
    d = pd.DataFrame(g.drop(columns="geometry")).reset_index(drop=True)
    roads, local = [], []
    for (rid, fs, group, ramp), idx in d.groupby(["routeid", "f_system", "Road Group", "ramp"]).indices.items():
        if fs == 7 and not ramp:
            local += encode_lines(geoms[idx])
        elif ramp or 1 <= fs <= 6:
            mi, aadt = d["mi"].values[idx], d["aadt"].fillna(0).values[idx]
            vmi = mi[aadt > 0].sum()
            roads.append({
                "r": rid, "f": int(fs), "g": group, "ramp": bool(ramp), "mi": round(float(mi.sum()), 2),
                "v": int(round((mi * aadt).sum() / vmi)) if vmi > 0 else None,
                "l": encode_lines(geoms[idx]),
            })
    for name, obj in [("roads", roads), ("local", local)]:
        (OUT_MAP / f"{name}_{year}.json").write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")


def write_tdm(dsup):
    """TDM segments (one line per road, same route/milepost ids as HPMS) in the same road groups.

    Model volumes are average weekday. HPMS is annual average, so each segment is divided by its
    weekday factor. Segment volumes include the ramps beside the road.
    """
    s = pd.read_csv(TDM_SUMMARY, dtype={"SEGID": str})
    shp = gpd.read_file(TDM_SHAPES)[["SEGID", "FULLNAME", "FAC_WDAVG", "geometry"]].to_crs(CRS_UTM)
    t = shp.merge(s, on="SEGID")
    assert t["FAC_WDAVG"].between(0.5, 1.5).all(), "bad or missing weekday factors"
    vols = [x for x in s.columns if x.startswith("DY_")]
    t[vols] = t[vols].div(t["FAC_WDAVG"], axis=0)
    t["PC/LT VMT"] = t["DY_VMT_PC"] + t["DY_VMT_LT"]
    t["Road Group"] = t["FTCLASS"].map(TDM_GROUPS)
    # representative point on the line; nearest district, since a few segments end just outside the area
    pts = t[["SEGID", "geometry"]].set_geometry(t.geometry.centroid)
    near = gpd.sjoin_nearest(pts, dsup[["DSUP_NAME", "geometry"]])
    t["DSUP_NAME"] = near[~near.index.duplicated()]["DSUP_NAME"]
    print(f"TDM: {len(t)} of {len(s)} segments mapped")
    (t.rename(columns={"DISTANCE": "Centerline Miles", "DY_VMT": "Total VMT", "FTCLASS": "TDM Class", "DY_VMT_MD": "MD VMT", "DY_VMT_HV": "HV VMT"})
     .groupby(["DSUP_NAME", "Road Group", "TDM Class"])[["Centerline Miles", "Total VMT", "PC/LT VMT", "MD VMT", "HV VMT"]].sum().round(2).reset_index()
     .to_csv(OUT_TDM_CSV, index=False))
    geoms = shapely.force_2d(t.geometry.values)
    segs = [{"s": a, "n": n if isinstance(n, str) else "", "c": c, "g": g, "mi": round(float(m), 2), "v": int(round(v)), "l": encode_lines(geoms[[i]])}
            for i, (a, n, c, g, m, v) in enumerate(zip(t["SEGID"], t["FULLNAME"], t["FTCLASS"], t["Road Group"], t["DISTANCE"], t["DY_Vol"]))]
    (OUT_MAP / "tdm_segments.json").write_text(json.dumps(segs, separators=(",", ":")), encoding="utf-8")


def main():
    OUT_MAP.mkdir(parents=True, exist_ok=True)
    dsup = gpd.read_file(DSUP_GEOJSON).to_crs(CRS_UTM)
    write_tdm(dsup)
    rows = []
    for year in YEARS:
        g = load(year, dsup)
        rows.append(summarize(g, year))
        write_map(g, year)
        print(year, "done", flush=True)
    out = pd.concat(rows, ignore_index=True)
    parts = out[["PC/LT VMT", "MD VMT", "HV VMT", "Not Split VMT"]].sum(axis=1)
    assert np.allclose(parts, out["Total VMT"], atol=1), "vehicle types don't add to total VMT"
    out.round(2).to_csv(OUT_CSV, index=False)
    t = out.groupby(["Road Group", "Year"])[out.columns[4:].tolist()].sum()
    t.iloc[:, 3:] /= 1e6
    print(t.round(2).to_string())


if __name__ == "__main__":
    main()
