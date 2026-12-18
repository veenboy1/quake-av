# San Francisco Seismic Roadway and Bridge Damage Pipeline

## Purpose and scope

Build a reproducible pipeline that converts the USGS HayWired M7.05 scenario
into link-level roadway damage inputs for the San Francisco MATSim scenario.
The final target is three compact damage CSVs (10th, 50th, and 90th percentile
realizations) and a diagnostic report/map.

This specification describes the intended pipeline. The current implementation
status and the exact next steps are maintained in
[`docs/seismic-pipeline-handoff.md`](../docs/seismic-pipeline-handoff.md).
The handoff document records generated outputs and current model limitations.

## Locked configuration

```yaml
study_area: "San Francisco"
crs_metric: "EPSG:26910"
network_source_crs: "EPSG:2227"
earthquake_scenario: "USGS_Hayward_M7.0"
allow_extrazonal_trips: true
export_all_links: false
filter_bridge_by_road_class: true
bridge_match_max_dist_m: 25.0
debris_k_ds3: 0.30
debris_k_ds4: 0.60
min_clear_width_m: 3.0
min_residual_width_ratio: 0.15
mc_realizations: 30
random_seed: 42
export_percentiles: [10, 50, 90]
```

Configuration values are in the repository-root `config.yaml`. MATSim XML has
no CRS metadata. The user-prepared clipped network is EPSG:2227 (NAD83 /
California zone 3, US survey feet). Assign that CRS to its coordinates, then
reproject derived geometries to EPSG:26910 before any distance, buffer, lane
width, or spatial-join operation. Never relabel EPSG:2227 coordinates as
EPSG:26910.

## Input data

Raw downloads and user-prepared MATSim inputs are under `data/raw/`; derived
layers are under `data/processed/`. These large data directories are excluded
from Git. Dataset provenance and field notes are in
[`data/raw/README.md`](../data/raw/README.md); BibTeX entries are in
[`data/sources.bib`](../data/sources.bib).

| Input | Current project file | Notes |
|---|---|---|
| Clipped MATSim network | `data/raw/matsim/sf_network.xml.gz` | EPSG:2227; user-prepared CCSF network |
| Pruned MATSim plans | `data/raw/matsim/sf_plans.xml.gz` | 11,179 agents; extrazonal trips enabled |
| County boundary | `data/raw/matsim/sf_boundary.geojson` | U.S. Census TIGERweb; GEOID 06075 |
| Ground motion | `data/raw/shakemap/hayward_m7/` | USGS HayWired scenario; PGA, PSA03, PSA10 |
| Bridge inventory | `data/raw/nbi/CA26.json` | FHWA 2026 SNBI JSON, nested Features/SpanSets |
| Building footprints | `data/raw/datasf/sf_building_footprints.csv` | DataSF footprints, height and MBLR key |
| Assessor roll | `data/raw/datasf/sf_assessor_parcels.csv` | secured roll; parcel, year built, stories, construction/use |
| Liquefaction zones | `data/raw/liquefaction/sf_soil_liquefaction_hazard.geojson` | DataSF H and VH zones |

The current NBI corridor selection preserves all San Francisco County records
and nearby structures within 5 km of the county boundary, including relevant
bridge approaches in adjacent counties. Do not reduce this to San Francisco
county code alone.

## Pipeline stages

Run from the repository root using Python 3.10+ and the packages in
`requirements-seismic.txt`. See the Python README for commands and current
implementation status.

### Task 1 — metric network preparation and cordon metadata

File: `src/main/python/01_clip_network_and_demand.py`.

The network and plans are already clipped/pruned. Do not clip the regional
network again or rewrite the supplied plans. Parse MATSim nodes and links,
assign `network_source_crs` to the node coordinates, build link geometries,
and call GeoPandas `.to_crs(crs_metric)`. Export
`data/processed/sf_links.gpkg` with link IDs, modes, lanes, free speed,
capacity, and OSM highway class/name attributes. Validate the CRS before
export.

Identify cordon nodes only when they can be derived from supplied network or
boundary metadata. Do not invent gateway IDs. The current prepared plans use
`allow_extrazonal_trips: true`; any false-toggle population is a separate
sensitivity input and requires an explicit demand-pruning/snap procedure.

### Task 2 — bridge fragility and MATSim matching

File: `src/main/python/02_bridge_fragility.py`.

Parse FHWA SNBI JSON using Python's JSON parser. Coordinates are longitude
`BL06`, latitude `BL05`; year built is `BW01`; skew is `BG02`. Preserve
and interpret the nested `Features` and `SpanSets` fields. The prepared
corridor subset is in `sf_nbi_corridor.json` and
`sf_nbi_corridor.gpkg`.

