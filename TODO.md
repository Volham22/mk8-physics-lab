# MK8DX vehicle discovery handoff

The baseline is MK8DX 4.0.0 in a 150cc Solo Time Trial at Mario Kart Stadium with Mario and default equipment. Signed forward speed, world position, the orientation basis, and world-space movement per update reproduced across three Suyu launches. The profile holds the exact executable ID and observed guest addresses. Use it together with the field report when comparing new runs. [Versioned profile](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json) · [Discovery report and commands](docs/mk8dx-memory-discovery.md#field-report)

## Priority 1 — Verify the normal forward speed cap

- [x] Record two unboosted passes with zero coins and two with one coin on the same Mario Kart Stadium segment. Signed forward speed increased by 0.0470 native units per observed update between the two mean pass medians. All five candidates increased from 7.825 to 7.875. Synchronized world movement reproduced the difference, while the minimap confirmed forward travel and the HUD confirmed coin count. [Matched runs](docs/mk8dx-memory-discovery.md#matched-zero--and-one-coin-speed-runs)
- [x] Distinguish the fifth candidate from the other four in the profile. It briefly rose during coin pickup and tracked the two measured Mushroom plateaus within 0.0013 native units per observed update. The other four retained their coin-dependent values throughout those transients. [Mushroom controls](docs/mk8dx-memory-discovery.md#matched-zero--and-one-coin-speed-runs)
- [x] Test a second single-factor change. At zero coins with the same equipment, switching from Mario to Baby Mario reduced the speed median from 7.7509 to 7.6606 and 7.6610 in two passes, while all five candidates fell from 7.825 to 7.700. The minimap and rendered race clock reproduced the direction of the racer difference and the Mario coin difference across the tested alignments. [Racer and rendered-clock results](docs/mk8dx-memory-discovery.md#racer-control-and-rendered-race-clock)
- [x] Measure practical steady speed after a launch Mushroom has cleared. Two runs per condition met the 1.0 s and 0.015 speed-spread criterion more than 3.7 s after the boost response ended. The medians were about 7.8133 for Mario at zero coins, 7.8630 for Mario at one coin, and 7.6925 for Baby Mario at zero coins. All five candidates were within 0.0121 of the medians, and the rendered reference reproduced the ordering of all three conditions. [Post-Mushroom windows](docs/mk8dx-memory-discovery.md#course-scouts-and-post-mushroom-steady-speed-windows)
- [x] Reproduce the practical steady-speed window **without a boost at zero coins**. Two Mario passes on Toad Circuit met the existing criterion around 7.809 native units per update. Two Baby Mario passes settled near 7.693 with the same equipment, and the rendered reference reproduced the racer effect. The longer run-up starts on the bank before the grid and the scored road is a mild uphill. [Never-boosted Toad Circuit results](docs/mk8dx-memory-discovery.md#never-boosted-steady-speed-windows-on-toad-circuit)
- [ ] Repeat the **never-boosted one-coin** window. A later session reproduced the coin pickup and the clean zero-coin line but could not return with exactly one coin; see [one-coin repeat attempts](docs/mk8dx-memory-discovery.md#one-coin-toad-circuit-repeat-attempts-unresolved). Next, find a return path that does not cross the other coins, and check the HUD coin count before scoring.
  Original note: The first Toad Circuit pass met the criterion at 7.8579. The two repeat attempts lost alignment or left the center lane. Reconstruct the first pass's heading and lateral position after collecting one coin and resting, and improve the rendered reference enough to resolve the roughly 0.049 change independently.
- [ ] Pin down the **exact unboosted limiting speeds** and compare with 7.825 and 7.875 for Mario and 7.700 for Baby Mario. The never-boosted medians were about 0.016–0.017 below Mario's candidates and about 0.007 below Baby Mario's. Measure the remaining drift on a longer window and control for grade before assigning an exact value.
- [ ] Confirm **which field the vehicle update uses**. The fifth candidate's boost response narrows the search. The four remaining candidates are still indistinguishable, and even an exact match to the unboosted plateau could occur in a copy. Seek read-only evidence that distinguishes the value consumed by the vehicle update from the values that mirror it. Keep field ownership unresolved if the evidence only shows agreement. [Versioned candidate list](mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json)

## Priority 2 — Validate field resolution and semantics

- [ ] Find a read-only resolver for the vehicle object. Reconfirm the exact loader-reported `main` ID before following any candidate chain. Test it after changing course or equipment and after a fresh process launch. Include a ghost or a second vehicle as a control for player ownership. The current profile records absolute addresses observed in three matching sessions and has no validated pointer chain.
- [ ] Extend position and orientation checks across known landmarks, both turn directions, and a banked or sloped segment. Use the rear-view control again to check camera independence. Determine the position's reference point on the kart, the axis conventions, and the extent to which the basis follows the chassis or the track surface.
- [ ] Calibrate world distance and timing independently. Compare successive position changes with the movement vector across several headings and during coast and reverse. Record whether movement represents displacement per game update or a time-normalized velocity under each tested condition. The current approximately 16.36 ms change spacing is a host-clock observation. The conversion from native units to physical units remains unknown.
- [ ] Recheck signed forward speed against the movement projection in turns and on slopes. Preserve residuals and potential lag between fields. The existing straight-line and reverse tests give the baseline for separating longitudinal motion from lateral movement and total speed.

## After the baseline checks

- [ ] Discover steering command versus realized steering or yaw rate. Compare controlled left and right inputs at matched speed, including a stationary steering control.
- [ ] Discover brake, drift, boost, and surface or traction state one subsystem at a time. Use paired runs that change only the input or environment relevant to that field. Treat these as search targets with unknown addresses and semantics.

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

Read through the bridge's bounded API and leave guest memory read-only. Preserve raw observations and references. Record unavailable pages and missed samples as missing. Keep game-specific addresses in versioned profiles and add fields only after an independent measurement and a controlled test distinguish the proposed meaning.
