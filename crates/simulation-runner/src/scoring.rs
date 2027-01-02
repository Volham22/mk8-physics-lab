//! Scores the kart model against recorded runs with the telemetry comparator.
//!
//! A scenario holds a seed taken from the recording (speed, yaw rate, heading, movement), the
//! input of every following update and the recorded channels. The model is free-run from the
//! seed: it sees the inputs and nothing else from the recording. Three candidates are scored
//! against the same reference: the dynamics alone, the dynamics inside the Rapier world, and a
//! persistence baseline that keeps the seed's speed and yaw rate (what a model without laws does).

use kart_dynamics::{AirLaw, Input, Params, Racer, State, SteeringFit, Surface};
use kart_rapier::RapierKart;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use telemetry_comparator::{Comparison, compare_channel};
use telemetry_schema::Sample;

pub const CHANNELS: [&str; 6] = [
    "speed",
    "heading_deg",
    "position_x",
    "position_z",
    "movement_x",
    "movement_z",
];
pub const CANDIDATES: [&str; 4] = ["model", "rapier", "persistence", "wall_law"];

#[derive(Debug, Deserialize)]
pub struct Seed {
    pub speed: f64,
    pub yaw_rate: f64,
    pub heading_deg: f64,
    pub movement: [f64; 3],
}

#[derive(Debug, Deserialize)]
pub struct InputRow {
    pub throttle: bool,
    pub brake: bool,
    pub steer: i8,
    /// "road" (the default), "off_road" or "boost_panel": the surface under the kart for this update.
    #[serde(default)]
    pub surface: String,
    /// The Mushroom is used at this update.
    #[serde(default)]
    pub item: bool,
    /// The kart is airborne at this update (speed laws on the horizontal movement).
    #[serde(default)]
    pub airborne: bool,
    /// Airborne and past the path-freeze delay (path direction held).
    #[serde(default)]
    pub path_hold: bool,
    /// The kart is past the apex of its flight (the drag regime of the air law).
    #[serde(default)]
    pub air_drag: bool,
    /// `h` (hop and drift) is held at this update.
    #[serde(default)]
    pub drift: bool,
    /// The stick scale of the `d` modifier (0.5) when it is held with a steering key; absent otherwise.
    #[serde(default)]
    pub stick_scale: Option<f64>,
}

#[derive(Debug, Deserialize)]
pub struct ReferenceRow {
    pub frame: u64,
    pub values: BTreeMap<String, f64>,
}

/// A wall contact inside a scenario: the input row whose step is the contact, and the horizontal wall normal on the road side.
#[derive(Debug, Deserialize)]
pub struct Contact {
    pub update: usize,
    pub normal: [f64; 2],
}

#[derive(Debug, Deserialize)]
pub struct Scenario {
    pub id: String,
    pub kind: String,
    pub capture: String,
    pub racer: String,
    pub coins: u32,
    pub surface: String,
    pub fit_status: BTreeMap<String, String>,
    pub steering_fit: String,
    pub seed: Seed,
    pub inputs: Vec<InputRow>,
    pub reference: Vec<ReferenceRow>,
    /// Present in `wall_contact` scenarios only.
    #[serde(default)]
    pub contact: Option<Contact>,
}

impl Scenario {
    /// Scenarios are grouped by what they test and whether their steering fit saw them.
    pub fn group(&self) -> String {
        let status = self
            .fit_status
            .get("steering")
            .map_or("in_sample", String::as_str);
        if self.kind == "steering" {
            format!("{}/{}/steering_{}", self.kind, self.surface, status)
        } else {
            format!("{}/{}", self.kind, self.surface)
        }
    }

    fn params(&self) -> Result<Params, String> {
        let racer = match self.racer.as_str() {
            "mario" => Racer::Mario,
            "baby_mario" => Racer::BabyMario,
            other => return Err(format!("unknown racer {other}")),
        };
        let fit = match self.steering_fit.as_str() {
            "held_out" => SteeringFit::HeldOut,
            _ => SteeringFit::Refit,
        };
        Params::checked_in(racer, self.coins, fit)
    }
}

pub fn read_scenarios(text: &str) -> Result<Vec<Scenario>, String> {
    let mut lines = text.lines();
    let header: serde_json::Value =
        serde_json::from_str(lines.next().ok_or("empty scenario file")?)
            .map_err(|err| err.to_string())?;
    if header["record"] != "header" || header["synthetic"] != false {
        return Err("scenario file needs a non-synthetic header".into());
    }
    lines
        .filter(|line| !line.trim().is_empty())
        .map(|line| serde_json::from_str(line).map_err(|err| err.to_string()))
        .collect()
}

