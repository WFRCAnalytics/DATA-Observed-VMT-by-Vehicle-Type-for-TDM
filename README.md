# DATA-Observed-VMT-by-Vehicle-Type-for-TDM

Standalone copy of the WFRC/MAG travel model's truck validation page (originally
`v10x/v1000/validation/qmd-C48/4t-truckvalidation.qmd` in the WF-TDM-Documentation repo),
pulled out with all of its data dependencies so it can be dropped into its own repo and
rendered independently. It is published as a small WFRC Quarto website styled with the
[`wfrc-brand`](https://github.com/WFRCAnalytics/wfrc-brand) extension (WFRC theme, light/dark
mode, navbar and footer).

It compares Medium (single-unit, "MD") and Heavy (combination-unit, "HV") truck shares
and VMT by facility type across three sources (UDOT CCS counts, HPMS, and the model), and
includes a "Proposed Changes to Truck Classification" section that recomputes those splits
against newer UDOT vehicle-length-class data — the basis for MD/HV adjustment factors by
facility type.

Model run used here: **C99**, base year 2023 (`data/Summary_SEGID_C99.csv`, columns taken from
`runs/C99/_staging/_Summary_SEGID.csv` in WF-TDM-Calibration). To validate a different run,
replace that file and re-run `scripts/build_hpms_history.py`
(needs at minimum the columns `SEGID, FTCLASS, DISTANCE, DY_Vol_PC, DY_Vol_LT, DY_Vol_MD,
DY_Vol_HV`, plus `DY_Vol`, `DY_VMT` and `DY_VMT_PC/LT/MD/HV`).

## Contents

```
_quarto.yml                 # website config: wfrc-brand theme, page list, navbar
_site.yml                   # this site's differences from the WFRC org defaults (freeze: false)
_extensions/WFRCAnalytics/wfrc-brand/   # the wfrc-brand extension (installed with `quarto add`)
index.qmd                   # the main Truck Validation report (site home page; was
                            # cv-observed-for-tdm.qmd -- the old .html address redirects here)
vehicle-mix-2025.qmd        # separate page: 2025 FHWA 13-class vehicle mix, Freeway vs. Non-Freeway,
                            # with an interactive station map (linked from the navbar)
hpms-history.qmd            # separate page: HPMS VMT by vehicle type and centerline miles by road group,
                            # 2011-2025, with a year-by-year map
data/
  Summary_SEGID.csv                          # model segment classes (run C48) -- used only by vehicle-mix-2025.qmd
  Summary_SEGID_C99.csv                      # model segment volumes (run C99, base year 2023) -- used by index.qmd
                                              # and scripts/build_hpms_history.py
  seg_shp/WFv1000_Segments.*                 # model network shapefile (HPMS fields, route/milepost)
  RegionalBoundary.gpkg                      # WFRC/MAG regional boundary (for clipping CCS stations)
  UDOT_VehicleClassificationCounts/
    JKLP_Length_WFRC_2023_Sept_Nov.csv       # raw UDOT CCS vehicle-length classification counts
    WFRC_261207/                             # 2025 (Sept-Nov) download: JKLP_Length_WFRC_2025_Sept_Nov.csv +
                                              # SiteMetadata.csv -- used only by vehicle-mix-2025.qmd
    SiteData.csv                             # CCS station locations/metadata
    Length_to_Class.xlsx                     # UDOT length-bin reference (not read by the qmds; kept for context)
  FHWA_VM4_2023_UrbanTruckPct.csv            # FHWA VM-4 statewide truck-share comparison data
  WFv1000_TAZ__DSUP.geojson                  # model super-districts (whole counties, or the model-area
                                              # slice of a county) -- Box Elder/Weber/Davis/Salt Lake/Utah
  HPMS_FULL_UT_2023.gpkg                     # FHWA's full statewide HPMS extract for Utah, 2023 (large;
                                              # gitignored -- fetched by scripts/fetch_hpms_full_ut_2023.py)
  hpms_history/HPMS_UT_<year>.gpkg           # FHWA HPMS for Utah, 2011-2025, model area only (gitignored --
                                              # fetched by scripts/fetch_hpms_history.py)
data_processed/
  CCS_Reclass_Ratio_2025_2003.csv                        # written by index.qmd (reclass-ratio-export cell)
  Vehicle_Mix_FHWA13_Freeway_NonFreeway_2025.csv         # written by vehicle-mix-2025.qmd (vehicle-mix-2025-export cell)
  Vehicle_Mix_FHWA13_by_Station_2025.csv                 # written by vehicle-mix-2025.qmd (vehicle-mix-2025-export cell)
  HPMS_2023_VMT_by_SuperDistrict_FunctionalClass.csv     # written by scripts/build_hpms_vmt_by_county_facility.py
  HPMS_2023_VMT_by_County_FacilityType.png               # written by scripts/plot_hpms_vmt_by_county_facility.py
  HPMS_History_by_SuperDistrict_FunctionalClass.csv      # written by scripts/build_hpms_history.py
  TDM_C99_by_SuperDistrict_RoadGroup.csv                 # written by scripts/build_hpms_history.py
  hpms_map/roads_<year>.json, local_<year>.json,         # map layers, written by scripts/build_hpms_history.py
    tdm_segments.json
scripts/
  fetch_hpms_full_ut_2023.py                 # downloads data/HPMS_FULL_UT_2023.gpkg from geo.dot.gov (run manually)
  build_hpms_vmt_by_county_facility.py       # regroups build_hpms_history.py's 2023 output for index.qmd; run it
                                              # after that script (run manually)
  plot_hpms_vmt_by_county_facility.py        # charts that CSV (run manually)
  fetch_hpms_history.py                      # downloads every public FHWA HPMS year to data/hpms_history/ (run manually)
  build_hpms_history.py                      # summarizes those years and writes the map layers (run manually)
```

