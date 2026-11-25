//! `simulation-runner lane-replay CASES.ndjson`: free-runs `RapierKart` with gravity
//! on the Excitebike start lane for captured drives or flight segments (cases from
//! `tools/lane_replays.py`, driven by the recorded keys) and compares position and flights with the observation, in four
//! variants of the air law: `ground` (ground laws in the air), `path` (path held, no drag),
//! `air` (path held and drag) and `air+landing` (the checked-in law with the landing gain).

use kart_dynamics::{AirLaw, Input, Params, Racer, State, SteeringFit};
use kart_rapier::{Ground, RapierKart};
use serde::Deserialize;
use std::fmt::Write as _;

#[derive(Debug, Deserialize)]
struct Seed {
    position: [f64; 3],
    heading_deg: f64,
    /// A segment case starts moving: speed, yaw rate and movement of the seed update.
    #[serde(default)]
    speed: f64,
    #[serde(default)]
    yaw_rate: f64,
    #[serde(default)]
    movement: [f64; 3],
}

#[derive(Debug, Deserialize)]
struct Row {
    throttle: bool,
    brake: bool,
    steer: i8,
}

#[derive(Debug, Deserialize)]
struct Ref {
    position: [f64; 3],
    air: bool,
}

#[derive(Debug, Deserialize)]
pub struct Case {
    id: String,
    seed: Seed,
    inputs: Vec<Row>,
    reference: Vec<Ref>,
}

pub fn read_cases(text: &str) -> Result<Vec<Case>, String> {
    let mut cases = Vec::new();
    for (i, line) in text
        .lines()
        .enumerate()
        .filter(|(_, l)| !l.trim().is_empty())
    {
        let value: serde_json::Value =
            serde_json::from_str(line).map_err(|err| format!("line {}: {err}", i + 1))?;
        if value.get("record").is_some() {
            continue;
        }
        cases.push(serde_json::from_value(value).map_err(|err| format!("line {}: {err}", i + 1))?);
    }
    Ok(cases)
}

fn variants() -> Vec<(&'static str, AirLaw)> {
    let full = AirLaw::checked_in().expect("checked-in air law");
    let ground = AirLaw {
        path_freeze_delay_updates: u32::MAX,
        apex_delay_updates: 1e9,
        landing_uphill_speed_gain: 1.0,
        ..full.clone()
    };
    let path = AirLaw {
        path_freeze_delay_updates: 0,
        ..ground.clone()
    };
    let air = AirLaw {
        landing_uphill_speed_gain: 1.0,
        ..full.clone()
    };
    vec![
        ("ground", ground),
        ("path", path),
        ("air", air),
        ("air+landing", full),
    ]
}

#[derive(Default)]
pub struct Metrics {
    pub updates: usize,
    pub z_sq: f64,
    pub y_sq: f64,
    pub z_end: f64,
    pub agree: usize,
    pub takeoff_err: Vec<f64>,
    pub landing_err: Vec<f64>,
    /// Relative error of the horizontal distance covered after the observed landing (from two
    /// updates after it to the end of the segment), when at least 15 updates remain.
    pub post_landing: Vec<f64>,
}

fn edges(flags: &[bool]) -> (Vec<usize>, Vec<usize>) {
    let (mut up, mut down) = (Vec::new(), Vec::new());
    for i in 1..flags.len() {
        if flags[i] && !flags[i - 1] {
            up.push(i);
        }
        if !flags[i] && flags[i - 1] {
            down.push(i);
        }
    }
    (up, down)
}

/// For each observed edge, the distance in updates to the nearest predicted edge within 20.
fn edge_errors(observed: &[usize], predicted: &[usize]) -> Vec<f64> {
    observed
        .iter()
        .map(|&o| {
            predicted
                .iter()
                .map(|&p| p as f64 - o as f64)
                .filter(|d| d.abs() <= 20.0)
                .min_by(|a, b| a.abs().total_cmp(&b.abs()))
                .unwrap_or(f64::NAN)
        })
        .collect()
}

