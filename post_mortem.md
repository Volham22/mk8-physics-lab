# Drift work post-mortem (items 17.1 to 17.10, 2026-11-27)

For the agent that picks up TODO items 22 to 30. Read `AGENTS.md` first (validation rules), then the three report sections "Drift model v1", "Fresh evaluation of the drift model" and "Perception check of the drift model" in `docs/mk8dx-memory-discovery.md`. Numbers below are from those sections and the files in `experiments/`.

## State in one paragraph

A drift model exists (`models/mk8dx-4.0.0-drift.v1.json`, `crates/kart-dynamics/src/drift.rs`). It is a hop, then a steady drift, a charge counter and a stage-1 mini-turbo. On 9 fresh windows its heading RMSE is 5.5 degrees (ground model 38, persistence 57) and the charge counter is predicted within 1 to 9 counts. Against the agreed tolerances (timing 4 updates, radius 15%, heading 8 degrees, position 40 units) only 2 of 9 windows pass. Timing passes everywhere. The misses are radius in mixed-stick drifts, position growth in drifts over 1.5 s, and heading near 10 degrees in two windows.

## Facts that cost the most time to find (do not rediscover)

1. **The game's forward speed is `|movement| * cos(slip)`.** In a drift the movement length follows the ordinary throttle law (7.13 to 7.4 over 80 updates) while the forward speed falls to about 4.9. My first model put the speed drop on the movement and had position z RMSE 128; tracking the path speed and deriving the forward speed took it to 12. Always look at `|M|` and the slip, not only `speed`, when something looks wrong.
2. **A drift is a slip attractor, not a faster turn.** After the landing the path first swings the wrong way (path rate about -0.95 degrees per update) while the chassis turns, then the slip settles at 45 to 51 degrees. Steady yaw, path rate and slip depend on the stick only (not on entry speed), and are mirror symmetric (Left and Right agree within 0.01 degrees per update).
3. **The yaw rate collapses at the landing** in every condition (kick about 2.6 degrees per update during the hop, about 0 five updates after the landing) and then recovers toward the stick target with a factor of about 0.09 per update. The model uses the mean yaw by update after the press for the first 25 updates. Without it the heading RMSE was 20 degrees.
4. **The charge counter is readable.** A float at offset 1776 of a 4 KB block read at `0x216372CE00` (session-local, see item 30), with the thresholds 244 / 518 / 792 at offsets 1780 to 1788. It counts from the landing, 15 updates after the `h` press: +5 for 6 updates, then +5 per update with the stick fully inward or +2 otherwise. It resets on release and on any wall or obstacle contact. `tools/charge_scan.py` finds it as the word that is 0 before the drift and rises per update during it; `tools/block_capture.py` records the block at 4 ms.
5. **The stage-1 boost is the `PRMT` group A to within 3%** (`factor x multiplier` = 0.1335 x 1.115 = 0.149; measured about 0.145 at the end of the ramp), starting at the release update with a ramp of about 0.0072 per update and a release friction of -0.045 per update when there is no boost. Duration 33 and cap 1.115 x limit are the table's and untested (the speed passes 8.6 in `eE`, so the cap is probably higher). Stage 2 and 3 are table values only.
6. **`d` gives exactly half stick** (0.505 of the full yaw rate at speed 7.2). The half stick drift sits close to the neutral and outward values, not midway: yaw 1.35 / 0.97 / 0.84 / 0.44 / 0.31 for stick +1 / +0.5 / 0 / -0.5 / -1.
7. **Entry rule:** `h` alone is a hop (vertical movement 0.95, gravity -0.1502, 13 to 14 updates, apex 3.5, no speed effect). A stick deflected by the landing (up to about 0.25 s after `h`) starts a drift in the stick's direction; 0.30 s or later gives ordinary steering. Nothing happens at rest; drifts form from speed 1.4 (minimum not found).

## Where the remaining error most likely is, in order

