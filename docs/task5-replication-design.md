# Task 5 — Replication and design review

**Date:** 2026-11-10
**Branch:** `av-earthquake`
**Scope:** review of `docs/sweep-regime.md` and the experimental comparison design; recommended scenario cells, replication, iteration selection, pairing, uncertainty reporting, and SF compute/storage budget.
**Status:** design memo only. No San Francisco quake/AV cells have been run. The existing `output/sweep/` artifacts are Sioux Falls and illustrative only. The cost figures below are projections from the documented SF smoke test, not measured sweep results.

**Current-status note (2026-12-03):** Since this memo was written, seismic
source layers and a clipped SF network/plans pair have been prepared. The
fragility, overlay, and damage-export stages are still incomplete. See
[`docs/seismic-pipeline-handoff.md`](seismic-pipeline-handoff.md) for current
dataset and pipeline status.

---

## 1. Bottom line

1. **The stated estimand is a surprise-earthquake estimand.** If "in the ~24h after an earthquake" means the first day of an unanticipated shock on an otherwise normal day, **regime (a) is the matching design**. Regime (b) re-exposes the same population to the same quake every iteration and lets AV routes see damage from iteration 0. It answers a different question: repeated-shock response and adaptation. Iteration 0 of (b) is the "least-adapted under repeated exposure" readout, not a clean surprise day.
2. **Neither regime identifies a pure AV-technology effect.** The implemented AV treatment bundles private AVs, a 2.0 flow-efficiency factor, observed-time AV routing, and damage-blind conventional routing. Under (b) the AV package also gets pre-trip damage awareness. The paper should name the estimand as **the effect of deploying the modeled AV package**, or add an explicit information-regime factor to separate technology from information.
3. **Recommended primary design:** 6 AV shares {0, 10, 25, 50, 75, 100}; 5 paired assignment draws at interior shares; one common clean equilibration per (share, draw); two evaluation branches (`Q` = damage + redirect, `N` = no damage + no redirect) from the same equilibrated plans; fixed redirect seed, damage, quake time, hospital set, config and global random seed. If (a) cannot be built, use (b) but relabel the estimand and analyze iteration 0 and a pre-specified adaptation iteration separately.
4. **The current 60-cell sweep is not yet a valid replication design.** Its five "seeds" are AV-assignment seeds only, not MATSim stochastic replications; at 0% and 100% the five seeds are identical. The 0% baseline also uses a different conventional-routing regime from every other share (R3 in `docs/task1-risk-scan.md`). The analysis reads the final-iteration root outputs, not the surprise iteration (R6). These must be fixed before the grid is interpreted.
5. **SF inputs and the hospital outcome are still blockers.** No SF damage CSV and no SF hospital CSV exist. Hospital "arrival" is not yet event-verified. The design below can be specified now, but no emergency-access result should be called validated until those inputs and the Task 4 outcome definition exist.

---

## 2. What each regime identifies

### 2.1 The two causal questions

| | Regime (b): quake active every iteration | Regime (a): clean equilibration, then one surprise quake day |
|---|---|---|
| Question answered | How does the modeled AV package perform under **repeated or prolonged shock**, including within-run adaptation? | How does the modeled AV package perform on the **first ~24h of a surprise quake**, after a normal-day equilibrium? |
| Treatment contrast | AV share, with AVs damage-aware from iteration 0 and conventional cars blind to damage in every iteration | AV share, with pre-quake plans equilibrated without damage; damage + redirect introduced only in the evaluation iteration |
| Primary readout | Iteration 0 (least adapted) and iteration K (adapted) as **separate** outcomes | The single evaluation iteration; stage-1 final iteration is the normal-day baseline |
| Main confounds | Adaptation is entangled with repeated plan truncation; AV information advantage exists from the first iteration; no-quake controls have a different plan history | Still bundles AV technology with information asymmetry and flow efficiency; redirected AVs can use observed times at `t_quake` |
| Best use | Secondary/robustness: aftershocks, multi-day disruption, learning | **Primary for the stated surprise-earthquake estimand** |

