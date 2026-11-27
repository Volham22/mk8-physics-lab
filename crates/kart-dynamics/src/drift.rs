//! The drift: hop, entry, steady drift, charge, release and the mini-turbo (TODO item 17.8).
//!
//! Laws and constants come from `models/mk8dx-4.0.0-drift.v1.json` (see its `fit` and `note` fields and
//! the report section "Steady drift state"). Everything is in the drift frame: `dir` is +1 for a Left
//! drift and -1 for a Right drift, the stick is signed toward the drift, the slip angle is the heading minus
//! the direction of travel times `dir` (positive in a drift). Nothing here reads the emulator.
//!
//! Not modelled: stages 2 and 3 of the boost beyond the `PRMT` table values (untested, flagged in the model),
//! drifts on grass or in the air other than the hop, walls, other racers or equipment.

use serde::Deserialize;
use std::collections::BTreeMap;

use crate::interp;

#[derive(Debug, Clone, Deserialize)]
struct Hop {
    updates_to_landing: u32,
    direction_window_updates: u32,
    min_speed: f64,
    /// Yaw rate (Left frame) by update after the press; it covers the hop and the landing, where the yaw collapses.
    yaw_kick: Vec<f64>,
    /// Path speed change per update beyond the throttle law while hopping.
    extra: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct Yaw {
    target_by_stick: BTreeMap<String, f64>,
    approach: f64,
    /// Immediate change of the yaw rate per unit of stick change (item 23): the game's yaw jumps within 2 updates and then relaxes.
    jump_per_stick: f64,
}

#[derive(Debug, Clone, Deserialize)]
/// The path rate approaches the chassis yaw rate plus `gain x (slip - slip target)`, with the slip target a function of
/// the stick (item 23): at rest the path rate equals the yaw rate, so the steady slip is the target.
struct PathLaw {
    gain: f64,
    slip_target_by_stick: BTreeMap<String, f64>,
    approach: f64,
}

#[derive(Debug, Clone, Deserialize)]
/// The path speed (the length of the movement) follows the throttle law plus `extra_const + extra_per_stick x`.
struct SpeedLaw {
    extra_const: f64,
    extra_per_stick: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct Charge {
    initial_updates: u32,
    initial_step: f64,
    step_full_stick_in: f64,
    step_other: f64,
    thresholds: [f64; 3],
}

#[derive(Debug, Clone, Deserialize)]
struct Release {
    /// Yaw rate in the drift frame by update after the release (the chassis swings back toward the path), the same
    /// for every stick and charge seen (item 24); after the table, or with the stick deflected, the ground step.
    yaw_template: Vec<f64>,
    /// Persistence of the movement part across the chassis axis per update (0.745 on the ground, item 24).
    lateral_keep: f64,
    end_slip_deg: f64,
    /// Forward speed change per update beyond the throttle law after a release without a boost.
    friction: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct BoostStage {
    pub duration_updates: u32,
    pub cap_scale: f64,
    pub accel_extra: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct BoostLaw {
    ramp_start: f64,
    ramp_per_update: f64,
    stages: Vec<BoostStage>,
}

#[derive(Debug, Clone, Deserialize)]
struct DriftParameters {
    hop: Hop,
    yaw: Yaw,
    path: PathLaw,
    speed: SpeedLaw,
    charge: Charge,
    release: Release,
    boost: BoostLaw,
}

#[derive(Debug, Clone, Deserialize)]
struct Header {
    id: String,
    game_version: String,
    main_build_id: String,
    synthetic: bool,
}

/// The drift laws, from `models/mk8dx-4.0.0-drift.v1.json`.
#[derive(Debug, Clone)]
pub struct DriftLaw {
    pub id: String,
    pub game_version: String,
    pub main_build_id: String,
    p: DriftParameters,
    yaw_knots: Vec<f64>,
    yaw_values: Vec<f64>,
    slip_knots: Vec<f64>,
    slip_values: Vec<f64>,
}

impl DriftLaw {
    pub fn from_json(doc: &str) -> Result<Self, String> {
        let value: serde_json::Value = serde_json::from_str(doc).map_err(|e| e.to_string())?;
        let header: Header = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if header.synthetic {
            return Err(format!("{} is synthetic", header.id));
        }
        let p: DriftParameters = serde_json::from_value(value["parameters"].clone())
            .map_err(|e| format!("drift: {e}"))?;
        let table = |m: &BTreeMap<String, f64>| -> Result<(Vec<f64>, Vec<f64>), String> {
            let mut pairs: Vec<(f64, f64)> = m
                .iter()
                .map(|(k, v)| k.parse::<f64>().map(|k| (k, *v)).map_err(|e| e.to_string()))
                .collect::<Result<_, _>>()?;
            pairs.sort_by(|a, b| a.0.total_cmp(&b.0));
            Ok((
                pairs.iter().map(|x| x.0).collect(),
                pairs.iter().map(|x| x.1).collect(),
            ))
        };
        let (yaw_knots, yaw_values) = table(&p.yaw.target_by_stick)?;
        let (slip_knots, slip_values) = table(&p.path.slip_target_by_stick)?;
        Ok(Self {
            id: header.id,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
            yaw_knots,
            yaw_values,
            slip_knots,
            slip_values,
            p,
        })
    }

    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(include_str!("../../../models/mk8dx-4.0.0-drift.v1.json"))
    }

    /// Charge counter step at `ticks` updates after the landing, with the stick `x` toward the drift.
    pub fn charge_step(&self, ticks: u32, x: f64) -> f64 {
        let c = &self.p.charge;
        if ticks < c.initial_updates {
            c.initial_step
        } else if x >= 0.999 {
            c.step_full_stick_in
        } else {
            c.step_other
        }
    }

    /// The boost stage (0, 1, 2) reached by `charge`, or `None` below the first threshold.
    pub fn stage(&self, charge: f64) -> Option<usize> {
        self.p.charge.thresholds.iter().rposition(|t| charge >= *t)
    }

    pub fn boost_stage(&self, stage: usize) -> &BoostStage {
        &self.p.boost.stages[stage]
    }

    pub fn hop_updates(&self) -> u32 {
        self.p.hop.updates_to_landing
    }
}

/// Where the kart is in a drift.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Phase {
    /// The hop: `k` updates since the `h` press. The direction is set by the first stick deflection within the window.
    Hop,
    /// The steady drift, `ticks` updates since the landing.
    Active,
    /// After the release: the path straightens slowly and a boost may run.
    Released,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DriftState {
    pub phase: Phase,
    /// +1 Left, -1 Right, 0 not set yet.
    pub dir: f64,
    /// Updates since the press (hop) or the landing (active).
    pub k: u32,
    /// Length of the movement vector (the path speed). The forward speed is `path_speed * cos(slip)`.
    pub path_speed: f64,
    /// Updates since the press.
    pub total: u32,
    pub charge: f64,
    /// Direction of travel, degrees, same convention as the heading.
    pub path_deg: f64,
    /// Path rate in the drift frame (degrees per update, positive when the path follows the drift direction).
    pub path_rate: f64,
    /// Forward speed (the movement along the chassis axis) after the release.
    pub fwd_speed: f64,
    /// The stick toward the drift at the previous update (for the yaw jump on a stick change).
    pub prev_x: f64,
    /// Deviation of the yaw rate from the entry table caused by a stick change inside the table (item 25).
    pub yaw_dev: f64,
    /// The boost running after a release: stage and updates left.
    pub boost: Option<(usize, u32)>,
}

fn wrap(deg: f64) -> f64 {
    (deg + 180.0).rem_euclid(360.0) - 180.0
}

/// Everything the drift step needs from the ground step it replaces.
pub struct DriftOut {
    pub speed: f64,
    pub yaw_rate: f64,
    pub heading_deg: f64,
    pub movement: [f64; 3],
    pub next: Option<DriftState>,
}

/// A kart frame: the state before the update (`prev`) or the result of the ordinary ground step (`ground`).
pub struct Frame {
    pub speed: f64,
    pub yaw_rate: f64,
    pub heading_deg: f64,
    pub movement: [f64; 3],
}

/// What the world supplies to one drift update.
#[derive(Clone, Copy)]
pub struct DriftInput<'a> {
    pub steer: i8,
    /// The `d` stick modifier is held (half deflection).
    pub half_stick: bool,
    /// `h` is held at this update.
    pub held: bool,
    /// The speed law's drive term (throttle step, coast or brake) for a given speed, from the ground law.
    pub drive: &'a dyn Fn(f64) -> f64,
    pub limit: f64,
}

impl DriftLaw {
    /// Starts a hop when `h` goes down on the ground at speed.
    pub fn press(&self, speed: f64, heading_deg: f64, movement: [f64; 3]) -> Option<DriftState> {
        (speed >= self.p.hop.min_speed).then(|| DriftState {
            phase: Phase::Hop,
            dir: 0.0,
            k: 0,
            path_speed: movement[0].hypot(movement[2]).max(speed),
            total: 0,
            charge: 0.0,
            path_deg: path_of(movement, heading_deg),
            path_rate: 0.0,
            prev_x: 1.0,
            yaw_dev: 0.0,
            fwd_speed: 0.0,
            boost: None,
        })
    }

