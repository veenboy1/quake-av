# Project Specification: San Francisco Post-Earthquake Roadway & Bridge Damage Pipeline for MATSim (`eqasim`)

## 1. Project Context & Objective

### Research Context
This pipeline supports a Master's thesis investigating post-earthquake transportation network performance and Autonomous Vehicle (AV) vs. human-driven vehicle behavioral dynamics within the **City and County of San Francisco (CCSF)**.

Rather than relying on opaque, multi-gigabyte supercomputer dumps, this workflow builds a transparent, reproducible, peer-reviewed Python pipeline that translates the benchmark **Hayward Fault $M_w 7.0$** earthquake scenario into link-level capacity reductions and closures for an `eqasim-california` MATSim network.

### Geographic & Modeling Scope
* **Network Footprint:** Strictly clipped to the administrative boundaries of the **City and County of San Francisco** (including Treasure Island / Yerba Buena Island and the SF halves of the Bay Bridge and Golden Gate Bridge approaches).
* **Demand & Extrazonal Trips:** The `eqasim` synthetic population (`plans.xml`) must **not** blindly discard cross-border (extrazonal) trips. Instead, external origins/destinations must be snapped to boundary cordon nodes (highway/bridge gateways at the county line) via a configurable boolean toggle (`ALLOW_EXTRAZONAL_TRIPS: true` by default, easily switched to `false` for intra-SF-only sensitivity runs), allowing regional bridge damage to naturally govern gateway accessibility.
* **Coordinate Reference System (CRS):** All spatial buffering, cross-sectional width calculations, and nearest-neighbor joins must be executed in **NAD83 / UTM Zone 10N (`EPSG:26910`)** (units: meters) before exporting results.

### Target Output Schema
The final deliverable of this pipeline is a set of compact CSV files (representing bounded Monte Carlo damage realizations: 10th, 50th, and 90th percentile network severity) containing **only damaged or closed links** (`EXPORT_ALL_LINKS: false`), formatted to match the downstream MATSim damage-injection schema:

| Column | Type | Description |
| :--- | :--- | :--- |
| `link_id` | `string` | Exact MATSim `network.xml.gz` link identifier (damaged/closed links only) |
| `damage_state` | `string` | Highest-severity state affecting the link: `"slight"`, `"moderate"`, `"extensive"`, or `"severe"` |
| `freespeed_factor` | `float` / empty | Multiplier $\in (0.0, 1.0]$ applied to baseline `freespeed` (empty if `closed == True`) |
| `capacity_factor` | `float` / empty | Multiplier $\in (0.0, 1.0]$ applied to baseline `capacity` (empty if `closed == True`) |
| `closed` | `boolean` | `True` if link is completely impassable; `False` otherwise |

---

## 2. Locked Configuration Parameters (`config.yaml`)

The agent must initialize `config.yaml` with the following locked project decisions:

```yaml
study_area: "San Francisco"
crs_metric: "EPSG:26910"

# 1. Baseline Seismic Scenario (Regional Literature Benchmark)
earthquake_scenario: "USGS_Hayward_M7.0"

# 2. Demand & Cordon Handling (Toggleable for sensitivity analysis)
allow_extrazonal_trips: true

# 3. Output Filtering (Compact CSVs with damaged/closed links only)
export_all_links: false

# 4. Bridge-to-Link Spatial Join Rules (No viaduct debris spillover onto underpasses)
filter_bridge_by_road_class: true
bridge_match_max_dist_m: 25.0

# 5. Empirical Debris Runout Multipliers (H = building height in meters)
debris_k_ds3: 0.30
debris_k_ds4: 0.60
min_clear_width_m: 3.0
min_residual_width_ratio: 0.15

# 6. Monte Carlo Ensemble Settings
mc_realizations: 30
random_seed: 42
export_percentiles: [10, 50, 90]
```

---

## 3. Required Input Datasets & Sources

The agent should organize raw inputs under `data/raw/` and fetch/verify the following open datasets:

1. **Base MATSim Scenario (`eqasim-california`):**
   * `network.xml.gz` (Bay Area / California `eqasim` road network)
   * `plans.xml.gz` (synthetic population travel plans)
   * SF County Boundary polygon (`sf_boundary.geojson` via US Census TIGER/Line or DataSF)
