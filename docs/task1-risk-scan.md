# Task 1 — Implementation Risk Scan (read-only)

**Date:** 2026-11-10
**Branch:** `av-earthquake`
**Scope:** correctness, reproducibility, scientific interpretation, and operational failure modes of the MATSim AV/earthquake implementation and scripts.
**Out of scope:** earthquake hazard generation assumptions (input data is taken as given).
**Status of this document:** audit only. No production code was changed by this task. This document is the only deliverable.

**Current-status note (2026-12-03):** This audit predates preparation of the
seismic source layers and clipped study inputs. For their current paths, CRS,
implementation status, and remaining tasks, use
[`docs/seismic-pipeline-handoff.md`](seismic-pipeline-handoff.md). The audit's
statements about no generated SF damage CSV and no SF hospital CSV remain
current.

**Bottom line:** the repository is **not yet ready for a valid San Francisco damage/AV comparison**. Two confirmed redirect defects break the SF path (activity-type mismatch and departure timing), the AV-share comparison changes the routing regime at `avShare = 0`, and the hospital metric does not measure verified hospital arrival. In addition, no SF damage CSV or SF hospital CSV exists. Existing `output/sweep` results are dated 2026-10-14 and are illustrative only; they are not fresh SF damage/AV results.

---

## 1. Severity legend

| Severity | Meaning |
|---|---|
| **Critical** | Invalidates a headline result or makes the intended SF comparison impossible to run correctly. |
| **High** | Materially biases a core metric or can silently corrupt a run. Fix before publication. |
| **Medium** | Degrades interpretability, reproducibility, or operational robustness. Fix before the comparison is trusted. |
| **Low** | Misleading logs/docs or latent edge case. Fix when touching the area. |

---

## 2. Confirmed defects

### R1 — Critical — SF activity-type mismatch breaks `home` and `random` redirects

**Evidence**

- `QuakeRedirector.redirect` writes the activity type `"h"` for both home and random outcomes and only searches for `"h"` when resolving home:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:145-146` (`actType = "h"`; `homeLinkOf(...)`)
  - `src/main/java/org/matsim/project/QuakeRedirector.java:157` (`actType = "h"` for random)
  - `src/main/java/org/matsim/project/QuakeRedirector.java:289-296` (`homeLinkOf` matches only `act.getType().equals("h")`)
- The SF population uses `home`, not `h`:
  ```
  $ gzcat scenarios/Simulation_SF/san_francisco_population.xml.gz \
      | grep -o '<activity type="[^"]*"' | sort | uniq -c | sort -rn | head
   175175 <activity type="home"
    57855 <activity type="other"
    53752 <activity type="pt interaction"
    53273 <activity type="leisure"
    31449 <activity type="work"
    27745 <activity type="shop"
    13474 <activity type="education"
    10377 <activity type="business"
  ```
- The SF scoring config defines `home` and `work`, not `h`:
  - `scenarios/Simulation_SF/san_francisco_config-2026.xml:245` (`activityType home`)
  - `scenarios/Simulation_SF/san_francisco_config-2026.xml:257` (`activityType work`)
- `RunAvEarthquake.prepareConfig` adds scoring entries only for `hospital` and `stay`, not `h`:
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:234-239`
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:242-248`

**Impact**

- A `home` outcome in SF finds no `h` activity and falls back to the agent's *current* link (`homeLinkOf` fallback at line 295). An agent redirected while at work is sent to the work link and logged as `home`. The headline “went home after the quake” claim is not measured.
- A `random` outcome creates an `h` activity in an SF plan. That type has no scoring parameters in the SF config, so post-mobsim scoring is at best inconsistent and may fail; this is not caught by the current tests because they run on the Sioux Falls/equil fixtures.
- The SF redirect path is therefore not scientifically runnable today, independently of the missing SF data.

**Owner / action:** Simulation code. Make the home/random activity type configurable or resolve the population's actual home type (e.g. accept `h` and `home`). Add a regression test that loads the SF population (or a small SF-style fixture) and asserts the redirect destination is a `home` activity link, not the fallback. Re-run one SF redirect smoke test before any analysis.

---

### R2 — Critical — In-activity redirects do not depart at `t_quake`

**Evidence**

- `QuakeRedirector.redirect` modifies the current activity end time and then calls MATSim in this order:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:182-187` (final activity branch)
  - `src/main/java/org/matsim/project/QuakeRedirector.java:197-200` (mid-plan activity branch)
  ```
  current.setEndTime(now);
  WithinDayAgentUtils.rescheduleActivityEnd(agent, mobsim);
  WithinDayAgentUtils.resetCaches(agent);
  ```