    /// One update of the drift. `ground` is what the ordinary ground step produced (speed, yaw, heading, movement); the
    /// phases below keep, replace or adjust it. `steer` is the stick (+1 Left), `half` the `d` modifier, `held` the `h` key.
    pub fn step(
        &self,
        d: DriftState,
        prev: &Frame,
        ground: &Frame,
        input: DriftInput<'_>,
    ) -> DriftOut {
        let mut d = d;
        let p = &self.p;
        let steer = input.steer;
        let held = input.held;
        let stick = f64::from(steer) * if input.half_stick { 0.5 } else { 1.0 };
        match d.phase {
            Phase::Hop => {
                if d.dir == 0.0 && steer != 0 && d.k <= p.hop.direction_window_updates {
                    d.dir = f64::from(steer);
                }
                if !held {
                    // `h` released in the hop: no drift (the ordinary step stands).
                    return DriftOut {
                        speed: ground.speed,
                        yaw_rate: ground.yaw_rate,
                        heading_deg: ground.heading_deg,
                        movement: ground.movement,
                        next: None,
                    };
                }
                let k = d.k as usize;
                let kick = if d.dir != 0.0 {
                    p.hop.yaw_kick.get(k).copied().unwrap_or(0.0) * d.dir
                } else {
                    ground.yaw_rate
                };
                let heading = if d.dir != 0.0 {
                    prev.heading_deg + kick
                } else {
                    ground.heading_deg
                };
                // The path is held in the hop (no path rotation in flight); the speed follows the throttle law.
                d.path_speed = (d.path_speed + (input.drive)(d.path_speed) + p.hop.extra).max(0.0);
                let theta = d.path_deg.to_radians();
                let movement = [d.path_speed * theta.sin(), 0.0, d.path_speed * theta.cos()];
                let v = d.path_speed * wrap(heading - d.path_deg).to_radians().cos();
                d.k += 1;
                d.total += 1;
                if d.k > p.hop.updates_to_landing {
                    if d.dir == 0.0 {
                        return DriftOut {
                            speed: ground.speed,
                            yaw_rate: kick,
                            heading_deg: heading,
                            movement: ground.movement,
                            next: None,
                        };
                    }
                    d.phase = Phase::Active;
                    d.k = 0;
                    d.path_rate = 0.0;
                }
                DriftOut {
                    speed: v,
                    yaw_rate: kick,
                    heading_deg: heading,
                    movement,
                    next: Some(d),
                }
            }
            Phase::Active => {
                let x = stick * d.dir;
                if !held {
                    d.phase = Phase::Released;
                    d.boost = self
                        .stage(d.charge)
                        .map(|s| (s, self.boost_stage(s).duration_updates));
                    d.k = 0;
                    d.fwd_speed =
                        d.path_speed * wrap(prev.heading_deg - d.path_deg).to_radians().cos();
                    return self.released(d, prev, ground, input);
                }
                let y = &p.yaw;
                let target = interp(&self.yaw_knots, &self.yaw_values, x);
                // The drift owns the yaw rate (in the drift frame, from the previous state).
                let r_prev = d.dir * prev.yaw_rate;
                let r = match p.hop.yaw_kick.get(d.total as usize) {
                    // Still inside the entry table (the mean landing collapse with the stick fully in). A stick change here
                    // adds the same jump and relaxation as outside the table, as a deviation from that baseline.
                    Some(k) => {
                        let base = interp(&self.yaw_knots, &self.yaw_values, 1.0);
                        d.yaw_dev = (1.0 - y.approach) * d.yaw_dev
                            + y.jump_per_stick * (x - d.prev_x)
                            + y.approach * (target - base);
                        *k + d.yaw_dev
                    }
                    None => {
                        r_prev + y.jump_per_stick * (x - d.prev_x) + y.approach * (target - r_prev)
                    }
                };
                d.prev_x = x;
                let heading = prev.heading_deg + d.dir * r;
                let slip = d.dir * wrap(heading - d.path_deg);
                let slip_target = interp(&self.slip_knots, &self.slip_values, x);
                let want = r + p.path.gain * (slip - slip_target);
                d.path_rate += p.path.approach * (want - d.path_rate);
                d.path_deg = wrap(d.path_deg + d.dir * d.path_rate);
                let s = &p.speed;
                d.path_speed = (d.path_speed
                    + (input.drive)(d.path_speed)
                    + s.extra_const
                    + s.extra_per_stick * x)
                    .max(0.0);
                let theta = d.path_deg.to_radians();
                let movement = [d.path_speed * theta.sin(), 0.0, d.path_speed * theta.cos()];
                let v = d.path_speed * wrap(heading - d.path_deg).to_radians().cos();
                d.charge += self.charge_step(d.k, x);
                d.k += 1;
                d.total += 1;
                DriftOut {
                    speed: v,
                    yaw_rate: d.dir * r,
                    heading_deg: heading,
                    movement,
                    next: Some(d),
                }
            }
            Phase::Released => self.released(d, prev, ground, input),
        }
    }