2. **Seismic Hazard Layer (USGS ShakeMap):**
   * Official **USGS Hayward Fault $M_w 7.0$ Scenario ShakeMap** GIS data (shapefile or raster grid).
   * Required intensity measures: Peak Ground Acceleration ($PGA$ in $g$), Spectral Acceleration at $0.3\text{s}$ ($S_a(0.3\text{s})$ in $g$), and Spectral Acceleration at $1.0\text{s}$ ($S_a(1.0\text{s})$ in $g$).
3. **Bridge Inventory (FHWA National Bridge Inventory - NBI):**
   * California NBI dataset (CSV/shapefile) filtered to structures within or bordering CCSF (including the SF-Oakland Bay Bridge western span/skyway, Golden Gate Bridge, US-101/I-280 viaducts, and major arterials).
   * Required fields: Latitude, Longitude, Year Built (`YEAR_BUILT_027`), Structure Material/Design (`STRUCTURE_KIND_043A`, `STRUCTURE_TYPE_043B`), Number of Spans (`MAIN_UNIT_SPANS_045`), Skew (`DEGREES_SKEW_034`), and Deck Width.
4. **Building Inventory (DataSF):**
   * **DataSF Building Footprints** (`geojson`/`gpkg`): Includes polygon geometry, median/max roof height (`hgt_mediancm` or `ground_elevation` / roof elevation), and area.
   * **DataSF Assessor Historical Secured Property Rolls / Parcels**: Joined via parcel ID (`blklot` / `mapblklot`) to obtain Year Built, Number of Stories, and Construction Type / Occupancy.
5. **Ground Failure / Liquefaction Layer (USGS / MTC):**
   * Bay Area Liquefaction Susceptibility GIS layer (USGS / ABAG / MTC Open Data) clipped to CCSF.

---

## 4. Technical Architecture & Agent Tasks

Execute the implementation sequentially across five modular Python scripts inside `src/`, controlled by `config.yaml`.

### Task 1: Network Clipping & Cordon Gateway Setup (`src/01_clip_network_and_demand.py`)
* **Objective:** Clip the `eqasim` network to CCSF while preserving configurable cross-border trip modeling capability.
* **Subtasks:**
  1. Load `network.xml.gz` using `matsim-tools` (`matsim.read_network`) and convert to a GeoDataFrame in `EPSG:26910`.
  2. Clip the network to the CCSF polygon (`sf_boundary.geojson`). Ensure strong connectivity of the main drivable road subgraph (retain major bridge approaches—Bay Bridge up to Yerba Buena/Treasure Island boundary, Golden Gate Bridge south approach, US-101, I-280, SR-35—and prune isolated disconnected stubs).
  3. Identify **Boundary Cordon Nodes**: Flag any retained network node located at the CCSF border or bridge gateway where links previously crossed into San Mateo, Marin, or Alameda counties. Tag these nodes with gateway IDs (e.g., `cordon_bay_bridge`, `cordon_golden_gate`, `cordon_us101_south`, `cordon_i280_south`).
  4. Write a demand-pruning utility for `plans.xml.gz` governed by `allow_extrazonal_trips`:
     * **Intra-SF trips:** Always retain intact.
     * **Purely external trips** (both origin and destination outside SF, never passing through SF): Always remove.
     * **Extrazonal trips** (one end inside SF, one end outside SF): If `allow_extrazonal_trips: true`, snap the external activity coordinate/link to the nearest logical **Boundary Cordon Node** based on original bearing/corridor, preserving the agent in `plans.xml.gz`. If `false`, filter them out.
  5. Export `data/processed/sf_network.xml.gz`, `data/processed/sf_links.gpkg`, and `data/processed/sf_cordon_nodes.geojson`.

