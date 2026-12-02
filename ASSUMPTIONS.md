# MATSim implementation assumptions

Scope: assumptions encoded in the MATSim implementation and analysis workflow. Earthquake hazard generation, shaking, fragility, and damage-model assumptions are out of scope. This document describes what the code currently does; it does not endorse the assumptions as scientifically valid.

## Scenario and population

- San Francisco uses the preserved eqasim 1% person sample and its existing plans, network, facilities, households, and transit inputs. Results represent this sampled modeled population; expansion/weighting to the Bay Area population is not currently implemented in the analysis scripts.
- The SF 2026 config disables eqasim / discrete mode choice. Input plan modes remain fixed; the active replanning is principally route adaptation, not travel-mode adoption or AV-induced mode shift.
- MATSim network capacity and storage capacity factors remain 0.01 to match the sample. The model assumes the input sample and these factors are correctly matched.
- The original plans and network are accepted as valid and sufficiently calibrated for the research question. No SF-specific recalibration or validation against observed traffic is included here.
- PT and walk activity remain in the modeled population. The private AV intervention only changes qualifying `car` legs; it does not convert `car_passenger`, transit, walking, taxi, or other trips.

## AV assignment and behavior

- AV penetration is assigned at the person level using a deterministic hash draw and a seed, without conditioning on household vehicle ownership, car availability, driver's license, income, geography, or trip purpose. A requested share is an expected share, not necessarily an exact integer percentage; same-seed shares are nested.
- A person marked AV has every `car` leg changed to `av`; conventional `car` legs remain `car`. AVs are modeled as privately owned vehicles, with no fleet dispatch, empty repositioning, passenger pickup, or shared-ride behavior.
- AVs are assumed to have a capacity/flow efficiency benefit represented by `flowEfficiencyFactor` (default 2.0); conventional cars use 1.0. The factor is an imposed scenario parameter, not an endogenous behavioral response or a calibrated SF value. Both vehicle types use 1 PCU.
- AVs may use links that allow `car`; they are not given access to links that do not allow cars. The SF implementation does not model truck/freight AVs.
- With damage active, AV routing uses MATSim's observed, mode-specific travel-time machinery and can adapt as iterations learn. Conventional car route calculations use a frozen free-flow snapshot derived from link length / base freespeed. This is a strong information and behavior asymmetry: conventional drivers do not see either damage or congestion in route calculations, while AVs use observed times. It is not merely a difference in vehicle technology.
- Without damage, the custom routing asymmetry is not installed. This supports no-damage comparisons, but the comparison's interpretation depends on which other run settings and replanning histories are held fixed.

## Damage event implementation (input assumed available)

- The damage CSV is assumed to contain MATSim link IDs for exactly the network being loaded. IDs from Sioux Falls and SF are not interchangeable; unknown IDs fail the run.
- The parser expects a simple comma-separated file with header followed by `link_id,damage_state,freespeed_factor,capacity_factor,closed`. It is not a general quoted-CSV parser. `damage_state` is descriptive only; the two numeric factors drive non-closed damage.
- Each row creates a single event at one common `t_quake`; there is no recovery, repair, event duration, or staged damage. Damage stays in effect for the remainder of the simulated day unless another mechanism changes it.
- Non-closed factors multiply the link's current/base freespeed and capacity. A `closed=true` row ignores supplied factors and means an effective closure (speed × 0.3, capacity × 0.02), not zero capacity or physical impossibility of passage.
- Duplicate rows for a link, malformed booleans, and conflicting damage entries are not explicitly normalized into one authoritative link state. Input quality control is therefore material.
- When damage is present, the network is marked time-variant and events are attached in memory. A run without `--redirect` can run with damage alone; the SF damage file is not currently in the repository.

## Quake redirection and hospital interpretation

- Redirection is an optional one-shot intervention at/after `t_quake`, repeated each MATSim iteration. A fixed seed assigns each person to home, hospital, stay, random destination, or no redirect; the same assignment is reused across iterations and comparison cells when the seed is held fixed.
- Default shares are 0.60 home, 0.17 hospital, 0.15 stay, and 0.08 random. These are assumed scenario inputs, not estimated rates. The “school” share is folded into home because school locations are not modeled by the redirector.
- Hospital redirection chooses the hospital whose link coordinate is nearest in straight-line Euclidean distance from the person's current link. It does not select by network travel time, capacity, specialty, service availability, triage, or congestion. An SF run needs an SF-specific hospital CSV with valid links.
- Redirected plans are truncated after the new destination; post-quake activity and trip chains are not otherwise preserved. “Home”, “stay”, “random”, and “hospital” describe synthetic one-day responses, not an empirically validated evacuation/medical demand model.
- The redirect log records successful plan changes, not every assigned outcome or every person who failed to redirect. An agent assigned to hospital can fail to be logged if the current state/route cannot be modified.
- Existing hospital analysis identifies agents with successful hospital redirect log rows and filters their post-quake trips. It does not currently verify that a person entered/arrived at the assigned hospital link, distinguish completion from censoring/stuck/unfinished trips, or use the event stream as an arrival record. Thus labels such as “hospital response time” require validation and more explicit metrics before paper use.

## Iterations, comparisons, and outputs

- Each MATSim iteration re-simulates the same modeled day. It is not another chronological day. In the currently documented regime, the quake and redirect are active in every iteration; iteration 0 is the least-adapted response, while later iterations reflect replanning.
- The current experiment design does not implement a clean equilibration stage followed by a single surprise quake day. AV routes can learn/adapt in the repeated-quake regime, while conventional routing remains damage-blind.
- AV and redirect seeds should be fixed across compared shares to provide nested AV groups and common redirects. Randomness in MATSim itself, scoring, and any external inputs also needs to be controlled/documented for a causal comparison; the runner's two custom seeds alone do not establish full reproducibility.
- The included sweep script is a Sioux Falls workflow. It assumes Sioux Falls damage/hospital defaults, output naming, and cell structure; it does not yet provide a safe, configurable SF sweep and can report a zero shell exit status even when cells failed.
- A valid comparison requires the same network, sample, config, quake time, damage file, redirect parameters, seeds, iteration regime, and output interpretation across AV shares. Results from runs that overwrite or mix outputs are not comparable.
- Current congestion outputs are based mainly on link-entry counts and trip times. Link counts are not vehicle-hours of delay or queue lengths. The scripts do not yet produce GIS-ready network-joined outputs for ArcGIS.

## Reviewer-facing questions to resolve

1. Is the target estimand the AV technology effect, an information/routing advantage, or the combined effect currently implemented?
2. Should AV assignment respect household car availability/license and be calibrated or weighted to a target population?
3. Are 2.0 AV flow efficiency and the effective-closure multipliers defensible for the vehicles and network being studied?
4. Is repeated shock/adaptation the intended regime, or is a clean pre-quake equilibration and one surprise event needed?
5. What constitutes hospital response: time to first hospital arrival, fraction arriving by deadlines, travel time conditional on successful arrival, or another outcome? How should non-arrivals be handled?
6. Are nearest-by-Euclidean hospital choice and the fixed 17% hospital redirect share defensible, and what SF facilities/data support them?
7. Which run seeds, plan histories, and scenario weights are required for uncertainty intervals and reproducible statistical comparisons?
8. What traffic validation and calibration evidence supports applying the SF scenario to emergency response claims?