    fn released(
        &self,
        mut d: DriftState,
        prev: &Frame,
        ground: &Frame,
        input: DriftInput<'_>,
    ) -> DriftOut {
        let p = &self.p;
        // The chassis swings back toward the path with a yaw rate that does not depend on the stick or the charge.
        let (heading, yaw_rate) = match p.release.yaw_template.get(d.k as usize) {
            Some(t) if input.steer == 0 => (prev.heading_deg + d.dir * t, d.dir * t),
            _ => (ground.heading_deg, ground.yaw_rate),
        };
        d.k += 1;
        // Forward speed: the throttle law, plus the boost or the friction.
        let mut v = d.fwd_speed + (input.drive)(d.fwd_speed);
        if let Some((stage, left)) = d.boost {
            let b = self.boost_stage(stage);
            let j = f64::from(b.duration_updates - left);
            let extra = (p.boost.ramp_start + p.boost.ramp_per_update * j).min(b.accel_extra);
            v = (v + extra).min(b.cap_scale * input.limit);
            d.boost = if left > 1 {
                Some((stage, left - 1))
            } else {
                None
            };
        } else {
            v += p.release.friction;
        }
        v = v.max(0.0);
        // Ground frame law with the release persistence: the part across the axis decays slowly.
        let h = heading.to_radians();
        let fwd = [h.sin(), h.cos()];
        let theta = d.path_deg.to_radians();
        let m = [d.path_speed * theta.sin(), d.path_speed * theta.cos()];
        let along = m[0] * fwd[0] + m[1] * fwd[1];
        let k = p.release.lateral_keep;
        let movement = [
            v * fwd[0] + k * (m[0] - along * fwd[0]),
            0.0,
            v * fwd[1] + k * (m[1] - along * fwd[1]),
        ];
        d.path_speed = movement[0].hypot(movement[2]);
        d.path_deg = path_of(movement, heading);
        d.fwd_speed = v;
        let done = wrap(heading - d.path_deg).abs() < p.release.end_slip_deg && d.boost.is_none();
        DriftOut {
            speed: v,
            yaw_rate,
            heading_deg: heading,
            movement,
            next: if done { None } else { Some(d) },
        }
    }
}

fn path_of(movement: [f64; 3], heading_deg: f64) -> f64 {
    if movement[0].hypot(movement[2]) > 1e-9 {
        movement[0].atan2(movement[2]).to_degrees()
    } else {
        heading_deg
    }
}
