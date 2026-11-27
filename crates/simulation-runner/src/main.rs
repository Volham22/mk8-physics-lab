mod lane;
mod scoring;

use std::{env, fs, process::ExitCode};
use telemetry_schema::Experiment;

fn run() -> Result<Experiment, String> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: simulation-runner EXPERIMENT.json".into());
    };
    let data = fs::read(path).map_err(|err| err.to_string())?;
    let experiment: Experiment = serde_json::from_slice(&data).map_err(|err| err.to_string())?;
    experiment.validate()?;
    Ok(experiment)
}

/// `simulation-runner score SCENARIOS.ndjson [REPORT.json]`
fn score() -> Result<(), String> {
    let args: Vec<_> = env::args().skip(2).collect();
    let (path, out) = match args.as_slice() {
        [path] => (path, None),
        [path, out] => (path, Some(out)),
        _ => return Err("usage: simulation-runner score SCENARIOS.ndjson [REPORT.json]".into()),
    };
    let text = fs::read_to_string(path).map_err(|err| err.to_string())?;
    let scenarios = scoring::read_scenarios(&text)?;
    let report = scoring::score(&scenarios)?;
    print!("{}", report.table());
    if let Some(out) = out {
        let json = serde_json::to_string_pretty(&report).map_err(|err| err.to_string())?;
        fs::write(out, json + "\n").map_err(|err| err.to_string())?;
    }
    Ok(())
}

/// `simulation-runner lane-replay CASES.ndjson`
fn lane_replay() -> Result<(), String> {
    let path = env::args()
        .nth(2)
        .ok_or("usage: simulation-runner lane-replay CASES.ndjson")?;
    let text = fs::read_to_string(path).map_err(|err| err.to_string())?;
    print!("{}", lane::report(&lane::read_cases(&text)?)?);
    Ok(())
}

/// `simulation-runner dump SCENARIOS.ndjson ID`: the model against the reference, update by update (a debugging aid).
fn dump() -> Result<(), String> {
    let args: Vec<_> = env::args().skip(2).collect();
    let [path, id] = args.as_slice() else {
        return Err("usage: simulation-runner dump SCENARIOS.ndjson ID".into());
    };
    let text = fs::read_to_string(path).map_err(|err| err.to_string())?;
    let scenarios = scoring::read_scenarios(&text)?;
    let scenario = scenarios
        .iter()
        .find(|s| &s.id == id)
        .ok_or("no such scenario")?;
    let model = scoring::run_candidates(scenario)?
        .remove("model")
        .ok_or("no model run")?;
    println!(
        "frame  ref_heading model_heading  ref_speed model_speed  ref_mx ref_mz  model_mx model_mz"
    );
    for (m, r) in model.iter().zip(&scenario.reference) {
        let g = |s: &telemetry_schema::Sample, k: &str| {
            s.values.get(k).copied().flatten().unwrap_or(f64::NAN)
        };
        println!(
            "{:5} {:10.2} {:10.2} {:10.3} {:10.3} {:8.3} {:8.3} {:8.3} {:8.3}",
            r.frame,
            r.values["heading_deg"],
            g(m, "heading_deg"),
            r.values["speed"],
            g(m, "speed"),
            r.values["movement_x"],
            r.values["movement_z"],
            g(m, "movement_x"),
            g(m, "movement_z")
        );
    }
    Ok(())
}

fn main() -> ExitCode {
    if env::args().nth(1).as_deref() == Some("dump") {
        return match dump() {
            Ok(()) => ExitCode::SUCCESS,
            Err(err) => {
                eprintln!("{err}");
                ExitCode::FAILURE
            }
        };
    }
    if env::args().nth(1).as_deref() == Some("lane-replay") {
        return match lane_replay() {
            Ok(()) => ExitCode::SUCCESS,
            Err(err) => {
                eprintln!("{err}");
                ExitCode::FAILURE
            }
        };
    }
    if env::args().nth(1).as_deref() == Some("score") {
        return match score() {
            Ok(()) => ExitCode::SUCCESS,
            Err(err) => {
                eprintln!("{err}");
                ExitCode::FAILURE
            }
        };
    }
    match run() {
        Ok(experiment) => {
            println!(
                "Validated {} ({} frames, profile {}, channels {})",
                experiment.name,
                experiment.frames,
                experiment.profile,
                experiment.channels.join(", ")
            );
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("{err}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_checked_in_experiment_definitions() {
        for definition in [
            include_str!("../../../experiments/synthetic-baseline.v1.json"),
            include_str!("../../../experiments/synthetic-gaps.v1.json"),
        ] {
            let experiment: Experiment = serde_json::from_str(definition).unwrap();
            assert_eq!(experiment.validate(), Ok(()));
        }
    }
}