fn sample(frame: u64, state: &State) -> Sample {
    let value = |name: &str| -> f64 {
        match name {
            "speed" => state.speed,
            "heading_deg" => state.heading_deg,
            "position_x" => state.position[0],
            "position_z" => state.position[2],
            "movement_x" => state.movement[0],
            _ => state.movement[2],
        }
    };
    Sample {
        frame,
        time_ns: frame * 1_000_000_000 / 60,
        values: CHANNELS
            .iter()
            .map(|name| ((*name).to_owned(), Some(value(name))))
            .collect(),
    }
}

fn reference_samples(scenario: &Scenario) -> Vec<Sample> {
    scenario
        .reference
        .iter()
        .map(|row| Sample {
            frame: row.frame,
            time_ns: row.frame * 1_000_000_000 / 60,
            values: CHANNELS
                .iter()
                .map(|name| ((*name).to_owned(), row.values.get(*name).copied()))
                .collect(),
        })
        .collect()
}

fn input_of(row: &InputRow) -> Input {
    Input {
        throttle: row.throttle,
        brake: row.brake,
        steer: row.steer,
        surface: match row.surface.as_str() {
            "off_road" => Surface::OffRoad,
            "boost_panel" => Surface::BoostPanel,
            _ => Surface::Road,
        },
        item: row.item,
        airborne: row.airborne,
        path_hold: row.path_hold,
        drift: row.drift,
        half_stick: row.stick_scale.is_some_and(|s| s < 0.75),
        air_drag: row.air_drag.then(|| {
            AirLaw::checked_in()
                .expect("checked-in air law")
                .drag_per_update
        }),
    }
}

/// Free-runs the three candidates and returns their samples for frames 1..
pub fn run_candidates(scenario: &Scenario) -> Result<BTreeMap<&'static str, Vec<Sample>>, String> {
    let params = scenario.params()?;
    let seed = params.seeded(
        scenario.seed.speed,
        scenario.seed.yaw_rate,
        scenario.seed.heading_deg,
        scenario.seed.movement,
        [0.0; 3],
    );

    let mut state = seed.clone();
    let mut model = Vec::new();
    for (i, row) in scenario.inputs.iter().enumerate() {
        state = params.step(&state, input_of(row));
        model.push(sample(i as u64 + 1, &state));
    }

    // The model with the wall law: identical to `model` except at the contact step (and in every scenario without a contact).
    let wall = kart_dynamics::WallLaw::checked_in()?;
    let mut state = seed.clone();
    let mut wall_law = Vec::new();
    for (i, row) in scenario.inputs.iter().enumerate() {
        let next = params.step(&state, input_of(row));
        state = match &scenario.contact {
            Some(c) if c.update == i => wall.contact(&state, &next, c.normal),
            _ => next,
        };
        wall_law.push(sample(i as u64 + 1, &state));
    }

    let mut kart = RapierKart::new(params.clone(), seed.clone());
    let mut rapier = Vec::new();
    for (i, row) in scenario.inputs.iter().enumerate() {
        kart.step(input_of(row));
        let mut shown = kart.state().clone();
        shown.position = kart.body_position();
        rapier.push(sample(i as u64 + 1, &shown));
    }

    // Persistence: the seed's speed and yaw rate held constant, movement along the heading.
    let mut persistence = Vec::new();
    let mut heading = seed.heading_deg;
    let mut position = [0.0_f64; 3];
    for i in 0..scenario.inputs.len() {
        heading += seed.yaw_rate;
        let h = heading.to_radians();
        let movement = [seed.speed * h.sin(), 0.0, seed.speed * h.cos()];
        position[0] += movement[0];
        position[2] += movement[2];
        persistence.push(sample(
            i as u64 + 1,
            &State {
                heading_deg: heading,
                movement,
                position,
                ..seed.clone()
            },
        ));
    }
    Ok(BTreeMap::from([
        ("model", model),
        ("rapier", rapier),
        ("persistence", persistence),
        ("wall_law", wall_law),
    ]))
}

/// Running totals of paired errors, merged across scenarios.
#[derive(Debug, Default, Clone, Serialize)]
pub struct Totals {
    pub paired: usize,
    pub missing_reference: usize,
    pub missing_candidate: usize,
    sum_abs: f64,
    sum_sq: f64,
    pub max_abs: f64,
}

