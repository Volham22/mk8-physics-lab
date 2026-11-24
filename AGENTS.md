# MK8 Physics Lab

## Objective
Reproduce observable MK8DX vehicle dynamics using
independent Rust implementations and measurable experiments.

## Rules
- Never invent game memory offsets or physics formulas.
- Distinguish observations, hypotheses, and verified facts.
- Run tests after changing code.
- Preserve raw telemetry and calibration datasets.
- Never change reference measurements to reduce errors.
- Keep emulator-specific code outside the physics model.
- Record version and build metadata for all discoveries.
- Do not commit proprietary game code, assets, or keys.
- Avoid changing multiple physics subsystems at once.

## Validation
Evaluate a model only on data it was not fitted or tuned on. After a captured session has been used to change a model, treat it as training data and record a new session for the next evaluation. Freeze the model (commit it) before the new data exists, and say which captures are in-sample.

Every physics change must report:
- Experiments executed.
- Metrics before and after.
- Regression results.
- Remaining discrepancies.
- Assumptions introduced.

## Protocol and profiles
- Store game-specific addresses only in versioned game profiles.
- Keep synthetic data explicitly identified in the profile and capture metadata.
- Treat missing channels and dropped frames as missing observations.
- Describe emulator integration as verified only after testing a real emulator build.
- Use the Linux checks in README.md when changing the workspace.

## Suyu emulator caveats

- Guest mappings can change during telemetry reads. Use the bridge's bounded
  read-only API, which checks page tags before and after copying. Treat
  `memory_unavailable` as a missing observation. Retry only as a new observation
  with its own timestamp. Live reads and region scans can reflect concurrent
  guest changes.
- The pinned Suyu v0.0.3 XCI loader can crash before the bridge opens its socket.
  Run `integrations/suyu/apply.sh build/suyu` and rebuild `suyu-cmd`. The patch
  fixes the integrity tree's data-layer lookup and registers bundled updates
  before loading the title. Check `game.status` for the loaded version and build ID.
- Mario Kart 8 Deluxe 4.0.0 logged a guest instruction fetch from an unmapped
  address about 8.8 seconds into startup, including in a control run with the
  bridge disabled. The root cause and a runtime workaround are unverified.
  Compare with a bridge-disabled control that keeps the same title update and
  renderer before attributing this fault to telemetry. [Suyu validation notes](docs/suyu-bridge.md#validation-results)