- MATSim 2026 semantics:
  - `BasicPlanAgentImpl.resetCaches()` recomputes `activityEndTime` from the *modified plan*: `~/.m2/.../matsim-2026.0-sources.jar` → `org/matsim/core/mobsim/qsim/agents/BasicPlanAgentImpl.java:214-218`.
  - `ActivityEngineDefaultImpl.rescheduleActivityEnd(...)` reads `agent.getActivityEndTime()` to re-queue the agent: `.../ActivityEngineDefaultImpl.java:176-183`.
- Because `rescheduleActivityEnd` runs **before** `resetCaches`, QSim re-queues the agent using the **stale cached** activity end time. `resetCaches` then updates the agent's field, but the QSim queue entry is already built, so the agent still leaves at its original end time.
- Fresh equil redirect check at `--tQuake 21660`: redirects were logged at `t = 21660`, but the redirected agents departed at the original afternoon activity end (about 14:23), not at the quake time.
- Existing sweep evidence shows the same pattern: hospital cohorts have 608 agents at every AV share, but only 290 / 326 / 444 post-quake-departing trips at 0% / 50% / 100% AV; 187 / 223 / 341 depart at 14:23.

**Impact**

- The single most important behavioral response in the experiment — “agents leave their current activity immediately after the quake” — is not actually implemented for in-activity agents.
- Hospital access, post-quake travel time, and completion metrics are all measured on the wrong departure cohort.
- The redirect log records `time = t_quake`, hiding the error from naive log analysis.

**Owner / action:** Simulation code. Call `resetCaches` **before** `rescheduleActivityEnd` (so the rescheduler sees the updated end time), or otherwise invalidate the cached end time before re-queuing. Add a regression test that asserts the next `ActivityEndEvent` after a redirect occurs at `t_quake` (within one time step). Re-run the equil check and one SF smoke test.

---

### R3 — High — The conventional-car routing regime changes at the `avShare = 0` boundary

**Evidence**