Use the DLML 3.2 HWB1–HWB28 Sa(1.0s) fragility tables. The local SNBI subset
supports pre/post-1975 era, bridge length, and span count; use HWB1/2 for
longer structures, HWB3/4 for single-span structures, and flagged HWB6 proxy
for remaining types. Sample Sa(1.0s), compute damage-state exceedance
probabilities, then match to EPSG:26910 MATSim links within 25 m. With
road-class filtering enabled, match
highway structures to appropriate `motorway`, `motorway_link`, `trunk`, or
`trunk_link` candidates so damage does not spill onto surface streets below
viaducts. Export per-link curves to
`data/processed/bridge_fragility_curves.parquet`.

### Task 3 — building fragility and debris intrusion

File: `src/main/python/03_building_debris.py`.

Join footprints to the assessor roll by normalized parcel key and apply the
fallback and crosswalk rules in `docs/hazus-parameter-source-audit.md`. Map
explicit construction codes first, then assign deterministic structural
classes to opaque, blank, donor-imputed, or unmatched construction values.
Use FEMA 6.1 capacity curves for the requested W1/W2, masonry, concrete, and
steel archetypes, paired with the class/design-level DLML 3.2 HAZUS 6.1
peak-roof-drift fragilities. Build a reduced demand spectrum from ShakeMap
Sa(0.3s) and Sa(1.0s), iterate the CSM intersection, convert Sd to peak roof
drift ratio, and evaluate the matching fragility curve. The capacity table,
SHA-256, exact class decision tree, and limitations are in the source audit.
This is a two-anchor scenario approximation, not a native-Sd fragility table.

All roadway geometry must come from the EPSG:26910 link layer. Estimate
roadway width as lanes × 3.5 m, excluding elevated decks from surface debris
intersections. For extensive and complete building damage, buffer footprints
by `k_ds3 × height` and `k_ds4 × height`. Sample perpendicular cross-sections
along links every 2 m and use the minimum remaining width ratio:

- If residual ratio ≤ 0.15 or clear width < 3 m: close the link and set
  damage state to `severe`.
- If residual ratio is between 0.15 and 1: capacity factor = residual ratio;
  free-speed factor = 0.5 + 0.5 × residual ratio; damage state = `moderate`.

Export sampled link impacts to `data/processed/debris_fragility.parquet`.

### Task 4 — liquefaction overlay

File: `src/main/python/04_liquefaction_overlay.py`.

Assert the link, liquefaction, and ShakeMap layers use EPSG:26910. For road
links intersecting High or Very High zones with PGA ≥ 0.20 g, apply a
liquefaction impact floor: capacity factor 0.75, free-speed factor 0.50, and
damage state `slight` (or `moderate` for PGA ≥ 0.40 g). Export to
`data/processed/liquefaction_overlay.parquet`.

### Task 5 — Monte Carlo combination and export

File: `src/main/python/05_generate_damage_scenarios.py`.

Use 30 fixed-seed realizations. Combine bridge, debris, and liquefaction
impacts by link using worst-severity precedence. A link is closed if a bridge
or debris impact closes it; closed-link capacity and speed factors are blank.
Exclude unaffected links when `export_all_links: false`. Rank realizations by
lane-kilometers of capacity loss and export:

- `outputs/sf_damage_hayward_m7_p10.csv`
- `outputs/sf_damage_hayward_m7_p50.csv`
- `outputs/sf_damage_hayward_m7_p90.csv`
- `outputs/damage_summary_report.md` and a static diagnostic map

## Acceptance criteria

1. Every output link ID exists in the supplied `sf_network.xml.gz`; all
   geometry and metric operations use EPSG:26910.
2. Damage CSVs contain only damaged or closed links, have no null
   `closed`/`damage_state` values, and have blank factors for closed links.
3. Bridge matching uses road class and does not transfer viaduct damage to
   underpasses.
4. Maps and summary diagnostics show plausible impacts in high-liquefaction
   areas and on the major bridge corridors.
5. Repeating with seed 42 produces deterministic outputs.

## Modeling decisions requiring documentation

- Building estimates use the documented reduced two-anchor CSM described in
  the source audit. Do not describe the DLML peak-roof-drift fragilities as
  native-Sd tables.
- Bridge HWB tables are from DLML's HAZUS 5.1 portfolio and are used under the
  documented FEMA 5.1-to-6.1 unchanged-parameter comparison. Preserve that
  provenance in future revisions.
- The local DataSF liquefaction zone layer is a hazard-zone classification,
  not a scenario-specific probability surface.