impl Totals {
    fn add(&mut self, c: &Comparison) {
        self.paired += c.paired;
        self.missing_reference += c.missing_reference;
        self.missing_candidate += c.missing_candidate;
        if let (Some(mae), Some(rmse), Some(max)) = (
            c.mean_absolute_error,
            c.root_mean_square_error,
            c.max_absolute_error,
        ) {
            self.sum_abs += mae * c.paired as f64;
            self.sum_sq += rmse * rmse * c.paired as f64;
            self.max_abs = self.max_abs.max(max);
        }
    }

    pub fn mae(&self) -> Option<f64> {
        (self.paired > 0).then(|| self.sum_abs / self.paired as f64)
    }

    pub fn rmse(&self) -> Option<f64> {
        (self.paired > 0).then(|| (self.sum_sq / self.paired as f64).sqrt())
    }
}

/// Errors of the dynamics model alone in one scenario, for finding the worst cases.
#[derive(Debug, Serialize)]
pub struct ScenarioResult {
    pub id: String,
    pub capture: String,
    pub group: String,
    pub updates: usize,
    pub model_rmse: BTreeMap<String, f64>,
    pub model_max: BTreeMap<String, f64>,
}

/// group -> candidate -> channel -> totals, plus the scenario count per group.
#[derive(Debug, Default, Serialize)]
pub struct Report {
    pub per_scenario: Vec<ScenarioResult>,
    pub scenarios: BTreeMap<String, usize>,
    pub updates: BTreeMap<String, usize>,
    pub totals: BTreeMap<String, BTreeMap<String, BTreeMap<String, Totals>>>,
}

pub fn score(scenarios: &[Scenario]) -> Result<Report, String> {
    let mut report = Report::default();
    for scenario in scenarios {
        let reference = reference_samples(scenario);
        let candidates = run_candidates(scenario)?;
        let group = scenario.group();
        *report.scenarios.entry(group.clone()).or_default() += 1;
        *report.updates.entry(group.clone()).or_default() += scenario.inputs.len();
        let mut result = ScenarioResult {
            id: scenario.id.clone(),
            capture: scenario.capture.clone(),
            group: group.clone(),
            updates: scenario.inputs.len(),
            model_rmse: BTreeMap::new(),
            model_max: BTreeMap::new(),
        };
        for (name, samples) in &candidates {
            for channel in CHANNELS {
                if reference
                    .iter()
                    .all(|s| s.values.get(channel).copied().flatten().is_none())
                {
                    continue; // the recording has no such channel for this scenario
                }
                let comparison = compare_channel(&reference, samples, channel)?;
                if *name == "model"
                    && let (Some(rmse), Some(max)) = (
                        comparison.root_mean_square_error,
                        comparison.max_absolute_error,
                    )
                {
                    result.model_rmse.insert(channel.to_owned(), rmse);
                    result.model_max.insert(channel.to_owned(), max);
                }
                report
                    .totals
                    .entry(group.clone())
                    .or_default()
                    .entry((*name).to_owned())
                    .or_default()
                    .entry(channel.to_owned())
                    .or_default()
                    .add(&comparison);
            }
        }
        report.per_scenario.push(result);
    }
    Ok(report)
}

impl Report {
    pub fn table(&self) -> String {
        let mut out = String::new();
        for (group, per_candidate) in &self.totals {
            out += &format!(
                "\n{group}: {} scenarios, {} updates\n",
                self.scenarios[group], self.updates[group]
            );
            out += &format!(
                "  {:<12} {:<12} {:>9} {:>9} {:>9}\n",
                "candidate", "channel", "MAE", "RMSE", "max"
            );
            for candidate in CANDIDATES {
                let Some(channels) = per_candidate.get(candidate) else {
                    continue;
                };
                for channel in CHANNELS {
                    if let Some(t) = channels.get(channel) {
                        out += &format!(
                            "  {:<12} {:<12} {:>9.4} {:>9.4} {:>9.4}\n",
                            candidate,
                            channel,
                            t.mae().unwrap_or(f64::NAN),
                            t.rmse().unwrap_or(f64::NAN),
                            t.max_abs
                        );
                    }
                }
            }
        }
        out += "\nWorst scenarios by model RMSE\n";
        for channel in ["speed", "heading_deg", "position_x"] {
            for r in self.worst(channel, 3) {
                out += &format!(
                    "  {:<12} {:<34} rmse {:>8.4} max {:>8.4} ({} updates)\n",
                    channel, r.id, r.model_rmse[channel], r.model_max[channel], r.updates
                );
            }
        }
        out
    }

    /// The `count` scenarios with the largest model RMSE on `channel`.
    pub fn worst(&self, channel: &str, count: usize) -> Vec<&ScenarioResult> {
        let mut all: Vec<_> = self
            .per_scenario
            .iter()
            .filter(|r| r.model_rmse.contains_key(channel))
            .collect();
        all.sort_by(|a, b| b.model_rmse[channel].total_cmp(&a.model_rmse[channel]));
        all.truncate(count);
        all
    }

