"""Summarize FHWA HPMS (2023) truck VMT by super-district (county) and facility type.

Reads:
  data/HPMS_FULL_UT_2023.gpkg        -- full statewide HPMS extract (see
                                         scripts/fetch_hpms_full_ut_2023.py)
  data/WFv1000_TAZ__DSUP.geojson     -- model super-districts (whole counties,
                                         or the model-area slice of a county)

For each HPMS segment with a reported AADT, computes daily VMT:
  Total VMT  = aadt * segment length (miles)
  Medium VMT = aadt_single_unit * segment length
  Heavy VMT  = aadt_combination * segment length

Segments are assigned to a super-district by their centroid (point-in-polygon),
and to a facility type by rolling HPMS's F_SYSTEM code into the same six
categories used in cv-observed-for-tdm.qmd. Freeway is the Interstates
(F_SYSTEM 1) plus the state's other limited-access (full access control)
highways, which the TDM also codes as freeways: see LIMITED_ACCESS below.

Run manually:
    python scripts/build_hpms_vmt_by_county_facility.py

Writes data_processed/HPMS_2023_VMT_by_SuperDistrict_FunctionalClass.csv, and
data_processed/HPMS_2023_Freeway_Miles_by_SuperDistrict.csv (centerline miles of
Freeway mainline, Interstate and limited access, to check against the model's
own freeway miles).
"""

import geopandas as gpd
import pandas as pd
import pyogrio

CRS_UTM = 26912  # NAD83 / UTM zone 12N -- matches cv-observed-for-tdm.qmd

HPMS_GPKG = "data/HPMS_FULL_UT_2023.gpkg"
DSUP_GEOJSON = "data/WFv1000_TAZ__DSUP.geojson"
OUT_CSV = "data_processed/HPMS_2023_VMT_by_SuperDistrict_FunctionalClass.csv"
OUT_MILES_CSV = "data_processed/HPMS_2023_Freeway_Miles_by_SuperDistrict.csv"

FSYS_LABELS = {
    1: "Freeway",
    2: "Expressway",
    3: "Principal Arterial",
    4: "Minor Arterial",
    5: "Collector",
    6: "Collector",
    7: "Local",
}
FT_ORDER = ["Freeway", "Expressway", "Principal Arterial", "Minor Arterial", "Collector", "Local"]

# State limited-access highways counted as Freeway with the Interstates. HPMS
# classes them as Other Freeway & Expressway (F_SYSTEM 2: Legacy, SR-201) or
# Other Principal Arterial (3: US-89), but they have full access control
# (HPMS access_control = 1) over these mileposts, and the TDM codes them as
# freeways. route -> (begin MP, end MP, first ramp exit, last ramp exit). Ramps
# (routeid <route>[PN][RC]<exit><n>, e.g. 0089PR39501 = an exit 395 ramp) go with
# their mainline by exit number; exit numbers don't always match the mainline's
# mileposts (Legacy's ramps run to exit 13), so each route lists its own.
LIMITED_ACCESS = {
    "0201": (8.70, 16.76, 10, 17),       # SR-201, the freeway west of I-15 (I-15 at MP ~17.4; partial or no access control west of MP 8.7)
    "0067": (0.0, 11.55, 0, 13),         # Legacy Parkway, all of it
    "0089": (395.50, 406.61, 394, 406),  # US-89 north of Legacy: Farmington (Legacy/I-15) to I-84, South Weber
    "0015": (None, None, 324, 325),      # I-15's connector ramps to Legacy and US-89 in Farmington, which HPMS codes with them (f_system 2); ramps only
}


def is_limited_access(routeid: pd.Series, beginpoint: pd.Series, endpoint: pd.Series) -> pd.Series:
    """True for HPMS sections (mainline or ramp) on LIMITED_ACCESS's routes and mileposts."""
    rid = routeid.astype(str)
    route = rid.str[:4]
    ramp = rid.str.match(r"^\d{4}[PN][RC]\d{5}$")
    exit_mp = pd.to_numeric(rid.str[6:9].where(ramp), errors="coerce")
    hit = pd.Series(False, index=routeid.index)
    for rt, (lo, hi, exit_lo, exit_hi) in LIMITED_ACCESS.items():
        on_route = route == rt
        main = (on_route & rid.str[4:6].eq("PM") & (beginpoint >= lo - 0.01) & (endpoint <= hi + 0.01)
                if lo is not None else False)
        rmp = on_route & ramp & exit_mp.between(exit_lo, exit_hi)
        hit |= main | rmp
    return hit


