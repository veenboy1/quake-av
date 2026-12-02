# Work plan for lower-cost agents

This plan turns the current repository assessment into bounded tasks. Agents should work in separate branches/worktrees or separate files where practical, and report evidence rather than silently changing model assumptions. Do not launch a full San Francisco sweep without an explicit compute budget.

## Readiness assessment

**Current verdict:** the Java/MATSim core can run the existing San Francisco 1% scenario and, conditionally, apply link damage and compare AV shares when supplied a valid SF link-damage CSV. It is not ready as a complete SF earthquake/hospital-response evaluation workflow. SF hospitals and damage inputs are absent; the bundled sweep and reporting tools are Sioux Falls-specific; hospital arrivals are not verified as arrivals. The required tasks below close those gaps.

## Task 1 — Codebase risk scan for a higher-performance agent

**Prompt:** Review the MATSim implementation and scripts for correctness, reproducibility, scientific interpretation, and operational failure modes. Do not make broad fixes. Return a prioritized issue list with file/line references, impact, reproduction/evidence, and a suggested next step. Check especially the AV assignment and routing information asymmetry, damage CSV validation and duplicate rows, within-day redirect edge cases and log coverage, iteration semantics, sweep failure reporting/parallelism, and the meaning of current hospital/congestion metrics. Separate confirmed defects from design decisions and questions needing the model owner. Do not inspect or critique earthquake hazard-generation assumptions.

**Success markers:**

- Every finding has a severity, concrete evidence, and a recommended owner/action.
- Findings distinguish implementation bugs from explicit modeling assumptions.
- The report identifies any blockers to a valid SF damage/AV comparison and does not claim an unrun command or unsupported result.
- No unrelated refactor is made.

## Task 2 — Build a reusable MATSim output analysis project

**Prompt:** Create a small, documented Python project that consumes one or many MATSim output directories (including compressed `.zst` event/trip outputs) and produces reproducible tables, performance plots, and ArcGIS-ready GIS data. Support run metadata (network/scenario, AV share, seed, damage/variant, iteration, quake time) via a manifest or CLI arguments rather than hard-coded Sioux Falls paths. Derive link-level congestion/travel metrics from MATSim outputs and join them to a supplied MATSim network geometry/attributes file using stable link IDs. Write CSV and, if practical with lightweight dependencies, GeoPackage or GeoJSON outputs that ArcGIS Pro can add directly. Include hospital response metrics only after defining/validating arrival events at hospital links; report assigned, successfully redirected, arrived, not arrived/censored, and travel-time distributions separately. Produce normal performance graphs for travel time, completion/stuck outcomes, link congestion, AV-share comparisons, uncertainty across seeds, and hospital response. Keep large event files streamed/chunked. Preserve raw run files and document metric definitions, units, coordinate system, and data limitations.

**Success markers:**

- A clean install/use guide and CLI; no repository-specific paths required.
- A manifest-driven multi-run summary table with run/iteration identifiers and seed-level values (do not aggregate away replication variance).
- Link outputs join correctly to an input network and open in ArcGIS Pro; include CRS and stable link ID.
- Tests or fixture-based checks cover compressed and plain output, missing/unfinished trips, and link ID joins.
- Hospital arrival is event-verified or clearly reported as unavailable; no travel-time proxy is mislabeled as arrival.
- A sample run of the tool creates the documented artifacts and figures.

## Task 3 — Make the Java/SF experiment path reviewable and runnable

**Prompt:** Close the gaps between the working Java SF smoke path and a repeatable SF earthquake/AV experiment. First, use a tiny or fixture network to add robust preflight validation for the SF damage CSV and hospital CSV (headers, required columns, malformed values, duplicate IDs, unknown IDs, coverage summary) without changing the agreed damage semantics. Add SF-safe CLI/sweep configuration so scenario, damage, hospitals, output root, AV shares, seeds, and variants are explicit; avoid Sioux Falls implicit defaults when an SF config is supplied. Ensure the sweep returns failure when any cell fails and records a machine-readable per-cell status/metadata. Add a dry-run/preflight mode and one-cell SF command example. Keep legacy Sioux Falls defaults working. Do not invent SF damage or hospital data; require supplied files. Do not change scientific assumptions such as 0.3/0.02 closure multipliers, AV flow factor, routing knowledge, or redirect shares without a documented decision from the model owner.