    #[cfg(test)]
    pub fn error(&self, group: &str, candidate: &str, channel: &str) -> Option<&Totals> {
        self.totals.get(group)?.get(candidate)?.get(channel)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCENARIOS: &str =
        include_str!("../../../experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson");

    fn report() -> Report {
        score(&read_scenarios(SCENARIOS).unwrap()).unwrap()
    }

    fn rmse(report: &Report, group: &str, candidate: &str, channel: &str) -> f64 {
        report
            .error(group, candidate, channel)
            .unwrap_or_else(|| panic!("no {group} {candidate} {channel}"))
            .rmse()
            .unwrap()
    }

    #[test]
    fn longitudinal_laws_reproduce_recorded_speed() {
        let r = report();
        assert!(rmse(&r, "throttle_start/road", "model", "speed") < 0.015);
        assert!(rmse(&r, "reverse_runup/road", "model", "speed") < 0.01);
        assert!(rmse(&r, "brake/road", "model", "speed") < 0.005);
    }

    #[test]
    fn steering_is_reproduced_on_held_out_captures() {
        let r = report();
        let group = "steering/road/steering_held_out";
        assert!(rmse(&r, group, "model", "speed") < 0.02);
        assert!(rmse(&r, group, "model", "heading_deg") < 0.4);
        assert!(rmse(&r, group, "model", "position_x") < 0.3);
        assert!(rmse(&r, group, "model", "position_z") < 0.3);
        assert!(rmse(&r, group, "model", "movement_x") < 0.02);
    }

    #[test]
    fn model_beats_the_persistence_baseline_by_a_wide_margin() {
        let r = report();
        for (group, channel) in [
            ("steering/road/steering_held_out", "heading_deg"),
            ("steering/road/steering_held_out", "position_x"),
            ("steering/road/steering_held_out", "speed"),
            ("throttle_start/road", "speed"),
            ("brake/road", "speed"),
            ("reverse_runup/road", "speed"),
        ] {
            let model = rmse(&r, group, "model", channel);
            let base = rmse(&r, group, "persistence", channel);
            assert!(model * 10.0 < base, "{group} {channel}: {model} vs {base}");
        }
    }

    #[test]
    fn wall_law_changes_only_the_wall_contact_scenarios() {
        // The 52-stretch file has no contacts: the wall_law candidate equals the model there.
        let r = report();
        for group in r.totals.keys() {
            for channel in CHANNELS {
                let (Some(m), Some(w)) = (
                    r.error(group, "model", channel),
                    r.error(group, "wall_law", channel),
                ) else {
                    continue;
                };
                assert_eq!(m.rmse(), w.rmse(), "{group} {channel}");
            }
        }
    }

    #[test]
    fn wall_law_beats_the_model_on_its_training_contacts() {
        let text = include_str!("../../../experiments/mk8dx-4.0.0-wall-dev-scenarios.v1.ndjson");
        let r = score(&read_scenarios(text).unwrap()).unwrap();
        for channel in ["speed", "position_x", "position_z"] {
            let m = rmse(&r, "wall_contact/road", "model", channel);
            let w = rmse(&r, "wall_contact/road", "wall_law", channel);
            assert!(w < m * 0.5, "{channel}: {w} vs {m}");
        }
    }

    #[test]
    fn rapier_world_agrees_with_the_dynamics_alone() {
        let r = report();
        for group in r.totals.keys() {
            for channel in CHANNELS {
                let (Some(m), Some(p)) = (
                    r.error(group, "model", channel),
                    r.error(group, "rapier", channel),
                ) else {
                    continue;
                };
                assert!(
                    (m.rmse().unwrap() - p.rmse().unwrap()).abs() < 0.01,
                    "{group} {channel}"
                );
            }
        }
    }

    #[test]
    fn off_road_brake_windows_are_reproduced_with_the_surface_input() {
        // The brake law's extra +0.028 off-road is the surface model. The scenarios give those
        // windows a per-update surface, so the model reproduces them (1.0 before the surface
        // input existed). They are in sample for the surface fit.
        let r = report();
        assert!(rmse(&r, "brake/off_road", "model", "speed") < 0.1);
    }

    #[test]
    fn rejects_files_without_a_non_synthetic_header() {
        assert!(read_scenarios("").is_err());
        assert!(read_scenarios(r#"{"record":"header","synthetic":true}"#).is_err());
    }
}
