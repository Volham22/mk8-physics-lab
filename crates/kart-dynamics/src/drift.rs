//! The drift: hop, entry, steady drift, charge, release and the mini-turbo.
//!
//! Laws and constants come from `models/mk8dx-4.0.0-drift.v6.json` (report sections "Drift model v2" to "Drift model v6"). They follow the
//! game's own state variables, read per update from the physics object: a direction of motion `d` with a speed `s` along
//! it, a drift angle between `d` and the chassis, and a lateral velocity that decays. In every phase
//!
//! ```text
//! heading  = direction + dir * angle
//! movement = s * direction + lateral
//! ```
//!
//! and the movement is scaled down when its part along the direction is above a cap (`MovementCap`).
//!
//! Everything is in the drift frame: `dir` is +1 for a Left drift and -1 for a Right drift, the stick is signed toward the
//! drift and angles are positive toward it. Nothing here reads the emulator.
//!
//! A long turn at full stick without `h` starts a weaker drift by itself (the automatic drift).
//!
//! Grass halves the throttle limit, changes the grip and ends a drift with `h` after 12 updates (`OffRoad`).
//!
//! Not modelled: the air other than the hop, walls, other racers or equipment.

use serde::Deserialize;

#[derive(Debug, Clone, Deserialize)]
struct Hop {
    updates_to_landing: u32,
    /// The stick sum of the hop: this much toward the stick at the press, then `stick_sum_step` per update.
    stick_sum_press: f64,
    stick_sum_step: f64,
    min_speed: f64,
    angle: HopAngle,
    /// Off the ground the filtered stick goes to `stick_scale` times the stick, at `stick_rate_const + stick_rate_per_speed * s`.
    stick_scale: f64,
    stick_rate_const: f64,
    stick_rate_per_speed: f64,
}

/// The angle in the hop closes `approach` of the distance to `per_stick_sum` times the stick sum, at most `max_target`.
#[derive(Debug, Clone, Deserialize)]
struct HopAngle {
    per_stick_sum: f64,
    max_target: f64,
    approach: f64,
    /// Below the lowest drift speed `max_target` is scaled by a line from this at rest to 1.
    slow_scale: f64,
}

/// The drift angle closes `approach` of the distance to `target` per update, at least `min_step` and at most
/// `max_step` (radians).
#[derive(Debug, Clone, Deserialize)]
struct Angle {
    target: f64,
    approach: f64,
    min_step: f64,
    #[serde(default = "no_limit")]
    max_step: f64,
}

fn no_limit() -> f64 {
    f64::INFINITY
}

impl Angle {
    fn step(&self, angle: f64) -> f64 {
        let left = self.target - angle;
        (self.approach * left)
            .clamp(self.min_step, self.max_step)
            .min(left)
    }
}

#[derive(Debug, Clone, Deserialize)]
struct Speeds {
    /// A drift needs a speed above this part of the throttle limit.
    reference_scale: f64,
}

/// The drift that a long turn at full stick starts without `h`.
#[derive(Debug, Clone, Deserialize)]
struct Automatic {
    /// Per update the stick sum keeps `stick_sum_keep` and gains `stick_sum_step` times the stick; at `stick_sum_start` the
    /// drift starts on the next update.
    stick_sum_step: f64,
    stick_sum_keep: f64,
    stick_sum_start: f64,
    angle: Angle,
    /// Rotation toward the drift on top of the ground steering: this much more per update, every update, up to `yaw_max`.
    yaw_step: f64,
    yaw_max: f64,
    charge_step: f64,
    swing_per_angle: f64,
    /// At the end the angle a goes to a (1 - sin(fade_step n)) after n updates.
    fade_step: f64,
}