### Task 2: Bridge Structural Fragility & Functionality (`src/02_bridge_fragility.py`)
* **Objective:** Evaluate seismic damage states for all bridges in the SF study area and map them cleanly to their carrying MATSim links without contaminating underpasses.
* **Subtasks:**
  1. Filter FHWA NBI records to the SF bounding box (including full SF approaches/spans of the Bay Bridge and Golden Gate Bridge).
  2. Map each bridge's NBI attributes (material, span continuity, pier type, skew, and seismic design era based on Year Built—pre-1971, 1971–1990, post-1990 Caltrans retrofit) to its corresponding **FEMA HAZUS-MH Bridge Class** (`HWB1` through `HWB28`).
  3. Spatially join each bridge to the USGS Hayward $M_w 7.0$ ShakeMap layer to extract site-specific $S_a(1.0\text{s})$ and $PGA$.
  4. Compute cumulative exceedance probabilities $P(DS \ge ds_i \mid S_a(1.0\text{s}))$ using standard HAZUS lognormal fragility parameters (median $\beta_0$, dispersion $\beta_1$), applying HAZUS skew and 3D-arch/suspension modifiers where appropriate.
  5. **Roadway Functional-Class Filtered Matching:** Spatially match each NBI bridge to its corresponding MATSim `link_id`(s) in `sf_links.gpkg` within `25m`, **strictly filtering candidate links by functional highway class / `freespeed`** (`filter_bridge_by_road_class: true`) so highway/viaduct structures (e.g., I-80, US-101, I-280) match exclusively to `motorway`/`trunk` links and do not spill damage onto local surface streets passing underneath.
  6. Export `data/processed/bridge_fragility_curves.parquet` containing per-link damage state probabilities.

### Task 3: Building Fragility & Cross-Sectional Debris Intrusion (`src/03_building_debris.py`)
* **Objective:** Compute defensible, geometry-aware roadway capacity reductions from structural building debris without relying on naive centerline intersection checks.
* **Subtasks:**
  1. Spatial-join DataSF Building Footprints with DataSF Assessor Parcel records (`blklot`) to assign height $H$ (in meters, using actual footprint roof height or `stories * 3.5m` fallback), construction era, and **FEMA HAZUS Structural Typology** (`W1`, `W2`, `URM`, `C1`, `C2`, `S1`, etc.).
  2. Extract site-specific $S_a(0.3\text{s})$ (for buildings $\le 3$ stories) or $S_a(1.0\text{s})$ (for buildings $\ge 4$ stories) from the USGS ShakeMap at each building centroid.
  3. Evaluate HAZUS building fragility curves to obtain damage state probabilities ($P(DS_1)$ through $P(DS_4)$) for every building in SF.
  4. **Cross-Sectional Roadway Geometry Reconstruction:**
     * Reconstruct physical carriageway polygons for every surface link in `sf_links.gpkg` by buffering link `LineString` geometries by half their physical roadway width ($W_{\text{road}} / 2$), where $W_{\text{road}} = \text{lanes} \times 3.5\text{ m}$, using flat end-caps (`cap_style=2`). (Exclude elevated motorway viaduct decks from surface-level building debris intersection).
  5. **Empirical Debris Fallout & Lane-Intrusion Calculation:**
     * For a given Monte Carlo realization, buildings in $DS_3$ (extensive) and $DS_4$ (complete) generate lateral debris fallout buffers around their footprints of width:
       $$W_d = k_{ds} \cdot H$$
       with baseline multipliers $k_{DS3} = 0.30$ and $k_{DS4} = 0.60$.
     * Intersect unioned `debris_polygon` geometries with each surface link's `roadway_polygon`.
     * Compute the lateral blocked width $W_{\text{blocked}}$ at the link's most constricted cross-section (via perpendicular transect sampling every $2.0\text{m}$ along the link centerline) to derive the residual unobstructed width ratio $\rho$:
       $$\rho = \max\left(0.0,\; 1.0 - \frac{W_{\text{blocked}}}{W_{\text{road}}}\right)$$
     * Translate $\rho$ into debris link impacts:
       * If $\rho \le 0.15$ or remaining clear width $< 3.0\text{m}$: `closed = True`, `damage_state = "severe"`.
       * If $0.15 < \rho < 1.0$: `closed = False`, `damage_state = "moderate"`, `capacity_factor = round(rho, 3)`, `freespeed_factor = round(0.5 + 0.5 * rho, 3)`.

