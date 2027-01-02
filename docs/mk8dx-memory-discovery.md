# MK8DX read-only memory discovery

## Observed build and memory layout

The title screen displayed **Mario Kart 8 Deluxe Ver. 4.0.0**. The bridge reported program ID `0x0100152000022000`, AArch64, 64-bit pointers and little-endian byte order. The guest has a 39-bit virtual address space. The emulator was the Linux Vulkan CLI from Suyu v0.0.3, revision `2b16baf506886ab7df9c4df0b48ae43e047aa593`, bridge build `+mk8lab.2`. The observed executable SHA-256 was `825b2b0496885a6eb3a2f254cee23ff930c2caa978cec7d6e54fcfeb740c0182`.

| Static module in load order | Mapped image span in bytes | Loader NSO build ID |
| --- | ---: | --- |
| `rtld` | 16,384 | `d33817c0c763d8faf97d9a6534c19db231ff7271000000000000000000000000` |
| `main` | 20,353,024 | `2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000` |
| `subsdk0` | 7,233,536 | `d9de423efc1512328c3c05378c7cb03173facde3000000000000000000000000` |
| `sdk` | 11,046,912 | `ba520906609c503227871a314a94fb5f6ccbe444000000000000000000000000` |

The process entry is at `rtld`'s base. The loader logs each module's exact runtime base and exclusive end. The client joins those records to the bridge's module bases and startup session marker. The current Suyu global build-ID setter runs for every NSO that loads with a patch manager, so the legacy `game.status.game_build_id` in the earlier report was the `sdk` ID. Use the inventory's `main_build_id` when scoping discoveries to this executable. The module list covers statically loaded NSOs.

The versioned inventories preserve the guest address-space, heap, alias, stack, kernel-map and code-region bounds, plus the exact guest page runs. In the repeat launch, the early sweep saw 39,702,528 bytes of ordinary memory. The title-screen sweep saw 3,221,778,432 bytes of ordinary memory and 92,950,528 bytes tagged GPU-cached. These were sequential scans of live mappings. Kernel region bounds describe reserved virtual ranges and can overlap. The ordinary tag describes bridge read eligibility at scan time.

| Experiment | Observed outcome |
| --- | --- |
| 4.0.0 startup and inventory, repeated on X11 | The bridge returned the same four NSO IDs and completed the address-space inventory. The title screen showed 4.0.0. The streaming check emitted 120 timing observations with zero drops. The idle title-screen run logged a guest instruction fetch at unmapped address zero at 8.67 s. |
| 4.0.0 controller input | L+R advanced the title screen to a loading spinner. Repeated observations stayed there. The log again recorded the unmapped instruction fetch. |
| 1.0.0 comparison with bundled update disabled | The loader reported `main` build `b5c39b5b7c62a88ec25fa897858c874e00000000000000000000000000000000`, AArch32 and 32-bit pointers. The guest also logged an unmapped fetch. L+R reached an empty **Select a Mii** screen. Directional and confirm input did not get past it. This run used its own inventory. |
| Earlier 4.0.0 bridge-disabled control | The prior control reproduced the startup instruction fault with the same update and renderer. [Suyu bridge validation](suyu-bridge.md#validation-results) |
| 4.0.0 with supplied Switch firmware 22.5.0 | With 238 firmware archives staged in an isolated profile, the Mii editor returned success and the game entered a controllable 150cc Solo Time Trial at Mario Kart Stadium. The build ID and renderer matched the earlier 4.0.0 runs. The unmapped instruction fetch was absent from this run's log. |

Suyu synthesized its MiiModel system archive in the runs without firmware. With the supplied firmware installed, the game passed Mii setup and the archived log contained no MiiModel fallback message. The cause of the earlier unmapped instruction fetch remains unverified. [Archived yuzu title compatibility notes](https://yuzu-mirror.github.io/game/mario-kart-8-deluxe/)

Raw evidence is under `captures/suyu-discovery-mk8dx-v1-repeat/` (early and late `inventory*.ndjson`, startup log, timing transcript, screenshots), `captures/suyu-discovery-race-v1/` (4.0.0 controller input and screenshots), and `captures/suyu-discovery-base-v1/` (base-build comparison). Keep the captures, including screen images, local.

## Field report

Four fields were verified in 150cc Solo Time Trials at Mario Kart Stadium with Mario and default equipment. The versioned profile records the exact guest addresses, little-endian encodings, axes, confidence, and build scope. The addresses repeated across three isolated Suyu launches on the same `main` build. General relocation and pointer chains remain unresolved. [Vehicle field profile](../mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json)

| Verified field | Observations |
| --- | --- |
| Signed forward speed | Zero at rest, positive under forward throttle and negative in reverse. Over 453 paired reads, the median difference from the movement vector projected onto the kart's forward axis was 0.000494 in native units. The minimap speed proxy had Pearson `r = 0.983` in the scored trace at a 100 ms video alignment. |
| World position | Three contiguous floats. The third component decreased along the starting straight, with `r = -0.9984` against minimap horizontal displacement. The first and third components stayed fixed in a rear-view camera control. The origin on the chassis and conversion to physical distance remain unknown. |
| Orientation | A contiguous 3×3 orthonormal basis. The determinant stayed within about 0.000001 of +1. The third row tracked forward direction, changed under steering and stayed stable when the camera flipped at rest. |
| World movement | Three contiguous floats. The vector norm matched the sampled magnitude field exactly at binary32 precision in the two validation traces. The median discrepancy against 390 observed moving position steps was 0.00354 native units. |

During the high-rate trace, memory polls were about 4.08 ms apart and median spacing between observed changes was 16.36 ms for these four fields. These are host-clock observations from the bounded read API. The repeat launch reproduced the structural relationships and phase behavior. Its initial acceleration window yielded too little movement for a second independent minimap fit.

A broader sweep compared 570.84 MiB of eligible paused snapshots. A second, adaptive pass sampled a further 2,309.41 MiB before retaining about 4.52 MiB for follow-up. The normalized speed ratio identified a divisor of 7.825 at the start of the run and 7.875 later in the one-coin trace. Five nearby float copies matched that normalization value. The 4.2 s straight-line pull reached 7.278 native movement units per update. The longer pull reached 7.751 before the turn and a loss of speed. A separate Mushroom run reached 9.391 while the reference stayed within the same range. These observations verify a speed normalization value and leave its role as an unboosted steady-state speed limit unresolved.

Raw discovery and validation data are in `captures/suyu-discovery-fw225-race-search-v1/`, `captures/suyu-discovery-fw225-repeat-v1/` and `captures/suyu-discovery-fw225-cap-v1/`. The datasets include per-page times, missing-page indexes, control logs, rear-view stills, video traces and computed field checks.

The first in-race pilot read eight sampled heap ranges totaling 176 KiB per sweep during stationary, accelerating, coasting and left/right steering inputs. At a 50 ms sweep interval, 72 sweeps completed with 3,154 on-time page reads and 14 unavailable reads from one page during the right-steering phase. Screenshots show the kart starting on the grid and ending near a barrier. The pilot used controller timestamps and before/after screenshots, with no calibrated motion reference or repeat runs.

The first pass returned 1,671 stable positive values matching the broad speed-cap filter. Those candidates require a repeatable change in observed steady speed and a comparison to independent measurements. The other four filters produced zero survivors in these sampled ranges. Raw pilot evidence is under `captures/suyu-discovery-fw225-pilot-v1/`, including menu and race inventories, the input log, screenshots, the discovery capture and the candidate report. An earlier diagnostic capture on the race confirmation screen was excluded from the vehicle analysis.

| Priority | Target | Further validation |
| --- | --- | --- |
| 1 | Normal forward speed | Near zero at rest, increases under throttle, plateaus at sustained speed, decreases on release and follows independent course displacement. Include braking or slow reverse and exclude animation rates, wheel speed, HUD caches and boost-only signals. |
| 2 | Speed cap | Remains stable during a fixed-condition run while speed rises or falls. Change one factor that changes the observed steady-speed plateau, repeat each condition and test whether the candidate predicts the new plateau after any independently established scale conversion. Keep boosts and surface-transition caps separate. |
| 3 | Position | Nearby components jointly explain displacement through multiple course landmarks and repeated passes. Measure crossing order, displacement direction and coordinate scale where possible. Separate vehicle, camera, ghost and render transforms using a camera or ghost control. |
| 4 | Orientation | Identify scalar angle, quaternion, or basis through independent left/right headings, including a turn through the wrap boundary or known orthogonal headings. Compare vehicle orientation to camera yaw and steering input. |
| 5 | Additional velocity or equivalent | Compare candidate components with finite differences of independently measured positions across straight runs, turns and coasting. Test vehicle-local and world axes at different headings. If the field tracks per-update displacement, test it under different observed intervals before assigning velocity units. |

The public overlay documents the existence of multiple speed-related signals in its setup. This motivates testing whether the normal speed and cap behave independently. Its published addresses, pointer layout and naming are outside this build's evidence. [MK8/MK8DX Detailed Speedometer Overlay](https://gamebanana.com/tools/12828)

## Matched zero- and one-coin speed runs

On 2026-11-23, Suyu session `7863-222058294526` repeated the MK8DX 4.0.0, 150cc Solo Time Trial baseline on Mario Kart Stadium with Mario and default equipment. The isolated X11/Vulkan launch used firmware 22.5.0 and the executable hash and loader-reported `main` ID listed above. The capture includes a fresh in-race mapping inventory and identifies the game data as real.

The kart reversed past the grid before each pull and started forward near world `z = +1780` to `+1798`. It held full throttle through the same center-lane interval from `z = -800` to `-1200` for about 0.85 s per pass. The interval preceded the coin pickup and the uphill bend. It dropped approximately 1.8 native units in height over 400 units of forward travel. The synchronized HUD showed one coin throughout the first two measured passes and zero throughout the two passes after restarting. The zero-coin passes picked up a coin later, after their measured interval. The analysis used the prior 100 ms video alignment and filtered minimap marker matches by the prior image error threshold. All four passes had zero watch-page read errors.

| Pass | Signed speed median (range) | Forward movement median¹ | All five candidates | Rendered minimap px/host s |
| --- | ---: | ---: | ---: | ---: |
| Zero coin A | 7.7565 (7.7358–7.7724) | 7.7563 | 7.825 | 21.20 |
| Zero coin B | 7.7579 (7.7377–7.7735) | 7.7577 | 7.825 | 21.04 |
| One coin A | 7.8037 (7.7824–7.8208) | 7.8035 | 7.875 | 20.04 |
| One coin B | 7.8046 (7.7833–7.8208) | 7.8044 | 7.875 | 21.42 |

¹ The signed speed and the negative world-`z` component of movement are in native units per observed update.

One coin increased the mean of the two pass medians by 0.0470 native units per observed update, alongside a 0.0500 increase in all five candidates. Speed still rose by 0.036–0.038 over each window. The rendered marker confirmed forward travel. With 10–11 frames per window and variation in host-time slopes, it could not resolve the coin effect. A sustained, independently measured plateau remains open.

The fifth candidate in profile order differs from the other four during transients. In the archived Mushroom trace it reached 9.390 while the other four remained at 7.825. The sampled forward speed peaked at 9.391. In the fresh `runway-a` pass, the fifth candidate reached 8.3475 around the rendered 00-to-01 HUD transition while the other four were at 7.875. Speed peaked at 8.029 during the transient. A similar 8.3475 excursion appears in both archived cap traces. [Build-scoped candidate order](../mk8lab/profiles/mk8dx-4.0.0-time-trial.v1.json)

Two further passes applied one Mushroom early on the same straight, near `z = +1050`, and kept full throttle after it expired. These passes were a separate test of the candidate response.

| Coin count | Other four candidates | Fifth candidate during boost | Median speed in final 0.50 s of boost | Speed dip after boost | Speed at `z = -1200` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Zero | 7.825 | 9.390 | 9.3888 | 7.6739 | 7.7996 |
| One | 7.875 | 9.450 | 9.4488 | 7.7230 | 7.8489 |

Boosted speed varied by less than 0.00002 native units per observed update in each final 0.50 s window. Rendered minimap rates were higher during the boost than in the final unboosted window for both passes. When the Mushroom expired, the fifth value returned to the common coin-dependent value. Speed fell below it and then rose again under full throttle. The fifth candidate tracks the boosted plateau within 0.0013 native units per update. Whether the vehicle update reads it as the active limit remains unresolved, and the other four candidates stayed indistinguishable.

Local evidence is under `captures/suyu-discovery-fw225-cap-resume-v1/`. Derived summaries are `matched-comparison.v1.json`, `candidate-transients.v1.json`, and `post-mushroom.v1.json`. The folder also holds the raw watch pages with read brackets, keyboard logs, synchronized rendered minimap and HUD frames, screenshots, launch and in-race inventories, and the local collection and analysis scripts.

## Racer control and rendered race clock

On 2026-11-23, Suyu session `11645-1175081262081` loaded the same MK8DX 4.0.0 `main` and used the same emulator executable, X11/Vulkan renderer, and firmware 22.5.0. The 150cc Solo Time Trial stayed on Mario Kart Stadium. Two zero-coin runs used Baby Mario, then the character was switched back to Mario for fresh zero- and one-coin runs. The Standard Kart, Standard tires and Super Glider stayed fixed. Fresh inventories and a grid probe verified the title identity and rechecked the watch fields after the racer change. The movement component along the straight agreed with signed speed within 0.00005 in all four window medians.

Each pass used the same reverse trigger and unboosted pull. The comparison window covered world `z = -700` through `-1200` before the coin row and uphill bend. The protocol required at least 1.0 host second and a speed spread no greater than 0.015 native units per observed update to call a plateau. The score used full throttle on the center lane and the rendered HUD to confirm coin count. There were zero watch-page read errors. The nominal 30 fps capture included the minimap and race timer. Rendered rates use subpixel tracking of the icon's horizontal motion against the visible race clock. The range shows the effect of using 0, 50 or 100 ms of host-time alignment for selecting frames.

| Pass | Median signed speed | Speed spread | All five candidates | Rendered horizontal px per race-clock second |
| --- | ---: | ---: | ---: | ---: |
| Baby Mario, zero coins A | 7.6606 | 0.0312 | 7.700 | 20.65–20.73 |
| Baby Mario, zero coins B | 7.6610 | 0.0308 | 7.700 | 20.57–20.65 |
| Mario, zero coins | 7.7509 | 0.0497 | 7.825 | 20.85–20.91 |
| Mario, one coin | 7.7999 | 0.0511 | 7.875 | 21.02–21.04 |

At zero coins, Baby Mario's mean pass median was 0.0901 lower than Mario's while the candidate values fell by 0.1250. Adding one coin to Mario raised the measured median by 0.0490 and the candidates by 0.0500. The relative ordering reproduced in the rendered reference across the tested alignments. The rendered fits had slope standard errors of 0.054–0.075 px per race-clock second, which describe fit scatter and leave other sources of uncertainty open. Speed was rising in every window, so the comparison establishes near-top-speed changes across two controls. A sustained unboosted plateau and its agreement with the candidate values still need measurement.

Backing straight through the final corner took the kart into runoff. The telemetry-guided corner approaches encountered terrain or barriers before they could deliver a high-speed straight entry. These scouting traces were kept outside the plateau comparison. The local evidence, including the predeclared scoring criterion, derived `racer-comparison.v1.json`, raw reads, rendered frames, and analysis scripts, is under `captures/suyu-discovery-fw225-cap-rolling-v1/`.

## Course scouts and post-Mushroom steady-speed windows

On 2026-11-23, Suyu session `14233-2092095642410` used the same MK8DX 4.0.0 loader-reported `main` build, emulator executable, firmware 22.5.0, and X11/Vulkan renderer. All runs used a 150cc Solo Time Trial. The variants kept the Standard Kart, Standard tires and Super Glider.

Toad's Turnpike turned into traffic and a guardrail shortly after the grid. Excitebike Arena had a longer straight, but the center crossed ramps and the attempted side line crossed runoff and hit a barrier. The provisional Turnpike and Excitebike watch fields relocated. A bounded read-only search for the five equal 7.825 floats at their observed relative positions found one candidate group per course. The relocated speed fields read zero at rest and followed forward movement, with median absolute speed-projection residuals of 0.00146 on Turnpike and 0.00369 on the Excitebike center pass. The original Stadium addresses passed the grid probe after returning. These were session-local checks.

Back at Mario Kart Stadium, each pass applied a single Mushroom about 0.22 host seconds after the throttle went down near the rear of the straight. This gave more recovery distance than the earlier Mushroom test. The kart then held full throttle through `z = -700` to `-1200`. The plan required at least 3 host seconds after the fifth candidate returned to its normal value, at least 1.0 host second in the scored window, and a maximum speed spread of 0.015 native units per observed update. The rendered road view confirmed the boost visuals had cleared before these windows, and the HUD showed a fixed coin count during each scored pass.

| Pass | Window (host s) | Time since boost response (host s) | Median signed speed | Speed spread | All five candidates | Rendered horizontal px per race-clock second |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mario, zero coins A | 1.049 | 3.752 | 7.81333 | 0.00796 | 7.825 | 21.03–21.10 |
| Mario, zero coins B | 1.068 | 3.934 | 7.81332 | 0.00780 | 7.825 | 21.03–21.10 |
| Mario, one coin A | 1.029 | 3.716 | 7.86296 | 0.00807 | 7.875 | 21.21–21.26 |
| Mario, one coin B | 1.046 | 3.731 | 7.86302 | 0.00811 | 7.875 | 21.17–21.26 |
| Baby Mario, zero coins A | 1.065 | 3.850 | 7.69251 | 0.00598 | 7.700 | 20.66–20.71 |
| Baby Mario, zero coins B | 1.056 | 3.867 | 7.69254 | 0.00586 | 7.700 | 20.66–20.70 |

All six passed the practical steady-speed criterion. For Mario, one coin raised the mean of the pass medians by 0.04966 native units per observed update. The candidate step was 0.05000. Switching from Mario to Baby Mario at zero coins lowered the mean pass median by 0.12080, with a candidate step of 0.12500. Candidate values exceeded the medians by 0.01167–0.01204 for Mario and about 0.0075 for Baby Mario. The rendered rates preserved the ordering for all three conditions across 0, 50 and 100 ms frame alignments. There were 30–32 matched video frames per window and zero watch-page read errors. Each window still showed a small rise, and each pass included a launch boost. A plateau from a never-boosted rolling entry, the exact limiting value, and the field consumed by the vehicle update remain open.

The local dataset `captures/suyu-discovery-fw225-cap-highway-v1/` preserves launch and in-race inventories, the bounded signature search reads, course scouts, the predeclared scoring plan, and the synchronized road, HUD, minimap and clock captures. The results are in `stadium-post-boost-mario.v1.json`, `stadium-post-boost-baby.v1.json`, and their matching rendered summaries.

## Never-boosted steady-speed windows on Toad Circuit

On 2026-11-23, Suyu session `17216-3236080387461` used the same MK8DX 4.0.0 loader-reported `main`, emulator executable, X11/Vulkan renderer, firmware 22.5.0, 150cc Solo Time Trial, and standard equipment. On Toad Circuit, a fresh sweep found one resting group of five 7.825 values among 7,294 ordinary pages. The session-local profile used the observed group displacement to locate the watch fields. The stationary probe and driving traces confirmed the fields' behavior in this session. The probe repeated after switching to Baby Mario and observed five 7.700 values.

Backing up through the last banked section produced a longer run-up than Mario Kart Stadium. Each scored pull began near `z = +2930` after the countdown and a stop. The preselected scoring interval was `z = -645` through `-1145`, after the mesh deck and before the grass at the bend. The road rose about 4.7 native units over 500 horizontal units. The controller logs show normal acceleration and braking. The road and HUD captures showed no boost visuals or item use in the accepted pulls, and the five candidates stayed equal and constant from the start of each pull. The one-coin setup collected a single coin before realigning and stopping.

| Pass | Window (host s) | Median signed speed | Speed spread | All five candidates | Rendered forward px per race-clock second |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mario, zero coins A | 1.045 | 7.80886 | 0.01136 | 7.825 | 23.31–23.34 |
| Mario, zero coins B | 1.190 | 7.80908 | 0.01091 | 7.825 | 23.21–23.26 |
| Mario, one coin A | 1.076 | 7.85789 | 0.01165 | 7.875 | 23.28–23.33 |
| Baby Mario, zero coins A | 1.081 | 7.69302 | 0.00566 | 7.700 | 22.92–22.97 |
| Baby Mario, zero coins B | 1.091 | 7.69302 | 0.00554 | 7.700 | 22.90–22.97 |

All five passed the existing criterion of at least 1.0 host second and speed spread at most 0.015 native units per update. The one valid one-coin pass was 0.04892 faster than the mean of Mario's zero-coin medians, alongside the candidate step of 0.05000. Baby Mario was 0.11595 slower than Mario at zero coins, alongside the candidate step of 0.12500. The common candidate value was 0.01592–0.01711 above the measured Mario medians and about 0.00698 above Baby Mario's. The rendered projection confirmed sustained forward motion and a lower speed for Baby Mario across all tested alignments. Variation across the 0–100 ms alignments and between Mario's zero-coin repeats overlapped the one-coin result.

The successful one-coin setup ended near `x = -169.65`, `z = -472.37`, and 0.51° of yaw from the straight before the reverse run-up. One repeat lost alignment during the return and struck the roadside. A second reached the scoring interval about 35 native units left of the successful line and lost speed at the end. Both were excluded under the original criterion and retained in the dataset.

These results apply to the Toad Circuit straight and its mild uphill grade. A clean one-coin replicate, an exact limiting value, and evidence of which field the update consumes remain open. The local dataset `captures/suyu-discovery-fw225-cap-never-boosted-v1/` holds the plan, inventories, provisional profile, all raw runs and rejected attempts, independent rendered fits, and analysis scripts.

## One-coin Toad Circuit repeat attempts (unresolved)

On 2026-11-23, Suyu session `24641-6643894030260` used the same MK8DX 4.0.0 loader-reported `main`, emulator executable, firmware 22.5.0, X11/Vulkan renderer, 150cc Solo Time Trial on Toad Circuit, Mario and standard equipment. A fresh bounded search of 7,307 ordinary pages found one resting group of five 7.825 values, and the session-local profile was built from it. No steady-speed window was scored from this session, and it adds no measurement for the one-coin condition.

Observations that carry over to the next attempt:

- The grid rest pose is `x = -161.5`, `z = 1236.0`, yaw 0. The earlier passes' run-up from `z ≈ +2930` is a reversal beyond the grid.
- In the earlier zero-coin passes, `x` stayed within -161.0 to -161.5 for `z = +2750` to `-1250`. In three zero-coin pulls from the grid in this session, a closed-loop heading hold produced no corrective taps. `x` stayed at -161.50 and yaw within 0.002° through `z = -1144`. These pulls start about 1,900 units before the scored interval, less than the earlier run-up, and were not scored.
- While reversing, the steering sense is inverted. The online sign estimate settled at -1 and the heading still oscillated by about ±4° with 40–140 ms taps.
- The earlier coin recipe (setup A, setup B, then a right turn with short throttle) reproduced one coin. The kart then stood near `x ≈ 1070–1130`, `z ≈ -1650` to `-1716`, yaw about 133–135°. A longer throttle after the turn overshot to `x = 1378`.
- Retracing that driven path in reverse with a waypoint follower brought the HUD from 01 to 03 coins in both attempts. One retrace left the road at yaw 69.6° near `x = -144`, `z = -1513`. A coin count other than one does not meet the condition.
- A pause-menu restart returns the kart to the grid with the watch addresses unchanged. A pass started 14 s after confirming Restart missed the countdown. A 24 s wait worked.
- Blind replay of the earlier menu keys ended on "Start Grand Prix?". Toad Circuit is in the Golden Dash Cup. From the Mushroom Cup, press Up twice, then A, Right, A, A, A. Check a screenshot at each step.

Local evidence is under `captures/suyu-discovery-fw225-cap-one-coin-v2/` (inventory, scan, candidate profile, per-attempt reads, controls, video and controller logs). The partial run `captures/suyu-discovery-fw225-cap-one-coin-v1/` contains only menu screenshots.

## Limit-approach fits, coin steps and a surface check

All numbers below come from raw captures already on disk plus the one-coin session `24641-6643894030260`. The reproducible fit is `tools/asymptote_fit.py`. It reads a capture and its session-local profile, takes the flat, never-boosted part of a pull (`z` from 1550 downward), and fits `v = V - A*exp(-k*d)` over distance `d` along `-z`. The fits use the Toad Circuit passes from `captures/suyu-discovery-fw225-cap-never-boosted-v1/`.

| Pass | Candidate | Free limit V, fit to `z = -50` | to `z = -1000` | rms | Fixed-limit rms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mario, zero coins A | 7.825 | 7.8188 | 7.8233 | 0.00038–0.00048 | 0.00087 / 0.00080 |
| Mario, zero coins B | 7.825 | 7.8189 | 7.8234 | 0.00042–0.00050 | 0.00090 / 0.00081 |
| Mario, one coin A | 7.875 | 7.8675 | 7.8727 | 0.00046–0.00054 | 0.00081 / 0.00097 |
| Baby Mario, zero coins A | 7.700 | 7.6978 | 7.6992 | 0.00024–0.00031 | 0.00052 / 0.00047 |
| Baby Mario, zero coins B | 7.700 | 7.6978 | 7.6992 | 0.00034–0.00035 | 0.00058 / 0.00050 |

- The flat section keeps `y` constant at the rest height (101.78 for Mario, 101.51 for Baby Mario) from `z = 1543` to about `z = 312`. After that the road rises about 7 units. The first column uses only the flat part plus the first stretch up to `z = -50`. The second column extends to `z = -1000` over the rise and does not correct for grade.
- The free limit moves up toward the candidate as the window grows: the shortfall is 0.0016–0.0062 at zero coins, 0.0023–0.0075 at one coin and 0.0008–0.0022 for Baby Mario. A limit fixed at the candidate doubles the rms. The residuals are small in both models. The data therefore support a limit within about 0.002–0.008 of the candidate (0.03–0.1%) and do not give an exact value. The measured steps match the candidate steps: one coin raises the extended-window limit by 0.0494 (candidate step 0.0500), and Baby Mario lowers it by 0.1241 (candidate step 0.1250).
- The decay constant per unit of travel is `k` = 0.00140 for Mario and 0.00161 for Baby Mario. At about 7.8 native units per update that is about 0.011 per update for Mario and 0.012 for Baby Mario. It is a descriptive fit parameter. The game's update equation remains unknown.

**Coins beyond one.** In the one-coin session the five candidates read 7.825, 7.875, 7.925 and 7.975 at 0, 1, 2 and 3 coins for Mario with standard equipment. The step is 0.05 per coin and the same for all five copies. Each pickup also briefly raises only the fifth copy to 0.4725 above the new base and returns it to the base in steps of about 0.2 over about 0.2 host seconds (8.3475, 8.1475, 7.9475, 7.875 in one trace). The fifth copy behaves like the base value plus a decaying temporary term. Its Mushroom plateau tracked the speed within 0.0013 earlier.

**Coin positions on Toad Circuit.** After the right bend the first pickup in two runs came near `x ≈ 1030–1060`, `z ≈ -1725` to `-1755`. In two reverse retraces the second and third pickups came near `x ≈ 719, z ≈ -1804` and `x ≈ 397, z ≈ -1713`. The forward path to the first coin passed within about 15–45 units of those two without collecting them. A return that stays on the forward path therefore needs to pass the nearer coins without touching them, or the exactly-one-coin condition needs the nearest coin (`x ≈ 397`) collected first.

**Surface check.** In one run the kart drove from the grid onto the grass to the right and into a barrier. Signed speed was about 5.0–6.0 on the grass and fell to about 1.3 at the barrier. All five candidates stayed at 7.825 through the whole run. None of the five copies varies with that surface or the collision, so a separate off-road limit exists elsewhere, or the surface effect enters after these fields.

**Field ownership.** This evidence leaves ownership unresolved. The four identical copies cannot be told apart from reads of one page, and all five agree in the unboosted plateau. Two read-only observations favor the fifth copy as the effective limit at a given moment: it follows the Mushroom plateau within 0.0013 and the coin transient, while the other four only follow the coin count. Agreement is not proof that the vehicle update consumes it. The speed was far below the pickup value during the coin transient, so the transient does not test it.

**Operational notes.**
- Fresh processes could not inject keys through XTest into the emulator window in this session, though they had earlier the same day. The long-running driver process still could. The operator confirmed the cause: the desktop asks for approval of remote access, and nobody was there to accept it. Unapproved processes are silently ignored. Start a session with the operator present, accept the prompt for each new injector process, and check that a test keypress moves the kart before trusting a trace.
- Pause-menu Restart needs a wait of about 24–26 s before throttle works. A restart resets coins.
- The kart sat on the pause menu in one pass, and no input reached it. Check a screenshot before a pass.

## Time base: one update is a fixed 1/60 s step

The question was whether the movement and speed fields are a displacement per game update or a velocity scaled by elapsed time, and what the update rate is. The answer is a fixed step of 1/60 s of game time. The evidence has three parts.

**1. Fast polling.** On 2026-11-23, Suyu session `36489-10047535691290` (captures in `captures/suyu-discovery-fw225-time-base-v1/`) ran a Mario Kart Stadium Time Trial, 150cc, Mario and standard equipment. The position triple was polled about 28,000 times per second (505,496 reads in the first run, 741,000 in the second) while a second connection streamed the bridge's guest-time channel. Guest time ran at 1.000000001 times host time in both runs.
- Position changes arrived once per update. In the second run, with speed above 1.5, every observed change moved by one movement step (`|Δposition| / |movement|` median 1.0018, 1st–99th percentile 0.97–1.03). This held for gaps of 12 ms to 80 ms.
- A time-scaled velocity would move farther across a longer gap. Regressing displacement per step on gap length gives a slope of -0.017, against 1 for time scaling. Sixteen gaps of 25–57 ms (emulator or reader stalls) still moved exactly one step.
- The fields are therefore displacement per update. The speed field is the same quantity along the kart's forward axis.
- Counting updates gives 59.99 per second over 17 s in the first run and 59.8–60.2 over 50 s in the second, depending on how multi-update gaps are counted. The uncertainty is about ±0.3% from frame pacing. This does not separate 60 from 59.94 Hz.

**2. Rendered race clock.** On the earlier captures, `tools/time_base.py` integrates signed speed over the acceleration leg. Distance divided by that integral gives 59.6–60.0 updates per race-clock second for the five Toad Circuit passes (host rate 55.0–58.9, because the emulator ran below real time) and 59.9–60.9 at Mario Kart Stadium. The race-clock rate stays near 60 while the host rate varies, so the game counts its own steps. The displayed race time is not quantized to 1/60 s and cannot refine the rate.

**3. Jitter.** Single-update gaps average about 16.68 ms with a standard deviation of about 0.7 ms, but with a heavy tail from 12 ms to 25 ms and occasional stalls. This host jitter does not change the step size.

**Model consequence.** Advance the model in fixed steps of 1/60 s, with speed and movement in native units per update. A per-second figure is the per-update figure times 60. The 7.825 limit corresponds to 469.5 native units per second at zero coins.

**Units.** Position and movement stay in native units. A conversion to metres needs an independent length reference that these runs do not provide, so the Rapier world scale is a modelling choice, not a measurement.

**Reproduce.** `tools/time_base_capture.py` records the fast reads and the guest-time stream. `tools/update_counts.py <run> <label>` produces the gap table, regression and rate. `tools/time_base.py` produces the race-clock estimate from older captures.

## Longitudinal law: acceleration and coasting per update

Mario Kart Stadium Time Trial, 150cc, standard kart, tires and Super Glider. Speed is the signed forward speed in native units per update. The captures poll the speed field about 28,000 times per second, so each distinct value is one game update. The fitted parameters are in `models/mk8dx-4.0.0-longitudinal.v1.json`, and the fitting tool is `tools/accel_law.py`. The sources are the earlier `cruise-a` capture and two new runs (`mario-a` and `baby-a` in `captures/suyu-discovery-fw225-accel-v1/`, one Suyu session, Mario then Baby Mario).

| Phase | Law | Mario | Baby Mario |
| --- | --- | --- | --- |
| Full throttle | `v += rate * (limit - v)` | rate 0.010498–0.010505, limit 7.8251 and 7.8249 at zero coins | rate 0.012000, limit 7.6999 at zero coins |
| Throttle released | `v *= 1 - drag` | drag 0.020004–0.020013 | drag 0.019999 |

- **Throttle.** The increment per update is a straight line in speed from zero up to the limit. The fit residual rms is 0.0002 over a single window, and the quadratic term is negligible (coefficient -4e-7). The first update after the throttle goes down already adds `rate * limit` (0.08216 observed, 0.0821625 predicted), so there is no ramp.
- **Limit.** The fitted limit equals the candidate value to within 0.0003: 7.8251 and 7.8249 (candidate 7.825, zero coins), 7.874 after a coin pickup (candidate 7.875) and 7.6999 for Baby Mario (candidate 7.700). The earlier Toad Circuit extrapolations landed 0.001–0.008 low because the fitted window was short and the road rises there.
- **Coins.** One coin raises the limit and leaves the rate unchanged: a burst begun after a pickup fit rate 0.010499 with limit 7.874.
- **Racer.** Baby Mario has a higher rate (0.0120) and a lower limit (7.700). The drag is the same.
- **Coast.** Speed is multiplied by 0.98 every update, with no constant term. This held from 7.7 down to 0.4.
- **Grade.** Increment residuals showed no dependence on road grade between -0.09 and +0.009 (coefficient 0.0001, with 490 steps).
- **Free run.** Starting from a single standing speed and applying the law for 495 updates reproduced the recorded speeds within 0.008 (rms 0.0006). 253 Baby Mario updates stayed within 0.002, and coasts of 141 to 144 updates stayed within 0.0011.

Not covered: reverse and brake (the reverse speed settled near -4.0 in the same runs; item 4 of the TODO), other racers and equipment, speed above the limit after a boost, binary versus analog throttle, and the coin step for Baby Mario. One new coast window ended in a wall hit, and one in a post-boost transient, and both were left out.

## Steering law: yaw-rate response, stick shaping and turn drag

Mario Kart Stadium Time Trial, 150cc, Mario with the standard kart, tires and Super Glider, zero coins, on the starting straight. On 2026-11-23, Suyu session `43490-12340087847403` (same MK8DX 4.0.0 `main` build, emulator executable, firmware 22.5.0 and Vulkan renderer as the other sessions) recorded the captures `a1` to `a8`, a pilot capture `run1` and a one-second `check` in `captures/suyu-discovery-fw225-steering-v1/`. The fitted model is `models/mk8dx-4.0.0-steering.v1.json`, built by `tools/steering_fit.py`. Heading is `atan2(forward_x, forward_z)` from the third row of the orientation basis, so the starting straight reads +-180 degrees. The yaw rate `r` is the heading change per update in degrees. Speed is the signed forward speed per update.

**Input.** Suyu maps the keyboard to the left stick through its stick-from-buttons helper. With analog emulation off, the default (`emulate_analog_keyboard` is false in `src/common/settings.h` and the session's config does not set it), that helper outputs exactly +-1.0 while a key is down and 0 otherwise (`src/input_common/helpers/stick_from_buttons.cpp`). All responses below are therefore to full deflection. That helper adds no smoothing. The later emulator stages (SDL, HID and npad handling) were not inspected, so whether the shaping seen in the data comes from the game or from them is unverified.

**Method.** One long-lived driver process injected the keys from timed phase plans (`tools/plans/steering-v1.json`, generated by `tools/plans/make_steering_plans.py`), so a single remote-access approval covered the session. `tools/steering_capture.py` polled the orientation and speed blocks every 2 ms through the read-only bridge, about 485 reads per second, and kept the raw bytes. Between pulse pairs the plan read the heading read-only and steered back toward the road axis, so the kart stayed on the road. Every observed change of the basis was one update: the position step divided by the speed was 1.00 for every step above speed 1 in four captures and for 99.6% of them in the fifth. The plans were: `run1`, left first, with pulse pairs at rising speed in reverse and forward (captured as a1 and again as a5); `run2`, right first (a2); `run3`, long holds at full speed (a3); `run4`, pulses while coasting (a4); `hi1`, pulses near the speed limit (a7); and `val1`, pulse lengths and a reverse start unlike the fitted runs (a8).

| Finding | Observation |
| --- | --- |
| Stationary control | With the kart at rest, 1 s of Left and 1 s of Right (about 60 updates each, 533 reads) changed the heading by at most 0.00013 degrees. This held in all five captures that contain it (ten holds), with speed exactly 0 throughout. Steering has no effect at rest. |
| Direction | Moving forward, Left raises the heading and Right lowers it. In reverse the sign flips: Left lowers the heading. Left and Right gave the same magnitude within 0.003 degrees per update at matched speed (for example 0.7943 and 0.7926 at speed 5.64 and 0.7903 and 0.7907 at 5.68). |
| Step response | From a steady yaw rate of zero, the first update after a key reaches the game adds 0.62 to 0.64 of the steady rate and the next ones reach 0.88, 0.965 and 0.99. Switching from Left to Right gives `-1, 0.26, 0.76, 0.93, 0.98` of the steady value, which is the same curve doubled (`2 * step - 1`). A two-stage filter with gains 0.90 and 0.70 reproduces both. |
| Release | After the key is released the yaw rate decays by a constant factor per update, much slower than it rises. The factor depends on speed: 0.84 at speed 5.6, 0.83 at 6.2 and 0.88 in reverse at 3.5. It is `1 - (0.050 + 0.0194 * speed)` going forward. |
| Steady rate against speed | The steady yaw rate falls with speed. Going forward it is 0.33 at speed 0.25, rises to 1.05 near 0.75, then 1.02 at 1.5, 1.00 at 2.5, 0.88 at 4.6, 0.80 at 5.6 and 0.65 near 7.4 degrees per update (about 39 degrees per second there). Reverse turns are slower at the same speed: 0.89 at 3 and 0.83 at 4. |
| Input latency | The first change in the response came 28 to 35 ms after the logged key event for 16 of 21 high-speed pulses (a1, a2, a4, a5) and 41 to 81 ms for the other five, which is about 2 to 5 updates. The phase of the host event inside the game frame sets this, so the plan cannot control it and the fit reads the alignment from the response. |
| Speed lost while turning | With the throttle held, speed stops rising during a steady turn. The loss per update, the throttle law's gain minus the observed speed change, divided by speed, was 0.0041 (0.00406 to 0.00425) in every plateau speed bin from 1.3 to 6.4, while the yaw rate fell from 1.02 to 0.72 over those bins. It does not depend on the yaw rate. The fitted `C` is 0.0040. Without steering the throttle law holds to 0.0003, so the whole residual is the turn. One clean coast pulse (a4) fits the same `C` within 1%. |
| Loss has its own shaping | The loss rises faster than the yaw rate (0.76, 0.97, 1.00 of its plateau against 0.64, 0.89, 0.97) and falls away after release by a factor of about 0.69 per update, while the yaw rate falls by about 0.84. It is not a function of the yaw rate alone. |

**Model.** Per update, with `u` = +1 for Left, -1 for Right and 0 otherwise as the game sees it:

```text
stick    f = f + a_on * (u - f)                  key down;   f = f * (1 - a_off)   released
rate     r = r + b * (sign(v) * R(|v|) * f - r)  b = b_on while a key is down, 0.050 + 0.0194 * |v| after release
loss     m = m + c_on * (1 - m)                  key down;   m = m * (1 - c_off)   released
speed    v = v + drive(v) - C * v * m            drive is the throttle or coast law of the longitudinal model
```

| Parameter | Forward | Reverse |
| --- | ---: | ---: |
| `a_on`, `b_on` | 0.907, 0.698 | 0.930, 0.682 |
| `a_off` | 0.685 | 0.691 |
| `b_off` = intercept + slope * abs(v) | 0.0500 + 0.0194 | 0.0527 + 0.0184 |
| `c_on`, `c_off`, `C` | 0.784, 0.306, 0.00400 | not fitted (needs the reverse law) |

`R(v)` is a table, interpolated linearly. Forward knots (speed: degrees per update): 0: 0, 0.25: 0.329, 0.5: 0.935, 0.75: 1.053, 1.0: 1.027, 1.5: 1.023, 2.5: 0.999, 3.4: 0.953, 4.6: 0.882, 5.6: 0.798, 6.2: 0.740, 6.8: 0.669, 7.2: 0.646, 7.5: 0.656. Reverse knots: 0: 0, 0.5: 0.960, 1.0: 1.013, 2.0: 0.944, 3.0: 0.885, 4.0: 0.827. The last two forward knots differ by 0.01, which is within the scatter of two segments. A table is a fit to 22 forward and 12 reverse pulse segments and does not claim the game uses one.

**Validation.** The model was first fitted on a1, a2 and a3 only (11 forward and 5 reverse segments) and scored on the other captures. The scoring is open loop for yaw (the observed speed drives `R`) and, for the joint figure, a free run from the first observed speed in which the predicted speed drives the yaw law. Segments are cut at the first update with a wall hit (a speed drop above 0.25, a yaw-rate jump above 0.25 with the key state unchanged, or a heading more than 45 degrees off the road axis). These are event criteria, applied before fitting and not chosen from residuals. a5 repeated the a1 plan with different host timing. a4, a7 and a8 used input patterns, speeds and a reverse start that the fit never saw.

| Held-out segments | Forward (11) | Reverse (7) |
| --- | ---: | ---: |
| Yaw-rate rms, median and worst (degrees per update) | 0.0044, 0.0111 | 0.0023, 0.0639 |
| Heading error at the end of a segment, worst | 0.17 degrees (0.5% of the heading change) | 1.54 degrees (1.3% of the change) |
| Free-run speed rms, median and worst | 0.0060, 0.0118 | not modelled |
| Free-run speed, largest error | 0.021 | not modelled |
| Free-run yaw-rate rms, median (degrees per update) | 0.0044 | not modelled |

The worst reverse segment is the reverse start from rest (a8, 34 degrees of heading change, error 1.54 degrees, 4.5%). The fitted runs had no reverse pulse below speed 1.4, so the reverse table below 1.0 was an extrapolation until a8 was included in the final refit. Without that segment the worst reverse yaw-rate rms is 0.0085. The published parameters come from a refit on all clean segments (22 forward, 12 reverse). In sample the forward yaw-rate rms is median 0.0036 and worst 0.011, and the reverse median 0.0020 and worst 0.0275.

| Before and after on the same 18 held-out segments | Forward yaw rms, median | Reverse yaw rms, median | End heading error over change (forward, reverse) |
| --- | ---: | ---: | ---: |
| Constant 0.85 degrees per update, no filtering | 0.206 | 0.259 | 0.46, 0.38 |
| Speed table, no filtering | 0.177 | 0.263 | 0.40, 0.36 |
| Constant 0.85 with the two filters | 0.077 | 0.044 | 0.14, 0.07 |
| Full model | 0.0044 | 0.0023 | 0.005, 0.013 |

There was no earlier steering model. The first three rows are naive baselines scored the same way. The rows show that both the speed table and the filter shaping matter.

**Discrepancies and assumptions.**
- The key alignment is read from the response, so the model is checked against inputs aligned to updates and says nothing about how the host edge maps to an update. A few transitions show a one-update shift with a small first step. The a2 segment at 20.2 s has a yaw-rate error up to 0.04, likely from this.
- The fit cuts segments at wall contact. In the long holds (a3, a8) contact ended the usable response at about 0.65 s, so steady turns longer than that are not covered.
- `R` above speed 7.0 rests on segments from three captures (a3, a4, a7). Speeds from 7.5 to 7.83 have no clean pulse.
- The two filter stages are named by their behaviour. Whether they come from stick processing in the emulator, the game's input handling or its vehicle dynamics is unresolved. The gains are close to 0.9 and 0.7 and the decays to 0.31 and 0.69, but that pattern is a hypothesis and not a verified constant.
- The loss and yaw state differ in release speed, so they are not one state. A simple state shared by both did not fit.
- Everything is for full deflection. The response to partial stick is unmeasured, and the keyboard cannot produce it.
- The throttle law used in the speed check is the longitudinal fit. Its residual was 0.0000 with sd 0.0003 over 83 updates without steering in these captures, so it carried over.

**Excluded runs.** The capture `run1` (the first attempt, before the closed-loop alignment phases existed) hit the wall while coasting after reverse and is kept as a raw pilot capture. `a6` recorded the game's highlight replay, because the results menu was showing and the restart keys chose "View Highlight Reel". It is kept raw and excluded from every fit.

**Reproduce.**

```sh
python3 tools/steering_fit.py publish captures/suyu-discovery-fw225-steering-v1 \
    --train a1 a2 a3 --test a5 a4 a7 a8 --out models/mk8dx-4.0.0-steering.v1.json
python3 tools/steering_law.py series captures/suyu-discovery-fw225-steering-v1 a1 17.3 18.5
```

The driver is `build/suyu-discovery-drive.py`, which Git ignores. It gained one action so the plans run inside the process that was approved for key injection (a new process needs a new approval). Add this branch beside the other actions, then start it as before and queue `[{"phases": <plan>, "label": "a1"}, "screen"]` in its command directory:

```python
elif isinstance(action, dict) and "phases" in action:
    spec = importlib.util.spec_from_file_location("steering_plan", args.root.resolve() / "tools/steering_plan.py")
    plan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plan)
    window = emulator_window(pid)
    plan.run(output, action["label"], action["phases"], lambda keys, state: key_events(window, keys, state, stream))
```

Start `tools/steering_capture.py RUN PROFILE LABEL --seconds N` about one second before queueing the plan. It never presses a key. Restart the race between plans with `[["m"], 0.17], 0.8, [["Down"], 0.17], 0.6, [["a"], 0.23]` and a screenshot: that sequence picks Restart only from the pause menu. After a race ends the menu starts on "Retry" and the same keys chose "View Highlight Reel" (capture `a6`), so confirm the menu in a screenshot first.

`steering_fit.py` reads `*.steer.ndjson` captures, the shared `keyboard.ndjson` and the `*.controls.ndjson` phase log. `steering_law.py` also reads the older page-read captures, and `windows` lists the steering key windows in them.

## Reverse and brake law

Mario Kart Stadium Time Trial, 150cc, Mario with the standard kart, tires and Super Glider, zero coins, keys `s` (brake and reverse) and `a` (throttle) as digital buttons. The fits use the steering captures (`a1` to `a8`), the older `mario-a` and `baby-a` reverse run-ups, and a new session on 2026-11-24 (Suyu session `50876-15183027211552`, same `main` build, emulator, firmware and renderer) with the captures `b1`, `b2`, `e1` and `e2` in `captures/suyu-discovery-fw225-brake-v1/`. The model is `models/mk8dx-4.0.0-reverse-brake.v1.json`, built by `tools/brake_law.py publish`. The phase plans are `tools/plans/brake-v1.json`, generated by `tools/plans/make_brake_plans.py`. They run through the driver's `phases` action described in the steering section. `b1` holds throttle and brake combinations and brake taps, `b2` steers while braking and in a reverse coast, and `e1` and `e2` reverse with a small heading offset so the kart crosses the road and meets its edge.

| Finding | Observation |
| --- | --- |
| One brake and reverse law | While `s` is held, `v = v + 0.014 * (-4.0 - v)`. This holds from rest into reverse, from forward speed down through zero and on into reverse, with no pause at zero. Speed approaches -4.0 exponentially (-3.973 after about 360 updates). |
| Fit quality | Eight reverse run-ups from rest (six from the steering and brake sessions and the older `mario-a` and `baby-a`) share one slope: rate 0.01396, rms 0.00029 over 2917 updates, caps -3.997 to -4.003. `mario-a` and `baby-a` fit separately to rate 0.01400 and cap 3.9997 and 4.0000, so Baby Mario has the same reverse law as Mario. |
| Braking from forward speed | Nine windows (starting speeds 0.3 to 3.6) share one slope: rate 0.01396, rms 0.00032 over 691 updates. Seven have an intercept of -0.0560 and caps of -4.007 to -4.011. The other two are off-road (below). In the older captures, 38 of 42 Stadium brake windows, most from speed 7.7 to 7.9, hold the road law with an offset below 0.002. |
| Coast | No key: speed is multiplied by 0.98 per update going forward (the earlier law) and by 0.95 in reverse (0.0500 in both reverse windows, from -2.5 and -0.56). |
| Throttle while reversing | With `a` held and speed below zero the speed rises by a constant 0.0794 - 0.0002 * v per update (mean 0.0799, speed -3.8 to -0.1), not by the forward law's `0.0105 * (7.825 - v)`, which would give 0.12. After the speed crosses zero, the increment runs 0.0055 below the forward law over speeds 0.1 to 2.5 (39 updates). |
| Both keys | Moving forward with `a` and `s` held, the throttle and brake terms add: from a normal forward run (speed 2.3 to 6.1, 57 updates) the residual against their sum is -0.0006 (sd 0.0002). Right after a reversal (speed 1.1 to 2.6, 87 updates) it is -0.0039, which is the same shortfall as above. The brake wins: at speed 6.2 both keys lose speed at about 0.12 per update. |
| Key lag | A brake press first shows in the speed 0 or 1 updates later in all 12 presses read from the speed trace (0 when starting from rest or with both keys, 1 otherwise), and the window fits put one at 2. This is the same variable lag as the steering key. |
| Turn drag with the brake | While steering with `s` held, speed is lost at `0.00404 * speed * m` per update, the same constant as with the throttle (0.0040). The state `m` rises with 0.744 and decays by 0.78 per update (forward throttle: 0.784 and 0.69). 19 segments in reverse and in braking from speed. The free-run speed error is 0.012 median and 0.39 in the worst segment. |
| Steering law with the brake | The steering model, fitted without these captures, holds when braking from speed 7.2: yaw-rate rms 0.023 and 0.04 degrees of heading error over a 10 degree turn. A reverse start from rest scored 0.0275 and 0.2 degrees over 34 degrees, and reverse pulses at speeds 2 to 3.4 scored 0.0035 and 0.0113. |

**Off-road surfaces.** The brake law gains a constant offset of +0.028 on some surfaces, which leaves the rate alone and halves the reverse cap to -2.0. In `e1` the kart reversed from x = 185 across the road with the road law holding for 258 updates (largest residual 0.0012) until it touched a wall at x = -46.1. Beyond the wall, at x = -112 to -70 and z = 1014 to 1161, the residual was a steady +0.0280 and the speed settled at -1.985, which is a cap of 1.999. `e2` drifted to x = 438 with the road law exact until a wall. Two of the nine windows braking from forward speed carry offsets of +0.0285 and +0.0287 (a2 at x = 342, z = -830 and a3 at x = -29, z = -1143) and the other seven are exact, so the road edge is not at a fixed x. Of 66 brake windows in the older captures, 50 follow the road law with an offset below 0.002 (Stadium 26 of 30, the time-trial profile 12 of 12, Toad Circuit 11 of 21, Excitebike 1 of 2, Turnpike 0 of 1). Nine of the ten other Toad Circuit windows have offsets of 0.0280 to 0.0295, a cap near 1.9 to 2.0. The remaining seven windows (one Toad Circuit, one Excitebike, one Turnpike, four Stadium) range from 0.0052 to 0.0732, in runoff and scouting runs, and are not interpreted. This is a surface effect, so it belongs with the Surface and traction item of the TODO. Wall contact was avoided in all fits and is not modelled.

| Before and after (the same windows) | Residual rms, coast-only model | Residual rms, brake law |
| --- | ---: | ---: |
| Reverse run-ups from rest (8 windows, 2917 updates) | 0.177 | 0.00029 |
| Braking from forward speed, road (7 windows, 513 updates) | 0.088 | 0.00015 |
| Braking from forward speed, off-road (2 windows, 178 updates) | 0.041 | 0.0287 (about 0.0003 with the window's own offset) |

There was no earlier reverse or brake model. The baseline is the throttle and coast model, which has no brake term.

**Discrepancies and assumptions.**
- The pooled rate 0.01396 and cap 4.0018 differ by 0.3% and 0.05% from the exact-looking 0.0140 and 4.0 that the two older run-ups give alone. The constants in the model are 0.014 and 4.0.
- The release of the brake was not measured on its own. The coast law applies afterwards, but the number of updates before it takes over was not isolated.
- The steering law mispredicts two cases the fitted runs did not cover. After a key release at speed below about 0.5, the observed yaw rate decays by about 0.89 per update where the model gives 0.94, which left 3.5 degrees of heading error over a 10 degree reverse coast pulse. A 0.12 s tap from rest (`e1`, `e2`) was off by 23% (3.5 of 15.2 degrees). Both point at the low-speed part of the steering model, which has little data. They are open in the TODO.
- The shortfall of the throttle term after a reversal has no explanation. State that decays or depends on the history of the speed would fit and was not tested.
- Everything uses digital keys. Partial brake input is unmeasured.
- Only Mario and Baby Mario were run in reverse, both with default equipment.

**Excluded runs.** The first menu attempt in the brake session lost its key presses and then ran the menu twice, which started a Grand Prix. It was quit before any capture. No capture from it exists.

**Reproduce.**

```sh
python3 tools/brake_law.py publish --out models/mk8dx-4.0.0-reverse-brake.v1.json
```

## Frames and turns

Offline analysis of the recorded captures, with no new emulator run. `tools/frames_check.py` reads the steering captures `a1` to `a8` (Stadium, 2 ms polling of the orientation, position, movement and speed blocks) and the five Toad Circuit never-boosted passes (page reads). One update is one distinct orientation basis, and the last read of each update supplies its position, movement and speed. Fit and metrics are in `models/mk8dx-4.0.0-frames.v1.json`. `a6` (highlight replay) is excluded as before. Measurements below are on 150cc Solo Time Trial, Mario or Baby Mario, standard equipment, keyboard input, MK8DX 4.0.0 `main` build `2c336a9b...`.

| Finding | Observation |
| --- | --- |
| Axis convention | The basis is right-handed with determinant +1 (cross product of rows 0 and 1 minus row 2: at most 4e-7). Row 0 is the kart's left axis (its heading is +90.00 degrees from the forward row's, and Left raises the heading), row 1 is up, and row 2 is the chassis forward axis. At the Stadium start the forward row is `(0, -0.0256, -0.9997)`, so the course axis is -z. The earlier labelling of row 0 as a generic first basis vector holds, and its direction is now known. |
| Position and movement | The position step of an update equals the movement vector of the same update (lag 0: median difference 0.0006 to 0.0027, 0.0006 to 0.0009 on Toad; lags of -1 and +1 give 0.015 to 0.05 on Stadium). The position therefore integrates the movement and says nothing independent about where on the kart it sits. |
| Chassis tilt | On flat ground the movement has no vertical component (exactly 0), while the chassis forward row has `y = -0.02559` and the up row has `z = -0.0256`. The chassis is pitched nose-down by 1.4669 degrees (per capture 1.4663 to 1.4669, and 1.4753 in both Baby Mario passes). It is the same at rest and at every speed. On flat Toad Circuit stretches the path climb angle exceeds the chassis pitch by 1.467 degrees (5th to 95th percentile 1.37 to 1.95). Over whole passes, with pitch from -27 to +8, the median stays 1.467 and the spread widens to 0.0 to 3.1 degrees where the road facets change faster than the pitch. |
| What signed speed is | On straight flat stretches `|v|` equals the movement norm to 0.00000, and the projection of the movement on the chassis forward row is smaller by exactly `(1 - cos 1.4669 deg) * |v|`, 0.0020 to 0.0025 at speeds 7 to 7.8. Signed speed is the movement projected on the **ground forward axis** `F' = cos(a) F + sin(a) U`, `a = 1.4669 degrees`. Residual rms of `v` against that projection is 0.0001 to 0.0004 on the five clean Stadium captures, against 0.0014 to 0.0017 for the chassis row and 0.0009 to 0.0023 for the movement norm. The 0.000494 median offset in the profile is this tilt. |
| Movement in turns | The movement does not follow the chassis. Its component across `F'` decays by 0.745 per update instead of following the rotation: `M[n] = v[n] F'[n] + 0.745 * (M[n-1] - (M[n-1] . F'[n]) F'[n])`. The direction of travel lags the heading by about 2.9 updates on average (rms angle between movement and chassis heading 1.5 degrees in `a1`, `a2` and `a5`, and 0.12 with the equivalent first-order direction filter). One-step fits in clean runs give 0.745 to 0.750 in each speed bin from 0.3 to 8, forward and reverse. The fitted gain is 0.255. |
| Speed loss in turns | With `v = M . F'` the speed is the along-axis part only, so the lagging cross part is what separates `v` from the movement norm, by `|M| (1 - cos(slip))`: 0.03 to 0.07 at slips of 5 to 8 degrees and speed 6.7. The turn drag of the steering law is a separate effect on `v` itself. |

**Fit and held-out checks.** The gain is fitted on `a1`, `a2` and `a5` (rms 0.0052 in vector length, horizontal). The metric is the length of the horizontal movement error vector, in native units per update, of a free run that is seeded with the observed movement at the start of each segment and driven by the observed basis and speed. Segments are cut where the movement vector jumps by more than 0.3 or the speed by more than 0.3 in one update.

| Capture | Role | Horizontal error, `v * F'` | Horizontal error, recursion | Speed rms against `M . F'` |
| --- | --- | ---: | ---: | ---: |
| `a1`, `a2`, `a5` | fit | 0.110 to 0.116 | 0.0066 to 0.0097 | 0.0003 to 0.0004 |
| `a7` (near the limit) | held out | 0.064 | 0.0042 | 0.0001 |
| `a4` (coasting) | held out | 0.040 | 0.0022 | 0.0001 |
| `a3` (long holds) | held out | 0.169 | 0.091 | 0.0072 |
| `a8` (reverse start, wall hit) | held out | 0.136 | 0.076 | 0.0044 |
| Toad Circuit, five passes | held out | 0.012 to 0.018 | 0.012 to 0.018 | 0.0020 to 0.0036 |

`a3` and `a8` are not reproduced. `a3` leaves the road surface late in the run, with the chassis pitch rising to 9 degrees and one-update speed drops, and `a8` shows contact at update 273 (the movement vector jumps by 1.14 and the speed goes from -3.15 to -2.11 to +1.47), after which the movement slides in a direction fixed by the obstacle, in a direction that keeps its lateral part (a persistence of 0.97 to 0.99 below speed 2 in that window, against 0.745 in clean runs). Those are contact events, left to the Collisions item. The Toad passes are nearly straight, so the lateral recursion has nothing to correct there and the numbers match the baseline.

**Slopes.** Toad Circuit's run-up reverses up a bank and then drives forward down it, with chassis pitch from -27 to +8 degrees and roll from -16 to +10. The path's climb angle follows the pitch (correlation 0.95 to 0.99, slope 0.97 to 0.98, after the 1.467 degree offset). It is piecewise constant over several updates, like road facets, while the chassis pitch is smoother. A first-order filter on the path's climb of the previous update reproduces the pitch to an rms of 0.6 to 0.75 degrees (gain 0.3), against 1.1 to 1.7 without it, which is a rough fit, and the tool does not include it. The movement recursion does not predict the vertical component: its vertical error (0.07 per update) equals the baseline's. Roll against banks is untested because the road normal is not observed. The speed against the ground projection stays at 0.002 to 0.0036 rms on these slopes, from the vertical mismatch.

**What this does not establish.** The position's reference point on the kart: because the position integrates the movement vector, its offset from the chassis centre cannot be derived from these captures and needs an external landmark such as the rendered kart against the minimap or a wall. How far the basis follows the road surface: only the pitch relation above, with roll unresolved. Whether the 1.4669 degree tilt and the 0.745 persistence depend on the racer (the Baby Mario tilt reads 1.4753), the equipment, the surface or the steering input. No new emulator run was done, so the rear-view camera control was not repeated and left and right turns come from the existing symmetric steering captures, which have no sign differences in the fit. Reference measurements are unchanged.

Run `python3 tools/frames_check.py fit --out models/mk8dx-4.0.0-frames.v1.json` to refit and `python3 tools/frames_check.py report RUN LABEL...` to score any capture against the model.

## Kart model and comparison against recorded runs

The first playable model is `kart-dynamics` (the laws), `kart-rapier` (a headless Rapier world driven by them) and `simulation-runner score` (scoring through `telemetry-comparator`). It uses only our measurements, read at build time from `models/mk8dx-4.0.0-longitudinal.v1.json`, `-steering.v1.json`, `-reverse-brake.v1.json` (its numeric `parameters` block is new, copied from the rounded law) and `-frames.v1.json`. The loader refuses files that are synthetic or disagree on game version or `main` build ID. One call to `Params::step` is one game update, in this order: turn-drag state, speed (throttle, brake or coast, minus turn drag), stick and yaw rate at the new speed, heading, then the movement recursion of the frames model and the position step.

**What the model covers.** Mario or Baby Mario with default equipment on a flat road, keyboard input (full deflection), zero coins for Mario by default and one or more coins through `limit_per_coin`. Coins are refused for Baby Mario because that dependence is not measured. Accelerates toward the limit, coasts (0.98 forward, 0.95 reverse), brakes and reverses through zero, steers with the two-stage stick and the speed-dependent yaw-rate table, pays turn drag, and moves with the lateral persistence of 0.745. **Not covered:** boosts, drift, off-road surfaces (the brake law's extra +0.028 is measured but cannot be predicted from inputs), collisions, slopes and roll, other racers and equipment, partial stick. Two things are assumptions, not measurements: with `a` and `s` both held in reverse the brake law alone is used, and `a` in reverse uses the measured constant step even at a speed of a few thousandths below zero.

**Rapier wiring.** `kart-rapier` builds a `PhysicsWorld` with a fixed flat ground and a dynamic kart box, rotations locked, friction and restitution zero, and steps it by 1/60 s. After each model update the body's linear velocity is set to the model's movement vector times 60. Rapier clamps speed at 400 units per second unless told otherwise and the limit is 469, so the clamp is raised. Over 600 updates with a turn the body stays on the ground (clearance below 0.02 and an active contact with the ground) and ends within 0.05 of the model's position. The engine runs through the `rapier` crate that `bevy_rapier3d` re-exports, with no Bevy app or renderer. Native units have no known metre scale, so the box size is a choice. Slopes need a measured vertical law and a road surface and are not wired.

**Method.** `tools/model_scenarios.py` exports 52 recorded stretches to `experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson` (912 KB, derived from the ignored captures, reference values copied unchanged): 34 steering segments from `a1` to `a8`, four held-throttle starts from `mario-a` and `baby-a`, six reverse run-ups, and eight brake windows (two of them off-road, labelled from `median_residual_vs_road_law`). Each scenario seeds the model with the first update's speed, yaw rate, heading and movement, then free-runs it on the inputs alone and scores the following updates (5,955 in total) on speed, heading, position and movement. Inputs are the key windows and the response timing, as in the steering and brake fits, and throttle windows end where the response leaves the throttle law because the key was released slightly before its logged time. `simulation-runner score FILE [REPORT.json]` writes `experiments/mk8dx-4.0.0-model-score.v1.json`. Three candidates are scored against the same reference: the dynamics, the dynamics inside Rapier, and a persistence baseline that holds the seed's speed and yaw rate. The baseline stands in for "before", since there was no model.

| Group (scenarios, updates) | Channel | Model MAE / RMSE / max | Persistence MAE / RMSE / max |
| --- | --- | --- | --- |
| Held-out steering (18, 1134) | speed | 0.0062 / 0.0078 / 0.021 | 0.75 / 1.33 / 5.9 |
| | heading, degrees | 0.080 / 0.26 / 1.51 | 8.9 / 11.3 / 37 |
| | position x, z | 0.103, 0.094 / 0.18, 0.14 / 0.84, 0.67 | 13.4, 18.3 / 18.1, 39.2 / 54, 251 |
| | movement x, z | 0.0062, 0.0067 / 0.011, 0.011 / 0.072, 0.17 | 0.51, 0.75 / 0.64, 1.32 / 1.8, 5.9 |
| In-sample steering (16, 1130) | heading, degrees | 0.036 / 0.074 / 0.30 | 8.1 / 9.6 / 27 |
| | speed | 0.0058 / 0.0072 / 0.018 | 0.58 / 1.07 / 4.2 |
| Throttle from standstill (4, 1125) | speed | 0.0025 / 0.0057 / 0.029 | 5.8 / 6.2 / 7.8 |
| Reverse run-ups (6, 1883) | speed | 0.0017 / 0.0039 / 0.016 | 3.0 / 3.2 / 4.0 |
| Brake on road (6, 503) | speed | 0.0001 / 0.0002 / 0.0011 | 2.6 / 2.9 / 5.5 |
| Brake off-road (2, 180) | speed | 0.92 / 1.01 / 1.50 | 1.42 / 1.58 / 2.6 |

"Held-out steering" means the steering parameters come from the fit on `a1`, `a2` and `a3` only and the segments come from `a5`, `a4`, `a7` and `a8`. The longitudinal and brake laws were fitted on the same captures, and the lateral decay on `a1`, `a2` and `a5`, so only the steering law is held out. The Rapier candidate matches the dynamics to within 0.01 in RMSE on every channel (position differs by the engine's f32 rounding, far below the 0.01 gate).

**Remaining discrepancies.** The two off-road brake windows are missed by about 1 per update (the measured +0.028 brake term and halved reverse cap cannot be predicted from the inputs). The worst held-out heading stretch is the reverse start `a8` at 1.2 degrees RMSE, as in the steering fit. Position errors of 0.1 to 0.2 grow from heading and speed errors over stretches of 50 to 90 updates. The 0.0289 largest speed error in the throttle starts comes from a seed at -0.0005, which sends the first update through the reverse step (0.0795) and not the forward law (0.0822). Wall contact and the vertical movement on slopes are outside the model, so the `a3` and `a8` stretches past contact were not scored.

**Regression.** `cargo test --workspace --locked` runs 12 dynamics tests (laws, build ID agreement, first update 0.0821625, brake through zero to -4, no yaw at rest, lateral persistence), two Rapier tests, 7 scoring tests that gate the checked-in scenarios (held-out steering heading RMSE below 0.4 degrees, speed below 0.02, position below 0.3, the model at least ten times better than persistence, Rapier within 0.01 of the dynamics, off-road brake windows still unmodelled) and the comparator and experiment tests, which all pass, as do `cargo fmt --check`, `cargo clippy -D warnings`, ruff and the 43 Python tests. Reproduce with `python3 tools/model_scenarios.py --out experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson` and `cargo run -p simulation-runner -- score experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson`.

## Held-out validation session

**Setup.** On 2026-11-24 a fresh Suyu session (build `2b16baf5…+mk8lab.2`, firmware 22.5.0, loader-reported `main` build ID `2C336A9B…`, the ID in the profile) ran Mario Kart Stadium, 150cc Solo Time Trial, Mario, standard kart, tires and Super Glider, zero coins at each restart. The capture addresses of the profile gave plausible speed and position from the first read. Three plans from `tools/plans/heldout-v1.json` (`tools/plans/make_heldout_plans.py`, fixed seed, hold lengths unlike the fitting plans) ran through the driver's `phases` action: `h1` (throttle, coast, brake, reverse, throttle in reverse and both keys), `h2` (steering pulses at several speeds) and `h3` (steering under the brake from near full speed, then a reverse turn). `tools/steering_capture.py` recorded them at 2 ms into `captures/suyu-discovery-fw225-heldout-v1/`, which Git ignores. No law was fitted on these captures. The first launch used a navigation file that landed in a 2-player Grand Prix menu, was stopped before any capture, and was replaced by menu steps checked one screenshot at a time.

**Method.** `tools/heldout_scenarios.py` exports `experiments/mk8dx-4.0.0-heldout-scenarios.v1.ndjson` (28 scenarios). Unlike the earlier scenarios, the input of each update comes from the logged key events, with a **key lag of 1 update fixed before scoring** (`input of update k = keys held at the observation time of k minus 1/60 s`). The sweep to lag 0 and 2 is sensitivity only. Each capture is cut at the first wall or off-axis event of the steering fit (speed drop above 0.25 in one update, movement jump above 0.8, heading more than 45 degrees off the axis): `h1` is not cut, `h2` at update 521 and `h3` at 519. Free runs start at rest and use the key log alone. Windows of 120 updates are seeded from the observed state, as in the earlier scenarios. The report is `experiments/mk8dx-4.0.0-heldout-score.v1.json`, scored with `simulation-runner score`.

| Group (scenarios, updates) | Channel | Model MAE / RMSE / max | Persistence RMSE |
| --- | --- | --- | --- |
| Windows without both keys in reverse (17, 1904) | speed | 0.034 / 0.108 / 1.36 | 2.64 |
| | heading, degrees | 0.33 / 0.73 / 2.87 | 14.7 |
| | position x, z | 0.59, 1.06 / 1.33, 2.39 / 6.7, 17.5 | 44.6, 141.6 |
| Window with both keys in reverse (1, 120) | speed | 0.78 / 1.23 / 2.75 | 1.91 |
| Free runs from rest (3, 2458) | speed | 0.126 / 0.41 / 2.73 | 3.45 |
| | heading, degrees | 0.35 / 0.76 / 3.18 | 4.61 |
| | position x, z | 2.6, 46 / 9.1, 94 / 51, 265 | 12.5, 1022 |
| `h1` free run cut before the first both-keys update (1, 1046) | speed | 0.056 / 0.10 / 0.40 | 2.86 |
| | heading, degrees | 0.16 / 0.27 / 1.31 | 0.27 |
| | position x, z | 0.43, 25.6 / 0.79, 31.9 / 2.4, 48 | 0.79, 1152 |

The model beats the persistence baseline by a wide margin in every group except the `h1` heading, where the kart barely turns. Compared with the in-sample figures above (speed RMSE 0.006 to 0.008, heading 0.26 degrees, position 0.14 to 0.18) the held-out windows are worse by about 14 times in speed, 3 times in heading and 7 times in position x. Four causes were separated:

1. **Both keys held in reverse (the first assumption of the model is wrong).** The model uses the brake law alone. In the 46 reverse updates with both keys held, the observed step is the brake law plus the constant reverse throttle step: `dv = 0.014 * (-4 - v) + 0.0795` has a mean residual of -0.0008 and an RMS of 0.0017 over speeds -1.89 to -0.24. The brake law alone is off by +0.079 per update, which gives the 2.7 speed error in `h1-w978` and the speed RMS of 0.53 in the `h1` free run (0.10 when it is cut before the first such update). This is the same additive rule as with both keys going forward. It has not been put in the model, so these captures stay held out.
2. **Key-edge timing.** One-step residuals of the laws are small away from key edges (RMS 0.0011 coast in reverse, 0.0013 both keys in reverse, 0.0019 throttle in reverse, 0.0020 brake in reverse, 0.0028 coast forward, 0.0092 brake forward) and large in the 8 updates around an edge (RMS 0.04 to 0.09, maximum 0.29). One update of brake is 0.15, so a key that reaches the game one update earlier or later than the fixed lag explains the speed errors of 0.14 in `h1-w378` and `h1-w498`. The free-run speed RMS changes little with the lag (0.417, 0.407 and 0.405 for lag 0, 1 and 2), so the lag is not one constant. This is the input-path assumption of TODO item 8.
3. **Heading from pulse timing.** The heading error (0.4 to 0.9 degrees RMS in the `h2` windows, 1.55 in the 520-update free run) is of the size of one update of yaw rate (about 1 degree) and accumulates to a lateral error of 20 units RMS over about 2,000 units of road. It is consistent with the same key timing, but this was not separated from the model error.
4. **Wall contact before the cut.** In `h2-w498` the speed falls under throttle from update 4 of the window with no key change (-0.06 to -0.18 per update), before the first speed drop above 0.25 that the event rule catches. The window and the end of the `h2` free run contain a wall scrape that the model does not cover (TODO collisions).

**Other findings.** `h1-w1098` has a heading RMS of 2.4 degrees with no steering key: the seed yaw rate was -0.18 degrees per update at speed -0.45, the model decays it by 0.94 per update, and the observed heading moves by 0.26 degrees in the window. That points to a faster decay at low speed in reverse than the 0.89 measured so far, but the cause was not established. The HUD showed one coin at the end of `h1` and `h3`; the pickup time is unknown, so every scenario uses zero coins (the limit differs by 0.05, 0.0005 per update on the throttle step). The tails of `h2` and `h3` ran off the road or into a wall and are cut by the event rules.

**Regression.** No model or Rust code changed. `cargo test --workspace --locked` (12 dynamics tests and the rest) and 43 Python tests pass. The 52-stretch scenarios were not rescored because the model is unchanged.

**Assumptions introduced.** Key lag of 1 update (fixed beforehand, not tuned), zero coins, road surface everywhere, the event cuts above, and the declared regime tag for both keys held in reverse (a rule on the input and speed sign, applied before looking at residuals).

## Both-keys rule and key delay, scored on fresh captures

**What changed.** Two changes were made on the training captures `h1` to `h3` of the previous section, which are in-sample for them from here on. (1) With both keys held in reverse the speed step is now the brake law plus the reverse throttle step 0.0795 (`kart-dynamics`, `models/mk8dx-4.0.0-reverse-brake.v1.json`; on `h1`'s 39 steady updates the mean residual is -0.0007 with sd 0.0002, against +0.079 for the brake law alone). (2) The key delay is now one constant, 22.5 ms, in the new versioned model `models/mk8dx-4.0.0-input-path.v1.json` (loaded by `InputPath` in `kart-dynamics`, fitted by `tools/key_lag.py publish`): the input of an update is the key state at the update's observation time minus 22.5 ms, instead of an integer lag of one update. The delay comes from 48 clean key presses in 12 captures (throttle or brake from rest, steering at speed with no yaw rate), each of which brackets the delay by the first update showing its response. 41 agree on 22 to 23 ms; 7 arrive one to three updates later. Throttle and brake presses alone (20) allow 20 to 25 ms, steering presses alone (28) 22 to 26.5 ms, so one delay serves all keys.

**Fresh evaluation.** The model and the delay were frozen in commit `a92200d` before any new data existed. A new Suyu session on the same baseline (same build, firmware and `main` ID, Mario Kart Stadium, 150cc, Mario, standard equipment) recorded three new plans from `tools/plans/fresh-v1.json` (`make_fresh_plans.py`, seed 20261125, different orders and hold lengths): `f1` stop-and-go with reverse and both keys, `f2` steering pulses at several speeds, `f3` a long throttle run, brake turns and a reverse turn. They are in `captures/suyu-discovery-fw225-fresh-v1/` (ignored by Git) and were used for nothing but this scoring. `tools/heldout_scenarios.py --run ... --labels f1,f2,f3` exported `experiments/mk8dx-4.0.0-fresh-scenarios.v1.ndjson` with the same cut rules as before (no cut was needed: all three stayed on the road, to z = -674, -1350 and -1260), and the before and after reports are `experiments/mk8dx-4.0.0-fresh-score-before.v1.json` and `-after.v1.json`. "Before" is the model of commit `605677b` with an integer lag of one update. Coins were 0 at the restart; no coin pickup was checked.

| Group (scenarios, updates) | Channel | Before RMSE | After RMSE | Persistence RMSE |
| --- | --- | --- | --- | --- |
| Windows without both keys in reverse (28, 3200) | speed | 0.090 | 0.075 | 1.86 |
| | heading, degrees | 1.16 | 1.06 | 19.4 |
| | position x | 1.81 | 1.73 | |
| Window with both keys in reverse (1, 120) | speed | 2.48 | 0.124 | 1.96 |
| | position z | 132 | 7.7 | |
| Free run of `f1` cut before its first both-keys update (1, 752) | speed | 0.097 | 0.067 | 3.04 |
| | position z | 11.5 | 2.0 | |
| Free runs from rest, three captures (3, 3758) | speed | 0.457 | 0.086 | 2.68 |
| | heading, degrees | 5.07 | 4.95 | 5.69 |
| | position x, z | 28.5, 127 | 37.5, 25 | |

**Result.** The both-keys rule is confirmed on data it never saw: speed RMSE in the affected window falls from 2.48 to 0.124, and the free-run speed from 0.457 to 0.086, close to the in-sample 0.093 on `h1` to `h3`. The delay helps a little (speed 0.090 to 0.075 in the windows, `f1`'s position z from 11.5 to 2.0 before the both-keys stretch; with the old lag and the new rule the free-run speed is 0.094, with the delay 0.086). It does not help the heading.

**Heading is limited by key timing, not by the steering law.** The free-run heading RMSE is 4.95 degrees, barely better than persistence (5.69), and the position x RMSE got worse (28.5 to 37.5) with the delay. `f2` alone has a free-run heading RMSE of 8.1 degrees and window errors of 1.9 to 2.3 degrees. Replacing the key log with inputs taken from the response, as the steering fit does, gives 0.02 to 0.16 degrees for the same `f2` pulses (four clean segments, `tools/model_scenarios.py` logic on the fresh run, not a published scenario file). So the law holds when it is told when the key acted, and a single steering press one or two updates early or late costs about one degree. The delay model itself is only partly confirmed on the fresh captures: of their 9 clean presses, 5 agree with 22.5 ms and 4 do not (three of them a frame or more late; the best fresh-only range is 23 to 27.5 ms). The late presses did not coincide with slow host frames or with the press's place in the frame. With 9 presses this is a hint that the late fraction is higher than the 15% seen on training data, not a measurement. The one reverse steering segment (`f3-t7.78`) has 2.2 degrees of heading error even with response inputs, which belongs to the low-speed reverse steering item.

**Remaining discrepancies.** Late key presses (unexplained, not predictable from the host log), the reverse steering at low speed, wall contact, boosts, slopes and the unmeasured coin effect on the throttle step. **Assumptions introduced.** One delay for presses and releases (releases were not bracketed separately), zero coins, road surface, and that a one-update timing error costs about one degree of heading (the yaw rate is about 1 degree per update at the speeds of these pulses), which is an order of magnitude, not a fit.

**Regression.** `cargo test --workspace --locked` passes with 14 dynamics tests (new: the both-keys rule and the input path loader). The 52 original stretches score exactly as before (totals identical), because they contain no both-keys-in-reverse updates and take their inputs from the response.

## Low-speed steering: the release roles were swapped

**Question.** The steering model scored badly on reverse starts and short taps from rest: the reverse start from rest was the worst held-out heading case, a 0.12 s tap from rest was off by 23%, and held-out window `h1-w1098` had 2.4 degrees of heading error with no key down. The open notes suggested a faster yaw-rate decay below speed 0.5 (0.89 against the model's 0.94).

**What the existing captures said (training data: `a1` to `a8`, `b2`, `e1`, `e2`, `h2`, `h3`).** (1) Over 1,506 updates with no steering key and more than 5 updates after a release, the measured yaw-rate decay equals the model's for |v| >= 0.5 (for example 0.830 against 0.829 at speeds 6 to 8, 0.932 against 0.934 at -1 to -0.5) and is too noisy to read below 0.5 (quartiles 0.73 to 1.14): the "0.89" is not a general decay. (2) The 11 segments that pass below speed 0.6 have a median yaw-rate error of 0.0275, against 0.0027 for the others, and the worst are reverse starts and the 0.12 s taps (`e1`, `e2` overshoot by 23%). (3) A finer reverse table (knots at 0.25 and 0.75) does not help (leave-one-capture-out low-speed RMS 0.0779 against 0.0777, `tools/low_speed_steering.py`). (4) In `e1`, `a8` and `b2` the observed yaw rates are identical until the key is released; after a 120 ms tap the observed yaw rate keeps rising for three more updates, which the published law cannot do. (5) The old segments take the key state from the response, which stretched the taps by four updates (11 updates against 7 in the key log) and hid this.

**A development session.** On 2026-11-24 a new Suyu session (same build, firmware and `main` ID, Mario Kart Stadium, 150cc, Mario, standard equipment) recorded four tap plans from `tools/plans/taps-v1.json` (`tools/plans/make_tap_plans.py`): Left and Right taps of 50 to 400 ms from rest in reverse, from rest forward and at speed. `dev1` and `dev2` were analysed; `eval1` and `eval2` (different lengths, sides and order) were recorded in the same session, checked only for motion and position, and not opened until the model was frozen. The four captures are in `captures/suyu-discovery-fw225-taps-v1/` (ignored by Git). The session was the same emulator run for all four, so it is fresh in the sense that no one looked at the evaluation captures, not in the sense of a new boot.

**Finding.** Release timing alone does not explain the taps: with the published law and a fixed release delay, the delay that fits each low-speed tap falls from 115 ms for a 51 ms tap to 25 ms for a 301 ms tap, but at speed 3 or more it is 10 to 40 ms for every length. Changing the law instead, one parameter set fits all eight low-speed taps of `dev1` (forward and reverse, 51 to 301 ms) to 0.04 each: the stick state decays slowly after release (0.065 per update) and the yaw rate follows it quickly (0.56), where the published model had a fast stick release (0.685) and a slow follow (0.050 + 0.0194 |v|). The two are the same pair of filters with the release rates exchanged. At constant speed the order of two linear filters does not matter, which is why the high-speed captures could not tell them apart; at low speed the rate limit R(|v|) grows by about 20% in three updates, a fast follow lets the yaw rate rise with it, and a slow follow cannot.

**Transfer test.** The swapped law was fitted on the response-aligned segments of `a1` to `a8` only (22 forward, 12 reverse; `tools/steering_release.py transfer`). In sample it fits the same: yaw-rate RMS 0.0056 and 0.0097 against 0.0056 and 0.0097 for the published law. The fitted values are the published ones exchanged: stick release `0.051 + 0.0189 |v|` forward and `0.048 + 0.0197 |v|` in reverse, yaw follow `0.683 + 0.0020 |v|` and `0.721 - 0.0091 |v|`. On the 21 isolated taps of `dev1` and `dev2`, which were not in the fit, driven by the key log (press 22.5 ms, release 12 ms), the low-speed taps drop from yaw-rate RMS 0.16 to 0.29 down to 0.03 (`dev1` taps of 51, 90, 140 and 60 ms: 0.257, 0.210, 0.160, 0.285 to 0.028, 0.031, 0.034, 0.031). The release delay on steady steering holds (22 releases at speed above 1.5) is 5 to 14.5 ms (18 agree), shorter than the 22.5 ms of a press.

**Model change.** `models/mk8dx-4.0.0-steering.v2.json` (`tools/steering_release.py publish`) replaces v1 in `kart-dynamics`: after release the stick decays by `a_off_intercept + a_off_slope |v|` and the yaw rate follows by `b_off_intercept + b_off_slope |v|`. The held-out fit (`a1` to `a3` only) starts from the v1 held-out parameters, so no later capture enters it. Turn drag and the other laws are unchanged. The v1 file stays as a record. Commit `95a2d2a` froze the model before `eval1` and `eval2` were opened.

**Evaluation on `eval1` and `eval2`** (fresh, scored by `simulation-runner score`, scenarios from `tools/heldout_scenarios.py --taps`: one window of 4 updates before and 45 after each planned, isolated tap, cut at the same wall rule as before, which also removed one tap in `eval2` that fell at the end of the straight; inputs from the key log with the single 22.5 ms delay; `experiments/mk8dx-4.0.0-taps-eval-*.v1.*`). RMS heading error in degrees, maximum in brackets, old model against new:

| Group (scenarios, updates) | Heading before | Heading after | Position x before | Position x after |
| --- | --- | --- | --- | --- |
| Reverse taps from rest (5, 294) | 2.42 (7.1) | 0.71 (2.2) | 0.84 | 0.64 |
| Forward taps from rest (3, 171) | 3.15 (7.9) | 0.39 (1.0) | 2.08 | 0.29 |
| Taps at speed (3, 173) | 2.73 (6.7) | 2.74 (6.8) | 9.5 | 9.6 |

Giving the steering key a 12 ms release delay instead of 22.5 changes the picture little: forward taps 3.22 to 0.73, reverse taps 2.90 to 0.71, taps at speed 2.35 to 2.36. Speed is identical in both models (the throttle and brake laws did not change). Over all windows of the two evaluation captures (24, 2,782 updates) the heading RMS is 2.14 before and 0.87 after, and over their two free runs 10.6 and 3.9 degrees.

**Regression.** The 52 recorded stretches: the 16 steering stretches in sample for the held-out fit and every speed group score as before (speed RMS identical); the held-out steering group improves from 0.257 to 0.187 degrees of heading RMS (position x 0.179 to 0.177); refitted on all of `a1` to `a8` the 34 steering stretches are 0.0747 before and 0.0768 after. On `h1` to `h3` and `f1` to `f3`, which no steering fit has seen, the general windows move both ways (heading 0.73 to 0.82 on `h`, 1.06 to 0.80 on `f`; free runs 0.76 to 0.76 and 4.95 to 4.60) and the reverse turn of `f3`, the 2.17-degree case, falls to 1.26. The remaining error in those windows is key timing, as in the previous section. `cargo test --workspace --locked` passes (14 dynamics tests) and the Python tests pass.

**Remaining discrepancies and assumptions.** Taps at speed still show 2.7 degrees of heading RMS in `eval2`, where the old and new laws agree by construction; this has not been separated into late presses and the wall approach (a speed error up to 1.3 appears in the same windows). The release delay (12 ms) was measured on steering releases from steady holds only, and the single-delay input path is used for the primary numbers. The new law is fitted on a1 to a8 and has not seen the taps, so its low-speed reverse table below 0.5 rests on few pulses (the reverse table has no 0.25 knot, which made no difference). The cause of the swapped roles, and whether the game filters the stick or the yaw rate in this order, is unverified: only the response is. Speeds, coins, equipment, partial stick and wall contact are as before.

## Grass: the surface input and its laws

**Question.** Item 11 of the TODO: what does an off-road surface do to the kart, and how does the model learn the surface? The brake law's +0.028 offset (half reverse cap) was the only per-update surface signal; the five speed-limit fields did not change on grass, so the effect enters after them.

**Existing captures.** `tools/surface_scan.py` computes the one-step speed residual of the road laws for every steady update and groups it by input class and position. Grass episodes (identified only by their residuals) show a steady brake offset of +0.028, a throttle deficit of -0.043 to -0.05 at low speed, extra coast drag and a deficit of about -0.12 to -0.14 under throttle above speed 4. From these I wrote a prediction into the TODO before any grass session: off-road halves the speed limits (forward throttle limit about 3.91, extra step -0.041; brake and reverse cap -2.0), the coast drag is about 0.04 forward and 0.07 in reverse, and the reverse throttle step about 0.048.

**Session.** On 2026-11-24 a new Suyu session (same build, firmware and `main` ID; Mario Kart Stadium, 150cc, Mario, standard equipment) recorded two plans from `tools/plans/surface-v1.json` (`make_surface_plans.py`): `gdev` drives onto the grass on the right of the straight and repeats there the input tests used for the road laws (throttle from rest and from speed, coast, brake, reverse, both keys in reverse, brake from forward speed, steering taps); `geval` does the same on the left with different lengths and order. The road captures are the control. `geval` was recorded in the same session, checked only for motion and for a screenshot, and not analysed until the model was frozen (commit `09e55fc`). The captures are in `captures/suyu-discovery-fw225-surface-v1/` (ignored by Git).

**Result on `gdev`** (`tools/surface_fit.py publish` writes `models/mk8dx-4.0.0-surface.v1.json`; only `gdev` enters the fit):

| Law on grass | Fitted | Road | Prediction |
| --- | --- | --- | --- |
| Forward throttle: dv = 0.0105 * (scale * 7.825 - v) | scale 0.4955 (limit 3.878), residual rms 0.0007 over 361 updates; the deficit against the road law is -0.0414, -0.0416, -0.0409 and -0.0416 in four separate phases (spread 0.0002 to 0.0004) | scale 1 | half, deficit -0.041: confirmed |
| Brake: dv = 0.014 * (-4 - v) + extra | extra 0.0283, cap about -1.98 (a free fit gives cap 2.000 at rate 0.0137, in forward braking and in reverse) | extra 0 | cap -2.0: confirmed |
| Coast: speed multiplied by `(1 - drag) * f` | f = 0.9800 forward (96 updates) and 0.9799 in reverse (81), so drag 0.0396 and 0.0692 | f = 1 | about 0.04 and 0.07: confirmed |
| Reverse throttle step with both keys | 0.0434, sd 0.0026 (38 updates) | 0.0795 | about 0.048: not exact |
| Above the grass limit with the throttle held (the kart came from the road) | dv = -0.01985 * v, rms 0.0044 over 24 updates from speed 6.6 to 4.2; the grass limit does not pull the speed down at the throttle rate | none | not predicted |

The overspeed decay is new: on crossing the edge at speed 6.6 the speed fell by about 0.12 per update, five times the grass throttle law, and the decay is `-0.02 * v`, the road coast drag, until the speed is below the grass limit, where the throttle law resumes. Steering is assumed unchanged: the two taps on grass in `gdev` have a peak yaw rate of 1.001 and 1.008 times the steering law's (a third, on the road, 1.002), so the steering strength does not change, and the turn drag and lateral persistence were left as on the road. The road edge is a single-update switch: the laws changed at x = 335, z = -735 on the right and x = 35, z = -721 on the left, which is the road centre 185 plus and minus 150.

**Model.** `Input` gets a per-update `surface` (`Road` by default, `OffRoad`); the game world decides it. The off-road throttle limit is scaled, the brake offset and the extra coast factor are added, the reverse throttle step is replaced, and above the grass limit the speed decays. Everything else is unchanged. The scorer reads a per-update `surface` field of the scenario inputs. The per-update labels of the new scenarios come from the residual signatures themselves (a throttle update within 0.012 of -0.041, a brake update within 0.012 of +0.028, a coast update above speed 0.5 within 0.006 of -0.0196 * v, or a throttle update above speed 3.95 on the overspeed signature are off-road; the others take the nearest classified update; a median over 9), so the mask is circular where the signature is used, and only the laws are tested.

**Evaluation on `geval`** (fresh, left-hand grass, frozen model; `tools/heldout_scenarios.py --surface-labels --split-at-events`). The capture has three wall contacts (updates 612, 1223 and 1664, speed drops of 0.71, 1.2 and 1.71) and was scored on the four free stretches between them, each seeded from the observed state, as well as in windows of 120 updates. The old model is the one of commit `0185f5c`, the commit before the surface change. RMS, maximum in brackets:

| Group (scenarios, updates) | Speed before | Speed after | Heading before (degrees) | Heading after |
| --- | --- | --- | --- | --- |
| Free stretches on grass (3, 1251) | 1.39 (3.42) | 0.063 (0.32) | 1.49 | 0.78 |
| Windows on grass (13, 1485) | 0.92 (2.74) | 0.058 (0.32) | 0.87 | 0.49 |
| First stretch, road then the entry at speed (1, 610) | 0.83 (2.30) | 0.0075 (0.039) | 0.80 | 0.80 |
| Windows on the road (3, 360) | 0.60 (2.30) | 0.0033 (0.014) | 0.17 | 0.17 |

The entry crossing at speed 6.6 is in the first stretch and is reproduced to 0.04. One window (`geval-seg648-w648`, speed RMS 0.19) starts right after a wall contact and carries all of the remaining maximum error; every other window is below 0.05.

**Regression.** The 52 recorded stretches: every road group scores as before (brake on road 0.0002, reverse run-ups 0.0039, throttle from standstill 0.0057, steering 0.0078 and 0.0072), and the two off-road brake windows, now given the surface per update, go from 1.007 to 0.046 in sample. In sample on `gdev` the free run is 0.298 before the overspeed law and 0.020 after, and the windows on grass are 0.003 to 0.036. 15 dynamics tests (new: the surface laws) and the Python tests pass.

**Remaining discrepancies and assumptions.** Grass of the Mario Kart Stadium and Mario only; other surfaces (dirt, sand, snow, water, other courses) and other racers are unmeasured, and the limit scale of 0.4955 is not known for Baby Mario. Forward throttle with the brake held on grass is assumed additive, and the reverse throttle step on grass alone was not measured (only with both keys, 38 updates). The steering and turn drag on grass rest on two taps in `gdev` and the heading of the `geval` stretches (0.78 degrees RMS over a free stretch, against 0.2 to 0.3 on the road windows). The speed switch at the edge is one update in the data, but the geometry of the grass was not mapped beyond the two crossings. The overspeed decay was measured on one crossing in `gdev` and confirmed on the crossing in `geval`; whether the same decay applies above the road limit (after a boost) is not known. The surface mask uses the residual signatures. Wall contact is not modelled; the plan reached walls on the left of the straight three times.

## Mushroom boost

**Question.** Item 12 of the TODO: how does a Mushroom lift the speed above the limit, for how long, and how does it end? The older page-read captures gave a plateau of 9.390 (9.450 with one coin, the fifth candidate) and a dip to 7.6739 after it, but too slowly sampled for the shape.

**Prediction written before the session** (in the TODO, from those plateaus): the boosted limit is 1.2 times the base limit, and the speed above the base limit decays by 0.98 per update after the boost (the overspeed decay found on grass), dipping just below the limit before the throttle law resumes.

**Session.** On 2026-11-24 a new Suyu session (same build, firmware and `main` ID; Mario Kart Stadium, 150cc, Mario, standard equipment, zero coins at each restart, 0 on the HUD after each run) recorded six plans from `tools/plans/boost-v1.json` (`make_boost_plans.py`). Each reverses to about z = 1890 for a runway of 3,700 units, stops, and drives forward with the throttle held and one planned use of the Mushroom (key `q`; a restart gives three): `bA` at speed 3.6, `bB` at 6.6, `bC` together with the first throttle from rest, `bD` two uses 1.2 s apart (development); `bE1` at speed 2.0 and `bE2` at the limit, 7.3 (evaluation, recorded in the same session and not opened until the model was frozen in commit `c26b6ce`). The captures are in `captures/suyu-discovery-fw225-boost-v1/` (ignored by Git). `bA` was recorded with 5 s after the item; its timeline showed a 1.5 s boost, so the later plans stop earlier to stay clear of the coin row.

**Result on the development captures** (`tools/boost_scan.py`, `tools/boost_fit.py publish` writes `models/mk8dx-4.0.0-boost.v1.json`; only `bA` to `bD` enter the fit):

| Quantity | Measured | Prediction |
| --- | --- | --- |
| Cap while boosting | plateau 9.3891 (sd 0.0009), 1.19988 times the base limit | 1.2: confirmed |
| Rise | each update adds the road throttle step plus a constant 0.3504 (sd 0.0093, 60 updates, range 0.325 to 0.380), from rest (`bC`: 0.16 to 9.39 in 25 updates) or from speed 3.6 or 6.6 | not predicted |
| Duration | 90 updates (1.50 s) from the first boosted update to the first fall, in all three single uses, whatever the start speed | not predicted |
| Start | the first boosted update comes 2 input rows after the key reaches the game (2 or 3 updates after the logged press) | not predicted |
| End | the speed falls by a constant 0.2000 per update (sd 0.0034, 24 updates), not by a proportion of the speed, from 9.39 to about 8.0, then through a tail of four small steps (-0.163, -0.009, -0.140, -0.009) to a floor of 7.6751 (0.9808 times the base limit), after which the throttle law resumes at +0.0016 per update | 0.98 per update and a dip just below the limit: the dip is right (7.675 against 7.6739 older), the decay is not |
| Second use while boosting (`bD`, 81 updates after the first) | the boost ends 93 updates after the second press, as a single use ends 92 to 93 after its press: the second use restarts the timer and does not add to it | not predicted |

The overspeed decay of the grass (`-0.02 v`) does not describe the end of a Mushroom: the fall is a constant 0.2 per update.

**Model.** `Input` gets `item` (the Mushroom is used at this update, the key press as it reaches the game) and `State` gets a boost timer. A use starts the boost `start_delay_updates` (2) rows later, or restarts it if one is running; while boosting the speed is `min(v + throttle step + 0.3504, 1.19988 * limit)`; after 90 updates it falls by 0.19996 per update to `0.98084 * limit`, and the throttle law resumes. The scorer reads an `item` field of the scenario inputs, and the exporter sets it where a `q` press reaches the game at the input-path delay. Windows seeded from the observed state do not start during a boost (they could not know about it), from the item to 110 rows after.

**Evaluation on `bE1` and `bE2`** (fresh; frozen model; `tools/heldout_scenarios.py`). The old model is the one without the item, the commit before the boost change. RMS speed, maximum in brackets:

| Group (scenarios, updates) | Speed before | Speed after |
| --- | --- | --- |
| Free runs from rest, both captures (2, 3058) | 0.884 (6.03) | 0.0397 (0.48) |
| Windows (22, 2540) | 0.196 (3.22) | 0.0343 (0.48) |
| `bE2` free run (boost at the limit) | | 0.004 (0.15) |
| `bE1` free run (boost at speed 2) | | 0.058 (0.48) |

The largest error, 0.48 in `bE1`, is a one-update shift: its boost started 3 rows after the item where the model assumes 2 (a key that arrives one update late, as in the input-path section), and one update of the rise is 0.4. In sample on `bA` to `bD` the free runs are 1.067 before and 0.027 after (0.41 maximum in `bD`, where the second use is), and the windows 0.944 and 0.021.

**Regression.** The 52 recorded stretches and the grass evaluation scenarios score identically before and after (the item is false there). 16 dynamics tests (new: the boost) pass. A scoring test that expected the off-road brake windows to be missed (stale since the surface input) now expects them to be reproduced; this was an expectation left over from the previous change, not a change in the measurements.

**Remaining discrepancies and assumptions.** The tail of four updates at the end of the boost is replaced by a straight fall to the floor (errors up to 0.16 for four updates, about 0.07 s). The boost is measured with the throttle held on the road at zero coins: with the throttle released, the brake or steering held, on grass, with coins (the older captures gave 9.450 at one coin, assumed to scale with the limit), for other racers and equipment, and for more than two uses is not covered. The restart rule rests on one capture (`bD`). The start delay jitters by one update from press to press, like the other keys. Start boost and boost pads were not recorded (TODO item 18).

## Capture a controlled driving run

1. Apply the Suyu patch, rebuild `suyu-cmd`, and use a private socket directory. Retain the emulator's **full launch log**, including the `mk8lab NSO` records and session marker. The layout command uses those records to identify `main`, even when the SDK loads last. Record the title screen version separately if it differs from the loader display metadata. [Build and launch guide](suyu-bridge.md#build-and-apply-the-bridge)

   ```sh
   python3 -m mk8lab --socket "$LAB_RUN/emu.sock" discover-inventory \
       "$LAB_RUN/emulator.log" "$LAB_RUN/launch.inventory.v1.ndjson"
   ```

2. Reach an offline, player-controlled Time Trial and inventory the mappings again. Pick ordinary ranges present in repeated inventories. Work through bounded batches from the same mapped ranges, and log their coverage. Favor likely data regions and smaller windows for short transitions. Use adjacent windows and repeat the same maneuver for wider coverage. Select narrower ranges around credible candidates for higher-rate follow-up. Inspect the archived per-chunk timestamps for sweep overruns. One large live snapshot spans multiple guest updates.

3. Hold course, racer, vehicle, race class, coins, assists, camera and test segment fixed for baseline repeats. On a level, wide section, leave controls idle after the countdown, accelerate straight without a start boost, hold until the straight-line plateau, release the throttle, and collect clean left and right steering windows. Use additional passes or reset to the same starting point when space runs out. Record the actual controls and an independent video or landmark trace on the host monotonic timebase. The software cues are planned labels. Exclude mislabeled windows during collection or repeat the run with corrected timing.

4. Create a local v1 JSON plan using the shape below. Substitute a measured ordinary range for the placeholder and add further ranges as needed. The client checks the title ID, `main` build ID and synthetic flag against the live session. `condition` groups equivalent runs and changes when a controlled variable changes. Choose a sweep period that lets reads finish and actual controls settle. `lead_in_ms` is the delay from each console cue to its first scheduled sweep.

   ```json
   {
     "version": 1,
     "synthetic": false,
     "program_id": "0x0100152000022000",
     "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
     "condition": "baseline",
     "interval_ms": 30,
     "ranges": [{"address": "<measured hexadecimal guest address>", "size": 4096}],
     "phases": [
       {"scenario": "stationary", "samples": 30},
       {"scenario": "accelerating", "samples": 30},
       {"scenario": "cruise", "samples": 30, "lead_in_ms": 2500},
       {"scenario": "coasting", "samples": 30},
       {"scenario": "left", "samples": 30, "lead_in_ms": 1500},
       {"scenario": "right", "samples": 30}
     ]
   }
   ```

   ```sh
   python3 -m mk8lab --socket "$LAB_RUN/emu.sock" discover-capture \
       "$LAB_RUN/emulator.log" "$LAB_RUN/plan.v1.json" "$LAB_RUN/baseline-1.ndjson"
   python3 -m mk8lab discover-analyze "$LAB_RUN/candidates.v1.json" \
       "$LAB_RUN/baseline-1.ndjson" "$LAB_RUN/baseline-2.ndjson"
   ```

   Aligned ranges are split into single-page requests of at most 4,096 bytes. Collection uses `memory.read` and retains raw bytes, phase cues and per-read host clock brackets. Unreadable chunks and missed sweep slots stay visible. Reads that finish beyond their slot remain in the raw record and are excluded from scoring. A capture or analysis output requires a fresh path.

## Rank and validate candidates

The analyzer screens aligned IEEE 754 binary32 and binary64 under little-endian decoding. It rejects nonfinite values and magnitudes outside a configurable plausibility ceiling. The default ceiling of 1,000,000 and change threshold of 0.0001 are search parameters in unknown memory units. Vary them across new analyses as needed. The report records per-phase medians, range, adjacent-sample rise, fall and stability, coverage, and the spacing and bracket width of detected changes. Calculations use only valid adjacent samples for transitions. The stats describe host observations and do not establish physics tick timing. Different coordinate components can respond differently. The first pass can miss packed, fixed-point, unaligned or mostly constant motion components.

For independent references, pass one `--reference PATH` per capture in order. Each JSON file maps a hypothesis key from the table below to `{"source": "description of calibration and provenance", "points": [[host_monotonic_ns, value], ...]}`. Replace the schematic timestamp and value with measured numbers. Timestamps increase strictly and values can be null. A candidate read midpoint is paired to its nearest reference within `--reference-tolerance-ms`. Nulls remain missing and a reference point is used at most once per candidate. The report records signed Pearson correlation and the number of matched pairs. Compare candidate values against held-out data and check residuals and lags on the raw trace before interpreting the relation.

| Reference key | Example measurement |
| --- | --- |
| `forward_speed` | Signed travel along a measured straight segment per elapsed time |
| `speed_cap` | Repeated steady-speed estimates in each controlled condition |
| `position` | One calibrated course-plane component |
| `orientation` | Unwrapped heading measured from a fixed course viewpoint |
| `velocity` | One signed component of time-normalized landmark displacement |

The report prioritizes candidates that score across independent captures, then checks phase agreement and correlation. A cap contrast requires two repeat observations in each of at least two conditions with separated medians. A session-relative address is comparable only within that emulator launch. Static image candidates can be matched across launches by module name, its exact NSO ID, and offset in corresponding captured chunks. Treat matching locations as repeatability evidence. Use the same absolute ranges for same-session captures and equivalent module offsets with matching chunk boundaries across restarts.

For each shortlisted address, reproduce the observation on a second race and after restart using the current module map. For dynamic storage, rediscover it separately after restart. A pointer path belongs in a versioned profile only after checking each step and resulting target against readable mappings, repeating the behavior test on the new instance, and checking against other racers or ghosts. Correlation and same-location repeats are supporting evidence. For verification, require an independent target measurement, a controlled intervention that distinguishes competing interpretations, and a reproducible resolution procedure. Keep contradictory observations.

A verified entry must record the exact compatible title and `main` build IDs, capture and experiment IDs, address or validated resolution steps, scalar or vector type and byte order, axes and units or explicit unknowns, measured update timing and uncertainty, controls and results, and a confidence level with its rationale. The CLI report reserves `verified_fields` for this evidence review and ranks all automated hits under `unresolved_candidates`.

## Regression checks

The steering and brake tools have their own synthetic tests in `tests/test_steering.py` (step response, reversal, no yaw at rest, turn direction across zero speed, release decay, the throttle, brake and coast laws, the shared-slope brake fit, event detection, key windows and the model files' structure). They skip when numpy is missing. The synthetic scorer tests exercise all five hypotheses, independent reference matching, different module bases, missing and late reads, and rejection of truncated input. The AArch64 fixture ran on the rebuilt Suyu CLI and recorded all 20 scheduled synthetic memory reads while exercising layout and expanded region queries. Rust format, Clippy and workspace tests, Ruff, Python unittest and Suyu CTest passed.

## Taps at speed: late key presses, not the law (offline part of item 10)

**Question.** In `eval2` the three taps at speed scored 2.7 degrees of heading RMS (maximum 6.8) with a speed error up to 1.3, and the old and new steering laws agree there. Three causes were open: late key presses, the wall at the end of the straight, and the law itself above speed 4. This part used only recorded captures (no new session); all of them are training data for nothing here, because nothing was fitted. `tools/tap_speed.py` drives the frozen v2 law (`models/mk8dx-4.0.0-steering.v2.json`) from the key log and scans a press delay (0 to 160 ms) and a release delay (-20 to 240 ms) per isolated tap, in 5 ms steps; `tools/press_latency.py` measures the latency of every clean steering press.

**The law is mostly not the cause.** On 22 isolated taps at speed above 2 (`dev1`, `dev2`, `eval1`, `eval2`; forward 3.7 to 7.3, reverse -2.7 to -3.0), with the best delays the yaw-rate RMS is 0.001 to 0.010 for 20 taps. The other two are `eval2` tap 3 (0.110, the wall, below) and the 201 ms Right tap of `dev2` at speed 6.84 (0.020, heading +0.94 degrees at the single delay and at the best delays alike), which is the one case a law error above speed 6 is not excluded; it is a single tap. The mean RMS over the 22 is 0.0109 at the best delays, against 0.0499 at the single 22.5 ms delay. The best release delays are 10 to 20 ms for 18 of 22 taps (median 20 ms on a 5 ms grid, which includes the update quantisation), against 12 ms from steady holds (item 8's value); 4 are 35 to 55 ms.

**Late presses are the cause of the heading error.** `eval2` taps 2 and 3 (150 ms and 251 ms Left, at z = -744 and -1437, 6.5 and 6.9 speed) show their first yaw response 71 ms and 115 ms after the logged key-down, against 22 to 40 ms for 38 of 49 clean presses (a 22.5 ms delay plus up to one 16.7 ms update). The release is on time: the response of tap 3 lasts 150 ms and ends 15 ms after the key-up, so the stick was effectively held 150 ms of the 251 logged. Refitting only the press delay (55 ms and 100 ms) brings tap 2's heading error from +2.05 to -0.05 degrees and tap 3's first 500 ms to within 0.025 degrees per update of the observation. The update cadence is regular (15 to 17 ms) in those windows and the reads were every 2.1 ms, so neither the game nor the capture stalled.

**What the late presses have in common: nothing in the plan.** 11 of 49 clean steering presses at speed above 1.5 (20 captures; 49 to 115 ms: 49.1, 49.4, 51.2, 52.7, 59.5, 59.7, 62.7, 68.9, 71.4, 80.6, 115.1) arrive more than 45 ms after the key-down. They are not tied to the key (Left and Right), the hold (0.15 to 0.55 s), the speed, the position on the straight, the gap to the previous event (0.4 to 1.1 s), a preceding opposite press, or update or read jitter. They cluster by capture: `a5` 3 of 4, `dev1` 2 of 3, `f2` 2 of 4, `eval2` 2 of 5, `a2` 1 of 4, `eval1` 1 of 3, and none in `a1`, `a3`, `a4`, `a7`, `a8`, `dev2`, `h2`, `gdev`, `geval`. `a1` and `a5` ran the same plan and scored 0 and 3 late presses of 4. So lateness belongs to the run (host side), not to the plan. Late releases (35 to 55 ms against 15 to 20) occur in about one tap of five, in `dev1` and `eval1`. Where the stick comes from is not known from these files: the SDL frontend and its keyboard stick (`stick_from_buttons.cpp` in `build/suyu`) are in the emulator build, but whether `emulate_analog_keyboard` was on in the profile used was not checked, and the key-down time in the log is the driver's send time, not an emulator receive time.

**The wall.** `eval2` tap 3's window also contains the wall: a yaw jump of -0.64 degrees per update at 848 ms after the press with no key down (z about -1800), and the 1.34 speed error is that update. The scenario window ends on the first wall update instead of before it, so the wall contact enters the scores (heading 6.06 maximum, speed 1.34 maximum). The first 500 ms of the same tap matches the law to 0.025 degrees per update.

**Answer to item 10, point 1.** Of the 2.7 degrees heading RMS of the taps at speed, the late presses explain essentially all (2 of the 3 scored taps; the third is 0.015 degrees), the wall explains the speed maximum, and the law above speed 4 is not implicated except possibly by one `dev2` tap (+0.94 degrees at speed 6.84). The scoring windows should end one update before a wall event, and the late presses cannot be removed from the key log: they need the guest time recorded with the key log (item 8) to find out where they happen.

**Assumptions and limits.** The delays are scanned per tap with a 5 ms grid, so each is an upper bound on the true press time at about the update quantisation; press and release delays are fitted together on short taps and can trade against each other. 22 taps and 49 presses over 20 captures, all from one emulator build and one course. No model file changed, so the 52-stretch regression and the held-out scores are unchanged.

## Late-press session: guest time, taps on the first half of the straight (live part of item 10)

**Session.** 2026-11-25, a fresh Suyu launch (same build, firmware, `main` ID, Stadium, 150cc, Mario, standard equipment, zero coins). Captures `l1` to `l5` in `captures/suyu-discovery-fw225-late-v1/` (ignored by Git), plans from `tools/plans/make_late_plans.py` (`late-v1.json`). Each ran beside `tools/steering_capture.py` (2 ms reads) and the new `tools/guest_capture.py`, which records the bridge's per-frame telemetry (guest time, host monotonic time) on the same clock as the key log. `l1` to `l4` are 6 alternating Left/Right taps each (50 to 250 ms, 0.5 to 0.6 s gaps, throttle held, no alignment, runup 1.6 s), `l5` is reverse and forward taps from rest with the closed-loop alignment of the earlier plans. No model changed, so all five are evaluation data against the frozen v2 law and the single 22.5 ms delay.

**Guest time.** In `l1` to `l4` the guest frame samples are 15.6 to 17.7 ms apart (median 16.67 ms; no gap above 20 ms in 2,724 frames). Late presses therefore are not emulator stalls or dropped frames: the game ran at a steady 60 per second throughout, as in the earlier captures' update cadence.

**Late presses.** Of the 24 clean presses at speed in `l1` to `l4`, 22 respond 25 to 41 ms after the key-down (as the single 22.5 ms delay plus update quantisation predicts) and 2 are late (48.6 and 55.0 ms), 8%, against 11 of 49 (22%) in the earlier captures. `l5` has 2 late of its 3 presses at speed (133 and 69 ms; the third 34 ms); its taps follow the closed-loop alignment phases, which poll the heading through the bridge every 4 ms from the driver process, and `l1` to `l4` have none. The earlier late presses do not separate by plan (`a1` against `a5`), so this is a candidate and not a result: a paired run (the same taps with and without the alignment between them, on one launch) would test it. In the frame cycle, the late and the earliest-arriving presses do not separate cleanly: the two late ones in `l1` to `l4` arrive 0 to 2 ms after a frame sample (about as likely to be early as late there: 36.5 ms from 1.5 ms, 36.6 from 0.3 ms). Pooling all 73 presses by the time since the last observed update, 6 of 18 presses in the first 2 ms are late against 7 of 55 elsewhere (Fisher p about 0.07), suggestive only.

**Taps at speed on the first half of the straight.** The tap selector (no other steering key within 0.25 s before and 0.9 s after) keeps only 4 of the 24 spaced taps of `l1` to `l4`, the last of each plan; the others are scored through the press latency above. For those 4 (speed 6.9 to 7.1, z -1335 to -1585) the law matches the first 300 ms to 0.03 degrees per update at 15 ms delays, then a wall scrape kicks the yaw (the observed rate is -0.35 against a modelled -0.05 in `l3`, 380 ms after the press, before the speed drops); they score 0.07 to 0.13 yaw-rate RMS only because the window includes the scrape (`l2`'s tap fits to 0.015 with a 40 ms press delay). The kart ended these runs at x about 80 at z -1800, so without alignment the plans should stop before z -1300.

**Releases.** The best release delay over the 18 isolated taps of `l1` to `l5` is 15 ms (3 taps), 20 ms (10), 25 and 30 ms (1 each), and 40, 50 and 65 ms (1 each; short taps from rest, where the score is nearly flat in the release delay). The 12 ms of steady holds and the 20 ms median of the taps agree within the 5 ms grid, and the press delay (22.5 ms) is not clearly different. No separate release delay is justified by this data. Throttle and brake releases were not measured.

**Reverse table below 0.5.** 14 reverse taps from rest (`l5`, `dev1`, `eval1`) and 9 forward taps from rest, with 22.5 ms press and 20 ms release delays: the best scale on the model's yaw rate is 1.02 (sd 0.04) for reverse and 1.03 (sd 0.02) for forward; only the shortest tap (61 ms, `l5`) is off, by 15%. A floor of about 0.026 degrees per update remains in the reverse taps' yaw-rate RMS whatever the delays. Neither the reverse table nor the forward one needs a change from this data; no model file changed.

**Assumptions and limits.** One launch, one course, Mario with default equipment. The delays are on a 5 ms grid and the press and release delays trade against each other on short taps. The key-down time is the driver's send time. The alignment hypothesis rests on 3 presses from one capture.

## Paired steering runs and pedal releases

On 2026-11-25 the frozen model at `ddadfc8` was tested on Mario Kart Stadium in a 150cc Solo Time Trial with Mario, standard equipment and zero coins at the grid. The launch inventory in `captures/suyu-discovery-fw225-paired-v2/` records MK8DX 4.0.0, Suyu `2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.2`, and loader main ID `2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000`. The driver used Vulkan and firmware 22.5.0. Raw bounded reads, per-frame telemetry, phase and key logs, and screenshots are preserved in the capture directory.

**Alignment and late presses.** Three completed runs started at the same grid position and held throttle for 1.45 s before four alternating 120 ms taps. Between taps, `plain1` used a fixed 120 ms gap in place of the alignment phase. In `align1` and `align2` the driver read the heading and steered back toward the axis for 197–253 ms. Both conditions also had 240 ms for yaw to decay before that phase and 320 ms after it. The first tap of each run preceded any alignment and serves as a control. The fourth run, `plain2`, was interrupted during run-up and is excluded from all reported metrics. Its raw capture and the preliminary scenario export and score containing it were deleted at the user's request. Use `completed-scenarios.ndjson` and `completed-score.json` for the three completed runs. The three completed guest streams reported zero drops.

| Planned presses | Late (>45 ms) | First yaw response after key-down |
| --- | ---: | ---: |
| First tap of each run | 0/3 | 29.6–36.9 ms |
| Following a fixed gap | 0/3 | 30.5–42.5 ms |
| Following alignment | 0/6 | 23.8–43.3 ms |

This paired test did not reproduce the earlier excess of late presses after alignment. Six exposed taps give little power to detect a rare delay. Steering corrections and the duration of the gap also changed together, so the comparison cannot isolate the cost of polling.

**Steering at speed.** Score the 12 planned taps from 65 ms before key-down to 220 ms after key-up, ending before z = −1300. At the frozen 22.5 ms delay the yaw-rate RMS per tap was 0.0008–0.1877 degrees/update. Fitting press and release delays per tap on a 5 ms grid gave 0.0008–0.0061. Only the fixed-delay scores are held out. The fitted values describe input-timing sensitivity on these same observations. The prior low-speed forward and reverse checks are in the preceding section.

**Scenario scores and regression.** On the three complete free runs (1,288 updates), speed RMSE was 0.0198 native units/update and heading RMSE was 1.2032 degrees. In 11 seeded windows (1,180 updates) they were 0.0128 and 0.5044. These are the before and after values because the physics and input-path parameters stayed frozen. The largest free-run heading error was 3.28 degrees. Rerunning the original 52-stretch suite (5,955 updates) produced byte-identical before and after reports. Its original fit-status labels still apply.

Reproduce the steering measurements with the commands below. The full-run scenario score includes travel beyond the short tap windows.

```sh
run="$PWD/captures/suyu-discovery-fw225-paired-v2"
python3 tools/paired_taps.py "$run" plain1 align1 align2
python3 tools/heldout_scenarios.py --run "$run" --labels plain1,align1,align2 --out "$run/completed-scenarios.ndjson"
cargo run --locked -p simulation-runner -- score "$run/completed-scenarios.ndjson" "$run/completed-score.json"
```

**Recovery launch.** A daemon interruption stopped the driver during `plain2`. The recovery launch `captures/suyu-discovery-fw225-paired-v3/` records the same loader main ID, game version, emulator build and firmware. Its initial `release` attempt began at z = −1960.98 beside the far wall and is excluded from release estimates. The raw telemetry, guest stream and phase log were deleted at the user's request because of wall contamination. The exclusion record remains. Navigation on this launch required operator assistance because the driver's confirm inputs failed to advance the menus.

**Checks.** Cargo tests, Clippy, Ruff checks and the 43 Python tests passed. The Linux formatting check found an existing array-formatting difference in `crates/kart-dynamics/src/lib.rs` at the `Params::checked_in` call. The new analysis scripts pass Ruff formatting. This investigation introduced no physics parameter assumptions. Its timing diagnostics assume that the previously measured coast multipliers identify the first released update on clean road, with unavailable reads and large observation gaps excluded.

The completed `plain1` and `align1` runs also bracket throttle release at 7.01 and 6.60 native units/update. The last driven and first coasting updates place the transition at 11.9–32.8 ms and 12.0–30.8 ms after key-up. Both intervals contain the frozen 22.5 ms delay. These two road observations support the existing throttle-release timing at speed.

The recovery attempt `release2` also began near the wall, at z = −1952.66. Its raw telemetry, guest stream and phase log were deleted at the user's request. The exclusion record remains. A preceding `gridcheck` read found z = 60 and speed zero, about 11 seconds earlier. The cause of this intervening acceleration remains unresolved. Both recovery release streams ended with zero reported drops. The clean low-speed pedal run is reported below. The 43 Python checks were rerun with socket permissions after a sandboxed repeat failed to create Unix sockets, and passed.

**Clean pedal run and decision.** After the operator restarted and released the controls, `release3` began at the grid, speed zero. Six alternating brake and throttle pulses of 120, 220, 350, 180, 280 and 150 ms each had 3.5 s of coast after release. The first brake pulse produced no measurable response and is excluded from timing estimates. The remaining five brake releases were at reverse speeds 0.46–1.01 and six throttle releases at forward speeds 0.48–1.49. Zero telemetry drops were reported over 2,796 samples.

`tools/pedal_release.py` finds the first road-coast update (0.98 forward or 0.95 reverse), requires the preceding update to be driven, and brackets the transition using bounded-read times. Brake intervals ranged from 9.0–27.7 ms to 16.8–35.8 ms after release. Throttle intervals ranged from 7.8–26.5 ms to 24.4–47.1 ms. Ten of eleven intervals contain 22.5 ms. All eleven contain 25 ms. The 2.5 ms difference from the frozen delay is small relative to a game update and these read brackets. This experiment supports a shared pedal-release delay at the measured resolution. It supplies no basis for distinct throttle, brake and steering release parameters. The intervals are recorded in `experiments/mk8dx-4.0.0-pedal-release.v1.json`.

The frozen-model scenario score on `release3` gives speed RMSE 0.0315 over the 2,702-update free run and 0.0308 over 23 seeded windows (2,666 updates). Maximum speed error is 0.3759. The unresponsive first brake pulse and input timing remain discrepancies. Position-z RMSE is 12.91 over the free run and 1.72 in windows. Before and after metrics are identical because the investigation retained the frozen parameters. The grid start, clean straight, low-speed range and zero-coin assumption define the scope of this release test.

Reproduce with `python3 tools/pedal_release.py captures/suyu-discovery-fw225-paired-v3 release3`. The timed phases for the paired steering runs and the pedal sequence are saved in `tools/plans/paired-v1.json`. The complete raw runs remain held-out evaluations of the frozen physics. The per-tap delay scans and any delay chosen from the pedal brackets are in-sample diagnostics. Further changes using these captures require another frozen model and fresh capture before evaluation.

## Input-path leftovers: reverse step, post-reversal throttle, coast takeover (item 8, offline)

**Method.** `tools/input_path_open.py` tabulates one-step values over all 41 recorded steering captures (key-log inputs at the 22.5 ms delay, the frozen model, no fitting; all of it is a diagnostic on training data, so nothing here is a held-out score). Run: `python3 tools/input_path_open.py RUN:LABEL ...`.

**Reverse throttle step near zero.** Excluding `dev2`, the speed change per update with throttle alone in reverse has a median of 0.0776 (speed -0.02 to 0), 0.0744, 0.0785, 0.0796, 0.0801 and 0.0799 (down to -4) over the six speed bins; the checked-in 0.0795 holds to within 0.002 down to rest. The 0.0822 of the forward law is not needed. **Observation not explained:** `dev2` (alternating brake and throttle taps through zero) shows 69 updates at about 0.040 (0.039 to 0.050), half the step, after a brake-to-throttle switch at speeds -0.15 to +0.05, usually for three updates; `h2`, `gdev` and `geval` have 6, 7 and 5 such updates. This is a pattern in the data, not a law: no mechanism is verified, and no model change was made. The model overstates the speed of such a switch by up to 0.04 per update for about 3 updates.

**Throttle after a reversal.** The forward-law residual is a median of -0.004 within 40 updates of the speed turning positive and -0.003 otherwise (speeds 0.3 to 1.0, 266 and 507 updates). So the 0.005 to 0.006 shortfall is a small low-speed offset of the forward law in general and not specific to reversals; it does not decay. It is below the 0.1 speed error that a player could see, and is left open.

**Coast takeover.** From the first update after the last driven update the coast law holds: forward speed ratio median 0.981 at one update after the release, then 0.980; reverse 0.9524 at one update, then 0.949 to 0.950 (the expected 0.98 and 0.95). No intermediate update was found within the 22.5 ms delay.

**Late presses.** The live captures of item 10 settled what they could: guest frames run at a steady 60 per second, so late presses are not emulator stalls, and the paired run found none in 12 exposed presses, so the alignment polling is not shown to cause them. They are 8 to 22% of presses and remain unexplained and unpredictable from the host log. They are the main cause of the remaining heading error and are left as a known limit of keyboard-driven captures. The model keeps the single delay.

**Metrics.** No model file or Rust code changed, so the scenario scores and the 52-stretch regression are unchanged. Assumptions introduced: none.

## Grade: no speed effect, ground following in `kart-rapier` (item 13, offline)

**Method.** `tools/grade_check.py` reads the five Toad Circuit passes (the run-up reverses up a bank and drives forward down it, grade -25 to +26 degrees of the movement vector above the horizontal). No new session: slopes on the Stadium straight are too small, and no capture holds a ramp or a jump. The forward tables select updates by the law that explains them (throttle within 0.03, coast within 0.01), so an effect larger than that would be dropped; the reverse table is not selected on the residual. All numbers are diagnostics on data the speed laws were already fitted to (the cap and the throttle limit), so they are not a held-out score.

**Observations.**
- Forward throttle residual against the throttle law is +0.0000 to +0.0013 per update from grade -5 to +1 degrees, and -0.0008 to -0.0027 above +1 (n 8 to 13 per pass); downhill steeper than -5 degrees gives +0.0010 and +0.0004 for Mario, -0.0005 for the one-coin pass and +0.0056 and +0.0057 for the two Baby Mario passes, about 0.07% of the speed per update. The sign flips between passes and racers, so it is not a gravity term.
- At the reverse cap (speed below -3.9, brake held) the speed change per update is -0.0002 (flat, n 395), -0.0005 (grade 1 to 5, n 690) and -0.0001 (above 5 degrees, n 428, up to 17 degrees); the speed stays at -3.99 on a 17 degree climb.
- Coasting on grade 1 to 5 degrees is 0.003 to 0.004 per update below the coast law (-0.0042, -0.0034, -0.0036, -0.0033, -0.0031), against about 0.16 of the speed lost per update by coasting. This is 2%, the same sign in all five passes, and is the only consistent grade-like residual; it is below a visible difference and is not modelled. It is not seen at the reverse cap, so it is not a gravity term either.

**Vertical motion and airtime.** The path's climb follows the road facets (item 5), the movement recursion does not predict the vertical component, and the chassis pitch follows the climb only through a rough first-order filter. A scan of every steering and Toad capture for free flight (four or more consecutive updates with a constant negative second difference of the vertical movement below -0.01) found none, so there is **no measured gravity constant or airtime behaviour**, and ramps, jumps and the roll against banks (the road normal is not observed) remain unmeasured. This needs a course with a jump or ramp and a live session.

**What changed in the code.** `kart-rapier` gets `Ground` (a plane, or a triangle mesh such as `Ground::ramp`), `RapierKart::with_ground` and `grade_degrees`. The model's speed is the speed along the road, as recorded (item 5), so the body's velocity is the model's heading lifted into the road plane under it, rescaled to the model's speed, plus a snap that keeps it on the surface. Gravity is zero (nothing to put in it) and the contact shape is a ball so it rides over kinks; the model itself is untouched. Test: a 10 degree, 400-unit ramp climbed at full throttle: the body ends at the ramp's height to 0.2, stays within 0.1 of the surface, and covers the sum of the model's speeds to 0.5%. The 52-stretch regression (flat ground, `kart-dynamics` only) is unchanged because no model file changed.

**Assumptions introduced.** (1) The speed laws hold on slopes unchanged, measured to the limits above and only on one course, one racer pair and grades up to about 25 degrees. (2) The kart sticks to the road: no airtime, no roll or pitch from the road normal. (3) The horizontal path is the model's heading, as before: the movement lag in turns (0.745) is in the model's movement vector, which is not re-derived on slopes.

## Gravity and flight on Excitebike Arena (item 13, live part, model v1)

**Session.** 2026-11-25, a fresh Suyu launch (build `2b16baf5...+mk8lab.2`, firmware 22.5.0, MK8DX 4.0.0, main ID `2c336a9b...`), 150cc Solo Time Trial, Mario, standard kart, tires and glider, zero coins, Excitebike Arena (the second course of the Egg Cup). The 16 MB sweep for the five equal 7.825 floats found one group (`0x2163113c88`, as in the earlier scouting session); the speed, movement, orientation and position fields read at rest and in motion (speed against the movement projected on the forward axis, median residual 0.001; position steps equal the movement). Captures `t1` (a 3 s throttle test that coasted over the first kicker) and `r1` (8 s of full throttle then coast, 16 crossings of ramps, peak 125 units above the grid height) are in `captures/suyu-discovery-fw225-air-v1/` (ignored by Git), with the guest-time stream for `r1`. **Both captures are in-sample for everything below.**

**Observation.** The kart climbs the ramps, leaves them and flies: the movement vector's vertical part changes by a nearly constant negative amount per update, and the horizontal part keeps its value (in `r1`, with the throttle held, the horizontal speed ratio per update is 0.996 to 1.005; in the coasting flight of `t1` it is 0.983, the coast law). `tools/gravity_fit.py` takes runs of at least 8 updates whose second difference of the height stays within 0.02 of the run's mean and inside -0.25 to -0.05, drops one update at each end, and finds 13 flights (186 updates) in the two captures.

**Result (model `models/mk8dx-4.0.0-gravity.v1.json`, fitted on all 13 flights).** Gravity is **-0.1441 native units per update squared** (-519 per second squared; the previous viewer default, Rapier's 9.81, is 0.0027 per update squared, 53 times smaller). The scatter is 0.0081 per update over all updates, and the per-flight means range from -0.134 to -0.160 (sd 0.0073). A drag term on the vertical movement fits to -0.001 (nothing significant). **Unexplained structure:** inside long flights the acceleration drifts by +0.0008 per update (from -0.150 to -0.134 over 21 updates in one flight) and steps by -0.013 to -0.014 once in two long flights (at the apex in one of them). The constant does not reproduce either. The deviation is under 10% of gravity, which is a few units at the end of the longest flight, and has not been judged against what a player sees.

**Not established.** (1) Whether the horizontal laws hold unchanged in the air: a hypothesis the model code now assumes (horizontal movement follows the ground laws in flight), seen in two captures. (2) The take-off rule: the kart leaves when the road falls away; the viewer's threshold (0.5 units below the straight path in one update) is a choice, and the road normal is not observed. (3) Landing: only the flights themselves were fitted, not where they end. (4) Steering and attitude in the air, boosts and items in the air, other racers, other courses.

**Before and after.** Before: no gravity in the model (the kart followed the road); the viewer used Rapier's default for display. After: `kart-dynamics::Gravity` loads the measured value and `kart-rapier` uses it for flight with the viewer. No ground-law file changed: the 52-stretch scenario score is unchanged, and the workspace tests pass.

**Next evaluation.** Freeze (this commit), then record a new Excitebike session with different throttle plans (and coasting or braking in the air), and score the frozen law on take-off to apex height and the flight's height trajectory, with the take-off movement taken from the last observed ground update.

Reproduce: `python3 tools/gravity_fit.py --out models/mk8dx-4.0.0-gravity.v1.json captures/suyu-discovery-fw225-air-v1:t1 captures/suyu-discovery-fw225-air-v1:r1`.

### Fresh-session score of the frozen gravity (captures `e1` to `e3`)

**Setup.** The model above was committed (`8532b42`) before these captures existed. The same launch, then three new plans (`tools/plans/flight-v1.json`, run with `tools/run_flight_plan.sh`): `e1` 5 s of throttle then coast, `e2` 6 s of throttle with two 0.3 s brake taps (in the air at times), `e3` throttle with a 1 s coast and a 0.3 s Left tap. Each ran with the per-update capture and the guest-time stream. The plans differ from `t1` and `r1` in take-off speed and in coast, brake and steering during the flights. They are **fresh for the gravity law**; the model was not changed from them.

**Method.** `tools/flight_eval.py` finds flights with looser rules than the fit (band -0.30 to -0.03, tolerance 0.03, against -0.25 to -0.05 and 0.02), predicts each flight's height from its first update (`y[n] = y0 + n*M0 + g*n*(n+1)/2`) and compares with the observed height. A flight is by construction a run of near-constant acceleration, so this scores the constant and its height path, not take-off or landing.

**Result.** 29 flights found; 3 of them (`e3` 737, 750 and 768) are not free flight (constant dMy -0.0399 while climbing a steep ramp at speeds up to 8.9 with zero-filled reads between them) and are excluded after the fact; both summaries are given.

| | flights | observed per-flight dMy (mean, sd) | height error rms | max | end of flight, mean / rms |
| --- | ---: | --- | ---: | ---: | --- |
| frozen gravity, all found | 29 | -0.1365, 0.0348 | 3.04 | 18.97 | +0.58 / 3.92 |
| frozen gravity, excluding the 3 | 26 | -0.1476, 0.0124 | 3.10 | 18.97 | +0.95 / 4.04 |
| zero gravity (the old model), excluding the 3 | 26 | | 43.98 | 208.57 | +36.30 / 61.51 |
| Rapier default 9.81, excluding the 3 | 26 | | 43.16 | 204.52 | +35.63 / 60.37 |

Height is in native units (the kart's 1.4669 degree tilt aside, apex heights above the take-off reach 20 units here and 125 above the grid in `r1`). On the 26 flights the frozen constant is 2.4% weaker than the fresh mean (-0.1441 against -0.1476) and the spread between flights is larger than in the fitting data (0.0124 against 0.0073). The largest miss is `e2` 525 (mean -0.1596 over 38 updates, end of flight +18.97); the structure seen in the fit (a drift of +0.0008 per update and one step of about -0.013 in some flights) is still there and is not modelled. Braking in the air (`e2`) and a steering tap (`e3`) did not make flights depart from the constant visibly: the largest misses are not in those windows, but the per-flight sample is small and the windows were not separated.

**Remaining discrepancies.** The take-off and landing rule is not scored. The drift within flights and the 5% spread between flights are unexplained. Horizontal laws in the air were not scored here (the kart model is not driven from these captures). The 3 excluded segments are a ground phenomenon on a steep ramp that the model does not describe.

**Decision.** No refit: the constant is within about 2.4% on fresh flights and a height error of about 4 units at the end of 20- to 50-update flights. Refitting on all four captures would only move it by a few percent and would make `e1` to `e3` training data, so it waits for a reason (a visible mismatch in the viewer) and another fresh session.

Reproduce: `python3 tools/flight_eval.py --exclude e3:737 e3:750 e3:768 -- RUN:e1 RUN:e2 RUN:e3` with `RUN=captures/suyu-discovery-fw225-air-v1`.

### Take-off and landing (captures `crawl`, replay on `r1`, `e1`, `e2`)

**What was missing.** The road's height is not observed, and the long flights hide it: every fast capture flew over the same stretches, so the ground contacts of `t1` to `e3` leave holes (for example z -760 to -557 and -474 to -261). A **crawl** fixes it: `crawl` (plan `crawl` in `tools/plans/flight-v1.json`, 100 pulses of 0.2 s throttle and 0.5 s coast, speed 0.2 to 2.1, 4,434 updates, z 1912 to -3220, same launch) keeps the kart on the road, with 5 short flights left. Its ground contacts are the road profile along the lane x = -462 (`tools/road_profile.py`; the crawl drifted up to 13 units off the lane at points, and only updates within 1 unit are used). It is geometry: it feeds the replay below and is not a fit target.

**Transitions seen in the movement vector** (about 25 flights; the read stream has occasional duplicated and merged updates that split flights, so only clean cases are quoted). (1) *Take-off:* the kart keeps the vertical movement it had on the ramp (for example +2.90 on a ramp, then +2.76, +2.59 as gravity acts) and gravity acts from the first update off the road (the first flight update changes the vertical movement by -0.138 to -0.175 against the fitted -0.144; the horizontal movement shows a one-update transient of -0.23 to +0.04). (2) *Landing:* the vertical movement collapses to the road slope within two or three updates (-3.40, -1.23, -0.00 on a flat landing; -5.19, -3.72, -1.44 on a slope), and the horizontal movement is kept (three clean flat landings change it by 0.5% or less). The model sets the vertical movement at once, one to two updates earlier than the game.

**Replay and score.** `tools/takeoff_eval.py` replays a fast capture along z (observed z steps) on the crawl profile. The kart leaves the road when the ballistic height (last movement plus gravity) is above the road ahead by more than a threshold, then falls with the frozen gravity, and lands when the ballistic height reaches the road. An observed flight is a run of at least 4 updates more than 1 unit above the crawl profile. Results (threshold 0.2; the rule has no other parameter):

| capture | role | height rms (rule) | height rms (never leaves the road) | per-update agreement | take-offs within 3 updates | landings within 3 updates |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `r1` | tuning | 3.62 | 32.7 | 91.5% | 60% | 40% |
| `e1` | tuning | 9.13 | 19.9 | 93.4% | 50% | 50% |
| `e2` | held out | 5.50 | 30.1 | 91.3% | 75% | 62% |

The previous viewer rule (leaves when the straight-line height is more than 0.5 above the road) scores 5.0, 9.3 and 6.5 on height with 20 to 45% fewer matched take-offs. A sweep of the threshold on `r1` and `e1` (0 to 3.2) was flat to 0.2, then worse (1.6 or more drops the agreement to 79 to 86%); 0.2 on `e2` against 0 gives 91.3% against 89.7% per update and half the spurious hops (21 against 39). **The threshold 0.2 is tuned on `r1` and `e1` and checked on `e2`; `e2` is not used for it; `r1`, `e1` and `e2` all fed the gravity score, and the road profile is a third source.**

**Remaining discrepancies.** The replay predicts 15 to 31 flights where 5 to 8 are observed over 1 unit high (many are hops of one to three updates over bumps in the profile, which the observation threshold hides); the take-off and landing updates are right to within 3 updates for half to three quarters of the observed ones; the height error reaches 18 to 46 units in the worst flights (a mismatched landing on a ramp face). The crawl profile has chords across the short crawl flights, the lane is one line of one course, and nothing here covers steering in the air, landing on a ramp face at an angle, or the wall contacts.

**Assumptions introduced.** (1) The kart leaves the road and lands by the ballistic rule above (kart-rapier constant `TAKEOFF_GAP` = 0.2 native units); (2) the horizontal movement is preserved at landing and in flight; (3) the vertical movement at landing is the road slope at once. All three rest on the lane x = -462 of Excitebike Arena at Mario's speeds of 3 to 7.

Reproduce: `python3 tools/takeoff_eval.py --threshold 0.2 RUN:crawl RUN:r1 RUN:e1 RUN:e2` with `RUN=captures/suyu-discovery-fw225-air-v1`.

**Viewer fix: take-off over a crest (2026-11-25, no model change).** In the viewer the kart often stayed on the road where a climb turns into a descent. The replay above continues the kart's *last vertical movement*, but `kart-rapier` took the vertical speed from the slope under the kart. With the kart partly over the crest the road falls only a little in the first update (under the threshold), the kart then follows the new slope, its slope speed is negative, and the ballistic path never rises above the road again: whether it flew depended on the fraction of an update at which it crossed. `kart-rapier` now keeps the last body movement and uses it for the ballistic path and as the take-off velocity, as the replay does. This implements the evaluated rule faithfully; `TAKEOFF_GAP` and the gravity are unchanged and no capture was used. Check: on the viewer's ground (5 degree hill with a top and a descent) the kart now leaves at the end of the climb and again at the start of the descent, where it flew only at the climb before; the unit test `leaves_the_crest_where_a_climb_turns_into_a_descent_whatever_the_phase` fails on the old code (1 flight) and passes on the new one at 14 phase offsets. Untested against the game: a fresh session is still needed (item 19). Side effect seen: after a landing on a steep descent (10 degrees) the kart can hop again at once (landing still settles at the slope in one update, see Remaining discrepancies).

**Does gravity feel too strong? Checks against the captures (2026-11-25, no model change).** A report that the viewer's flights are shorter than the game's, and that more speed gives more airtime in the game, was tested three ways. (1) *Speed dependence of gravity:* the mean vertical acceleration of 40 flights (`gravity_fit.py` rules, `t1` `r1` `e1` to `e3`, so partly in-sample) against the horizontal movement per update: correlation 0.11, slope +0.0008 per unit of speed against a spread of 0.012. No dependence on speed is seen, so a speed-scaled gravity is not supported. (2) *The viewer's own ramps are gentle:* the 12 degree jump leaves at 1.6 units per update and peaks about 9 units up, 34 updates in the air; the captured Excitebike jumps leave at +2.9 to +3.5 (a slope of about 24 degrees at speed 6.5 to 7) and peak 40 to 120 units up. Flight time and height both grow with the vertical speed at the lip, which grows with speed times slope, so the viewer's low ramps cannot show the game's airtime. (3) *Replay on the game's own ramp:* `Ground::excitebike_lane` builds the road from the crawled profile (`courses/excitebike-lane-profile.v1.json`, written by `tools/export_lane_profile.py` from `crawl` `r1` `e1` `e2` `e3`, per-capture medians). Driving the model with the throttle held from the start line, the first big jump leaves at z 960 (captured 962), lasts 46 updates (49), peaks 43.5 above the start (46.5) and lands at z 636 (642): about 6% low in height and 3 updates short, with the frozen gravity and rule, on this lane. The test `excitebike_first_jump_flies_like_the_captured_one` pins this. The road profile is in-sample geometry (built from the same captures); the gravity and the rule were not fitted to this jump, but the rule was tuned on `r1` `e1` and checked on `e2`, so this is **not** a fresh evaluation. What would make the game's jumps look longer than the model's: the captures' own flights show the first updates after the lip decelerating less than gravity (+3.12, +3.08, +2.97, +2.83, +2.68: steps of -0.04, -0.11, -0.14, -0.15 per update), a curved lip the 1-unit profile only approximates; the unmodelled air attitude; and anything not in this lane (other courses, ramps with a boost).

*Profile pitfalls found on the way.* The raw profile has noise of up to a unit between neighbouring bins at the ramp faces; used directly, the kart left the lip at 3.6 to 4.4 units per update (captured 2.9 to 3.1) and peaked 2 to 3 times too high. The loader now averages 7 bins (3 either side) and merges bins that bend the road by less than 0.02 units: a quad per bin put an internal edge every unit of z and the kart bounced on flat road. The start stretch (z 1905 to 1800) has real bumps of 0.4 to 0.8 units in every capture, over which the model hops for 5 to 11 updates at slow speed, which the game's heights do not show; the replay's other spurious one-to-three-update hops remain (item 19).

*Threshold sweep for the spurious hops (no change adopted).* Raising `TAKEOFF_GAP` from 0.2 to 0.8 gave on `r1` `e1` `e2` agreement of 92.2, 92.4 and 91.7% (from 91.5, 93.4 and 91.3) and flights of at least 4 updates of 5, 3 and 6 against 5, 4 and 8 observed; but on `e3`, not used for tuning, the agreement fell from 86.2 to 82.9% and the height error rose from 3.6 to 8.5 units (flights of at least 4 updates 13 against 19 observed, from 15). A threshold that grows with the horizontal movement did not do better. 0.2 stays; `e3` has now been looked at and is no longer fresh for this rule.

### Fresh flight session `air-v2` (2026-11-25, frozen model and rule at 2b7ad4c, plans frozen at 9052d07)

**Setup.** A new launch of the same build (Suyu `2b16baf5...+mk8lab.2`, game 4.0.0, build ID `2c336a9b...`), Excitebike Arena Time Trial, 150cc, Mario, standard kart/tires/glider, zero coins; the 16 MB sweep found the same group at `0x2163113c88` as in `air-v1`, so the `air-v1` field addresses were reused (position read at rest: x -462.0, y 1001.78, z 1912.41, speed 0). Plans `n1` to `n3` (`tools/plans/flight-v2.json`) were written and committed before the launch: `n1` a slower approach (top speed 6.67 against 7.2), `n2` a 0.25 s right tap inside the first big flight and a brake tap later, `n3` the throttle released for 0.8 s and the brake held for 0.4 s from the first flight on, and a left tap later. 953, 946 and 1075 updates. Nothing in the model, the gravity or `TAKEOFF_GAP` was changed after seeing them, so all three are **fresh** for the gravity, for the take-off rule and for the lane geometry (taken from `air-v1`'s `crawl`, not these). `n2` and `n3` steer out of the lane (x -245 and x -618) and are scored only up to the first update more than 1 unit off x = -462 (`takeoff_eval.py --lane-only`, added after seeing that the unrestricted score of `n2` was meaningless: height rms 32).

**Gravity (`flight_eval.py`).** 27 flights. Observed per-flight vertical acceleration: mean -0.1432, sd 0.0096; the frozen constant (-0.1441) is 0.6% off the mean. End-of-flight height error with the frozen constant: rms 1.03, max 3.41 units; with zero gravity 58.6; with Rapier's default 57.5. Earlier fresh score (`e1` to `e3`, 26 flights): rms 3.1. The constant holds on a second fresh session.

**Take-off and landing (rule `TAKEOFF_GAP` 0.2, lane only).**

| capture | updates | height rms | per-update agreement | take-offs within 3 updates | landings within 3 updates | flights predicted / observed (4+ updates) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `n1` | 953 | 1.28 | 91.8% | 56% of 9 | 78% of 9 | 14 / 9 |
| `n2` | 340 | 0.56 | 91.6% | 50% of 2 | 50% of 2 | 4 / 2 |
| `n3` | 648 | 4.54 | 91.2% | 67% of 9 | 75% of 8 | 15 / 9 |

Agreement is 91 to 92%, as in the tuning captures (91 to 93%), and take-offs and landings inside 3 updates are 50 to 78% (earlier 50 to 75%): the rule does not degrade on new data. The rule still predicts about 1.5 to 2 flights for each observed one (the short hops of the earlier note), and `n2` has only two observed flights in the lane. Missed airborne updates (37, 9, 19) exceed false ones only on `n1` and `n2`; on `n3` false ones (31) exceed missed (19).

**Horizontal laws and steering in the air (observations, one event each, not scored against the model).** In `n2` a right tap (3.7 s to 3.95 s) fell entirely inside the first flight (updates 286 to 326). **Correction (2026-11-25, re-read from the raw stream):** an earlier version of this paragraph said the heading stayed at 180 degrees until landing; that confused the chassis orientation with the direction of travel. The chassis yaw *did* turn in flight: 10.63 degrees over updates 286 to 326, with 15 right-steer updates at the fixed 22.5 ms input delay. The direction of travel did not: horizontal movement stayed along -z (dx within 0.01, position x near -462) until the landing, and only then did dx grow (0.04 at update 330, 0.20 at 342). So steering acts on the chassis orientation in the air, and the path is not rotated toward it until contact. Scored on this one window (40 updates, model driven from the key log, no refit): heading RMSE 1.15 degrees (persistence 7.7) but position x RMSE 13.2 (persistence 0.025) and movement x RMSE 0.96 (persistence 0.003), because the model's frame law (lateral persistence 0.745) rotates the path toward the heading in the air. The candidate air rule, to be tested on fresh data and not applied yet: while airborne the horizontal movement keeps its direction (and the frame law is suspended) while the yaw follows the steering law. One event; no model change was made. The repeat `airrepeat` of the crest-restore launch is unusable (the throttle press was lost, the kart peaked at speed 2.06 and never reached the ramp). In `n3` (throttle released inside the first flight) the horizontal movement fell about 1.7% per update for the first ten updates of the flight (6.09 to 4.54) and then about 0.4% per update (4.54 to 4.30), while the forward speed along the chassis fell throughout, so the ground coast factor (0.983) holds for only part of the flight. Whether this is the model's coasting law with the pitch projection or an air law is open. These are two observations; a scored test needs the model driven from the key log (the steering scenarios' machinery) and more taps at different times in the flight.

**Remaining discrepancies and assumptions.** Unchanged from the earlier notes, plus: the air steering and coast behaviour above, which the model does not reproduce; the road profile is one lane (x = -462), so the `n2` and `n3` flights after the taps are not scored. No assumption was introduced; no model changed. Reproduce: `python3 tools/takeoff_eval.py --lane-only --threshold 0.2 RUN1:crawl RUN2:n1 RUN2:n2 RUN2:n3` and `python3 tools/flight_eval.py RUN2:n1 RUN2:n2 RUN2:n3` with `RUN1=captures/suyu-discovery-fw225-air-v1`, `RUN2=captures/suyu-discovery-fw225-air-v2`.

## GDB watchpoint session: the gravity and ground code (item 19, 2026-11-25)

**Setup.** One launch of Suyu `2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.2` with the GDB stub (`[Debugging] use_gdbstub=true`, port 6543), `main` build ID `2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000`, runtime base of `main` `0x80004000`, Excitebike Arena Time Trial, 150cc, Mario, standard equipment, zero coins. GDB 18.1 with `set architecture aarch64`, driven through a FIFO. Read only: hardware write watchpoints (`watch`), `printf` of registers and memory, `interrupt`, `continue &`; no writes to the guest. Captures are in `captures/suyu-discovery-fw225-gdb-v1/` (ignored by Git): `gdb.log` and the per-watch logs, `n1`-`n3` and `g1`-`g2` telemetry (recorded with the stops active, so not usable to score a model), `profile.json` copied from `air-v2`. The kart group was at `0x2163113c88` again (scan found one group) and the position read z 1912.41, speed 0 at rest. Offsets below are PC minus `0x80004000`.

**Smoke test results (observations).** The stub listens at once, the game does not boot until a client sends `continue`, and then boots and opens the bridge socket normally. `interrupt` and `continue &` work with background execution. `$s0` and `info registers s0` work. `watch` on a float gives a hardware watchpoint. **The PC reported at a hit is the instruction after the store**, and GDB hides writes that do not change the value. A hit costs about 10 ms of host time; the plans still ran (about 4,000 hits per 12 s plan).

**Observations: who writes what.** Offsets are of the store instruction.

| Watched | Store (module offset) | What the code does (one line) | Phase |
| --- | --- | --- | --- |
| movement y `0x2163113dc0` | `0x185a94` | derives movement as position minus a reference, in a per-update function, so the movement is not the state the physics integrates | every update |
| model-matrix y `0x216310d5c8` | `0x102554` (matrix transform), caller `0x1747fc` | the world matrix of the kart is composed from the physics position plus a constant model offset (1.776 above it at rest) | every update |
| physics position y `0x2163113898` (x19+48, x19 = `0x2163113868`) | `0x182934` (integrator) and `0x8d7648` (road correction), return address `0x185440` for the second | integrator: position += speed*direction + a + b + o (below); road correction: adds the sum of two displacement vectors | integrator every update; correction changes height on ground |
| `o_y` `0x21631138c4` (x19+92) | `0x8d74c8` (damping), `0x8d753c` (gravity), `0x184cfc` (compensation), `0x18aadc` (a hit shows the value 0 at the end of the update, so it is cleared there) | see below | damping and gravity every update; compensation in flight and on ground |

**Observations: the structure of the vertical motion** (object x19 = `0x2163113868` is the kart's physics object; its position is the vector at x19+44, its direction `d` at x19+764, speed `s` at x19+892):

1. Each update the position step is `s*d + a + b + o`, with `a` = x19+848, `b` = x19+860 (small vectors) and `o` = x19+88 (a vector kept apart from `s*d`).
2. `o` is first multiplied per axis by a damping triple, then gets the acceleration vector at x19+144 times `[x19+116]` times `[x19+216]` added. At rest the vector is `(0, -0.15, 0)` and both scalars read 1.0, so **gravity is a constant -0.15 per update squared added to `o_y`**. Measured in flight the damping of `o_y` is 0.995 per update (0.4238 -> 0.4217 etc.).
3. When the kart's direction `d` rotates, a compensation step subtracts `s*(d - d_previous)` (transformed) from `o`. It runs most updates. So `o` is the remainder of the velocity once the speed-times-direction part is taken out, and the total vertical velocity `s*d_y + o_y` keeps its value when `d` rotates.
4. On the ground `o` is `-0.15` times the road normal (length 0.15, perpendicular to `d`: `(0, -0.1366, -0.0621)` on a ramp), and the road-correction routine returns the position to the road every update, so the 1.0 per update fall never accumulates.
5. **Take-off and landing.** In the position-y watch of `n3`, the longest uninterrupted run of integrator hits at the usual reported PC is 54. GDB reports a change in the watched float. It cannot distinguish a same-value store from a skipped store.

**Hypothesis, consistent with one flight.** Because the 0.995 damping acts only on `o`, gravity on the total vertical velocity is `-0.15 - 0.005*o_y` per update, not a constant. With `o_y` ranging from +0.4 to -3.3 in a 40-update flight this gives -0.152 to -0.134, which would explain the 5% spread between flights (a flight that stays higher keeps a smaller `o_y`) and the +0.0008 per update drift inside long flights. Test on `g1` (the first 20 updates of the first flight, in-sample): predicted mean second difference of the height -0.1442, observed -0.1389; a constant -0.15 gives rms 0.0143 against 0.0109 for the prediction. The existing mean -0.1441 equals the predicted mean for this flight. The observed second difference has noise of about 0.01 per update from the compensation step. **This is a hypothesis from one flight, not a measurement of a law.** It needs the same decomposition scored on captures not used here.

**What stays unknown.** (a) Which upstream contact calculation makes the vertical correction disappear at a crest. The 0.2 threshold is empirical. (b) Where the per-object acceleration vector is initialized and which conditions select alternate damping values during play. (c) The landing settle over two or three updates: not examined in the code; the compensation step is the likely mechanism (a hypothesis). (d) The air turning and the coast decay in flight: the speed `s` and direction `d` update were not traced. (e) The `o_z` component decays by 0.995 as well (-0.0490 -> -0.0488 -> -0.0485), which would give a slow horizontal drag in flight on whatever part of the velocity sits in `o`.

**Experiments, metrics and assumptions.** Live GDB session only; no model changed, no model score computed, so there are no before/after metrics or regression to report. The consistency check above uses the logged flight `g1` of this session, which is also the flight the structure was read from, so it is not an evaluation. Assumption added: the object at `0x2163113868` is the kart's physics object (its position at x19+44 equals the matrix position up to the model offset and its movement fields are derived from it).

### What the road-correction caller does

On 2026-11-25 we compared the local 4.0.0 executable (matching the full main build ID above) with the existing `gdb-v1/n3-writes.txt` and `g2-writes.txt` traces. Every normal path through the caller reaches the position correction. Two state flags select one of two candidate vectors, with the first taking precedence. If both flags are clear, the caller skips merging a candidate. Otherwise it updates the componentwise minima and maxima in two existing vectors. Both paths then add the sum of those vectors to the position. An absent candidate can therefore coexist with a correction contributed earlier. The caller contains no comparison with a crest height or a 0.2-unit gap.

The damping setup immediately follows the correction call. Its default is 0.995 on each axis, with state-dependent alternatives of 0.70 and 0.98. The acceleration step combines two per-object vectors before scaling. In the exploratory `g2` trace, dividing each damping write by the preceding logged value for absolute starting values above 0.1 gives 0.994993 to 0.995007 (246 pairs). Subtracting each damping value from the immediately following gravity write gives −0.150010 to −0.149997 (251 pairs at the usual reported PCs). These observations confirm the two operations on the vertical remainder for this session. Predicting total kart height also requires the direction and speed contributions.

The origin of contact loss remains open. The discriminating measurement is the two accumulated vertical components immediately before the correction, together with the selected candidate and both flags, from the last grounded update through the first airborne updates. A height-change watch alone cannot recover those inputs. This analysis used existing exploratory traces and introduced no model parameters or new evaluation data.

### Live measurement of contact loss at a crest

A fresh launch on 2026-11-25 recorded three passes of the Excitebike Arena start lane at x = −462, with Mario, standard equipment, 150cc Time Trial and zero coins. Suyu build `2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.2`, firmware 22.5.0, MK8DX 4.0.0, main build `2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000`. A bounded scan read 7,762 available pages and returned one matching kart group. The physics object pointed to its own position field and read (−462, 1000, 1912.409) at zero speed. Raw access-watch logs, command scripts, scan, inventory, controls, profile and analysis scripts are in `captures/suyu-discovery-fw225-crest-v1/`. All three passes are exploratory and in-sample for the findings here. The later `clocked` attempt froze at the grid and is excluded.

**What the game measures.** Two calls apply the accumulated position correction within an update. We distinguished them by their return addresses and logged the accumulator at the final call, including same-value reads. In the detailed pass we also watched the return from the collision query and recorded its result bit, displacement components, margin and the subsequent correction. On this lane the query size was 6.12 native units. For an accepted hit, the game takes the length of the query displacement and removes the margin. When a positive length remains, the game applies that much displacement along the original vector. When the displacement is shorter than the margin, the vertical correction is zero. A query miss also gives zero on this lane. Result vectors can retain the last hit during a miss, so the return bit matters. Both optional flags at the final caller were clear throughout the measured first ramp.

| First big crest, continuous throttle | z | Query | Displacement length | Margin | Applied vertical correction |
| --- | ---: | --- | ---: | ---: | ---: |
| Last corrected update | 936.335 | hit | 1.150 | 1.000 | +0.1364 |
| First uncorrected update | 929.909 | hit | 0.348 | 1.000 | 0 |
| Following update | 923.190 | miss | unavailable | 1.000 | 0 |
| First corrected update on landing | 635.811 | hit | 3.301 | 1.000 | +2.3012 |
| Next update | 629.513 | hit | 1.147 | 1.000 | +0.1466 |

**Small crests.** On each of the three passes the first two bumps lost vertical correction for two updates each. Even during those four updates the detailed pass returned a query hit. On the first bump the displacement lengths were 0.589 and 0.463 against margins of 0.622 and 0.693. On the second they were 0.470 and 0.769 against a margin of 1.000. The frozen 0.2-gap replay on the crawled lane predicts six uncorrected updates at each bump. It starts the hops early and overstates their duration. A two-update loss of support need not produce a kart height more than one unit above the crawled profile, the earlier flight label.

**Cross-check.** Reconstructing the vertical correction from the logged query inputs over the first 640 moving updates (start to z = −1700) gave zero support-state mismatches and a maximum absolute correction difference of 0.00000030 native units. This checks the interpretation of the query output using the same trace. The independent Rust model still needs to generate that displacement from road geometry. Evaluating the existing 0.2-gap replay on observed z steps over the same stretch gave 31 false airborne and 11 false grounded updates. The interrupted-throttle pass gave 25 and 15 over 702 updates and lost support for 37 updates at the first big crest, against 44 with continuous throttle. These are disagreements with the measured zero-correction label. No model was fitted or changed.

**Landing on ramp faces.** Using one sample per final correction call avoids grouping equal position reads across a landing. Adding the measured correction to each physics position gives consecutive vertical steps on the first flat landing of −3.40, −1.23, 0.00. On the next ramp face (normal y = 0.819, z = +0.573) they were −2.22, −1.01, +3.87. The descending face (normal y = 0.962, z = −0.275) gave −5.19, −3.72, −1.48. In each sequence the middle value is the first update with correction. The first-contact displacement can resolve penetration while the net step that update is still downward. Reconstructing the horizontal displacement from the same query vector gave z steps of −6.31, −6.28, −6.30 on the flat, −6.42, −5.46, −5.70 on the ascending face, and −5.50, −5.92, −5.46 on the descending face. Preserving horizontal displacement through impact is therefore a poor approximation on those faces.

The margin reached 1.000 after rising from zero during the start. A scalar margin applied to a three-dimensional contact displacement has a different meaning from a vertical threshold above a one-dimensional crawl. The experiment establishes the local take-off and recontact decision on this equipment and lane. The multi-update landing velocity, air steering and the collision geometry for other lanes and courses require separate evidence.

## Game parameter tables (`/Common/Mush`, 4.0.0)

The game ships its kart stat tables as data files. Read them with `tools/game_params.py` to get a prediction for an open item, then confirm the prediction on a fresh capture. Use them instead of searching memory dumps for a parameter. A table value is a hypothesis for the model until a capture confirms it in the scenario being modelled. A match on one setup does not prove the table drives the game in another one.

**Source and scope.** The files come from the base game plus the 4.0.0 update (`main` build `2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000`), the same build as every capture here. They were extracted on 2026-11-25 from the user's own dump, with `nstool` 1.9.2 and local console keys:

```sh
cd decomp/secure
nstool -k <prod.keys> --basenca <base program NCA> -x /1/Common/Mush ../romfs/Mush <4.0.0 update program NCA>
```

The output and the keys stay in ignored folders (`decomp/`, `game_image/`). Do not commit the tables or copy whole rows into the repository: this section quotes only the values that were checked against our measurements.

**Layout.** Every file is a magic, a u32 size, a u16 section count and a u16 header size, then one u32 offset per section at 0x10, relative to the header size. Each section has a reversed 4-character tag, a u16 row count, a u16 version and 8 zero bytes, then the rows: f32, or i32 for the part points. `game_params.py sections` lists them.

| File | Sections | Reading |
| --- | --- | --- |
| `Performance.bin` | `PRWG` `PRAC` `PRON` `PROF` `PRDM` `PRMT` `PRSL` `PRSW` `PRSA` `PRSG` `PRTL` `PRTW` `PRTA` `PRTG`, 21 rows each | One table per stat, indexed by stat level. Rows 0 to 19 are monotonic; row 20 breaks the pattern (a default or special entry). Names from the tags: weight, acceleration, on-road and off-road traction, `DM` unknown, mini-turbo, speed on land / water / air / anti-gravity, turning on land / water / air / anti-gravity. |
| `Performance.bin` | `PTDV` 53 drivers, `PTBD` 41 bodies, `PTTR` 22 tires, `PTWG` 15 gliders | 14 integer stat points per part. Columns 5 to 8 are equal for every driver and so are 9 to 12, which places the four speeds and the four turnings. Columns 0 to 3 are taken as weight, acceleration and the two tractions, columns 4 and 13 are unknown. |
| `Parts.bin` | `DRVR` `BODY` (80 values per body) `TIRE` (36 per tire) `WING` `MISC` and pairing tables | Mostly geometry (offsets such as ±3.12 and 5.6). Meaning unknown without the code that reads it. Candidate source for wheel contact points (item 19). |
| `Course.bin` | `CSPM` (8 values per course), `CSTP` | `CSPM` looks like camera and draw distances (2200, 2500, 700). No gravity term. |
| Others | AI, audio, items, objects, UI | Not examined for physics. |

**Cross-check against the measured laws.** `python3 tools/game_params.py check` compares the tables with `models/mk8dx-4.0.0-longitudinal.v1.json`, for driver row 0 (taken as Mario: its stat class matches Mario's, and the Luigi-like class with turning 5 is row 1) and body, tire and glider row 0 (taken as the standard kart, standard tires and Super Glider; each has the expected identical clone rows).

| Quantity | Table value | Measured (model file) |
| --- | --- | --- |
| Mario speed limit, zero coins | `PRSL` level 12, column 0: 7.825 | 7.8251 and 7.8249 fitted, model 7.825 |
| Mario throttle rate | `PRAC` level 10, column 1: 0.0105 | 0.010498 to 0.010505, model 0.0105 |
| Baby Mario speed limit | `PRSL` level 7: 7.700 | 7.6999, model 7.700 |
| Baby Mario throttle rate | `PRAC` level 13: 0.0120 | 0.012000, model 0.012 |

All four measured values appear in the tables to the printed precision. The speed table steps 0.025 per level, with a second column 0.5 higher (its use is unknown; 200cc is a guess). The coin bonus of 0.05 per coin is not in these tables.

**Open: the level rule.** For Mario the point sums are 13 for speed and 11 for acceleration, one level above the matching rows. So `level = sum - 1` fits Mario. For Baby Mario it depends on which driver row is Baby Mario: rows 17 and 18 fit with the same offset of -1, rows 19 and 20 fit with no offset. With one rule for both racers, Baby Mario must be row 17 or 18. Driver row order is not verified. `game_params.py combo --driver N --body N --tire N --glider N` uses the offset of -1; pass `--offset 0` to compare. A third racer or a non-standard part, predicted before it is recorded, decides the rule.

**What the tables say about the open items.**

- **Item 14 (stat tables):** predict speed limit and throttle rate for any combination before recording it, and measure only to confirm. Weight, traction and turning tables exist too, but their units are not yet tied to a measured law.
- **Item 17 (drift and mini-turbo):** `PRMT` has 12 columns that look like three groups of an integer, a boost multiplier (about 1.05 to 1.40) and a second factor, then three increasing thresholds (280, 590 and 900 at level 0; 244, 518 and 792 at level 12) that look like drift-charge stages. These are unconfirmed readings.
- **Item 19 (flight):** no file holds a value near the measured gravity of -0.1441 per update squared (or -519 per second squared). The only nearby numbers are unrelated, such as the mini-turbo threshold 518. Gravity and the take-off rule are probably in code, so a write watchpoint on the vertical movement is still the way to find them. The air speed and air turning tables (`PRSA`, `PRTA`) equal the land tables at levels 0 to 19. So the different steering in the air seen in `air-v2` is not a different stat table, and probably comes from flight-state logic.

**Experiments, metrics and assumptions.** No capture was recorded and no model was changed. The cross-check reuses the fitted values of `models/mk8dx-4.0.0-longitudinal.v1.json`, so it is a comparison with in-sample numbers, not a validation. Assumptions: the row identities above, and the column order of the part points.


## Steering in the air: fresh session `s1` to `s3` and the no-path-rotation rule (item 19, 2026-11-25)

**Setup.** Launch `crest-restore-v1` (debugger-free, Excitebike Arena, Mario, standard equipment, 0 coins, key injection approved by the operator). Plans `s1` to `s3` (`tools/plans/air-steer-v3.json`) were frozen and committed at `0bd16c4` before recording; the model code was unchanged since `d1d5a44`. Each plan holds the throttle and taps a steering key for 0.15 to 0.25 s so that it falls early (`s1`, right, 3.45 s), late (`s2`, left, 3.75 s) or in the middle (`s3`, right, 0.15 s, 3.6 s) of the first flight. The earlier `airrepeat` capture is unusable: the throttle press was lost and the kart peaked at speed 2.06 without reaching the ramp. All three new captures reached speed 7.0 to 7.17 and z of -125 to -261. The kart took one coin near the end of `s2` (after the flight).

**Observation (three taps, one launch).** The chassis yaw follows the steering in the air, and the movement vector does not rotate toward it until the kart lands:

| capture | steer updates in flight | yaw change in flight | movement x in flight |
|---|---|---|---|
| `s1` (tap starts 6 updates before take-off) | 9 of 16 | 9.8 degrees | 0.52 to 0.56, set by the ground part of the tap |
| `s2` (tap wholly in flight) | 15 | 6.9 degrees | 0.000 to 0.005 |
| `s3` (tap in flight) | 9 | 9.1 degrees | 0.013 to 0.045 |

After landing (updates 328 to 331) the movement x changes again (`s2`: -0.024, -0.052). In `s1` the movement x kept rising for about 3 updates after take-off (0.303 to 0.516), so the path rotation does not stop at the instant of take-off.

**Frozen model against the windows (before).** The flight windows (4 or more updates above the crawled road, z 600 to 940; 39 to 41 updates) are free runs from the take-off state driven from the key log at the 22.5 ms delay. Position x RMSE: `n2` 13.17, `s1` 14.58, `s2` 8.14, `s3` 13.19, against persistence 0.025, 30.3, 0.038, 0.66. The model rotated the path with its 0.745 lateral-persistence frame law.

**Change (one subsystem: the frame law).** `kart_dynamics::Input.airborne` (default false; `RapierKart` sets it from its own airborne state, and scenario rows carry it): when set, the movement keeps its horizontal direction and its length follows the speed law; the yaw, stick and turn-drag laws are unchanged. A unit test covers it. No parameter was fitted. Assumption: the direction is frozen from the first airborne update, which `s1` shows is a simplification (the path kept rotating for about 3 updates after take-off).

**After (in-sample: `n2`, `s1` to `s3` informed the rule).** Position x RMSE: `n2` 0.025, `s1` 6.15, `s2` 0.037, `s3` 0.66; movement x RMSE 0.003, 0.276, 0.003, 0.035. Heading RMSE is unchanged (1.15, 0.76, 2.75, 0.49 degrees; persistence 7.7 to 9.3 for three of them). **Regression:** the 52 recorded stretches (`experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson`) score byte-identically before and after (the flag is false there); `cargo fmt`, `clippy` and the workspace tests pass. Scenarios: `experiments/mk8dx-4.0.0-air-steering-scenarios.v1.ndjson`, built by `tools/air_steering_scenarios.py`.

**Remaining discrepancies.** Speed RMSE in the windows is 0.71 to 0.85 and position z 8.2 to 10.6 (persistence 6 to 12.6): the model's speed law in flight does not match the game (observed speed falls from about 7.1 to 5.6 over a flight; the `n3` coast decay of 1.7% then 0.4% per update is the same open question). The continued path rotation after take-off, steering with the stick at different speeds in flight, and left/right asymmetry (one left tap only) are untested. A fresh session is needed to evaluate the rule: `n2`, `s1` to `s3` are now training data.


## Closing item 19: flight laws and a fresh evaluation (2026-11-25)

Five pieces were asked for: the horizontal speed law in flight, the path rotation after take-off, the gravity spread, the landing, and a fresh evaluation. Model `models/mk8dx-4.0.0-air.v1.json`; code `AirLaw`, `Input.airborne`, `Input.path_hold`, `Input.air_drag` in `kart-dynamics`, bookkeeping in `RapierKart`; tools `tools/air_flight_fit.py` (selection, fit, writes the model), `tools/air_scenarios.py`, `tools/lane_replays.py`; harness `simulation-runner lane-replay`. Selection of clean flights: take-off is the first update whose vertical movement fell by more than 0.1 (on a steep ramp the kart first rides the face with the vertical movement flat for 5 to 8 updates, which the height mask counts as flight); the flight ends before the first update whose vertical step is more than 0.5 from gravity (a contact or a merged read). 15 unique clean flights (23 with the steering ones) in `t1`, `r1`, `e1` to `e3`, `n1` to `n3`, `s1` to `s3`; `r1`, `e1`, `e2`, `e3` repeat the same first flight exactly (the game is deterministic), so identical flights count once.

**1. Horizontal speed in flight (fitted on the 15 unique clean flights, in-sample).** Observation: with the throttle held the horizontal movement `Mh` rises for about 20 updates and then falls at about 0.05 per update; under a released throttle it falls by the coast factor and then almost stops. Fitted law: the ground throttle and coast laws hold until the apex of the flight (`My at take-off / |g|` updates after take-off) plus 4 updates, then `Mh` is multiplied by 0.9975 per update (`apex_delay_updates` 4, `drag_per_update` 0.9975); the speed laws act on the horizontal movement, not on the speed along a ramp (on a ramp face `Mh` is 85 to 95% of it, and the throttle step was measured on `Mh`). `Mh` RMS over the flights: ground laws 0.377, this law 0.185 in-sample and 0.202 leave-one-capture-out. Through the runner (23 flights with the steering ones, 923 updates): movement z RMSE 0.626 (ground laws), 0.367 (path held, no drag), 0.210 (full law); position z 14.4, 4.4, 4.3; position x 4.45, 0.087, 0.088; speed 0.85, 0.60, 0.40; persistence: 0.572, 11.2, 0.75. **Rejected:** the movement as a constant-length vector rotating down (`Mh = sqrt(s^2 - My^2)`, `s` on the ground laws): `Mh` RMS 0.49 on the training flights and 0.92 on the fresh ones.

**2. Path rotation after take-off.** The path keeps rotating toward the heading under the ground frame law for `path_freeze_delay_updates` = 6 updates after take-off and is held from then on. Position x RMSE against the delay (0, 2, 4, 5, 6, 7, 8, 10): `s1` 9.24, 6.40, 3.34, 1.80, **0.28**, 1.21, 2.66, 5.42; `s3` 0.67, 0.67, 0.67, 0.67, 0.41, **0.18**, 0.93, 2.86; the fresh `f3` 10.54, 7.04, 3.66, 2.04, **0.49**, 1.02, 2.35, 4.54. The value 6 was chosen on `s1` and `s3` and confirmed on `f3`.

**3. Gravity spread.** Constant gravity is kept. The per-update regression on 541 airborne updates gives `dMy = -0.1442 - 0.0027 My` with sd 0.043 (mostly merged and duplicated reads); the damping the GDB trace suggests (-0.15 with 0.995 on all vertical movement) predicts a slope of -0.005 and an offset of -0.15. On the trajectory (leave-one-capture-out on the training flights) the literal hypothesis was worse than the constant, and the best two-parameter fit (-0.143, 0.996) won in 4 of 7 captures and lost in 2. **On the fresh flights** (14 flights, 583 updates; vertical movement RMS): constant -0.1441 0.241, the hypothesis 0.279, the two-parameter fit 0.231 (4% better, not adopted). The 5% spread between flights is not explained by damping of the remainder velocity.

**4. Landing.** On flat ground the settle is a snap to the road: the vertical movement goes from about -3.3 to the remaining gap (-1.23, -0.41, -1.97 on different flights) and then to 0, and the horizontal movement is kept (ratio 0.996 to 1.002 on 8 flat landings). On a ramp face the 3D speed is kept: `|M|` after the landing over the horizontal movement before it has a median of 1.071 (range 1.03 to 1.14, 12 up-slope landings). The gain was implemented (`landing_uphill_speed_gain`) and **not adopted** (value 1.0): replayed through `RapierKart` the horizontal distance covered in the 30 updates after the landing got worse (mean absolute error 8.8% to 10.5% over 18 cases). A gravity delay after leaving the road (the observed gravity onset is about 4 updates after the model's take-off) was also tried and rejected: it moves the model's landing 4 to 10 updates late. The model takes off about 4 updates (4.0 on the training flights, 4.2 on the fresh ones) before the game's gravity onset on every ramp; that is attributed to the crawled road mesh (a third of its bins are interpolated across the crawl's own flights) and is open.

**5. Fresh evaluation.** Model and code frozen at `e957400`, plans `tools/plans/air-eval-v4.json` committed in the same commit, recorded afterwards on the `crest-restore-v1` launch: `f1` (throttle released inside the first flight), `f2` (lower take-off speed), `f3` (left tap straddling take-off, the kart left the lane by 200 units), `f4` (brake tap early in flight). 14 clean flights, 583 updates, none of them used in any fit. Through the runner (frozen model): movement z RMSE ground laws 0.648, path held 0.654, full law 0.481 (persistence 0.604); position z 16.5, 16.6, 14.3 (12.9); position x 4.34, 2.87, 2.83 (9.14); speed 0.87, 0.87, 0.72 (0.83); heading 0.58 (3.57). `Mh` RMS: ground laws 0.511, air law 0.352. The gain sits in the flights from the first ramp (`f1@288`, `f2@302`, `f3@284`, `f4@285`: movement z 0.28, 0.16, 0.25, 0.17 against persistence 0.60, 0.36, 0.44, 1.31; and `f4@505`, 0.26 against 1.13); in 8 of the 10 other flights the law is worse than persistence (for example 0.64 against 0.41 for `f1@444`): there `Mh` rises 0.5 to 0.7 within 10 to 20 updates toward the 3D speed before take-off (peak about 0.98 of it) and then falls, which the law does not reproduce. Lane replays (`lane-replay` on segments seeded 8 updates before take-off, 12 fresh flights): z RMSE 23.0 (ground laws) to 19.0 (air law); y RMSE 20.9 to 22.2; take-off bias -4.2 updates, landing +2.5.

**A flaw the evaluation exposed.** In `e957400` the 6 update delay postponed both the path hold and the horizontal-speed convention, so during the delay the ground frame law used the 3D speed along the ramp as the horizontal speed and overshot the movement length. The numbers above are those of the frozen model. The fix (a separate `airborne` flag for the horizontal convention and `path_hold` for the frozen direction; no parameter changed) was made afterwards, so these figures are **post-hoc, not an evaluation** (the fresh captures are in-sample for the fix): fresh flights, movement z RMSE 0.648 (ground laws), 0.410 (path held), 0.214 (full law); position z 16.5, 5.3, 4.9; position x 4.34, 1.73, 1.69; speed 0.87, 0.60, 0.39. The training flights with the fixed code are in the first paragraph.

**Regression.** The 52 recorded stretches (`experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson`) score byte-identically before and after every change here (the new flags are false there); `cargo fmt`, `clippy`, the workspace tests, `ruff` and the 50 Python tests pass. **Assumptions added:** the air law holds for Mario with standard equipment on Excitebike Arena at speeds 3 to 7 and 15 flights; the apex of a flight is `vertical movement at take-off / |g|` and the delay 4; the path hold delay is 6 updates; the drag is the same for throttle and coast; flat landings keep the horizontal speed. **Remaining discrepancies:** the later-flight hump above; the take-off timing (mesh); position z of 4 to 5 over a 40 update flight even for the first ramp; one left tap and one brake tap in flight only; a flight needs the road profile of its lane. **Scenario files:** `experiments/mk8dx-4.0.0-air-scenarios.v1.ndjson` (the 23 clean lane flights of the training captures, steering ones included), `experiments/mk8dx-4.0.0-air-eval-scenarios.v1.ndjson` (fresh), lane segments `experiments/mk8dx-4.0.0-lane-segments.v1.ndjson` and `...-lane-segments-eval.v1.ndjson`. The earlier `air-steering-scenarios` file (the first part of item 19) was built with the previous meaning of the `airborne` flag and is superseded.

## Drift key checks and a first drift scout (item 17.2, 2026-11-27)

Session `captures/suyu-discovery-fw225-drift-v1/` (Git ignores it): MK8DX 4.0.0, Mario Kart Stadium 150cc Solo Time Trial, Mario with the standard kart, tires and glider, zero coins. Same `main` build as the profile; the profile's absolute addresses read z = 60 and speed 0 at the grid. Keys reached the game from the first command. Plans `kA` and `sL` of `tools/plans/drift-v1.json` ran through the approved driver and `tools/steering_capture.py`, analysed with `tools/steering_law.py` and `tools/drift_law.py`. These captures are one run each; nothing was fitted on them.

**`h` hops (observation).** An `h` tap at rest made the kart hop: airtime 14 updates, peak height 3.49 (`kA`), and 14 updates and 3.52 at speed 6.86 (`sL`). The frozen prediction `apex = |g| T^2 / 8` gives 3.53 for T = 14, within 1.2% on both. R is therefore `h`. This is one airtime, not a test of the relation (17.3 covers other airtimes).

**`d` is half deflection (observation).** Left with `d` at speed 7.19 gave a steady yaw rate of 0.3268 degrees per update. The steering model's full-deflection rate at that speed is 0.6467, so the ratio is 0.5053. A full right press (no `d`) at speed 7.1 measured 0.6530 against 0.6518 predicted, and a full left at 6.8 measured 0.6701 against 0.6686. The game receives a stick of about 0.5 (the 1% difference is the speed dependence of the table, not tested), so the stick modifier gives half deflection. It is one speed and one direction for the half case. The later half-right press in `kA` started after the kart reached the road edge (x about 2, speed 3.2) and is excluded.

**First drift (`sL`, observation, one run).** At speed 6.86 a Left tap of 0.3 s, then `h` and Left held. After the hop (14 updates) the chassis kept turning while the path turned more slowly: the slip angle (heading minus path) rose to a steady 50.7 degrees within about 70 updates, the yaw rate settled at 1.361 degrees per update (full Left alone gives 0.65 at that speed) and the path rate converged to 1.351. The speed fell from 6.86 to a steady 4.27, so the drift costs speed. The steady radius is 4.27 / (1.351 degrees in radians) = 181 units, far below the 450 guessed in the TODO and well inside the 300-unit road, but the kart still reached the left edge (x about 14) after 95 updates and hit the wall (speed -1.04 at 21.89 s); the rest of the capture is wall contact and must be cut. No spark colour was recorded (no video) and no mini-turbo release happened.

**Not known yet.** Whether the stick tap before `h` matters for the entry (17.4), the build-up law of the slip, the yaw rate and speed at other stick values, and the charge stages (17.6). The drift direction followed the stick (Left); the hop alone adds a yaw burst (2.9 degrees per update at take-off, against 0.66 before).

## Hops and a drift scout (item 17.3, 2026-11-27)

Same session and setup as the section above (`captures/suyu-discovery-fw225-drift-v1/`, Git ignores it). Plans `hA` to `hF`, `sL`, `sM` and `sN` of `tools/plans/drift-v1.json`; `kA` is included in the hop table. `tools/drift_law.py hops` lists them; `tools/screen_video.py` recorded the kart (480x300 crop of the window, about 30 frames per second, host clock) for `sM` and `sN`. Chaining plans without a restart left the kart at a heading of 165 degrees, so `hC` after 19.5 s ran off the straight (x = 615, z = 1100, a boost pad or ramp: speed 9.39, height 36). That window is excluded; later plans restarted the race first.

**The hop (observation, 14 clean hops).** At every speed from 0 to 7.4, with and without throttle, with `h` held for 0.1, 0.3, 0.5 s (`hA`) or 1 s (`hF`):

| | value |
|---|---|
| vertical movement at the first airborne update, above the ground slope | 0.938 to 0.995, mostly 0.947 to 0.95 |
| gravity inside the flight (mean second difference) | -0.1502 per update (-0.1500 to -0.1516 in 12 hops; -0.159 and -0.1176 in the two hops of `hC` at speed 1.7 and `sL`, whose flights touch other effects) |
| airtime | 14 updates (13 in 4 of 14 hops) |
| apex above the slope line | 3.35 to 3.59 (3.49 to 3.52 in 12 of 14) |
| speed change over the hop | the throttle law exactly (`hF`: increments match the longitudinal model to the fourth decimal before, during and after the hop) |

A hop adds a vertical movement of 0.95 and nothing else; the horizontal speed follows the ground throttle law in the air and after landing, as the air law says. The discrete sum 0.947 + 0.797 + ... reproduces the apex. Holding `h` does not lengthen the hop: `hF` held 54 updates and made one hop of 14 updates and apex 3.41, and `hA` taps of 6, 16 and 27 updates hopped the same way. The slope is real on the straight (vertical movement of -0.02 to -0.08 while rolling), so take-off and landing are read relative to it (`TAKEOFF_VY` 0.3, `LANDING_VY` 0.15 in `drift_law.py`).

**Frozen predictions (scored without edits).** `experiments/mk8dx-4.0.0-drift-predictions.v1.json`, hop section: apex = |g| T^2 / 8 with g = -0.1441. For the 10 hops with T = 14 it holds within 3% (3.35 to 3.59 against 3.53). For the 4 hops with T = 13 the prediction is 3.04 and the measurements are 3.23 to 3.52 (up to 15% above), so the stated rejection criterion (10% on any hop) is met: the relation is wrong at integer airtimes because it ignores the discretisation. The gravity inside a hop is -0.1502, 4% stronger than -0.1441, which was a mean over long flights; the hypothesis in the air section (gravity -0.15 on the total vertical movement with the remainder damping) is consistent with this, but not tested here. **Next prediction should use the discrete form:** vertical movement 0.95 at take-off, minus 0.15 per update.

**The take-off state is unchanged.** The yaw rate gains a burst at take-off (2.9 degrees per update against 0.66 before, `sL`), as the air law's path rotation rules describe, and the path direction is held in flight.

**Drift scout (observation, one run each, wall limited).** All three started at about x = 180, speed 6.9, with the stick pressed 0.3 s before `h`.

| run | stick during the drift | yaw rate | path rate | slip | speed | radius |
|---|---|---|---|---|---|---|
| `sL`, `sM` (inward) | Left | 1.33 to 1.36 | 1.23 to 1.30 (1.35 at the end of `sL`) | 50 degrees | 4.30 to 4.35 | 190 to 202 (181 from the final values of `sL`) |
| `sN` (outward) | Right, after 0.5 s of Left | 0.32 | 0.29 | 45 degrees | 4.98 | about 980 |

The radius is `speed / path rate in radians`. The stick therefore moves the radius from about 190 (inward) to about 980 (outward) while the slip stays near 45 to 50 degrees. Inward, the kart reaches the left wall (x about 0) after 95 updates; `sM` ended the drift at 71 updates (x = 42) and `sN` stayed on the road for the 3 s of the plan (one brush with the left wall near 22.8 s). The straight has room for about 1.3 s of an inward drift from its centre. A full third-stage charge may need a wider place (battle arena) or the outward stick.

**Sparks and the release (observation).** The video of `sM` shows smoke at the wheels in the hop, blue sparks from about 21.2 s (press at 20.30 s, so about 0.9 s or 55 updates after the press, including the hop's 14 updates), and an orange flame after the release at 21.6 s. At the release the speed rose from 4.27 to 4.78 in four updates before the kart hit the wall, so the mini-turbo acts from about the release update (the boost profile needs a run with room). `sN` showed blue sparks from 21.2 s to 22.7 s and no orange spark before the wall brush. Orange and purple sparks have not been seen in a drift. `tools/spark_reference.py` is calibrated for blue (hue 180 to 215) and the orange flame (hue 10 to 35); the purple range is a guess, and its detections near the end of `sM` and `sN` are the end-of-run scene (to be checked). The video receive latency is not measured.

**Remaining discrepancies and assumptions.** The hop law above is one kart (Mario, standard equipment), one course, 14 hops (12 clean of the contamination noted). The drift numbers are single runs that the wall cut. The stick tap before `h` was kept in all three drifts, so the entry rule is still open (17.4).

## Drift entry (item 17.4, 2026-11-27)

Same session and setup (`captures/suyu-discovery-fw225-drift-v1/`, plans `dA` to `dI` of `tools/plans/drift-v1.json`, from `tools/plans/make_drift_plans.py`; `tools/drift_law.py windows` gives the columns). Each drift is held 0.8 s. The race restarted before each plan. Inputs differ only in when the stick is pressed relative to `h` (paired in the sense that one plan holds one factor at a time; the repeats are not independent runs). Throttle held throughout. Slip is the chassis heading minus the movement direction; `+10, +20, +30` are updates after the landing. A hop lasts 14 updates (about 15 to 17 updates from the press to the landing update).

| Condition | speed | slip +10 | +20 | +30 | yaw rate +20 | drift |
|---|---|---|---|---|---|---|
| `h` alone, no stick (`dA`) | 7.14 | 0 | 0 | - | 0 | no |
| Left 0.3 s before `h` (`sM`, `dC`) | 5.6 to 6.9 | 35.7 to 36.1 | 44.1 | 48.7 | 1.0 | yes |
| Left and `h` together (`dB`) | 7.15 | 35.6 | 44.1 | - | 1.0 | yes |
| Left 0.12 s after `h` (`dA`) | 7.68 | 31.3 | 42.7 | 48.0 | 1.18 | yes |
| Left 0.2 s after (`dE`) | 7.18 | 29.2 | 41.9 | 47.6 | 1.25 | yes |
| Left 0.25 s after (`dI`) | 7.17 | 28.4 | 41.6 | 47.5 | 1.28 | yes |
| Left 0.35 s after (`dF`) | 7.17 | 2.5 | 4.8 | 4.1 | 0.65 | no |
| Right 0.4 s after (`dF`) | 6.18 | 0.1 | -3.9 | -4.1 | -0.71 | no |
| Left 0.5 s after, landed (`dB`) | 6.93 | 0.05 | 1.9 | 3.5 | 0.65 | no |
| Right 0.3 s before `h` (`dC`) | 6.84 | -34.5 | -43.4 | - | -0.93 | yes, mirrored |
| Right 0.3 s after (`dI`, x = 4, next to the wall) | 5.43 | -5.5 | -9.3 | -11.2 | -0.93 | no (ordinary steering: its yaw rate is the model's full stick at speed 4) |
| Left 0.3 s after (`dE`, x = -20, speed 2.5, after a wall hit) | 2.47 | 22.9 | 25.7 | wall | 0.92 | drift-like, unreliable start |
| Left and `h` at rest (`dG`) | 0 | no movement | | | -0.03 | no yaw at rest |

**Entry rule (observation, one course, Mario with standard equipment).**
- `h` alone does a hop and no drift: the yaw rate and slip stay at zero.
- A drift starts at the landing when the stick is deflected at or before it, and its direction is the stick's: Left gives positive slip, Right negative, with the same size (34.5 to 36).
- The stick may be pressed before `h`, with `h`, or up to 0.25 s after it (inside the hop, before the landing at 0.25 to 0.28 s): all give the same drift by 30 updates after the landing (47.5 to 48.7 degrees of slip, yaw rate 1.28 to 1.34). The slip builds a little slower when the stick comes later (28 to 31 at +10 against 36).
- A stick pressed 0.35 s after `h` or later (the kart has landed, stick effective 7 or more updates after the landing) gives ordinary steering with `h` held: slip below 5 degrees and the normal yaw rate. `h` held alone does not start a drift later.
- 0.3 s is the unclear point: one run drifted at speed 2.5 next to the wall and one did not at speed 5.4 beside the wall. The edge of the window is therefore between 0.25 and 0.35 s after `h` (about when the landing is reached, to 3 updates after it).
- Nothing happens at rest (no motion to turn). Drifts do form at low speed: 1.4 (`dG`), 1.6, 3.3 (`dH`): slip 19.8, 21.5 and 25.3 at +20, yaw rate 0.84 to 0.93 (ordinary steering at speed 2.8 has slip -2.8 and yaw 0.985, from `a1` and `a5`). The minimum speed is below 1.2 and was not found (0.15 s of throttle gave 1.38, the lowest clean entry); the drifts at speeds 1.2 and 2.3 started at x = 15 and -115 and are not used.
- The size of the drift depends on the speed: the slip at +20 is 19.8 (speed 1.4), 21.5 (1.6), 25.3 (3.3), 44 (5.6 and above). That is not a smooth function of the speed from these points, and the slip at +30 is 48 to 49 at speeds above 5.6. The speed falls during the drift (about 7 to 4.3), which 17.5 measures in steady state.

**Exclusions and limits.** Entries with x at or below 15 (`dD` at 1.2 and 2.3, `dE` 0.3 s, `dH` second entry, which ended at x = -122 where the kart is off the road or against a wall) are listed above only where marked, not used for the rule. A Left drift pulls the kart toward the left wall, so later entries in a run started at x = -20 to 143 after the first one; the second entries of later plans mirrored the stick to compensate (`dF`, `dI`). Every row is one press; the 0.25 to 0.35 s window edge needs a repeat, and nothing here was held out or frozen beforehand (these are exploratory). Video was recorded for `dA` to `dD` and `dG` to `dH` but not analysed.

## Steady drift state, the stick transient, and the entry edge (item 17.5, 2026-11-27)

Mario Kart Stadium 150cc Time Trial, Mario with the standard kart, tires and glider, zero coins. Sessions `captures/suyu-discovery-fw225-drift-v2/` (`uA`) and `-v3/` (the rest), both launched fresh from the loader-reported `main` build; the profile addresses read z = 60 and speed 0 in each. The plans are `tools/plans/make_drift_steady_plans.py` (`drift-steady-v1.json` and its `.split.json`, committed in `98f680a` and `c8ad467` before any of these captures; the second commit changed only the run structure, one condition per run, after the chained second condition of `uA` started at the wall). Each run: throttle to a speed (A about 7.1, B about 3.8), `h` and the stick toward the drift for 0.35 s (the entry), then the test stick for the rest of the hold (0.95 to 1.35 s), then release. **Fit set:** Left drifts `uA` to `uH`. **Held-out set:** the same conditions with Right drifts `vA` to `vH` (no model has been fitted yet; the held-out set was recorded after the fit plans were frozen and is for the item 17.8 model). `tools/drift_steady.py` gives the table below (the mean over updates 65 to 95 after the press, Right drifts mirrored; the numbers are also in `experiments/mk8dx-4.0.0-drift-steady.v1.json`).

| test stick (toward the drift = +) | yaw rate Left / Right | path rate | slip | speed | radius |
|---|---|---|---|---|---|
| +1 (in), A | 1.355 / 1.349 | 1.344 / 1.458 (wall) | 50.7 / 50.1 | 4.34 / 4.34 | about 185 / 171 |
| +0.5 (half in, `d`), A | 0.972 / 0.975 | 0.955 / 0.958 | 48.35 / 48.35 | 4.81 / 4.80 | 289 / 287 |
| 0 (neutral), A | 0.837 / 0.840 | 0.819 / 0.819 | 47.7 / 47.6 | 4.89 / 4.89 | 342 / 342 |
| -0.5 (half out), A | 0.442 / 0.447 | 0.433 / 0.433 | 45.8 / 45.7 | 5.03 / 5.04 | 666 / 667 |
| -1 (out), A | 0.310 / 0.316 | 0.304 / 0.304 | 45.15 / 45.05 | 5.07 / 5.08 | 957 / 958 |
| +1 (in), B | 1.296 / 1.357 (Left left the road) | 1.386 / 1.338 | 50.65 / 50.6 | 3.56 / 3.53 | 147 / 151 |
| 0, B | 0.830 / 0.838 | 0.818 / 0.816 | 47.8 / 47.4 | 3.98 / 4.00 | 279 / 280 |
| -1, B | 0.309 / 0.301 | 0.295 / 0.294 | 44.9 / 44.9 | 4.15 / 4.12 | 806 / 803 |

**Observations.** (1) The steady slip, yaw rate and path rate depend on the stick and not on the entry speed: neutral gives 0.837 / 0.830 and slip 47.7 / 47.8 at speeds 7.1 and 3.8. The slip of 20 to 25 seen at +20 updates in 17.4 at low speed was an early point of the same build-up (a drift at speed 3.8 reaches 50.7 by 75 updates). (2) Left and Right agree to 0.01 degrees per update or better wherever neither run touched a wall (the mirror law), and the two `in` runs differ by 0.1 in the path rate because their windows end at the release near the wall. (3) The yaw rate is not linear in the stick: 1.352, 0.973, 0.838, 0.444, 0.313 for +1, +0.5, 0, -0.5, -1 (mean of the two directions; steps 0.38, 0.14, 0.39, 0.13). Half deflection with `d` gives 0.973 and 0.444, close to the neutral and the outward values, which is not a half way point. (4) The radius runs from about 185 (full inward) to about 960 (full outward). The radius is `speed / path rate`.

**Stick transient.** After the stick changes inside the drift, the yaw rate approaches its new value exponentially with a factor of 0.92 per update (a time constant of 11.6 to 12.7 updates) for the neutral, half-in, half-out and out tests alike, and the hop's yaw burst (about +1.8 degrees per update at 10 updates after the press) comes first. The yaw rate then keeps creeping up by about 0.004 per update after update 70 (neutral 0.79 at 70, 0.90 at 90), so the table values are means over a window that is not perfectly flat (the slip slope over the window is 0.002 to 0.016 degrees per update; the radius values inherit this).

**Speed in the drift (hypothesis).** The speed falls from the entry speed to a value that depends on the stick: 4.34 (in), 4.8 (half in), 4.89 (neutral), 5.03 (half out), 5.07 (out) from speed A, and from speed B (3.8) it first falls then rises to 3.98 (neutral) and 4.15 (out) under the throttle. The implied drag (the throttle step 0.0105 (7.825 - v) minus the measured speed change) over updates 65 to 95 is 0.0272 (out), 0.0278 (half out), 0.0295 (neutral), 0.0308 (half in) per update in the A runs, and 0.0272 (out), 0.0298 (neutral) in the B runs, so it is the same at speeds 3.5 to 5, which is what a constant drag gives, not one proportional to the speed (drag over speed: 0.0054 to 0.0075). Equivalently the speed follows the throttle law with a smaller limit (about 5.2 outward, 5.0 neutral, 4.9 half in). The `in` runs are not reliable for this (wall, slopes). The fall from 7.1 to the settled value takes about 45 updates, is not exponential (about -0.058 per update, then -0.04, then flat) and is not modelled.

**Entry edge (17.4 follow-up, clean).** The stick pressed 0.3 s after `h` at speed 7.14 gave no drift in both directions (`eL`: slip 3.0 at +10 and 5.2 at +20, yaw 0.65 to 0.70; `eR`: -3.5 and -5.2, yaw -0.65 to -1.17). Together with `dI` (a drift at 0.25 s), the edge of the entry window is between 0.25 and 0.30 s after `h` (about 15 to 18 updates; the landing is at 15 to 17 updates), consistent with "the stick must be deflected by the landing".

**Limits.** One kart, one course, one pair of speeds (7.1 and 3.8), one run per condition. The inward runs stop at 76 to 78 updates because of the wall; their steady values are the least certain. The low-speed (B) drifts begin in a sloped region (z about 1900 to 2100); the landing detection fails there, so the metrics in this section are measured from the press. Several B runs end off the road (x < 0 for `uF`, `uG` and x up to 697 for `vF`, `vG`) after the window used. No wall, collision or grass effect was modelled or checked. The first launch of this session (`-v2`) had graphical corruption and was restarted (`-v3`); its only capture used here is `uA`, whose numbers match the `-v3` runs (slip 50.7 against 50.6 for `vF`).

## The drift charge counter and the spark stages (item 17.6, 2026-11-27)

Sessions `captures/suyu-discovery-fw225-drift-v3/` and `-v4/` (same setup as the sections above; `-v3` ended after 45 minutes because of a fixed session limit in the untracked driver script, which now reads `MK8_SESSION_SECONDS`; `-v4` is a fresh launch). Plans in `tools/plans/make_drift_charge_plans.py` (`drift-charge-v1.json`); `tools/block_capture.py` records a 4 KB block of guest memory around the kart's physics object (`0x216372CE00`, read-only, about 0.15 ms per read, every 4 ms) and `tools/charge_scan.py`, `tools/charge_report.py` read it. Per-run numbers are in `experiments/mk8dx-4.0.0-drift-charge.v1.json`.

**Finding (observation, 13 runs).** A float at block offset 1776 (guest `0x216372D4F0` = `0x216372CE00` + 1776 in these launches; the profile addresses held in all four launches, but the counter address is not yet in the versioned profile) is the drift charge. It is 0 outside a drift, starts rising at the landing of the hop (15 updates after the `h` press, 14 to 16), and returns to 0 when the drift ends (release, or a wall or obstacle hit). The three floats stored beside it (offsets 1780, 1784, 1788) read **244, 518 and 792**, the `PRMT` thresholds for Mario's standard combination (level 12), as the frozen prediction said; offsets 1792, 1796, 1800 hold 250, 660 and 1100 (the default `PRMT` row 20 values), which is not understood. The counter at the first landing update and the three stage floats also read as integers at offset 1808 (the tick count), which rises by 1 per update with the counter.

**Law of the counter (observation, 13 runs).** Per update, from the landing: +5 for the first 6 updates in every drift; then +5 per update if the stick is held fully toward the drift (the `in` condition: 7 runs, speeds 3.7 to 7.1) and +2 per update in every other case (neutral, half in, half out, out: 5 runs, one run with a stick change from the entry). So the counter after n updates from the landing is `30 + 5 (n - 6)` inward and `30 + 2 (n - 6)` otherwise. The stage updates after the press (15 plus n): stage 1 (244) at 64 (64.0 to 65.2 measured, 5 runs), stage 2 (518) at 119 (118.6 and 119.6 measured, 2 runs) with the inward stick; with the other sticks stage 1 comes after 15 + 113 = 128 updates (the runs ended at 194, 82 steps: the counter had not reached it at the 99 to 102 updates the plans held). Stage 3 (792) would be at update 174 (inward) and was **not reached**: the plaza has walls and pipes and every drift of 2.9 s or more ended in an obstacle (`cL3`, `cU1`, `cU2`, `cT1`, `cT2`: failed attempts at positioning, kept in the plan file). **The frozen `PRMT` prediction holds:** stage times in the ratio 244 : 518 : 792 for the same rate (the measured crossings 64 and 119 updates after the press are 49 and 104 updates after the landing, a ratio of 0.471, against 244/518 = 0.471), the gap between stages 2 and 3 equalling the gap between 1 and 2 (274 counter units, 55 updates inward) is untested.

**Rendered sparks (observation).** With `tools/screen_video.py` and `tools/spark_reference.py`, the blue sparks begin 0.13 s after stage 1 is crossed (cR1: counter 244 at 20.147 s, first blue at 20.279 s) and the orange sparks after stage 2 (518 at 21.062 s, orange at 21.108 s, 0.05 s later): the video's receive latency (not measured) is of that order. The purple spark was not seen in a drift: the purple detections of the older sessions are the scene (see 17.3). So the colour stages are blue at 244 and orange at 518 (observed) and, from the table, purple at 792 (not observed).

**Limits.** Mario with standard equipment on Mario Kart Stadium only. The block offsets are for this launch (the address of the counter must be re-found after a launch: `charge_scan.py` finds it as the float that is 0 before a drift and +5 or +2 per update in it). No stage-3 data, no stage-2 release (17.7). The ratio statement above is stated from two stage-2 crossings. The reason for 5 against 2 is unknown (full stick toward the drift, or the slip direction being the same as the stick); the half stick with `d` gives 2.

## Release and mini-turbo (item 17.7, 2026-11-27)

Session `captures/suyu-discovery-fw225-drift-v4/`, plans `mR0` to `mR5` of `tools/plans/make_drift_charge_plans.py`: Right drifts with the stick fully inward from the grid side at speed 5.5, `h` and the stick released together with the throttle kept, then a brake. The release series needs a long drift and the plaza has walls and pipes, so only part of it worked.

| run | held (press to release) | counter at the release | clean? |
|---|---|---|---|
| `mR0` | 0.8 s | 167 (before stage 1) | yes |
| `mR1` | 1.6 s | 402 (stage 1, between 244 and 518) | yes for 29 updates, then the right wall |
| `mR2` | 2.2 s | 597 (stage 2) | no: the wall at x = 698 at the release |
| `mR3` | 2.1 s, aimed 15 degrees left | 515 (just before stage 2) | no: an obstacle before the release (speed 0.8) |
| `mR4` | 1.3 s, aimed 40 degrees left | about 300 | no: hit the far wall before the release |

**Release before stage 1 (`mR0`, observation): no boost.** The speed follows the throttle law after the release (dv 0.052 to 0.059 per update at speed 4.0 to 4.3, the road law's 0.0105 (7.825 - v) = 0.040 plus the recovery of the drift's speed loss: the kart was below the drift's settled speed), nothing like the stage-1 run.

**Release in stage 1 (`mR1`, observation, one run, 29 updates before the wall): a boost with no delay.** The speed rises from 3.995 at the release update by 0.142, 0.185, 0.196, 0.194, 0.192, 0.189, 0.185, 0.182 ... down to 0.137 per update (update 26), still increasing when the wall ended the run at 8.54 (update 29). The throttle step over the same updates is 0.040 falling to 0, so the extra above the throttle law is 0.159 (updates 2 to 6), 0.149 (updates 14 to 16), 0.142 (updates 18 to 26) and 0.102 at the first update: roughly 0.15 per update, slowly falling. It starts at the release update itself (the Mushroom starts 2 updates after its use). The cap is not reached (the speed passes 8.54 while the Mushroom's cap is 9.39 and the `PRMT` group A cap would be 1.115 x 7.825 = 8.725) and the duration is not reached either (more than 29 updates; the `PRMT` integer of group A is 33). **Hypothesis from the table, partly supported:** the stage-1 mini-turbo follows the Mushroom law of `models/mk8dx-4.0.0-boost.v1.json` with the `PRMT` group A: extra `factor x multiplier` = 0.1335 x 1.115 = 0.149 (the measured 0.149 to 0.159 early, 0.142 late), duration 33 and cap 8.725. The cap and duration are **not tested**. This disagrees with the frozen stage-to-group reading in one respect: the `PRMT` multiplier is not the cap scale of the Mushroom (1.2), and the extra of the Mushroom (0.350) is not the factor of its group (0.125 in row 20), so the extra = factor x multiplier match may be a coincidence.

**Release in stage 2 and stage 3: not measured.** No clean run exists (`mR2`, `mR3`, `mR4`), and stage 3 was not reached (17.6). Everything the model says about them is the `PRMT` reading (groups B and C: 96 / 1.115 / 0.1235 and 28 / 1.365 / 0.207) and is untested.

**The path after the release (observation, `mR0`, `mR1`).** The chassis stops turning at the release (the yaw rate goes from -1.24 to +0.28 degrees per update and decays to +0.09 over 28 updates, a small recovery turn with the throttle kept), and the slip decays slowly: -48.3 at the release, -44.7 at 6 updates, -36.2 at 14, -24 at 24, -18 at 28 (about 4% of the slip per update, a time constant of about 25 updates). This is not the ground law's 0.745 persistence (which would straighten the path in 5 updates); the drift's lateral movement carries on and decays slowly. The two runs agree to a few degrees.

**Limits and what remains.** One kart, one stage tested, 29 updates of a boost, two runs with a clean release. Duration, cap, the fall at the end, stages 2 and 3, the left drift and a release with a different stick are open. The plaza of Mario Kart Stadium is too small for a drift beyond 2.4 s; another place (a battle arena, or a longer straight with the outward stick) is needed for stage 3 and stage 2.

## Drift model v1 (item 17.8, 2026-11-27)

`models/mk8dx-4.0.0-drift.v1.json` (written by `tools/drift_fit.py`, refined by `tools/drift_tune.py`), the drift state in `crates/kart-dynamics/src/drift.rs` (hop, steady drift, charge, release, boost), `Input.drift` and `Input.half_stick`, `h` and `d` in `kart-viewer`, scenario files `experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson` (and the `-nodrift` variant) from `tools/drift_scenarios.py`, scores in `experiments/mk8dx-4.0.0-drift-score.v1.json`. Committed before the fresh session of 17.9.

**Structure.** One subsystem: the drift. Ground laws are untouched; with no `h` the step is the ground step exactly. (1) `h` goes down on the ground at speed above 1: a hop. The path is held in the hop; the yaw rate follows a table (the mean yaw rate of the fit drifts by update after the press: a kick of about 2.6 degrees per update at 3 to 5 updates, falling to 1.55 at the landing, 15 updates after the press, and then collapsing to about 0 within 5 updates) once a stick direction has been set by the first deflection within 17 updates of the press. No direction: no drift, and `h` released in the hop cancels it. (2) After the landing: the yaw rate approaches a target that depends on the stick toward the drift (1.33 / 0.97 / 0.83 / 0.44 / 0.31 degrees per update at +1, +0.5, 0, -0.5, -1) with a factor of 0.09 per update; the path direction rotates with a slip attractor, `path rate' = path rate + 0.48 (0.107 (slip - 46.8) - path rate)` (slip in degrees, positive in the drift direction); the **path speed** (the length of the movement vector) follows the throttle law plus a residual of -0.002 - 0.004 x (x the stick), and the **forward speed is the path speed times the cosine of the slip**. This is the correction that made the model work: the speed that falls in a drift is the forward component, not the movement (measured: the movement length goes from 7.13 to 7.4 over 80 updates, the forward speed from 7.13 to 4.9; at entry speed 3.8 the movement grows from 3.8 to 6.0 while the forward speed stays at 3.8). (3) The charge counts from the landing as measured in 17.6 (5 per update for 6 updates, then 5 with the stick fully inward and 2 otherwise; 244, 518, 792). (4) The release: the path rotates toward the heading by 3.7% of the slip per update (the slow straightening of 17.7), the path speed loses 0.045 per update beyond the throttle law (mean of `mR0`) unless a boost runs, the boost for the stage reached is a ramp 0.056 + 0.0072 j per update (j updates after the release) up to the stage's total extra, then a cap and a duration. **Stage 1 values come from `mR1`; stage 2 and stage 3 values are the `PRMT` table's groups B and C and are untested; the duration (33) and cap (1.115 x limit) of stage 1 are also the table's.** The stage-1 total extra of 0.149 is the table's factor x multiplier (0.1335 x 1.115) and agrees with the measured 0.145 (ramp end) to 3%: the path speed gain over the throttle law in `mR1` is 0.10 per update, 0.145 with the release friction added back.

**Fit and held-out.** The yaw table, hop kick, yaw approach, path law and speed residuals were fitted on the Left drifts `uA` to `uH` only; the Right drifts `vA` to `vH` were never put through the fit or the tuning. They were looked at before: the 17.5 report tabulated their steady means to check the mirror symmetry, so they are **held out of the fitting, not blind**. The fresh evaluation is item 17.9. The release friction and the slip decay of the release come from `mR0` and `mR1` (17.7); the boost ramp from `mR1`.

**Results** (free runs from 6 updates before the press, to 45 updates after the release or the first wall event, 8 scenarios and about 1,070 updates per set):

| | fit (Left, in sample) | held out (Right) | no drift (ground model) | persistence |
|---|---|---|---|---|
| heading RMSE (degrees) | 5.7 | 6.0 | 50.3 / 49.0 | 52.7 / 52.5 |
| speed RMSE | 0.39 | 0.37 | 1.22 / 1.23 | 1.54 / 1.61 |
| position x RMSE | 34 | 36 | 89 / 85 | 69 / 80 |
| position z RMSE | 8.5 | 12.3 | 76 / 73 | 71 / 73 |
| movement x RMSE | 0.73 | 0.73 | 2.46 / 2.47 | 2.22 / 2.27 |

Before the path-speed correction the same model had a heading RMSE of 20 and a position z RMSE of 128; the yaw table with the landing collapse took the heading to 6 and the path speed took the position z to 12.

**Regression.** The 20 outputs of `simulation-runner score` over the 10 existing scenario files (the 52 recorded stretches, the held-out, the boost, air and surface sets) are byte-identical before and after the change (`cmp`). 27 `kart-dynamics` tests (7 new for the drift: `h` alone gives no drift, a stick before the landing or up to 10 updates after the press does and one 30 updates after does not, the Right drift mirrors the Left, the charge crosses 244 and 518 at 49 and 104 updates after the landing, a release before stage 1 slows the path speed and one in stage 1 raises it, and the model file is not synthetic), the other workspace tests, `cargo fmt` and `clippy` pass.

**Remaining discrepancies.** (1) The timing of the path's outward swing 30 to 40 updates after the press: the attractor model lets the path turn the wrong way for fewer updates than the game (movement x error up to 2 units). (2) During the hop the model holds the path; the game rotates it by 4 degrees. (3) The speed RMSE of 0.37 comes from the slip error through the cosine. (4) The scenarios are cut by the first wall event, so the long inward drifts end early. (5) Boosts: stage 2 and 3 are untested, the stage 1 duration and cap are untested, the boost at low speed and with a stick change are unmeasured. (6) The kick table is a mean of 8 runs at two entry speeds; its dependence on speed is not modelled (the low-speed drifts of 17.4 show a smaller early slip). **Assumptions added:** Mario with standard equipment on a flat road; `d` gives a stick scale of exactly 0.5 for the drift stick; the direction is set by the first stick within 17 updates; the path speed follows the throttle law in the hop; the release friction is a constant.

## Fresh evaluation of the drift model (item 17.9, 2026-11-27)

Plans `eA` to `eG` (`tools/plans/make_drift_eval_plans.py`, committed in `810a680` after the model in `36d0e18`, before any recording), recorded in `captures/suyu-discovery-fw225-drift-v4/` (same launch, build and setup as 17.6 and 17.7). None of the conditions was in the fit set or in the release runs; **all nine drift windows are fresh** (`eB` is three chained drifts). Scenarios: `experiments/mk8dx-4.0.0-drift-eval-scenarios.v1.ndjson` (and the `-nodrift` variant), scored free from 6 updates before each press to 45 updates after the release or the first wall event, inputs from the key log at the 22.5 ms delay, scores in `experiments/mk8dx-4.0.0-drift-eval-score.v1.json`. The Stadium plaza allows about 2.4 s of drift, so every plan stays within stage 1: **stages 2 and 3 and their boosts were not evaluated.**

| fresh, 9 windows, 1,047 updates | drift model | no drift | persistence |
|---|---|---|---|
| heading RMSE (degrees) | 5.5 | 38.2 | 57.2 |
| speed RMSE | 0.75 (0.26 to 0.61 without `eC`) | 1.20 | 1.10 |
| position x RMSE | 32 | 81 | 95 |
| position z RMSE | 16.5 | 45 | 51 |
| movement x RMSE | 0.97 | 2.33 | 2.95 |

Per window: heading RMSE 1.9 (`eA`), 10.7 (`eB` chained, the worst), 5.5 (`eC`), 3.9, 6.6, 4.5, 3.6. **The speed error of 0.75 comes from one window**: `eC` (a Left drift that left the plaza at x = -436, onto the grass, where the game's speed is capped near 4.4 while the model boosts to 7.9; the grass is not part of this model). The speed error of the others is 0.26 to 0.61.

**The stage decision and the charge counter (observation, model rule against the measured counter).** The counter at the release predicted from the key log (5 for 6 updates, then 5 with the stick fully inward and 2 otherwise, from the landing) against the measured maximum: `eA` 282 / 284, `eB` 130 / 132 and 130 / 137, `eC` 305 / 314, `eD` 280 / 287, `eE` 343 / 342, `eF` 178 / 177, `eG` 226 / 225; the third drift of `eB` is the exception (195 predicted against 117 measured: it follows two drifts and was probably cut by a wall, not examined). So the counter law holds on mixed sticks, half sticks and short chained drifts to within 1 to 9 counts, and the stage decision (244) is right in all eight comparable windows (`eA`, `eC`, `eD`, `eE` reached stage 1 and boosted in the game, `eB`, `eF`, `eG` did not).

**The boost profile (observation).** Forward speed after the release, game / model, in updates 0, 5, 10, 15, 20, 25: `eD` (stage 1, from speed 3.7) 3.86 / 3.37, 4.81 / 4.25, 5.70 / 5.30, 6.53 / 6.43, 7.30 / 7.50, 8.00 / 7.94; `eE` 4.54 / 4.11, 5.50 / 5.11, 6.37 / 6.24, 7.17 / 7.26, 7.90 / 7.71, 8.60 / 8.02. The model is 0.2 to 0.5 low in the first 10 updates (the forward speed at the release is under-estimated because the slip at the release is 3 to 4 degrees too large) and 0.6 low at 25 updates in `eE` (the model's cap is not reached; the game's speed passes 8.6, so the cap scale is above 1.1 (8.73 is the table's)), but the shape and the timing agree. Without a boost (`eF`, `eG`, `eB`) the speed after the release is within 0.05 to 0.3 of the game for the first 20 updates.

**Remaining discrepancies (ranked by what a player would see).** (1) The path in a chain of three drifts (`eB` heading RMSE 10.7). (2) The cap of the boost, probably higher than 1.115 x the limit. (3) The slip at the release, 3 to 4 degrees large, which lowers the first updates of the boost. (4) Wall and grass contact, not modelled. (5) Stage 2 and 3 untested. **Assumptions added:** none beyond 17.8; the evaluation is one kart, one course, one launch, 9 windows.

## Perception check of the drift model (item 17.10, 2026-11-27)

**Replay.** `cargo run -p kart-viewer -- --replay SCENARIOS.ndjson ID` (ids `eA-drift` to `eG-drift`, `eB-drift2`, `eB-drift3` in `experiments/mk8dx-4.0.0-drift-eval-scenarios.v1.ndjson`; `uA-drift` to `vH-drift` in the fit and held-out file): the model kart (red) is driven by the recorded key inputs from the recorded seed state, a blue ghost follows the recorded heading and position, the HUD shows the drift phase and charge and the model-minus-recording error in position and heading, `R` restarts. It builds, passes `clippy` and starts (checked: the window opens and the HUD loads); **I could not look at the rendered picture myself** (the window is a native one and not capturable through the X tools used here), so what follows is a judgement by numbers against the operator's tolerances, and the visual comparison is left to the operator.

**Tolerances agreed with the operator before looking** ("looser" option): stage and boost timing within 4 updates (67 ms), turn radius within 15%, heading within 8 degrees, position within 40 units during the drift (press to release). `tools/drift_perception.py` (results in `experiments/mk8dx-4.0.0-drift-perception.v1.json`; position error is the growth of the integrated-movement difference from the press).

| window | heading max (deg) | position (units) | radius game / model (error) | stage-1 timing (updates) | verdict |
|---|---|---|---|---|---|
| `eA` | 3.3 | **57** | 462 / 451 (-2.5%) | -2.6 | fail (position) |
| `eB` drift 1 | 4.6 | 26 | not steady | - | pass |
| `eB` drift 2 | 7.9 | 37 | not steady | - | pass |
| `eB` drift 3 | **10.0** | **66** | not steady | - | fail |
| `eC` | **9.9** | **79** | 272 / 311 (+14%) | -0.1 | fail (grass: left the plaza) |
| `eD` | 4.9 | 39 | **332 / 429 (+29%)** | +1.2 | fail (radius) |
| `eE` | **10.8** | 19 | **511 / 682 (+33%)** | +0.5 | fail (heading, radius) |
| `eF` | 6.1 | 33 | **807 / 642 (-21%)** | - (stage 1 not reached) | fail (radius) |
| `eG` | 5.5 | **70** | 460 / 421 (-8%) | - | fail (position) |

**Verdict: the model does not yet pass the tolerances in 7 of 9 windows**, but the failures are specific. By measure: the stage timing is inside 4 updates in all 5 windows where a stage was reached (largest error 2.6 updates, so the colour changes and the boost start fall at the right moment); the heading is within 8 degrees in 6 of 9 windows (three windows reach 9.9 to 10.8); the position is within 40 units in 5 of 9; the radius is within 15% in 3 of 6 windows that have a steady stretch, and the three misses are all mixed-stick drifts (the radius over the mixed stick segments is 29% and 33% too large in `eD` and `eE`, 21% too small in `eF`). The radius is `path speed / path rate` averaged over updates 40 to the release, so for mixed drifts it measures how well the model follows stick changes, not a steady state.

**What decides the next fix (what a player sees).** (1) **The response to stick changes inside a drift:** the model's path rate follows a first-order attractor (the drift's slip target), the game's differs after a change (the radii above); the steady states of 17.5 are right, the transitions are not, and `eD`, `eE` and `eF` all change stick. (2) **Position growth in drifts over 1.5 s** (57 to 79 units after 106 to 77 updates): a heading error of a few degrees integrates into tens of units; `eC` also left the plaza and ran on the grass, which the model does not know. (3) **Heading at 10 degrees** in `eB` drift 3 (the third of a chain) and `eE`. Not a problem: the timing of the sparks and the boost, the slip and speed after the entry, the charge counter (within 1 to 9 counts, 17.9). Not examined: the stage 2 and 3 colours and boosts, and any difference a player may see in the camera or the animation (the viewer's kart is a box).

**Limits.** 9 windows, one kart and course, the numeric judgement above only; no player was asked. Item 17.11 (grass, ramps, a boost with a Mushroom, coins, walls, other equipment) is not started.

## Drift stick response and release (items 23 and 24, 2026-11-27)

The operator played the replay of item 22 and found the error noticeable; items 23 and 24 were done first. Commits: `1f7dccb` (the stick response) and the one that holds this section (the release). Model `models/mk8dx-4.0.0-drift.v1.json` (same file, `path`, `yaw`, `release`, `boost` sections changed), code `crates/kart-dynamics/src/drift.rs` and the press rule in `lib.rs`, scenario file `experiments/mk8dx-4.0.0-drift-release-scenarios.v1.ndjson` (`mR0` to `mR4`, in sample), scores `experiments/mk8dx-4.0.0-drift-score.v2.json`, `-eval-score.v2.json`, `-release-score.v2.json`, `-perception.v2.json` (the v1 files are the earlier model).

**Experiments (offline, on recorded data only; no live session).** Per-update traces of path rate, yaw rate and slip of the fit windows `u*`, then closed-loop scoring.

**Change 1, the stick response inside a drift (item 23, one subsystem: the drift's yaw and path laws).**
(a) *Path law.* The old law, `path rate' = path rate + 0.48 (0.107 (slip - 46.8) - path rate)`, has one slip offset for all sticks; its steady slip was 49 against 45 at the outward stick and 59 against 50.7 inward (the measured steady slips are 45.2 / 46.0 / 47.85 / 48.4 / 50.5 for the stick -1 / -0.5 / 0 / 0.5 / 1, fit set). New law: `path rate' = path rate + 0.22 (yaw rate + 0.06 (slip - slip target(stick)) - path rate)`; at rest the path rate equals the yaw rate, so the steady slip is the table value by construction. Fit by grid on `u*` driven by the recorded yaw: slip RMSE **4.9 to 0.58 degrees** (fit), 5.0 to 0.64 (held out `v*`).
(b) *Yaw jump.* After a stick change the game's yaw rate jumps within two updates by about 0.65 degrees per unit of stick change (down or up) and then relaxes to the stick's target; the old law had only the relaxation (0.092 per update). New: `yaw' = yaw + 0.65 (x - x_prev) + 0.07 (target(x) - yaw)`. Yaw-rate RMSE 0.298 to 0.116 on `u*`, 0.112 on `v*`, and the accumulated heading error over a stretch 11.6 to 2.6 degrees (fit). **The jump was fitted on falling changes only (the fit set has no rising change); the rising changes in `eD` and `eE` came out at 0.145 as a prediction** (they were looked at while choosing the structure, see the status below). The entry table was cut from 25 to 20 updates because its last five entries held the fit set's own stick change.

**Change 2, the release (item 24, one subsystem: the release phase).**
(a) *Chassis swing.* After the release the yaw rate in the drift frame is the same in every window whatever the stick or the charge: -0.24, -0.38, -0.40, then falling slowly to -0.085 at 30 updates (median of the 5 fit windows `u*` with a neutral stick after the release; all other windows agree within 0.05). The old model kept the drift's yaw (up to +0.76) and so turned the wrong way for about 20 updates (about 14 degrees of heading in `eB`).
(b) *Persistence.* After the release the movement across the chassis axis decays by 0.973 per update (measured on `uB`: 0.978, 0.973, 0.973), against 0.745 on the ground; this is the old "path straightens with a time constant of about 25 updates" in the ground model's own form (`speed x forward + keep x (movement - along x forward)`). The forward speed follows the throttle law with no friction (the old -0.045 compensated the structure). The slip falls 0.8 to 0.93 degrees per update after an unboosted release and 1.2 to 1.4 after a boosted one; the frame law gives both, because the forward speed grows faster with the boost.
(c) *Boost ramp on the forward speed* (it was fitted on the path speed): 0.07 plus 0.01 per update up to 0.15 (mR1, one run, 29 updates; the cap and the duration of the table are still untested). RMSE of the forward speed on `mR1` after the release 0.246 to 0.118; the plateau is not identifiable in 29 updates.
(d) *A press during the release* (a chained drift) now starts a new hop; before it was ignored.

**Metrics (free runs, from 6 updates before the press to 45 updates after the release; before / after).**

| set | updates | heading RMSE | position x RMSE | position z RMSE | speed RMSE |
|---|---|---|---|---|---|
| fit `u*` (in sample, Left) | 1070 | 5.69 / 4.79 | 34.5 / 30.3 | 8.5 / 11.4 | 0.39 / 0.19 |
| held out `v*` (Right, looked at, not fitted) | 1064 | 5.98 / **2.47** | 36.1 / 12.3 | 12.3 / 6.9 | 0.37 / 0.14 |
| `e*` (looked at for the structure) | 1047 | 5.53 / **3.22** | 32.2 / 16.2 | 16.5 / 6.7 | 0.745 / 0.739 |

Against the tolerances of 17.10 (timing 4 updates, radius 15%, heading 8, position 40; press to release, `tools/drift_perception.py`): **8 of 9 windows pass (before: 2 of 9)**. Radius errors: +8.6% `eA`, +1.8% `eC`, -4.0% `eD`, -2.7% `eE`, +1.0% `eF`, +2.7% `eG` (before +29 / +33 / -21% in `eD`, `eE`, `eF`); position 7.7 to 24 (before 19 to 79); heading maximum 3.1 to 5.4 except the third `eB` drift (19.3). Timing unchanged. The speed RMSE of `e*` is `eC` on the grass (1.96).

**Regression.** The 20 outputs of `simulation-runner score` over the 11 non-drift scenario files (the 52 recorded stretches, held-out, boost, air, surface) are byte-identical to the outputs before the change (`cmp`). 30 `kart-dynamics` tests (3 new: the yaw jump on a stick change, the slow straightening after a release, a press during the release starts a hop), the other workspace tests, `cargo fmt`, `clippy` and the Python tests pass.

**Remaining discrepancies.** (1) `eB` drift 3 (heading 19): its window is seeded in the middle of the previous release, where the model's seed frames run the ground law (persistence 0.745) while the game still has 0.973; it is a window artifact, and the same stretch run continuously from drift 1 (`eB-drift`, 93 updates, now with the press during the release) has heading RMSE 15.6 to **3.7**. A scenario seeded after a release would need the release state in the seed. (2) `uB` keeps a heading error of 10 degrees (**corrected below: this was not a recording error but a gap in the model, fixed in the next section**). (3) The hop still holds the path (the game rotates it by about 4 degrees), and the entry table is a mean over two entry speeds (items 24 and 28). (4) The release yaw template is used only with a neutral stick; with the stick deflected after a release the ground step stands (unvalidated, plan `fH`). (5) Boost: stage 1 ramp from one run, stages 2 and 3, cap and duration untested (item 26, 27). (6) The yaw jump in the rising direction was predicted, not fitted, and was looked at.

**Assumptions introduced.** The jump per unit of stick is the same for rising and falling changes and for all stick sizes (0.65); the steady slip target is a piecewise-linear function of the stick between the five measured values; the release yaw template is independent of the speed, the stick and the charge (5 windows, one entry speed mostly); the persistence 0.973 is constant (the same in boosted and unboosted releases: not tested separately); the forward speed has no release friction.

**Status of the data.** Fitted on: `u*` (path, yaw jump, yaw approach, template, persistence) and `mR1` (boost ramp). `v*` and `e*` were used as checks and for choosing the structures (the yaw jump was seen in `eE`, the release template in the `eB` trace), so **all of `u*`, `v*`, `e*`, `mR*` are now training data**. The evaluation of this model needs a new session: plans `fA` to `fH` (`tools/plans/make_drift_eval2_plans.py`, `drift-eval-v2.json`) are frozen and committed with this section before any recording.

## Fresh evaluation of the stick-response and release model (live session `drift-v5`, 2026-11-27)

**Session.** `captures/suyu-discovery-fw225-drift-v5/` (Git ignores it): a fresh launch of the same build and setup (MK8DX 4.0.0, Stadium 150cc Time Trial, Mario, standard equipment, zero coins; the profile read x = 185.6, z = 60 and speed 0 at the grid before every run, and a throttle tap moved the kart, so keys were reaching the game). Plans `fA` to `fH` of `tools/plans/drift-eval-v2.json` (frozen in `55da7c1` with the model before any recording), one run per restart, each with `steering_capture`, `guest_capture` and `block_capture` (the charge block at `0x216372CE00`, not analysed here). **The model scored below is the one of `55da7c1`; all 9 windows are fresh for it.** Scenarios: `experiments/mk8dx-4.0.0-drift-eval2-scenarios.v1.ndjson` (and `-nodrift`), exported like 17.9 (seed 6 updates before the press, inputs from the key log at 22.5 ms, cut at the first wall event).

**Result (frozen model, 9 windows, 1,075 updates).**

| | drift model | no drift | persistence |
|---|---|---|---|
| heading RMSE (degrees) | 8.23 | 30.2 | 46.2 |
| speed RMSE | 0.37 | 1.13 | 0.96 |
| position x / z RMSE | 42.5 / 22.3 | 66.8 / 42.6 | 57.7 / 51.6 |

Against the tolerances (`tools/drift_perception.py`, `experiments/mk8dx-4.0.0-drift-eval2-perception.v1.json` is this verdict): **5 of 9 pass** (`fD`, `fE`, `fF`, `fG`, `fH`: heading max 2.9 to 5.0, position 10 to 21, radius -8 to +8%). The four failures have three different causes, found by looking at the per-update traces and by moving inputs in scratch copies (nothing in the reference data was changed):

| window | frozen model | cause | check |
|---|---|---|---|
| `fA` (half out, then in) | heading max 24.7, position 95 | **late stick**: the game's yaw starts 4 updates after the key log's stick (the other windows: 0 to 1) | the stick delayed by 4 updates gives heading RMSE 19.1 to 4.8 (5 updates: 3.7) |
| `fC` (out, then half in) | heading max 9.7, position 63 | **late stick change**: the game's yaw did not react until about 7 updates after the change in the key log | the change delayed by 5 or 6 updates gives 6.2 to 3.2 |
| `fG` drift 2 | position 73 | **seed artifact**: the window is seeded in the middle of the previous release (the model's 6 seed updates run the ground persistence 0.745 while the game has 0.973); the same stretch run continuously from drift 1 (`fG-drift`, with the press during the release) passes (heading max 3.9) | not a drift error; ignore the window |
| `fB` (neutral, then half out) | heading max 13.8, radius -21% | **model gap**: its stick change reached the game 19 updates after the press, inside the 20-update entry table, where the jump of item 23 was not applied (the fit data had the change at 21 to 22 updates) | the change delayed by 2 updates (past the table) gives 10.8 to 4.0 |

So the frozen model passes every window that has no input-timing fault or seed artifact except one, and that one is a real structural gap. Late key events are a known limit of keyboard captures (item 21c; here 2 of the 9 windows, 4 and 5 to 7 updates, 67 to 117 ms); the model is not wrong for them, but a player on a keyboard with such a delay would see the same.

**Fix (one change, the drift's yaw law; `crates/kart-dynamics/src/drift.rs`).** Inside the entry table the stick change now adds the jump (0.65 per unit) and the relaxation as a deviation from the table's all-in baseline (`yaw_dev`), and the free law starts from the sum. No parameter changed. Results (**`fB` is now in sample; so is `uB`**): `fB` heading max 13.8 to 3.8, position 51 to 7.6, **pass**; `fA` 24.7 to 10.7 (late stick; still fails); `fC` unchanged; the fit set `u*` heading RMSE 4.79 to 3.22 and position x 30.3 to 20.1 (`uB`, whose stick change was also at update 19 of the table: **the "late key" I gave for `uB` in the previous section was wrong, it was this gap**); the held-out `v*` and `e*` outputs and the 20 non-drift outputs are byte-identical; 31 tests, clippy and the Python tests pass. After the fix the f windows give 6 of 9 within the tolerances in sample (`fA` and `fC` late keys, `fG` drift 2 a seed artifact). Scores: `experiments/mk8dx-4.0.0-drift-eval2-score.v1.json` (frozen), `-eval2-score.v2.json`, `-drift-score.v3.json`, `-eval2-perception.v2.json`.

**Not covered (unchanged).** Stage 2 and 3, the boost cap and duration, the hop's path rotation, and the viewer's picture. The post-release steering of `fH` passed (heading max 4.7, position 10.8) with the ground step standing; the model lacks a release yaw template for a deflected stick but the case works. A press 0.15 s after a release (`fG`) works.

**Status of the data.** `f*` are in sample after the fix. The fresh evaluation of the model as of this commit needs another session; the windows with late keys cannot be used as pass/fail evidence for the model, so a future plan should log the game's own view of the input where it can (the yaw start) and repeat `fA` and `fC`.

## Contact events and the Stadium collision mesh (items 37 and 38, 2026-11-29)

**Census (item 37, offline, no model change).** `tools/wall_events.py` lists every candidate contact event of the 221 per-update and page-read captures (rules of `tools/heldout_scenarios.py` without the off-axis rule: a one-update speed drop above 0.25 or a movement jump above 0.8, merged within 15 updates) in `experiments/mk8dx-4.0.0-wall-events.v1.json`: update, time, position, speed and movement before, heading, keys held (at the input-path delay), charge counter where a block exists, missing reads nearby, and a class from fixed rules (landing, hop_landing, wall, lowspeed, transient, surface, unknown; the rules are in the tool header). The split is frozen in the file: dev = `steering-v1`, `brake-v1`, `surface-v1`, `heldout-v1`, `drift-v1` to `drift-v3`; held-out = `taps-v1`, `late-v1`, `boost-v1`, `fresh-v1`, `paired-v2`, `drift-v4`, `drift-v5`. The responses of held-out events (speed and movement after) are written as `null` with `sealed: true`; `--unseal-held-out` writes them and is for item 44 only. Counts (events): dev 130 (79 wall, 22 transient, 14 hop_landing, 4 landing, 7 surface, 4 lowspeed), held-out 93 (42 wall, 16 hop_landing, 6 landing), unsplit 246 (mostly Excitebike landings). Skipped: `a6` (highlight replay), three captures under 20 updates and the two `race-search-v1` traces (no matching pages).

Two rules were revised after a first look at the class labels of the dev set (not at responses): a landing needs a flight before it (`geval` 1663 was first called a landing and is a barrier contact with a vertical kick), and a turn is not measured when both horizontal movements are below 0.3 (a chain of false "walls" every 16 updates in `e2`, a slide). The census is a tool output, so the classes are a hypothesis: `a3` 1338 (class landing, x = -39.7) may be a wall contact after a hop. `obstacle` (plaza pipes) is not separated and is classed `wall`; item 38 geometry now allows the split. Not done: the screenshot and video check of the classes.

**Geometry (item 38 a, observation and hypothesis).** The Stadium folder is `Course/Gu_FirstCircuit` (checked: the kart stands 1.78 above the floor of the mesh on ground updates, median of 163 samples, 10th to 90th percentile 1.78 to 1.79). Extracted with `nstool` to `decomp/course/` (ignored), file `course_kcl.szs` (Yaz0, 6.58 MB decompressed). The layout was read from the bytes and is a hypothesis supported by checks: a 12-section container, each section a Wii-style prism model (positions, unit normals, 20-byte prisms). Every one of the 39,854 prisms rebuilt by the Wii rule has a triangle normal parallel to its stored face normal, and normals are unit length in all sections, which a wrong layout would not give. The format is described in the header of `tools/course_geometry.py`. The triangles are game data and are not committed; `courses/mk8dx-4.0.0-mario-kart-stadium.v1.json` has the source, checksum, format checks and validation only.

**Validation against our contacts (25 of 28 dev wall events).** The nearest steep triangle (normal y below 0.5) is 8.2 units from the kart position at the median (10th to 90th percentile 5.7 to 9.6), in forward and reverse hits on both straights. That is a first value of the contact distance (contact shape plus the position reference offset, not separated). Three events have no wall within 20 units: `e1` 405 and 559 (reverse at x = -46.1 and -113.4, nearest steep triangles 46 and 73 away) and `h3` 782 (99 away). Those contacts are not explained by this mesh, so they may involve another layer (the barrier at the grass edge, an invisible wall) or the query uses data outside these sections. Not yet done: (b) the game's own query records at a wall (live, item 41), the meaning of the attribute values (81, 48, 17, 2132 are common), the octree, and (c) wall lines fitted from contacts (the mesh now replaces that for matched events).

**Exporters use the classes (item 37, 2026-11-29).** `heldout_scenarios.py` (free runs, windows, taps, `--split-at-events`) and `drift_scenarios.py` now end a scenario at the first candidate whose class is in `wall_events.CUT_CLASSES` (wall, lowspeed, surface, unknown, landing) instead of at the first speed drop above 0.25 or movement jump above 0.8. A hop landing (a flight with `h` pressed within 2.5 s) and a transient (drift charge, release or Mushroom) no longer end a scenario, because the model has those laws. Every candidate is classified, not only the first of a merged burst. The candidates still use the `steering_law.updates` speed, so only the classes change the cut. `--cut-rule legacy` restores the old rule. Experiments: the legacy rule reproduces the original exporters byte for byte (held-out free and windows, `--split-at-events --surface-labels`, `--taps`, drift fit and held-out), and the classes rule was compared with it on the same commands. A first version that let every landing pass extended `h2-free` from 520 to 658 updates and its heading RMSE rose to 14 degrees (maximum 52), because the flight at update 521 is not a drift hop and the model has no terrain to leave the ground from; landings without a hop therefore cut. Result: the held-out file is unchanged (23 scenarios, same lengths), the split file and the taps file are unchanged, the drift held-out set (`v*`) is unchanged, and one fit-set window changes: `uF-drift` grows from 99 to 131 updates (heading RMSE 2.08 to 2.26 degrees, position x 10.7 to 15.9, z 3.4 to 3.6, over more updates). The 52-stretch file is not touched (`model_scenarios.py` and `steering_fit.py` keep their own cut). Assumptions added: a hop explains a landing only if `h` was pressed within 2.5 s; the key log is complete. The committed scenario files were not regenerated, so a fresh export of the drift fit set differs from `experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson` in `uF-drift`. Tests: 71 Python and the Rust workspace tests pass.

**Geometry, offline completion of item 38 (2026-11-29).** Contacts split by direction (dev wall events outside the drift runs, 25 matched within 20 units): reverse hits (14) sit 8.18 units from the nearest steep triangle (10th to 90th percentile 8.11 to 8.35), forward hits (11) 6.31 (5.43 to 10.45). The reverse value is tight, which suggests a contact shape with a fixed extent behind the position reference; the forward values are wider because they include tilted walls (normal y about 0.3) and glancing hits, so a forward distance needs the approach angle from item 40 and is not a constant yet. The matched wall triangles carry the attributes 2132 (17 events), 81 (7) and 114 (1). The drift runs (`drift-v1` to `drift-v3`, plaza) give 46 of 51 wall events within 20 units, median 8.51, attributes 2132 (41), 81, 84 and 114 (a few each). The five without a wall (`dE` 1262, `sN` 1207, `cL1` 1267, 1328, 1435) are 30 to 114 units from any wall triangle and may be the plaza pipes or other objects, which are not in this file. `course_bglpbd.szs` is not collision (an `AAMP` parameter file). The three straight-road contacts with no wall (`e1` 405 and 559, `h3` 782) are on the floor of the mesh (attribute 32, 6 and 134 under the kart, no change before the hit) and the nearest wall triangle is 46 to 99 units away, so the kart stopped at a place the mesh has no wall for: either an object or invisible barrier outside this file, or a contact rule on the surface attribute. This is not resolved offline. Item 38 b (the game's own query records at a wall) is the live session of item 41 and has not been run; the operator will be present for it. Not done in 38: the octree, the meaning of the attribute values, the plaza objects, and other courses.

## Live session `wall-v1`: the kart object at wall hits (item 38 b and the start of item 41, 2026-11-29)

**Setup.** Suyu `2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.2` with the GDB stub, `main` build `2C336A9BCF79C3040CE506CDD391B57800000000000000000000000000000000` at base `0x80004000`, Mario Kart Stadium, 150cc Time Trial, Mario, standard equipment, with the operator present (the remote-access prompt was accepted after the first navigation was dropped). Captures are in `captures/suyu-discovery-fw225-wall-v1/` (ignored): `wall.log` (GDB), `w1`, `w2`, `w3` (per-update telemetry, `*.steer.ndjson`), the GDB scripts are versioned in `tools/gdb/wall-v1.gdb` and `wall-v1-records.gdb`, and the plans in `tools/plans/wall-live-v1.json`. Read-only: watchpoints and reads only, no writes to guest memory. The run was stopped with the `stop` command (exit code -6, the normal shutdown abort).

**Observations.**
- The kart physics object of this launch is at `0x216372CE68` (movement block `0x216372D3BC` minus `0x554`, as in the Excitebike session). Its position at +44 is (185.6, **1000.0**, 60.0) at rest, the orientation block position is (185.6, **1001.78**, 60.0). So the position we have been using is 1.78 above the physics position, and the physics y equals the mesh floor (item 38 a measured 1.78 above the floor). Direction `d` at +764, gravity at +144 (0, -0.15, 0) and the collision manager pointer at +320 read as in the earlier map.
- The game runs the same under the watchpoints: the `e1` plan reproduced the earlier contacts at (-46.1, 889.6) and (-113.4, 1166.8), the `e2` plan the one at (438.8, 965.2), with the same speeds.
- **The game's query records agree with the mesh (hypothesis supported).** In the query loop (module offset `0x18a444`) the u16 at record+216 equals the mesh attribute of the nearest floor triangle in 400 of 400 sampled records (codes 32, 0 and 10 seen), and the direction of the vector at +52..+60 equals the mesh face normal (dot at least 0.99999); its length is 0.15 to about 1.9 (the floor correction). `tools/wall_records_check.py` reproduces this and writes it into the course file. This confirms the layout of `tools/course_geometry.py` (positions, normals, prisms, triangle rule) and that the attribute is the game's surface code.
- **No record in any query during the hits is a wall.** Of 8,342 logged records (run `w3` after restart, plus idle), none has a wall-like vector (|normal y| below 0.5); the query result flag word (`x0`, base `0x20009`) gains bits at contacts (`0x2020009`, `0x2020809`, `0x8022009`, `0x20028009`) but these appear with floor records only. So the wall response is not driven by a steep triangle returned by this query; another query or code path decides it. This is an observation, the mechanism is not found.
- **Where the speed is cut.** The reported PC is the instruction after the store, and runtime PCs are given as logged (module offset = PC minus `0x80004000`). In `w3` the wall hit of `e2` writes it once at the hit (-3.946 to -1.832, ratio 0.464 in one update, with the position jumping forward by 3.8) from the store before PC `0x8018cbe4`, then again each update of the slide (68 writes); the direction `d` rotates by about 1 degree over the next updates through its usual writers (`0x8018883c`, `0x80188894`). In `w1` the `e1` contact at x = -46 (no wall in the mesh) is cut by a different store (PC `0x8018c094`: -3.929 to -0.777 in one update, the direction unchanged), and the later contacts of `w1` use both. Ordinary writers: `0x80190e00` and `0x80190fbc` (throttle and coast), `0x80189148` and `0x801891a8` (reverse run-up), `0x80190dfc` (sign flip through zero). Meanings are hypotheses.
- The `e1` contact therefore stays unexplained by geometry (no wall within 45 units) and has its own speed writer; it may be another object or a rule keyed on the surface. It was not tested which.

**Limits.** Three runs, one start position and heading, reverse hits only; no forward, glancing or throttle-held hits, no drift hit, no wall query found. The 4 hardware watchpoints plus a hardware breakpoint exceed the stub's limit (the game stays stopped: use at most 4 watchpoints and the access-watch trick for code addresses). Stopping the watchpoints slows the game, so key timing in host time does not match a normal run; these captures are training data only.

## Live session `wall-v2`: forward and glancing wall hits (item 41, 2026-11-29)

**Setup.** As in `wall-v1` (same build, base, addresses, kart object `0x216372CE68`; the remote-access approval carried over to the new process, the first navigation worked). Script `tools/gdb/wall-v2.gdb`: watchpoints on the speed (+892, with the frame-pointer chain printed for any writer other than the four regular ones), the direction x (+764), the record loop (access watch on +208) and the query count. Plans `tools/plans/wall-live-v2.json` (`f1` tap 0.3 s, `f3` 0.55 s, `f4` 1.0 s; `f2` was planned and not run), full throttle after a 1 s start, the Left key tapped, then straight on into the left wall of the straight. Captures `captures/suyu-discovery-fw225-wall-v2/` (ignored). Analysis: `tools/wall_response.py` (movement split along the mesh wall normal and the wall). Training data only (watchpoints, one restart per run, one hit per run analysed).

**Observations (one forward hit each, the first contact of the run).**

| run | tap | approach angle from the wall normal | speed before | speed 2 updates later | normal part before to 2 updates later | tangent part before to 2 updates later |
| --- | --- | --- | --- | --- | --- | --- |
| `f1` | 0.3 s (22 degrees of turn) | 73.5 | 6.52 | 4.70 | 1.86 to -0.77 | -6.25 to -5.09 |
| `f3` | 0.55 s (34 degrees) | 61.1 | 5.93 | 1.33 | 2.86 to -1.91 | -5.19 to -2.47 |
| `f4` | 1.0 s (56 degrees) | 38.9 | 5.46 | -1.11 (rebound) | 4.25 to -1.98 | -3.43 to -0.70 |

The wall normals come from the mesh (x component 0.996 to 0.998, y 0), the kart position at the update before the event was 10.7 to 14.3 from the wall (the event is seen one or two updates after the first touch). The wall speed factor of the first contact write (the speed after the store over the speed before it) is 0.76, 0.47 and 0.20; the normal part reverses to 0.4 to 0.7 of its incoming value; the tangential part keeps 0.82, 0.48 and 0.20 of its value. A steeper hit loses more tangential speed. After the first write the speed is written again every update of the slide (74, 35 and 122 writes), ratios 0.84 to 0.99 for a shallow slide, down to 0.2 to 0.7 when pushing into the wall.

**Where the response is written (observation).** Every wall hit of both sessions, forward, reverse, glancing and head-on, cuts the speed at one store: PC `0x8018cbe4` after the store at `0x8018cbe0` (module offset `0x188be0`), called with return address `0x8018cbac`, then `0x8018d9a4`, then `0x80187158` (frame-pointer chain), with `x19` = the kart object. A different store (`0x80189194`, caller `0x80187044`) appears after a rebound, when the speed has gone negative. The `e1` contact of `wall-v1` was cut by `0x8018c094`, so that contact has another path.

**Reading of the code at the store (hypothesis only, from the lifted disassembly; no code is kept).** The store is `speed = speed x clamp(a + b x g, 0, 1)` where `g` comes from a square root of `1 - x^2` (a sine of an angle), preceded by a helper call on the object at +248 whose result decides whether the scaling is applied. The constants read from the guest read-only data (read-only bridge read at `0x80ed9000` plus 2312, 3948, 2696 and 2400): 0.3 (a), 0.69 (b), 0.9 and 0.7 (used in another branch). **Test against the data: rejected for this angle.** With `g` = sine of the angle between the direction `d` and the mesh wall normal the factor would be 0.96, 0.90 and 0.73 for the first contact writes; the game gave 0.76, 0.47 and 0.20. The factors are close to one minus the cosine of the approach angle (0.72, 0.52, 0.22), within 0.05, so the closed form is open: the angle, the `x` of the square root and the branch (the 0.9 and 0.7 constants) are not identified.

**Not done.** The shallow hit (`f2`), a throttle released at the contact, a left wall only (no right wall, no mirror check), the direction update at contact (`d` rotates about 1 degree per update for a few updates in the reverse hit), the position correction, and the meaning of the helper call. The speed written at the store is the forward speed scalar; the movement vector and its direction follow from other writers not traced here. This session scored no model.

## Live session `wall-v3`: a shallow hit, and the throttle released around the contact (item 41, 2026-11-29)

**Setup.** As in `wall-v2` (same build, base and addresses; the approval carried over; `tools/gdb/wall-v2.gdb` with the log path of the session). Plans in `tools/plans/wall-live-v2.json`: `f2` (a 0.15 s Left tap, a shallow approach), `r1` and `r3` (the 0.3 s tap of `f1`, then the throttle released 1.8 s and 1.95 s into the straight run; measured release against the contact event: `r1` about 0.13 s (8 updates) before it, `r3` about 0.11 s (8 updates) after it). `r2` was written and not run. One hit analysed per run, one restart per run; watchpoints active, so training data only. Analysis: `tools/wall_response.py`, `tools/wall_contact_factor.py`, which writes `experiments/mk8dx-4.0.0-wall-contact-factors.v1.json` (derived numbers only).

**Observations (first write of the wall store at the contact; factor = speed after the store over the speed written just before it).**

| run | direction | throttle | wall normal y | `|d . n|` | factor |
| --- | --- | --- | --- | --- | --- |
| `f1` | forward | held | 0.00 | 0.285 | 0.760 |
| `f3` | forward | held | 0.00 | 0.483 | 0.465 |
| `f4` | forward | held | 0.00 | 0.781 | 0.200 |
| `f2` | forward | held, on grass at speed 3.9 | 0.26 | 0.192 | 0.742 |
| `r1` | forward | released 8 updates before | 0.29 | 0.354 | 0.634 |
| `r3` | forward | released 8 updates after | 0.29 | 0.368 | 0.667 |
| `e2` (`wall-v1` `w2`) | reverse, brake held | | 0.00 | 0.970 | 0.464 |
| `e2` (`wall-v1` `w3`) | reverse, brake held | | 0.00 | 0.967 | 0.466 |

- **Shallow hit (`f2`).** The kart reached the wall at an approach angle of 79 degrees from the normal after sliding onto the grass (the speed had already fallen to the grass limit 3.87 through the ordinary writers; no wall store ran before z = -1155), so it is a shallow hit at grass speed, not at full speed. The first write gave 0.742, the telemetry one update later 3.88 to 2.64 and the normal movement part 0.75 to -0.81. The store then ran on every update of the slide (116 writes) while the heading turned away by about 1 degree per update.
- **Throttle released around the contact (`r1`, `r3`).** The first-write factor (0.634 and 0.667 at `|d . n|` of 0.35 and 0.37) lies on the same curve as the throttle-held hits (0.465 at 0.48, 0.760 at 0.29), so the factor does not depend on the throttle state in these two runs. What differs is the persistence: both runs wrote the wall store once, then the kart turned away from the wall (the direction rotates about 1 degree per update) and the speed decays by the coast writer (about 2 percent per update), where the throttle-held `f1`, `f2` and `f4` kept it pushing along the wall for 74, 116 and 122 writes. `r3` held the throttle for 8 updates after the contact and also stopped after one write, so the throttle alone does not explain the difference (the approach angle is 69 degrees against 73 to 79 degrees for the long slides, and the wall of `r1` and `r3` is the tilted one); not separated.
- **Factor against angle (hypothesis, fit on six forward hits).** `factor = 0.995 - 1.016 x |d . n|`, rms residual 0.041; `0.99 - |d . n|` has the same rms (0.041); the movement direction gives the same result as the kart direction. The intercept equals the largest value the code's clamp can give (0.3 + 0.69 = 0.99). The sine form of the earlier reading of the code (0.3 + 0.69 sin) stays rejected. **The relation fails outside the fitted range:** the two head-on reverse hits at `|d . n|` 0.97 give 0.464 and 0.466 where the fit predicts 0.02. Not resolved: the game may use another normal there (the mesh triangle nearest to the kart is the one used; two walls meet near the hit), another branch of the code (the 0.9 and 0.7 constants), or a lower limit that only applies to a reverse hit or a head-on hit. The residual scatter of 0.04 is not explained either (the key log and the first-touch position are not exact).

**Not done.** `r2` (an earlier release), a right wall and a mirror check, forward hits above `|d . n|` 0.8 (head-on forward) which would tell whether the factor flattens, the direction and position updates at contact, the helper call that decides whether the store runs, and the `e1` path. Items 39 and 40 (the offline analysis) can now use the table file.

## Static reading of the wall response code and the dev wall events (items 39 and 40, 2026-11-29)

No model changed. **Item 39 is a reading of the disassembly (hypotheses only); item 40 tests it on dev events.** Build: `main` build ID `2C336A9BCF79C3040CE506CDD391B57800000000000000000000000000000000`, runtime base `0x80004000`, module offset = runtime address minus `0x80004000`; addresses below are runtime addresses. Constants are read from the image at `0x80ed9000` plus the offset given (`decomp/main.img`, the same bytes the guest read in `wall-v2`). No code is kept in the repository.

### Item 39: what the code at the wall store does

**Where the store lives.** The speed store of every wall hit (`0x8018cbe0`) is inside one function that starts at `0x8018c87c` (a per-contact handler; kart object in `x19`, a contact record on the caller's stack in `x20`). The caller (`0x8018d9a0`, return `0x8018d9a4`) fills the record by a call to `0x8035b6f0`, copies the record normal to kart `+404..412` (`0x8018d6b8` to `0x8018d6c8`) and sets a byte at kart `+516` (`0x8018d6b0`, cleared at `0x8018d988`). In the handler the record holds a point at `+64..72` and a unit normal at `+76..84`. The vector `v` it uses is kart `+1352..1360`, written at `0x80189a6c` as the difference of two positions (the displacement of this update, in units per update). A second small handler at `0x8018c1c8`/`0x8018c84c` shares the cooldown field (below).

**(a) Floor against wall.** No normal threshold and no use of the `+216` surface code. The handler takes `n . u`, `u` the vector at kart `+32..40` (read as the kart up axis; not verified). If `n . u > 0` the contact is floor-like: the approach part is `v . n - n . u`-style (kart `+1396 > 0`) or `0.7 v . n`, and the term `c = -0.5 n . u` enters below. Otherwise (a vertical wall gives `n . u` of about 0) the plain `v . n` is used and `c = -0`. A wall is therefore the case where the query result has no upward lean; the query-record layout of `wall-v1` (+52 vector, +216 code) is not the structure read here, and how the two relate is open.

**(b) Writes.**
- **Speed `s` (`+892`), once per contact record and update, no cooldown in front of it.** `s <- s x clamp(a + b g, 0, 1)` with `x = clamp(c - v^ . n, 0, 1)` (`v^` the unit `v`). Two branches, chosen by the byte at kart `+520` (the contact byte set at `0x8018f784` from `+513`, kept until 5 updates (counter `+620`) without contact):
  - `+520 != 0`: `g = clamp(1 - x, 0, 1)`, `a = 0`, `b = 0.9` (`+2696`). Factor `0.9 (1 - x)`. For `x` clamped to 0 (moving away) the factor is 0.9 every update while the record is present.
  - `+520 == 0`: `g = sqrt(1 - x^2)`, `a = 0.3` (`+2312`), `b = 0.69` (`+3948`). Factor `0.3 + 0.69 sqrt(1 - x^2)`; 0.99 at `x = 0`, 0.3 at `x = 1`.
  - The store is skipped when `kart+1420 == 0 && kart+580 == 0x17 && kart+520 == 0`, or when the helper `0x80178ec8([kart+248], -1)` is true (a byte test on the object at `+248` and a compare of a field at `+36` of a table entry with -1; meaning unknown).
  - This repeats while the contact record exists, which explains the long runs of writes of `wall-v2` (74 to 122) and why a kart that turns away stops after one.
- **Position push-out** (call to `0x8018c3b4` at `0x8018ccf4`, when the helper is false): the amount is `clamp(-s10 x m, 0.2, 2 or 3)` along `n`, with `s10` the approach part, `m` 1.0 (floor-like) or 1.5, times 0.5 when the gate `w23` below is false; the hi bound is 3.0 when `kart+1420 != 0`. It adds to min/max accumulators at kart `+848..868`. The 0.2 is the constant at `+2328`.
- **Rebound impulse** (`0x8018cd14` to `0x8018ced8`): only if the gate `w23` is true, `v . n < -0.5` (unnormalised, units per update) and the cooldown `kart+988 <= 0`. It writes into the object at `[[kart+248]+56]` the vector `n` expressed in kart axes (vertical part 0) times `0.3 clamp(|v . n|, 2, 6)` at `+328..336`, the pair `(0, 18.0)` at `+340/+344` and 0 at `+348` (meaning unknown, perhaps an 18-update duration), then sets `kart+988 = 1.0`. The gate: `(([obj+460] & 0x800080) == 0 or kart+628 < 1.0)` and `x_unclamped < thr`, `thr` = 0.7 when `kart+512` or `kart+520` is set, else the value at `kart+1440`; cleared when `kart+1420 != 0` and an `obj+484` / `[[kart+280]+16]` test holds, or when the helper is true.
- **Cooldown.** `kart+988` is decremented by 0.03 per update (constant at `+3104`, code at `0x8018f990`) to 0: 34 updates.
- **Direction `d` (`+764`), remainder `o` (`+88`) and yaw: this handler writes none of them.** The caller writes `o = -n x 0.7` (or 1.0, or the opposite sign) in the floor branch at `0x8018d808`; whether a wall record reaches that branch is not known. The yaw and direction writers listed in `wall-v1` (`0x8018883c`, `0x80188894`) are separate code.
- No reflection formula, restitution constant or minimum bounce speed was found beyond the impulse above.

**(c) The 0.70, 0.98 and 0.995 values.** They are not selected by state in one place. 0.7 (`+2400`) is a general constant (the gate threshold, the factor on the approach part and the `o` scale above). 0.995 (`+3804`) is stored at kart `+960` as `min(kart+956 + (+3832), 1)` or 0.995 when the helper is true (`0x8018c624`, `0x8018f150`): a recovery strength, not a speed damping in this reading. 0.98 (`+2844`) multiplies a float at `[x21]` at `0x80188dd0` when it exceeds a limit (an over-limit decay of a value that is not identified). The earlier note that the final correction (`0x8d7630`) selects 0.995, 0.70 and 0.98 is not supported: that code is a sine/cosine table lookup.

**(d) Drift charge.** The charge float (block offset 1776 of the `drift-v3` block) is kart `+1672` (kart `0x216372CE68`, block `0x216372CE00`). No load or store with that offset exists in the kart-object code (`0x80180000` to `0x80195000`), and the handler above does not touch it, so the static reading finds no reset at a hit. Open (the reset the log of item 29 showed at walls comes from another code path or another base register).

**Hypotheses and their predicted observables** (tested in item 40 or left to 41 and 42):
- **H1** the first write factor is `0.9 (1 - x)` with the contact byte set and `0.3 + 0.69 sqrt(1 - x^2)` with it clear, `x = -v^ . n`. Predicts the six forward `wall-v2/v3` hits (grounded form) and the two reverse hits (`x` 0.97 gives 0.467 and 0.477 against 0.464 and 0.466 measured). Observable for 42: the byte at kart `+520` read at the hit (set on forward hits, clear on reverse hits).
- **H2** a rebound impulse `0.3 clamp(|v . n|, 2, 6)` only when `x < 0.7`; the push-out is a lower-bounded 0.2.
- **H3** no impulse within 34 updates of the previous one.
- **H4** at a contact, kart `+404..412` (the contact normal) and the byte `+516` change (block offsets 508..516 and 620).
- **H5** every update in contact multiplies the speed again by `0.9 (1 - x)`; a throttle held against the wall keeps the contact alive.

**Limits.** The reading follows a linear disassembly without symbols. The meaning of the byte `+520` for a reverse hit (it must be clear there under H1), of the helper, of `+1420`, `+580` and `+512`, and of the object at `+248` is not established. The `e1` path (`0x8018c094`) was not read.

### Item 40: the dev wall events

**Method.** `tools/wall_analysis.py` (test `tests/test_wall_analysis.py`), output `experiments/mk8dx-4.0.0-wall-dev-analysis.v1.json`. Events: dev split, class `wall` (79); 71 match a steep triangle of the Stadium mesh within 20 units, 8 do not (`e1` 405 and 559, `h3` 782, `dE` 1262, `sN` 1207, `cL1` three: the contacts already listed in item 38; they stay out). Forward 50 (39 in plaza drift runs), reverse 21. Held-out events were not read. `x` uses the movement of the update before the drop (the code's `v` is the position displacement of the contact update). The 8 GDB first writes of `wall-v1` to `wall-v3` (exact factors) are scored beside the dev events. **In-sample status:** those 8 hits chose the branch assignment of H1 (forward grounded, reverse sine), so they cannot test it; the constants themselves come from the binary, nothing is fitted. The dev events were looked at for contact distance and class (items 37, 38) but not for responses. The block scan uses `drift-v3`, 16 wall events.

**Response measures (medians, dev events with a measurable drop).**

| group | speed ratio at the first visible drop | normal restitution at +3 updates | tangent ratio at +3 | heading change over 6 updates (abs) | updates until the movement leaves the wall | slide persistence below speed 2 |
| --- | --- | --- | --- | --- | --- | --- |
| forward | 0.456 | 0.305 | 0.632 | 2.2 degrees | 2 | 1.00 |
| reverse | 0.548 | 0.236 | 0.515 | 6.2 degrees | 2 | 0.972 |

The restitution and tangent ratio are from updates 1 to 3 after the event, so they mix the first write, the push-out and later writes; the forward slide persistence of 1.0 is the plaza drift runs (kart pushed by the throttle). The reverse slide value 0.972 agrees with the 0.97 to 0.99 of `a8`. The yaw kick is a median of absolute changes; its sign relative to the wall is not separated here (`eval2` and `l3` are held out).

**H1 on dev telemetry: not decidable.** The telemetry speed after an event is the product of every write before the read (several records and updates), not the first write: `brake-v1` `e2` 429 loses 95 percent in one update where the same hit under watchpoints (`wall-v1` `w2`) lost 54 percent. Scoring the ratio directly gives rms 0.37 (grounded form), 0.44 (sine form) and 0.38 (`0.99 - x`) on 48 forward events, 0.30, 0.37 and 0.32 on 9 reverse ones; no form is better than the others in a way that means anything. Solving `pred^n = ratio` for the number of writes `n`: grounded median 0.81 (0.95 without drift runs), sine 2.95 (2.17); the share within 0.25 of an integer is 0.54/0.56 and 0.50/0.50 against 0.50 by chance. So the data neither support nor reject H1. On the 8 exact GDB first writes: grounded form (forward) rms 0.064 and bias -0.05, `0.99 - x` (fitted) 0.041; sine form on the two reverse hits error 0.003 and 0.011, where the fitted form misses by 0.44. The grounded form has no fitted parameter but also does not beat the fit on the forward hits; the first forward hit (`f1`, x 0.285, factor 0.76 against 0.64) is the largest miss.

**H2 (impulse gate and size).** Rebound = largest movement away from the wall in the 6 updates after the event. Mean 0.80 (49 events) for `x < 0.7` and 1.52 (21 events) for `x >= 0.7`: the gate predicts no impulse for `x >= 0.7` and the rebound is larger there. Not supported as a gate. The rebound correlates with `0.3 clamp(|v . n|, 2, 6)` at 0.58 and with the push-out `clamp(|v . n| k, 0.2, 2)` at 0.62 (k = 1, rms 0.51 against a spread of 0.56 for a constant): weak evidence for a size law. Repeated contacts of `e2` (every 16 updates, a slide against the wall) show a rebound of 0.196 each time, which fits the lower bound 0.2 of the push-out.

**H3 (cooldown).** 27 dev events follow another event of the same capture by 34 updates or fewer (16 to 28 apart in `e2`, `sM`, `cS`). They show a rebound (0.0 to 0.78) as often as the later ones (mean 1.28 after 34 updates, which are head-on hits), so no sign of a suppressed impulse; the push-out alone could produce these. Not testable without the impulse itself.

**H4 (block fields at contact, `drift-v3`, 16 events, 2035 words scanned).** Candidates only: no profile entry. Words that change at 13 to 16 of the 16 events within 0.1 s and in under 0.2 percent of the other 4 ms samples: block offsets **508, 512, 516** (kart `+404, +408, +412`, the contact normal copied at `0x8018d6b8`, 13 of 16 events) and **620** (kart `+516`, the contact byte, 16 of 16 events), then 684/688 (kart `+580/+584`) and 1484 (kart `+1380`). The static reading gave the map from the code before the scan, but the prediction was not written down before it ran. These fields are the best candidate contact flag and normal; the byte at kart `+516` also goes through the movement of kart `+520`/`+513` of H1.

**Coverage gaps (dev wall events with an approach angle and speed; the angle is from the wall normal).**

| direction | angle | speed < 2 | 2 to 4.5 | 4.5 to 7 | above 7 |
| --- | --- | --- | --- | --- | --- |
| forward | 0 to 15 | 0 | 0 | 0 | 0 |
| forward | 15 to 30 | 1 | 0 | 3 | 2 |
| forward | 30 to 60 | 7 | 9 | 10 | 0 |
| forward | 60 to 90 | 11 | 4 | 2 | 0 |
| reverse | 0 to 15 | 1 | 1 | 0 | 0 |
| reverse | 15 to 30 | 1 | 2 | 0 | 0 |
| reverse | 30 to 60 | 0 | 0 | 0 | 0 |
| reverse | 60 to 90 | 16 | 0 | 0 | 0 |

The cells are poorly filled: no forward head-on hit (angle under 15 degrees) at any speed, nothing at speed 7 or more except two at 15 to 30 degrees, no reverse hit at 30 to 60 degrees or above speed 4.5, and the 16 reverse low-speed events are mostly the repeated slide of `e2` (not independent). The forward plaza hits are drift runs. These cells set the plans of item 42: head-on and shallow forward hits at 4.5 to 7, forward at 7, reverse at 30 to 60 degrees and at speed, both sides.

**Remaining discrepancies and assumptions.** The first-write factor of the forward hits is not reproduced better than the fit (rms 0.064 against 0.041 in-sample) and `f1` misses by 0.12; H2 as a gate is not supported; the `e1` contacts (no mesh wall) stay unexplained; the telemetry cannot separate the writes of one contact. Assumed: the movement of the update before the drop stands for `v`; the mesh normal nearest the kart is the contact normal; one wall type; `u` is +y for the lean term. To settle H1, H2 and H4 the next live session (item 42 or 41) should log, at the hit, the byte at kart `+520`, the gate inputs and the writes of kart `+988`, `+404..412` and `[[kart+248]+56]+328`.

## Live session `wall-dev-v1`: controlled wall plans (item 42, 2026-11-29)

**Setup.** Suyu `2b16baf5…+mk8lab.2`, `main` build ID `2C336A9B…`, Mario Kart Stadium, 150cc Time Trial, Mario, standard equipment, no GDB stub (normal timing), the operator present. Kart object `0x216372CE68`, block `0x216372CE00` (the position read at rest was (185.6, 1000.0, 60.0), as in `wall-v1`). Plans `tools/plans/wall-v1.json` from `tools/plans/make_wall_plans.py`, run by `tools/run_wall_plan.sh` (per-update capture, guest capture, the 2 KB block every 4 ms, video), one restart per run; captures in `captures/suyu-discovery-fw225-wall-dev-v1/` (ignored). **All runs are training data (dev set for item 43).** The speed classes are throttle patterns after the tap: held (about 5 to 6.5 at the hit), pulses of 0.6 s on and 0.2 s off (4.6) and 0.2 s on and 0.5 s off (2.2). A first calibration run showed that coasting after the tap leaves the kart short of the wall (speed 0.3 after 3 s), so the pulses replace it; the two pulse patterns hit at 4.6 and 2.18 on the first try.

**Recorded: 48 of 49 plans.** 3 calibration runs, 28 angle runs (left wall: taps 0.15 to 1.6 s at the three speed classes, two runs each; right wall: three taps at full throttle, two runs each), 12 reverse hits (both sides, taps 0.15, 0.3, 0.6 s), steering held into and away from the wall (two runs each) and one drift into the wall (`drift-wall-a`). `drift-wall-b` was not recorded: Suyu crashed (`corrupted size vs. prev_size`) right after its restart, so that condition has one run. Every other run started at (185.6, 60) with speed 0.

**First look (event census of the first candidate per run; no analysis yet).** First contacts forward at 16 to 80 degrees from the normal and speed 1.8 to 6.5, reverse at 14 to 85 degrees and 3.2 to 3.9; two runs of one condition agree closely (for example `ang-L-0.55-s4.5`: 4.60 and 4.70, 62.8 and 61.0 degrees). Gaps that remain: no forward head-on hit (under 15 degrees: the shortest approach is 16 to 18 degrees, `ang-R-0.15` and `drift-wall-a`), no speed above 6.5, no hit in a drift except one, 12 of the first events have no steep mesh wall within 20 units (grass-edge or plaza objects, to look at in 43), and `cal-L-0.3-s4.5-a` never reached a wall.

## First wall contact law in `kart-dynamics` (item 43, 2026-11-29)

**One subsystem changed: a contact law, applied once at the contact update.** It is an empirical fit of the state three updates after a contact with a flat vertical wall, from the forms the reading of the contact handler supports (the approach quantity `x = clamp(-m . n / |m|, 0, 1)` and the 0.7 gate); it is **not** the game's mechanism, which multiplies the speed at every update in contact (report section on the contact handler). Parameters in `models/mk8dx-4.0.0-wall.v1.json` (written by `tools/wall_fit.py`), code `kart_dynamics::WallLaw`, applied by the scorer's new `wall_law` candidate and by `RapierKart::set_wall_contact`.

**Law.** Direction by the sign of the speed. Speed after the contact `s' = s x clamp(a + b x, -1, 1)` (forward `0.765 - 1.151 x`, reverse `0.548 - 0.644 x`; a negative factor is a rebound). The movement after is `restitution` x (approach part along the normal, now pointing away) plus `tangent_keep` x (part along the wall) (forward 0.361 and 0.435, reverse 0.286 and 0.627; measured three updates after the contact, applied at the contact update). The heading turns toward the wall direction by `yaw_fraction` of the angle between the direction of travel and the wall (0.454 forward, 0.359 reverse) when `x < 0.7`. Nothing else changes; no contact, no change. The contact test (when, and the normal) is supplied by the world: `contact: {update, normal}` in the scenario, the normal from the Stadium mesh. Walls are not Rapier colliders yet (Rapier does not detect or answer the contact).

**Experiments.** Training set (all **in-sample**): the 21 forward and 10 reverse first contacts of the dev wall events outside the drift runs (steering-v1, brake-v1, surface-v1, heldout-v1) matched to a mesh wall, plus the `a` runs of `wall-dev-v1` that reach a wall (the `b` runs repeat them to the update). Scenario kind `wall_contact` (`tools/wall_scenarios.py`, file `experiments/mk8dx-4.0.0-wall-dev-scenarios.v1.ndjson`): seeded 10 updates before the contact update, 45 updates after, inputs from the key log. The held-out events (item 37) and the `wall-eval-v1` plans were not touched.

**Metrics before (`model`, no contact law) and after (`wall_law`), RMSE over 31 scenarios, 1705 updates (in-sample, so optimistic).**

| channel | before | after | forward before | forward after | reverse before | reverse after |
| --- | --- | --- | --- | --- | --- | --- |
| speed | 2.87 | 0.77 | 3.13 | 0.66 | 2.21 | 0.97 |
| heading (degrees) | 12.9 | 11.9 | 12.0 | 11.0 | 14.7 | 13.5 |
| position x | 66.6 | 12.6 | 75.2 | 12.0 | 43.2 | 13.7 |
| position z | 49.5 | 17.4 | 50.8 | 14.5 | 46.6 | 22.3 |
| movement x | 2.46 | 0.66 | 2.77 | 0.65 | 1.63 | 0.68 |

**Regression.** The `model` candidate is untouched. On `experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson` and `experiments/mk8dx-4.0.0-heldout-scenarios.v1.ndjson` (the 52 stretches and the held-out free runs and windows, which are cut before walls) the `wall_law` candidate equals the model channel by channel (test `wall_law_changes_only_the_wall_contact_scenarios`). All Rust tests (including 3 new law tests and 2 scorer tests) and the 76 Python tests pass.

**Remaining discrepancies.** The heading error stays about 11 degrees: the kick is a single instant turn by a fixed fraction, the game turns over about 10 updates and not at head-on hits; the speed error after the contact has a maximum of 6 (a rebound hit where the speed sign is wrong), the reverse speed fit is poor (rms 0.31 on the settled ratio, against 0.38 for a constant: the head-on reverse hits go to 0 and the grazing ones to 0.8); the position error is still 12 to 22 units over 45 updates; the later contacts of a slide are not modelled (the game multiplies the speed again at every update in contact, the law acts once). The throttle at the contact is not an input of the law: the pulsed low-speed runs lose more speed than the full-throttle ones at the same `x`, which the law averages.

**Assumptions added.** One wall type (a flat vertical wall); one kart (Mario, standard equipment, zero coins); one course (Stadium, the straights); the contact normal and the instant of the contact come from outside; the contact is a single event; the 0.7 yaw gate is a hypothesis of the code reading; `tangent_keep` and `restitution` are measured three updates after the contact and applied at the contact update, so the ground law's own lateral decay acts on top. The viewer replays a scenario with `--wall-law` (`cargo run -p kart-viewer -- --replay experiments/mk8dx-4.0.0-wall-dev-scenarios.v1.ndjson wall-dev-v1-ang-L-0.55-s4.5-a-305 --wall-law`; a red slab marks the wall 8.2 units behind the recorded kart; the blue kart is the recording); the picture has not been looked at yet.

**Freeze for item 44.** This commit freezes the law, the scorer and the plans `tools/plans/wall-eval-v1.json` (from `make_wall_eval_plans.py`: 8 left-wall and 5 right-wall hits between the dev grid, 4 reverse hits, 2 Mushroom hits, 2 drifts), before any of them is recorded. The recording needs the operator (the remote-access prompt) and a fresh emulator launch.

## Beyond the first wall law: ranking by what a player notices (item 45, 2026-11-29)

No new evidence was collected; this ranks the open cases, each of which needs its own session. **Ranking is a judgement from play, not a measurement.** (1) **Plaza walls and pipes in a drift** (Stadium plaza): 39 of the 71 matched dev events are plaza drift hits, the law was fitted on none of them, and a drift hit also ends the charge (item 29), so the first mismatch a player sees is here. Needs the drift-wall runs (one recorded, `drift-wall-b` lost) and the plaza objects (five contacts without a mesh wall: `dE`, `sN`, `cL1` three). (2) **Other courses and wall types** (guardrails of Toad's Turnpike, soft barriers, the `+216` codes seen): the speed factor reads the contact byte and normal only, so a new wall type may differ only through a code or an object; the mesh reader already handles the Stadium layout, so another course needs its `course_kcl.szs` read and one session of the grid on its straight. (3) **Hits during a boost and on grass**: the Mushroom hits of `wall-eval-v1` and the grass-edge barrier (`cap-gate-v1`) show whether the contact byte branch changes. (4) **Hits in the air or at a landing** (Excitebike): rare in play, large when they happen. (5) **Other racers and equipment** (item 14): weight may scale the response; the law is one kart. (6) **Kart-to-kart contact**: very visible in a race, but needs another racer, which Time Trial does not have, and the contact code was not read. Items 1 to 3 come first after the fresh evaluation (item 44) shows how the law behaves off the dev grid.

## Fresh evaluation of the wall law (item 44, live session `wall-eval-v1`, 2026-11-29)

**Session.** `captures/suyu-discovery-fw225-wall-eval-v1/` (ignored): a fresh Suyu launch (same build, Stadium, 150cc Time Trial, Mario, standard equipment, no GDB stub, the operator present for the remote-access prompt; kart object and block addresses as before). The law, the scorer and the plans `tools/plans/wall-eval-v1.json` were frozen in commit `3cf34d5` **before** any of these runs existed; one run per condition (the game is deterministic, a repeat gives the same hit). 21 of 21 plans recorded, every run started at the grid. **Nothing in this section was used to fit or tune.** Scenarios: `experiments/mk8dx-4.0.0-wall-eval-scenarios.v1.ndjson` (`tools/wall_eval_scenarios.py`) and `experiments/mk8dx-4.0.0-wall-heldout-scenarios.v1.ndjson` (`tools/wall_heldout_scenarios.py`). The steering, frame and speed laws are in-sample on other captures; only the wall law is fresh. **Scores are one per set.**

**Set 1: the new session, 21 contacts (17 plain, 2 Mushroom, 2 drift). RMSE over 45 updates after the contact, `model` (no law) against `wall_law`.**

| group | channel | model | wall_law |
| --- | --- | --- | --- |
| plain, 17 hits (935 updates) | speed | 3.26 | 0.68 |
| | heading (degrees) | 15.0 | 10.2 |
| | position x | 86.5 | 14.3 |
| | position z | 39.9 | 18.9 |
| | movement x | 3.20 | 0.68 |
| plain forward, 13 | speed / position x / z | 3.53 / 94.9 / 39.3 | 0.65 / 15.2 / 17.9 |
| plain reverse, 4 | speed / position x / z | 2.17 / 50.6 / 41.6 | 0.77 / 10.6 / 21.8 |
| Mushroom hit, 2 (386 updates) | speed / heading / position x / z | 2.81 / 8.8 / 59.1 / 107.2 | 1.34 / 3.9 / 25.3 / 70.9 |
| drift hit, 2 (299 updates) | speed / heading / position x / z | 2.60 / 11.3 / 108.7 / 35.8 | 2.61 / 11.3 / 104.2 / 35.5 |

On the plain hits the law keeps the improvement of the training contacts (in-sample speed 0.77, position x 12.6, z 17.4, heading 11.9): fresh speed 0.68, x 14.3, z 18.9, heading 10.2. The larger speed errors that remain are the rebound hits at `x` above 0.8 (taps 1.3 s and 0.8 s: the model speed after is wrong in sign or size) and the heading at the 0.8 s taps (29 degrees: the instant kick). The Mushroom hits improve although the law knows nothing of the boost (the model carries the boost state from the item key). **The drift hits are not improved:** the model drift path differs from the real one before the wall, so at the contact update the modelled kart is not moving into the wall and the law does nothing; the law does not end the drift (item 29's reset is not modelled). Not a failure of the law, a gap: a drift hit needs the drift state and the wall in one world.

**Set 2: the held-out events of item 37 (42 wall events).** **Only 2 can be scored** (`taps-v1` `eval2` at 528 and 616): 38 are in the drift runs (`drift-v4`, `drift-v5`), which a seed 10 updates before cannot represent (no drift state), and `dev2` 526 and `eval2` 653 have an approach below the observation limit (movement under 0.5). On the 2 scored events: speed 2.18 to 1.39, position x 11.9 to 8.0, z 49.7 to 21.9, **heading 2.04 to 13.5 (worse)**. Those two are glancing hits in which the game turns the heading very little; the law's instant kick is wrong there (the known `eval2` tap case: the game's yaw kick is far smaller than the modelled). Two events are far too few to say more. The uncontrolled held-out events are therefore reported separately and are mostly unscored: **this set does not evaluate the law**.

**Regression.** The `model` candidate and the 52-stretch and held-out scenario files are unchanged (checked in item 43); the fresh session changes nothing in the model.

**Remaining discrepancies.** Rebound hits (head-on, `x` above 0.8) and the heading kick (instant turn by a fixed fraction, wrong for glancing hits and at the 0.8 s taps); the drift hit is not modelled; the reverse speed law is weak (settled ratio fit rms 0.31); position error 14 to 19 units over 45 updates; a plaza wall, a right-wall drift and later contacts of a slide are not covered. **Assumptions** as in item 43. **Not done: the operator's perception check in the viewer** (`cargo run -p kart-viewer -- --replay experiments/mk8dx-4.0.0-wall-eval-scenarios.v1.ndjson wall-eval-v1-ev-L-0.42-s7-341 --wall-law`, then the same without `--wall-law`; blue = recording, red slab = wall); it needs a person to look. The fresh runs are training data from now on for any change to the law.

## Drift model v2 (items 48 to 51, 2026-12-30)

`models/mk8dx-4.0.0-drift.v2.json`, code `crates/kart-dynamics/src/drift.rs`, analysis `tools/drift_state.py`. v1 fitted measured curves with tables (yaw kick, yaw target and slip target per stick, release yaw template). v2 follows the state variables the game itself keeps in the kart object, and those tables are gone. Game 4.0.0, `main` build `2c336a9b...`, Mario Kart Stadium, 150cc Time Trial, Mario, standard kart, tires and glider, keyboard.

**Every number in this section is in-sample. v2 has no fresh evaluation.** `u*`, `v*`, `e*`, `f*` and `mR*` were all used to build v1 or v2. The constants were read from `f*`; the charge rule and the landing were checked on all block runs of `drift-v3` to `-v5`. The fresh evaluation is item 53, with the plans of item 52.

**Experiments.** Offline only, no new recording: the 2 KB memory blocks of `drift-v5` (`fA` to `fH`; the rule check leaves out `fD`, which hits an obstacle), then of `drift-v3` and `-v4`. One sample per game update, paired with the chassis matrix that the steering capture holds for the same movement value.

### Field map (observation; offsets from the kart object, `0x216372CE68` in these sessions, block offset = kart offset + 104)

| Offset | Field | Offset | Field |
|---|---|---|---|
| +764 | direction of motion `d` (vec3) | +1364 | movement (vec3) |
| +800 | ground up (vec3) | +1592 | step of the drift angle |
| +848, +860 | lateral velocity, two parts (vec3 each) | +1596 | drift angle, radians, negative for Left |
| +872 | filtered stick, negative for Left | +1616 | yaw every drift has |
| +892 | speed `s` along `d` | +1620 | its ramp, 0 to 1 |
| +936 | yaw from the stick | +1632 | swing back after a release |
| +940 | yaw of `d`, radians per update | +1644, +1648 | rotation away from the drift after the landing: this update, sum |
| +960, +972 | lateral grip, hold timer | +1672 | drift charge |

The names are interpretations. The addresses are session-local (the resolver is still an open item).

### Rules

`d` is not the direction of travel. In every phase `movement = s d + lateral` and `chassis heading = d + angle`. Per update, in the drift frame (toward the drift = +):

- **Hop:** the angle grows by 0.04, then by 0.95 times the last step. The filtered stick goes to 0.35 times the stick at a rate that depends on the speed. The direction is set by the first stick within 17 updates.
- **Drift angle:** `angle += max(0.1 (0.8 - angle), 0.001)`, up to 0.8 rad (45.8 degrees).
- **Yaw of `d`:** `gain(s) x filtered stick + 0.015 ramp^2 - counter`. The filter is 0.9 per update, the ramp rises by 0.7/15, a half stick is worth +0.25 toward and -0.75 away. The counter is `max(0.07 (0.53 - sum), 0.001)`.
- **Lateral velocity:** `keep (lateral + s (last d - d))`, `keep` = 0.75 + 0.04 in a drift.
- **Release:** `d` jumps to the chassis heading. A swing of 0.012 times the angle turns the chassis back and decays by 0.94. `keep` is 0.98 for 18 updates (20 with a boost), then falls by 0.005 per update.
- **Charge:** +5 on every update where the received stick is fully toward the drift, +2 on every other one.
- **Boost, stage 1:** +0.1335 per update for 32 updates, then 0.98 per update above the throttle limit.

**How well they hold (observation, `drift_state.py check`, seven runs).** Largest difference against the stored value: angle and hop step below 1e-7 (2.4e-4 in `fE`), ramp, base yaw, counter and total yaw below 2e-8, lateral velocity 0.006 to 0.07, chassis heading 0.6 to 2.0 degrees, charge 0. **Regressions, not read from memory:** the two yaw gains, the airborne stick rate, the three speed terms and the swing drag. **One run only (`fE`):** the boost gain, its 32 updates and the 0.98.

### Offline checks (item 51, `drift_state.py drifts` and `lean`)

- **Charge rule corrected.** The section on item 17.6 says "+5 for the first 6 updates in every drift". That is wrong: it was the 0.35 s entry stick of the plans, which lasts 5 or 6 updates past the landing. `fA` lands with the stick half out and charges +2 from the first update. The rule above gives 2552 of 2552 steps in 38 drifts.
- **Landing.** 14 airborne updates in 19 hops, 15 in 11. A ballistic flight (the recorded take-off, gravity -0.1502, a straight ground line between take-off and landing) gives the exact count in 22 of 30 and within 1 in 29; flat ground gives 14. So the count is terrain. The model keeps 16 updates from the press to the first drift update: with 15 the heading RMSE of `v*` goes from 0.69 to 1.31 and one more window fails. The recorded heading belongs to `d` and the angle of the update before, so heading fits best one update later than movement.
- **Heading offset (0.86 degrees RMS, up to 2.1 on `e*` and `f*`; samples above 3 were left out as contacts).** It follows the roll of the chassis body, up to 16 degrees with the stick out. `offset' = 0.991 offset - 0.092 roll - 0.010` (roll as a sine), fitted on `r*`, `c*` and `m*`, leaves 0.35 degrees on `e*` and `f*`. Hypothesis: body attitude outside the drift state. Not modelled.
- **`mR4`** (heading RMSE 14.8 degrees in v1, 13.5 in v2; the other `mR*` are at most 0.9 in v2) is not a drift law error. It starts in an automatic drift, is on grass from the hop on, and the game ends the drift by itself after 27 updates while the model drifts on and boosts.
- **New: grass ends a drift.** Six drifts ended while `h` was held and no wall was near; all six were on grass (mesh code 6) for their last 4 to 18 updates. The condition is not known.
- **New: a drift without `h`.** After 42 to 64 updates of full stick on the ground the game starts a slower drift by itself (first step 0.008, charge +2 per update). Not modelled (item 57).

### Metrics (free runs, 6 updates before the press to 45 after the release; last v1 at `b6be626` / v2)

| set (all in-sample) | heading RMSE | position x | position z | speed |
|---|---|---|---|---|
| `u*` | 3.22 / 1.34 | 20.1 / 10.2 | 7.4 / 4.8 | 0.187 / 0.162 |
| `v*` | 2.47 / 0.69 | 12.3 / 3.4 | 6.9 / 3.4 | 0.140 / 0.083 |
| `e*` | 3.22 / 2.32 | 16.2 / 15.6 | 6.7 / 4.2 | 0.739 / 0.674 |
| `f*` | 4.45 / 3.91 | 25.9 / **27.2** | 19.0 / **20.9** | 0.372 / 0.364 |
| `mR*` | 6.99 / 6.14 | 16.7 / 14.3 | 58.3 / 57.9 | 1.178 / 1.118 |

**Tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units): 14 of 18 windows, the same as v1.** The four failures are the same windows in both: `fA` and `fC` (late keys), `fG` drift 2 (seeded in the middle of a release) and `eB` drift 3 (the kart was already in the air over a bump at the press; see the scoring tools below). In the 14 others the largest heading error is at most 3.1 (v1: 5.4), except `fH` (4.7 to 5.3, worse); the position error is at most 7 units except `eB` drift 2 (13 to 21, worse). Position on `f*` is worse because of `fC` (63 to 68) and `fG` drift 2 (73 to 86).

**Order of the changes.** Path, yaw, hop, release. The yaw law alone made the model worse (`v*` heading 5.94, against 2.47 in v1), because the hop still handed it a state from the old kick table. Yaw and hop therefore went in together, which departs from the rule of one subsystem at a time. The intermediate scores were noted in `TODO.md` (item 49) but not saved as files.

**Correction to `docs/drift-model-plan.md`.** The plan gives the v1 path law a slip RMSE of 0.81 degrees on `u*`, where the report says 0.58. The plan's script looks for `half_stick`, but the scenario files hold `stick_scale`, so it scored the half-stick runs as full stick. Corrected, v1 gets 0.60 / 0.54 / 0.83 / 0.84 on `u*` / `v*` / `e*` / `f*` against 0.46 / 0.51 / 0.99 / 0.85 for the plan's candidate: no clear lead. The candidate was not used.

**Regression.** Outputs of `simulation-runner score` compared with v1 (`cmp`): all files without a drift are byte-identical. `wall-eval` changes only in its 2 drift windows (speed 2.60 to 2.39, position x 108.7 to 95.8, heading 11.3 to 12.9, worse). The charge rule changes no score. The workspace tests, `cargo fmt` and `clippy` pass.

**Files.** `experiments/mk8dx-4.0.0-drift-score.v4.json`, `-drift-eval-score.v3.json`, `-drift-eval2-score.v3.json`, `-drift-release-score.v3.json`, `-drift-perception.v3.json`, `-drift-eval2-perception.v3.json`. The number at the end counts the score file, not the model: these six are model v2, every lower one is model v1. `tools/drift_fit.py`, `drift_tune.py` and `drift_fit_23_24.py` belong to v1 and are marked so.

**Remaining discrepancies.** (1) In the files above, late keys and windows seeded in a release still count as model errors (corrected in the scoring tools below). (2) Grass, slopes, walls and the automatic drift are not modelled. (3) Stages 2 and 3 are untested `PRMT` values. (4) The hop is always 16 updates, whatever the terrain. (5) The chassis heading leaves out the one-update lag and the body roll.

**Assumptions added.** The stored variables are what the game uses to move the kart, not copies made for display (they reproduce the movement, but no code was traced). The constants hold for other speeds, sticks and drift lengths than those recorded; for other karts they are unknown. The half-stick values 0.25 and -0.75 hold for the keyboard's `d` modifier only; other partial sticks are unmeasured.

### Late keys and chained drifts in the scoring tools (item 32, 2026-12-30)

No physics change; the model is the frozen v2. `tools/drift_scenarios.py` now does the following:

- **Chains.** A window whose seed would fall in the release of the drift before it (66 updates) is merged into that drift's scenario, because the seed holds no release state. `tools/drift_perception.py` still judges each drift on its own.
- **Late keys.** The lag of every key is measured from the data: the take-off for `h`, the stick read back from the filtered stick (+872) for stick changes, which needs a memory block. Undisturbed keys lie between -2 and 2 updates around the 22.5 ms model. A lag of 3 or more marks the scenario, and its windows are counted apart. The inputs are never moved.
- **Grass.** `--cut-grass` ends a scenario at the first update on grass (needs the local mesh).

**Result on the known runs (all in-sample).** The two late keys found by hand are the only ones marked: `fA` (press, 4 updates) and `fC` (first stick change, 8 updates).

| window | alone: heading max / position | in its chain |
|---|---|---|
| `eB` drift 2 | 1.5 / 20.8 | 0.5 / 2.1 |
| `eB` drift 3 | 18.2 / 35.9 | 25.1 / 21.6 |
| `fG` drift 2 | 4.8 / 85.6 | 0.8 / 4.8 |

So `fG` drift 2 was a seed artifact, as suspected. **`eB` drift 3 was not**, against what items 25 and 31 to 32 said: the kart was in the air over a bump at the press, stayed up for over 30 updates and landed on another surface (code 32), which a flat model with a hop of fixed length cannot follow. Counted this way 15 of the 16 windows without a late key pass; the exception is `eB` drift 3.

**Limits.** Runs without a memory block show only a late `h`, not a late stick. The files in `experiments/` from before this item are unchanged; `--chains split` writes that form.

## Fresh evaluation of drift model v2 (item 53, live session `drift-v6`, 2026-12-30)

**Session.** `captures/suyu-discovery-fw225-drift-v6/` (ignored): a fresh Suyu launch, Stadium, 150cc Time Trial, Mario, standard equipment, zero coins, the operator present. Game `main` `2C336A9B...`, bridge build `2b16baf5...+mk8lab.2`, firmware 22.5.0, the same field addresses (checked at the grid). The emulator binary is the one of the earlier sessions, but the host is now Fedora 45, which no longer has `libboost_context.so.1.90.0`: the Fedora 44 library was put in `build/deps/fc44-runtime` and found through `LD_LIBRARY_PATH`. Firmware 23.0.1 does not work with 22.5.0 keys (the game stops at "Select a Mii", because Suyu cannot decrypt the `MiiModel` archive).

**Freeze.** Model v2 was frozen in `4d6fb4c` and the plans `tools/plans/drift-eval-v3.json` in `e62f0c2`, before any of these runs. `models/` and `crates/kart-dynamics` did not change in between. **Nothing here was used to fit or tune.** One control run repeats `fE` of `drift-v5`: the same 86 updates of drift and the same boost peak (8.705). It is not in the scores.

**Data quality.** 19 of 19 plans recorded, 21 drifts, one restart per plan. All keys within 2 updates of the delay model, no late key, no wall contact inside a window.

**Tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units).**

| set | v2 | v1 (`b6be626`) |
|---|---|---|
| new conditions `gA` to `gM`, 15 drifts | **14 pass** | 10 pass |
| repeats `fA2` to `fC4`, 6 drifts (conditions already looked at) | 6 pass | 3 pass |

**Free-run RMSE, 6 updates before the press to 45 after the release.**

| set | model | heading (degrees) | position x | position z | speed |
|---|---|---|---|---|---|
| new, all 13 runs | no drift | 29.4 | 84.9 | 51.8 | 1.324 |
| | v1 | 10.0 | 38.0 | 12.2 | 0.976 |
| | v2 | 9.8 | 31.9 | 10.3 | 0.945 |
| new, without `gJ` | no drift | 29.9 | 85.4 | 49.2 | 1.091 |
| | v1 | 4.4 | 15.9 | 8.4 | 0.210 |
| | v2 | **1.6** | **6.9** | **2.0** | **0.084** |
| repeats | v1 | 2.9 | 10.1 | 6.9 | 0.178 |
| | v2 | 1.6 | 5.9 | 0.6 | 0.136 |

The row "without `gJ`" was chosen after looking at the scores. It shows that one failure carries the total, it does not replace the total.

- **The open questions of item 33 are answered as the model predicted:** a half stick starts the same drift (`gE`, `gF`; the largest position errors that pass, 17 and 11), and the direction stays with the first stick when the stick changes in the hop (`gG`, `gH`).
- **The late keys were late keys.** On time, `fA` and `fC` pass in 6 of 6 repeats, with a position error of at most 13.
- **Failure: `gJ`, entry at speed 1.9.** No drift starts in the game, the model drifts. The kart lands at speed 2.67. The angle of the hop goes into the direction of motion as at a release (`d` turns by it, swing 0.012 times the angle, grip 0.98 for 18 updates). A real gap of the model, not a tuning error: it has no minimum speed at the landing. 44 updates after the press the kart also reaches something that takes it to speed 9.39, probably a boost panel; this adds to the RMSE after the failure.

**Regression.** No model change in this item.

**Remaining discrepancies.** The minimum speed; stages 2 and 3; grass; the automatic drift. **Assumptions:** none added. Files: `experiments/mk8dx-4.0.0-drift-eval3-*` (`-model-v1` and `-nodrift` are the two baselines). **From here on `gA` to `gM` are training data.**

## Drift model v3 (items 54 and 57, session `drift-v6`, 2026-12-30)

`models/mk8dx-4.0.0-drift.v3.json`, code `crates/kart-dynamics/src/drift.rs`, checks `tools/drift_boost_check.py`, plans `tools/plans/make_drift_stage_plans.py`. Same session, game, emulator and firmware as the evaluation of v2 above. v2 stays in the repository for comparison. **Every capture up to `drift-v6` is training data for v3; nothing in this section is an evaluation.**

### Boost stages and the end of a drift (item 54)

**Experiments.** 24 runs, `iA` to `lG`. The Stadium does have room for stage 3, but most routes failed first. `iA` to `iF` let go of the throttle, which ends the drift. `jA`, `jB`, `kA` and `kB` were driven while a route search loaded the computer, and the slower game ended the run-up 75 units early. `kA2`, `kC` and `kD` touched a boost panel (surface 10 of the course mesh; it takes the kart to 9.39 = 1.2 times 7.825). `lA`, `lD` and `lE` reached their stage and boosted on the road, after a drop in the road at z = 790 in the middle of the drift (the kart flies, and the landing sets the grip to 0.995 for 13 updates). `lB` and `lC` ended in walls. All are kept.

**Observations.**

| stage | charge at the release | gain per update | length (updates, with the release) | runs |
|---|---|---|---|---|
| 1 | 263, 267 | 0.1335 | 33 | `fE` in `drift-v5` and `drift-v6` |
| 2 | 592, 591 | 0.1235 | 96 | `lD`; `lE` has the gain and the cap, a wall hides its end |
| 3 | 852 | 0.1235 | 159 | `lA`, one run |

- **One cap for all stages: 1.115 times the reference speed**, 8.7249 at 7.8248. `fE` of `drift-v5` stops at 8.7806, which is 1.115 times 7.875; the word at +896 shows that reference from the boost on (hypothesis: one coin, the longitudinal model has 0.05 per coin).
- Stages 1 and 2 are groups A and B of the `PRMT` row of Mario's standard kart (33, 1.115, 0.1335 and 96, 1.115, 0.1235). v2 had 32 for stage 1, one too few. **Stage 3 is not group C (28, 1.365, 0.207)**, which v2 used. No entry of the row is 159; what group C is remains unknown.
- After the boost `s` falls by 2% per update to below the reference speed, then the throttle law goes on.
- On grass a boosted kart is held at 4.3624, half the cap.
- **Letting go of the throttle ends a drift** at the first update without it, exactly like a release, and gives no boost: `lG` had 380 units of charge (`iA`, `iC`, `iD`, `lF`, `lG`; `iC` at speed 5.72, so the cause is not the speed).
- **A drift needs `s` above 3.912, half the reference speed.** At the landing: below it the angle of the hop folds into the motion as at a release (`gJ` 2.67, `jA` 3.37, `iG` 3.90, `cT1`). During the drift: `cT2` ended one update after `s` fell below it, one run. This corrects item 17.4: the weak drifts at low speed were such folded hops.
- **One form for the drift angle:** each update closes a part of the distance to a target, 0.05 to 0.8 in the hop (this is what "0.04, then 0.95 times the last" was) and 0.1 to 0.8 after the landing. Below 3.912 the hop's part is smaller, about proportional to the speed (2% off on `gJ`, 4% on `iG`: an approximation).
- The angle that folds at a release includes the step of that update; v2 left it out.

**Model change.** The above, except grass, which the simulation has no surface input for. One subsystem, the drift.

**Metrics.** Heading RMSE in degrees on the training windows (`experiments/mk8dx-4.0.0-drift-stage-*`), v2 to v3: `iA` 43.0 to 0.9, `iD` 27.4 to 1.2, `lF` 18.0 to 5.6, `lG` 9.2 to 8.4. `iG` stays at 4.0: it lands at 3.899, 0.013 below the limit, and the model is just above. `iC` and `jA` contain walls or panels, `lA`, `lD` and `lE` the drop; they do not test the drift. The boost lengths and the cap are unit tests.

**Regression, v2 to v3 (heading RMSE).** All 12 non-drift files are byte-identical. `drift-scenarios` 1.070 to 1.068, `drift-eval` 2.323 to 2.326, `drift-eval2` 3.914 to 3.912, `drift-eval3` 9.76 to 8.12 (all of it `gJ`, whose z position gets worse, 10.3 to 25.9 over the set, because the boost panel it reaches is not modelled), repeats 1.588 to 1.588.

**Remaining discrepancies.** No clean full run of a stage 2 or 3 drift: the laws of the drift and of the boost were read separately. Boost panels, grass, walls and drops in a drift. **Assumptions.** A drift that ends by the speed gives no boost (seen only with a low charge). A throttle let go in the hop acts at the landing.

### The automatic drift (item 57)

A long turn at full stick starts a drift without `h`. Runs: `cL2`, `cT1`, `cT2`, `cU1`, `mR4` (older sessions), `ang-*`, `hold-*` and `ev-*` of the wall sessions, and `jA`, `jB`, `kA`, `kB`, `kB2`, `mA`, `mB` of `drift-v6`.

**Observations** (`tools/drift_boost_check.py automatic`; 11 drifts without missing updates).

- **Start.** A sum of the stick at +1780: each update keeps 0.99 of it and adds 0.9 times the stick (0.45 with the half stick, `mB`). It only grows while `s` is above 3.912 and no boost or panel runs. At 30 the drift starts on the next update: 41 updates of full stick from zero, 110 of a half stick by the law (not reached in a run). A press of `h` sets it to 0.
- **In the drift.** The angle closes 0.02 of the distance to 0.4 per update, at least 0.001 (model against the stored values: 5e-7 rad at most over 143 updates). The ground steering goes on, plus a rotation toward the drift of 0.000125 per update, times the number of updates. No counter-turn, and the lateral velocity decays by 0.75 as on the ground. The speed loses 0.080 per radian of rotation (1098 updates; 10th to 90th percentile 0.078 to 0.081) instead of the turn drag. The charge grows by 2 per update.
- **End.** The stick away from full, the throttle let go (`mA`), or `s` below 3.912. The angle `a` does not fold into the motion: after n updates it is `a (1 - sin(0.06 n))`, zero after 27 (3e-5 rad), with a swing of 0.04 times the angle that decays by 0.94. The grip stays at 0.75.
- **It can give a boost.** `jB` ended with 284 units and ran a stage 1 boost of 33 updates (held at 4.3624 on grass). One run.
- `h` pressed in an automatic drift: the hop starts from the angle the kart has (`cT2`, `cU1`, `mR4`), and its first step is 0.05 of the distance to 0.8.

**Model change.** The above, in the drift subsystem. The state has a new field, the stick sum.

**Metrics (training data), v2 to v3.** `hold-away-a` (296 updates open loop): heading RMSE 0.83 to 0.02 degrees, maximum 6.3 to 0.1. `mA` from the turn on: 1.10 to 0.44, maximum 4.2 to 0.6. `mB` does not improve (24.3 to 24.4): it runs onto grass in the turn.

**Regression.** 11 of the 12 non-drift files are byte-identical. In `wall-dev`, one window of 31 changes (`steering-v1-a8-806`, a long turn): heading 4.91 to 3.54 degrees, speed 4.25 to 4.27. The drift files are as in the section above. The `-nodrift` baselines change, because a turn without `h` now drifts by itself: heading 38.2 to 37.4, 30.2 to 29.8, 29.4 to 29.2 and 49.7 to 51.6. **Baselines written before v3 are v2 baselines.**

**Remaining discrepancies.** The turn drag stops one update earlier in the game. **Assumptions.** The target 0.4 is read from the ratio of the steps and from the exact agreement; the largest angle seen is 0.390. Letting go of the throttle gives no boost here either (seen only below 244). Stages 2 and 3 of an automatic drift were never reached.

## New runs of the training session against drift model v3 (item 59, session `drift-v6`, 2026-12-30)

**Correction: this is not an independent evaluation.** The runs were recorded after the freeze and nothing was tuned on them, but they come from `drift-v6`, the session v3 was fitted on. The rules of this repository ask for a new session. That evaluation is item 60, below.

**Session.** The same Suyu session as the evaluation of v2 (game `main` `2C336A9B...`, bridge build `2b16baf5...+mk8lab.2`, firmware 22.5.0, Stadium, 150cc Time Trial, Mario, standard equipment), after a restart of the race.

**Freeze.** Model v3 was frozen in `77b8c6c` and the plans `tools/plans/drift-eval-v4.json` in `bbb165d`, before any of these runs. `models/` and `crates/` did not change in between, and nothing was tuned afterwards. It is the same session, course and kart as part of the training data; the conditions are new, not the environment.

**Data quality.** 13 of 13 plans recorded, one attempt each. All `h` and stick keys of the `h` windows within 1 update of the delay model. Windows end at the first grass update. `nC` and `nC2` hit a wall before stage 3 (below).

**Tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units).**

| set | v3 | v2 |
|---|---|---|
| new conditions, 9 drifts with `h` | **9 pass** | 6 pass |
| `nC`, `nC2` (conditions already looked at) | 0 of 2 | 0 of 2 |

**Free-run RMSE of the 9 drifts, 6 updates before the press to 45 after the release.**

| model | heading (degrees) | position x | position z | speed |
|---|---|---|---|---|
| no drift | 19.5 | 88.0 | 53.3 | 1.227 |
| v2 | 7.2 | 25.4 | 24.2 | 0.810 |
| v3 | **2.0** | **6.3** | **9.3** | **0.448** |

- **The gain is in what v3 added.** Heading RMSE v2 to v3: throttle let go 17.7 to 0.3 (`nD`) and 8.1 to 0.9 (`nE`, past stage 1 and still no boost); landing below 3.912 3.8 to 0.4 (`nF`). `nG`, just above it, drifts as predicted. The ordinary parts (`nA`, `nB`, `nJ`, `nK`, `nL`) are the same in both models.
- **Automatic drift.** It starts on the update the stick sum predicts in 4 of 4 runs (sum 30.39 or 30.42 on the update before). Maximum heading error in the windows from about the turn on: `nH` 3.6 to 0.5 degrees, `nK` 2.8 to 0.2. In the free runs from rest the gain is small (heading RMSE 1.01 to 0.96 in both), because other errors dominate.
- **Stage 2:** gain and cap as in the model (`nA`, `nB`). Grass ends both about 40 updates into the boost, so its length still comes from `lD`.
- **Failure: `nC`, `nC2`.** They crossed the drop at z = 790 18 to 27 units to the right of `lA` and hit a wall there. This tests no drift law; the plan was too close to the wall.
- **Miss: `nI`** (half stick, then full), heading off by 6.8 degrees at most in the window, 14 in the free run (13 in v2). The drift starts on time. The error is made before it: the game turns about 0.44 degrees per update with the half stick, the model 0.90, its full-stick rate. **The ground steering has no half-stick law (item 16)**; `mB` has the same fault, besides the grass.

**Stage 3 repeats, planned after the scores** (`tools/plans/drift-stage3-repeat-v1.json`, `oA` to `oG`, not part of the evaluation). All seven reach stage 3 with the gain and the cap of `lA`. `oA` to `oD` and `oG` touch a boost panel before the end. **`oE` and `oF` run to the end: 159 updates, as `lA`.** The stage 3 length now rests on three runs. `oE` takes a coin on the way (hypothesis) and its cap goes to 8.7806 = 1.115 times 7.875.

**Regression.** No model change in this item.

**Remaining discrepancies.** Half stick on the ground; grass, boost panels, walls and drops, which the simulation has no input for (`nK` reaches a panel in its tail: position z 29); every stage 3 drift crosses the drop. **Assumptions:** none added. Files: `experiments/mk8dx-4.0.0-drift-eval4-*`. **From here on `nA` to `nL` and `oA` to `oG` are training data.**

## Evaluation of drift model v3 in a new session (item 60, session `drift-v7`, 2026-12-30)

**Session.** `captures/suyu-discovery-fw225-drift-v7/` (ignored): a new Suyu launch, the operator present. Game 4.0.0, the same emulator binary (`2b16baf5...+mk8lab.2`) and firmware 22.5.0, Stadium, 150cc Time Trial, Mario, standard kart and tyres, Super Glider. The kart object is at the same address (checked at the grid).

**Freeze.** Model `77b8c6c`, plans `067a655` (`tools/plans/drift-eval-v5.json`), both committed before the session was launched. **No capture of this session was used to fit, and nothing was tuned on it.** The course, character and kart are those of the training data.

**Data quality.** 12 of 12 plans recorded, one attempt each; keys within 2 updates of the delay model, none late.

**Tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units).**

| set | v3 | v2 |
|---|---|---|
| new conditions, 9 drifts in 8 runs | **9 pass** | 8 pass |
| `pM`, stage 3 repeat (conditions already looked at) | fails | fails |

**Free-run RMSE of the 8 runs with `h`, 6 updates before the press to 45 after the release.**

| model | heading (degrees) | position x | position z | speed |
|---|---|---|---|---|
| no drift | 20.5 | 83.0 | 51.9 | 1.365 |
| v2 | 4.7 | 24.4 | 15.5 | 1.008 |
| v3 | **1.7** | **9.8** | **12.6** | **0.755** |

- **Throttle let go:** `pC` heading RMSE 6.8 (v2) to 0.5. In the hop (`pD`) 9.1 to 0.7: the assumption that it acts at the landing holds in this run. v2 passes `pD` and `pE` in the tolerance table because that table stops at the release; its error comes after it.
- **Lowest drift speed:** no drift in `pE`, a drift in `pF`, as predicted; `pE` 7.4 to 1.1.
- **Automatic drift:** it starts at a sum of 30.37 to 30.39 in the three runs that reach 30 (`pH`, `pI`, `pL`). Maximum heading error in the window around the turn: `pH` 2.3 to 0.5, `pL` 1.8 to 0.5, **`pI` 1.5 to 2.5, worse**: a steering offset of 1.5 degrees exists before the drift, and the model starts it 1 to 2 updates early at the end of the window. The free runs from rest hardly change (heading RMSE about 0.9 in both models).
- **`pG` does not test the start.** The kart takes a coin (reference 7.825 to 7.875). While the coin's short speed-up lasts, about 11 updates, the sum only decays, and it peaks at 29.96. No drift starts, which agrees with the rule. The simulation does not know about coins on the road.
- **`pL`** passes with the largest errors (5.9 degrees, 29 units), the same in v2: its window is seeded inside the automatic drift, and a scenario seed holds no drift angle. Its tail ends at a wall.
- **Failure: `pM`** (position error 218 units, heading 10.9 degrees). The kart flies over the drop at z = 790 during the drift, and the model has no height. A stage 3 drift on a flat road was not recorded in any session, so **the whole path of a stage 3 drift is not validated**. Its boost shows the gain and the cap, then a panel.

**Regression.** No model change in this item.

**Remaining discrepancies.** Drops, panels, grass, walls and coins during a drift; half stick on the ground (item 16). **Assumptions:** none added. Files: `experiments/mk8dx-4.0.0-drift-eval5-*`. **From here on `pA` to `pM` are training data.**

## Drift model v4: steering during a boost (2026-12-30)

**Question.** The operator drove v3 and reported two things: a drift with the stick held against it should go nearly straight, and the kart is hard to steer while a release boost runs.

**Reading of the code (hypotheses until a capture confirms them).** `main` build `2C336A9B...`, runtime base `0x80004000`, runtime addresses. Yaw and lateral velocity `0x80188020`, stick filter `0x801905fc`, speed `0x80188d34`, grip helper (extra keep, updates) `0x80189d48`, end of a drift `0x801812e4`.
- The grip after a release is the base plus 0.23 for 20 updates, or 18 without a stage and for stage 2. Neither the stick nor the boost enters. The boost starts that were read either leave the grip alone or belong to other boost types.
- While the boost object is active (byte +16 of the object at kart +280), the turn drag is skipped (`0x80188d88`).
- The steering gains are pairs for high and low speed: 0.653 and 1.031 degrees per update normally, 1.106 and 1.146 in a drift. Another pair (0.716) applies under flags `0x800080`, which position tests set (hypothesis: water), not a boost.

**Checks on existing captures (observation, `drift-v1` to `drift-v7`).**
- Hold timer on the update of the release: 17 in 41 of 41 releases without a stage, 19 in 13 of 16 of stage 1, 17 in 5 of 5 of stage 2, 19 in 9 of 10 of stage 3. The four others read 17; the cause was not checked for each.
- Boost with the stick full: the speed gains 0.1235 per update below the cap and stays at 8.725 (`oE`, `oF`, `oG`), as with a neutral stick. v3 took off about 0.03 per update.
- Stick against a drift: the stored stick yaw agrees with the model within 0.005 degrees per update in 16 stretches, 728 updates, the longest 83.

**Changes, both in the release.** `release.hold_updates` is one value per stage (18, 20, 18, 20), and `boost.turn_drag_scale` is 0. Neither changes the slow turn of the path after a release.

**Metrics (v3 / v4). Every capture here is training data for v4, `drift-v7` included.**

| file | speed RMSE | position x | position z |
|---|---|---|---|
| `drift-eval4` | 0.4480 / 0.4479 | 6.298 / 6.269 | 9.267 / 9.234 |
| `drift-eval5` | 0.7554 / 0.7553 | 9.846 / 9.807 | 12.599 / 12.595 |
| `drift-stage` | 1.8563 / 1.8572 | 117.13 / 117.18 | 101.46 / 101.58 |

`drift-stage` is slightly worse; its runs cross the drop at z = 790. Tolerance verdicts do not change: `drift-eval5` 9 of 9, `drift-eval4` 9 of 9, `drift-eval3` 14 of 15, `drift-eval2` 6 of 9.

**Regression.** Of 36 scenario files, the 25 without a changed drift score identically. The workspace tests, `cargo fmt` and `clippy` pass.

**Viewer (not physics).** With both arrows down the last one pressed wins; before, the two cancelled to a neutral stick, which may be the first complaint (unconfirmed). The camera still turns 70% toward the travel in a drift and after a release. The operator compared it with two others (the chassis heading from the release on, and always the chassis heading) and kept it: switching at the release moves the camera suddenly, which they say the game does not do. This is a judgement by feel, not a measurement; the two others were removed. It speaks against the camera as the cause of the second complaint.

**Remaining discrepancies.** Every clean boosted release has a neutral stick for about its first 30 updates, so steering early in a boost is not validated. `tools/plans/drift-steer-v1.json` (`qA` to `qK`) records it, frozen with this model. The code suggests that a Mushroom also skips the turn drag; the Mushroom law is unchanged until `qK` is recorded.

**Assumptions.** The turn drag is also skipped in the boosts of stages 1 and 2 (the captures with the stick full show stage 3 only).

## Evaluation of drift model v4: steering in a boost (session `drift-v8`, 2026-12-30)

**Session.** `captures/suyu-discovery-fw225-drift-v8/` (ignored): a new Suyu launch, the operator present. Game 4.0.0, firmware 22.5.0, Stadium, 150cc Time Trial, Mario, standard kart and tyres, Super Glider. The kart object is at the same address (checked at the grid).

**Freeze.** Model v4 and `tools/plans/drift-steer-v1.json` were committed before the launch (HEAD `d6cc38d`). Nothing was tuned on this session. The course, character and kart are those of the training data.

**Data quality.** 11 plans, 12 recordings, no late key. The game stalled for about 1 s before the drift of `qH`, which moved the route into a wall 22 updates after the release; it was repeated as `qH2`. `qH` is kept and scored apart (`-stalled-`). `qF` and `qG` reach the grass 46 and 42 updates after the release.

**Tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units), press to release.** v4 10 of 10, v3 10 of 10; the stalled `qH` passes too. The hold against the drift for 2.6 s (`qI`, `qJ`) gives a path radius of 1354 and 1346 units, model 1336 and 1334.

**After the release** (this is what the session was for; the table above stops at the release). Largest error up to 45 updates, less where a contact ends the window; path and position count from the release. v3 / v4:

| run | boost, stick after the release | path (degrees) | position | speed |
|---|---|---|---|---|
| `qA` | stage 1, neutral | 1.0 / 1.0 | 3.1 / 3.1 | 0.10 / 0.10 |
| `qB` | stage 1, against | 2.1 / 1.4 | 12.0 / 6.3 | 0.60 / 0.31 |
| `qC` | stage 1, with | 1.9 / 1.0 | 12.1 / 3.3 | 0.77 / 0.25 |
| `qD` | stage 1, against after 0.25 s | 0.6 / 0.7 | 4.6 / 3.0 | 0.48 / 0.13 |
| `qE` | none, against | 0.6 / 0.6 | 0.7 / 0.7 | 0.08 / 0.08 |
| `qF` | stage 2, neutral | 2.8 / 1.7 | 8.8 / 5.4 | 0.08 / 0.09 |
| `qG` (40 updates) | stage 2, against | 2.6 / 1.3 | 11.4 / 7.7 | 0.58 / 0.29 |
| `qH2` | stage 1, mirrored, against | 2.7 / 2.0 | 9.1 / 5.2 | 0.48 / 0.54 |
| `qI` | long hold Right | 0.7 / 0.7 | 2.0 / 2.0 | 0.52 / 0.53 |
| `qJ` | long hold Left | 2.1 / 2.1 | 6.2 / 6.2 | 0.60 / 0.60 |

- **The slow turn after a boosted release is in the game.** In `qB`, full stick against the old drift from the release on: the path still turns 22 degrees the old way (model 20) and is only 3 degrees back after 40 updates (model 3), while the chassis turns 36 degrees (model 37). The grip law read in the code holds with the stick in use.
- **Both v4 changes hold on fresh data.** The speed errors of `qB`, `qC`, `qD` and `qG` fall by about half or more, which also covers stages 1 and 2 (an assumption of v4). The grip timer at the release is 2 updates longer for stage 1 (8 of 8 releases) than without a boost (`qE`) and for stage 2 (`qF`, `qG`).

**Regression.** No model change in this item.

**Remaining discrepancies.**
- At the boost cap with the kart still sliding, the total speed of the model is up to 0.3 too high (`qG` 9.00 against 8.71). Observation: the total speed of the game stays near the cap. Hypothesis: the game limits the whole movement, the model only its forward part.
- `qK`: steering at full stick while a Mushroom accelerates, the speed gains 0.355 per update on average, the model 0.326, so the model is up to 0.28 behind before the cap. At the cap both stay there. This agrees with the code reading that a Mushroom also skips the turn drag; one run, model unchanged.
- `qK` after the Mushroom, with the brake held: speed error up to 0.74. The boost ends under the brake, which the model does not treat. The cause was not looked at.
- A steering offset of 1 to 2 degrees exists before the drift in the stage 1 runs.

**Assumptions:** none added. Files: `experiments/mk8dx-4.0.0-drift-steer-*`. **From here on `qA` to `qK` are training data.**

**Correction (2026-12-30): the speed from rest in `qK` was a scoring mistake, not a model error.** The first version of this section said that the model was 1.2 per update too fast before the Mushroom. The reverse run-up of these plans ends on the grass (z above 2060), where the throttle gives half the road rate, and the scenario had been exported without `--surface-labels`, so the model ran on road. With the grass marked, the error when the Mushroom starts is 0.045 and at most 0.08 on the whole pull. The `-mushroom-` files were exported again; the reference values are unchanged.

The free runs of `drift-eval4` and `drift-eval5` (`-automatic-`) have the same fault. With the grass marked, the speed RMSE of the 8 runs falls from 0.40 to 0.44 down to 0.01 to 0.06, and position z from 25 to 36 units down to 2 to 6. Heading improves or stays in all but `nI` (2.68 to 3.18). Those files are left as they are. The drift windows are not affected: they are seeded at the hop, on the road. **Export free runs with `--surface-labels`.** The labels come from the speed residuals, but the course mesh agrees independently: the ground under the kart has code 134 up to 56 updates into the pull (z 2052), where the speed gain of the game doubles.

**New: mesh code 134 is grass too.** 134 is 6 + 128, and 2028 triangles have it against 163 with code 6. Observation: the grass law fits on it. Hypothesis: the low 5 bits are the surface and 128 is a flag. `tools/drift_scenarios.py --cut-grass` tests for 6 only, so it can miss grass; not changed yet.

## Drift model v5: the cap limits the whole movement (item 62, 2026-12-30)

**Question.** After a boosted release v4 is up to 0.5 too fast while the kart still slides at the boost cap: it caps the speed along the direction of motion and adds the lateral velocity on top.

**Reading of the code** (`main` build `2C336A9B...`, runtime addresses `0x801867e4` to `0x8018689c`). `kart+1080` is the largest of the throttle limit (`kart+1068`), the boost cap (`kart+1076`, 0 without a boost) and 7.6, and falls by at most 0.2 per update. When the component of the movement along the direction of motion is above it, the whole vector is scaled to that length. Only the step of the position is scaled: the stored speed and lateral velocity are not. Two flag tests can skip this or replace the cap; what sets them was not looked at.

**Checks on existing captures (observation, 126 runs of `drift-v3` to `drift-v8`, all training data).**
- The rule for `kart+1080` holds within 2e-7 on 99.9% of 171114 consecutive updates.
- A movement belongs to the velocity stored one update before. Where the component is above the cap by more than 0.005 (455 updates), the length of the recorded movement is the cap, with a median error of 0.0012 to 0.0016 for release boosts, boost panels and the falling cap alike.
- The boost cap is set for 33, 96 and 159 updates from the release on, the lengths of the model.

**Change.** `boost.movement_cap` in `models/mk8dx-4.0.0-drift.v5.json`, nothing else. Constants from the code, nothing fitted.

**Metrics (v4 / v5). Every capture here is training data for v5, `drift-v8` included.** On the 113 updates of 13 drifts that change, the median error of the movement length goes from 0.231 to 0.125, and the share within 0.05 from 2% to 31%.

| run | updates changed | median error of the movement length |
|---|---|---|
| `qH2` | 6 | 0.398 / 0.001 |
| `qI` | 2 | 0.502 / 0.003 |
| `qJ` | 10 | 0.357 / 0.002 |
| `gK` | 4 | 0.190 / 0.002 |
| `qA` | 6 | 0.152 / 0.004 |
| `qB` | 9 | 0.147 / 0.019 |
| `qG` | 16 | 0.423 / 0.238 |
| `pA`, `nB` | 13, 13 | 0.252 / 0.171, 0.238 / 0.172 |
| `qF`, `nA` | 12, 12 | 0.142 / 0.121, 0.151 / 0.119 |

| file | speed RMSE | position x | position z |
|---|---|---|---|
| `drift-steer` | 0.2008 / 0.1931 | 3.767 / 3.685 | 2.287 / 2.288 |
| `drift-release` | 1.1076 / 1.1000 | 14.231 / 14.185 | 57.779 / 57.716 |
| `drift-eval5` | 0.7553 / 0.7550 | 9.807 / 9.804 | 12.595 / 12.595 |
| `drift-eval4` | 0.4479 / 0.4476 | 6.269 / 6.267 | 9.234 / 9.235 |

Tolerance verdicts are identical: `drift-steer` 10 of 10, `drift-eval5` 9 of 9, `drift-eval4` 9 of 9, `drift-eval3` 14 of 15, `drift-eval2` 6 of 9. They stop at the release, before the cap acts. Headings do not change.

**Regression.** Of 41 scenario files, 39 can be scored: 10 with drifts change and 29 score identically. The two `lane-segments` files replay identically. The workspace tests, `cargo fmt` and `clippy` pass.

**Remaining discrepancies.** In `qF`, `qG`, `nA`, `nB` and `pA` most of the changed updates are still off by 0.1 or more, and `qG`, `nB` and `pA` end with errors above 4.5 (v4 the same). `qF` and `qG` reach the grass, which the model does not know in a drift (item 29); the causes in the other three were not checked for each. The ground laws need no cap for this: there the movement along the heading is the speed.

**Assumptions.** At the start of a hop the cap starts from the speed of the kart. A Mushroom that is still running holds the cap at its own; no capture of a drift covers that.

**Not evaluated on fresh data.** Commit v5 before recording the next session (item 72).

## Drift model v6: the laws of the code (items 66 to 70, 2026-12-30)

`models/mk8dx-4.0.0-drift.v6.json`, code `crates/kart-dynamics/src/drift.rs`, checks `tools/drift_rules_check.py`. The laws and constants are read in the code of `main` (build `2C336A9B...`, runtime addresses), one item at a time. **Every capture up to `drift-v8` is training data for v6; the checks of this section are not an evaluation.** The fresh session is a section of its own.

Experiments of all items: offline, the 2 KB memory blocks of `drift-v3` to `drift-v8` (126 runs) and the 41 scenario files of `experiments/`.

### The speed law in a drift (item 68)

**Reading of the code** (`0x80188d34`, `0x80190db8`). Per update, on the speed `s` along the direction of motion, in this order:

1. The turn drag, skipped while a boost runs: `0.002 s min(s q^2 / limit, 1)` in a drift with `h` while the filtered stick `q` is toward the drift, nothing with the stick away, always in an automatic drift, `0.004 s q^2` in the hop and after a release (the ground value).
2. Above the limit (or the cap of a boost): times 0.98.
3. The throttle: `min(k (limit - s), 0.085)` times the absolute cosine between the chassis and the velocity, at least 0.1. `k` is 0.015 in a drift with `h` and 0.0105 everywhere else.
4. The gain of a boost, up to its cap.

**Check against the captures** (`drift_rules_check.py speed`, one step from the stored values). Median difference to the stored speed: 1.6e-7 in a drift (7848 updates, 90% below 5e-7), 1.8e-7 in an automatic drift (721), 1.7e-7 in the hop (412), 1e-7 on the ground (22469). It also holds on grass, with half the limit (118 updates of drift, 2.3e-7). The 1% above 0.02 are explained for drifts on grass (reads during an update, see the second evaluation) and were not looked at one by one elsewhere.

**Change.** The law above for all phases of a drift. Five fitted constants are gone: `counter_gain`, `drag_stick_in`, `drag_stick_out`, `swing_drag` and `yaw_drag`. What they described is the cosine: a kart that slides more gains less.

**Metrics (v5 / this change).** Median over the drifts of each file, error of the length of the movement (RMSE) from the press to the release, and position error at the release:

| file | speed in the drift | position |
|---|---|---|
| `drift` | 0.0845 / 0.0528 | 9.8 / 6.0 |
| `drift-eval` | 0.0589 / 0.0477 | 8.1 / 9.4 |
| `drift-eval2` | 0.0363 / 0.0253 | 7.5 / 7.4 |
| `drift-eval3` | 0.0252 / 0.0142 | 3.9 / 3.3 |
| `drift-eval4` | 0.0581 / 0.0305 | 5.4 / 5.3 |
| `drift-eval5` | 0.0589 / 0.0413 | 4.0 / 3.5 |
| `drift-steer` | 0.0388 / 0.0251 | 5.3 / 4.7 |
| `drift-release` | 0.0593 / 0.0655 | 10.9 / 9.7 |

Worse: position in `drift-eval`, speed in `drift-release` (`mR1` 0.059 to 0.066; the four others improve). In `qA` the error past the hop goes from 0.02 to 0.05 down to 0.002 to 0.004. Headings change by 0.03 degrees or less, except `drift-stage` (heading RMSE 19.1 to 18.7).

**Regression.** Tolerance verdicts are identical: `drift-eval2` 6 of 9, `drift-eval3` 14 of 15, `drift-eval4` 9 of 9, `drift-eval5` 9 of 9, `drift-steer` 10 of 10. Of 41 scenario files 17 score identically; the 24 others hold drifts (or turns long enough for an automatic drift).

**Remaining discrepancies.** Single updates in the hop and at the ends of a boost are one update early or late, with errors of 0.05 to 0.2. During the boost of `qA` the model gains 0.0015 per update too much.

**Assumptions.** The brake in a drift still uses the ground law. The limit in the turn drag is the throttle limit.

### The turn rate of a long automatic drift (item 67)

**Reading of the code** (`0x80181740` to `0x80181780`). The rotation toward the drift grows by 0.000125 rad per update and is held at 0.012, so it stops growing after 96 updates. One flag selects another limit; what sets it was not looked at.

**Check against the captures** (`drift_rules_check.py automatic`). 790 updates of automatic drift; 57 of them, in `cL2` and `jB`, are past the limit. There the stored rotation is the limit to 1e-10; without it the rule is 0.000125 off per update. The stored yaw is the stick's part plus this rotation less the swing (median difference 5e-10).

**Change.** `automatic.yaw_max` = 0.012. v5 had no limit and turned about 10 degrees too far after 150 updates.

**Regression.** 40 of 41 scenario files score identically. The other is `drift-stage`: in `jA`, heading RMSE 30.8 to 22.8 and position 232 / 168 to 258 / 182. This says nothing about the law: `jA` hits a wall 100 updates before.

**Remaining discrepancies.** No existing free run tests the limit: `jB` touches a boost panel and `cL2` reaches the grass before the 97th update. The next session records one. **Assumptions:** none added.

### The stick sum of the hop (item 69)

**Reading of the code** (`0x801820f0`, `0x80180818`). `D+108` is a signed sum of the raw stick. At the press it is 4.5 toward a stick beyond 0.1, else 0; every later hop update adds 1 toward the stick (a half stick counts as a full one). The angle closes 5% of the distance to `0.2 sum` per update, at most 0.07 rad. The target is at most 0.8, times `0.3 + 0.7 s / s_min` below the lowest drift speed `s_min`. At the landing the sign of the sum is the direction. `h` is read only there: without it, or when too slow, the angle folds into the motion with the swing and the grip of a release.

**Check against the captures** (`drift_rules_check.py hop`, 126 runs).

| rule | updates | difference |
|---|---|---|
| sum at the press is 0 or 4.5 | 116 | 0 |
| sum per update is 0 or 1 | 1666 | 0 |
| angle | 1666 | median 4e-9 rad, 90% 3e-4, 99% 0.033 |
| direction is the sign of the sum | 112 | 0 |
| folded landing keeps 0.98 (all too slow, `h` held) | 8 | 2e-8 |

**Not seen in any capture, code only until the next session:** a stick reversed in the hop, and `h` let go in the hop.

**Change.** `hop.stick_sum_press`, `hop.stick_sum_step`, `hop.angle` and `angle.max_step`; `hop.direction_window_updates` is gone. v5 took the first deflection as the direction, always aimed at 0.8, and ended the hop when `h` went up.

**Metrics (before / after).** Heading RMSE, degrees: `pE` 1.07 / 0.79, `gH` 2.62 / 2.43 (better); `gI` 1.08 / 1.31, `nF` 0.32 / 0.37, `gJ` 28.0 / 28.6 (worse; `gJ` was far off already).

`gI` is the one recorded late stick, so its result was looked at. In the capture the stick acts one update before the key delay of the model. With the stick one update earlier (a diagnostic, not stored) the largest error falls from 3.3 to 1.9 degrees with the new law and from 2.7 to 1.3 with the old one. So the key timing explains most of the error, but in this run the new law still scores slightly worse in the free run although its angle is exact per update.

**Regression.** Tolerance verdicts are identical (6 of 9, 14 of 15, 9 of 9, 9 of 9, 10 of 10). 33 of 41 scenario files score identically.

**Remaining discrepancies.** The game lands after 14 updates (82 hops), 15 (36), 16 (2) or more (4); the model has one fixed length. **Assumptions.** A `h` pressed again in the hop counts at the landing like one held throughout.

### The grip after a plain hop (item 70)

**Reading of the code** (`0x80180c64` to `0x80180cd8`). A landing without a drift always takes the same path: the extra grip of 0.23, the swing and the fold of the angle. Only the hold differs: 18 updates with a stick sum, 2 with a sum of 0. So after a plain hop the kept part of the lateral speed is 0.98 for 2 updates, then falls by 0.005 per update back to 0.75 (46 updates).

**Check against captures** (`tools/plain_hop_check.py`, `drift-v1`, recorded before the code was read). The slip is the angle from the direction of travel to the chassis. RMSE over 60 updates from the landing, degrees, before / after:

| hop | first stick after `h` | slip RMSE |
|---|---|---|
| `dB` 2nd | 32 updates | 0.77 / 0.23 |
| `dF` 1st | 21 | 1.54 / 0.29 |
| `dF` 2nd | 25 | 1.19 / 0.65 |
| `dI` 2nd | 19 | 6.70 / 5.20 |

In `dF` the slip peaks at 4.8 degrees in the game, 5.0 in the model and 2.0 without the rule. `dF` had suggested the rule; `dB` and `dI` had not been looked at for it. These runs have no memory blocks, so the kept part itself is not checked here.

**Change.** `release.plain_hop_hold_updates` = 2; the landing without a direction no longer returns to the ground laws at once. No constant is fitted.

**Regression.** All 41 scenario files score identically: none holds a hop without a stick.

**Remaining discrepancies.** The heading RMSE of the same windows is slightly worse (`dB` 0.06 / 0.18, `dF` 0.13 / 0.18 and 1.63 / 1.89 degrees): after a hop the model takes the steering of the drift laws, which has no yaw delay. `dI` 2nd slips 11 degrees in the game; the rule gives 6 and the rest is unexplained. **Assumptions:** none added.

### Grass in a drift (item 66)

**Reading of the code** (`0x8018fd1c`, `0x80189d48`, `0x80188020`, `0x80188d34`). A counter (`kart+556`) gains 0.09 per update on grass and is 0 on the road and in the air. At 1, the 12th update, a drift with `h` ends without a boost. An automatic drift does not read it. Grass also changes:

- the throttle limit and the cap of a boost: times 0.5 (`kart+1084`);
- the speed above that limit, every gain of speed and the kept lateral velocity: times 0.98 (`kart+1092`);
- the grip (`kart+956`): 0.95 instead of 0.75. The grip moves to the value of the surface by 0.005 per update, up or down; after a drift it is that value plus 0.23, at most 1, and the part used is at most 0.99.

The lowest speed of a drift still uses the limit of the road.

**Check against the captures** (`drift_rules_check.py grass`, 126 runs).

| rule | updates | median difference |
|---|---|---|
| 0.5 and 0.98 on grass | 69421 | 2e-8 |
| counter in a drift | 118 | 4e-9 |
| no drift with `h` goes on at 1 | 9150 | 0 exceptions |
| grip on grass / on the road | 9232 / 32766 | 1e-8 / 0 |
| kept lateral velocity on grass / on the road | 4327 / 19566 | 8e-8 / 1.2e-7 |

Eight drifts with `h` and the throttle held ended with the counter at 1 (`cL1`, `cL3`, `cU1`, `cU2`, `mR4`, `kA`, `kB`, `kB2`). The TODO list said nine: `cT2` ended by its speed, with the counter at 0.45. Two automatic drifts went on past 1 (`cL2`, `cT1`) until they were too slow. In `mR1` a boost enters the grass: 8.648, then 4.362 one update later, which is the halved cap.

**Change.** `off_road`, `path.max_keep` and `release.keep_gain` in the model; `Input.surface` now reaches the drift laws. No constant is fitted. `drift_scenarios.py --surface` labels each update from `kart+1084`.

**Metrics.** New file `experiments/mk8dx-4.0.0-drift-grass-scenarios.v1.ndjson`: 13 drifts of `drift-v3` to `drift-v6` that reach grass, **in sample**. RMSE over 60 updates from the first one on grass, v5 with the same labels / now:

| run | speed | heading, degrees |
|---|---|---|
| `cL1` | 0.167 / 0.095 | 6.37 / 0.51 |
| `cL3` | 0.178 / 0.073 | 4.52 / 0.81 |
| `cU1` | 0.189 / 0.106 | 2.05 / 2.07 |
| `cU2` | 0.147 / 0.064 | 5.60 / 1.98 |
| `mR4` | 0.329 / 0.124 | 5.21 / 3.71 (5 off before the grass) |
| `kA` | 0.178 / 0.066 | 4.28 / 0.21 |
| `kB` | 0.162 / 0.061 | 4.83 / 0.24 |
| `cL2` (automatic) | 0.146 / 0.131 | 1.21 / 0.42 |
| `cT2` | 0.158 / 0.130 | 1.02 / 1.02 |
| `fG` | 0.145 / 0.085 | 0.53 / 0.53 |
| `cR1` | 0.476 / 0.279 | 7.57 / 7.58 (contact) |
| `mR2` | 1.690 / 1.227 | 6.30 / 6.32 (contact) |
| `jB` | 1.554 / 1.316 | 39.3 / 46.8 (already 55 off, a boost panel) |

These numbers are for all of v6, not for this item alone.

**Regression.** The 41 older scenario files score identically (none labels a surface in a drift), and the tolerance verdicts too.

**Remaining discrepancies.** The labels and the movement can be one update apart, which gives speed errors of about 0.12 while the speed falls. **Assumptions.** A drift that starts on grass counts from the update after the landing (no landing on grass is recorded). A hop that starts on grass has the grip of grass from the start. After a drift that ends on grass the model stays in the drift laws until the kart is back on the road, because the ground laws have the grip of the road only; a kart that never drifted keeps those. Dirt, sand and the other surfaces were not looked at, only grass.

## Evaluation of drift model v6 in a new session (2026-12-30)

**Experiments.** `captures/suyu-discovery-fw225-drift-v9` (local): a new launch of game 4.0.0, `main` `2C336A9B...`, firmware 22.5.0, 15 runs with memory blocks. The model was frozen in `a5b5ee2`, and the plans, the expected outcomes and the pass criteria (`tools/plans/make_drift_eval6_plans.py`) were committed in `4c7408f` before the launch. Every run is reported.

**Outcomes that came from the code only.** All as predicted:

| runs | prediction | in the game |
|---|---|---|
| `sA`, `sA2`, `sB` | `h` let go in the hop: no drift, a fold at the landing | sum 18.5 to 19.5, no drift, keep 0.98, hold 18, swing 0.012 times the angle |
| `sC` | Left 0.05 s, then Right: drifts Right | sum -4.5 to +4.5, drifts Right |
| `sC2` | Right 0.05 s, then Left: drifts Left | sum 4.5 to -5.5, drifts Left |
| `sD` | Right first, Left at the landing: drifts Right | sum 9.5, drifts Right |
| `sF`, `sG` | plain hop: the grip loss with a hold of 2 | keep 0.98, hold 2 |
| `sH` | the drift ends at the 12th update on grass in a row | ends with the counter at 1, no boost |
| `sK` | a boost that enters grass is held at half its cap | speed error on grass 1.28 (v5) / 0.18 (v6) |

**Rules, one step from the stored values** (criterion: median below 1e-5; met by all). Speed 1.3e-7 to 2e-7 in every state of a drift, automatic rotation 2e-10 and its limit 1e-10 (15 updates past it, all in `sJ`; 1.3e-4 without the limit), hop angle 2e-9, grass counter 3e-8, grip 1e-8, kept lateral velocity 1.3e-7.

**Free runs** (`experiments/mk8dx-4.0.0-drift-eval6-scenarios.v1.ndjson`, held out, 13 windows).

| | v5 | v6 |
|---|---|---|
| windows within the tolerances | 10 of 13 | **13 of 13** |
| largest heading error, `sC` / `sC2`, degrees | 91.4 / 57.8 | 2.7 / 3.2 |
| speed error in the drift, median RMSE | 0.031 | 0.027 |
| speed error in the 45 updates after the release, median RMSE | 0.152 | 0.015 |
| slip after a plain hop, `sF` / `sG`, RMSE in degrees | 2.37 / 1.12 | 0.28 / 0.29 |

Worse than v5: `sH`, largest heading error 0.5 / 0.9 degrees and position 3.8 / 6.3; `sI`, speed in the drift 0.295 / 0.328.

**One assumption was wrong.** `sI` lands on grass. The model starts the grass counter after the landing, but the stored counter was already at 0.54 there: the kart rose onto the infield, touched it 6 updates before the hop ended, and the counter ran. The drift ended 6 updates after the landing instead of 12. The window still passes the tolerances (radius 14% off). `cT1` and `cT2` of `drift-v4` show the usual case: over grass the game stores the road from the 7th update of a hop to the landing, and the counter starts on the update after it.

**Not tested.** `sJ2` drove over a boost panel and started no automatic drift. In `sJ` the limit of the rotation was reached at the edge of the grass, so no free run tests it on the road.

### Correction after the evaluation: grass touched in the hop

**Change.** The grass counter of drift model v6 also runs in a hop when the surface input is grass, and a landing with the counter at 1 starts no drift. `Input.surface` is now defined as what the game stores: the road while the kart is in the air. No constant changes. `drift-v9` is training data for this change.

**Metrics.** `sI`, 60 updates from the first one on grass, before / after: speed RMSE 0.344 / 0.072, heading 2.22 / 1.04 degrees, largest position error 26.7 / 7.4. **In sample.**

**Regression.** The 41 older scenario files, the grass file and the automatic file of `drift-v9` score identically; in the drift file of `drift-v9` only `sI` changes.

## Second evaluation of drift model v6 (2026-12-30)

**Experiments.** `captures/suyu-discovery-fw225-drift-v10` (local): a new launch of game 4.0.0, `main` `2C336A9B...`, firmware 22.5.0, 6 runs with memory blocks. The model was frozen in `ee7fb59` and the plans (`tools/plans/make_drift_eval7_plans.py`) in `e4b4855`, both before the launch. Every run is reported. Scenarios: `experiments/mk8dx-4.0.0-drift-eval7-scenarios.v1.ndjson` and `...-eval7-automatic-scenarios.v1.ndjson`, held out.

**Hops at the edge of the grass** (`tA` to `tD`). The four drifts ended with the stored counter at 1, 9 to 12 updates after the landing. The counter runs during the hop in `tA` and `tC`.

| run | stored counter at the landing / model | end, updates after `h` / model | speed RMSE on grass: v6 before the correction / v6 |
|---|---|---|---|
| `tA` | 0.09 / 0.18 | 26 / 25 | 0.139 / 0.062 |
| `tB` | 0 / 0 | 27 / 27 | 0.075 / 0.075 |
| `tC` | 0.27 / 0.36 | 24 / 23 | 0.215 / 0.072 |
| `tD` | 0 / 0 | 27 / 27 | 0.090 / 0.096 |

Windows within the tolerances: v5 1 of 4, v6 **4 of 4** (also 4 of 4 before the correction). The correction makes the heading RMSE of `tA` and `tC` slightly worse (0.19 / 0.88 and 0.40 / 0.66 degrees): the drift now ends one update early there instead of late.

**The limit of the automatic rotation** (`tE`, `tE2`). The stored rotation stays at 0.012 for 80 updates, most of them on the road (difference 1e-10; 1.3e-4 per update without the limit). Free run, from the first update on grass after about 185 updates of turn, v5 / v6: heading RMSE 5.16 / 0.27 degrees in `tE` and 6.41 / 2.19 in `tE2`.

**Rules, one step.** All medians are below 1e-5 again (largest 2.2e-7).

**Remaining discrepancies.** 17 updates of drift on grass over all sessions miss the speed rule by about 0.1. In each the position and the speed are still those of the update before: the block was read during an update, so these are reading artefacts. The model takes 15 updates from `h` to the landing; the game takes 14 or 15.

## Evaluation of drift model v6 at the speed limit and in the first corner (item 73, session `drift-v11`, 2026-12-30)

**Question.** The operator found that the viewer turns too much at higher speed, compared with real hardware (Mario Kart Stadium, 150cc, Mario, standard kart and wheels, stick held fully, no Mushroom).

**Experiments.** `captures/suyu-discovery-fw225-drift-v11` (local): a new launch of game 4.0.0, `main` `2C336A9B...`, firmware 22.5.0, 14 runs with memory blocks. Model v6 and the plans (`tools/plans/make_drift_speed_plans.py`, commit `a0ac546`) were frozen before the launch. Every run is reported, all held out. Scenarios: `experiments/mk8dx-4.0.0-drift-speed-scenarios.v1.ndjson`. No model change.

**Result: the heading follows the game at the limit and in the corner.** The turn is counted from update 19 to 75 after the press, or to the release if it is earlier. The game ran at 82 to 99% of 60 Hz during the drifts, so the holds are shorter than planned (61 to 73 updates for the planned 75); the free run uses the inputs of each game update.

| run | speed at the press | turn, game / model | position error | verdict of `drift_perception.py` |
|---|---|---|---|---|
| `xA` | 7.69 | 42.0 / 41.8 | 1.1 | pass |
| `xA2` | 7.72 | 51.1 / 52.5 | 8.0 | fail (timing) |
| `xB` | 7.70 | 50.2 / 49.8 | 1.8 | fail (timing) |
| `xC` | 7.71 | 29.8 / 31.2 | 6.0 | pass |
| `xD` | 7.71 | 30.5 / 31.1 | 4.3 | pass |
| `xE` | 7.73 | 1.2 / 2.7 | 1.1 | pass |
| `xF` | 7.77 | 56.5 / 57.9 | 8.9 | pass |
| `xG` | 7.42 | 54.3 / 53.9 | 1.4 | pass |
| `xH` | 7.40 | 53.3 / 53.9 | 3.4 | pass |
| `xK` (corner) | 7.80 | 62.3 / 62.0 | 16.6 | pass |
| `xK2` (corner) | 7.79 | 62.4 / 62.0 | 25.2 | pass |
| `xL` (corner) | 7.80 | 35.0 / 35.5 | 13.0 | pass |
| `xI` (Mushroom) | 9.35 | 48.6 / 48.5 | 84.8 | exploratory |
| `xJ` (Mushroom) | 9.39 | 48.1 / 49.8 | 88.3 | exploratory |

- **The two failures** are the stage 1 time only (6.0 and 5.4 updates early against 4). `charge_report.py` turns host seconds into updates at 60 Hz, which is wrong when the game runs slower. The stored charge follows its rule without a difference (checked on `xB`, not on `xA2`).
- **Rules, one step.** Medians below 1e-5 (speed 1.8e-7, hop 3.9e-9). The stored yaw terms follow their rules to 4e-9 in the six runs checked.

**Remaining discrepancies.** (a) A Mushroom running at the hop goes on in the game: the radius is 415 to 420 against 360 in the model. (b) In the corner the game is faster at the release (`xK2` 7.58 against 7.00, `xK` 7.27 against 7.04). The cause is coins on the road, which the scenarios do not hold: the stored throttle limit (`kart+1056`) steps from 7.825 to 7.875 about 30 updates after the press in `xK`, `xK2` and `xL`, and to 7.925 about 75 after it in `xK2`, and the speed rises by about 0.3 within 10 updates of each step. It stays 7.825 in `xB` on the straight. The position error (13 to 25 units) follows from it; the heading does not change. (c) The report of the operator is not explained by the drift law under these conditions. Not tested: coins, a drift during a mini-turbo, hops or drifts that leave the ground, the settings and the version of the console, and the view of the viewer.

**Assumptions:** none added. **From here on `drift-v11` is training data.**

## Evaluation of drift model v6: a boosted release with the stick kept toward the drift (item 77, session `drift-v12`, 2026-12-30)

**Question.** The operator, in `kart-racer` against real hardware: drift to one side at full speed, release with a boost, keep the stick on that side; it is harder to steer than in the real game.

**Experiments.** `captures/suyu-discovery-fw225-drift-v12` (local): a new launch of game 4.0.0, `main` `2C336A9B...`, firmware 22.5.0, Stadium, 150cc, Mario, standard parts. Model v6 was not changed. The first plans (`a94ebdf`) gave one run, `yA`, that touched a wall in the hop and has no boosted release; the routes were replaced (`b7c3042`) before anything else was recorded, with the same criteria. Then 8 runs, all held out and all listed. `zBc` and `zDc` repeat `zB` and `zD` with a video.

**Turn since the last update with `h`, degrees toward the drift, game / frozen prediction** (`zE`: since the stick goes in). The turn is judged up to the first contact or grass.

| run | after 15 | 30 | 45 | 60 | 90 | ends |
|---|---|---|---|---|---|---|
| `zA2` nose | 7.1 / 6.4 | 14.6 / 14.1 | | | | wall at 42 |
| `zA2` path | 21.6 / 21.8 | 42.5 / 43.3 | | | | |
| `zB` nose | 7.2 / 6.4 | 14.9 / 14.0 | 23.9 / 23.0 | 33.6 / 32.4 | 59.7 / 59.5 | |
| `zB` path | 21.2 / 21.6 | 41.7 / 43.0 | 65.1 / 66.0 | 80.6 / 80.6 | 101.6 / 101.8 | |
| `zB2` nose | 7.3 / 6.4 | 14.9 / 14.0 | 24.0 / 23.0 | 33.7 / 32.4 | 59.8 / 59.5 | |
| `zB2` path | 21.3 / 21.6 | 41.7 / 43.0 | 65.1 / 66.0 | 80.6 / 80.6 | 101.7 / 101.8 | |
| `zC` (stage 2) nose | 7.2 / 6.7 | 14.5 / 14.3 | | | | contact or grass at 34 |
| `zC` path | 21.3 / 21.5 | 45.3 / 46.3 | | | | |
| `zC2` (stage 2) nose | 7.1 / 6.7 | | | | | contact or grass at 27 |
| `zC2` path | 21.0 / 21.5 | | | | | |
| `zD` (neutral after) nose | -2.9 / -4.2 | -5.0 / -6.4 | -5.8 / -7.3 | -6.0 / -7.6 | -6.0 / -7.7 | |
| `zD` path | 19.5 / 19.4 | 32.9 / 32.9 | 42.2 / 41.8 | 44.2 / 43.4 | 44.1 / 43.4 | |
| `zE` (no drift) nose | 8.8 / 9.4 | 18.6 / 19.3 | 29.1 / 29.4 | 46.1 / 44.9 | 80.9 / 79.6 | |
| `zE` path | 6.9 / 7.5 | 16.6 / 17.3 | 26.7 / 27.4 | 37.6 / 38.1 | 64.2 / 63.8 | |

**Result: all judged values are inside the criteria.** The largest difference is 1.7 degrees. The stored stick yaw at full stick is 0.6532 degrees per update in the boost above speed 7.4, the ground gain of the model. `zA` is not judged: it brushed a wall in the drift, 50 updates before the release (speed 7.4 to 6.4, grip to 0.995). Its path is 4.1 degrees over the prediction at 30 and 45 updates, which would fail.

**The stiffness exists in the game.** The nose turns 1.4 degrees per update in the drift and about 0.5 after the release. In the first 30 updates of the boost a held stick turns it less than a plain turn does (14.9 against 18.6).

**View (exploratory, no criterion was written before).** The far background in the video of `zDc` and `zBc` was tracked to get the yaw of the camera; the scale (11.4 pixels per degree) comes from `zDc`, where the total turn must be that of the kart. The camera rule of `kart-racer` (70% toward the travel, 6 per second), driven by the recorded motion, is 3.2 degrees RMS from it in `zDc` and 3.8 in `zBc`. A fit on `zDc` alone (80%, 15 per second) is worse on `zBc` (6.0). There is no evidence for changing it. Parallax and the delay of the video are not corrected. The scale suggests a wider view in the game (about 58 degrees vertical on this estimate) than the default of Bevy that `kart-racer` uses (45): a hypothesis, to be measured on its own.

**Remaining discrepancies.** Not covered: stage 3, stage 2 after 34 updates, a release from a stick that is not full, a real console and controller. `kart-racer` was compared through the model, not by recording its window.

**Regression.** No model change. **Assumptions:** none added. **From here on `drift-v12` is training data.**

**Driven by hand (session `drift-v14`, 2026-12-31).** The operator drove Stadium in Suyu with a Switch Pro Controller for four minutes (`captures/suyu-discovery-fw225-drift-v14`, local; the pad was logged through evdev). Their judgement: it looks close to the simulation. The recorded pad inputs were run through the kart of `kart-racer` (flat road) from 5 updates before each hop. Of 15 drifts that ended with a charge of 244 or more, 13 were releases, stages 1 to 3, most with the stick held against the old drift. After those, up to the first contact, the nose is within 2.8 degrees of the game and the path within 3.1 at 15, 30 and 45 updates. The input delay, 17 ms, was the best of four values tried on these runs, so this is not a fully held-out result. In the other two (199.7 s, 203.8 s) `h` was still down: a contact ended the drift. The angle built up before the release differs more, up to 10 degrees in one run (178.1 s); not looked into (slopes, contacts and partial stick are possible). The stored stick yaw in a boost is 0.6532 again (653 updates). `drift-v13` holds no driving: the pad was not mapped.

## Boost panels in the captures already recorded (item 78, 2027-01-02)

**Question.** What does a boost panel do in the runs that already reach one? They were driven for other questions, many in a drift or a drift boost, so what follows is a **prediction** to test in a new session, not an evaluation.

**Experiments.** Offline, `tools/panel_contacts.py` on `kA2`, `kC`, `kD`, `jB`, `nK`, `oA` to `oD`, `oG`, `gJ` (`drift-v6`) and `sJ2` (`drift-v9`), one sample per game update. Game 4.0.0, `main` build `2C336A9B...`, Mario Kart Stadium, 150cc Time Trial, Mario, standard kart, tyres and glider.

**Fields (offsets from the kart object).** The boost object (`kart+280` holds a pointer to it, `0x216372E308` in these sessions) is outside the recorded 2 KB block, so **no boost timer was recorded**. The block does hold: +564 the surface code of the ground under the kart (kept while airborne), +524 the ground flag, +908 the boost gain of the update, +1068 the base speed limit, +1076 the boosted limit (0 without a boost). The names are interpretations, supported by how they move below.

**Observations.** "Updates after" counts from the last grounded contact with code 10 to the last update with the 1.2 limit, both included.

| capture | entry speed | first step | first step minus 0.35 and the throttle law | updates after | first fall | at the end |
|---|---|---|---|---|---|---|
| `kA2` first | 6.402 | 0.364 | -0.001 | 60 | -0.225 | road ahead of grass |
| `kA2` second | 4.209 | 0.388 | 0.000 | 60 | (wall before) | |
| `kC` | 3.779 | 0.393 | 0.000 | 60 | -0.206 | drift |
| `kD` | 3.874 | 0.392 | 0.000 | 60 | -0.206 | drift |
| `jB` | 5.768 | 0.371 | -0.001 | 60 | -0.206 | airborne |
| `nK` | 4.972 | 0.378 | -0.002 | 60 | -0.188 | airborne |
| `gJ` | 3.621 | 0.393 | -0.002 | 60 | -0.280 | airborne |
| `sJ2` | 3.538 | 0.395 | 0.000 | 60 | -0.278 | airborne |
| `oA` to `oD`, `oG` | 8.725 (in a mini-turbo) | 0.350 | gain alone (above the limit) | 60 | mixed | mostly airborne |

- **Trigger.** The limit and the gain change on the first update on which the game's own code reads 10 with the ground flag set (14 of 14). The mesh triangle under the kart position shows code 10 on the same update or one later. In `kD` and `oC` it never does: the panel was grazed, so **the ground point the game tests is not the kart position**.
- **Gain and cap.** 0.35 per update on top of the throttle step (the Mushroom measured 0.3504), and alone above the base limit. The limit is 1.2 times the base one, coins included (`sJ2`: 9.45 with one coin).
- **Duration.** 60 updates after the last grounded contact, in all 14 (by rows; the clock reads 59 in `gJ` and `sJ2`). So a contact restarts the timer on every update. The second pass of `kC` over a panel was airborne and did not restart it. No run enters a second panel while the boost of the first runs.
- **End.** No run ends a panel boost on plain road going straight, so the fall is **not measured**. In a drift the first fall is 0.206 per update.

**Predictions for the controlled runs.** The panel is not the Mushroom's boost with other values: the same gain and cap, **60 updates instead of 90**, counted from the last contact instead of a use.

**Remaining discrepancies.** The shape of the end, a second panel during a boost, a Mushroom with a panel, entry at rest, reverse and braking. **Assumptions:** none (no model change). From here on these captures count as training data for the panel boost.

## Boost panels on the Stadium (item 79, 2027-01-02)

**Question.** Where are the panels, and which can be crossed straight?

**Experiments.** Offline, `tools/panel_map.py` on the local collision mesh (`course_geometry.py`). A panel is a connected group of triangles with surface code 10 (low 5 bits of the attribute). Only attribute 10 exists: there is no 138, and 47 triangles make **six panels**. Headings are in degrees, 0 toward -z (the way the kart faces on the grid), 90 toward +x.

| panel | where | centre x, z | y | triangles | across x along the road | heading along the road |
|---|---|---|---|---|---|---|
| `P1` | first bend, last before the grid | 557, 1311 | 1029 to 1060 | 5 | 135 x 79 | 347 |
| `P2` | first bend, middle | 522, 1673 | 1038 to 1070 | 4 | 131 x 81 | 22 |
| `P3` | first bend, first | 275, 1945 | 1019 to 1046 | 4 | 130 x 81 | 62 |
| `P4` | far bend | 2539, -951 | 1010 to 1064 | 12 | 176 x 100 | 55 |
| `P5` | far bend | 2764, -1446 | 1038 to 1101 | 10 | 154 x 100 | 0 |
| `P6` | far bend | 2538, -1939 | 1010 to 1066 | 12 | 186 x 100 | 305 |

The long side of the rectangle lies across the road; the headings take the racing direction (from a map of the mesh, not from the game). All six panels are on the outer side of a bend, so **no panel has a long straight run on both sides**. Straight runs on road through the centre, with 30 units of road to both sides:

| panel | longest straight line | longest straight run-up with 300 units after |
|---|---|---|
| `P1` | heading 158 (toward the bend): 1360 before, 132 after; crossed the other way, 132 before and **1360 after** | heading 346: 196 before |
| `P2` | heading 164: 1692 before, 68 after; crossed the other way, **1692 after** | heading 16: 156 before |
| `P3` | heading 173: 1916 before, 60 after | heading 248: 164 before |
| `P4` to `P6` | 1240 to 1336 before (far from the grid) | 220 to 252 before |

**Choice.** `P1`: it can be crossed toward the grid with a long straight road after it, so the whole boost and its end are on road with a neutral stick, and it is the nearest panel. The approach comes round the bend and the stick is released before the panel. The check panel is `P2` (also a long run-out, short run-up); `P2` then `P1` are 366 units apart, about 40 updates at the boost cap, for the second panel during a boost.

**Remaining discrepancies.** The lines are geometry only: walls and what a kart can steer are not checked. **Assumptions:** the code tests the surface code and the ground flag only (item 80), so the direction of crossing is taken not to matter; a controlled run has to confirm it.

## Boost panels in the code (item 80, 2027-01-02)

**Question.** What is the path from surface code 10 to a boost, and with which values?

**Experiments.** Reading the local decompile (4.0.0, `main` build `2C336A9B...`, runtime base `0x80004000`). Only addresses, offsets and constants are recorded here. The field names are interpretations. `kart` is the kart physics object, `boost` the object `kart+280` points to.

### Trigger

The ground update (`0x8018edc0`) asks for a boost when the ground flag (`kart+524`) is set and the surface code (`kart+564`) is 10: `0x8018ef50` to `0x8018ef6c` call `0x8017e830(boost, type 0x20, 1)`. It does so **on every such update**. The request is dropped when `[[boost+8]+460] & 0x40200000` is not zero (flags of the vehicle, not decoded). Another type `0x20` request (`0x8018f718`) and a type `0x200` one (`0x8018f9fc`) come from conditions that were not traced.

Surface code 10 has no case of its own in the surface factor switch, so a panel drives like road.

### Timers

Boost start (`0x8017e870`) gives each type a duration and a slot:

| type | what | duration, updates | slot |
|---|---|---|---|
| `0x1` | Mushroom | 90 (matches the measurement) | 11 |
| `0x20` | boost panel (`0x8017ea40`) | **60** | 10 |
| `0x4`, `0x8`, `0x10` | mini-turbos | `boost+144`, `+156`, `+168` | 3 to 5 |

Each slot has its own countdown (`boost+28+4*slot`), raised to the new duration by a request and never lowered, and decremented once per update (`0x8017e30c`). The **current slot** (`boost+124`) is the highest one still running; when none is, the active byte `boost+16` is cleared. So:

- a panel restarts its timer to 60 on every update on the panel, and the 60 updates count from the last one;
- a panel during a Mushroom runs underneath it (slot 10 below 11): the Mushroom keeps its values, and the boost ends when the later of the two ends;
- a panel has priority over every mini-turbo, and its 1.2 cap then replaces the lower one.

### Gain and cap

The parameters of the current slot (`0x8017e61c`) for slots 10 and 11 are the same code (`0x8017e694`): gain **0.35** (an immediate) and cap factor `boost+192`, which the constructor of the object sets to **1.2** (`0x8017e144` to `0x8017e168`). Speed class 3 replaces it with 1.1 (`0x801857dc`); the four classes of that switch are taken to be 50cc to 200cc. **None of the panel values comes from a `Common/Mush` table.**

Each update, while a boost is active and the cap factor is above 1 (`0x801877e4` to `0x80187844`): `kart+1076 = max(kart+1068, 7.6) * cap` and `kart+908 = gain`. Without a boost both are 0.

### Speed update

In `0x80188d34` (`s` is `kart+892`):

1. While boosting, `s < -4` is multiplied by 0.95.
2. If `s` is above both the base and the boosted limit, it is multiplied by **0.98** (`0x80188dcc`). This also happens without a boost.
3. The engine step is added (`0x80184bc0`).
4. While `kart+908 > 0`: `s = min(s + gain * kart+1092, kart+1076 * kart+1084)`, reduced by `1 - kart+544` when that is positive.

While a slot above 8 is active (panel, Mushroom), the ground update sets the surface factors `kart+1084` to `+1100` to 1 (`0x8018ef10` to `0x8018ef4c`), so **a panel boost is not slowed by grass**. `kA2` agrees: it holds 9.39 on surface code 6 until the timer ends.

**End.** No value depends on the type of the boost that ended. With `kart+1076` back to 0, step 2 and the engine step bring the speed back. The measured fall of a straight-road Mushroom, about 0.2 per update, is steeper in its later updates than step 2 alone gives: the rest is in the engine step (`0x80184408`, from an acceleration vector), **which was not traced**.

**Remaining discrepancies.** The untraced part of the fall, the two other callers, the flags that drop a request. **Assumptions:** none (no model change).

## Boost panels: prediction before recording (item 81, 2027-01-02)

Written before any controlled panel run exists. Its sources are the 14 contacts of item 78 (**in-sample from now on**) and the code of item 80. Conditions: Mario, standard equipment, zero coins, 150cc Time Trial on the Stadium, throttle held, flat road. `v` is the speed (`kart+892`), one value per update; a *contact update* is one with the ground flag set and surface code 10.

### What is predicted

| | prediction |
|---|---|
| start | on the first contact update, with no delay; that update already has the boosted step |
| step | `v = min(v + 0.0105 (7.825 - v) + 0.35, 9.390)` |
| end | the contact update `c` that was last gets boosted updates up to `c + 59`; `c + 60` is the first without |
| a pass of `n` contact updates | `n + 59` boosted updates in all |
| second panel before the end | same rule from its last contact; the speed stays at 9.390 in between |
| panel during a Mushroom | nothing changes unless `c + 59` is after the Mushroom's end: then it lasts until `c + 59` |
| Mushroom during a panel boost | starts as usual (90 updates, 2 input rows after the key); the gain stays 0.35, not 0.70 |
| fall afterwards | as the Mushroom's on the same road: about 0.2 per update down to about 7.675, then the throttle law |
| with coins | cap `1.2 (7.825 + 0.05 coins)` |

Fields, if the boost object is recorded too (follow the pointer at `kart+280` in that session): `boost+16` is 1 while boosting, `boost+124` is 10 (11 with a Mushroom), `boost+68` (the panel's timer, slot 10) is at its top value, 60 or 59 depending on the order within the update, on every contact update and then falls by 1 per update, `boost+192` is 1.2.

### What would reject it

**The hypothesis that a panel boost is the Mushroom's boost** (90 updates, 2-row delay) is rejected if the first update without boost is `c + 60` and not 90 after the start. The 14 contacts of item 78 already say so; the controlled runs are the first fresh check.

The prediction above is rejected, part by part, by any of these:

- a rising step more than 0.02 from the formula, on straight flat road with a neutral stick;
- a plateau more than 0.005 from 9.390 at zero coins;
- a first update without boost more than 1 update from `c + 60`, which includes a timer that runs from the *first* contact (staying on the panel not restarting it);
- a start more than 1 update from the first contact update read in the same capture;
- a boost from a second panel or a Mushroom that does not end at the later of the two ends;
- a fall that differs from a Mushroom's, recorded in the same session on the same road, by more than 0.1 at any of its first 10 updates.

### Not predicted

The mesh under the kart position is **not** the contact: the code tests a ground point that can be an update ahead of it, or reach a panel the position never goes over (item 78). A model fed from the mesh can therefore start one update late. Braking, reverse, a released throttle, drifts, drops and other racers are outside this prediction.

## Boost panels: controlled runs (item 82, session panel-v1, 2027-01-02)

**Question.** Does the prediction of item 81 hold in runs made for it?

**Experiments.** `captures/suyu-discovery-fw225-panel-v1`, one Suyu launch, game 4.0.0, `main` build `2C336A9B...`, 150cc Time Trial on the Stadium, Mario, standard equipment, no coins. The prediction was committed before the launch (`afe2677`). Keys were sent by the one approved driver.

- **Driving.** A new *follow* phase of `tools/steering_plan.py` reads the position, heading and speed (read-only) and steers along a path, with a neutral stick and the throttle down around each panel. Plans: `tools/plans/make_panel_plans.py`. The paths were changed between runs; the `.controls.ndjson` of each run holds the path it drove.
- **Recording.** One block per sample as before, plus the boost object, which the kart's pointer at `kart+280` gave as `0x216372E308` (the address of the old sessions; `boost+192` read 1.2 at rest): `block_capture.py --also 0x216372E300:256`. **The timers are now read, not inferred.**
- **Routes.** `P1` is crossed from the grid side after a U-turn (a long straight run-up, against the race direction), or from the bend side in the race direction (two panels). The Stadium's coins are object 1018 of `course_muunt`; several lie beside the panels. A raised block by `P1` is a drop in the race direction and a wall the other way.

| scenario | runs | entry speed | updates on the panel | boosted updates | what ended it |
|---|---|---|---|---|---|
| from near rest | `restA`, `restB` | 1.80, 1.73 | 17, 17 | 76, 76 | panel |
| medium | `medA`, `medB` | 5.60, 5.66 | 12, 11 | 71, 70 | panel |
| near the limit (after an expired Mushroom) | `limitD`, `limitE` | 7.08, 7.04 | 7, 7 | 66, 66 | panel |
| from near rest on `P2` | `twoB` | 1.53 | 19 | 78 | panel |
| `P2`, then `P1` during the boost | `twoC` | 1.46 | 19 and 2 (54 updates apart) | 115 | second panel |
| Mushroom just before the panel | `mlateA` | | 9 | 90 | Mushroom |
| Mushroom during the panel boost | `mafterA` | 5.67 | 11 | 116 | Mushroom |
| Mushroom well before the panel | `mearlyB`, `mearlyE`, `mearlyF` | | 2, 9, 9 | 107, 145, 143 | panel |
| Mushroom alone | `ctrlB`, `ctrlC`, `fallM` | | | 90 | Mushroom |
| panel, then a neutral stick to the end | `fallP` | | 20 | 79 | panel |

Notes on single runs: `mearlyB` picked up a coin 15 updates after the contact (the timer is not affected); `mearlyE` and `mearlyF` crossed `P2` with the stick held to one side (it does not change a boosted step). Left out: `probe1` to `probe4` (trial routes), `twoA`, `mearlyA`, `mearlyD`, `mearlyG` (missed the intended panel or hit a wall), `limitA` to `limitC`, `mearlyC` and `southA` (a coin; their boosts end by the rule too), `ctrlA` (the Mushroom was not used).

**Results against the prediction** (`tools/panel_contacts.py --run DIR LABEL...`)

| predicted | measured | |
|---|---|---|
| starts on the first contact update, no delay | every panel boost | holds |
| step `v + 0.0105 (7.825 - v) + 0.35` | 91 steps below 7.825, largest error 0.00001; 25 above it, 0.012 | holds, with one correction below |
| plateau 9.390 | 9.3900 (9.4500 with a coin) | holds |
| last boosted update is `c + 59` | every panel-ended boost, by rows (the host clock is off by 1 in `twoC`) | holds |
| a second panel restarts the timer | `twoC`: 55 + 59 = 114, the last boosted update | holds |
| with a Mushroom the later end wins, gain stays 0.35 | `mlateA`, `mafterA` (Mushroom), `mearlyB`, `E`, `F` (panel) | holds |
| `boost+68` top value while on the panel, then down by 1 | **59** on every contact update, 0 on the last boosted one | holds |
| the fall is a Mushroom's, within 0.1 for 10 updates | `fallP`, `limitE` and `fallM`, neutral stick: **equal to 4 decimals** (9.2022, 9.0182, 8.8378, 8.6610, 8.4878, 8.3181, 8.1517, 7.9887, 7.8289, 7.6739) | holds |

The hypothesis that the panel's boost is the Mushroom's (90 updates, 2-row delay) is **rejected**: same gain and cap, but 60 updates counted from the last contact, from the first contact update on.

**Observations beyond the prediction**

- **Above the base limit the throttle adds nothing** during a boost (the step is 0.35, not 0.35 minus a little). The formula should take `max(0, 0.0105 (7.825 - v))`.
- A Mushroom is asked for on one update and acts from the next (90 boosted updates after it); a panel acts on the update that asks for it (60 with that one).
- The fall after a boost depends on the ground and the stick, not on the boost: about 0.4 per update on surface code 6 in `mlateA`, equal to `kA2` of an older session.
- The kart turns much less at the boost cap than below it, so a line through two panels has to be set up before the first.

**Remaining discrepancies.** The part of the fall that is not traced (item 80). On straight flat road at constant speed two updates can read the same movement and are merged into one row (`fallM`). **Assumptions:** none (no model change). All these runs have been looked at, so they count as **training data** from here on; item 85 needs a new launch.

## Boost panels: the model (item 83, 2027-01-02)

`models/mk8dx-4.0.0-boost-panel.v1.json`, written by `tools/panel_fit.py publish` (game 4.0.0, `main` build `2C336A9B...`). Gain, cap and length come from the code; the runs of `panel-v1` check them. Every run used here is **in-sample**.

**Trigger.** An update with the kart on the ground and on a panel is boosted itself, and sets the panel timer to 60. So staying on the panel restarts it on every update, and the **last boosted update is 59 after the last one on a panel**.

**Reference point.** The ground record does not follow the point under the kart's position: testing that point starts up to 2 updates late and misses grazes of a panel's edge. A small rectangle about the position, 2 units each way along the heading and across it, agrees far better. A half width of 2 to 4 fits about equally, so the exact points the game tests are **not identified**.

| measure | first set (8 runs) | second set (8 runs) |
|---|---|---|
| contacts, boosted from their first update | 9 of 9 | 8 of 8 |
| boosts that end on the rule's row | 8 of 8 | 8 of 8 |
| rise steps before any hit: count, largest error | 81, 0.00001 | 61, 0.00001 |
| ground rows around contacts wrong with the point under the position | 19 of 153 | 13 of 116 |
| the same with the rectangle | 3 of 153 | 1 of 116 |

The rectangle was chosen on the first set. Rows are counted per update: where the host clock jumps by two, the game's timer moves by one.

**The boost step is shared with the Mushroom.** Above the base limit both step by exactly 0.35: the throttle term does not go negative. `models/mk8dx-4.0.0-boost.v1.json` still has it negative (up to 0.016 per update); the code is changed with item 84.

**Correction to item 80 (grass).** "A panel boost is not slowed by grass" rested on the code and on `kA2` holding the cap. The rise of `restA` on ground code 6 agrees with it, but after hits some other runs (`medA`, `medB`, `mearlyF`) step by `0.35 - 0.02 v` on the same ground, which is the grass decay acting during the boost. The cause is **unknown**, and the model does not cover it.

## Boost panels in the model (item 84, 2027-01-02)

**Code.** `kart-dynamics`: the surface `Surface::BoostPanel`, a panel timer beside the Mushroom's, and `panel::BoostPanels` (triangles seen from above, met by the footprint of the panel model). The dynamics crate takes no mesh and no address. `kart-rapier`: `RapierKart::set_boost_panels`, which tests the footprint where the update ends. `simulation-runner` reads `"boost_panel"` from scenarios; `tools/panel_scenarios.py` sets it from the local mesh at the recorded position. `kart-viewer`: one panel of its own on the start straight of the ramps and figure-8 places (an invented place, not game data).

**Boost step.** `models/mk8dx-4.0.0-boost.v2.json`: above the base limit the throttle adds nothing, for the Mushroom too. Same parameters as v1.

**Experiments.** The scorer at `ef51146` (a panel is plain road) against the new one, on the same scenarios. The boosts of `panel-v1`, which the model was built from (**in-sample**; item 85 is the evaluation):

| group | scenarios, updates | speed RMSE before / after | heading RMSE before / after |
|---|---|---|---|
| panel | 9, 936 | 3.751 / 0.140 | 4.96 / 2.79 |
| panel and Mushroom | 3, 289 | 0.984 / 0.155 | 11.35 / 11.42 |
| Mushroom alone | 5, 783 | 0.160 / 0.160 | 14.21 / 14.21 |

**Regression.** Of the 42 checked-in scenario files, 38 score identically. The four that change hold Mushroom runs (`boost-dev`, `boost-eval`, `drift-steer-mushroom`, `wall-eval`); their pooled speed RMSE moves by 0.0001 at most and no scenario by more than 0.0007. The workspace tests pass.

**Remaining discrepancies.** The largest speed error in a panel window is 0.60, on one update (the start is one update off where the footprint differs from the game's). Heading: `medA` and `medB` get worse (3.4 to 5.0 and 2.8 to 4.4 degrees) with the speed now right, and the Mushroom runs with the stick held stay at 11 to 18 degrees, before and after; the cause was not examined.

**Assumptions.** A panel boost in a drift raises the same cap as a Mushroom (not measured). With both boosts running the Mushroom's fitted step and cap are used (they differ from the panel's by 0.0004 and 0.0001). The footprint is a choice among areas that fit alike.

## Boost panels: evaluation plan, before recording (item 85, 2027-01-02)

The model and code are frozen at `8c6f00a` (item 84). A new Suyu launch, session `panel-eval-v1`, plans `tools/plans/make_panel_eval_plans.py`: entry speeds and lines over the panels that the fit runs did not use, a graze of a panel's edge, and `P3`, which no fit run used. Each plan is run once. A plan that misses its panel may be changed and run again; the change is reported, and the model is not touched.

Measured with `tools/panel_fit.py --run DIR --labels ...` (the game's own terms) and `tools/panel_scenarios.py` with `simulation-runner score` (the model), against the scorer of `ef51146`.

| | passes if |
|---|---|
| start | every contact is boosted from its first update |
| end | the last boosted update is 59 after the last contact, or 90 after a Mushroom is asked for, the later one; within 1 update |
| rise | each step before any hit is within 0.001 of the formula |
| footprint | the model's start is within 2 rows of the game's; fewer ground rows are wrong than with the point under the position |
| speed | pooled speed RMSE of the scenarios with a panel at most 0.30 (0.14 in-sample) and a fifth of the old code's or less |
| Mushroom alone | speed RMSE no worse than the old code's by more than 0.005 |

## Boost panels: evaluation on fresh data (item 85, session panel-eval-v2, 2027-01-02)

**Question.** Does the frozen model (`8c6f00a`, plans and criteria `bdaa5bb`) hold on runs it was not built from?

**Experiments.** `captures/suyu-discovery-fw225-panel-eval-v2`, a new Suyu launch, game 4.0.0, `main` build `2C336A9B...`, 150cc, Mario, standard equipment. Twelve runs of `tools/plans/panel-eval-v1.json`. Speed at the first contact from 0.8 to the boost cap, the lines of the plans, a graze of `P1`'s edge and `P3`. (A first launch, `panel-eval-v1`, recorded nothing: the key prompt was not accepted.)

Scenarios and scores: `experiments/mk8dx-4.0.0-panel-eval-scenarios.v1.ndjson`, `...-score-before.v1.json` (scorer of `ef51146`), `...-score-after.v1.json`.

**Results against the criteria**

| | result | |
|---|---|---|
| start | 12 of 12 contacts boosted from their first update, timer read 59 | pass |
| end | 11 of 11 panel boosts end on the rule's row, the Mushroom's end where it is later | pass |
| rise | throttle held: 106 steps, all within 0.001. `grazefar`: 27 steps off by 0.09 to 0.18 | **pass within the model's scope only** |
| footprint | model's start 0 rows from the game's in 8 contacts, 1 row late in 3; **one contact of one update missed**; 4 of 219 ground rows wrong, 14 with the point under the position | pass, but for the missed contact |
| speed | panel scenarios (11, 1055 updates): RMSE 3.655 before, **0.186** after | pass |
| Mushroom alone | 0.1153 before, 0.1160 after (one scenario, 155 updates) | pass |

| group | scenarios, updates | speed RMSE before / after | heading RMSE before / after |
|---|---|---|---|
| panel | 9, 772 | 4.083 / 0.174 | 9.56 / 3.92 |
| panel and Mushroom | 2, 283 | 2.082 / 0.217 | 4.83 / 2.10 |
| Mushroom alone | 1, 155 | 0.115 / 0.116 | 0.11 / 0.11 |
| coin boost (not modelled) | 1, 78 | 0.145 / 0.145 | 0.87 / 0.87 |

**The run outside the scope.** `grazefar` missed `P1`, wandered and met `P3` after the plan had ended, with the throttle released. Its step is `0.35 - 0.02 v`: the coast law plus the boost's 0.35 (33 of 36 steps within 0.001). The simulator already does this; the model file lists a released throttle as not covered.

**Remaining discrepancies**

- **The reference speed of the scenarios is about one update late.** At the rows where the speed changes, it is nearer the block read of the row before than of the same row in 163 of 215 rows here (216 of 235 in `panel-v1`). The model therefore reads one step (0.36) ahead through a rise. The block reads put position and speed in one read and show no such lead. The references were not changed; every scenario file made from the steering capture has this property.
- `south`: the boost ran out while the kart was off the ledge. The scenario does not mark the flight, and the run had a coin (limit 7.875).
- The 1-update contact that the footprint missed (`twoitem`, on `P1` during a boost) would have restarted the timer.
- Heading errors of 2 to 7 degrees remain; not examined.

**Deviations from the plan.** `graze` crossed `P1` squarely (the follower cuts inside its path), so `graze_left` and `graze_far` were added after the ten runs and before anything was scored; `grazeleft` grazed the edge (5 updates). Two tool bugs were fixed after recording, neither in the model: `panel_fit.py` failed on a run without a contact, and `panel_scenarios.py` filed a coin's boost under the Mushroom. `south`, `grazeleft` and `grazefar` picked up a coin.

**Assumptions** are those of item 84. **Regression:** no model or code of the simulator changed since item 84.

**Conclusion.** The law (start, step, cap, length, restart, the later end with a Mushroom) holds on fresh data. The footprint is the weakest part: it is a fit, right to one update or better in 11 of 12 contacts, and blind to a very short graze. These runs have now been looked at, so a further change needs a new session.