/// Rotation of the direction of motion in a drift, radians per update.
#[derive(Debug, Clone, Deserialize)]
struct Yaw {
    stick_filter: f64,
    /// What a half stick toward or away from the drift is worth (full is 1 and -1).
    half_stick_in: f64,
    half_stick_out: f64,
    /// Yaw per unit of filtered stick, `[constant, per unit of speed]`, toward and away from the drift.
    gain_in: [f64; 2],
    gain_out: [f64; 2],
    /// The part every drift has, times the square of a ramp from 0 to 1.
    base: f64,
    base_ramp_per_update: f64,
    /// The rotation away from the drift after the landing: `counter_rate` of what is left of `counter_total` per update.
    counter_total: f64,
    counter_rate: f64,
    counter_min: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct PathLaw {
    /// Part of the lateral velocity kept per update with full grip, and what a drift adds to it.
    lateral_keep: f64,
    drift_keep_extra: f64,
    /// The kept part is at most this.
    max_keep: f64,
}

/// What grass changes.
#[derive(Debug, Clone, Deserialize)]
struct OffRoad {
    /// On the throttle limit and on the cap of a boost.
    limit_scale: f64,
    /// On the speed above that limit, on the gains of speed and on the kept lateral velocity.
    speed_keep: f64,
    /// The grip on grass, in place of `PathLaw::lateral_keep`.
    lateral_keep: f64,
    /// A counter gains this per update on grass in a hop or a drift with `h`; at `count_end` the drift ends without a boost.
    count_step: f64,
    count_end: f64,
}

/// The speed laws along the direction of motion (`DriftLaw::speed_law`).
#[derive(Debug, Clone, Deserialize)]
struct SpeedLaw {
    /// Rate of the throttle law in a drift with `h`, in place of the ground rate.
    drift_throttle_rate: f64,
    /// The throttle gains at most this per update.
    max_gain: f64,
    /// The gain is multiplied by the absolute cosine between the chassis and the velocity, at least this.
    min_alignment: f64,
    /// Turn drag in a drift: `turn_drag s min(s q^2 / limit, 1)`.
    turn_drag: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct Charge {
    step_full_stick_in: f64,
    step_other: f64,
    thresholds: [f64; 3],
}

#[derive(Debug, Clone, Deserialize)]
struct Release {
    /// The grip after a release: the keep of the surface and this (at most 1) for `hold_updates` (without a boost, then for
    /// the boost of each stage), then `keep_step` per update back.
    keep_gain: f64,
    hold_updates: Vec<u32>,
    /// The hold after a hop that lands with a stick sum of 0.
    plain_hop_hold_updates: u32,
    keep_step: f64,
    /// The chassis swings back at `swing_per_angle` times the drift angle at the release, times `swing_keep` per update.
    swing_per_angle: f64,
    swing_keep: f64,
    /// Below this (radians per update) the swing stops.
    swing_end: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct BoostStage {
    /// Counted with the update of the release.
    pub duration_updates: u32,
    pub accel_extra: f64,
}

/// The limit on the length of the movement: the largest of the throttle limit, the cap of a running boost and `floor`. It
/// falls by at most `fall_per_update`.
#[derive(Debug, Clone, Deserialize)]
struct MovementCap {
    floor: f64,
    fall_per_update: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct BoostLaw {
    /// A boost stops at this multiple of the throttle limit.
    cap_scale: f64,
    /// Above the throttle limit after a boost the speed is multiplied by this per update.
    overspeed_keep: f64,
    movement_cap: MovementCap,
    stages: Vec<BoostStage>,
}

#[derive(Debug, Clone, Deserialize)]
struct DriftParameters {
    hop: Hop,
    angle: Angle,
    yaw: Yaw,
    path: PathLaw,
    speed: SpeedLaw,
    charge: Charge,
    release: Release,
    boost: BoostLaw,
    speeds: Speeds,
    automatic: Automatic,
    off_road: OffRoad,
}

#[derive(Debug, Clone, Deserialize)]
struct Header {
    id: String,
    game_version: String,
    main_build_id: String,
    synthetic: bool,
}

/// The drift laws, from `models/mk8dx-4.0.0-drift.v6.json`.
#[derive(Debug, Clone)]
pub struct DriftLaw {
    pub id: String,
    pub game_version: String,
    pub main_build_id: String,
    p: DriftParameters,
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
        if p.boost.stages.len() != p.charge.thresholds.len() {
            return Err("drift: one boost stage per charge threshold".into());
        }
        if p.release.hold_updates.len() != p.boost.stages.len() + 1
            || p.release.hold_updates.contains(&0)
        {
            return Err("drift: one grip hold without a boost and one per boost stage".into());
        }
        Ok(Self {
            id: header.id,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
            p,
        })
    }

    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(include_str!("../../../models/mk8dx-4.0.0-drift.v6.json"))
    }