**Success markers:**

- A documented command can run a baseline and a damage run with SF paths, and optional hospital redirect only activates with an explicit SF hospital file.
- Invalid or mismatched inputs fail before expensive simulation with actionable diagnostics and counts of matched/unknown/duplicate rows.
- Sweep cells have unique outputs, full parameter metadata, status and logs; overall nonzero exit on failures.
- A smoke run on a supplied SF file completes and the output can be consumed by Task 2. If no actual SF damage/hospital files are available, record the Java readiness separately from missing data and verify validation using fixtures.
- Existing tests/regressions are maintained; any new tests are focused on added validation and sweep behavior.

## Task 4 — Define and validate emergency-access outcomes

**Prompt:** Propose and, after model-owner agreement, implement a hospital outcome definition suitable for a paper. Trace the within-day redirect and MATSim event outputs. Define the eligible cohort, destination, departure/time-zero, verified arrival, right-censoring/end-of-day, stuck/non-arrival, and whether walk/transit/mixed-mode access counts. Add metrics such as arrival fraction and time-to-arrival quantiles with denominators and uncertainty across seeds. Validate against a hand-checkable toy case. Do not call redirected-agent trip times “hospital response time” unless the trip is confirmed to end at the assigned hospital. Do not change the redirect demand model or hospital choice rule without flagging it as a scientific decision.

**Success markers:**

- A written metric specification states numerator, denominator, time origin, units, censoring, and event evidence.
- A toy case demonstrates that an arrival is counted only at a hospital destination and an unfinished/stuck trip is not treated as an arrival.
- Output separates assignment, successful redirect, verified arrival, and not-arrived outcomes.
- Any required design choice is presented to the project owner instead of silently selected.

## Task 5 — Replication and design review

**Prompt:** Review `docs/sweep-regime.md` and the experimental comparison design. Recommend a defensible set of scenario cells and replication strategy for the research question, including no-quake controls, fixed randomization, iteration selection, AV share, paired seeds, and uncertainty reporting. Explain whether repeated-quake regime (b) or clean-equilibrate-then-surprise regime (a) answers the stated estimand. Estimate SF compute/storage costs from measured or documented per-cell behavior; do not start the full sweep.

**Success markers:**

- A short design memo distinguishes the causal question answered by each regime and identifies confounds/asymmetries.
- Proposed comparisons keep population, damage, redirect assignment, and other settings paired across AV shares.
- Compute budget estimates include iterations, replications, concurrency, RAM, and output storage with assumptions stated.
- The memo explicitly lists unresolved owner decisions; no results are presented as validated before runs exist.

## Suggested order and handoff

1. Run Task 1 as a read-only audit and Task 5 as a design memo.
2. Resolve the reviewer-facing questions in [ASSUMPTIONS.md](ASSUMPTIONS.md), particularly what “hospital response time” and the AV intervention mean.
3. Run Task 4's outcome definition before treating hospital metrics as paper-ready.
4. Run Task 3 to make SF runs and input validation operationally safe.
5. Run Task 2 against actual MATSim outputs and join link outputs to the supplied SF network; compare selected cells before scaling up.

## Current blockers and scope boundaries

- A damage CSV alone is enough for a Java damage run if it has valid SF link IDs and damage fields. It is not enough to run the currently bundled quake sweep because that script also enables redirect and defaults to Sioux Falls hospitals.
- Hospital redirection currently requires a valid SF hospital-link CSV; no such file is present.
- The current `scripts/run_sweep.sh`, `scripts/sweep_compare.py`, and `scripts/analyze.py` are Sioux Falls-oriented and do not provide ArcGIS-ready SF link layers.
- The current hospital summary does not establish a verified hospital arrival; define and validate that outcome before paper claims.
- One iteration of the documented SF case is expensive (roughly 16 minutes and ~9 GB RAM per verification notes). Scale concurrency only after a measured pilot and storage plan.
- Preserve the existing scientific choices as explicit parameters. Input plumbing and validation can be improved independently; scientific changes need an owner decision.

