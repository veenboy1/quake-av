# Raw data sources and provenance

Raw downloads are local inputs and are excluded from Git. Derived layers are
written to `data/processed/` by `scripts/prepare_seismic_inputs.py`.

| Data | File | Source / notes |
|---|---|---|
| MATSim network and plans | `matsim/sf_network.xml.gz`, `matsim/sf_plans.xml.gz` | User-prepared CCSF-clipped network and demand. Network node coordinates are EPSG:2227 (US survey feet); MATSim XML does not embed CRS metadata. The pruned plan file contains 11,179 agents with extrazonal trips enabled. Task 1 must assign EPSG:2227, reproject link geometries to EPSG:26910, and only then perform metric operations. |
| SF boundary | `matsim/sf_boundary.geojson` | U.S. Census TIGERweb, County layer, GEOID 06075, returned in WGS84. Includes the county/city footprint and islands. |
| ShakeMap | `shakemap/hayward_m7/` | USGS HayWired M7.05 scenario, event `ushaywiredm7.05_se`, product update `1484100039013`. `pga.shp`, `psa03.shp`, and `psa10.shp` contain the required measures. The official metadata is in `shakemap/hayward_m7/USGS_metadata.html`; the original archive is `shakemap/shape.zip`. |
| Liquefaction | `liquefaction/sf_soil_liquefaction_hazard.geojson` | DataSF Soil Liquefaction Hazard Zone (`i4t7-35u3`), HCR 2019 layer. `liq` values `H` and `VH` encode High and Very High. This is a local SF hazard layer, not a scenario-specific probability surface. |
| Buildings | `datasf/sf_building_footprints.csv` | DataSF building footprints. `shape` is WGS84 WKT; `hgt_median_m` is median height in meters; `mblr` is the parcel join key. |
| Assessor | `datasf/sf_assessor_parcels.csv` | DataSF secured assessor roll. Includes parcel number, year built, stories, construction type, and use. Large file; preparation streams it in chunks. |
| Bridges | `nbi/CA26.json` and `nbi/CA26.xlsx` | FHWA 2026 SNBI California inventory. Coordinates are `BL06` longitude / `BL05` latitude; San Francisco county code is `BL02=75`. `Features` and `SpanSets` are nested and retained when preparing the corridor subset. |

The CGS file `liquefaction/cgs_liquefaction.geojson` is the statewide CGS
quadrangle/index layer. It is retained for provenance but is not used as the
susceptibility zone input because it has no zone-class attribute.

The old ShakeMap directory metadata files are generic shapefile sidecars. Use
the downloaded USGS `USGS_metadata.html` for scenario provenance and units.