- AV setup and `AvRouting.install` are gated on `avShare > 0`:
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:193` (config changes)
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:251-253` (`AvSetup.setup`)
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:268-270` (`AvRouting.install(controler, damageFile != null)`)
- `AvRouting.install` rebinds conventional `car` routing to a pre-quake snapshot, but only when damage is present:
  - `src/main/java/org/matsim/project/AvRouting.java:57-65`
  - `src/main/java/org/matsim/project/AvRouting.java:68-74`

**Impact**

- At `avShare = 0` with damage, `AvRouting.install` is never called, so conventional cars route on the **damaged/observed** network.
- At `avShare > 0` with damage, conventional cars route on the **pre-quake snapshot** (blind to damage).
- The 0% cell therefore differs from every other AV-share cell by more than the AV share: it also changes the information regime for conventional drivers. Any monotonic “AV share improves outcomes” curve is confounded at its left endpoint, which is exactly the baseline used for comparison.
- This is a design decision in intent (“conventional drivers route damage-blind”) but a defect in implementation because the decision is not applied consistently at 0%.

**Owner / action:** Simulation code + model owner. Install blind conventional routing whenever `damageFile != null`, regardless of `avShare`, so the 0% baseline uses the same information regime. Alternatively, make “blind vs observed” an explicit experiment factor and run both regimes at every share. Document the chosen baseline.

---

### R4 — High — Duplicate damage rows crash MATSim at runtime

**Evidence**

- `DamageToNetworkChangeEvents.parseDamageFile` accepts every row and does not de-duplicate by link:
  - `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java:58-87`
- `toEvents` emits one `NetworkChangeEvent` per row at the same `tQuake`:
  - `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java:98-121`
- Reproduced in a targeted harness with two rows for the same link:
  ```
  java.lang.RuntimeException: Expected number of change events (2) differs
  from the number of events found (1)!
      at ...VariableIntervalTimeVariantAttribute.recalc(...)
  ```
- The damage-format doc describes the contract but not this duplicate-row constraint:
  - `docs/damage-format.md:10-27`

**Impact**

- A realistic SF damage file that lists a link twice (multiple damage reports, overlapping segments, or joined hazard outputs) will abort the run after startup. Because this happens inside MATSim's time-variant network bookkeeping, the error message does not point at the duplicate input row.
- This is a likely operational failure for any externally produced SF damage CSV.

**Owner / action:** Data/parser code. De-duplicate by `link_id` with an explicit rule (last row wins, sum, or fail fast with line numbers) and validate that at most one event exists per link per time. Add a unit test for duplicates. Document the rule in `docs/damage-format.md`.

---

### R5 — High — The “hospital” metric is not verified hospital arrival and has biased denominators

**Evidence**

- `hospital_trip_stats` selects agents with a successful `hospital` redirect and then keeps **every trip** by those agents with `dep_time_s >= t_quake`:
  - `scripts/analyze.py:145-160`
  ```
  agents = set(redirect_log.loc[redirect_log["outcome"] == "hospital", "agent_id"])
  trips = trips[trips["person"].isin(agents) & (trips["dep_time_s"] >= t_quake)]
  ```
- There is no destination/facility filter and no check that the trip ended at a hospital link.
- En-route hospital redirects are dropped entirely because their current trip departed before `t_quake`; only in-activity redirects contribute.
- `plot_hospital_arrivals` uses the same selection and plots travel time, not arrival time:
  - `scripts/analyze.py:218-225`

**Impact**

- The metric counts any post-quake trip by a hospital-redirected agent, including a later return home or a non-hospital leg. It is a travel-time distribution for a selected cohort, not hospital access.
- The cohort is selected on **successful redirect**, so agents whose redirect failed (see R9) are silently excluded. Hospital outcome counts and hospital travel times then share a selection bias.
- The denominator changes with AV share and with the R2 timing bug, so the 0/50/100% comparison is not like-for-like.

**Owner / action:** Analysis code. Join trips to the hospital link set, require `arrival` at a hospital link after `t_quake`, and report both:
1. redirect-to-hospital success rate over all hospital-assigned agents, and
2. verified arrival rate and arrival-time distribution over the assigned cohort.
Keep en-route redirects in the denominator. Add a unit test with a synthetic trips table.

---

### R6 — High — Redirect log is overwritten every iteration; analysis reads final-iteration outputs, not the surprise day

**Evidence**

- `RedirectLogger.notifyIterationStarts` clears the row buffer; `notifyMobsimBeforeCleanup` writes `redirect-log.csv` fresh each iteration:
  - `src/main/java/org/matsim/project/RedirectLogger.java:56-60`
  - `src/main/java/org/matsim/project/RedirectLogger.java:63-80`
- `analyze.read_trips` reads the root `output_trips.csv`, which is the final iteration:
  - `scripts/analyze.py:67-76`
- `sweep_compare.py` uses those root metrics:
  - `scripts/sweep_compare.py:40-47`
- `docs/sweep-regime.md` claims per-iteration redirect logs isolate iteration 0 as the surprise day:
  - `docs/sweep-regime.md:56`
  - `docs/sweep-regime.md:71`
- Existing artifact: `output/sweep/av0_seed1_quake/redirect-log.csv` contains only iteration 10, while `ITERS/it.0/0.trips.csv.zst` exists but is unused.

**Impact**

- The “surprise day” interpretation in `docs/sweep-regime.md` is not supported by the artifacts: the saved redirect log is the last iteration, and root trips are the last iteration.
- Re-running with a different iteration count changes which iteration is analyzed. Results are not reproducible across iteration settings.
- The iteration-0 outputs are present on disk for some runs but not used, so the analysis currently answers a different question than the one documented.

**Owner / action:** Analysis code + logging. Either (a) write one log per iteration (`redirect-log-it.N.csv`) and have analysis take an explicit iteration, or (b) analyze `ITERS/it.0/...` explicitly for the surprise day. Make the iteration an explicit CLI argument, not an implicit “root file” convention. Correct `docs/sweep-regime.md` once the behavior is fixed.

---

### R7 — High — No SF damage CSV and no SF hospital CSV exist; the SF comparison cannot be run

**Evidence**

- `scenarios/Simulation_SF/` contains only the population, network, facilities, households, transit files, configs, and README. There is no `*damage*.csv` and no `*hospital*.csv`.
- The SF README states this explicitly:
  - `scenarios/Simulation_SF/README.md:288-292` (“No San Francisco damage or hospital files yet.”)
- The default hospital path is Sioux Falls:
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:45`
- `parseHospitalLinks` fails fast if the file is missing or has no hospitals:
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:293-314`

**Impact**

- There is no valid SF damage/AV comparison to report today. Any claim about SF earthquake response would be based on a different scenario or on unrun code.
- Passing the Sioux Falls hospital CSV to the SF config fails on unknown link IDs, as the README notes.

**Owner / action:** Scenario/data owner. Produce an SF damage CSV on SF link IDs (following `docs/damage-format.md`, with the R4 duplicate constraint resolved) and an SF hospital CSV (`hospital_id,node,link,x,y`) whose links allow `car`. Then run one SF `--lastIteration 0` smoke test with `--damageFile`, `--redirect`, `--tQuake`, and `--hospitals` and verify departures at `t_quake` (R2) before scaling up.

---

### R8 — Medium — Redirect forces walk/PT/passenger agents onto `car`/`av` routing

**Evidence**

- The routing mode is chosen only from AV status, ignoring the agent's current or planned mode:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:169-172`
  ```
  String routingMode = isAv ? AvSetup.AV_MODE : AvSetup.CAR_MODE;
  ```
