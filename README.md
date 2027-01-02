# MK8 Physics Lab

A Linux workspace for collecting and comparing telemetry ahead of an independent Rust vehicle model. It includes a deterministic fake endpoint and a read-only instrumentation bridge for a pinned Suyu Linux CLI build.

| Component | Current scope |
| --- | --- |
| `telemetry-schema` | Rust v1 telemetry and experiment data types |
| `kart-dynamics` | Emulator-independent kart model: acceleration, braking, reverse, steering and frames, from the versioned model files |
| `kart-rapier` | Headless Rapier world on flat or mesh ground (slopes) driven by `kart-dynamics` |
| `kart-viewer` | Bevy app: keyboard driving, chase camera, a flat plane with ramps (`cargo run -p kart-viewer`) |
| `simulation-runner` | CLI that validates experiment definitions and scores the kart model against recorded runs (`score`) |
| `telemetry-comparator` | Library that aligns samples by frame and reports mean, root-mean-square and maximum error |
| `mk8lab` | Python client, CLI, and synthetic emulator server |

The direct engine dependencies are Bevy 0.20.0 and bevy_rapier3d 0.37.0. Cargo.lock pins the resolved tree. The workspace uses Rust 1.97.1 and Python 3.11 or newer. The Python runtime uses the standard library.

## Run the synthetic experiments

From the repository root, start the server in one terminal. The socket sits inside a temporary directory and the server removes the socket on normal shutdown, including Ctrl-C.

```sh
LAB_DIR=$(mktemp -d)
printf '%s\n' "$LAB_DIR"
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" serve
```

In another terminal, set `LAB_DIR` to the printed path.

```sh
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" info
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" status
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" read 0x1000 4
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" subscribe 4 test_signal unavailable_signal
python3 -m mk8lab --socket "$LAB_DIR/emulator.sock" capture experiments/synthetic-baseline.v1.json "$LAB_DIR/baseline.ndjson"
cargo run --locked -p simulation-runner -- experiments/synthetic-baseline.v1.json
```

The baseline capture emits six samples. Each contains a measured fixture value of zero for `test_signal` and `null` for `unavailable_signal`. To run the gap experiment, stop the server and start it again with `serve --drop-frame 0 --drop-frame 3 --drop-frame 7`. Capture `experiments/synthetic-gaps.v1.json` to a new output path. It emits frames 1, 2, 4, 5, and 6 and reports three drops.

The comparator joins the union of frame IDs, counts unavailable values for each input, and computes mean absolute error only where both observations exist. Stream acknowledgements and end events account for frames absent from both inputs.

See the [wire protocol](docs/protocol-v1.md), [message schema](schemas/protocol.v1.schema.json), [experiment schema](schemas/experiment.v1.schema.json), and [synthetic profile](mk8lab/profiles/synthetic-v1.json).

## Run the Suyu bridge

The Suyu guide records the pinned source, build commands, and original AArch64 smoke workload. Start there to build the instrumented emulator and verify it locally. [Suyu bridge guide](docs/suyu-bridge.md)

The discovery workflow records guest mappings and ranks read-only vehicle-state hypotheses. The initial report includes observations from both MK8DX launches. [MK8DX memory discovery](docs/mk8dx-memory-discovery.md)

## Development checks

Run on Linux with permission to bind filesystem Unix sockets. The first Cargo invocation can download the pinned toolchain and dependencies. Add `--offline` to Cargo build checks once the dependency cache is populated.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install .

cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
ruff format --check mk8lab tests
ruff check mk8lab tests
python -m unittest discover -s tests -v
```

The installed package exposes the same CLI as `python -m mk8lab` under the command `mk8lab`.

## Drive the kart model

`cargo run -p kart-viewer` opens a Bevy window with the measured model on a flat plane with four ramps (5 and 10 degree hills, a 4 degree kicker, a 12 degree jump). Keys: A throttle, S brake, Left/Right steer (the last one pressed wins), E Mushroom, G gravity on/off, R reset. The ramps and figure-8 places have a boost panel (orange) on the start straight, right of the start line; its place is invented and its law is the measured one. Speed and steering follow the measured laws. Gravity (about 519 native units per second squared) is a fit to two exploratory Excitebike Arena captures and was scored on three fresh captures (height error about 3 units over 26 flights); the rule that decides when the kart leaves the road was checked by replaying captures on the crawled road (91 to 93% of updates agree), and the HUD says so. `cargo run -p kart-viewer -- --excitebike` instead drives Excitebike Arena's start lane, built from the measured height profile in `courses/` (one lane, extruded flat across its width, smoothed over 7 bins), so the jumps can be compared with the game. `cargo run -p kart-viewer -- --figure8` drives a flat plane with a figure-8 road painted on it, to try drifts by feel (H hops and drifts, D is the half stick). It is not a measured course: the 400-unit radius and the width of 120 are choices, and the plane beside the road drives the same (no grass, no walls). The first build downloads the Bevy rendering crates.
