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

The synthetic scorer tests exercise all five hypotheses, independent reference matching, different module bases, missing and late reads, and rejection of truncated input. The AArch64 fixture ran on the rebuilt Suyu CLI and recorded all 20 scheduled synthetic memory reads while exercising layout and expanded region queries. Rust format, Clippy and workspace tests, Ruff, Python unittest and Suyu CTest passed.