def main():
    dsup_wgs84 = gpd.read_file(DSUP_GEOJSON)
    dsup = dsup_wgs84.to_crs(CRS_UTM)
    minx, miny, maxx, maxy = dsup_wgs84.total_bounds

    # pyogrio reads only the needed columns + a bbox-filtered row set directly
    # from the GeoPackage's spatial index -- geopandas.read_file (fiona engine)
    # is far slower against a 340K-row / ~90-column file like this one.
    seg = pyogrio.read_dataframe(
        HPMS_GPKG,
        columns=["routeid", "f_system", "aadt", "aadt_single_unit", "aadt_combination", "beginpoint", "endpoint"],
        bbox=(minx, miny, maxx, maxy),
    )
    seg = seg[seg["aadt"].notna()].to_crs(CRS_UTM)
    print(f"DSUP super-districts: {len(dsup)}; HPMS segments in bbox with AADT: {len(seg)}")

    seg["length_mi"] = seg["endpoint"] - seg["beginpoint"]
    seg = seg[seg["length_mi"] > 0].copy()

    seg["Total"] = seg["aadt"] * seg["length_mi"]
    seg["MD"] = seg["aadt_single_unit"].fillna(0) * seg["length_mi"]
    seg["HV"] = seg["aadt_combination"].fillna(0) * seg["length_mi"]
    seg["Functional Class"] = seg["f_system"].map(FSYS_LABELS)
    la = is_limited_access(seg["routeid"], seg["beginpoint"], seg["endpoint"])
    seg.loc[la, "Functional Class"] = "Freeway"
    seg["limited_access"] = la
    print(f"Limited-access sections counted as Freeway: {int(la.sum())} "
          f"({seg.loc[la & seg['routeid'].astype(str).str[4:6].eq('PM'), 'length_mi'].sum():.1f} mainline miles)")

    seg_pts = seg.copy()
    seg_pts["geometry"] = seg_pts.geometry.centroid

    joined = gpd.sjoin(seg_pts, dsup[["DSUP_NAME", "geometry"]], how="inner", predicate="within")
    print(f"Matched {len(joined)} of {len(seg)} segments to a super-district")

    # Freeway centerline miles: positive-direction mainline (routeid ..PM) only, so
    # ramps and the second direction of divided highways aren't counted
    fwy = joined[(joined["Functional Class"] == "Freeway") & joined["routeid"].astype(str).str[4:6].eq("PM")]
    miles = (fwy.assign(kind=fwy["limited_access"].map({True: "Limited Access Miles", False: "Interstate Miles"}))
             .pivot_table(index="DSUP_NAME", columns="kind", values="length_mi", aggfunc="sum", fill_value=0)
             .reindex(columns=["Interstate Miles", "Limited Access Miles"], fill_value=0))
    miles["Freeway Miles"] = miles.sum(axis=1)
    miles.round(2).reset_index().to_csv(OUT_MILES_CSV, index=False)
    print(f"Saved to {OUT_MILES_CSV}")

    summary = joined.groupby(["DSUP_NAME", "Functional Class"])[["Total", "MD", "HV"]].sum().reset_index()

    district_totals = summary.groupby("DSUP_NAME")[["Total", "MD", "HV"]].sum().reset_index()
    district_totals["Functional Class"] = "All Classes"
    summary = pd.concat([summary, district_totals], ignore_index=True)

    summary["Functional Class"] = pd.Categorical(
        summary["Functional Class"], categories=FT_ORDER + ["All Classes"], ordered=True
    )
    summary = summary.sort_values(["DSUP_NAME", "Functional Class"]).reset_index(drop=True)

    summary.to_csv(OUT_CSV, index=False)
    print(f"Saved to {OUT_CSV}")
    print(summary.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
