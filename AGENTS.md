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