The `scripts/` are data-prep steps, not part of `quarto render` -- they hit an
external API and take a few minutes, so their output is cached as checked-in CSVs/
GeoPackages under `data/` and `data_processed/` and just read by the qmds.
`data/HPMS_FULL_UT_2023.gpkg` itself is gitignored (118MB, over GitHub's 100MB limit) --
re-run `scripts/fetch_hpms_full_ut_2023.py` after cloning to regenerate it. Re-run the
scripts only when refreshing that data (e.g. a newer HPMS year).

## Setup

Requires [Quarto](https://quarto.org) and a Python environment with the packages in
`requirements.txt`:

```
pip install -r requirements.txt
```

Register a Jupyter kernel matching the `jupyter:` field in the qmds' frontmatter
(currently `wftdm-docs`), or edit that field to match your own kernel name:

```
python -m ipykernel install --user --name wftdm-docs
```

Then render the whole site (every page) into `_site/`, or preview it with live reload.
Quarto 1.8 or later is required by the `wfrc-brand` extension (CI uses 1.11.9):

```
quarto render
quarto preview
```

`_site/` is build output and is gitignored. All paths in the qmds are relative to this
folder, so it can be moved/copied anywhere without further changes. Code always re-runs
on render (`_site.yml` sets `freeze: false`), so swapping a data file is picked up without
touching the qmd.

To update the brand extension to its latest release:

```
quarto add WFRCAnalytics/wfrc-brand
```

## Publishing to GitHub Pages

`.github/workflows/publish.yml` renders the website project and pushes `_site/` to the
`gh-pages` branch (via `quarto-dev/quarto-actions/publish`) on every push to `main` (or on manual trigger via the Actions tab). It needs two
one-time repo settings, both under **Settings**:

- **Actions → General → Workflow permissions**: set to "Read and write permissions" (the
  built-in `GITHUB_TOKEN` needs write access to push to `gh-pages`).
- **Pages → Build and deployment → Source**: "Deploy from a branch", branch `gh-pages`,
  folder `/ (root)`.

The live site is at https://WFRCAnalytics.github.io/DATA-Observed-VMT-by-Vehicle-Type-for-TDM/.
The `gh-pages` branch is deploy output only -- don't edit it directly, it's overwritten
on every publish.

To publish manually, run the workflow from the Actions tab ("Run workflow"), or run
`quarto publish gh-pages` from the repo root (it renders and publishes the whole site).
