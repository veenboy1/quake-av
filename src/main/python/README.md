# San Francisco seismic damage pipeline

This pipeline is under active development. Task 1 currently prepares metric
MATSim link geometry; Tasks 2–5 remain scaffolds and do not yet produce damage
estimates. Use the [restart handoff](../../../docs/seismic-pipeline-handoff.md)
for current status and next steps, and the
[specification](../../../agent-helpers/san_francisco_seismic_roadway_bridge_damage_pipeline_specification.md)
for model requirements.

## Inputs and CRS

Root `config.yaml` points to:

- `data/raw/matsim/sf_network.xml.gz`: user-clipped CCSF network, EPSG:2227
  (US survey feet).
- `data/raw/matsim/sf_plans.xml.gz`: user-pruned plans with 11,179 agents
  retained and extrazonal trips enabled.

Network clipping and plan pruning have already been done. Task 1 does not
repeat either operation.

MATSim XML does not record a CRS. Task 1 assigns
`network_source_crs: "EPSG:2227"`, constructs link geometries from the XML
node coordinates, and calls `.to_crs("EPSG:26910")` before writing
`data/processed/sf_links.gpkg`. The output was prepared with 34,517 links and
includes OSM highway class/name attributes.

All link buffers, width calculations, nearest-link matching, and hazard
overlays must use EPSG:26910. Tasks 2–4 call the shared
`load_metric_links()` helper, which rejects missing or unexpected CRS
metadata. Never interpret EPSG:2227 coordinates as meters or simply relabel
them EPSG:26910.

## Setup and current command

Use Python 3.10+ and install the dependencies from the repository root:

```powershell
python -m pip install -r requirements-seismic.txt
python src/main/python/01_clip_network_and_demand.py
```

The first command requires network access to install packages if they are not
already available. Task 1 overwrites `data/processed/sf_links.gpkg` when run.
Raw and processed datasets are large and ignored by Git. Source provenance is
in `data/raw/README.md`; BibTeX citations are in `data/sources.bib`.

## Stage status

| Stage | Current status |
|---|---|
| 01 metric links | Implemented; reads the clipped network and writes the metric links GPKG. Cordon node output is still pending. |
| 02 bridge damage | Scaffold; HAZUS table and fragility/link matching implementation are pending. |
| 03 building debris | Scaffold; parcel-join QA, sourced fragility, and debris calculation are pending. |
| 04 liquefaction | Scaffold; metric CRS validation exists, overlay calculation is pending. |
| 05 ensemble/export | Scaffold; Monte Carlo outputs and diagnostics are pending. |

Do not interpret scaffold messages as generated damage results. The configured
HAZUS fragility CSVs do not yet exist, and no final damage CSVs have been
produced. Building structural fragility also needs a documented decision on
how to use ShakeMap Sa values with HAZUS curves, which are generally expressed
in spectral displacement.
