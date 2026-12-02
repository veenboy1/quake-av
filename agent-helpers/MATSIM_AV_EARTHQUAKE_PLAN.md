# MATSim Project Plan: Autonomous Vehicles + Earthquake Network Disruption

> **Audience:** a human or AI agent picking this up cold. Read "Handoff / Status" first, then the San Francisco handoff section, then the phase list.
> **Document status:** IMPLEMENTED. Phases 0-6 are built and tested (40/40). This file is the long-form plan + decision log + session history. For the operational verification checklist, read [`docs/verification-handoff.md`](../docs/verification-handoff.md); for the SF data, [`docs/san-francisco-network.md`](../docs/san-francisco-network.md); for the migration, [`scenarios/Simulation_SF/README.md`](../scenarios/Simulation_SF/README.md).

---

## 0. Handoff / Status

**Last updated:** 2026-11-04 (San Francisco Plan B migration, final 50 % AV run, verifier handoff docs written)
**Current state:** Phases 0-6 + AV routing-vision done on branch `av-earthquake` (**40/40 tests green, 60/60 sweep cells OK**). D1-D7 resolved. Two runnable scenarios:
- **Sioux Falls** — small benchmark (3,608 persons / 76 links, ~40 s per iteration), primary sweep network, sample damage + hospitals.
- **San Francisco** — large eqasim 1 % verification case (75,228 persons / 656,557 links / 841 transit lines, ~16.5 min and ~9.3 GB RAM for one iteration), Plan B (SF inputs + this repo's MATSim 2026 AV/earthquake runner, eqasim mode choice off).

The original eqasim `san_francisco_config.xml` and all SF `.xml.gz` inputs are preserved unchanged. The runnable SF config is `san_francisco_config-2026.xml`. Next action for a verifier: run `./mvnw test`, then the SF 50 % AV one-iteration smoke run; see `docs/verification-handoff.md`. Anaheim remains an optional future network, not the active next step.

### Progress tracker (update as you go)
- [x] Phase 0: Fork, build, run baseline (done 2026-10-08: branch `av-earthquake`, `RunAvEarthquake` + 1-iteration test green, MATSim 2026.0, JDK 25)
- [x] Phase 1: Add autonomous vehicles (done 2026-10-08: private AVs, `AvAssignment` + `AvSetup`, equil mix/full-AV runs green)
- [x] Phase 2: Swap in a literature-standard network (done 2026-10-13: Sioux Falls `network.xml` 24/76, `population-1pct.xml` 3,608 nested agents, `hospitals.csv` nodes 1/13/18, `config.xml` flow/storage 0.01, 1-iteration baseline green)
- [x] Phase 3: Mid-simulation earthquake disruption (done 2026-10-14: damage CSV → NetworkChangeEvents at `t_quake`, `--damageFile/--tQuake` flags, effective-closure semantics after zero-capacity proven to hang QSim; equil through-link 89 → 0 with mass conserved, Sioux Falls demo shifts verified)
- [x] Phase 4: Mid-simulation destination reassignment (done 2026-10-14: QuakeRedirector one-shot listener, D5 seeded splits, nearest-hospital/random/home/truncate rules, per-iteration redirect-log.csv; equil home/hospital/stay runs conserve arrivals with 0 stuck; Sioux Falls D5 demo verified to final activities)
- [x] Phase 5: AV penetration-rate sweep and comparison (done 2026-10-14: `scripts/run_sweep.sh` 60-cell grid, regime (b) with `docs/sweep-regime.md` advisor brief keeping (a) open, smoke-tested on equil)
- [x] Phase 6: Analysis, validation, write-up (done 2026-10-15: `analyze.py` + executed notebook + `sweep_compare.py`; 60/60 sweep OK, AV comparison in hand: hospital median 19.3→12.0 min, p90 156→31 min; write-up itself still open)
- [x] San Francisco large-network verification case (done 2026-11-04: eqasim 1 % inputs + `san_francisco_config-2026.xml`; Plan B with eqasim mode choice off; `AvSetup` fallback types + on-demand ids + `av`-only-on-car-links fixes; 50 % AV one-iteration run exit 0; 40/40 tests green)
- [ ] Phase 7 (optional future): second/third network — Anaheim (data staged + verified 2026-10-15, build not started; checklist below). Superseded as the immediate next step by the SF verification case.

### Decision log (fill in; each answer changes the implementation)
| # | Question | Decision | Date |
|---|----------|----------|------|
| D1 | AV type: **private AVs** (own car, higher capacity efficiency), **shared/on-demand AVs** (DRT-style fleet), or both? | **Private AVs first (Option A); DRT deferred** | 2026-10-08 |
| D2 | "Pause" meaning: **in-day event** at time `t_quake` (e.g. 08:30) within one mobsim run, or between iterations? (Plan assumes in-day.) | **In-day event at `t_quake` via QSim/MobsimListener hook** | 2026-10-08 |
| D3 | Which network? (see Phase 2 options) | **Sioux Falls; equil stays as dev smoke test. Raw data at `extra-data/SiouxFalls/` (gitignored, local only)** | 2026-10-08 |
| D4 | Format of the externally simulated earthquake damage (per-link damage states? full damaged network file? bridge failures only?) | **Per-link CSV contract → NetworkChangeEvents converter** | 2026-10-08 |
| D5 | Fraction of agents redirected, and split between hospital / home / other | **Home 0.60 (0.50 + 0.10 school, see note) / hospital 0.17 / stay-out 0.15 / other-random 0.08.** School deferred: no school locations in current networks; revisit when school facilities exist (then Home reverts to 0.50, school 0.10). Redirect + AV shares fully parameterized via CLI for re-runs. | 2026-10-14 |
| D6 | Penetration rates to sweep (suggest 0, 10, 25, 50, 75, 100 %) and number of random seeds | **Shares {0, 10, 25, 50, 75, 100}, 5 seeds default, configurable to 8+.** Sweep driver takes shares/seeds/D5-splits as arguments, not hardcoded. | 2026-10-14 |
| D7 | Population source (synthetic from OD matrix, existing scenario plans, etc.) | **Synthetic 1% OD sample (adjustable via `--sample`), home-work-home, 6-9am departures** | 2026-10-13 |

**D3 addendum (2026-11-04):** San Francisco was added as the large-network
verification case using the eqasim 1 % input data. Sioux Falls remains the fast
benchmark and the 60-cell sweep network. This does not change D3's original
Sioux Falls choice; it adds a second scenario.

---

## San Francisco handoff (Plan B, 2026-11-04)

The original eqasim San Francisco data was generated for **eqasim 1.2.1 /
MATSim 12 / Java 11** (files dated 2021-04-27). It cannot load in MATSim 2026
with its original config (`FastAStarLandmarks`, removed modules, old module
names). Rather than port eqasim (Plan A), we keep the input files and run them
with this repository's runner (**Plan B**), with **eqasim mode choice off**.

### Files

| File | Role |
|---|---|
| `scenarios/Simulation_SF/san_francisco_config.xml` | Original eqasim config. **Untouched; expected to fail on MATSim 2026.** |
| `scenarios/Simulation_SF/san_francisco_config-2026.xml` | Runnable MATSim 2026 config. |
| `scenarios/Simulation_SF/san_francisco_*.xml.gz` | Original eqasim inputs, unchanged (network, population, facilities, households, transit schedule/vehicles). |
| `scenarios/Simulation_SF/README.md` | Migration notes, exact config diff, code changes, run commands. |
| `docs/san-francisco-network.md` | Detailed network/population reference (counts, mode distribution, caveats). |
| `docs/verification-handoff.md` | Verification checklist + benign warnings. |

### What the scenario contains (verified in MATSim 2026)

75,228 persons, 27,192 households, 200,536 facilities, 294,405 nodes,
**656,557 links**, 841 transit lines, 23,374 stop facilities, 347,872 input
legs (`car` 171,810, `walk` 82,841, `car_passenger` 63,766, `pt` 29,455).
**634,703 links allow `car`** (car subnetwork: 634,703 links / 285,055 nodes);
**no link allows `truck`**. It is a 1 % sample, so
`flowCapacityFactor = storageCapacityFactor = 0.01` must stay.

### Config changes in the `-2026` file

- Removed `DiscreteModeChoice`, `eqasim`, `eqasim:calibration`, `ptCounts`,
  `JDEQSim` modules (not on this classpath / not used).
- Renamed modules: `controler→controller`, `strategy→replanning`,
  `planCalcScore→scoring`, `planscalcroute→routing`,
  `parallelEventHandling→eventsManager`, `TimeAllocationMutator→timeAllocationMutator`.
- `routingAlgorithmType`: `FastAStarLandmarks` → `SpeedyALT`.
- `routing.networkModes`: `car,car_passenger,truck` → `car,car_passenger`.
- `travelTimeCalculator.analyzedModes`: `car,truck,car_passenger` →
  `car,car_passenger`.
- Replanning: `BestScore` 0.9 / `ReRoute` 0.1, plan memory 5 (DMC removal needs
  multiple plans).
- `lastIteration` 30 → 10; output `./output-sf-1pct`.
- Kept transit enabled (`pt` legs are not filtered), kept 0.01 capacity factors,
  kept threads.

### Code changes in `AvSetup` (needed by SF)

1. **Fallback vehicle types** for every configured network/main mode. SF routes
   `car_passenger` but defines no such type; the fallback lets a 50 % AV run get
   past `PrepareForSim` (`Could not find requested vehicle type = car_passenger`).
2. **On-demand vehicle-type ids** (`carTypeId()` / `avTypeId()`) instead of
   static `Id` fields, avoiding MATSim's global `IdMap` cache-reset problem
   between runs/tests.
3. **`av` added only to links that already allow `car`.** Adding `av` to every
   link made the per-mode network include disconnected rail/ferry/bus-only
   links and MATSim aborted with
   `Network for mode 'av' has unreachable links and nodes`.

Tests: `AvSetupTest` gained the `car_passenger` fallback regression and
on-demand-id assertions; suite is **40/40 green**.

### Run commands

```sh
./mvnw -q -DskipTests package
JAR=matsim-example-project-0.0.1-SNAPSHOT.jar

# Baseline, one iteration
java -Xmx10g -cp $JAR org.matsim.project.RunAvEarthquake \
  --config scenarios/Simulation_SF/san_francisco_config-2026.xml \
  --output output-sf-1pct/baseline --lastIteration 0

# 50 % private AVs, one iteration
java -Xmx10g -cp $JAR org.matsim.project.RunAvEarthquake \
  --config scenarios/Simulation_SF/san_francisco_config-2026.xml \
  --output output-sf-1pct/av50 --lastIteration 0 \
  --avShare 0.5 --avSeed 42
```

### Verified final result (50 % AV, one iteration)

Exit 0. **37,787 / 75,228** AV persons (50.2 %); fallback `car_passenger` type
added; `SwissRailRaptor` preparation **740 s**; mobsim ~**120 s**; total
~**16.5 min**; peak RAM ~**9.3 GB** with `-Xmx10g`; output ~**804 MB**.
Mode shares over 294,120 trips: `av` 29.3 %, `car` 29.2 %, `car_passenger`
21.7 %, `pt` 3.7 %, `walk` 16.2 %. Completed-leg histogram: 256,290 legs
(`av` 64,717, `car` 64,801, `car_passenger` 59,927, `pt` 13,394, `walk` 53,451).

The previous failures (`Could not find requested vehicle type = truck`,
`... = car_passenger`, `Network for mode 'av' has unreachable links and nodes`)
are absent.

### Caveats / open items

- **No eqasim mode choice.** Mode shares are fixed by input plans; only
  re-routing is active.
- **`AvAssignment` ignores `carAvailability`/`hasLicense`.** Hash split only.
- **AVs use only car links** (rail/ferry/bus-only links are not AV-routable).
- **No SF damage CSV and no SF hospital CSV yet.** `--damageFile` must use SF
  link IDs; `--redirect` fails fast because default `--hospitals` is Sioux
  Falls.
- **No truck/freight** (no truck links).
- **SF is not part of the 60-cell sweep.** It is the large-network verification
  case; use `--lastIteration 0` for single-cell checks.
- **Runtime is transit-dominated**: ~12–14 min `SwissRailRaptor` prep per run,
  not a hang.

---

## Optional future: Anaheim second network (Phase 7 — NOT started)

> **Status 2026-11-04:** optional only. The active second network is now San
> Francisco (`scenarios/Simulation_SF/`), which is already runnable and is the
> verifier's large-network case. Do Anaheim only if a third network is wanted.

Adapt the Sioux Falls pipeline (`scenarios/siouxfalls/`) to Anaheim. Raw data
staged at `extra-data/Anaheim/` (gitignored, local only), verified 2026-10-15:

- `Anaheim_net.tntp`: **914 links, 416 nodes**, zones 1–38 are centroid nodes
  (`FIRST THRU NODE 39`), 118 links touch centroids (connectors in-network).
- **Units differ from Sioux Falls: length in FEET (×0.3048 → m)**, free-flow
  time explicitly in minutes, capacity 1,800–12,600 (median 5,400 → lanes
  `round(cap/2000)` = 1–6 still sane). Length ≠ fft here (varies per link) —
  freespeed = length_m / (fft_min × 60) is genuinely per-link.
- `Anaheim_trips.tntp`: 38×38 zones, **104,694.4 trips, 1,406 nonzero cells,
  1,117 fractional** (38 zeros = intra-zonal only). Max OD (4→2) 2,106.7.
- Nodes: NO `.tntp` node file — coords in `anaheim_nodes.geojson` (416 points,
  zones 1–38 included). `anaheim.geojson` = 914 link LineStrings (redundant
  with net.tntp; useful for maps). `Anaheim_flow.tntp` = UE solution for
  baseline validation (gap < 1e-15).

### Adaptation checklist (in order)

1. **Converter** (`SiouxFallsNetworkConverter`, currently TNTP-net + TNTP-node
   in, hardcoded ×1000 m): add a GeoJSON node reader (or generalize to
   "id→lon/lat map" input) + parameterize length-to-meters (0.3048 for feet).
   FFT-as-minutes, lanes≈cap/2000, `from_to` link IDs, equirectangular
   projection, `NetworkCleaner` all carry over. Output:
   `scenarios/anaheim/network.xml`. Sanity: 416 nodes / 914 links kept.
2. **Sampler** (`SiouxFallsPopulationGenerator`): OD parser already handles any
   zone IDs, BUT demands are fractional — replace `round()` with seeded
   probabilistic rounding (else small ODs vanish; ~hundreds of trips at stake).
   Keep nested draws. Suggest starting sample 1% (~1,047 agents) or 5%
   (~5,200); set flow/storage factors equal. Output:
   `scenarios/anaheim/population-*.xml`.
3. **Hospitals**: compute a new max-spread triple over the 416 nodes (Sioux
   Falls used 1/13/18; do NOT reuse) → `scenarios/anaheim/hospitals.csv`.
   Zone centroids are valid hospital nodes (they have coords + connectors).
4. **Config + smoke**: clone `scenarios/siouxfalls/config.xml` with Anaheim
   files + matching factors; 1-iteration run; extend `SiouxFallsScenarioTest`
   pattern (counts 416/914/~1,047). Then damage-sample + redirect smoke.
5. Generalize class names only if cheap (e.g. `TntpNetworkConverter`); do NOT
   refactor working Sioux Falls code speculatively — copy, adapt, test.

---

## 1. Starting point: what the repo is

Repo: `https://github.com/matsim-org/matsim-example-project` (fork it; work on a feature branch).

Observed from the repo page (as of 2026-10-08):
- Maven project with wrapper (`mvnw`, `mvnw.cmd`, `pom.xml`). **Java 25.** Uses the latest (pre-)release of MATSim by default, so **pin a specific MATSim version in `pom.xml`** for reproducibility.
- Layout: `src/` (Java), `scenarios/equil/` (tiny example scenario), `original-input-data/`, `test/input/org/matsim`, CI files.
- Build: `./mvnw clean package` produces `matsim-example-project-0.0.1-SNAPSHOT.jar`. Run with `java -jar <jar> run --config <path>`; `gui` and `help` commands also exist.
- It is a *library-usage* template: you write a `Controler`-based run class in `src/main/java/...` and add modules via Guice bindings.

Use `scenarios/equil` as a fast **smoke-test scenario** for every phase before scaling up.

---

## Phase 0: Fork, build, baseline

1. Fork on GitHub, clone, create branch `av-earthquake`.
2. Confirm JDK 25 is available; run `./mvnw clean package`.
3. Run the equil scenario with the stock config; confirm outputs appear (`output/`: `output_events.xml.gz`, `output_trips.csv.gz`, `modestats.csv`, `scorestats`, etc.).
4. Pin MATSim version in `pom.xml`; record it in the decision log.
5. Create a custom run class, e.g. `src/main/java/org/matsim/project/RunAvEarthquake.java`, that loads a config, builds a `Scenario`, creates a `Controler`, and runs. All later phases hook in here.
6. Add a project `docs/` or keep this file at repo root so it travels with the code.

**Done when:** baseline equil run reproduces from the custom run class and a unit/integration test runs it for 1 iteration.

---

## Phase 1: Add autonomous vehicles

MATSim has no single built-in "AV" switch; the approach depends on decision D1. Choose one, or implement both and compare.

### Option A: Private AVs (car mode with different vehicle characteristics)
Models AVs as privately owned cars whose main network effect is changed road capacity/behavior (literature typically uses a **flow-efficiency factor**; platooning/connected AVs raise it, early AVs may lower it).
- Define two **vehicle types** in a vehicles file: `car` (conventional) and `av`.
  - Set `passengerCarEquivalents`, `flowEfficiencyFactor` (e.g. >1 for capacity gain, <1 for conservative AVs), and optionally `maximumVelocity` on the `av` type.
- Configure the QSim to use per-person/per-mode vehicle types (`qsim.vehiclesSource` set to take vehicles from the vehicles file; verify the exact enum for your version), and assign each person a vehicle of type `av` or `car`.
- Scoring/mode choice: optionally give AVs different parameters (value of travel time, constants) via a separate mode (e.g. `av`) in `planCalcScore`/`scoring` and add it to `qsim.mainMode`, `changeMode`/`subtourModeChoice` modes, and network link `modes` attributes.
- Keep it simple first: AV = same mode `car`, different vehicle type, assigned by attribute. Add a separate mode only if you need mode choice between AV and conventional.

### Option B: Shared / on-demand AVs (DRT / DVRP)
Models a driverless fleet serving requests.
- Add Maven dependencies for contribs: `org.matsim.contrib:dvrp` and `org.matsim.contrib:drt` (same version as MATSim core).
- Config groups: `DvrpConfigGroup`, `MultiModeDrtConfigGroup` (with one `DrtConfigGroup`, mode e.g. `drt` or `av`). Use `DrtConfigs.adjustMultiModeDrtConfig(...)` as in the contrib's examples.
- Controler setup (pattern from the DRT contrib examples, e.g. `RunDrtExample`): `controler.addOverridingModule(new DvrpModule()); controler.addOverridingModule(new MultiModeDrtModule()); controler.configureQSimComponents(DvrpQSimComponents.activateAllModes(multiModeDrtConfig));`
- Provide a **fleet specification file** (vehicles with start link, capacity, service begin/end times). Fleet size is a key experimental parameter.
- Set `stopDuration`, `maxWaitTime`, `maxTravelTimeAlpha/Beta`, `rejectRequestIfMaxWaitOrTravelTimeViolated`, etc.
- Add the DRT mode to the network links' allowed `modes` and to `subtourModeChoice.modes` so agents can choose it.
- Use the contrib's own example scenario (Mielec, in `matsim-examples`) as a reference configuration.

### Alternative: ETH `av` extension
A separate AV extension exists (GitHub `matsim-eth/av`, by Sebastian Hörl). It is not part of MATSim core contribs; check whether it is maintained and compatible with your MATSim version before choosing it.

### Deliverables
- Run class wiring for the chosen option; config + input files for equil with AVs.
- A way to **designate which agents (or how many vehicles) are AV** via a single parameter (needed in Phase 5). Build this now: e.g. a `double avShare` + `long seed` that assigns person attribute `isAV` using `u_i < avShare`, where `u_i` is a per-person uniform random draw derived from `hash(personId, seed)`. This makes AV sets **nested across penetration rates** (everyone AV at 10% is also AV at 25%), which reduces variance in comparisons.
- Test: with `avShare = 0` results equal the baseline; with `avShare = 1` all trips use AV vehicles/mode.

**Done when:** equil runs with a mix of AV and conventional agents and output events show AV vehicles/mode in use.

---

## Phase 2: Network (own or literature-standard)

Pick based on D3. Common choices:

| Network | Size | Notes |
|---|---|---|
| Equil (in repo) | Tiny | Dev/testing only |
| **Sioux Falls** (TNTP benchmark) | 24 nodes / 76 links | Classic in traffic assignment and AV/evacuation papers; a MATSim version exists in MATSim's example scenarios (verify availability); small and fast, good for sweeps |
| Anaheim, Chicago Sketch, Winnipeg (TNTP) | 416 / 933 / 1,052 nodes | From the Transportation Networks for Research repo (TNTP format); need conversion |
| Berlin (open-berlin-scenario) | Large | Full MATSim scenario with population; heavy but realistic |
| Other open MATSim scenarios (Kelheim, Munich, etc.) | Medium-large | Check licenses |
| Own network from OSM | Any | Use MATSim's OSM network reader (`OsmNetworkReader`) or pt2matsim; needs cleaning |

### Tasks
1. Get the network into MATSim `network.xml` format. For TNTP data, write a converter: map free-flow time + length to `freespeed`, capacity to `capacity` (veh/h), set `permlanes`, and add `modes` (`car`, plus AV/DRT mode if Option B). Ensure units match (MATSim: meters, seconds, veh/h, m/s).
2. Run MATSim's network cleaner (`NetworkUtils.runNetworkCleaner`) so the network is strongly connected.
3. **Population/demand:** TNTP gives OD matrices, not plans. Write a generator that samples agents from the OD matrix with home-work-home (or similar) plans and departure-time distributions. Add **hospital facilities/activities** and home locations now (needed in Phase 4).
4. Sample size: if scaling the population, scale `flowCapacityFactor` and `storageCapacityFactor` consistently.
5. Create a facilities file including: homes, workplaces, **hospitals** (a handful, spatially spread), optionally shelters.
6. Calibrate/sanity check the baseline (no AVs, no earthquake): plausible link volumes, travel times, score convergence.

### Sioux Falls data notes (verified 2026-10-08; raw data in `extra-data/SiouxFalls/`, gitignored)
- Canonical source: `SiouxFalls_net.tntp` (76 links, nodes 1-24, no dup pairs, uniform BPR B=0.15/p=4, capacity 4,824-25,900, free-flow time = length in 2-10 units) + `SiouxFalls_trips.tntp` + `SiouxFalls_node.tntp` (lon/lat). `CSV-data/` files are redundant derivatives (same 360,600-trip total over 528 OD pairs; 24 absent pairs = implicit zeros). `SiouxFalls_flow.tntp` is a near-exact static UE solution (gap 3.9e-15) — use to validate the MATSim baseline. `SiouxFallsCoordinates.geojson` has 24 node points.
- Converter assumptions (proposed, not yet approved): length = TNTP length x 1 km; freespeed = length / (fft read as minutes); lanes ~= capacity/2000 (min 1); link IDs `from_to` (also the D4 damage-mapping key); `modes=car`; equirectangular-projected lon/lat coords; then `NetworkUtils.runNetworkCleaner`.
- Population: sample ~1% of 360,600 (3.6k agents, home-work-home, departures spread 6-9am) with `flowCapacityFactor = storageCapacityFactor = 0.01` (full capacities 4,800+ would show zero congestion at 1% demand). Sample fraction + departure profile feed D6/D7.
- No facilities/hospitals in data: synthesize (24 nodes as home/work zones + ~3 spread hospital nodes; needed for Phase 4).
- Housekeeping: `extra-data/` is gitignored, so built scenario must live in tracked `scenarios/siouxfalls/` with the raw TNTP documented as source.

**Done when:** a documented, reproducible script creates network + population + facilities, and a baseline run converges.

---

## Phase 3: Mid-simulation earthquake damage

### Key design insight
MATSim's QSim runs a whole day in one go and does **not** natively support replacing the network object mid-run. The idiomatic equivalents are:

1. **Time-variant network via `NetworkChangeEvent`s (recommended).** Model the damaged network as a set of events at time `t_quake` that change link `freespeed` and/or `flowCapacity` (and `lanes`). A **closed link** is represented by capacity ≈ 0 or removal of the allowed modes. MATSim supports this natively: `network.timeVariantNetwork = true` plus an `inputChangeEventsFile` (`NetworkChangeEventsParser` / `NetworkChangeEvent` API). Verify the closure semantics for your version (zero capacity vs. very small capacity vs. mode restriction) so vehicles do not deadlock or get stuck forever.
2. **True network swap** (new links/nodes missing) would require custom QSim surgery or splitting the run into two segments with state hand-off. Avoid unless the damage format forces it; document why if you go this way.

### Tasks
1. Obtain the externally simulated earthquake output (D4). Define the **interface contract**: a CSV/GeoJSON/XML with, per link ID (or per OSM/road segment): damage state, post-quake `freespeed` multiplier, `capacity` multiplier, closed flag. Document it in `docs/damage-format.md`.
2. Write a converter `DamageToNetworkChangeEvents`: reads the damage file and writes the change-events XML with `startTime = t_quake` (and optional recovery events at later times).
3. Make sure link IDs in the external simulation match MATSim link IDs (or provide a mapping table).
4. Configure within-iteration behavior:
   - Ensure routing uses time-dependent travel times (`TravelTimeCalculator` handles network changes; verify `travelTimeCalculator` settings).
   - Handle vehicles **on links at the moment of closure** (decide: they can finish traversal, are stopped, or are removed) and agents **stuck** (`qsim.stuckTime`, teleportation rules).
5. Need agents to react mid-day (reroute around damage) → this requires **within-day replanning** (Phase 4 shares this machinery). Without it, agents only adapt across iterations, which does not represent a surprise event.
6. Run Phase 3 first with damage only (no destination changes) on equil/Sioux Falls and verify congestion and rerouting visibly change after `t_quake`.

**Done when:** a run shows link flows/speeds changing at `t_quake` consistent with the damage file, and agents reroute.

---

## Phase 4: Destination reassignment at the pause

### Mechanism
Implement the "pause" as a **QSim hook at `t_quake`** rather than literally pausing the program: a `MobsimListener` (e.g. `MobsimBeforeSimStepListener`) that fires at the first sim step with `time >= t_quake`, and performs the changes. Use MATSim's **within-day replanning** facilities (contrib `withinday`, or the `WithinDayAgentUtils` / `ActivityEndRescheduler`-style helpers in core; verify what your version provides).

### Tasks
1. At `t_quake`, iterate over agents and randomly assign a status with seeded RNG (D5: home 0.60 / hospital 0.17 / stay-out 0.15 / other-random 0.08; all shares CLI-tunable):
   - 60 % → **go home** (reunite/shelter; includes the 10 % school share — no school
     locations exist in current networks, so school-age pickup is treated as home;
     split school back out when school facilities are added, see D5 note)
   - 17 % → **go to nearest hospital** (injured / seeking care)
   - 15 % → **stay out** (leave the traffic system: truncate remaining plan at `t_quake`, agent stays put)
   - 8 % → **other-random** (replan to a uniformly random network node, end day there)
   - remainder → unchanged
   (Optionally weight probabilities by distance to damage or by agent attributes.)
2. For each redirected agent, modify the **modifiable plan** at runtime:
   - Agent currently **in an activity:** end the current activity (reschedule end time), insert a new leg and activity at the destination (hospital/home facility or link).
   - Agent currently **en route (in a leg):** replace the remainder of the current leg with a new route to the new destination (replan current leg), then insert the new activity; drop or postpone the original future plan elements (decide and document: e.g. resume original plan after a hospital visit of duration `d`, or finish the day there).
   - Reset any cached plan/route state after editing (use the withinday utilities for cache resets).
3. **Routing:** compute routes on the *damaged* network using current (post-event) travel times, not free-flow times.
4. Define AV interactions explicitly:
   - Private AV: vehicle follows the agent's new route; a hospital trip must have parking/drop-off semantics (decide).
   - DRT/AV passengers: a rider currently on board or with a pending request needs a rule (finish ride, cancel request, new request to the new destination). Document it.
   - Decide whether AVs/fleet vehicles are also damaged or constrained.
5. Add hospital capacity (optional): count arrivals per hospital via events and log overflow; record arrival times.
6. Emit a **custom event or CSV log** of every redirect (agent ID, time, original destination, new destination, mode, AV flag). Needed for analysis.
7. Unit-test on equil: seeded run redirects the exact expected agent IDs; replans produce valid plans (no null routes, no stuck agents).

**Done when:** a run redirects a seeded random subset at `t_quake`, they reach hospital/home on the damaged network, and logs show it.

---

## Phase 5: Penetration-rate sweep

1. Parameterize the run class via CLI args or a small experiment config: `--avShare`, `--seed`, `--fleetSize` (if DRT), `--damageFile`, `--outputDir`.
2. Experiment grid (D6): AV share ∈ {0, 10, 25, 50, 75, 100} % × seeds (≥ 5–10) × scenario variants {no quake, quake}. Use nested AV assignment (Phase 1) and a **fixed seed for the redirect draw** so only AV share varies between compared runs.
3. Write a driver script (bash/Python/Maven exec) that launches runs, ideally in parallel, each to its own output directory named by parameters, e.g. `output/av{share}_seed{n}_{quake|noquake}/`.
4. Decide iteration regime: (a) equilibrate with N iterations pre-quake and evaluate the quake-day, or (b) run the full replanning loop with quake each iteration. Document the choice; (a) is usually cleaner for "surprise" events.
5. Keep outputs lean: disable unneeded output (e.g. write events only on the last iteration, `writeEventsInterval`).

**Done when:** the grid completes and every run directory contains events + trips + redirect logs.

---

## Phase 6: Analysis and validation

### Metrics to compute (per run, aggregated across seeds with CI)
- Mean/median **trip travel time** and delay, overall and post-quake.
- **Hospital-bound** trip travel times and arrival-time distributions (the main emergency-access metric).
- **Evacuation/return-home completion time** (time by which X % of redirected agents arrive).
- Network performance: link volumes and speeds, number of stuck/teleported agents, VKT, congestion on surviving links.
- AV-specific: AV share of VKT, empty-VKT (DRT), wait times and rejected requests (DRT).
- Mode shares (if mode choice enabled).

### Tools
- Read MATSim outputs (`output_trips.csv.gz`, `output_events.xml.gz`) with Python (pandas) or MATSim's `EventsManager` in Java. Make plots with matplotlib; optionally visualize in Simunto Via or OTFVis.

### Validation checklist
- [ ] `avShare = 0, no quake` equals baseline.
- [ ] `quake` with `avShare = 0` shows expected degradation.
- [ ] Mass conservation: every agent has a plan end state; count stuck/teleported agents.
- [ ] Results stable across seeds (report variance).
- [ ] Sensitivity to the AV flow-efficiency factor and to `t_quake`.

---

## Suggested repo layout

```
matsim-example-project/            (fork)
├── MATSIM_AV_EARTHQUAKE_PLAN.md   (this file; keep status section current)
├── docs/
│   └── damage-format.md           (external damage file contract)
├── scenarios/
│   ├── equil/                     (smoke tests)
│   └── <chosen-network>/          (network, facilities, population, vehicles, fleet, change events, config)
├── scripts/
│   ├── build_network.*            (TNTP/OSM -> MATSim)
│   ├── build_population.*         (OD -> plans, facilities incl. hospitals)
│   ├── damage_to_change_events.*  (external damage -> NetworkChangeEvents XML)
│   ├── run_sweep.*                (penetration x seed grid)
│   └── analyze.py
└── src/main/java/org/matsim/project/
    ├── RunAvEarthquake.java       (entry point, CLI params)
    ├── AvAssignment.java          (nested seeded AV designation)
    ├── EarthquakeEventListener.java  (t_quake hook: redirect agents)
    └── RedirectLogger.java        (events/CSV of redirects)
```

---

## Known risks / open technical questions

1. **No native mid-run network replacement.** Plan relies on `NetworkChangeEvent`s; confirm they can represent the externally simulated damage (closures, speed reductions). If the damage includes topological changes you cannot express this way, revisit.
2. **Applying network changes dynamically at runtime** (as opposed to pre-loaded change events) is possible only with custom code; pre-loading events at `t_quake` is the lowest-risk path.
3. **Within-day replanning API drift** across MATSim versions; copy patterns from the `withinday` contrib tests/examples matching the pinned version.
4. **Stuck vehicles/deadlock** on closed links; test closure semantics early on a small network.
5. **DRT + within-day replanning interplay** (requests already submitted when the destination changes) is non-trivial; consider restricting the first version to private AVs (Option A) and adding DRT later.
6. **Scale/runtime:** full-city scenarios with 6 penetration rates × many seeds may need a cluster; start on Sioux Falls.
7. **License** of any imported network/population data (the repo's README notes data files carry their own licenses).

## References to consult (verify current URLs/versions)
- MATSim user guide and book (matsim.org): QSim, time-variant networks, within-day replanning.
- `matsim-libs` repository `contribs/dvrp`, `contribs/drt`, `contribs/withinday` (examples and tests).
- TNTP repository "Transportation Networks for Research" (Sioux Falls, Anaheim, Chicago Sketch, etc.).
- `matsim-eth/av` (ETH AV extension).
- `matsim-org/matsim-example-project` README (build/run instructions).

---

## Instructions for the next agent

1. Read sections 0, the San Francisco handoff, and section 1. Check the decision log; D1-D7 are all resolved, so do not re-litigate them without the user.
2. For verification, use [`docs/verification-handoff.md`](../docs/verification-handoff.md) as the checklist: `./mvnw test` (40 tests), then the SF 50 % AV one-iteration smoke run. Use `docs/san-francisco-network.md` for the data facts.
3. Work phases in order; each phase has a "Done when" test. Prefer equil for dev, Sioux Falls for fast experiments, SF only for deliberate large-network verification.
4. After each working session, update the progress tracker, decision log, and add a dated "Session notes" entry below with what was done, what is broken, and the next concrete step.

### Session notes
- **2026-10-08:** Plan authored. Repo inspected (Java 25, Maven wrapper, `scenarios/equil`). No code written. Next step: Phase 0, then resolve D1-D4 with the user.
- **2026-10-08 (Phase 0 done):** Branch `av-earthquake` created from `master` (fork `veenboy1/quake-av`). JDK verified: Temurin 25.0.4.1. `pom.xml` pins MATSim `2026.0` (parent `matsim-all`); recorded here as the version decision. Added `src/main/java/org/matsim/project/RunAvEarthquake.java` (config -> Scenario -> Controler with `prepareConfig/prepareScenario/prepareControler` hooks, `--config/--output/--lastIteration` CLI) and `src/test/java/org/matsim/project/RunAvEarthquakeTest.java` (1-iteration equil smoke test asserting events/plans/trips outputs). Verified: `RunAvEarthquakeTest` green (1/1), `./mvnw clean package -DskipTests` green. Next: resolve D1-D4 with user before Phase 1.
- **2026-10-08 (D1-D4 resolved):** D1 = private AVs first, DRT deferred. D2 = in-day event at `t_quake`. D3 = Sioux Falls (equil = smoke test). D4 = per-link CSV damage contract. D5-D7 still TBD (redirect split, sweep grid, population source). Next: Phase 1 on equil (AvAssignment with nested `avShare` + seed, `av` vehicle type with flow-efficiency factor), then Phase 2 Sioux Falls converter/population.
- **2026-10-08 (Phase 1 done):** Implemented private AVs (Option A). New: `AvAssignment.java` (SplitMix64 seeded nested assignment, `isAV` person attribute), `AvSetup.java` (`car`/`av` vehicle types, per-person mode-to-type mapping consumed by `PrepareForSim`; `av` type carries `networkMode=car` + configurable flow-efficiency, default 2.0), `RunAvEarthquake` CLI `--avShare/--avSeed/--avFlowEfficiency` (share 0 = pure baseline). Verified against MATSim 2026.0 bytecode (`PrepareForSimImpl`, `PopulationAgentSource`, `VehicleSourceTest`): two fixes from failures — (1) `Random`-seeded draws correlate for sequential person IDs, replaced with SplitMix64; (2) must use mode-to-*type* person attributes, not mode-to-*vehicle-id* (PrepareForSim overwrites the latter), and every non-`car` type needs explicit `networkMode`. Tests: `AvAssignmentTest` 4/4, `AvSetupTest` 4/4, `RunAvEarthquakeAvTest` 2/2 (100% AV run: all vehicles type `av` in `output_allVehicles`; 25% run: real mix), full suite 12/12 green. Next: Phase 2 (Sioux Falls network + population + hospitals).
- **2026-10-08 (EOD, user logging off):** User added raw Sioux Falls data to `extra-data/SiouxFalls/`; inspected and verified (counts, totals, units, coords — see Phase 2 data notes). Verdict: complete and self-consistent, NOT directly loadable, converters still to build. Proposed converter/population/facilities plan to user; NO approval given yet — ask again at pickup. Repo state: branch `av-earthquake`, commits `c1eeb3f` (Phase 0) + `a67aa5e` (Phase 1), working tree clean, full suite 12/12 green. Open: D5-D7, Phase 2 build approval, `extra-data/`+`agent-helpers/` gitignored (plan + raw data local-only; built scenario must go in tracked `scenarios/`). Resume: confirm Phase 2 build, then TNTP converter + OD sampler + hospitals.
- **2026-10-13 (Phase 2 converter only, per user approval):** User approved converter-only split (population/hospitals deferred). Built `SiouxFallsNetworkConverter.java` (TNTP net+node parse, lengthx1000m, fft-as-minutes freespeed, capacity direct, lanes=max(1,round(cap/2000)), ids `from_to`, equirectangular nodes, `new NetworkCleaner().run()` — note `NetworkUtils.runNetworkCleaner` from plan does NOT exist in MATSim 2026.0). Generated tracked `scenarios/siouxfalls/network.xml` (24 nodes / 76 links, cleaner keeps all) + `scenarios/siouxfalls/README.md` (source + assumptions). Tests: `SiouxFallsNetworkConverterTest` 5/5 (synthetic counts/attrs/projection/reread + real-file 24/76 check), full suite 17/17 green. Next: population follow-up (OD sampler ~1% + facilities/hospitals + config) — needs D7 confirmation (sample fraction, departure profile, hospital nodes).
- **2026-10-13 (Phase 2 population, adjustable sample + hospitals):** User approved population build with adjustable rate for laptop/server/mini-server timing tests. Built `SiouxFallsPopulationGenerator.java` (`--sample` default 0.01, `--seed`, `--hospitalNodes`, `--od/--network/--plans/--hospitals`): nested sampling via `AvAssignment.drawUniform("o-d-i", seed) < sample`, home-work-home car plans, home end uniform 6-9am, work 8h. Generated `scenarios/siouxfalls/population-1pct.xml` (3,608 agents) + `hospitals.csv` (nodes 1,13,18 = max-spread triple, NW/SW/E). Verified: 0.1% run yields 360 agents and is an exact subset of the 1% run. Data correction: raw trips file has 576 cells / 48 explicit zeros (24 diagonal + 24 absent), i.e. 528 nonzero pairs — plan note saying "24 absent implicit zeros" was off. Tests: `SiouxFallsPopulationGeneratorTest` 6/6, full suite 23/23 green. Next: `config.xml` wiring network+population with flow/storage factors = sample, then D5-D7 + Phase 3.
- **2026-10-13 (Phase 2 config done):** Built `scenarios/siouxfalls/config.xml` (network + population-1pct, qsim flow/storage 0.01, h/w + hospital scoring, BestScore/ReRoute, 10 iters). Fixed one XML-comment `--` parse error. `SiouxFallsScenarioTest` 2/2 (factors + 24/76/3608 load check). End-to-end proof: 1-iteration baseline via `RunAvEarthquake` green in ~39 s wall on this laptop (3,608 agents). Full suite 25/25 green. Phase 2 DONE (converter + population + hospitals + config). Next: D5-D7 decisions, then Phase 3 quake damage.
- **2026-10-14 (D5-D6 resolved):** D5 = home 0.60 (0.50 + deferred school 0.10) / hospital 0.17 / stay-out 0.15 (truncate plan) / other-random 0.08 (random node); school split-out noted for when school facilities exist. D6 = shares {0,10,25,50,75,100}, 5 seeds default, all shares/seeds/D5-splits to be CLI args on the sweep driver. Clarifications confirmed via Q&A (truncate, random-node).
- **2026-10-14 (Phase 3 done):** Built `DamageToNetworkChangeEvents.java` (CSV → per-row events at `t_quake`, `--damage/--network/--output/--tQuake` CLI) + `docs/damage-format.md` contract + `RunAvEarthquake --damageFile/--tQuake` (in-memory attach; `prepareConfig` sets time-variant network — found via "Link is not timeVariant" error). LOAD-BEARING: true zero-capacity closures hang QSim irrecoverably (Sioux Falls: 1,607 trapped past hour 10,000; equil: 100/100 past hour 5,000; every stuck config incl. removal+600s). Also found closing a *destination* link vacuous (arrival on entry) — closure tests must hit through-links. Decision: effective closure (cap x0.02, speed x0.3), stuck handling stays default, true closures revisit with Phase 4 within-day rerouting. Tests: `DamageToNetworkChangeEventsTest` 6/6 (parse/unknown/values/roundtrip/config-flags/equil 89→0 + arrivals conserved + 0 stuck). Sioux Falls demo (`damage-sample.csv`): 8_9 10→2, 11_10 881→612, 10_11 1102→1023, pre-quake identical, 0 stuck, ~40 s. Full suite 31/31 green.
- **2026-10-14 (Phase 4 done):** Built `QuakeRedirector.java` (one-shot `MobsimBeforeSimStepListener` at `t_quake`: seeded D5 splits, home = first-h link, hospital = nearest hospital link, stay = truncate in place, random = seeded uniform link; in-activity reschedule + future-trip reroute, en-route handling below) + `RedirectLogger.java` (per-iteration `redirect-log.csv` with iteration column, cleared on iteration start) + `RedirectConfig.java` (validated shares) + `--redirect/--redirectSeed/--homeShare/--hospitalShare/--stayShare/--otherShare/--hospitals` flags (scoring auto-adds hospital/stay params). LOAD-BEARING x2: (1) trips have walk access/egress legs — the current leg is usually a GenericRoute teleport, not the car leg (found via DumpRoutes on experienced plans); teleport legs route from their end link, car legs splice via replicated `EditRoutes.spliceNewPathIntoOldRoute` (package-private upstream). Wholesale route replacement misaligns the driver link index and silently loses ~half of en-route agents (proven: equil arrivals 100 vs 200). (2) Guice JIT-disabled needs explicit `RedirectLogger` singleton binding; `runWithDamage` now passes explicit no-redirect (killed static leakage that broke AvTest ordering). Tests: `QuakeRedirectorTest` 6/6 (splits/config/all-home/all-hospital/all-stay with arrivals conserved + 0 stuck + all end in activities). Sioux Falls D5 demo: splits 59/17/15/9, 16_18 58→575, finals hospital 608/608 + home/random 2444/2444 + stay 555/556 (1 stuck). Full suite 37/37 green. Next: Phase 5 sweep driver.
- **2026-10-14 (AV-mode split, vision routing):** User asked whether AVs already plan on the damaged network while conventionals don't — they didn't (same mode, same router). Built Option 1: `AvSetup` assigns AV persons `av`-mode legs + `av` vehicles (networkMode av), links gain av at runtime, qsim mainModes + scoring av params + routing/analyzed modes auto-wired (baseline untouched at avShare=0). Routing asymmetry via STOCK machinery (design changed mid-build after evidence): `av` uses the default observed time-dependent router; in damage runs `car` travel times rebind to a pre-quake snapshot (`AvRouting` + `addTravelTimeBinding("car")` override). REJECTED approach documented: custom Dijkstra with `FreespeedTravelTimeAndDisutility` still saw damage (`getFreespeed(time)` applies events) AND diverged from baseline path choice even intact — custom routers discarded, default `NetworkRoutingProvider` kept for both modes. Tests: `AvSetupTest` 4/4 updated, new `AvRoutingTest` (mixed run, closed through-link: 0 AV routes touch it, conventional identical to no-damage). Sioux Falls demo (50/50, artery closure, post-quake departures): AV 656 vs car 761; cars invariant across damage sets (761/761), AV falls with severity (706→656) — rational margins at 1% demand. Full suite 38/38 green. Next: Phase 5 sweep driver.
- **2026-10-14 (Phase 5 done):** Approved regime (b), (a) kept open. Built `scripts/run_sweep.sh` (package-if-stale jar guard — stale Oct-8 jar would otherwise silently run old code; parallel `--jobs`, param-named cells, fixed AV/redirect seeds so only share varies, `cell-status.txt` + redirect-outcome summary table, `--hospitals` passthrough) + `docs/sweep-regime.md` (advisor-ready (a)-vs-(b) brief: definitions, what each measures, conventional-coincidence vs AV-difference, costs, recommendation). User Q answered in-thread: each iteration is one 24h day (10 iterations = same day equilibrating, not 10 days); single-day scope suffices for the 24h-post-disaster question. Test: `SweepDriverTest` mini-grid on equil (2 shares x 1 seed x both variants, 51 s). Full suite 39/39 green. Next: Phase 6 analysis — or launch the full 60-cell grid (~7 min/cell at 1%, parallelize). [Superseded: grid ran 2026-10-15, see next entry.]
- **2026-10-15 (sweep complete, 60/60 OK, 0 failed):** `scripts/sweep_compare.py` over all cells (`output/sweep/sweep-summary.csv` + `figures/sweep-av-share.png`). Post-quake median trip falls with AV share (quake 15.1→12.0 min, noquake 33.8→18.1); hospital median 19.3→12.0 min with p90 collapsing 156→31 min; completed quake trips rise 4,758→5,682; stuck 0 in all corner cells; redirect mixes identical across cells by design. Caveats: hospital median bumps at 10% (seed noise, n=5 — CIs not yet computed); quake trips run shorter than noquake because redirect truncates long commutes (compare within-variant only). Next: write-up; optional regime (a) + 8-seed runs.
- **2026-10-15 (logging off):** Rewrote root `README.md` for cold starts (research question → quickstart → flags → sweep → analysis → concepts → troubleshooting; IDE/license sections kept). Ran `scripts/sweep_compare.py` numbers into plan + README. Repo state: branch `av-earthquake`, 39/39 green, 60/60 sweep OK, large uncommitted working tree (all Phase 2-6 code, docs/, scripts/, scenarios/siouxfalls/, README — never committed; `extra-data/`+`agent-helpers/`+`output/` are gitignored by design, so commit everything else before stopping). User staged raw Anaheim TNTP in `extra-data/Anaheim/` and asked for it next: verified + documented in the "Optional future: Anaheim" block above (units feet, 914/416, fractional OD, GeoJSON nodes, 5-step checklist). Resume: Phase 7 step 1 (converter GeoJSON reader + feet factor) — now optional, since SF became the active second network on 2026-11-04.
- **2026-10-14 (Phase 6 scaffolding done):** `scripts/analyze.py` (readers for trips-zst/redirect-logs/streaming events + trip/hospital/completion/link-volume/mode metrics + plotters; two bugs caught against real equil schema: missing `@contextmanager`, `traveled_distance` time-parsing) + `scripts/analysis.ipynb` (6 display sections, cwd-robust paths, inline figures, executed headlessly via nbclient to `analysis-executed.ipynb` with 4 embedded PNGs). Demo grid `output/demo/{baseline,damage,quake}` (1%, 1 iter): 7,216/7,216/4,587 trips, D5 splits exact, hospital median 26 min / p90 202 min, artery −917 entries, 0 stuck everywhere. Gotcha fixed en route: shell-mangled multi-flag args silently ran baselines (sweep smoke's effect-assertions are the guard). Env note: installed pandas/matplotlib/zstandard/jupyter/nbclient via pip --user on system Python 3.9 — replicate on servers. Next: 60-cell sweep, then point the notebook at `output/sweep/` for full validation + write-up.
- **2026-11-04 (San Francisco Plan B migration):** Added `scenarios/Simulation_SF/` (eqasim SF 1 % inputs kept unchanged) and `san_francisco_config-2026.xml`, a MATSim 2026 port that removes eqasim/DMC and runs the inputs through `RunAvEarthquake`. Original `san_francisco_config.xml` left untouched. Data: 75,228 persons / 27,192 households / 200,536 facilities / 294,405 nodes / 656,557 links / 841 transit lines / 347,872 legs. First AV run failed on `Could not find requested vehicle type = truck` → removed `truck` from network/analyzed modes (no SF link allows truck) and added fallback vehicle types for every configured network/main mode (`car_passenger` needed). Then failed on `Network for mode 'av' has unreachable links and nodes` → `AvSetup` now adds `av` only to links that already allow `car`. Also moved vehicle-type ids to on-demand factories (`carTypeId()`/`avTypeId()`) to survive MATSim `IdMap` cache resets. Verified car/av subnet: 634,703 links / 285,055 nodes. Added `AvSetupTest` regression; suite 40/40 green.
- **2026-11-04 (final SF AV run + verifier handoff):** 50 % AV one-iteration run (`--lastIteration 0 --avShare 0.5 --avSeed 42`, `-Xmx10g`) exit 0: 37,787/75,228 AV persons, `SwissRailRaptor` 740 s, mobsim ~120 s, total ~16.5 min, peak RAM ~9.3 GB, output ~804 MB. Mode shares over 294,120 trips: `av` 29.3 %, `car` 29.2 %, `car_passenger` 21.7 %, `pt` 3.7 %, `walk` 16.2 %; completed legs 256,290. Wrote `docs/san-francisco-network.md` (full network/population reference), `docs/verification-handoff.md` (commands, expected numbers, benign warnings, limitations), updated root `README.md`, `scenarios/Simulation_SF/README.md`, `scenarios/siouxfalls/README.md`, `docs/damage-format.md`, `docs/sweep-regime.md`. Next: verifier runs `./mvnw test` + SF smoke; open items are SF damage/hospital CSVs and optional regime (a).