- The new trip is produced by `router.calcRoute(routingMode, ...)` in all three branches:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:189-192`
  - `src/main/java/org/matsim/project/QuakeRedirector.java:216-219`
  - `src/main/java/org/matsim/project/QuakeRedirector.java:243-246`
- SF input mode shares include substantial `walk`, `pt`, and `car_passenger` legs:
  - `scenarios/Simulation_SF/README.md:73-80`

**Impact**

- A walking or transit agent redirected after the quake is given a car/AV leg without a car, without a driver, and without mode-choice support. This creates an unphysical mode switch, may fail at QSim vehicle handling, and changes mode shares as a side effect of the redirect.
- Comparisons of “AV vs conventional” are then partly comparisons of “who was forcibly motorized”, not of AV technology.

**Owner / action:** Simulation code + model owner. Decide explicitly whether non-car agents are redirected at all. If yes, preserve a feasible mode (walk/PT) or give them a passenger/AV service with a defined vehicle. If not, exclude them and report the excluded share. Log the original mode and the post-redirect mode separately.

---

### R9 — Medium — Destination links are not checked for car access; redirect failures are swallowed

**Evidence**

- The random destination is drawn uniformly from **all** network links, not just car-accessible links:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:96-97` (all links, sorted)
  - `src/main/java/org/matsim/project/QuakeRedirector.java:156-160` (random pick)
- The hospital destination is the Euclidean-nearest configured hospital link, with no car-access check:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:298-307`
- Redirect exceptions are caught and only logged at `warn`; they are not recorded as an outcome:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:116-121`

**Impact**

- In SF, where rail/ferry/bus-only links are a large fraction of the 656,557 links, a uniform random draw will often select a link that does not allow `car`. The subsequent car route can fail or produce an invalid plan.
- Because failures are swallowed and not counted, `redirect-log.csv` contains only successes. Outcome shares in analysis are conditional on success, not assignment, so they cannot be interpreted as the configured 60/17/15/8 split.
- Nearest-hospital selection can pick a hospital link that is unreachable by car.

**Owner / action:** Simulation code. Build the random pool from car-accessible links only (or the mode-appropriate subnetwork), validate hospital links at load time, and log a `failed` outcome with a reason. Report assignment vs success vs failure counts separately.

---

### R10 — Medium — Damage parser silently drops the first data row when the header is missing, and silently treats `closed=1` as `false`

**Evidence**

- The parser unconditionally starts at index 1, assuming a header:
  - `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java:64`
- `Boolean.parseBoolean` returns `false` for `"1"` (and for any token other than `"true"`, case-insensitive):
  - `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java:75`
- Targeted harness observations:
  - no-header file: first data row silently dropped;
  - `closed=1`: parsed as `false`, so the link receives graded factors (or fails validation) instead of effective closure.
- The documented contract says `closed` is `true`/`false`, but external SF damage exports commonly use `0/1`:
  - `docs/damage-format.md:10`, `docs/damage-format.md:23`

**Impact**

- A headerless or `0/1`-style SF damage file is accepted with silent semantic corruption: damage is under-applied, and the run looks successful.
- This is especially dangerous because the parser's other validation (factors in `(0,1]`) can make a misread closure row fail with a confusing message, or pass with the wrong meaning.