### Task 4: Liquefaction & Ground Failure Overlay (`src/04_liquefaction_overlay.py`)
* **Objective:** Account for direct roadbed buckling, lateral spreading, and utility main breaks in artificial-fill zones (e.g., Marina District, SoMa, Mission Bay, Embarcadero).
* **Subtasks:**
  1. Intersect `sf_links.gpkg` with the USGS/MTC Liquefaction Susceptibility polygons and USGS ShakeMap $PGA$.
  2. For links intersecting **High** or **Very High** liquefaction susceptibility zones where local $PGA \ge 0.20g$, compute a ground-failure penalty floor:
     * `liq_capacity_factor = 0.75`
     * `liq_freespeed_factor = 0.50`
     * `liq_damage_state = "slight"` (or `"moderate"` if $PGA \ge 0.40g$).

### Task 5: Monte Carlo Ensemble Generation & Compact CSV Export (`src/05_generate_damage_scenarios.py`)
* **Objective:** Generate statistically bounded scenario realizations and export compact CSVs containing only damaged/closed links.
* **Subtasks:**
  1. Run $N = 30$ fixed-seed Monte Carlo draws across the bridge fragility probabilities (Task 2) and building fragility probabilities (Task 3).
  2. For each realization $r \in \{1, \dots, N\}$, combine **Bridge**, **Debris**, and **Liquefaction** impacts per `link_id` using worst-case precedence:
     * `closed = bridge_closed OR debris_closed`
     * `capacity_factor = min(bridge_cap, debris_cap, liq_cap)` (empty string `""` if `closed == True`)
     * `freespeed_factor = min(bridge_speed, debris_speed, liq_speed)` (empty string `""` if `closed == True`)
     * `damage_state = max_severity(bridge_ds, debris_ds, liq_ds)`
  3. Filter out completely unaffected links (`export_all_links: false`) so only links with `closed == True` or `capacity_factor < 1.0` or `freespeed_factor < 1.0` are retained.
  4. Rank all $N$ realizations by total lane-kilometer capacity lost across SF.
  5. Export the **10th percentile (mild)**, **50th percentile (median)**, and **90th percentile (severe)** realizations as final MATSim input CSVs:
     * `outputs/sf_damage_hayward_m7_p10.csv`
     * `outputs/sf_damage_hayward_m7_p50.csv`
     * `outputs/sf_damage_hayward_m7_p90.csv`
  6. Generate a summary diagnostic report (`outputs/damage_summary_report.md` + static PNG map of closed/degraded links in SF) for thesis validation and sanity checking.

---

## 5. Verification & Acceptance Criteria

Before handing off the generated CSVs to the MATSim simulation, the agent must verify:
1. **Schema & Filtering Integrity:** Every `link_id` in `sf_damage_hayward_m7_p*.csv` exists in `data/processed/sf_network.xml.gz`; no unaffected links (`1.0` / `1.0` / `False`) are included; zero `NaN` values exist in `closed` or `damage_state`; and `freespeed_factor` and `capacity_factor` are strictly empty wherever `closed == True`.
2. **Spatial & Functional Class Sanity Checks:**
   * High-liquefaction neighborhoods (Marina, SoMa, Mission Bay) visibly exhibit speed/capacity degradation under the Hayward $M_w 7.0$ ground motion field.
   * Dense downtown corridors with older masonry/high-rise stock (e.g., Financial District, Chinatown, Tenderloin) show realistic lane-intrusion bottlenecks, whereas wide boulevards (e.g., Van Ness Ave, Geary Blvd) retain partial capacity unless directly struck by major collapse.
   * Major bridges (Bay Bridge, Golden Gate, I-280/US-101 viaducts) map cleanly to their respective directed `motorway`/`trunk` MATSim links without cross-contaminating surface streets passing underneath overpasses.
3. **Cordon Toggle Verification:** Confirm that toggling `allow_extrazonal_trips` between `true` and `false` cleanly switches `plans.xml.gz` between cordon-snapped regional demand and purely intra-SF demand without orphaned trips.
4. **Reproducibility:** Running the pipeline twice with `random_seed: 42` produces byte-for-byte identical CSV outputs.