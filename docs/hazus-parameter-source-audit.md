# HAZUS parameter source audit and building-data crosswalk

**Audit date:** 2026-12-04  
**Pinned library:** NHERI SimCenter Damage and Loss Model Library (DLML) 3.2  
**Release commit:** `869423b9ad21a8bfe5c40eee8db9eee13e4f61b9`

Parameter files copied unmodified from the pinned library and their hashes
are in `data/model_parameters/simcenter-dlml-3.2/SOURCE_MANIFEST.txt`.
Recreate them with `scripts/materialize_simcenter_hazus_parameters.py`.

## Exact sources

| Component | Source and local file | Use |
|---|---|---|
| Building fragilities | DLML 3.2 `seismic/building/portfolio/Hazus v6.1/fragility.csv`; SHA-256 `4746c12744c9083c069ca161e5825de0d686d42ea4cdab7143d5e9ff75cbc505` | HAZUS 6.1 structural peak-roof-drift (PRD) lognormal fragilities. Class IDs follow the library hierarchy, e.g. `STR.S1.L.HC`, `STR.C2.M.MC`, and `STR.URM.L.PC`. These are PRD fragilities, not native-Sd fragility rows. |
| Building capacities | FEMA Hazus 6.1 Technical Manual, Chapter 5, Tables 5-7 to 5-15 and 5-42; materialized as `data/model_parameters/fema-hazus-6.1-capacity-curves.csv` | 72 parameter rows: 18 FEMA-specific archetypes across High, Moderate, Low, and Pre-Code. The requested W1, W2, URM, RM1, RM2, C1L/M/H, C2L/M/H, and S1L/M/H are included; RM1/RM2/URM retain FEMA's L/M/H subdivisions where defined. SHA-256: `b46f0702875e7f4ac8948ce97a0d568a48cded1eafd083c0dbec6694f374f6e4`. |
| Bridge fragilities | DLML 3.2 `seismic/transportation_network/portfolio/Hazus v5.1/fragility.csv`; SHA-256 `ebb48f2362765238102729f7b2f762910a6cf7f34c163cc12c555a6f8f975d62` | HWB1–HWB28 Sa(1.0s) fragilities used as-is. The DLML source retains its HAZUS 5.1 label; the FEMA 5.1/6.1 manual comparison used by this project found their HWB shaking medians and dispersions unchanged. |