**Owner / action:** Data/parser code. Require an exact header (fail if absent), accept only `true/false/0/1` for `closed`, and fail on unknown tokens. Add tests for missing header, `closed=1`, `closed=0`, and BOM/whitespace. Document accepted encodings.

---

### R11 — Medium — Sweep driver always exits 0 and has no per-cell timeout

**Evidence**

- `run_cell` records `OK`/`FAIL` based only on the Java process exit code:
  - `scripts/run_sweep.sh:91-95`
- After all cells, the script prints a summary and the failures, but never propagates a nonzero exit status:
  - `scripts/run_sweep.sh:110-126`
- No `timeout`/watchdog wraps a cell.

**Impact**

- CI, `&&` chains, and downstream automation treat a sweep with failed cells as successful. A partially completed experiment can be analyzed as if complete.
- A hung iteration (e.g. a stuck agent or a long SF initialization) blocks the whole sweep indefinitely; with `--jobs 4`, one hang can stall the batch.
- `cell-status.txt` records only process exit, not “output present and non-empty” or “expected iteration count reached”, so a run that exits 0 with incomplete outputs is marked `OK`.

**Owner / action:** Scripts. Exit nonzero if any cell failed, add a configurable per-cell timeout, and validate expected artifacts (trips/events/log for the requested iteration) before writing `OK`. Make the analysis refuse cells without an `OK` artifact.

---

### R12 — Medium — Analysis hardcodes quake time and grid; sweep defaults are Sioux Falls-specific

**Evidence**

- `sweep_compare.py` hardcodes `T_QUAKE = 8.5 * 3600`, the share grid, and the seed grid:
  - `scripts/sweep_compare.py:23-28`
- `analyze.py` defaults `t_quake` to `8.5 * 3600` in several functions:
  - `scripts/analyze.py:145`, `scripts/analyze.py:173`, `scripts/analyze.py:186`, `scripts/analyze.py:218`
- `run_sweep.sh` defaults to the Sioux Falls config, damage, hospitals, and `TQUAKE=30600`:
  - `scripts/run_sweep.sh:32-40`
- The sweep usage says redirect splits can be overridden “by editing CELLS below”, but no `CELLS` variable or split options exist:
  - `scripts/run_sweep.sh:25`
  - grep finds no `CELLS`, `homeShare`, `hospitalShare`, `stayShare`, or `otherShare` in the script.

**Impact**

- Running the same analysis on an SF sweep with a different `tQuake` silently uses the wrong split point.
- The share/seed grid in the plot is disconnected from the actual sweep invocation; adding a share or seed requires editing analysis code.
- Redirect splits cannot be changed through the documented sweep interface, so a sensitivity run requires manual edits and may be mislabeled.

**Owner / action:** Scripts. Pass `tQuake`, shares, seeds, and redirect splits from the sweep into a machine-readable manifest (e.g. `sweep-manifest.json`) and have analysis read it. Remove or implement the `CELLS` reference. Default to fail-fast when the run directory does not match the requested grid.

---

### R13 — Medium — “Seeds” are AV-assignment seeds, not MATSim replication seeds

**Evidence**

- `--avSeed` is passed only to `AvAssignment`, which hashes person IDs:
  - `src/main/java/org/matsim/project/AvAssignment.java:27-40`
  - `src/main/java/org/matsim/project/AvSetup.java:126-127`
- `RunAvEarthquake` never sets `config.global().setRandomSeed(...)` or `config.controller().setSeed(...)` from `avSeed`.
- The sweep comment describes seeds as AV-assignment seeds, fixed across shares:
  - `scripts/run_sweep.sh:7-9`
- Consequence: at `avShare = 0` and `avShare = 1`, every seed produces the same AV set, so seed-to-seed variation is zero unless other stochastic components differ.

**Impact**

- The five “seeds” do not create independent replications of MATSim's stochastic processes. Error bars/seed aggregation at the endpoints are misleading, and the analysis cannot distinguish AV-assignment uncertainty from simulation noise.
- If the intent is replication, the current design understates run-to-run variability.