### 2.2 Why (b) is not a substitute for (a)

`docs/sweep-regime.md` already states the key point: under (b), AV routes anticipate damage from iteration 0, while conventional routes never adapt; under (a), nobody's **pre-trip** plans anticipate the quake. There are three additional design consequences:

- **Iteration 0 is not a pure surprise.** AV routing is bound to observed, time-dependent travel times when damage is present, so AV plans for post-quake departures can already route around damage in iteration 0. Iteration 0 measures "least-adapted repeated exposure," not "AVs encounter damage for the first time."
- **Repeated redirects can accumulate plan mutation.** The redirector rewrites the selected plan (truncating it after the new destination). The current code does not show a between-iteration plan restore. If mutations persist, later (b) iterations confound adaptation with cumulative truncation. This must be verified before iteration K is interpreted as "learning."
- **The no-quake control has a different history.** In (b), a no-quake cell is a separate 10-iteration run with no damage/redirect, while the quake cell's plans have been rewritten repeatedly. A quake-minus-no-quake difference therefore mixes the shock with divergent plan histories. In (a), both branches start from the same equilibrated plans, so the contrast is paired.

### 2.3 The information asymmetry is part of the treatment

With damage present, `AvRouting` binds conventional `car` routing to a pre-quake free-flow snapshot, while `av` uses observed times. This is not a small implementation detail:

- The AV-vs-conventional contrast includes **AV technology + information/routing advantage + 2.0 flow efficiency**.
- In no-quake cells the asymmetry is not installed, so both modes use observed times. The AV contrast in no-quake is therefore a different estimand from the AV contrast in quake.
- At `avShare = 0`, `AvRouting.install` is not called at all (R3), so the 0% conventional baseline routes on the **damaged/observed** network while conventional drivers at 1–100% route blind. The left endpoint of the dose-response curve is not comparable to the rest.

**Recommendation:** fix R3 so damage-run conventional routing is blind whenever damage is present, including `avShare = 0`. Treat the information regime as part of the named AV package. Then add a small sensitivity arm with **observed-time routing for conventional drivers** (see §3.5) to separate the information effect from the rest of the package. Do not call the primary contrast "AV technology" without that arm.

### 2.4 Other asymmetries to state in the paper

| Asymmetry | Why it matters |
|---|---|
| AV assignment ignores `carAvailability` / `hasLicense` | AVs may be assigned to non-drivers; the treatment is a person-level hash split, not a realistic adopter model. |
| Redirect forces `car`/`av` routing for walk/PT/passenger agents | Mode shares and the hospital cohort can change as a side effect of redirect (R8). |
| Hospital destination is nearest-by-Euclidean from the **current** link | The redirect *outcome* is fixed by seed, but the *hospital* can differ across AV shares because the current link at `t_quake` differs. Hospital-level comparisons are not fully paired. |
| Random destination and stay destinations are state-dependent | "Random" is drawn from all links (not car-only), and "stay" is the current link; both can differ across shares or fail. |
| Redirect failures are logged only as warnings | The logged cohort is conditional on success. Use intention-to-treat denominators to keep shares paired (R9). |
| No-quake control has no redirect | Quake vs no-quake confounds damage + redirect + plan truncation. The mechanism subset in §3.5 separates them. |

---

## 3. Recommended design

### 3.1 Estimand statement

> **Primary:** the effect of changing the deployable AV share from 0% to 100% (and the dose-response across the share grid) on hospital access, return-home completion, and network delay during the first simulated 24h after a surprise earthquake, holding population, damage, redirect assignment, and all scenario settings fixed, in the modeled SF 1% sample.

> **Secondary:** the same contrast under a repeated-quake/adaptation regime, read at a pre-specified adaptation iteration.

Because the AV package includes information and flow-efficiency assumptions, the paper must either (i) state the estimand as the AV package, or (ii) run the information-regime sensitivity in §3.5 and report the decomposition.

### 3.2 Recommended primary cells

