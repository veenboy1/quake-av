# San Francisco seismic damage pipeline

Tasks 1–5 are implemented and generate link-level damage estimates. See the
[restart handoff](../../../docs/seismic-pipeline-handoff.md) for run status and
the [specification](../../../agent-helpers/san_francisco_seismic_roadway_bridge_damage_pipeline_specification.md)
for model requirements.

## Inputs and CRS

Root `config.yaml` points to the prepared MATSim network (`data/raw/matsim/sf_network.xml.gz`,
EPSG:2227) and plans (11,179 agents with extrazonal trips enabled). Task 1
assigns EPSG:2227 to XML coordinates, builds link geometries, and reprojects
to EPSG:26910. Network clipping and plan pruning are already done.

All link buffers, widths, nearest matches, and hazard overlays use EPSG:26910.
Tasks 2–4 use `load_metric_links()`, which checks CRS metadata. Source
provenance is in `data/raw/README.md`; citations are in `data/sources.bib`.

## Stage status

| Stage | Current implementation |
|---|---|
| 01 metric links | Prepared network conversion and cordon metadata. |
| 02 bridge damage | DLML 3.2 HWB1–HWB28 Sa(1.0s) fragilities, project SNBI class rules, and road-class-filtered matches. |
| 03 building debris | FEMA 6.1 capacities for 18 city-relevant archetypes, DLML 6.1 PRD fragilities, direct-crosswalk and inferred full-inventory sensitivity scenarios, and 2 m roadway cross-sections. |
| 04 liquefaction | PGA plus High/Very High zone overlay. |
| 05 ensemble/export | 30 fixed-seed Monte Carlo realizations, p10/p50/p90 CSVs, report, and median map. |

Exact source files, hashes, CSM approximation, assumptions, and fallback
imputation rules are documented in
[`docs/hazus-parameter-source-audit.md`](../../../docs/hazus-parameter-source-audit.md).
The run outputs are local under `data/processed/` and `outputs/`, which are
ignored by Git.

## Commands

Install `requirements-seismic.txt`, then run from repository root:

```powershell
python scripts/materialize_fema_hazus_capacity_parameters.py
python scripts/materialize_simcenter_hazus_parameters.py
python src/main/python/02_bridge_fragility.py
python src/main/python/03_building_debris.py
python src/main/python/04_liquefaction_overlay.py
python src/main/python/05_generate_damage_scenarios.py
```

Task 1 and Task 4 can be rerun with
`python src/main/python/01_clip_network_and_demand.py` and
`python src/main/python/04_liquefaction_overlay.py`, respectively. Task 5
requires fresh outputs from Tasks 2–4. Do not rerun Task 1 unless the prepared
network input changed.
