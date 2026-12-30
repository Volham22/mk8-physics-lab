# MK8DX vehicle discovery handoff

The baseline is MK8DX 4.0.0 (`main` build `2c336a9b...`) in a 150cc Solo Time Trial with Mario and default equipment. The profile holds the exact executable ID and observed guest addresses. Use it together with the field report when comparing new runs. [Versioned profile](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json) · [Discovery report and commands](docs/mk8dx-memory-discovery.md#field-report)

## Where the model stands

The measured laws are in `models/`, one file each: time base (one update is a fixed 1/60 s step), throttle, coast, brake and reverse, steering with turn drag, frames, the input-path delay (22.5 ms), grass, the Mushroom boost, gravity and air, drift (`v3`, with the hop, the three stages and their boosts, and the automatic drift) and a first wall contact law. `kart-dynamics` implements them, `kart-rapier` drives them on flat ground and the crawled Excitebike lane, `kart-viewer` renders them, and `simulation-runner score` compares free runs with recordings.

Drift v3 passed 9 of 9 new drifts in session `drift-v7` ([evaluation](docs/mk8dx-memory-discovery.md#evaluation-of-drift-model-v3-in-a-new-session-item-60-session-drift-v7-2026-12-30)). The wall law improves plain hits and does nothing for hits in a drift.

## Goal

A player cannot tell the model from the game. The target is "imperceptible", not exact, and errors are ranked by what a player sees. Tolerances agreed for drifts: timing 4 updates, radius 15%, heading 8 degrees, position 40 units.

Every physics change reports the experiments, the metrics before and after, the regression results, the remaining discrepancies and the added assumptions (see `AGENTS.md`). Change one subsystem at a time. Freeze and commit the model before recording its evaluation session, and name the in-sample captures.

## About this list

Only open work is listed, in the order of each section: what a player is likely to notice comes first (a judgement, not a measurement). Item numbers are kept from the earlier list because code, tools and reports cite them, so there are gaps and new items take a new number. Finished items are in the [discovery report](docs/mk8dx-memory-discovery.md) and in Git history (`git show 9239e5f:TODO.md` is the last full list).

## Needs the operator (no new recording)

36. [ ] **Look at the drift picture and drive it.** The assistant has not seen the viewer. Replay drifts and note what is visible: chassis swing after a release, chained hop, sparks, boost flame (`cargo run -p kart-viewer -- --replay experiments/mk8dx-4.0.0-drift-eval2-scenarios.v1.ndjson fB-drift`, also `eE-drift`, `fG-drift`, `fH-drift`). Then try drifts by feel on the figure-8 road (`--figure8`, not yet driven by a person; from item 56).
44. [ ] **Wall perception check.** `cargo run -p kart-viewer -- --replay experiments/mk8dx-4.0.0-wall-eval-scenarios.v1.ndjson wall-eval-v1-ev-L-0.42-s7-341 --wall-law`, then the same without `--wall-law` (blue = recording, red slab = wall).

## Drift

Items 66 to 72, and the notes marked "Code" in the others, come from comparing drift model v4 with the game code (2026-12-30, build `2c336a9b...`). Finished ones are in the [section on drift model v6](docs/mk8dx-memory-discovery.md#drift-model-v6-the-laws-of-the-code-items-66-to-70-2026-12-30). Laws may be taken from the code, but each one must be validated against real captures. "Confirmed" means the rule reproduces the per-update block captures of `drift-v3` to `drift-v8` (126 runs, all training data); "code only" means no capture covers it yet. `kart+N` is an offset in the kart physics object, `D+N` one in the drift object at `kart+1560`. Never commit game code or assets, only addresses, offsets and constants.

69. [ ] **Hop: reversed stick and early release (in the model, not yet seen in a capture).** The stick sum of the hop is in drift model v6. Two parts come from the code only: the sign of the sum at the landing gives the direction, so enough opposite stick reverses the drift; letting `h` go in the hop does not end it, the angle folds into the motion at the landing. Record both.
71. [ ] **Other ends of a drift (code only).**
    - A release without a stage, or a failed or plain landing, while a boost runs also takes the lost speed out of the lateral part, so the total speed drops.
    - Letting the throttle go has one update of grace.
    - `D+260` ends a drift without a boost at 1. It gains 0.015 times the absolute value of `kart+1452` per update, and was 0 in every recorded drift. Hypothesis: Smart Steering.
72. [ ] **Record the cases only the code shows.** One session, after the model is frozen: a short `h` tap with the stick held, a reversed stick in the hop, a plain hop followed by steering, a drift onto grass, an automatic drift longer than 96 updates, a release without a stage during a boost, and boosted releases that still slide at the boost cap on a clear road (the first fresh check of the movement cap of v5).
16. [ ] **Partial stick and analog input.** With `d` the game's stick is 0.5 and the kart turns about 0.44 degrees per update at speed 4.2 to 4.5, but the ground model uses the full-stick rate, 0.90 (`nI`, `mB`). Model the half stick first. Then find a gamepad or another injection path and measure other partial values, partial brake and a possibly analog throttle.
    - Code: in a drift the stick target is `x^2` toward the drift and `1 - (1 - |x|)^2` away from it, which gives the two fitted half-stick values (0.25 and -0.75); outside a drift it is linear.
    - Code only: the full charge step needs 0.71 of the stick toward the drift (the model needs 0.999). An automatic drift ends when the stick falls to 0.05, or 0.3 once a stage is reached, so a half stick keeps it going; the model ends it.
29. [ ] **What the drift model does not know.** One subsystem per change.
    - Grass: the game ends a drift without a boost after some grass updates (rule in 66) and holds a boosted kart at 4.36. The simulation has no surface input.
    - Walls and obstacles: the charge resets and the drift ends (see 46.5).
    - Drops and ramps: the model has no height in a drift, and the hop has a fixed length. Code: it ends when a timer passes 0.6 (0.045 per update, so 14 updates) and the kart is on the ground. 118 of 124 recorded hops last 14 or 15 updates, one 33.
    - Boost panels (speed 9.39) and coins (reference speed 7.825 to 7.875, short speed-up).
    - A mini-turbo with a Mushroom, other racers (was item 17.11).
26. [ ] **Stage 3 on a flat road, and spark colours.** Every recorded stage 3 drift crosses the drop at z = 790, so its whole path is not validated (`pM` fails there). Find a flat place with room. Also open: the spark colours (the purple range in `spark_reference.py` is a guess), what `PRMT` group C is (not the stage 3 boost), and stages 2 and 3 of an automatic drift (never reached).
34. [ ] **Release at other speeds.** Measure the release (swing back, grip, boost) over a range of entry speeds, in both directions.
65. [ ] **Heading offset before a drift.** In the stage 1 runs of `drift-v8` (`qA` to `qE`) the heading is already 1 to 2 degrees off during the drift. Small; the cause is not known. Possible part of it (confirmed as a rule, not as the cause): the direction of motion closes 70% of the gap to its target (`kart+776`) per update, about 0.6 degrees behind in a steady drift. The model has no lag.
28. [ ] **Hop and entry edges.** The entry window edge (between 0.25 and 0.30 s after `h`, one pair of runs, not checked again since v1) and the hop on a slope.

## Walls

Goal: a wall hit with the right speed loss, bounce, yaw kick and recovery. Current law: `models/mk8dx-4.0.0-wall.v1.json`, [evaluation](docs/mk8dx-memory-discovery.md#fresh-evaluation-of-the-wall-law-item-44-live-session-wall-eval-v1-2026-11-29).

46. [ ] **Weak points of the first wall law.** `wall-eval-v1` is now training data, so freeze each change and score it on a new session.
    5. [ ] **Drift hits** (not improved; 39 of 71 matched dev events are plaza drift hits). Needs the drift state and the wall in one world, then the end of the drift and the charge reset.
    1. [ ] **Continuous contact and slide.** The law acts once, the game applies its speed factor at every update in contact. Model the later contacts, the push-out and the slide. The `a8` slide (lateral persistence 0.97 to 0.99 below speed 2) is a test case.
    2. [ ] **Head-on rebounds** (`x` above 0.8): speed after is wrong in sign or size. Record forward hits under 15 degrees from the normal (missing from item 42, as is `drift-wall-b`) and explain the reverse head-on factor (0.46 against 0.02 predicted).
    3. [ ] **Glancing hits and the heading kick.** The kick is instant, the game turns over about 10 updates (held-out heading error 2.0 to 13.5 degrees, 2 events).
    4. [ ] **Reverse speed law** (settled ratio fit rms 0.31, against 0.38 for a constant).
    6. [ ] **Throttle at contact.** Pulsed low-speed runs lose more speed than full-throttle ones at the same `x`; the law has no input for it.
41. [ ] **GDB questions at a wall (live, read-only).** What keeps the speed store running along the wall (74 to 122 writes against 1), head-on forward hits, the right wall, the direction and position updates at contact, and the `e1` path (`0x8018c094`).
38. [ ] **Contacts the mesh does not explain.** The contact at x = -46 (`e1`, `h3`) and five plaza contacts have no mesh wall. Also open: plaza pipes and objects (classed as `wall` today), the octree, other courses.
45. [ ] **Other kinds of hit** ([ranking](docs/mk8dx-memory-discovery.md#beyond-the-first-wall-law-ranking-by-what-a-player-notices-item-45-2026-11-29)): other courses and wall types, hits during a boost or on grass (the barrier of `cap-gate-v1`), hits in the air or on landing, other racers and equipment, kart-to-kart (not possible in Time Trial). Each needs its own evidence.
43. [ ] **Walls are not Rapier colliders.** The contact and its normal come from the scenario, so a free drive has no walls.
37. [ ] **Check the contact event classes** against screenshots and video (`tools/wall_events.py`).

## Other vehicles and mechanics

14. [ ] **Vehicle stat tables.** Only Mario and Baby Mario with default equipment are measured (steering for Mario only). Start from the [game parameter tables](docs/mk8dx-memory-discovery.md#game-parameter-tables-commonmush-400): predict a third racer or a non-standard part with `tools/game_params.py combo`, freeze the prediction, then record, which settles the level rule (`sum - 1` or `sum`) and the driver row order. Also measure: coins for Baby Mario, the tilt (1.4669 degrees), lateral persistence (0.745), turn drag, the mini-turbo values and `factor x multiplier` of the boost gain (from item 27).
18. [ ] **Start boost and boost pads.** The start boost needs the throttle at the right moment of the countdown; boost pads need a course route with them. Measure rise and duration per update and test whether they share the Mushroom's constants. A boost on a ramp is part of item 20.
63. [ ] **Steering while a Mushroom accelerates.** The model still applies the turn drag there, the game does not seem to: it gains 0.355 per update, the model 0.326, so the model is up to 0.28 behind before the cap (`qK`, one run; the code reading agrees). Remove the drag in a Mushroom, freeze, then record two or three new runs. [Evaluation of v4](docs/mk8dx-memory-discovery.md#evaluation-of-drift-model-v4-steering-in-a-boost-session-drift-v8-2026-12-30)
64. [ ] **End of a Mushroom with the brake held.** Speed error up to 0.74 in `qK`; the model ignores the brake while the boost speed falls. Rare in play, cause not checked.
20. [ ] **Flight residuals (left from item 19).** In order of payoff: (a) the horizontal movement in flights after the first ramp rises 0.5 to 0.7 toward the 3D speed before take-off within 10 to 20 updates (peak about 0.98 of it) and then falls; the air law misses it (movement z RMSE 0.4 to 0.7, worse than persistence). The chassis pitch may drive it (it lags the ramp, 9 to 30 degrees in flight); a constant-length rotating vector did not fit. Needs the chassis pitch as an input, or a GDB trace of the direction and speed update. (b) The model takes off about 4 updates before the game's gravity onset on every ramp: probably the crawled road mesh at the crests (a third of the bins are interpolated across the crawl's own flights); re-crawl the crests slowly or measure the ramp geometry directly. (c) The 5% spread of gravity between flights is not damping of the remainder velocity; the merged and duplicated reads around landings (sd 0.043 per update) hide it, so fix the update grouping first. (d) Only Mario, standard equipment and Excitebike's start lane (x = -462) were covered: Baby Mario, other lanes (a 2-D profile) and a boost on a ramp (item 18). (e) The uphill landing gain (1.07 offline) needs the take-off timing of (b) before it can be tested end to end. (f) Landing settle on ramp faces (two or three updates in the game, instant in the model), the path rotation for about 3 updates after take-off (`s1`), roll against banks. Rules from `AGENTS.md` apply: the captures `s1` to `s3` and `f1` to `f4` are training data now.
21. [ ] **Leftovers from closed ground items.** Small, mostly offline. (a) A held-out session for the throttle limit with coins (the HUD showed a coin at the end of `h1` and `h3`, pickup time unknown) and the turn drag under the brake (`h3`). (b) The brake-to-throttle switch through zero that gains half the throttle step for about 3 updates (`dev2`). (c) Late key presses (8 to 22%, host side, unpredictable): a known limit of keyboard captures, not a model error. (d) Steering: 2.7 degrees for taps at speed (key timing against the wall approach), the reverse table below speed 0.5. (e) Grass: other surfaces and courses, Baby Mario, forward throttle with the brake and reverse throttle alone, steering on grass, a grass map from the game world, the overspeed decay after a boost. (f) Mushroom: with the throttle released, braking, steering or on grass, coins, other racers, more than two uses, the four-update tail. (g) Coasting uphill is 0.003 to 0.004 per update low.

## Fidelity and tooling

61. [ ] **Grass in the scoring tools.** (a) The mesh has two grass codes, 6 and 134 (6 + 128), and `tools/drift_scenarios.py --cut-grass` and `tools/drift_state.py` test only for 6. Fix both with a test, then export the drift files again and check whether earlier drift results change. (b) Free runs must be exported with `--surface-labels`: the `-automatic-` files of `drift-eval4` and `drift-eval5` were not, so their speed errors are too high (about 0.4 instead of 0.01 to 0.06).

- [ ] **Position reference point.** The position integrates the movement exactly, so its offset from the chassis centre needs an external landmark (kart against the minimap or a wall). Also repeat the rear-view camera control and a fresh banked-segment run live. It matters for collisions (item 15) and wall contact, not for the free-driving score.
- [ ] **Viewer leftovers.** Render interpolation between 60 Hz steps and a real course mesh. Unverified against the game: the visuals, the flight and the take-off rule. The Excitebike ramp being flat across the lane is unchecked.
- [ ] **Resolver for the vehicle object.** Find a read-only resolver, reconfirm the loader-reported `main` ID before following any chain, and test it after changing course or equipment and after a fresh launch. Include a ghost or a second vehicle as a control for player ownership. The profile records absolute addresses from three matching sessions and has no validated pointer chain.
- [ ] **Which field the vehicle update uses.** The four identical copies cannot be told apart from reads, and the fifth copy alone follows the Mushroom and coin transients. This favors the fifth as the effective limit and shows only agreement. Keep ownership unresolved unless read-only evidence distinguishes the value consumed from the values that mirror it. A model that reproduces the measured curves does not depend on it. [Versioned candidate list](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json)
- [ ] Repeat the **never-boosted one-coin** window. See [one-coin repeat attempts](docs/mk8dx-memory-discovery.md#one-coin-toad-circuit-repeat-attempts-unresolved). The coins lie at about `x` 397, 719 and 1030–1060 near `z` -1700 to -1800. Collect the nearest (`x` ≈ 397) and return along the forward path, or restart and pick it directly, then check the HUD coin count before scoring. Low priority: the coin law is already measured within 0.0003 on Stadium.

30. [ ] **Charge counter and drift variables in the profile.** Their addresses are session-local (physics block `0x216372CE00`; charge at offset 1776, the rest in the report section "Drift model v2"). Add them to a versioned profile after the resolver check, and add `tools/charge_scan.py` to the discovery recipe.
55. [ ] **Where the drift constants come from (optional, live GDB, ask first).** Which come from `PRMT` or other tables. Matters for item 14.

## Resume the experiment

Use a single instrumented Suyu instance with Vulkan and the supplied 22.5.0 firmware in an isolated profile. The firmware dump used here is locally available at `~/Downloads/Firmware.22.5.0`. Record launch metadata and a fresh mapping inventory. The loader-derived `main_build_id` is the identity to compare with the profile. The legacy `game.status.game_build_id` returned the SDK ID on this setup. Key injection needs the operator to accept the desktop's remote-access prompt for each new process; without approval the keys are silently dropped, so run with the operator present or use the long-lived driver's command queue, and test a keypress first. In a race `h` hops and drifts, and `d` halves the stick.

The local `captures/` directories below are ignored by Git. The profile lists the derived validation files. The same directories contain raw page reads and timing, controller logs, minimap video, and screenshots.

- `captures/suyu-discovery-fw225-race-search-v1/` contains the broad and adaptive scans and `trace-c`, the forward/reverse minimap and rear-view validation.
- `captures/suyu-discovery-fw225-repeat-v1/` contains the independent process repeat and the higher-rate `cruise-a` trace.
- `captures/suyu-discovery-fw225-cap-v1/` contains the longer unboosted and Mushroom runs.
- `captures/suyu-discovery-fw225-cap-resume-v1/` contains the matched coin comparison, the early Mushroom controls, and the fresh mapping inventory.
- `captures/suyu-discovery-fw225-cap-rolling-v1/` contains the rolling-entry scouts, the matched racer comparison, and the rendered race-clock analysis.
- `captures/suyu-discovery-fw225-cap-highway-v1/` contains the Turnpike and Excitebike scouts and the Stadium post-Mushroom steady-speed runs.
- `captures/suyu-discovery-fw225-cap-never-boosted-v1/` contains the Toad Circuit never-boosted passes, the course-local telemetry profile, and the one-coin setup and repeat attempts.
- `captures/suyu-discovery-fw225-cap-one-coin-v2/` contains the one-coin repeat attempts, the path retraces that collected three coins, and the coin-step candidate reads. `captures/suyu-discovery-fw225-cap-one-coin-v1/` holds only menu screenshots.
- `captures/suyu-discovery-fw225-cap-gate-v1/` contains the grass and barrier run. Its other trace attempts had no key input because the remote-access prompt was not accepted.
- `captures/suyu-discovery-fw225-time-base-v1/` contains the fast-polling position reads and the guest-time streams for the time-base result (`tb-a` and `tb-b`), plus the menu screenshots.
- `captures/suyu-discovery-fw225-accel-v1/` contains the per-update speed captures for the acceleration law: `mario-a` (standing start, coin pickup, coasts, brake) and `baby-a` (Baby Mario), with menu screenshots.
- `captures/suyu-discovery-fw225-steering-v1/` contains the steering captures `a1` to `a8` (raw orientation, position, movement and speed bytes every 2 ms, with the key log and phase logs), the pilot `run1` and the `check` read. `a6` is the game's highlight replay and is excluded. `run1` is a pilot without the heading alignment.
- `captures/suyu-discovery-fw225-brake-v1/` contains the reverse and brake session: `b1` (throttle and brake combinations, brake taps), `b2` (steering with the brake and in a reverse coast), `e1` and `e2` (reverse across the road to its edge), with menu screenshots. The first key presses of that session were lost to a missing approval and the menu was then run twice, which started a Grand Prix that was quit before any capture.
- `captures/suyu-discovery-fw225-air-v1/` contains the Excitebike flight captures (`t1`, `r1`, `e1` to `e3`, `crawl`). Later flight sessions (`air-v2`, crest, `s1` to `s3`, `f1` to `f4`) are described in their report sections.

Use `tools/asymptote_fit.py` to refit the approach to the speed limit from any capture and its session-local profile, `tools/time_base_capture.py` and `tools/update_counts.py` for update-rate measurements, and `tools/time_base.py` for the race-clock check, and `tools/accel_law.py` to fit the throttle and coast laws from a per-update capture. For steering, `tools/steering_capture.py` records, `tools/steering_plan.py` and `tools/plans/` drive the key phases from the already approved driver process, `tools/steering_fit.py` fits and writes the model, and `tools/steering_law.py` reads any capture and lists its steering windows. The driver patch and the restart pitfall are in the steering section of the discovery report. `tools/frames_check.py` fits the frame relations and scores a capture against them (`fit` and `report`). `tools/brake_law.py` fits the brake, reverse and coast laws and writes `models/mk8dx-4.0.0-reverse-brake.v1.json`, and `tools/plans/make_brake_plans.py` generates the brake plans. `tools/game_params.py` reads the parameter tables, and `tools/run_flight_plan.sh` runs flight plans.

Read through the bridge's bounded API and leave guest memory read-only. Preserve raw observations and references. Record unavailable pages and missed samples as missing. Keep game-specific addresses in versioned profiles and add fields only after an independent measurement and a controlled test distinguish the proposed meaning.