FEMA source: [Hazus 6.1 Earthquake Model Technical Manual](https://www.fema.gov/sites/default/files/documents/fema_hazus-earthquake-model-technical-manual-6-1.pdf).
DLML source: [NHERI SimCenter DLML 3.2 release](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/releases/tag/v3.2).

## FEMA capacity table contents and CSM

The materializer takes median yield and ultimate capacity points from FEMA
Tables 5-10 through 5-15, type-specific roof height, period, alpha1/alpha2,
gamma and lambda from Table 5-8, type/design-level ductility from Table 5-9,
and the long-duration kappa value from Table 5-42. Capacity variability is
0.25 for code-designed rows and 0.30 for Pre-Code, as specified by FEMA.
The CSV is a reviewed transcription of those official tables, not a FEMA
machine-readable file. The separate `.sha256` sidecar records its current
hash.

Task 3 constructs a bilinear capacity curve from FEMA yield and ultimate
points. Its demand spectrum uses the ShakeMap Sa(0.3s) and Sa(1.0s) anchors,
with a 4-second long-period corner and a 5% elastic-damping baseline. The
reduced spectrum is intersected with the capacity curve using iterative
equivalent damping. FEMA Eq. 5-15 gives `Sd (inches) = 9.8 * Sa(g) * T²`; the
output displacement is divided by `alpha2 * measured_height(inches)` to
obtain peak roof drift ratio, then the matching DLML 6.1 PRD fragility is
evaluated. PGA is reserved for Task 4 ground-failure/liquefaction overlay.

This is the approved reduced two-anchor scenario CSM implementation. It does
not reconstruct the full site-class-specific FEMA spectrum from magnitude,
distance, and site inputs. FEMA's four standard vintage levels used here are
High-Code (HC), Moderate-Code (MC), Low-Code (LC), and Pre-Code (PC); Very
High and Severe are outside this project crosswalk.

## Design-level rule by year built

The assessor roll lacks the seismic-code geographic/hazard history FEMA uses
to assign code design levels. This project therefore applies a deterministic
vintage approximation to every class: year before 1941 → Pre-Code (PC);
1941–1973 → Low-Code (LC); 1974–1994 → Moderate-Code (MC); 1995 onward →
High-Code (HC). Years outside 1800–2030 are treated as missing and imputed
before class assignment. These are project assumptions, not FEMA-published
San Francisco adoption dates.

DLML's HAZUS 6.1 library provides URM fragility rows only for Low-Code and
Pre-Code. To avoid substituting another archetype or fabricating curves, the
typology decision tree assigns URM only to pre-1941 commercial/mixed masonry;
those rows therefore use PC. Later masonry maps to reinforced masonry (RM1
or RM2), for which the DLML has the assigned vintage rows.

## Construction-code and inferred-class decision tree

Source construction values in this roll are truncated to three characters;
DataSF explicitly documents `WOO` as WOOD FRAME and `ROW` as ROW HOME. In the
177,023-building joined inventory, observed values are `D` (151,215), `C`
(4,923), `WOO` (1,145), `B` (1,043), `S` (905), `A` (612), `STE` (11), `F`
(9), `REI` (7), `R` (2), `ROW` (1), and blank/unmatched (17,150). `CON`,
`MAS`, and `BRI` are supported by the code map but do not occur in this
prepared subset. DataSF does not provide a complete material-to-lateral-
system crosswalk for opaque values. The project uses the following explicit
mappings first, then the fallback tree below:

| Explicit code(s) | Project archetype rule |
|---|---|
| `WOO` | W1, except commercial/industrial/government/mixed-use occupancy → W2 |
| `ROW` | W1 rowhouse proxy |
| `STE`, `S` | S1; choose L/M/H from story count |
| `CON`, `C` | C2; choose L/M/H from story count |
| `MAS`, `BRI` | If pre-1941 and commercial/industrial/government/mixed-use: URM; otherwise RM1 up to 7 stories, RM2 at 8+ |
| Any other populated code, including `D`, `A`, `B`, `F`, `REI`, `R`, and sparse values | Mark as `inferred_opaque_code`; use the same occupancy/story/year tree as blank or unmatched construction fields |

The direct-code sensitivity baseline includes only footprints whose original
assessor value maps through the material crosswalk above. Opaque values such
as `D`, `A`, and `B` do not enter that baseline; they receive an inferred
archetype in the full-inventory scenario along with blank and unmatched
records. Donor-imputed materials are also not treated as direct mappings.

For blank, donor-imputed, unmatched, and opaque codes, assign a class in this
order:

1. Use the building's positive assessor story count; otherwise use
   `max(1, round(footprint_height_m / 3.5))`. If footprint height is absent,
   use stories × 3.5 m. This prepared inventory has a story estimate for every
   footprint after that fallback.
2. Define commercial-like occupancy as Use Definition containing
   Commercial, Industrial, Government, or Mixed-Use. For such occupancy
   built before 1941, assign URM with L/M subtype from stories.
3. For all other buildings with at least 8 stories, assign C2H; with 4–7,
   assign C2M.
4. For buildings up to 3 stories, assign W1 to Single Family Residential;
   W2 to Multi-Family Residential or commercial-like occupancy; W1 to other
   uses.
5. Resolve structural subtype by stories: S1/C1/C2/RM2 and URM use L for
   1–3, M for 4–7, H for 8+ where FEMA defines H. RM1 uses L for 1–3 and M
   for 4+ because FEMA has no RM1H curve. W1/W2 have no height suffix.

Generic construction labels cannot identify lateral system (for example,
concrete moment frame versus shear wall, or steel moment versus braced
frame). `CON`→C2 and `STE`→S1 are documented project archetype proxies, not
claims that the assessor field identifies those systems. The inference tree
is deterministic and retains `construction_code`, `building_type`,
`class_assignment`, original `assessor_joined`, `imputation_level`, and
per-field `imputed_*` audit fields in the output.

## Missing assessor attributes

Footprint-to-assessor QA matched 172,510 of 177,023 footprints (97.5%), with
4,513 unmatched. The expanded run searched fallback donors for 8,739
footprints: the unmatched group plus joined records needing a year repair or
missing value. Missing/invalid years are imputed before the project design
level is assigned.

1. Normalize parcel keys by trimming, uppercasing, removing optional `SF`
   prefix and trailing `.0`, then zero-padding to seven digits. Keep the
   first assessor row per normalized key.
2. Use up to five nearest assessor-joined donor footprints in the same story
   band (1–3, 4–7, 8+) within 100 m; if none, search within 500 m. Distances
   are planar in EPSG:26910.
3. Impute year built using the median valid donor year rounded to an integer.
   Impute construction type and use definition by mode; ties resolve by
   nearest donor and then lexical order.
4. When near donors have no value for a field, use the same-story-band
   study-area median (year) or mode (categories). When there are no local
   donors, use those same study-area values. If a field still has no usable
   value, leave it missing and retain the audit flag; the CSM model only
   excludes a record if a required year, height, or story remains unusable.
5. Donor-imputed construction labels do not become explicit code mappings;
   they enter the deterministic inference tree and are flagged accordingly.

## Run results and sensitivity

Task 3 generated fragility rows for all 177,023 footprints in
`data/processed/building_fragility.parquet`, and 3,206 debris-link curves in
`data/processed/debris_fragility.parquet`. The direct-code sensitivity
products contain 6,985 buildings and 309 links in
`building_fragility_explicit.parquet` and `debris_fragility_explicit.parquet`.

Task 5 ran 30 realizations with seed 42. Across the matched scenario draws,
damaged building counts (p10/p50/p90) were 5,753 / 5,782 / 5,817 for
directly crosswalked material codes and 118,282 / 118,445 / 118,713 for the
full inventory. Debris-affected links were 11 / 15 / 18 and 170 / 181 / 189,
respectively. These are sampled fragility/debris outcomes, not deterministic
building damage tallies. The same comparison is written to
`outputs/damage_summary_report.md`.

The full-inventory modeled class counts are W1 116,545; W2 42,591; URM
8,463; C2 8,508; and S1 916 (177,023 total). These include inferred and
directly mapped assignments.

The bridge Task 2 run wrote 102 bridge-to-link rows for 100 unique bridges,
90 links, and 10 HWB6 proxy assignments. Task 5 wrote the p10/p50/p90 CSVs
and median map under `outputs/`.

### References

- [FEMA Hazus 6.1 Earthquake Model Technical Manual](https://www.fema.gov/sites/default/files/documents/fema_hazus-earthquake-model-technical-manual-6-1.pdf)
- [NHERI SimCenter DLML 3.2 release](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/releases/tag/v3.2)
- [DataSF secured property tax data documentation](https://www.sf.gov/resource--secured-property-tax-data)
- [SimCenter R2D Capacity Spectrum Method documentation](https://nheri-simcenter.github.io/R2D-Documentation/common/user_manual/usage/desktop/R2DTool/ANA.html)