1. **The path law after a stick change (item 23).** It is a single first-order attractor `path_rate' = path_rate + 0.48 (0.107 (slip - 46.8) - path_rate)` fitted on steady states plus the entry. Radius errors are 29%, 33%, -21% in `eD`, `eE`, `eF`, all stick changers. Record a dedicated transient plan (in to out, out to in, half steps, both directions, one change per run) and fit the transient directly instead of inheriting it from the steady fit. Consider separate rising and falling approach factors, or a path-rate target per stick like the yaw table. The yaw side is already a first-order approach with factor 0.09 (time constant about 12 updates, measured in 17.5), so look at the path side first.
2. **Position growth (item 24).** It is the integral of small heading and path errors. Three known contributions: the hop holds the path while the game rotates it about 4 degrees; the wrong-way path swing lasts fewer updates in the model than in the game (updates 30 to 40 after the press); the slip at the release is 3 to 4 degrees too large. Fix them one at a time and score position, not only heading.
3. **Chained drifts (item 25).** The third drift of `eB` has heading max 10 degrees. The model seeds each window from the observed state, so this is the model's own state at the end of a drift (yaw, stick filter, path) not matching the game's. Check what the game does to the yaw and stick filter at the release.
4. **Release boost start.** The model is 0.2 to 0.5 low in the first 10 updates after a stage-1 release. Part of it is the slip error (point 2); the ramp (0.056 plus 0.0072 per update) is from one run (`mR1`) and the first update was a 0.102 extra against 0.145 later.

## Method lessons

- **Seed windows, cut by events.** Scenarios are windows seeded 6 updates before the press and cut at the first speed drop above 0.25 or movement jump above 0.8. That rule does not catch a gradual obstacle slowdown or leaving the road (`eC` ran on grass and its speed error dominates the speed RMSE: 0.75 overall, 0.26 to 0.61 without it). Add a grass and wall cut before scoring (item 29).
- **Use the dump.** `simulation-runner dump SCENARIOS ID` prints model against reference per update (heading, speed, movement). Every big model fix came from reading one of these traces, not from tuning. `tools/drift_tune.py` (coordinate search on the fit set) gave only 10%.
- **Look at fit and held-out for the same quantity before changing the structure.** The first model had heading RMSE 20 on both sets; the error was structural, so tuning would not have helped.
- **The held-out set is not blind.** The 17.5 report tabulated `vA` to `vH` means to show mirror symmetry before the fit. Only the 17.9 windows were fresh, and they are now in-sample if used to change the model. Freeze and commit plans and model before recording (the convention that worked: model commit, then plan commit, then recording).
- **Plan structure:** one condition per run. Chaining conditions in one run put later ones next to the wall (`uA` second condition at x = 9, speed 0.6).
- **Keep the live session short and safe.** One run per restart; after each run take a screenshot and check the pause menu by its yellow chevrons (`menu_open.py` idea: count yellow pixels near the Resume bar) before sending Down and `a`, because a stray `m` resumes the game and a stray `a` is the throttle. The first `m` after a plan is often dropped: retry once. The untracked driver had a fixed 45 minute limit (now `MK8_SESSION_SECONDS`).

## Room and geometry

The Stadium plaza behind the grid (x about -200 to 700, z about 1190 to 2130, with green pipes and walls) allows about 2.4 s of drift. Left drifts from the grid x (190) hit an obstacle after about 1.5 s; Right drifts reach the right wall (x = 697) after about 2.4 s. Every attempt to reposition first (aim offsets of 40 and 60 degrees, a travel leg) ended in a wall. Stage 2 needs about 2.0 s of full inward stick and stage 3 about 2.9 s (or 6.6 s with other sticks), so a larger flat area is required (item 26): look for a battle arena or a wide plaza and crawl its walls first as was done for Excitebike.

## Cheap checks before changing the model

- `cargo test --workspace`, `cargo clippy --workspace`, `python3 -m unittest discover -s tests`.
- Regression: run `simulation-runner score` on every `experiments/*scenarios*.ndjson` that is not a drift file before and after and `cmp` the outputs and reports. For 17.8 all 20 outputs were identical; the drift code is inert without `h`.
- Rescore the drift files: `experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson` (fit u*, held-out v*) and `-nodrift` for the baseline, and `tools/drift_perception.py` for the tolerance table.

## What not to trust

Stage 2 and 3 values, the stage-1 duration and cap, the kick table at other speeds, the claim that `d` is exactly 0.5 for every speed (one speed, one direction), the viewer's picture (never looked at by the assistant), and every number from a window that touched a wall.
