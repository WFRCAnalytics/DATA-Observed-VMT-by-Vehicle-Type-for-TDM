"""Summarize 2023 HPMS VMT by super-district and facility type, for index.qmd.

Reads data_processed/HPMS_History_by_SuperDistrict_FunctionalClass.csv, so both
pages share one set of road groups and counting rules. To move a road into
Freeway/Expressway, edit GROUP_OVERRIDES in scripts/build_hpms_history.py, run that
script, then this one.

Freeway/Expressway is one facility type: HPMS f_system 1 and 2, all ramps, and the
GROUP_OVERRIDES corridors. The rest follow f_system (Collector combines 5 and 6).

Run manually:
    python scripts/build_hpms_vmt_by_county_facility.py

Writes
  data_processed/HPMS_2023_VMT_by_SuperDistrict_FunctionalClass.csv
      Total, MD and HV daily VMT, and "No Truck Data": the part of Total on roads
      and ramps that report no truck volumes
  data_processed/HPMS_2023_Freeway_Miles_by_SuperDistrict.csv
      Freeway/Expressway centerline miles, without ramps
"""

import pandas as pd

YEAR = 2023
IN_CSV = "data_processed/HPMS_History_by_SuperDistrict_FunctionalClass.csv"
OUT_CSV = "data_processed/HPMS_2023_VMT_by_SuperDistrict_FunctionalClass.csv"
OUT_MILES_CSV = "data_processed/HPMS_2023_Freeway_Miles_by_SuperDistrict.csv"

FE = "Freeway/Expressway"
FSYS_LABELS = {3: "Principal Arterial", 4: "Minor Arterial", 5: "Collector", 6: "Collector", 7: "Local"}
FT_ORDER = [FE, "Principal Arterial", "Minor Arterial", "Collector", "Local"]

# No longer used here: WF-TDM-Calibration's truck-vmt/build_hpms_lookup.py imports
# is_limited_access from this file, so keep it until that repo moves to the
# Freeway/Expressway group.
#
# State limited-access highways. HPMS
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
    h = pd.read_csv(IN_CSV)
    h = h[h["Year"] == YEAR].rename(columns={"Total VMT": "Total", "MD VMT": "MD", "HV VMT": "HV", "Not Split VMT": "No Truck Data"})
    h["Functional Class"] = h["f_system"].map(FSYS_LABELS).where(h["Road Group"] != FE, FE)
    assert h["Functional Class"].notna().all(), "sections with no facility type"

    cols = ["Total", "MD", "HV", "No Truck Data"]
    out = h.groupby(["DSUP_NAME", "Functional Class"])[cols].sum().reset_index()
    totals = out.groupby("DSUP_NAME")[cols].sum().reset_index().assign(**{"Functional Class": "All Classes"})
    out = pd.concat([out, totals], ignore_index=True)
    out["Functional Class"] = pd.Categorical(out["Functional Class"], categories=FT_ORDER + ["All Classes"], ordered=True)
    out = out.sort_values(["DSUP_NAME", "Functional Class"]).round(2)
    out.to_csv(OUT_CSV, index=False)

    f = h[h["Road Group"] == FE].assign(kind=lambda d: d["f_system"].eq(1).map({True: "Interstate Miles", False: "Other Miles"}))
    miles = f.pivot_table(index="DSUP_NAME", columns="kind", values="Centerline Miles", aggfunc="sum", fill_value=0)
    miles["Freeway/Expressway Miles"] = miles.sum(axis=1)
    miles.round(2).reset_index().to_csv(OUT_MILES_CSV, index=False)
    print(out.to_string(index=False))
    print(miles.round(1).to_string())


if __name__ == "__main__":
    main()