**Owner / action:** Model owner + simulation code. Decide whether seeds are (a) AV-assignment only (then report them as such and do not treat them as replications), or (b) full replications (then set MATSim's global/controller seed too and document it). In either case, label the column `avSeed`, not `seed`, in outputs and plots.

---

### R14 — Low — Iteration semantics are off by one, and SF write intervals leave most iterations without outputs

**Evidence**

- `--lastIteration N` is passed directly to `config.controller().setLastIteration(N)`:
  - `src/main/java/org/matsim/project/RunAvEarthquake.java:174-175`
  - MATSim runs iterations `0..N` inclusive, so `--lastIteration 10` produces **11** iterations.
- The sweep exposes the option as `--iterations <n>` with default 10:
  - `scripts/run_sweep.sh:17`, `scripts/run_sweep.sh:51`
  - `scripts/run_sweep.sh:86`
- SF writes trips/events/plans only when `iteration % 10 == 0`:
  - `scenarios/Simulation_SF/san_francisco_config-2026.xml:48`, `:50`, `:54`

**Impact**

- A user asking for “10 iterations” gets 11. With the SF config, only iterations 0 and 10 have trips/events/plans; requesting iteration 5 produces no analyzable output.
- Combined with R6, the only usable surprise-day output is `ITERS/it.0/...`, which the analysis does not read.

**Owner / action:** Scripts + docs. Rename to `--lastIteration` everywhere (or subtract one internally for `--iterations`), state the inclusive range, and make output availability explicit. For SF experiments that need intermediate iterations, set write intervals to 1 or analyze iteration 0/10 only.

---

### R15 — Low — Redirect log time/mode semantics are misleading

**Evidence**

- The log always records `now`, i.e. `t_quake`, even when the agent actually departs later (R2):
  - `src/main/java/org/matsim/project/QuakeRedirector.java:259-261`
- `modeOf` returns the first `Leg` after the current element, which can be a walk access/egress leg rather than the main car/AV leg:
  - `src/main/java/org/matsim/project/QuakeRedirector.java:265-269`
- Fresh equil redirect at `--tQuake 21660` logged `mode=walk` even though the inserted trip's main leg was `car`.

**Impact**

- A reader of `redirect-log.csv` concludes the agent departed at the quake time and used the logged mode. Neither is reliably true.
- Mode-specific outcome analysis (e.g. “AVs redirect by car, conventional by walk”) is invalid.

**Owner / action:** Logging. Record the actual next `ActivityEndEvent` time (join from events) or clearly label the field `redirect_time`; record the main network leg mode separately from access mode. Add a `departure_time` column populated after the fact or from the event stream.

---

## 3. Modeling assumptions and design decisions (not defects)

These are explicit choices in the repo. They should be stated in the paper and either defended or varied; they are not code bugs.

| ID | Assumption / decision | Evidence | Why it matters |
|---|---|---|---|
| A1 | AV assignment is a hash split of persons, independent of `carAvailability`/`hasLicense`. | `src/main/java/org/matsim/project/AvAssignment.java:27-40`; `scenarios/Simulation_SF/README.md:281-283` | AVs may be assigned to non-drivers. Documented SF caveat. |
| A2 | Conventional drivers route blind to damage (pre-quake snapshot) when AVs are present. | `src/main/java/org/matsim/project/AvRouting.java:17-25`, `:57-74` | Intended asymmetry; implementation boundary is R3. |
| A3 | Damage is modeled as effective closure (`capacity × 0.02`, `freespeed × 0.3`), not hard closure. | `docs/damage-format.md:27`; `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java:37`, `:107-111` | Avoids trapped vehicles/mass-conservation issues; must be stated as a modeling choice. |
| A4 | The redirect is one-shot at `t_quake` with fixed cumulative shares (60/17/15/8 defaults), and the remainder stays on-plan. | `src/main/java/org/matsim/project/RedirectConfig.java:20-27`; `QuakeRedirector.java:88-121` | The “outcome” is an assignment, not a behavioral model. |
| A5 | SF has no mode choice; input mode shares are fixed and replanning only re-routes. | `scenarios/Simulation_SF/README.md:37-41`, `:279-280` | AV effects are routing/assignment effects, not mode-choice effects. |
| A6 | `avFlowEfficiencyFactor` (default 2.0) scales AV flow capacity; other AV behavior is identical to car. | `src/main/java/org/matsim/project/RunAvEarthquake.java:32`, `:36`; `AvSetup` | The AV scenario is a capacity/flow assumption, not an autonomous-driving behavior model. |
| A7 | Hospitals are chosen by Euclidean nearest link from the current link. | `src/main/java/org/matsim/project/QuakeRedirector.java:298-307` | Does not account for travel time, capacity, or car access (R9). |
| A8 | A successful redirect is defined by plan mutation not throwing; failures are warnings. | `src/main/java/org/matsim/project/QuakeRedirector.java:116-121` | Makes the success denominator implicit (R9). |

---

## 4. Questions for the model owner

1. **Baseline information regime:** Should the 0% AV baseline route on the damaged network or on the pre-quake snapshot? (R3 currently makes 0% different from all other shares.)
2. **Non-car agents:** Are walk/PT/passenger agents supposed to be redirected at all? If yes, what vehicle/mode do they use? If no, what share of the population is excluded, and how is that reported? (R8)
3. **Hospital outcome:** Is the target metric (a) share of assigned agents who reach a hospital, (b) time to hospital arrival, or (c) hospital-bound trip travel time? The current code measures none of these cleanly. (R5)
4. **En-route agents:** `docs/sweep-regime.md` and the redirector include en-route agents, but the hospital metric drops them. Should en-route redirects count in the hospital denominator? (R5)
5. **Seed interpretation:** Are the five seeds intended as AV-assignment variants or as full stochastic replications? If the latter, which MATSim seed should be set? (R13)
6. **SF quake time:** What is the intended `tQuake` for SF, and what is the corresponding activity-time distribution? `run_sweep.sh` defaults to 30600 s for Sioux Falls only. (R12)
7. **SF home type:** Should the code map `h` ↔ `home` by scenario, or should the redirect use a configurable home activity type? (R1)
8. **Damage duplicates:** How should multiple damage rows for one link be combined (last wins, max damage, sum, fail)? (R4)
9. **Closure encoding:** Will the SF damage source emit `true/false` or `0/1`? (R10)
10. **Effective closure:** Is the `capacity × 0.02, freespeed × 0.3` approximation acceptable for the SF claim, or should a hard closure be tested as a sensitivity? (A3)

---

## 5. Blockers to a valid SF damage/AV comparison

Ordered by dependency:

1. **No SF damage CSV.** Nothing can be run with damage on the SF network. (`scenarios/Simulation_SF/README.md:288-292`)
2. **No SF hospital CSV.** `--redirect` fails until a valid SF hospital link file exists. (`RunAvEarthquake.java:45`, `:293-314`)
3. **SF activity-type mismatch.** Even with data, `home`/`random` redirects are semantically wrong and may break scoring. (R1)
4. **Redirect timing bug.** Even with data, in-activity agents do not leave at `t_quake`, so the core response is not simulated. (R2)
5. **AV-share regime discontinuity.** The 0% baseline uses a different conventional-routing regime than all other shares. (R3)
6. **Hospital metric invalid.** The headline access metric does not verify hospital arrival and has a selected denominator. (R5)
7. **Iteration/log mismatch.** The analysis reads final-iteration outputs and the redirect log retains only the last iteration, so the documented “surprise day” is not what is analyzed. (R6)
8. **Duplicate-row crash risk.** Any realistic SF damage file with repeated links aborts the run. (R4)
9. **Mode forcing.** Walk/PT/passenger agents are turned into car/AV trips, contaminating mode-share and AV comparisons. (R8)
10. **Silent parser failures.** Headerless or `0/1` closure files can be accepted with the wrong meaning. (R10)

Until items 1-4 are resolved, no SF damage/AV result should be reported. Items 5-7 must be resolved before the first result is interpreted.

---

## 6. Reproducibility and operational checklist

| Check | Current state | Action |
|---|---|---|
| Exact commit + config hash recorded per run | Not evident in outputs | Write a run manifest (git SHA, config path/hash, args, jar SHA). |
| Sweep exit status reflects failures | Always 0 | Fix R11. |
| Per-cell timeout | None | Add R11 timeout. |
| Output completeness validated | Only exit code | Check expected `ITERS/it.N` artifacts and non-empty logs. |
| Seed meaning documented | Ambiguous (`avSeed` vs replication) | Fix R13. |
| Iteration analyzed is explicit | Implicit root-file convention | Fix R6/R14. |
| Analysis parameters derive from run | Hardcoded 8.5 h and grids | Fix R12. |
| Damage input validated (header, duplicates, encoding) | Partially; silent cases | Fix R4/R10. |
| Redirect success denominator recorded | Only successes in CSV | Fix R9. |
| SF inputs present | No damage/hospital files | Fix R7. |

---

## 7. Verification performed

All commands below were run in this repository during the audit. No production code was modified.

1. **Test suite**
   ```
   ./mvnw -q test
   ```
   Result: **40 tests, 0 failures, 0 errors, 0 skipped.**

2. **Duplicate damage rows (targeted harness)**
   - Two rows for the same link at the same `tQuake`.
   - Result: `java.lang.RuntimeException: Expected number of change events (2) differs from the number of events found (1)!` in `VariableIntervalTimeVariantAttribute.recalc`.

3. **Damage parser edge cases (targeted harness)**
   - No header → first data row silently dropped.
   - `closed=1` → parsed as `false`.

4. **Fresh equil redirect run**
   - `--tQuake 21660`, redirect enabled.
   - Result: redirects logged at `time = 21660`; in-activity agents departed at their original afternoon activity end (about 14:23). The logged mode was `walk` for a trip whose inserted main leg was `car`.

5. **SF population activity types**
   ```
   gzcat scenarios/Simulation_SF/san_francisco_population.xml.gz \
     | grep -o '<activity type="[^"]*"' | sort | uniq -c | sort -rn | head
   ```
   Result: `home`, `other`, `pt interaction`, `leisure`, `work`, `shop`, `education`, `business`; no `h` or `w`.

6. **Existing sweep artifacts (illustrative only, dated 2026-10-14)**
   - `output/sweep/av0_seed1_quake/redirect-log.csv`: only iteration 10.
   - `output/sweep/av0_seed1_quake/ITERS/it.0/0.trips.csv.zst`: exists but is not read by `analyze.py`.
   - Hospital cohorts: 608 assigned agents at every AV share; post-quake-departing trips 290 / 326 / 444 at 0% / 50% / 100% AV; 187 / 223 / 341 depart at 14:23.
   - These artifacts are **not** fresh SF results and should not be cited as such.

7. **SF input inventory**
   ```
   ls scenarios/Simulation_SF/
   ```
   Result: configs, network, population, facilities, households, transit files, README — **no damage CSV, no hospital CSV**.

---

## 8. Recommended sequence

**Before any new science**

1. Fix R1 (activity type) and R2 (cache order); add regression tests.
2. Fix R3 (blind conventional routing at all shares) and decide the baseline regime.
3. Fix R4/R10 (damage validation and de-duplication).
4. Produce the SF damage and hospital CSVs (R7).
5. Run one SF `--lastIteration 0` smoke test and verify: redirect count, `ActivityEndEvent` at `t_quake`, hospital links car-accessible, no stuck agents.

**Before the first comparison**

6. Fix R6/R14 (explicit iteration, per-iteration logs, correct output paths).
7. Fix R5 (verified hospital arrival, explicit denominator) and R9 (failure outcomes).
8. Fix R8 (non-car redirect policy).
9. Fix R11/R12/R13 (sweep status, timeout, manifest, parameter flow, seed semantics).

**Then**

10. Run a small SF pilot (e.g. 0%, 50%, 100% AV, one seed, iteration 0) and validate the redirect log and hospital metric manually.
11. Only after the pilot is clean, run the full share × seed × variant sweep.

---

## Appendix A — Key file map

| Area | File |
|---|---|
| Redirect logic | `src/main/java/org/matsim/project/QuakeRedirector.java` |
| Redirect config/shares | `src/main/java/org/matsim/project/RedirectConfig.java` |
| Redirect logging | `src/main/java/org/matsim/project/RedirectLogger.java` |
| AV setup/assignment | `src/main/java/org/matsim/project/AvSetup.java`, `AvAssignment.java` |
| AV vs conventional routing | `src/main/java/org/matsim/project/AvRouting.java` |
| Damage parsing/events | `src/main/java/org/matsim/project/DamageToNetworkChangeEvents.java` |
| Runner/CLI | `src/main/java/org/matsim/project/RunAvEarthquake.java` |
| Sweep driver | `scripts/run_sweep.sh` |
| Sweep comparison | `scripts/sweep_compare.py` |
| Metric definitions | `scripts/analyze.py` |
| SF config | `scenarios/Simulation_SF/san_francisco_config-2026.xml` |
| SF caveats | `scenarios/Simulation_SF/README.md` |
| Damage contract | `docs/damage-format.md` |
| Regime documentation | `docs/sweep-regime.md` |
| Modeling assumptions | `ASSUMPTIONS.md` |