Use **regime (a)** as primary if it is built. The efficient cell set exploits two facts: AV assignment is deterministic at 0% and 100%, and the `Q`/`N` branches can share one equilibration.

| Factor | Recommended levels | Notes |
|---|---|---|
| AV share | `{0, 10, 25, 50, 75, 100}` | Keep the stated grid. 0 and 100 are the primary endpoints; 25/50/75 give the dose-response; 10 is the low-dose level. |
| Assignment draw | `r = 1..5` at interior shares (10, 25, 50, 75); one at 0 and 100 | At 0/100 the assignment is deterministic; extra identical runs add no information unless the simulation seed changes. |
| Shock branch | `Q` = damage + redirect; `N` = no damage + no redirect | Both branch from the **same** equilibrated plans. |
| Stage 1 (clean) | 10 iterations, no damage, no redirect, same AVs and flow factor | Choose the length by a convergence pilot; 10 is the current documented regime. |
| Stage 2 (evaluation) | 1 iteration with replanning disabled (set the `BestScore` and `ReRoute` strategy weights to 0; keep routing available for the redirect) | Ensures pre-trip plans are carried in unchanged; only the within-day redirect mutates plans. |
| Fixed randomization | One redirect seed, one damage file, one `tQuake`, one hospital set, one global random seed per stage | Same values across all shares and both branches. |

**Cell counts (regime a, single-JVM or two-run):**

- Stage-1 equilibria: `4 interior shares × 5 draws + 2 endpoints = 22` runs.
- Stage-2 evaluations: `22 equilibrated states × 2 branches = 44` runs.
- Total: **66 runs**, of which 22 are long (10 iterations) and 44 are short (1 iteration).

If the team prefers the simpler full grid, run `6 shares × 5 draws × 2 branches = 60` quake/no-quake cells, but accept the wasted endpoint duplicates and the loss of the shared-equilibration pairing.

**If (a) is not built, fallback regime (b):**

- Collapse identical endpoint seeds: `4 interior shares × 5 draws + 2 endpoints = 22` cells per variant, `× 2 variants = 44` cells (instead of 60).
- Analyze iteration 0 and a pre-specified adaptation iteration (e.g. 10) separately.
- Relabel the paper's estimand as "repeated-shock/adaptation response"; do not call iteration 0 "surprise."

### 3.3 Paired-seed strategy

Use **common random numbers** across compared cells:

- **`avSeed`**: same draw `r` across all shares in a replicate. With the hash split, AV sets are nested (10% ⊂ 25% ⊂ 50% ⊂ ...). This is the assignment-uncertainty axis for interior shares.
- **`redirectSeed`**: one fixed value (e.g. 9182) for the entire primary design, so the same person receives the same redirect outcome in every share and branch. Record it.
- **MATSim global/controller seed**: fix one value for the primary design (the SF config currently has `randomSeed=1234`; the runner does not override it). Record it. Do **not** call `avSeed` a simulation replication.
- **Endpoint determinism**: at 0% and 100% the AV assignment is deterministic. Do not spend five runs on identical endpoint assignments. If simulation stochasticity matters, run a separate **simulation-noise pilot** and report that variance component.
- **Variance decomposition pilot**: before scaling, run the same 50%-AV quake cell with 5 different global seeds and the same `avSeed`. If the between-seed variance is negligible, use assignment draws as the primary uncertainty unit. If it is material, allocate replicates to the simulation seed and reduce assignment draws, and extend the noise pilot to 0%/100%. This decision should be pre-registered.

### 3.4 Iteration selection

| Regime | Primary iteration | Secondary iteration | Do not do |
|---|---|---|---|
| (a) | Stage-2 evaluation iteration (the only one) | Stage-1 final clean iteration as the normal-day baseline | Do not read stage-2 root outputs as "iteration 10"; stage 2 has its own iteration 0. |
| (b) | Iteration 0 for the least-adapted readout | Iteration K (pre-specified, e.g. 10) for adaptation | Do not use the root/final-iteration outputs as the surprise day (R6). |

