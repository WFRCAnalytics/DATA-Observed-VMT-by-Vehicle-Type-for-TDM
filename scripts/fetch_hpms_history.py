"""Download every public FHWA HPMS release for Utah and cache each year as a GeoPackage.

Source is FHWA only:
  2011-2017  zipped shapefiles, fhwa.dot.gov/policyinformation/hpms/shapefiles/utah<year>.zip
  2018       geo.dot.gov Hosted/Utah_2018_PR
  2019       geo.dot.gov Hosted/HPMS_UT_GeoIntersections_2019
  2020       geo.dot.gov Hosted/HPMS_FULL_UT_2020
  2022-2025  geo.dot.gov Hosted/HPMS_FULL_UT_<year>
FHWA hosts no 2021 layer for Utah.

Field names differ in nearly every release, so each is normalized to
  year, routeid, beginpoint, endpoint, f_system, facility_type, access_control,
  aadt, aadt_single_unit, aadt_combination
Only sections that touch the model area's bounding box are kept, and geometry from the
map services is generalized to about 5 m (plenty for a regional map; lengths come from
the mileposts, not the geometry).

Run manually (not part of `quarto render`); years already on disk are skipped:

    python scripts/fetch_hpms_history.py [year ...]

Writes data/hpms_history/HPMS_UT_<year>.gpkg (gitignored).
"""

import io
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import requests
from shapely.geometry import shape

OUT_DIR = Path("data/hpms_history")
RAW_DIR = OUT_DIR / "raw"
DSUP_GEOJSON = "data/WFv1000_TAZ__DSUP.geojson"
ZIP_URL = "https://www.fhwa.dot.gov/policyinformation/hpms/shapefiles/utah{year}.zip"
SERVICE = "https://geo.dot.gov/server/rest/services/Hosted/{name}/FeatureServer/0"
SERVICES = {
    2018: "Utah_2018_PR",
    2019: "HPMS_UT_GeoIntersections_2019",
    2020: "HPMS_FULL_UT_2020",
    2022: "HPMS_FULL_UT_2022",
    2023: "HPMS_FULL_UT_2023",
    2024: "HPMS_FULL_UT_2024",
    2025: "HPMS_FULL_UT_2025",
}
YEARS = list(range(2011, 2018)) + list(SERVICES)
PAGE_SIZE = 2000

# normalized name -> the names it goes by (lower case; shapefiles cut names to 10 characters)
FIELDS = {
    "routeid": ["routeid", "route_id"],
    "beginpoint": ["beginpoint", "begin_point", "begin_poin"],
    "endpoint": ["endpoint", "end_point"],
    "f_system": ["f_system", "f_system_v"],
    "facility_type": ["facility_type", "facility_t"],
    "access_control": ["access_control", "access_control_", "access_con"],
    "aadt": ["aadt", "aadt_vn"],
    "aadt_single_unit": ["aadt_single_unit", "aadt_singl"],
    "aadt_combination": ["aadt_combination", "aadt_combi", "aadt_conbi"],
}


def get_json(url, params):
    for attempt in range(5):
        try:
            r = requests.get(url, params=params, timeout=180)
            r.raise_for_status()
            js = r.json()
            if "error" in js:
                raise RuntimeError(js["error"])
            return js
        except Exception as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url} failed: {err}")


def normalize(df, year):
    cols = {c.lower(): c for c in df.columns}
    out = {"year": year}
    for name, aliases in FIELDS.items():
        src = next((cols[a] for a in aliases if a in cols), None)
        if src is None:
            out[name] = pd.Series(float("nan"), index=df.index)
        elif name == "routeid":
            out[name] = df[src].astype(str).str.strip()
        else:
            out[name] = pd.to_numeric(df[src], errors="coerce").astype(float)
    return gpd.GeoDataFrame(pd.DataFrame(out, index=df.index), geometry=df.geometry, crs="EPSG:4326")


def fetch_zip(year, bounds):
    r = requests.get(ZIP_URL.format(year=year), timeout=600)
    r.raise_for_status()
    folder = RAW_DIR / str(year)
    folder.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(io.BytesIO(r.content)).extractall(folder)
    return pyogrio.read_dataframe(next(folder.glob("**/*.shp")), bbox=bounds)


def fetch_service(year, bounds):
    url = SERVICE.format(name=SERVICES[year])
    have = {f["name"] for f in get_json(url, {"f": "json"})["fields"]}
    out_fields = ",".join(a for aliases in FIELDS.values() for a in aliases if a in have)
    base = {
        "where": "1=1",
        "geometry": ",".join(map(str, bounds)),
        "geometryType": "esriGeometryEnvelope",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
    }
    n = get_json(f"{url}/query", {**base, "returnCountOnly": "true", "f": "json"})["count"]

    def page(offset):
        return get_json(f"{url}/query", {
            **base, "outFields": out_fields, "outSR": 4326, "orderByFields": "objectid",
            "maxAllowableOffset": 0.00005, "geometryPrecision": 6,
            "resultOffset": offset, "resultRecordCount": PAGE_SIZE, "f": "geojson",
        })["features"]

    with ThreadPoolExecutor(4) as pool:
        feats = [f for chunk in pool.map(page, range(0, n, PAGE_SIZE)) for f in chunk]
    if len(feats) != n:
        raise RuntimeError(f"{year}: got {len(feats)} of {n} features")
    return gpd.GeoDataFrame(
        pd.DataFrame([f["properties"] for f in feats]),
        geometry=[shape(f["geometry"]) if f.get("geometry") else None for f in feats],
        crs="EPSG:4326",
    )


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bounds = tuple(gpd.read_file(DSUP_GEOJSON).total_bounds)
    for year in [int(y) for y in sys.argv[1:]] or YEARS:
        out = OUT_DIR / f"HPMS_UT_{year}.gpkg"
        if out.exists():
            print(f"{year}: already have {out}")
            continue
        raw = fetch_service(year, bounds) if year in SERVICES else fetch_zip(year, bounds)
        gdf = normalize(raw, year)
        pyogrio.write_dataframe(gdf, out, layer=f"HPMS_UT_{year}")
        print(f"{year}: {len(gdf):,} sections, {int(gdf['aadt'].gt(0).sum()):,} with AADT -> {out}", flush=True)


if __name__ == "__main__":
    main()