pub fn replay(case: &Case, law: &AirLaw) -> Result<Metrics, String> {
    let params =
        Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).map_err(|err| err.to_string())?;
    let ground = Ground::excitebike_lane(40.0);
    let initial = if case.seed.speed == 0.0 {
        State::at_rest(case.seed.position, case.seed.heading_deg)
    } else {
        params.seeded(
            case.seed.speed,
            case.seed.yaw_rate,
            case.seed.heading_deg,
            case.seed.movement,
            case.seed.position,
        )
    };
    let mut kart = RapierKart::with_ground(params, initial, &ground);
    kart.set_gravity(Some(RapierKart::measured_gravity()));
    kart.set_air_law(law.clone());
    let mut m = Metrics::default();
    let (mut model_air, mut ref_air) = (Vec::new(), Vec::new());
    let mut model_xz: Vec<[f64; 2]> = Vec::new();
    for (row, reference) in case.inputs.iter().zip(&case.reference) {
        kart.step(Input {
            throttle: row.throttle,
            brake: row.brake,
            steer: row.steer,
            ..Input::default()
        });
        let p = kart.body_position();
        let dz = p[2] - reference.position[2];
        let dy = p[1] - reference.position[1];
        m.z_sq += dz * dz;
        m.y_sq += dy * dy;
        m.z_end = dz;
        m.updates += 1;
        model_xz.push([p[0], p[2]]);
        model_air.push(kart.is_airborne());
        ref_air.push(reference.air);
    }
    m.agree = model_air
        .iter()
        .zip(&ref_air)
        .filter(|(a, b)| a == b)
        .count();
    let (ref_up, ref_down) = edges(&ref_air);
    let (mod_up, mod_down) = edges(&model_air);
    if let Some(&land) = ref_down.last() {
        let from = land + 2;
        let last = case.reference.len() - 1;
        if last >= from + 15 {
            let dist = |a: [f64; 2], b: [f64; 2]| (a[0] - b[0]).hypot(a[1] - b[1]);
            let obs = dist(
                [
                    case.reference[from].position[0],
                    case.reference[from].position[2],
                ],
                [
                    case.reference[last].position[0],
                    case.reference[last].position[2],
                ],
            );
            let model = dist(model_xz[from], model_xz[last]);
            if obs > 1.0 {
                m.post_landing.push((model - obs) / obs);
            }
        }
    }
    m.takeoff_err = edge_errors(&ref_up, &mod_up);
    m.landing_err = edge_errors(&ref_down, &mod_down);
    Ok(m)
}

fn mean(v: &[f64]) -> f64 {
    let ok: Vec<f64> = v.iter().copied().filter(|x| x.is_finite()).collect();
    if ok.is_empty() {
        f64::NAN
    } else {
        ok.iter().sum::<f64>() / ok.len() as f64
    }
}

fn mean_abs(v: &[f64]) -> f64 {
    let ok: Vec<f64> = v.iter().copied().filter(|x| x.is_finite()).collect();
    if ok.is_empty() {
        f64::NAN
    } else {
        ok.iter().map(|x| x.abs()).sum::<f64>() / ok.len() as f64
    }
}

pub fn report(cases: &[Case]) -> Result<String, String> {
    let mut out = String::new();
    let _ = writeln!(
        out,
        "{:<12} {:<6} {:>7} {:>9} {:>9} {:>9} {:>8} {:>10} {:>10}",
        "variant",
        "case",
        "updates",
        "z rmse",
        "y rmse",
        "z at end",
        "in air",
        "takeoff",
        "landing"
    );
    let _ = writeln!(
        out,
        "{:<12} {:<6} {:>7} {:>9} {:>9} {:>9} {:>8} {:>10} {:>10} {:>9} {:>9} {:>10}",
        "", "", "", "", "", "", "agree", "|err| upd", "|err| upd", "upd", "upd", "dist err %"
    );
    for (name, law) in variants() {
        let (mut z2, mut y2, mut n, mut agree) = (0.0, 0.0, 0usize, 0usize);
        let (mut up, mut down, mut post): (Vec<f64>, Vec<f64>, Vec<f64>) =
            (Vec::new(), Vec::new(), Vec::new());
        for case in cases {
            let m = replay(case, &law)?;
            let _ = writeln!(
                out,
                "{:<12} {:<6} {:>7} {:>9.2} {:>9.2} {:>9.2} {:>7.0}% {:>10.1} {:>10.1} {:>9.1} {:>9.1} {:>10.1}",
                name,
                case.id,
                m.updates,
                (m.z_sq / m.updates as f64).sqrt(),
                (m.y_sq / m.updates as f64).sqrt(),
                m.z_end,
                100.0 * m.agree as f64 / m.updates as f64,
                mean_abs(&m.takeoff_err),
                mean_abs(&m.landing_err),
                mean(&m.takeoff_err),
                mean(&m.landing_err),
                100.0 * mean(&m.post_landing)
            );
            z2 += m.z_sq;
            y2 += m.y_sq;
            n += m.updates;
            agree += m.agree;
            post.extend(m.post_landing);
            up.extend(m.takeoff_err);
            down.extend(m.landing_err);
        }
        let _ = writeln!(
            out,
            "{:<12} {:<6} {:>7} {:>9.2} {:>9.2} {:>9} {:>7.0}% {:>10.1} {:>10.1} {:>9.1} {:>9.1} {:>10.1}\n",
            name,
            "ALL",
            n,
            (z2 / n as f64).sqrt(),
            (y2 / n as f64).sqrt(),
            "",
            100.0 * agree as f64 / n as f64,
            mean_abs(&up),
            mean_abs(&down),
            mean(&up),
            mean(&down),
            100.0 * mean(&post)
        );
    }
    Ok(out)
}