`--lastIteration 10` means iterations **0 through 10 inclusive (11 iterations)**, not 10 (R14). Choose the number explicitly and record it. If stage 2 is a separate run, use `--lastIteration 0` for the single evaluation iteration. If (a) is implemented as one JVM, stop replanning before the evaluation mobsim so AVs do not reroute on damage before the shock.

### 3.5 Optional mechanism and sensitivity cells

Run these only after the primary pilot is clean. They answer "which part of the quake effect is damage, redirect, or information?" and are not needed for the headline dose-response.

| Arm | Cells | Purpose |
|---|---|---|
| `D` = damage only, no redirect | Shares 0, 50, 100 × 1 draw × 1 seed = 3 | Separates damage effects from redirect effects. |
| `R` = redirect only, no damage | 3 | Placebo/implementation check for the redirect and plan truncation. |
| `N_red` = no quake + redirect | 3 | Tests whether the redirect itself changes outcomes absent damage. |
| `I_obs` = quake with observed-time conventional routing | Shares 0, 50, 100 × 1 draw = 3 | Separates the AV information advantage from the rest of the package. |
| `flow1` = AV flow-efficiency factor 1.0 | Shares 0, 50, 100 × 1 draw = 3 | Tests whether the 2.0 factor drives the result. |

That is 15 extra cells at one seed; budget them separately. If only one sensitivity can be run, run `I_obs` at 0/50/100 — it addresses the largest interpretability threat.

### 3.6 Pairing checklist (must hold across AV shares)

- [ ] Same population, network, facilities, households and transit inputs; record file hashes.
- [ ] Same config, including capacity factors `0.01`, iteration count, write intervals and `numberOfThreads`.
- [ ] Same damage file, `tQuake`, hospital file, redirect shares and `redirectSeed`.
- [ ] Same `avSeed` within a replicate; nested AV sets across shares.
- [ ] Same global random seed within a stage/replicate.
- [ ] Same shock branch (`Q` or `N`) and same starting plans for the `Q`/`N` comparison.
- [ ] Same analysis iteration and same analysis code/version.
- [ ] 0% conventional routing regime identical to the >0% regime (fix R3), or the 0% cell is explicitly labeled as a different information regime.
- [ ] Use **intention-to-treat** denominators: everyone assigned to an outcome by the fixed redirect draw, including failed redirects and en-route agents. Report per-protocol success separately.

If any item cannot be held fixed, it becomes an explicit experimental factor, not a hidden difference.

### 3.7 Outcome definitions and uncertainty reporting

**Outcome definitions** must be pre-specified and aligned with Task 4:

- **Hospital access:** assigned-to-hospital cohort (ITT); verified arrival at the assigned/any hospital link from the event stream; departure time origin `t_quake`; right-censor at end of simulated day; report assigned, successfully redirected, verified arrived, not arrived/censored, and stuck separately. Do not call a post-quake trip by a hospital-assigned agent an "arrival."
- **Return-home completion:** numerator = persons with a verified home-activity arrival after `t_quake`; denominator = all persons or the home-assigned cohort (report both); censor at end of day; do not count the redirected "home" activity as completion unless it is verified at the home link.
- **Network delay:** vehicle-hours of delay (actual minus free-flow or baseline) and/or link-level congested time, not just link-entry counts. Trip-level travel time is not comparable across variants because redirect truncates trips ("trips run shorter under quake").

**Uncertainty reporting:**

