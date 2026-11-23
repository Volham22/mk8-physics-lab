# MK8DX vehicle discovery handoff

The baseline is MK8DX 4.0.0 in a 150cc Solo Time Trial with Mario and default equipment. Signed forward speed, world position, the orientation basis, and world-space movement per update reproduced across three Suyu launches at Mario Kart Stadium, and the speed-limit behavior was measured again on Toad Circuit. The profile holds the exact executable ID and observed guest addresses. Use it together with the field report when comparing new runs. [Versioned profile](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json) · [Discovery report and commands](docs/mk8dx-memory-discovery.md#field-report)

## Goal: a first playable model

The first target is a minimum viable kart in Bevy and Rapier, built only from our own measurements. It accelerates from rest toward a racer- and coin-dependent top speed, steers, brakes and reverses, takes a boost, and stays on flat and sloped ground. It is judged by the telemetry comparator against recorded runs. Fidelity comes later. Priorities below are ordered by how much each item unlocks for that model. The crates `kart-dynamics` and `kart-rapier` are still stubs, so the model work itself is item 6.

## Done — baseline evidence

- [x] Record two unboosted passes with zero coins and two with one coin on the same Mario Kart Stadium segment. Signed forward speed increased by 0.0470 native units per observed update between the two mean pass medians. All five candidates increased from 7.825 to 7.875. Synchronized world movement reproduced the difference, while the minimap confirmed forward travel and the HUD confirmed coin count. [Matched runs](docs/mk8dx-memory-discovery.md#matched-zero--and-one-coin-speed-runs)
- [x] Distinguish the fifth candidate from the other four in the profile. It briefly rose during coin pickup and tracked the two measured Mushroom plateaus within 0.0013 native units per observed update. The other four retained their coin-dependent values throughout those transients. [Mushroom controls](docs/mk8dx-memory-discovery.md#matched-zero--and-one-coin-speed-runs)
- [x] Test a second single-factor change. At zero coins with the same equipment, switching from Mario to Baby Mario reduced the speed median from 7.7509 to 7.6606 and 7.6610 in two passes, while all five candidates fell from 7.825 to 7.700. The minimap and rendered race clock reproduced the direction of the racer difference and the Mario coin difference across the tested alignments. [Racer and rendered-clock results](docs/mk8dx-memory-discovery.md#racer-control-and-rendered-race-clock)
- [x] Measure practical steady speed after a launch Mushroom has cleared. Two runs per condition met the 1.0 s and 0.015 speed-spread criterion more than 3.7 s after the boost response ended. The medians were about 7.8133 for Mario at zero coins, 7.8630 for Mario at one coin, and 7.6925 for Baby Mario at zero coins. All five candidates were within 0.0121 of the medians, and the rendered reference reproduced the ordering of all three conditions. [Post-Mushroom windows](docs/mk8dx-memory-discovery.md#course-scouts-and-post-mushroom-steady-speed-windows)
- [x] Reproduce the practical steady-speed window **without a boost at zero coins**. Two Mario passes on Toad Circuit met the existing criterion around 7.809 native units per update. Two Baby Mario passes settled near 7.693 with the same equipment, and the rendered reference reproduced the racer effect. The longer run-up starts on the bank before the grid and the scored road is a mild uphill. [Never-boosted Toad Circuit results](docs/mk8dx-memory-discovery.md#never-boosted-steady-speed-windows-on-toad-circuit)

## Priority 1 — Needed for the first model

1. [ ] **Time base and units.** Establish whether the movement field is displacement per game update or time-normalized, the true update rate, and a native-to-metre conversion if one is wanted. Compare successive position changes with the movement vector across several headings and during coast and reverse, and compare the update count with the rendered race clock. Every later parameter depends on this. The current approximately 16.36 ms change spacing is a host-clock observation only. [Fit and clock evidence](docs/mk8dx-memory-discovery.md#limit-approach-fits-coin-steps-and-a-surface-check)
2. [ ] **Acceleration and deceleration law.** Fit the update equation from standing starts and release-to-coast runs, using the existing captures first. We already have the approach to the limit (exponential, about 0.011 per update for Mario and 0.012 for Baby Mario) and the limit's coin and racer dependence (+0.05 per coin, -0.125 for Baby Mario). Still missing: the low-speed part of the curve, any speed or grade dependence, and the decay on throttle release. Carry the exact limiting speed here: fits land 0.001–0.008 under the candidates and a longer flat segment is needed to settle it.
3. [ ] **Steering.** Command versus realized steering and yaw rate at matched speeds, including a stationary control, left and right, and over several speeds. Fit yaw rate against steering input and speed, and the speed lost while turning.
4. [ ] **Braking and reverse.** Brake deceleration, the reverse speed cap and reverse acceleration. The coarse forward and reverse traces give a baseline.
5. [ ] **Frames and turns.** Recheck signed forward speed against the movement projection in turns and on slopes, keeping residuals and lag. Determine the position's reference point on the kart, the axis conventions, and how far the basis follows the chassis or the track surface. Extend the checks across landmarks, both turn directions and a banked or sloped segment, using the rear-view control for camera independence.
6. [ ] **Model and comparison.** Implement the acceleration, steering and braking laws in `kart-dynamics` with fitted parameters kept in a versioned file, wire it to `kart-rapier`, and score it against recorded runs with the telemetry comparator. Report experiments, metrics before and after, regression results, remaining discrepancies and assumptions, as `AGENTS.md` requires.

## Priority 2 — Extends the model

- [ ] **Boosts.** Mushroom, start boost and boost pads: magnitude, duration, decay, and how they lift the limit. The fifth candidate tracks the two Mushroom plateaus within 0.0013 and carries the coin transient (0.4725 above base, decaying in steps of about 0.2), which narrows the search.
- [ ] **Vehicle stat tables.** Repeat the speed, acceleration and steering measurements for other racers, bodies, tires and gliders to learn how the stats combine. We have Mario and Baby Mario with default equipment only.
- [ ] **Surface and traction.** On-road versus off-road limits and friction. The five candidates did not react in a grass run, so the off-road limit lives elsewhere. Find the field that does, one subsystem at a time with paired runs that change only the surface.
- [ ] **Gravity, grade and airtime.** Slope effect on speed, vertical motion, ramps and ground contact. The Toad Circuit uphill confounded the limit fit.
- [ ] **Collisions.** Wall and kart response, bounce and speed loss. A barrier hit exists in the grass run but was not analyzed.

## Priority 3 — Fidelity and open questions

- [ ] **Drift and mini-turbo:** drift state, charge, angle and release boost. Use paired runs that change only the input.
- [ ] **Resolver for the vehicle object.** Find a read-only resolver, reconfirm the loader-reported `main` ID before following any chain, and test it after changing course or equipment and after a fresh launch. Include a ghost or a second vehicle as a control for player ownership. The profile records absolute addresses from three matching sessions and has no validated pointer chain.
- [ ] Repeat the **never-boosted one-coin** window. A later session reproduced the coin pickup and the clean zero-coin line but could not return with exactly one coin; see [one-coin repeat attempts](docs/mk8dx-memory-discovery.md#one-coin-toad-circuit-repeat-attempts-unresolved). The coins lie at about `x` 397, 719 and 1030–1060 near `z` -1700 to -1800 (see the docs). Collect the nearest (`x` ≈ 397) and return along the forward path, or restart and pick it directly, then check the HUD coin count before scoring. Key injection needs the operator to accept the desktop's remote-access prompt for each new process. Without approval the keys are silently dropped, so run with the operator present or use the long-lived driver's command queue, and test a keypress first.
  Original note: The first Toad Circuit pass met the criterion at 7.8579. The two repeat attempts lost alignment or left the center lane. Reconstruct the first pass's heading and lateral position after collecting one coin and resting, and improve the rendered reference enough to resolve the roughly 0.049 change independently.
- [ ] **Exact limiting speeds** beyond the fit. A free exponential fit lands 0.0008–0.0075 under the candidates and approaches them as the window grows. See [fits](docs/mk8dx-memory-discovery.md#limit-approach-fits-coin-steps-and-a-surface-check). An exact value needs a longer flat segment at constant grade.
- [ ] **Which field the vehicle update uses.** The four identical copies cannot be told apart from reads, and the fifth copy alone follows the Mushroom and coin transients. This favors the fifth as the effective limit and shows only agreement. Keep ownership unresolved unless read-only evidence distinguishes the value consumed from the values that mirror it. A model that reproduces the measured curves does not depend on it. [Versioned candidate list](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json)

## Resume the experiment

Use a single instrumented Suyu instance with Vulkan and the supplied 22.5.0 firmware in an isolated profile. The firmware dump used here is locally available at `~/Downloads/Firmware.22.5.0`. Record launch metadata and a fresh mapping inventory. The loader-derived `main_build_id` is the identity to compare with the profile. The legacy `game.status.game_build_id` returned the SDK ID on this setup.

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

Use `tools/asymptote_fit.py` to refit the approach to the speed limit from any capture and its session-local profile.

Read through the bridge's bounded API and leave guest memory read-only. Preserve raw observations and references. Record unavailable pages and missed samples as missing. Keep game-specific addresses in versioned profiles and add fields only after an independent measurement and a controlled test distinguish the proposed meaning.