    /// Charge counter step of one update after the landing, with the stick `x` toward the drift (unfiltered).
    pub fn charge_step(&self, x: f64) -> f64 {
        let c = &self.p.charge;
        if x >= 0.999 {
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
    /// The hop: `k` updates since the `h` press. The stick sum at the landing sets the direction.
    Hop,
    /// The steady drift, `k` updates since the landing.
    Active,
    /// After the release: the grip comes back slowly and a boost may run.
    Released,
    /// The automatic drift of a long turn, `k` updates since its start.
    Automatic,
    /// After an automatic drift: the angle closes smoothly, `k` updates since its end. A boost may run.
    Fading,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DriftState {
    pub phase: Phase,
    /// +1 Left, -1 Right, 0 in a hop.
    pub dir: f64,
    /// Sum of the raw stick in the hop, + is Left.
    pub stick_sum: f64,
    /// Updates since the press (hop), the landing (active) or the release.
    pub k: u32,
    pub charge: f64,
    /// Direction of the game's motion vector, degrees, same convention as the heading.
    pub direction_deg: f64,
    /// Speed along that direction.
    pub speed: f64,
    /// The rest of the velocity (world x and z).
    pub lateral: [f64; 2],
    /// Part of the lateral velocity kept per update, and the updates before it starts to fall back.
    pub keep: f64,
    pub hold: u32,
    /// Counter of the updates on grass in a hop or a drift with `h` (see `OffRoad`).
    pub off_road: f64,
    /// Angle from the direction of motion to the chassis, radians toward the drift (toward Left while `dir` is 0).
    pub angle: f64,
    /// The angle when an automatic drift ended.
    pub fade_from: f64,
    /// Filtered stick, + is Left as in the ground laws.
    pub stick: f64,
    /// Ramp of the drift's own yaw, 0 to 1.
    pub ramp: f64,
    /// What is done of the rotation away from the drift after the landing, radians.
    pub counter: f64,
    /// Yaw of the swing back after a release, radians per update, + is Left.
    pub swing: f64,
    /// Direction of travel (of the whole movement), degrees.
    pub path_deg: f64,
    /// Length of the movement vector.
    pub path_speed: f64,
    /// The limit on the movement at the last update (see `MovementCap`).
    pub cap: f64,
    /// The boost running after a release: stage and updates left.
    pub boost: Option<(usize, u32)>,
}

/// The kart after a drift update.
pub struct DriftOut {
    /// Forward speed: the movement along the chassis.
    pub speed: f64,
    pub yaw_rate: f64,
    pub heading_deg: f64,
    pub movement: [f64; 3],
    /// Filtered stick, handed to the ground laws when the drift ends.
    pub stick: f64,
    pub next: Option<DriftState>,
}

/// The kart when `h` goes down.
pub struct Entry {
    pub speed: f64,
    pub heading_deg: f64,
    pub movement: [f64; 3],
    pub stick: f64,
    pub off_road: bool,
}

/// What the world supplies to one drift update.
#[derive(Clone, Copy)]
pub struct DriftInput<'a> {
    pub steer: i8,
    /// The `d` stick modifier is held (half deflection).
    pub half_stick: bool,
    /// `h` is held at this update.
    pub held: bool,
    pub throttle: bool,
    pub brake: bool,
    /// The kart is on grass. In a hop this is false while the kart is in the air.
    pub off_road: bool,
    /// Rate of the ground throttle law.
    pub throttle_rate: f64,
    /// The drive term of the ground speed law at a speed, used when the throttle is not held alone (coast or brake).
    pub drive: &'a dyn Fn(f64) -> f64,
    pub limit: f64,
    /// Cap of a boost of the ground laws (a Mushroom), 0 when none runs.
    pub ground_boost_cap: f64,
    /// The ground steering laws at a speed: yaw (degrees per update) at full stick, and the filtered stick one update later.
    pub ground_yaw: &'a dyn Fn(f64) -> f64,
    pub ground_stick: &'a dyn Fn(f64, f64, i8) -> f64,
    /// Turn drag of the ground laws: the speed lost per unit of speed at full stick.
    pub turn_drag: f64,
}

fn unit(deg: f64) -> [f64; 2] {
    let r = deg.to_radians();
    [r.sin(), r.cos()]
}

fn dot(a: [f64; 2], b: [f64; 2]) -> f64 {
    a[0] * b[0] + a[1] * b[1]
}

/// The part of `v` across the direction `d`.
fn across(v: [f64; 2], d: [f64; 2]) -> [f64; 2] {
    let along = dot(v, d);
    [v[0] - along * d[0], v[1] - along * d[1]]
}

fn gain(g: [f64; 2], speed: f64) -> f64 {
    g[0] + g[1] * speed
}

impl DriftLaw {
    /// Starts a hop when `h` goes down on the ground at speed. `released` is the drift whose release is still running: its
    /// direction, lateral velocity, grip and swing go on.
    pub fn press(&self, kart: &Entry, released: Option<DriftState>) -> Option<DriftState> {
        if kart.speed < self.p.hop.min_speed {
            return None;
        }
        let m = [kart.movement[0], kart.movement[2]];
        let d = unit(kart.heading_deg);
        let carried = released.unwrap_or(DriftState {
            phase: Phase::Hop,
            dir: 0.0,
            stick_sum: 0.0,
            k: 0,
            charge: 0.0,
            direction_deg: kart.heading_deg,
            speed: dot(m, d),
            lateral: across(m, d),
            keep: self.surface_keep(kart.off_road),
            hold: 0,
            off_road: 0.0,
            angle: 0.0,
            fade_from: 0.0,
            stick: kart.stick,
            ramp: 0.0,
            counter: 0.0,
            swing: 0.0,
            path_deg: 0.0,
            path_speed: 0.0,
            // the cap is not known here; it was at least the speed
            cap: dot(m, d),
            boost: None,
        });
        Some(DriftState {
            phase: Phase::Hop,
            dir: 0.0,
            stick_sum: 0.0,
            k: 0,
            charge: 0.0,
            // the angle of an automatic drift goes on into the hop
            angle: if carried.dir == 0.0 {
                carried.angle
            } else {
                carried.dir * carried.angle
            },
            off_road: 0.0,
            ramp: 0.0,
            counter: 0.0,
            ..carried
        })
    }

    /// The stick sum of the automatic drift after one update: `stick` in key units (+ is Left), `counts` when the kart is
    /// fast enough, on the ground, not boosted and in no other drift.
    pub fn stick_sum(&self, sum: f64, stick: f64, counts: bool) -> f64 {
        let a = &self.p.automatic;
        a.stick_sum_keep * sum
            + if counts {
                a.stick_sum_step * stick
            } else {
                0.0
            }
    }

    /// Whether the stick sum starts an automatic drift.
    pub fn starts_automatic(&self, sum: f64) -> bool {
        sum.abs() >= self.p.automatic.stick_sum_start
    }

    pub fn min_drift_speed(&self, limit: f64) -> f64 {
        self.p.speeds.reference_scale * limit
    }

    /// Starts an automatic drift toward the sign of `sum`. `released` as in `press`.
    pub fn start_automatic(
        &self,
        kart: &Entry,
        sum: f64,
        released: Option<DriftState>,
    ) -> Option<DriftState> {
        let start = self.press(kart, released)?;
        let dir = sum.signum();
        Some(DriftState {
            phase: Phase::Automatic,
            dir,
            angle: dir * start.angle,
            ..start
        })
    }

    /// One update of the drift. `prev_heading_deg` is the chassis heading before it. `None` in `next` ends the drift: the
    /// ground laws go on from the returned state.
    pub fn step(&self, d: DriftState, prev_heading_deg: f64, input: DriftInput<'_>) -> DriftOut {
        let mut d = d;
        let mut done = false;
        d.off_road = if input.off_road && matches!(d.phase, Phase::Hop | Phase::Active) {
            d.off_road + self.p.off_road.count_step
        } else {
            0.0
        };
        // 1e-9: the counter of the game stops at 1
        let on_course = d.off_road < self.p.off_road.count_end - 1e-9;
        match d.phase {
            Phase::Hop => {
                let lands = d.k + 1 >= self.p.hop.updates_to_landing;
                let starts = input.held && on_course && self.fast_enough(&d, &input);
                self.hop_state(&mut d, &input);
                if lands {
                    d.dir = match d.stick_sum {
                        0.0 => 0.0,
                        sum => sum.signum(),
                    };
                    // from here on the angle is toward the drift
                    d.angle *= if d.dir == 0.0 { 1.0 } else { d.dir };
                }
                if lands && (d.dir == 0.0 || !starts) {
                    self.failed_landing(&mut d, &input);
                    Self::enter(&mut d, Phase::Released);
                } else {
                    self.hop(&mut d, &input);
                    if lands {
                        Self::enter(&mut d, Phase::Active);
                    }
                }
            }
            Phase::Active
                if input.held && input.throttle && on_course && self.fast_enough(&d, &input) =>
            {
                self.drift(&mut d, &input);
            }
            Phase::Active => {
                // Only letting go of `h` gives the boost: with the throttle, below the lowest speed or
                // on grass the charge is lost.
                let boosts = !input.held && input.throttle && on_course;
                self.release(&mut d, &input, boosts);
                Self::enter(&mut d, Phase::Released);
            }
            Phase::Released => {
                self.roll(&mut d, &input);
                d.k += 1;
            }
            Phase::Automatic => {
                let goes_on = f64::from(input.steer) * d.dir > 0.0
                    && !input.half_stick
                    && input.throttle
                    && self.fast_enough(&d, &input);
                if goes_on {
                    self.automatic(&mut d, &input);
                } else {
                    self.end_automatic(&mut d, &input);
                    Self::enter(&mut d, Phase::Fading);
                }
            }
            Phase::Fading => {
                d.k += 1;
                let turned = self.p.automatic.fade_step * f64::from(d.k);
                d.angle = d.fade_from * (1.0 - turned.min(std::f64::consts::FRAC_PI_2).sin());
                self.roll(&mut d, &input);
            }
        }
        // A boost still counts on its last update, when the speed law clears it.
        let boosted = d.boost.is_some();
        self.speed_law(&mut d, prev_heading_deg, &input);
        done |= match d.phase {
            Phase::Released => d.k > 0 && self.settled(&d, &input),
            Phase::Fading => d.k > 0 && d.swing == 0.0 && self.settled(&d, &input),
            _ => false,
        };
        let side = if d.dir == 0.0 { 1.0 } else { d.dir };
        let heading_deg = d.direction_deg + side * d.angle.to_degrees();
        let u = unit(d.direction_deg);
        let mut m = [d.speed * u[0] + d.lateral[0], d.speed * u[1] + d.lateral[1]];
        self.update_cap(&mut d, boosted, &input);
        if dot(m, u) > d.cap {
            // `speed` and `lateral` keep their values, as in the game: only the step of the position is shorter.
            let scale = d.cap / m[0].hypot(m[1]);
            m = m.map(|x| x * scale);
        }
        d.path_speed = m[0].hypot(m[1]);
        d.path_deg = if d.path_speed > 1e-9 {
            m[0].atan2(m[1]).to_degrees()
        } else {
            heading_deg
        };
        DriftOut {
            speed: dot(m, unit(heading_deg)),
            yaw_rate: heading_deg - prev_heading_deg,
            heading_deg,
            movement: [m[0], 0.0, m[1]],
            stick: d.stick,
            next: (!done).then_some(d),
        }
    }

    fn update_cap(&self, d: &mut DriftState, boosted: bool, input: &DriftInput<'_>) {
        let b = &self.p.boost;
        let boost_cap = if boosted {
            b.cap_scale * input.limit
        } else {
            0.0
        };
        d.cap = (d.cap - b.movement_cap.fall_per_update)
            .max(b.movement_cap.floor)
            .max(input.limit)
            .max(boost_cap)
            .max(input.ground_boost_cap);
    }

    fn enter(d: &mut DriftState, phase: Phase) {
        d.phase = phase;
        d.k = 0;
    }

    fn fast_enough(&self, d: &DriftState, input: &DriftInput<'_>) -> bool {
        d.speed > self.min_drift_speed(input.limit)
    }

    /// The grip is back, no boost runs and the speed gained by one is gone: the ground laws can go on.
    fn settled(&self, d: &DriftState, input: &DriftInput<'_>) -> bool {
        // The ground laws have the grip of the road only, so on grass the state goes on.
        !input.off_road
            && d.keep <= self.p.path.lateral_keep
            && d.boost.is_none()
            && d.speed <= input.limit
    }

    /// Turns the direction of motion by `yaw` (radians, + is Left). The turn itself does not change the velocity: what the
    /// speed loses along the direction goes to the lateral velocity, which then decays by `keep`. `along` is the speed that
    /// stays along the new direction (all of it, except at a release).
    fn turn(d: &mut DriftState, yaw: f64, along: f64, keep: f64) {
        let old = unit(d.direction_deg);
        d.direction_deg += yaw.to_degrees();
        let new = unit(d.direction_deg);
        d.lateral = [0, 1].map(|i| keep * (d.lateral[i] + d.speed * old[i] - along * new[i]));
        d.speed = along;
    }

    /// The speed along the direction of motion after the turn of this update, in the order of the game: turn drag, the loss
    /// above the limit, the throttle, a boost. `chassis_deg` is the chassis heading of the update before, which the game
    /// uses here.
    fn speed_law(&self, d: &mut DriftState, chassis_deg: f64, input: &DriftInput<'_>) {
        let p = &self.p.speed;
        let mut s = d.speed;
        let (limit_scale, speed_keep) = self.surface(input.off_road);
        let throttle_limit = input.limit * limit_scale;
        let cap = d
            .boost
            .map_or(0.0, |_| self.p.boost.cap_scale * input.limit);
        if d.boost.is_none() {
            let q2 = d.stick * d.stick;
            s -= s * match d.phase {
                Phase::Active if d.dir * d.stick <= 0.0 => 0.0,
                Phase::Active | Phase::Automatic => {
                    p.turn_drag * (s * q2 / input.limit).clamp(0.0, 1.0)
                }
                Phase::Hop | Phase::Released | Phase::Fading => input.turn_drag * q2,
            };
        }
        if s > input.limit.max(cap) {
            s *= self.p.boost.overspeed_keep;
        }
        if !input.throttle || input.brake {
            s += (input.drive)(s);
        } else if s < throttle_limit {
            let rate = if d.phase == Phase::Active {
                p.drift_throttle_rate
            } else {
                input.throttle_rate
            };
            let u = unit(d.direction_deg);
            let v = [s * u[0] + d.lateral[0], s * u[1] + d.lateral[1]];
            let length = v[0].hypot(v[1]);
            let alignment = if length > 1e-9 {
                (dot(v, unit(chassis_deg)) / length).abs()
            } else {
                1.0
            };
            s += (rate * (throttle_limit - s)).min(p.max_gain)
                * alignment.max(p.min_alignment)
                * speed_keep;
        } else {
            s *= speed_keep;
        }
        if let Some((stage, left)) = d.boost {
            s = (s + self.boost_stage(stage).accel_extra * speed_keep).min(cap * limit_scale);
            d.boost = (left > 1).then_some((stage, left - 1));
        }
        d.speed = s.max(0.0);
    }

    /// The factors of the surface on the limits and on the speed.
    fn surface(&self, off_road: bool) -> (f64, f64) {
        if off_road {
            (self.p.off_road.limit_scale, self.p.off_road.speed_keep)
        } else {
            (1.0, 1.0)
        }
    }

    fn surface_keep(&self, off_road: bool) -> f64 {
        if off_road {
            self.p.off_road.lateral_keep
        } else {
            self.p.path.lateral_keep
        }
    }

    /// The part of the lateral velocity kept at this update.
    fn kept(&self, d: &DriftState, extra: f64, input: &DriftInput<'_>) -> f64 {
        (d.keep + extra).min(self.p.path.max_keep) * self.surface(input.off_road).1
    }

    /// The grip goes to that of the surface: a hold after a release, then a constant step per update.
    fn grip(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        let (step, base) = (self.p.release.keep_step, self.surface_keep(input.off_road));
        if d.hold > 0 {
            d.hold -= 1;
        } else if d.keep > base {
            d.keep = (d.keep - step).max(base);
        } else {
            d.keep = (d.keep + step).min(base);
        }
        d.swing *= self.p.release.swing_keep;
        if d.swing.abs() < self.p.release.swing_end {
            d.swing = 0.0;
        }
    }

    /// The stick filter, the stick sum and the angle in the hop.
    fn hop_state(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        let h = &self.p.hop;
        let k = d.k;
        d.k += 1;
        let scale = if input.half_stick { 0.5 } else { 1.0 };
        let x = f64::from(input.steer) * scale;
        if k == 0 {
            d.stick = (input.ground_stick)(d.stick, d.speed, input.steer);
        } else {
            let rate = h.stick_rate_const + h.stick_rate_per_speed * d.speed;
            d.stick += rate * (h.stick_scale * x - d.stick);
        }
        // The raw stick counts: a half stick gives as much as a full one.
        let sign = f64::from(input.steer);
        if k == 0 {
            d.stick_sum = h.stick_sum_press * sign;
            return;
        }
        d.stick_sum += h.stick_sum_step * sign;
        let a = &h.angle;
        let slow = (d.speed / self.min_drift_speed(input.limit)).min(1.0);
        let most = a.max_target * (a.slow_scale + (1.0 - a.slow_scale) * slow);
        let target = (a.per_stick_sum * d.stick_sum).clamp(-most, most);
        let max_step = self.p.angle.max_step;
        d.angle += (a.approach * (target - d.angle)).clamp(-max_step, max_step);
    }

    /// The motion in the hop, after `hop_state`.
    fn hop(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        self.grip(d, input);
        let gain = if d.dir != 0.0 {
            // The update of the landing: the drift's gain, on a stick that is not halved yet.
            2.0 * gain(self.p.yaw.gain_in, d.speed)
        } else {
            (input.ground_yaw)(d.speed).to_radians()
        };
        let keep = self.kept(d, 0.0, input);
        Self::turn(d, gain * d.stick + d.swing, d.speed, keep);
    }

    /// Yaw of the direction of motion in a drift (radians, drift frame).
    fn drift_yaw(&self, d: &mut DriftState, input: &DriftInput<'_>) -> f64 {
        let y = &self.p.yaw;
        let toward = f64::from(input.steer) * d.dir;
        let x = match (input.half_stick, toward > 0.0, toward < 0.0) {
            (true, true, _) => y.half_stick_in,
            (true, _, true) => y.half_stick_out,
            _ => toward,
        };
        let mut q = d.dir * d.stick;
        q += y.stick_filter * (x - q);
        d.stick = d.dir * q;
        d.ramp = (d.ramp + y.base_ramp_per_update).min(1.0);
        let left = y.counter_total - d.counter;
        let counter = (y.counter_rate * left).max(y.counter_min).min(left);
        d.counter += counter;
        let g = if q >= 0.0 { y.gain_in } else { y.gain_out };
        gain(g, d.speed) * q + y.base * d.ramp * d.ramp - counter
    }

    fn drift(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        self.grip(d, input);
        let yaw = self.drift_yaw(d, input);
        d.angle += self.p.angle.step(d.angle);
        let toward = f64::from(input.steer) * d.dir;
        let full = if input.half_stick { 0.5 } else { 1.0 };
        d.charge += self.charge_step(toward * full);
        d.k += 1;
        let keep = self.kept(d, self.p.path.drift_keep_extra, input);
        Self::turn(d, d.dir * yaw + d.swing, d.speed, keep);
    }

    /// The update of the release: the direction of motion jumps to the chassis heading.
    fn release(&self, d: &mut DriftState, input: &DriftInput<'_>, boosts: bool) {
        let yaw = self.drift_yaw(d, input);
        d.angle += self.p.angle.step(d.angle);
        if boosts {
            self.start_boost(d);
        }
        self.fold(d, d.dir * yaw, input);
    }

    /// A landing below the lowest drift speed, without `h` or without a direction: no drift, the angle of the hop goes into
    /// the motion as at a release.
    fn failed_landing(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        let yaw = (input.ground_yaw)(d.speed).to_radians() * d.stick;
        let plain = d.dir == 0.0;
        self.fold(d, yaw, input);
        if plain {
            d.hold = self.p.release.plain_hop_hold_updates - 1;
        }
    }

    fn start_boost(&self, d: &mut DriftState) {
        d.boost = self
            .stage(d.charge)
            .map(|s| (s, self.boost_stage(s).duration_updates));
    }

    fn fold(&self, d: &mut DriftState, yaw: f64, input: &DriftInput<'_>) {
        let r = &self.p.release;
        // a hop without a direction keeps its angle toward Left
        let side = if d.dir == 0.0 { 1.0 } else { d.dir };
        d.swing = -side * r.swing_per_angle * d.angle;
        d.keep = (self.surface_keep(input.off_road) + r.keep_gain).min(1.0);
        d.hold = r.hold_updates[d.boost.map_or(0, |(stage, _)| stage + 1)] - 1;
        let along = d.speed * d.angle.cos();
        let yaw = yaw + side * d.angle + d.swing;
        d.angle = 0.0;
        d.charge = 0.0;
        let keep = self.kept(d, 0.0, input);
        Self::turn(d, yaw, along, keep);
    }

    /// The automatic drift: the ground steering, and a rotation toward the drift that grows with every update up to a limit.
    fn automatic(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        let a = &self.p.automatic;
        self.grip(d, input);
        d.k += 1;
        d.angle += a.angle.step(d.angle);
        d.charge += a.charge_step;
        d.stick = (input.ground_stick)(d.stick, d.speed, input.steer);
        let yaw = (input.ground_yaw)(d.speed).to_radians() * d.stick
            + d.dir * (a.yaw_step * f64::from(d.k)).min(a.yaw_max)
            + d.swing;
        let keep = self.kept(d, 0.0, input);
        Self::turn(d, yaw, d.speed, keep);
    }

    /// The last update of an automatic drift. The angle does not go into the motion: it closes in the updates after.
    fn end_automatic(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        let a = &self.p.automatic;
        d.angle += a.angle.step(d.angle);
        d.fade_from = d.angle;
        if input.throttle {
            self.start_boost(d);
        }
        d.charge = 0.0;
        // `roll` applies the swing after one step of its decay
        d.swing = d.dir * a.swing_per_angle * d.angle / self.p.release.swing_keep;
        self.roll(d, input);
    }

    /// After a drift: the ground steering, the swing back, and the grip that comes back.
    fn roll(&self, d: &mut DriftState, input: &DriftInput<'_>) {
        self.grip(d, input);
        d.stick = (input.ground_stick)(d.stick, d.speed, input.steer);
        let yaw = (input.ground_yaw)(d.speed).to_radians() * d.stick + d.swing;
        let keep = self.kept(d, 0.0, input);
        Self::turn(d, yaw, d.speed, keep);
    }
}