- Show **seed-level values** in a table or strip plot; never aggregate away replication variance.
- For each share, estimate the paired difference vs 0% **within each seed**, then summarize across seeds. This removes between-seed level shifts and is more powerful than comparing marginal means.
- With 5 seeds, report the mean/median paired difference with a t-based 90% interval or a percentile bootstrap over seeds, plus the min/max. State that the between-seed interval is imprecise; do not present a normal-approximation 95% CI as definitive.
- For binary outcomes, report numerator/denominator with Wilson intervals per cell, and a cluster bootstrap over seeds for the AV contrast. Persons are the sampling unit within a run; seeds are the replication unit for assignment/simulation uncertainty. Do not treat persons as independent replicates of the AV-share effect.
- For time-to-arrival, use Kaplan–Meier curves with at-risk/censored counts and report median and restricted mean survival time (RMST) to end of day. Do not compute a mean arrival time ignoring censoring.
- For link-level maps, present them descriptively; do not make spatial significance claims without a pre-specified spatial correction.
- Pre-specify **primary outcomes** (hospital arrival, return-home completion, network delay) and a small number of primary contrasts (e.g. 100% vs 0%, and a monotone dose-response trend). Treat other shares/outcomes as secondary/exploratory and say so.
- Report convergence/adaptation variability within a run (e.g. iteration-to-iteration summaries), not just the selected iteration.
- Report failures as outcomes: failed redirects, stuck agents, censored trips, and missing outputs. A cell with a nonzero failure rate is not a clean replicate.

### 3.8 Run manifest

Every cell should write a machine-readable manifest (Task 3 requirement) with at least:

`git_sha`, `jar_sha`, `config_path`, `config_sha`, `population_sha`, `network_sha`, `damage_sha`, `hospital_sha`, `share`, `av_seed`, `redirect_seed`, `global_seed`, `stage`, `variant` (`Q`/`N`/`D`/`R`), `t_quake`, `redirect_shares`, `last_iteration`, `analysis_iteration`, `jvm`, `start/end`, `peak_ram_gb`, `output_bytes`, `status`, `failure_reason`.

Use unique output directories; never let two cells share a root. A cell is `OK` only if the expected iteration artifacts exist and are non-empty.

---

## 4. San Francisco compute and storage budget

### 4.1 Measured anchors

From `docs/verification-handoff.md`, `docs/san-francisco-network.md` and `scenarios/Simulation_SF/README.md`:

| Quantity | Measured value |
|---|---:|
| SF persons / links | 75,228 / 656,557 |
| One-iteration wall time | ~16.5 min |
| `SwissRailRaptor` preparation | ~740 s (~12.3 min) |
| Mobsim iteration 0 | ~120 s |
| Peak RAM | ~9.3 GB (`-Xmx10g`) |
| Output size, one iteration | ~804 MB |
| Sioux Falls benchmark | ~40 s/iteration; 60 cells ≈ 7 min/cell |

The SF numbers are a **single-iteration smoke run**, not a quake cell. The extensions below are projections.

### 4.2 Assumptions

1. **Per extra iteration:** ~2 min mobsim + ~1 min replanning/scoring/writing ≈ **3 min**. So an 11-iteration run ≈ `16.5 + 10×3 = 46.5 min`; a 10-iteration run ≈ 43.5 min; a 1-iteration run ≈ 16.5 min. Use **45 min/cell** for 11 iterations and **60 min/cell** for a two-run (a) cell (10-iteration clean + 1-iteration evaluation, each paying the 12.3 min transit preparation).
2. **If (a) is implemented as one JVM** with a stage transition, it avoids the second transit preparation: ~46.5 min/cell. If implemented as two separate runs, use 60 min/cell.
3. **RAM per concurrent cell:** ~9.3 GB measured peak + JVM/OS overhead → plan **10.5–11 GB/cell**. Do not run more than `floor((RAM_GB − 8)/11)` cells.
4. **Storage:** anchor on 804 MB per written iteration. A selective schedule (events/trips/plans at iteration 0 and the final/evaluation iteration; lightweight per-iteration summaries otherwise) costs **2.5–4 GB/cell**. Writing full events/trips/plans every iteration costs **6–9 GB/cell**. The current SF config writes events/trips/plans only when `iteration % 10 == 0`, so its default is near the selective case (iterations 0 and 10).
5. **Concurrency wall time:** `T_wall ≈ N_runs × t_cell / J`, where `J = min(J_ram, J_cpu, J_disk)` and `J_ram = floor((RAM_GB − 8)/11)`. Set `numberOfThreads` per cell to `floor(cores/J)`; the SF config's `numberOfThreads=24` will oversubscribe if several cells run on a small machine.
6. **Disk:** local NVMe/SSD, not a network filesystem; keep 1.5–2× the projected final storage free. MATSim deletes/overwrites cell directories at start, so do not point two cells at the same root.

### 4.3 Budget table

| Design | Runs | Long/short | Serial time | 4-way wall | 6-way wall | RAM (concurrent) | Storage (selective / full) |
|---|---:|---|---:|---:|---:|---:|---:|
| **Pilot** (0/50/100 × Q/N, 1 draw) + 5-seed noise check at 50% Q | 11 | 11 long | ~8.3 h | ~2.1 h | ~1.4 h | 4–6 cells → 44–66 GB | 30–45 GB / 70–100 GB |
| **(a) primary** (6 shares, 5 draws interior, shared equilibria, Q/N branches) | **66** | 22 long + 44 short | **~28 h** | **~7 h** | **~4.7 h** | 4–6 cells → 44–66 GB | **90–155 GB / 180–300 GB** |
| **(a) full-grid variant** (6 shares × 5 draws × 2) | 90 | 30 long + 60 short | ~38 h | ~9.5 h | ~6.3 h | 4–6 cells → 44–66 GB | 125–210 GB / 230–360 GB |
| **(b) fallback, efficient** (collapse endpoint duplicates) | **44** | 44 long | **~33 h** | **~8.3 h** | **~5.5 h** | 4–6 cells → 44–66 GB | 110–180 GB / 260–400 GB |
| **(b) current full grid** (6 × 5 × 2) | 60 | 60 long | ~45 h | ~11.3 h | ~7.5 h | 4–6 cells → 44–66 GB | 150–240 GB / 360–540 GB |
| **Mechanism/sensitivity arm** (§3.5) | 15 | 15 long | ~11 h | ~2.8 h | ~1.9 h | 4 cells → 44 GB | 35–60 GB / 90–135 GB |

Notes:

- The (a) primary is *cheaper* than the (b) full grid because the no-quake branch reuses the clean equilibrium. It is also better paired. This is a reason to build (a) rather than defaulting to (b).
- The (b) fallback's 44 cells assume the 5 seeds at 0% and 100% are collapsed to one run each. The current script's 60 cells are 16 redundant endpoint runs if the global seed is fixed.
- Add ~10–20% for logs, analysis tables, figures, manifests and temporary files. Provision **200 GB** for the (a) primary selective-output run, or **350 GB** if full per-iteration events are required.
- On a 64 GB / 32-core machine, use `J=4–5` and 6–8 threads/cell. On 128 GB / 64 cores, `J=8–10`. On 32 GB, `J=2`.
- Do not launch the full grid on a laptop. Run the pilot first and confirm peak RAM, per-iteration time, output size and failure rate.

### 4.4 What not to do

- Do not run 60 SF cells at `--jobs 4` with the default `numberOfThreads=24` and no RAM guard; 4 × ~10 GB is 40 GB before OS and page cache.
- Do not write full events every iteration unless the analysis needs them; it roughly doubles-to-triples storage and adds I/O time.
- Do not treat the 804 MB / 16.5 min smoke run as a per-cell quake estimate; quake cells add redirect work and damage time-variant routing.
- Do not start the full sweep before R1/R2/R3/R5/R6/R7 are resolved; the cells would not answer the stated question.

---

## 5. Unresolved owner decisions

These require an explicit decision before the primary grid is run. Recommended defaults are in brackets; they are not silently adopted.

1. **Estimand:** Is the target the AV **package** (technology + observed-time routing + flow efficiency), the technology alone, or the policy effect of a deployment share? [Default: AV package; state it in the paper.]
2. **Regime:** Build (a) as primary, or accept (b) with a relabeled repeated-shock estimand? [Default: (a) primary, (b) secondary.]
3. **Baseline information regime:** Fix R3 so conventional routing is damage-blind at all shares, or make blind/observed an explicit factor? [Default: fix R3; add `I_obs` sensitivity at 0/50/100.]
4. **AV assignment:** Is a person-level hash split ignoring car availability/license acceptable? Should AV share be defined on persons, car legs, or vehicles? [Default: person-level, report realized share; disclose the limitation.]
5. **AV flow efficiency:** Keep 2.0, or run a 1.0 sensitivity? [Default: keep 2.0 as scenario parameter; run `flow1` at 0/50/100 if budget allows.]
6. **Redirect model:** Are the 60/17/15/8 shares, Euclidean-nearest hospital, and forced car/av routing for non-car agents defensible? Should non-car agents be redirected at all? [Default: keep for comparability; report excluded/forced shares; decide before SF runs.]
7. **Hospital outcome (Task 4):** What is "arrival"? Time origin, censoring, ITT vs per-protocol, en-route redirects, walk/transit arrivals, and hospital choice. [Blocked until Task 4 and an SF hospital file exist.]
8. **SF inputs:** Which SF damage file, hospital file, `tQuake`, and scenario date? [Missing today; must be supplied with SF link IDs.]
9. **Replication unit:** `avSeed`, MATSim global seed, or both? Is 5 assignment draws enough, and is simulation noise material? [Default: 5 assignment draws + a simulation-noise pilot; decide allocation after the pilot.]
10. **Iteration count and selection:** Clean-stage length, adaptation iteration K, write intervals, and whether stage 2 disables replanning. [Default: 10 clean iterations; K=10; stage 2 replanning off; selective output.]
11. **Primary outcomes and multiple comparisons:** Which outcome/contrast is confirmatory? [Default: 100% vs 0% and a monotone dose-response for hospital arrival, return-home completion, and network delay; other shares exploratory.]
12. **Population weighting:** The SF data are a 1% sample; expansion/weighting is not implemented. Are results for the modeled sample only? [Default: yes; state it.]
13. **Compute environment and concurrency:** RAM, cores, disk, and whether (a) is single-JVM or two-run. [Default: pilot on the target machine; J from RAM/CPU formula.]
14. **Damage duplicates/encoding and closure semantics:** How should multiple rows per link be combined, and is `0/1` or `true/false`? [Blocked by R4/R10.]
15. **Plan-mutation persistence in (b):** Does the selected plan retain the redirect truncation across iterations? If yes, adaptation iteration K is confounded and (b) should be shortened or reset each iteration. [Must be verified before (b) claims.]

---

## 6. What is not validated

- No SF quake/AV cells have been run. There are no SF damage or hospital files.
- The 16.5 min / 9.3 GB / 804 MB figures are from a one-iteration 50% AV smoke run, not a quake sweep.
- The `output/sweep/` artifacts are Sioux Falls, dated 2026-10-14, and are illustrative only.
- Hospital "arrival" is not event-verified; links such as "hospital response time" must wait for Task 4.
- The regime comparison in this memo is a design argument, not an empirical result. If (a) is built and run, its outputs should be compared with (b)'s iteration 0 before any claim that the regimes differ in practice.
- Any table of expected effects or significance is intentionally absent.

---

## Appendix A — Suggested cell naming

```
share-{s}_assign-{r}_stage-{eq|eval}_variant-{Q|N|D|R|Iobs|flow1}_seed-{g}
```

Examples: `share-50_assign-3_stage-eq_variant-Q_seed-1234`,
`share-50_assign-3_stage-eval_variant-N_seed-1234`.

## Appendix B — Quick pilot sequence (do not start the full sweep)

1. Fix R1/R2/R3 and add regression tests for redirect timing, home activity type, and 0% routing.
2. Supply SF damage and hospital fixtures; validate R4/R10 and hospital link car-access.
3. Run one SF `--lastIteration 0` quake smoke cell at 0% and 100% AV; verify redirect counts, `ActivityEndEvent` at `t_quake`, ITT denominators, and output completeness. Measure wall time, RAM and bytes.
4. Run the 5-global-seed noise pilot at 50% quake with the same `avSeed`.
5. Decide the replication allocation and the (a) implementation shape (single JVM vs two-run).
6. Only then run the pilot grid (0/50/100 × Q/N) and review the paired differences and uncertainty.
7. Only then run the primary grid.
