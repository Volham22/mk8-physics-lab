//! Emulator-independent MK8DX kart dynamics built only from our own measurements.
//!
//! One call to [`Params::step`] is one game update (1/60 s of game time). The laws and their
//! parameters come from the versioned model files in `models/`, which record the game version,
//! the `main` build ID and the captures that support them. Nothing here reads the emulator.
//!
//! Scope of the measurements: 150cc Solo Time Trial, Mario or Baby Mario with default equipment,
//! flat road, keyboard (full-deflection digital) input (and, for the drift laws, the `d` half stick). The
//! Mushroom boost, the boost panels ([`panel`]), the gravity and air laws and the drift ([`drift`]: hop, steady drift,
//! charge, release and the stage 1 mini-turbo) are modelled. Not modelled: collisions, off-road surfaces, drift stages 2 and 3 beyond table values, slopes in
//! a drift, other racers and equipment, other partial stick values. See the model files'
//! `not_covered` lists.

use serde::Deserialize;
use serde_json::Value;

/// Game time of one update.
pub const STEP_SECONDS: f64 = 1.0 / 60.0;

const LONGITUDINAL: &str = include_str!("../../../models/mk8dx-4.0.0-longitudinal.v1.json");
const STEERING: &str = include_str!("../../../models/mk8dx-4.0.0-steering.v2.json");
const REVERSE_BRAKE: &str = include_str!("../../../models/mk8dx-4.0.0-reverse-brake.v1.json");
const FRAMES: &str = include_str!("../../../models/mk8dx-4.0.0-frames.v1.json");
const SURFACE: &str = include_str!("../../../models/mk8dx-4.0.0-surface.v1.json");
const BOOST: &str = include_str!("../../../models/mk8dx-4.0.0-boost.v2.json");
const BOOST_PANEL: &str = include_str!("../../../models/mk8dx-4.0.0-boost-panel.v1.json");
const GRAVITY: &str = include_str!("../../../models/mk8dx-4.0.0-gravity.v1.json");
const AIR: &str = include_str!("../../../models/mk8dx-4.0.0-air.v1.json");
const WALL: &str = include_str!("../../../models/mk8dx-4.0.0-wall.v1.json");
const INPUT_PATH: &str = include_str!("../../../models/mk8dx-4.0.0-input-path.v1.json");

pub mod drift;
pub mod panel;
pub use drift::{DriftLaw, DriftState};
pub use panel::{BoostPanels, PanelLaw};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Racer {
    Mario,
    BabyMario,
}

/// Which fit of the steering parameters to use.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SteeringFit {
    /// Refit on all seven steering captures.
    Refit,
    /// Fitted on captures `a1`, `a2` and `a3` only, for scoring the others.
    HeldOut,
}

/// The surface under the kart. The game world decides it; the laws for each are measured.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum Surface {
    #[default]
    Road,
    /// Grass beside the Mario Kart Stadium straight, the only off-road surface measured.
    OffRoad,
    /// A boost panel: road that starts a boost on every update the kart spends on it. The world decides it
    /// with [`BoostPanels::touched`], for a kart on the ground.
    BoostPanel,
}

/// What the player holds during one update, and what is under the kart, as the game sees it.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Input {
    pub throttle: bool,
    pub brake: bool,
    /// +1 Left, -1 Right, 0 straight. Full deflection only.
    pub steer: i8,
    /// What the game stores: `Road` while the kart is in the air (from the 7th update of a hop, in `cT1` and `cT2`).
    pub surface: Surface,
    /// The Mushroom is used at this update (the key press as it reaches the game).
    pub item: bool,
    /// The kart is off the ground: the speed laws act on the horizontal movement (the speed along
    /// a ramp is larger than its horizontal part). Supplied by the world, like `surface`.
    pub airborne: bool,
    /// Airborne and past `AirLaw::path_freeze_delay_updates`. Hypothesis from nine flights (`n2`,
    /// `s1` to `s3`, `f3`): steering still turns the chassis, but the direction of travel is not
    /// rotated toward it until the kart lands; before the delay the ground frame law still
    /// rotates it.
    pub path_hold: bool,
    /// While airborne and past the apex of the flight: the factor the speed is multiplied by in
    /// place of the throttle and coast laws (`AirLaw::drag_per_update`). Supplied by the world
    /// when `AirLaw::drag_active` says so.
    pub air_drag: Option<f64>,
    /// `h` (R: hop and drift) is held at this update, as it reaches the game.
    pub drift: bool,
    /// The `d` stick modifier is held: half deflection (used by the drift laws only).
    pub half_stick: bool,
}

/// Kart state after an update. World frame: heading is `atan2(forward_x, forward_z)` in degrees,
/// the vertical axis is y, and flat ground is y = 0.
#[derive(Debug, Clone, PartialEq)]
pub struct State {
    /// Signed forward speed, native units per update.
    pub speed: f64,
    /// Filtered stick position, -1..1 (+ is Left).
    pub stick: f64,
    /// Heading change per update in degrees.
    pub yaw_rate: f64,
    /// Turn-drag state, 0..1.
    pub turn_loss: f64,
    /// Heading in degrees, not wrapped.
    pub heading_deg: f64,
    /// Movement vector of the last update: the position step.
    pub movement: [f64; 3],
    pub position: [f64; 3],
    /// Updates left of a Mushroom, including the start delay; 0 when none is active.
    pub boost_timer: u32,
    /// Updates left of a boost panel's boost; 0 when none is active.
    pub panel_timer: u32,
    /// The speed is falling from the boosted cap to the floor.
    pub boost_decay: bool,
    /// The drift, from the hop to the end of the release boost; `None` when not drifting.
    pub drift: Option<DriftState>,
    /// `h` was held at the previous update (a press is the edge).
    pub drift_held: bool,
    /// The stick held over the last updates, which starts the automatic drift (`DriftLaw::stick_sum`), + is Left.
    pub stick_sum: f64,
}

impl State {
    /// A Mushroom or a boost panel is active (or a Mushroom is about to act).
    pub fn boosting(&self) -> bool {
        self.boost_timer > 0 || self.panel_timer > 0
    }

    pub fn at_rest(position: [f64; 3], heading_deg: f64) -> Self {
        Self {
            speed: 0.0,
            stick: 0.0,
            yaw_rate: 0.0,
            turn_loss: 0.0,
            heading_deg,
            movement: [0.0; 3],
            position,
            boost_timer: 0,
            panel_timer: 0,
            boost_decay: false,
            drift: None,
            drift_held: false,
            stick_sum: 0.0,
        }
    }
}

#[derive(Debug, Clone, Deserialize)]
struct Header {
    id: String,
    game_version: String,
    main_build_id: String,
    synthetic: bool,
}

#[derive(Debug, Clone, Deserialize)]
struct RacerLongitudinal {
    rate: f64,
    limit_zero_coins: f64,
    limit_per_coin: Option<f64>,
    drag: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct LongitudinalParams {
    mario: RacerLongitudinal,
    baby_mario: RacerLongitudinal,
}

/// The Mushroom law, from `models/mk8dx-4.0.0-boost.v2.json`.
#[derive(Debug, Clone, Deserialize)]
struct BoostParams {
    accel_extra: f64,
    cap_scale: f64,
    duration_updates: u32,
    decay_per_update: f64,
    floor_scale: f64,
    start_delay_updates: u32,
}

/// Off-road changes to the road laws, from `models/mk8dx-4.0.0-surface.v1.json`.
#[derive(Debug, Clone, Deserialize)]
struct SurfaceParams {
    throttle_limit_scale: f64,
    brake_extra: f64,
    coast_factor: f64,
    reverse_throttle_step: f64,
    overspeed_decay: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct BrakeParams {
    brake_rate: f64,
    brake_cap: f64,
    coast_drag_reverse: f64,
    throttle_in_reverse_step: f64,
}

/// Steering parameters of one direction of travel.
#[derive(Debug, Clone, Deserialize)]
struct DirectionSteering {
    a_on: f64,
    b_on: f64,
    /// Stick release rate after a key is released: `a_off_intercept + a_off_slope * |v|` (slow).
    a_off_intercept: f64,
    a_off_slope: f64,
    /// Yaw-rate follow rate after release: `b_off_intercept + b_off_slope * |v|` (fast).
    b_off_intercept: f64,
    b_off_slope: f64,
    knots: Vec<f64>,
    rate_limit: Vec<f64>,
}

#[derive(Debug, Clone, Deserialize)]
struct TurnDrag {
    c_on: f64,
    c_off: f64,
    #[serde(rename = "C")]
    c: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct SteeringParams {
    forward: DirectionSteering,
    reverse: DirectionSteering,
    turn_drag: TurnDrag,
}

#[derive(Debug, Clone, Deserialize)]
struct LateralDecay {
    gain_per_update: f64,
}

#[derive(Debug, Clone, Deserialize)]
struct FramesParams {
    ground_forward_tilt_deg: f64,
    lateral_decay: LateralDecay,
}

/// The delay between a logged key event and the game reacting to it, from
/// `models/mk8dx-4.0.0-input-path.v1.json`. The kart laws take one [`Input`] per update; this says
/// which key state to read for an update observed at a given host time.
#[derive(Debug, Clone)]
pub struct InputPath {
    pub delay_seconds: f64,
    pub game_version: String,
    pub main_build_id: String,
}

impl InputPath {
    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(INPUT_PATH)
    }

    pub fn from_json(doc: &str) -> Result<Self, String> {
        let value: Value = serde_json::from_str(doc).map_err(|err| err.to_string())?;
        let header: Header = parse(&value, "input path header")?;
        if header.synthetic {
            return Err(format!("{} is synthetic", header.id));
        }
        let delay_ms = value["parameters"]["delay_ms"]
            .as_f64()
            .ok_or("input path: delay_ms is missing")?;
        Ok(Self {
            delay_seconds: delay_ms / 1000.0,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
        })
    }

    /// Host time at which to read the key state for an update observed at `observed_seconds`.
    pub fn key_time(&self, observed_seconds: f64) -> f64 {
        observed_seconds - self.delay_seconds
    }
}

/// The horizontal law in flight, from `models/mk8dx-4.0.0-air.v1.json`: the ground throttle and
/// coast laws hold until `apex_delay_updates` after the apex of the flight, then the speed is
/// multiplied by `drag_per_update` every update.
#[derive(Debug, Clone, PartialEq)]
pub struct AirLaw {
    /// Updates after take-off during which the path still rotates toward the heading.
    pub path_freeze_delay_updates: u32,
    pub apex_delay_updates: f64,
    pub drag_per_update: f64,
    /// Landing on an up-slope of at least this grade (degrees) multiplies the speed by
    /// `landing_uphill_speed_gain` (the 3D speed is kept on a ramp face).
    pub landing_uphill_min_grade_deg: f64,
    pub landing_uphill_speed_gain: f64,
    pub game_version: String,
    pub main_build_id: String,
}

impl AirLaw {
    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(AIR)
    }

    pub fn from_json(doc: &str) -> Result<Self, String> {
        let value: Value = serde_json::from_str(doc).map_err(|err| err.to_string())?;
        let header: Header = parse(&value, "air header")?;
        if header.synthetic {
            return Err(format!("{} is synthetic", header.id));
        }
        let get = |name: &str| {
            value["parameters"][name]
                .as_f64()
                .ok_or(format!("air: {name} is missing"))
        };
        let drag = get("drag_per_update")?;
        if !(0.0..=1.0).contains(&drag) {
            return Err("air: drag_per_update must be between 0 and 1".into());
        }
        Ok(Self {
            path_freeze_delay_updates: get("path_freeze_delay_updates")? as u32,
            apex_delay_updates: get("apex_delay_updates")?,
            drag_per_update: drag,
            landing_uphill_min_grade_deg: get("landing_uphill_min_grade_deg")?,
            landing_uphill_speed_gain: get("landing_uphill_speed_gain")?,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
        })
    }

    /// Whether the drag regime has started. `updates_in_air` counts from 0 at the first airborne
    /// update; `vertical_at_takeoff` is the vertical movement of the last ground update (native
    /// units per update, up is positive) and `gravity_per_update` the (negative) gravity. The apex
    /// is `vertical_at_takeoff / |gravity|` updates after take-off, or the take-off itself when
    /// the kart leaves the road already falling.
    pub fn drag_active(
        &self,
        updates_in_air: u32,
        vertical_at_takeoff: f64,
        gravity_per_update: f64,
    ) -> bool {
        let apex = vertical_at_takeoff.max(0.0) / gravity_per_update.abs();
        f64::from(updates_in_air) >= apex + self.apex_delay_updates
    }
}

/// Vertical acceleration while the kart is off the road, measured on Excitebike Arena
/// (`models/mk8dx-4.0.0-gravity.v1.json`).
#[derive(Debug, Clone, PartialEq)]
pub struct Gravity {
    /// Change of the vertical movement per update (negative is down), native units per update
    /// squared.
    pub per_update: f64,
    pub game_version: String,
    pub main_build_id: String,
}

impl Gravity {
    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(GRAVITY)
    }

    pub fn from_json(doc: &str) -> Result<Self, String> {
        let value: Value = serde_json::from_str(doc).map_err(|err| err.to_string())?;
        let header: Header = parse(&value, "gravity header")?;
        if header.synthetic {
            return Err(format!("{} is synthetic", header.id));
        }
        let per_update = value["parameters"]["gravity_per_update"]
            .as_f64()
            .ok_or("gravity: gravity_per_update is missing")?;
        if per_update >= 0.0 {
            return Err("gravity: gravity_per_update must be negative (down)".into());
        }
        Ok(Self {
            per_update,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
        })
    }

    /// The acceleration in native units per second squared (negative is down).
    pub fn per_second_squared(&self) -> f64 {
        self.per_update / (STEP_SECONDS * STEP_SECONDS)
    }
}

/// Every parameter of the model for one racer and coin count.
#[derive(Debug, Clone)]
pub struct Params {
    pub racer: Racer,
    pub coins: u32,
    longitudinal: RacerLongitudinal,
    brake: BrakeParams,
    surface: SurfaceParams,
    boost: BoostParams,
    panel: PanelLaw,
    drift: DriftLaw,
    steering: SteeringParams,
    lateral_gain: f64,
    /// Tilt of the chassis below the ground frame, degrees. Kept for the basis, which the flat
    /// model does not need: on flat ground the ground forward axis is horizontal.
    pub chassis_tilt_deg: f64,
    pub game_version: String,
    pub main_build_id: String,
    pub model_ids: Vec<String>,
}

fn parse<T: for<'de> Deserialize<'de>>(value: &Value, what: &str) -> Result<T, String> {
    serde_json::from_value(value.clone()).map_err(|err| format!("{what}: {err}"))
}

impl Params {
    /// The parameters of the checked-in model files.
    pub fn checked_in(racer: Racer, coins: u32, fit: SteeringFit) -> Result<Self, String> {
        Self::from_json(
            [
                LONGITUDINAL,
                STEERING,
                REVERSE_BRAKE,
                FRAMES,
                SURFACE,
                BOOST,
                BOOST_PANEL,
            ],
            racer,
            coins,
            fit,
        )
    }

    /// Builds the parameters from the seven model documents (longitudinal, steering,
    /// reverse and brake, frames, surface, boost, boost panel). They must agree on game version and build ID and none may be
    /// synthetic.
    pub fn from_json(
        docs: [&str; 7],
        racer: Racer,
        coins: u32,
        fit: SteeringFit,
    ) -> Result<Self, String> {
        let values: Vec<Value> = docs
            .iter()
            .map(|doc| serde_json::from_str(doc).map_err(|err| err.to_string()))
            .collect::<Result<_, _>>()?;
        let headers: Vec<Header> = values
            .iter()
            .map(|v| parse(v, "model header"))
            .collect::<Result<_, _>>()?;
        let first = &headers[0];
        for header in &headers {
            if header.synthetic {
                return Err(format!("{} is synthetic", header.id));
            }
            if header.game_version != first.game_version
                || header.main_build_id != first.main_build_id
            {
                return Err(format!(
                    "{} disagrees with {} on game version or build ID",
                    header.id, first.id
                ));
            }
        }
        let longitudinal: LongitudinalParams = parse(&values[0]["parameters"], "longitudinal")?;
        let steering_path = match fit {
            SteeringFit::Refit => &values[1]["parameters"],
            SteeringFit::HeldOut => &values[1]["held_out"]["parameters"],
        };
        let steering: SteeringParams = parse(steering_path, "steering")?;
        let brake: BrakeParams = parse(&values[2]["parameters"], "reverse and brake")?;
        let frames: FramesParams = parse(&values[3], "frames")?;
        let surface: SurfaceParams = parse(&values[4]["parameters"], "surface")?;
        let boost: BoostParams = parse(&values[5]["parameters"], "boost")?;
        let panel: PanelLaw = parse(&values[6]["parameters"], "boost panel")?;
        let racer_long = match racer {
            Racer::Mario => longitudinal.mario,
            Racer::BabyMario => longitudinal.baby_mario,
        };
        if coins > 0 && racer_long.limit_per_coin.is_none() {
            return Err("the coin dependence of this racer's limit is not measured".into());
        }
        Ok(Self {
            racer,
            coins,
            longitudinal: racer_long,
            brake,
            surface,
            boost,
            panel,
            drift: DriftLaw::checked_in()?,
            steering,
            lateral_gain: frames.lateral_decay.gain_per_update,
            chassis_tilt_deg: frames.ground_forward_tilt_deg,
            game_version: first.game_version.clone(),
            main_build_id: first.main_build_id.clone(),
            model_ids: headers.iter().map(|h| h.id.clone()).collect(),
        })
    }

    /// Speed limit of the throttle law at the configured coin count.
    pub fn speed_limit(&self) -> f64 {
        let per_coin = self.longitudinal.limit_per_coin.unwrap_or(0.0);
        self.longitudinal.limit_zero_coins + per_coin * f64::from(self.coins)
    }

    fn direction(&self, speed_sign: f64) -> &DirectionSteering {
        if speed_sign >= 0.0 {
            &self.steering.forward
        } else {
            &self.steering.reverse
        }
    }

    fn rate_limit(dir: &DirectionSteering, speed: f64) -> f64 {
        interp(&dir.knots, &dir.rate_limit, speed.abs())
    }

    /// The filtered stick one update later: a fast approach while a key is down, a slow release.
    fn filtered_stick(dir: &DirectionSteering, stick: f64, speed: f64, steer: i8) -> f64 {
        if steer != 0 {
            stick + dir.a_on * (f64::from(steer) - stick)
        } else {
            stick * (1.0 - (dir.a_off_intercept + dir.a_off_slope * speed.abs()))
        }
    }

    /// Speed change from the drive law before turn drag, from the speed of the last update.
    fn drive(&self, v: f64, input: Input) -> f64 {
        let off = input.surface == Surface::OffRoad;
        let limit = if off {
            self.speed_limit() * self.surface.throttle_limit_scale
        } else {
            self.speed_limit()
        };
        // Above the grass limit the throttle law gives way to a decay of the speed.
        let throttle = if off && v > limit {
            -self.surface.overspeed_decay * v
        } else {
            self.longitudinal.rate * (limit - v)
        };
        let brake = self.brake.brake_rate * (-self.brake.brake_cap - v)
            + if off { self.surface.brake_extra } else { 0.0 };
        let reverse_step = if off {
            self.surface.reverse_throttle_step
        } else {
            self.brake.throttle_in_reverse_step
        };
        let coast_keep = if off { self.surface.coast_factor } else { 1.0 };
        match (input.throttle, input.brake) {
            (true, false) if v < 0.0 => reverse_step,
            (true, false) => throttle,
            // Both keys: the two terms add, forward (throttle law) and in reverse (the constant
            // reverse throttle step). Reverse measured on held-out capture h1 (46 updates, mean
            // residual -0.0008, rms 0.0017); see the held-out validation section of the report.
            // Off-road the same addition is assumed forward and measured in reverse.
            (true, true) if v >= 0.0 => throttle + brake,
            (true, true) => reverse_step + brake,
            (_, true) => brake,
            (false, false) if v >= 0.0 => (1.0 - self.longitudinal.drag) * coast_keep * v - v,
            (false, false) => (1.0 - self.brake.coast_drag_reverse) * coast_keep * v - v,
        }
    }

    /// A state seeded from observations at one update. The stick position is inferred from the
    /// observed yaw rate the way the steering fit does.
    pub fn seeded(
        &self,
        speed: f64,
        yaw_rate: f64,
        heading_deg: f64,
        movement: [f64; 3],
        position: [f64; 3],
    ) -> State {
        let dir = self.direction(speed);
        let sign = if speed >= 0.0 { 1.0 } else { -1.0 };
        let stick = yaw_rate / (sign * Self::rate_limit(dir, speed).max(0.3));
        State {
            speed,
            stick,
            yaw_rate,
            turn_loss: 0.0,
            heading_deg,
            movement,
            position,
            boost_timer: 0,
            panel_timer: 0,
            boost_decay: false,
            drift: None,
            drift_held: false,
            stick_sum: 0.0,
        }
    }

    /// Advances the kart by one game update: the ground laws, with the drift laws on top when a drift
    /// is running, `h` goes down at speed (the hop) or a long turn at full stick starts a drift by itself. Otherwise the
    /// result is the ground step alone.
    pub fn step(&self, state: &State, input: Input) -> State {
        let mut next = self.step_ground(state, input);
        next.drift_held = input.drift;
        let pressed = input.drift && !state.drift_held && !input.airborne;
        // A new press during the release (and its boost) starts a new hop from the current state.
        let entry = drift::Entry {
            speed: state.speed,
            heading_deg: state.heading_deg,
            movement: state.movement,
            stick: state.stick,
            off_road: input.surface == Surface::OffRoad,
        };
        let drifting = match state.drift {
            Some(d) if pressed && !matches!(d.phase, drift::Phase::Hop | drift::Phase::Active) => {
                self.drift.press(&entry, Some(d)).or(Some(d))
            }
            None if pressed => self.drift.press(&entry, None),
            d if self.drift.starts_automatic(state.stick_sum)
                && !input.airborne
                && !d.is_some_and(|d| self.blocks_automatic(&d)) =>
            {
                self.drift.start_automatic(&entry, state.stick_sum, d).or(d)
            }
            d => d,
        };
        next.stick_sum = self.next_stick_sum(state, input, drifting);
        let Some(d) = drifting else {
            return next;
        };
        let forward = &self.steering.forward;
        let out = self.drift.step(
            d,
            state.heading_deg,
            drift::DriftInput {
                steer: input.steer,
                half_stick: input.half_stick,
                held: input.drift,
                throttle: input.throttle,
                brake: input.brake,
                off_road: input.surface == Surface::OffRoad,
                throttle_rate: self.longitudinal.rate,
                drive: &|v| self.drive(v, input),
                limit: self.speed_limit(),
                ground_boost_cap: if (1..=self.boost.duration_updates).contains(&state.boost_timer)
                {
                    self.boost.cap_scale * self.speed_limit()
                } else if state.panel_timer > 0 || input.surface == Surface::BoostPanel {
                    self.panel.cap_scale * self.speed_limit()
                } else {
                    0.0
                },
                ground_yaw: &|v| Self::rate_limit(forward, v),
                ground_stick: &|stick, v, steer| Self::filtered_stick(forward, stick, v, steer),
                turn_drag: self.steering.turn_drag.c,
            },
        );
        next.stick = out.stick;
        next.speed = out.speed;
        next.yaw_rate = out.yaw_rate;
        next.heading_deg = out.heading_deg;
        next.movement = out.movement;
        next.position = [
            state.position[0] + out.movement[0],
            state.position[1],
            state.position[2] + out.movement[2],
        ];
        next.drift = out.next;
        next
    }

    /// The phases in which no automatic drift starts.
    fn blocks_automatic(&self, d: &DriftState) -> bool {
        d.boost.is_some() || !matches!(d.phase, drift::Phase::Released | drift::Phase::Fading)
    }

    fn next_stick_sum(&self, state: &State, input: Input, drifting: Option<DriftState>) -> f64 {
        if drifting.is_some_and(|d| self.blocks_automatic(&d) && d.boost.is_none()) {
            return 0.0;
        }
        let speed = state.drift.map_or(state.speed, |d| d.speed);
        let counts = speed > self.drift.min_drift_speed(self.speed_limit())
            && !state.boosting()
            && !input.airborne
            && !drifting.is_some_and(|d| d.boost.is_some());
        let stick = f64::from(input.steer) * if input.half_stick { 0.5 } else { 1.0 };
        self.drift.stick_sum(state.stick_sum, stick, counts)
    }

    fn step_ground(&self, state: &State, input: Input) -> State {
        let turn = &self.steering.turn_drag;
        let steering = input.steer != 0;

        // Turn drag state, then speed from the previous speed.
        let turn_loss = if steering {
            state.turn_loss + turn.c_on * (1.0 - state.turn_loss)
        } else {
            state.turn_loss * (1.0 - turn.c_off)
        };
        // In the air the speed laws act on the horizontal movement (the speed along a ramp is
        // larger than its horizontal part, and the throttle step was measured on the latter).
        let flat = state.movement[0].hypot(state.movement[2]);
        let in_air = input.airborne;
        let v_prev = if in_air && flat > 1e-9 {
            flat.copysign(state.speed)
        } else {
            state.speed
        };
        let mut speed = v_prev + self.drive(v_prev, input) - turn.c * v_prev * turn_loss;
        if let Some(keep) = input.air_drag {
            speed = v_prev * keep;
        }

        // Boosts. A Mushroom starts after a delay and a second use restarts its timer; an update on a
        // panel is boosted itself and restarts the panel's. The boost lasts while either runs, and the two
        // do not add: a constant step on the throttle law up to a cap. When it ends the speed falls at a
        // constant rate to a floor, then the throttle law resumes.
        let bp = &self.boost;
        let mut boost_timer = state.boost_timer;
        let mut panel_timer = state.panel_timer;
        let mut boost_decay = state.boost_decay;
        if input.item {
            boost_timer = if boost_timer > 0 && boost_timer <= bp.duration_updates {
                bp.duration_updates
            } else {
                bp.duration_updates + bp.start_delay_updates
            };
            boost_decay = false;
        }
        if input.surface == Surface::BoostPanel {
            panel_timer = self.panel.duration_updates;
            boost_decay = false;
        }
        let limit = self.speed_limit();
        let mushroom = boost_timer > 0 && boost_timer <= bp.duration_updates;
        if mushroom || panel_timer > 0 {
            // Above the limit the throttle adds nothing to the boost's step (on grass the decay of the
            // overspeed stays, as before).
            let above = input.throttle
                && !input.brake
                && v_prev > limit
                && input.surface != Surface::OffRoad
                && input.air_drag.is_none();
            if above {
                speed -= self.drive(v_prev, input);
            }
            let (step, cap_scale) = if mushroom {
                (bp.accel_extra, bp.cap_scale)
            } else {
                (self.panel.accel_extra, self.panel.cap_scale)
            };
            speed = (speed + step).min(cap_scale * limit);
        } else if boost_decay {
            let floor = bp.floor_scale * limit;
            speed = (v_prev - bp.decay_per_update).max(floor);
            if speed <= floor {
                boost_decay = false;
            }
        }
        let was_boosting = mushroom || panel_timer > 0;
        boost_timer = boost_timer.saturating_sub(1);
        panel_timer = panel_timer.saturating_sub(1);
        if was_boosting
            && panel_timer == 0
            && (boost_timer == 0 || boost_timer > bp.duration_updates)
        {
            boost_decay = true;
        }

        // Stick and yaw rate, using the new speed. Turns follow the sign of the speed.
        let sign = if speed < 0.0 || (speed == 0.0 && v_prev < 0.0) {
            -1.0
        } else {
            1.0
        };
        let dir = self.direction(sign);
        let stick = Self::filtered_stick(dir, state.stick, speed, input.steer);
        let b = if steering {
            dir.b_on
        } else {
            dir.b_off_intercept + dir.b_off_slope * speed.abs()
        };
        let target = sign * Self::rate_limit(dir, speed) * stick;
        let yaw_rate = state.yaw_rate + b * (target - state.yaw_rate);
        let heading_deg = state.heading_deg + yaw_rate;

        // Frames: the along-axis part of the movement is the speed, the part across it decays.
        // On flat ground the ground forward axis is horizontal and has the chassis heading.
        let h = heading_deg.to_radians();
        let fwd = [h.sin(), 0.0, h.cos()];
        let along = state.movement[0] * fwd[0] + state.movement[2] * fwd[2];
        let keep = 1.0 - self.lateral_gain;
        let movement = if input.path_hold && flat > 1e-9 {
            // The path keeps its direction; the speed law sets its length.
            let k = speed.abs() / flat;
            [state.movement[0] * k, 0.0, state.movement[2] * k]
        } else {
            // Ground frame law. In the air `speed` is the horizontal speed, which is the along-
            // heading part of the horizontal movement.
            [
                speed * fwd[0] + keep * (state.movement[0] - along * fwd[0]),
                0.0,
                speed * fwd[2] + keep * (state.movement[2] - along * fwd[2]),
            ]
        };
        let position = [
            state.position[0] + movement[0],
            state.position[1],
            state.position[2] + movement[2],
        ];
        State {
            speed,
            stick,
            yaw_rate,
            turn_loss,
            heading_deg,
            movement,
            position,
            boost_timer,
            panel_timer,
            boost_decay,
            drift: state.drift,
            drift_held: state.drift_held,
            stick_sum: state.stick_sum,
        }
    }
}

/// First wall contact law (`models/mk8dx-4.0.0-wall.v1.json`, TODO item 43): an empirical fit of the state three updates after a
/// contact with a flat vertical wall, applied once at the contact update. The game multiplies the speed at every update in contact
/// (report section on the contact handler); this law does not model that.
#[derive(Debug, Clone, PartialEq)]
pub struct WallDirection {
    pub speed_intercept: f64,
    pub speed_slope: f64,
    /// Part of the approach speed along the wall normal that points away from the wall after the contact.
    pub restitution: f64,
    /// Part of the movement along the wall that is kept.
    pub tangent_keep: f64,
    /// Fraction of the angle between the direction of travel and the wall direction that the heading turns through.
    pub yaw_fraction: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct WallLaw {
    /// The heading kick applies below this approach quantity `x` (0.7 is the gate of the code reading, a hypothesis).
    pub yaw_x_max: f64,
    pub forward: WallDirection,
    pub reverse: WallDirection,
    pub game_version: String,
    pub main_build_id: String,
}

impl WallLaw {
    pub fn checked_in() -> Result<Self, String> {
        Self::from_json(WALL)
    }

    pub fn from_json(doc: &str) -> Result<Self, String> {
        let value: Value = serde_json::from_str(doc).map_err(|err| err.to_string())?;
        let header: Header = parse(&value, "wall header")?;
        if header.synthetic {
            return Err(format!("{} is synthetic", header.id));
        }
        let direction = |name: &str| -> Result<WallDirection, String> {
            let get = |key: &str| {
                value["parameters"][name][key]
                    .as_f64()
                    .ok_or(format!("wall: {name}.{key} is missing"))
            };
            Ok(WallDirection {
                speed_intercept: get("speed_intercept")?,
                speed_slope: get("speed_slope")?,
                restitution: get("restitution")?,
                tangent_keep: get("tangent_keep")?,
                yaw_fraction: get("yaw_fraction")?,
            })
        };
        Ok(Self {
            yaw_x_max: value["parameters"]["yaw_x_max"]
                .as_f64()
                .ok_or("wall: yaw_x_max is missing")?,
            forward: direction("forward")?,
            reverse: direction("reverse")?,
            game_version: header.game_version,
            main_build_id: header.main_build_id,
        })
    }

    /// The approach quantity `x = clamp(-m . n / |m|, 0, 1)`: 0 along the wall, 1 head on. `normal` is the horizontal unit normal on
    /// the road side. `None` when the horizontal movement is zero or points away from the wall.
    pub fn approach(movement: [f64; 3], normal: [f64; 2]) -> Option<f64> {
        let len = movement[0].hypot(movement[2]);
        if len < 1e-9 {
            return None;
        }
        let x = -(movement[0] * normal[0] + movement[2] * normal[1]) / len;
        (x > 0.0).then_some(x.min(1.0))
    }

    /// The state after a contact at this update. `before` is the state of the update before, `after` the result of the ground step
    /// (the contact is applied on top of it). Returns `after` unchanged when the kart is not moving into the wall.
    pub fn contact(&self, before: &State, after: &State, normal: [f64; 2]) -> State {
        let Some(x) = Self::approach(before.movement, normal) else {
            return after.clone();
        };
        let law = if before.speed >= 0.0 {
            &self.forward
        } else {
            &self.reverse
        };
        let mut next = after.clone();
        next.speed = before.speed * (law.speed_intercept + law.speed_slope * x).clamp(-1.0, 1.0);
        let tangent = [-normal[1], normal[0]];
        let into = -(before.movement[0] * normal[0] + before.movement[2] * normal[1]);
        let along = before.movement[0] * tangent[0] + before.movement[2] * tangent[1];
        let away = law.restitution * into;
        let keep = law.tangent_keep * along;
        next.movement = [
            away * normal[0] + keep * tangent[0],
            after.movement[1],
            away * normal[1] + keep * tangent[1],
        ];
        next.position = [
            before.position[0] + next.movement[0],
            after.position[1],
            before.position[2] + next.movement[2],
        ];
        if x < self.yaw_x_max {
            // Direction of travel and the wall direction nearest to it, as headings in degrees.
            let travel = if before.speed >= 0.0 {
                before.heading_deg
            } else {
                before.heading_deg + 180.0
            };
            let h = travel.to_radians();
            let sign = if h.sin() * tangent[0] + h.cos() * tangent[1] >= 0.0 {
                1.0
            } else {
                -1.0
            };
            let wall_heading = (sign * tangent[0]).atan2(sign * tangent[1]).to_degrees();
            let angle = (wall_heading - travel + 180.0).rem_euclid(360.0) - 180.0;
            next.heading_deg += law.yaw_fraction * angle;
        }
        next
    }
}

/// Piecewise-linear interpolation, clamped to the end values.
fn interp(knots: &[f64], values: &[f64], x: f64) -> f64 {
    if x <= knots[0] {
        return values[0];
    }
    for i in 1..knots.len() {
        if x <= knots[i] {
            let t = (x - knots[i - 1]) / (knots[i] - knots[i - 1]);
            return values[i - 1] + t * (values[i] - values[i - 1]);
        }
    }
    values[values.len() - 1]
}

#[cfg(test)]
mod tests {

    #[test]
    fn wall_law_head_on_reverses_the_speed_and_leaves_misses_alone() {
        let law = WallLaw::checked_in().unwrap();
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        // Wall at x = 0 with the road on the +x side; the kart drives toward -x at speed 5.
        let mut before = State::at_rest([10.0, 0.0, 0.0], -90.0);
        before.speed = 5.0;
        before.movement = [-5.0, 0.0, 0.0];
        let after = params.step(&before, Input::default());
        let hit = law.contact(&before, &after, [1.0, 0.0]);
        assert!(hit.speed < 0.0, "head on rebounds: {}", hit.speed);
        assert!(
            hit.movement[0] > 0.0,
            "the movement points away from the wall"
        );
        // Moving away from the wall: no contact.
        let mut away = before.clone();
        away.movement = [5.0, 0.0, 0.0];
        assert_eq!(law.contact(&away, &after, [1.0, 0.0]), after);
    }

    #[test]
    fn wall_law_glancing_hit_keeps_more_speed_and_turns_along_the_wall() {
        let law = WallLaw::checked_in().unwrap();
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        let heading = -150.0_f64; // 30 degrees from the wall direction (-z), toward the wall at x = 0
        let h = heading.to_radians();
        let mut before = State::at_rest([10.0, 0.0, 0.0], heading);
        before.speed = 5.0;
        before.movement = [5.0 * h.sin(), 0.0, 5.0 * h.cos()];
        let after = params.step(&before, Input::default());
        let hit = law.contact(&before, &after, [1.0, 0.0]);
        assert!(hit.speed > 0.0 && hit.speed < 5.0);
        // The heading turned toward -z (180 degrees), that is, away from -150.
        assert!(hit.heading_deg < after.heading_deg);
        assert!(WallLaw::approach(before.movement, [1.0, 0.0]).unwrap() < 0.7);
    }

    #[test]
    fn wall_law_rejects_synthetic_files() {
        let doc = include_str!("../../../models/mk8dx-4.0.0-wall.v1.json")
            .replace("\"synthetic\": false", "\"synthetic\": true");
        assert!(WallLaw::from_json(&doc).is_err());
    }
    use super::*;

    fn params() -> Params {
        Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap()
    }

    fn run(p: &Params, n: usize, input: Input, mut s: State) -> State {
        for _ in 0..n {
            s = p.step(&s, input);
        }
        s
    }

    const THROTTLE: Input = Input {
        throttle: true,
        brake: false,
        steer: 0,
        surface: Surface::Road,
        item: false,
        airborne: false,
        path_hold: false,
        air_drag: None,
        drift: false,
        half_stick: false,
    };

    #[test]
    fn model_files_agree_on_build_and_are_not_synthetic() {
        let p = params();
        assert_eq!(p.game_version, "4.0.0");
        assert!(p.main_build_id.starts_with("2c336a9b"));
        assert_eq!(p.model_ids.len(), 7);
    }

    #[test]
    fn first_throttle_update_adds_rate_times_limit() {
        let p = params();
        let s = p.step(&State::at_rest([0.0; 3], 180.0), THROTTLE);
        // 0.0105 * 7.825 = 0.0821625, observed 0.08216
        assert!((s.speed - 0.0821625).abs() < 1e-9);
    }

    #[test]
    fn throttle_approaches_the_limit_and_coin_raises_it() {
        let p = params();
        let s = run(&p, 2000, THROTTLE, State::at_rest([0.0; 3], 180.0));
        assert!((s.speed - 7.825).abs() < 1e-6);
        let one = Params::checked_in(Racer::Mario, 1, SteeringFit::Refit).unwrap();
        assert!((one.speed_limit() - 7.875).abs() < 1e-12);
        let baby = Params::checked_in(Racer::BabyMario, 0, SteeringFit::Refit).unwrap();
        assert!((baby.speed_limit() - 7.7).abs() < 1e-12);
    }

    #[test]
    fn baby_mario_coins_are_refused_because_unmeasured() {
        assert!(Params::checked_in(Racer::BabyMario, 1, SteeringFit::Refit).is_err());
    }

    #[test]
    fn coasting_multiplies_speed_by_0_98_forward_and_0_95_in_reverse() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 5.0;
        assert!((p.step(&s, Input::default()).speed - 4.9).abs() < 1e-12);
        s.speed = -4.0;
        assert!((p.step(&s, Input::default()).speed + 3.8).abs() < 1e-12);
    }

    #[test]
    fn gravity_is_loaded_and_agrees_with_the_other_model_files() {
        let g = Gravity::checked_in().unwrap();
        assert!((g.per_update + 0.1441).abs() < 1e-3);
        assert!((g.per_second_squared() + 518.7).abs() < 0.5);
        let p = params();
        assert_eq!(g.game_version, p.game_version);
        assert_eq!(g.main_build_id, p.main_build_id);
        let synthetic = r#"{"id":"x","game_version":"4.0.0","main_build_id":"00","synthetic":true,"parameters":{"gravity_per_update":-0.1}}"#;
        assert!(Gravity::from_json(synthetic).is_err());
    }

    #[test]
    fn input_path_delay_is_loaded_and_agrees_with_the_other_model_files() {
        let path = InputPath::checked_in().unwrap();
        assert!((path.delay_seconds - 0.0225).abs() < 1e-12);
        assert!((path.key_time(1.0) - 0.9775).abs() < 1e-12);
        let p = params();
        assert_eq!(path.game_version, p.game_version);
        assert_eq!(path.main_build_id, p.main_build_id);
        let synthetic = r#"{"id":"x","game_version":"4.0.0","main_build_id":"00","synthetic":true,"parameters":{"delay_ms":1.0}}"#;
        assert!(InputPath::from_json(synthetic).is_err());
    }

    #[test]
    fn off_road_halves_the_limits_and_adds_coast_drag() {
        let p = params();
        let off = |throttle, brake| Input {
            throttle,
            brake,
            surface: Surface::OffRoad,
            ..Input::default()
        };
        // Throttle approaches about half the road limit.
        let s = run(&p, 3000, off(true, false), State::at_rest([0.0; 3], 180.0));
        assert!((s.speed - 7.825 * 0.4955).abs() < 0.01);
        // The brake cap is about -2 (-4 plus the fitted offset 0.0283 over the rate 0.014).
        let s = run(&p, 3000, off(false, true), State::at_rest([0.0; 3], 180.0));
        assert!((s.speed + 1.977).abs() < 0.01);
        // Coasting loses an extra 2 percent per update on top of the road drag.
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 2.0;
        assert!((p.step(&s, off(false, false)).speed - 2.0 * 0.98 * 0.98).abs() < 1e-3);
        // Above the grass limit the throttle only decays the speed (entering grass at speed).
        s.speed = 6.0;
        let fast = p.step(&s, off(true, false)).speed;
        assert!((fast - 6.0 * (1.0 - 0.01985)).abs() < 1e-3);
        s.speed = 2.0;
        // The road is unchanged.
        let road = p.step(&s, Input::default()).speed;
        assert!((road - 1.96).abs() < 1e-12);
    }

    #[test]
    fn mushroom_rises_to_the_cap_lasts_90_updates_then_falls_to_the_floor() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = 3.0;
        let throttle = Input {
            throttle: true,
            ..Input::default()
        };
        let use_item = Input {
            item: true,
            ..throttle
        };
        s = p.step(&s, use_item);
        let first = s.speed;
        // The use reaches the game one update before the boost starts: this update is the road law.
        assert!((first - (3.0 + 0.0105 * (7.825 - 3.0))).abs() < 1e-9);
        let mut boosted = 0;
        let mut peak: f64 = 0.0;
        for _ in 0..400 {
            let before = s.speed;
            s = p.step(&s, throttle);
            peak = peak.max(s.speed);
            if s.speed > before + 0.2 || (s.speed - 9.389).abs() < 0.01 {
                boosted += 1;
            }
        }
        assert!((peak - 7.825 * 1.19988).abs() < 1e-3);
        assert!(boosted >= 85);
        // After the boost the throttle law holds the speed near the base limit.
        assert!(s.speed > 7.6 && s.speed < 7.83);
    }

    const ON_PANEL: Input = Input {
        surface: Surface::BoostPanel,
        ..THROTTLE
    };

    /// The speeds of `updates` updates from `speed`, with the input of update `k`.
    fn speeds(speed: f64, updates: usize, input: impl Fn(usize) -> Input) -> Vec<f64> {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = speed;
        (0..updates)
            .map(|k| {
                s = p.step(&s, input(k));
                s.speed
            })
            .collect()
    }

    /// Updates with a speed at or above the speed before them, at the boost cap: the last of them.
    fn last_at_the_cap(v: &[f64]) -> usize {
        v.iter()
            .rposition(|v| (v - 1.2 * 7.825).abs() < 2e-3)
            .unwrap()
    }

    #[test]
    fn a_panel_boosts_the_update_on_it_and_the_59_after() {
        let v = speeds(5.0, 70, |k| if k == 0 { ON_PANEL } else { THROTTLE });
        // Run restA and its kind: the update on the panel is boosted itself.
        assert!((v[0] - (5.0 + 0.0105 * 2.825 + 0.35)).abs() < 1e-9);
        assert_eq!(last_at_the_cap(&v), 59);
        assert!(v[60] < v[59] - 0.15);
    }

    #[test]
    fn staying_on_a_panel_or_meeting_another_restarts_its_timer() {
        let stay = speeds(5.0, 90, |k| if k < 12 { ON_PANEL } else { THROTTLE });
        assert_eq!(last_at_the_cap(&stay), 11 + 59);
        // Run twoC: a second panel 55 updates after the first.
        let second = speeds(5.0, 140, |k| {
            if k == 0 || k == 55 {
                ON_PANEL
            } else {
                THROTTLE
            }
        });
        assert_eq!(last_at_the_cap(&second), 55 + 59);
    }

    #[test]
    fn above_the_limit_the_boost_step_is_the_extra_alone() {
        let v = speeds(8.0, 2, |_| ON_PANEL);
        assert!((v[0] - 8.35).abs() < 1e-9 && (v[1] - 8.7).abs() < 1e-9);
        // The Mushroom steps the same way.
        let item = Input {
            item: true,
            ..THROTTLE
        };
        let v = speeds(8.0, 5, |k| if k == 0 { item } else { THROTTLE });
        assert!((v[3] - v[2] - 0.3503845241469197).abs() < 1e-9);
    }

    #[test]
    fn a_panel_and_a_mushroom_end_at_the_later_of_the_two() {
        let item = Input {
            item: true,
            ..THROTTLE
        };
        // The Mushroom outlasts the panel: asked at update 0, it acts from update 2 for 90 updates.
        let v = speeds(5.0, 120, |k| match k {
            0 => item,
            20 => ON_PANEL,
            _ => THROTTLE,
        });
        assert_eq!(last_at_the_cap(&v), 91);
        // The panel outlasts the Mushroom.
        let v = speeds(5.0, 160, |k| match k {
            0 => item,
            70 => ON_PANEL,
            _ => THROTTLE,
        });
        assert_eq!(last_at_the_cap(&v), 70 + 59);
        // A Mushroom during a panel boost: no gap before it acts.
        let v = speeds(9.0, 160, |k| match k {
            0 => ON_PANEL,
            10 => item,
            _ => THROTTLE,
        });
        assert_eq!(last_at_the_cap(&v), 10 + 91);
        assert!(v[2..102].iter().all(|v| (v - 9.39).abs() < 2e-3));
    }

    #[test]
    fn both_keys_in_reverse_add_the_brake_law_and_the_reverse_throttle_step() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = -1.5;
        let both = Input {
            throttle: true,
            brake: true,
            steer: 0,
            ..Input::default()
        };
        let expected = -1.5 + 0.014 * (-4.0 + 1.5) + 0.0795;
        assert!((p.step(&s, both).speed - expected).abs() < 1e-12);
    }

    #[test]
    fn brake_runs_through_zero_toward_minus_four() {
        let p = params();
        let brake = Input {
            brake: true,
            ..Input::default()
        };
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 3.0;
        let mut crossed = false;
        for _ in 0..3000 {
            let next = p.step(&s, brake);
            crossed |= s.speed > 0.0 && next.speed < 0.0;
            s = next;
        }
        assert!(crossed);
        assert!((s.speed + 4.0).abs() < 1e-6);
    }

    #[test]
    fn steering_has_no_effect_at_rest() {
        let p = params();
        let left = Input {
            steer: 1,
            ..Input::default()
        };
        let s = run(&p, 60, left, State::at_rest([0.0; 3], 180.0));
        assert_eq!(s.speed, 0.0);
        assert_eq!(s.heading_deg, 180.0);
    }

    #[test]
    fn left_raises_the_heading_forward_and_lowers_it_in_reverse() {
        let p = params();
        let left = Input {
            throttle: true,
            steer: 1,
            ..Input::default()
        };
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 5.0;
        s.movement = [0.0, 0.0, 5.0];
        assert!(run(&p, 30, left, s.clone()).heading_deg > 10.0);
        let rev = Input {
            brake: true,
            steer: 1,
            ..Input::default()
        };
        s.speed = -3.0;
        assert!(run(&p, 30, rev, s).heading_deg < -5.0);
    }

    #[test]
    fn steady_yaw_rate_matches_the_fitted_table() {
        let p = params();
        let left = Input {
            steer: 1,
            ..Input::default()
        };
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 5.6;
        s.stick = 0.0;
        // coasting at 5.6 decays, so hold the throttle near the limit and compare loosely
        let s = run(
            &p,
            40,
            Input {
                throttle: true,
                ..left
            },
            s,
        );
        assert!(
            s.yaw_rate > 0.7 && s.yaw_rate < 1.0,
            "yaw rate {}",
            s.yaw_rate
        );
    }

    #[test]
    fn straight_motion_moves_one_speed_per_update_along_the_heading() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = 6.0;
        s.movement = [0.0, 0.0, -6.0];
        let next = p.step(&s, THROTTLE);
        assert!((next.movement[2] + next.speed).abs() < 1e-9);
        assert!(next.movement[0].abs() < 1e-9);
        assert!((next.position[2] - (-next.speed)).abs() < 1e-9);
    }

    #[test]
    fn lateral_movement_decays_by_the_measured_persistence() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 0.0);
        s.speed = 4.0;
        s.movement = [1.0, 0.0, 4.0]; // 1.0 across the heading
        let next = p.step(
            &s,
            Input {
                throttle: true,
                ..Input::default()
            },
        );
        let persistence = 1.0 - 0.255;
        assert!((next.movement[0] - persistence).abs() < 1e-9);
    }

    #[test]
    fn airborne_steering_turns_the_chassis_but_not_the_path() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = 6.0;
        s.movement = [0.0, 0.0, -6.0];
        let turn = Input {
            throttle: true,
            steer: -1,
            ..Input::default()
        };
        let (mut air, mut ground) = (s.clone(), s.clone());
        for _ in 0..12 {
            air = p.step(
                &air,
                Input {
                    airborne: true,
                    path_hold: true,
                    ..turn
                },
            );
            ground = p.step(&ground, turn);
        }
        assert!((air.heading_deg - 180.0).abs() > 3.0);
        assert!(air.movement[0].abs() < 1e-9, "path direction is held");
        assert!(
            ground.movement[0].abs() > 0.1,
            "the ground law rotates the path"
        );
        assert!((air.movement[2].abs() - air.speed.abs()).abs() < 1e-9);
    }

    #[test]
    fn air_law_switches_to_drag_after_the_apex_plus_delay() {
        let law = AirLaw::checked_in().unwrap();
        let g = Gravity::checked_in().unwrap().per_update;
        // Rising at 2.88 per update: apex 20 updates after take-off.
        let switch = (2.88 / g.abs() + law.apex_delay_updates).ceil() as u32;
        assert!(!law.drag_active(switch - 1, 2.88, g));
        assert!(law.drag_active(switch, 2.88, g));
        // Leaving the road already falling: the delay alone counts.
        assert!(law.drag_active(law.apex_delay_updates as u32, -1.0, g));
        assert!(
            AirLaw::from_json(&AIR.replace("\"synthetic\": false", "\"synthetic\": true")).is_err()
        );
    }

    #[test]
    fn air_drag_replaces_the_throttle_law_and_keeps_the_path() {
        let p = params();
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = 6.0;
        s.movement = [0.0, 0.0, -5.0]; // horizontal part of a movement along a ramp
        let law = AirLaw::checked_in().unwrap();
        let air = Input {
            throttle: true,
            airborne: true,
            path_hold: true,
            air_drag: Some(law.drag_per_update),
            ..Input::default()
        };
        let next = p.step(&s, air);
        // The speed laws act on the horizontal movement in the air (5.0, not the ramp speed 6.0).
        assert!((next.speed - 5.0 * law.drag_per_update).abs() < 1e-12);
        assert!((next.movement[2] + 5.0 * law.drag_per_update).abs() < 1e-12);
        // Without the drag flag the throttle law acts.
        let up = p.step(
            &s,
            Input {
                air_drag: None,
                ..air
            },
        );
        assert!(up.speed > 5.0);
    }

    fn at_speed(v: f64) -> State {
        let mut s = State::at_rest([0.0; 3], 180.0);
        s.speed = v;
        s.movement = [0.0, 0.0, -v];
        s
    }

    fn drift_input(steer: i8, held: bool) -> Input {
        Input {
            throttle: true,
            steer,
            drift: held,
            ..Input::default()
        }
    }

    #[test]
    fn drift_law_is_the_checked_in_one_and_not_synthetic() {
        let law = DriftLaw::checked_in().unwrap();
        assert_eq!(law.game_version, "4.0.0");
        assert!(law.main_build_id.starts_with("2c336a9b"));
        assert!(
            DriftLaw::from_json(
                &include_str!("../../../models/mk8dx-4.0.0-drift.v6.json")
                    .replace("\"synthetic\": false", "\"synthetic\": true")
            )
            .is_err()
        );
    }

    #[test]
    fn without_h_the_step_is_the_ground_step() {
        let p = params();
        let s = at_speed(5.0);
        let a = p.step(&s, drift_input(1, false));
        let b = p.step_ground(&s, drift_input(1, false));
        assert_eq!(a.speed, b.speed);
        assert_eq!(a.heading_deg, b.heading_deg);
        assert!(a.drift.is_none());
    }

    #[test]
    fn h_alone_hops_and_does_not_drift() {
        let p = params();
        let mut s = at_speed(6.0);
        for k in 0..40 {
            s = p.step(&s, drift_input(0, true));
            assert!(
                s.drift.is_none() || s.drift.unwrap().dir == 0.0,
                "update {k}"
            );
        }
        assert!(
            (s.heading_deg - 180.0).abs() < 1e-9,
            "no yaw without a stick"
        );
    }

    #[test]
    fn a_stick_in_the_hop_starts_a_drift_and_a_late_one_does_not() {
        let p = params();
        let run = |stick_from: u32| {
            let mut s = at_speed(6.0);
            for k in 0..40 {
                s = p.step(&s, drift_input(if k >= stick_from { 1 } else { 0 }, true));
            }
            s
        };
        assert!(
            run(0)
                .drift
                .is_some_and(|d| d.phase == drift::Phase::Active)
        );
        assert!(
            run(10)
                .drift
                .is_some_and(|d| d.phase == drift::Phase::Active)
        );
        assert_eq!(
            run(30).drift.unwrap().phase,
            drift::Phase::Released,
            "a stick 30 updates after h gives ordinary steering with less grip"
        );
    }

    #[test]
    fn right_drifts_mirror_left_drifts() {
        let p = params();
        let run = |u: i8| {
            let mut s = at_speed(6.0);
            for _ in 0..80 {
                s = p.step(&s, drift_input(u, true));
            }
            s
        };
        let (l, r) = (run(1), run(-1));
        assert!(((l.heading_deg - 180.0) + (r.heading_deg - 180.0)).abs() < 1e-9);
        assert!((l.speed - r.speed).abs() < 1e-9);
        assert!((l.movement[0] + r.movement[0]).abs() < 1e-9);
        assert!(l.heading_deg > 180.0 + 20.0);
    }

    #[test]
    fn the_charge_crosses_the_thresholds_at_the_measured_updates() {
        let law = DriftLaw::checked_in().unwrap();
        let mut charge = 0.0;
        let mut crossed = Vec::new();
        for n in 0..200u32 {
            charge += law.charge_step(1.0);
            for (i, t) in [244.0, 518.0, 792.0].iter().enumerate() {
                if charge >= *t && crossed.len() == i {
                    crossed.push(n + 1);
                }
            }
        }
        // updates counted from the landing: 49 and 104 were measured, 159 is the table's
        assert_eq!(crossed, vec![49, 104, 159]);
        assert_eq!(law.stage(243.0), None);
        assert_eq!(law.stage(244.0), Some(0));
        // any other stick charges at 2 per update, from the landing on (run `fA`: half out at the landing)
        for x in [0.5, 0.0, -0.5, -1.0] {
            assert_eq!(law.charge_step(x), 2.0);
        }
    }

    #[test]
    fn a_release_in_stage_one_boosts_and_one_before_does_not() {
        let p = params();
        let drift_for = |hold: u32| {
            let mut s = at_speed(5.5);
            for _ in 0..hold {
                s = p.step(&s, drift_input(1, true));
            }
            let at_release = s.drift.unwrap().path_speed;
            for _ in 0..12 {
                s = p.step(&s, drift_input(1, false));
            }
            (at_release, s.drift.unwrap().path_speed)
        };
        let (before, after_short) = drift_for(40); // charge 120 at the release: below stage 1
        let (before_b, after_boost) = drift_for(95); // charge past 244
        assert!(
            after_short < before,
            "no boost: the release friction slows the path speed"
        );
        assert!(
            after_boost > before_b,
            "stage 1 boost: the path speed rises"
        );
    }

    /// The speed law of the code (item 68): 0.015 of the gap to the limit, at most 0.085, times the cosine between the
    /// chassis of the update before and the velocity; a turn drag only with the stick toward the drift.
    #[test]
    fn a_drift_gains_speed_by_its_own_rate_and_the_alignment() {
        let p = params();
        let mut s = at_speed(6.5);
        for _ in 0..60 {
            s = p.step(&s, drift_input(1, true));
        }
        for steer in [1, -1] {
            let next = p.step(&s, drift_input(steer, true));
            // two updates, so that the filtered stick has the sign of the key
            let after = p.step(&next, drift_input(steer, true));
            let (before, d) = (next.drift.unwrap(), after.drift.unwrap());
            let drag = if steer > 0 {
                0.002 * before.speed * (before.speed * d.stick * d.stick / 7.825).min(1.0)
            } else {
                0.0
            };
            let v = before.speed - drag;
            let (dir, chassis) = (d.direction_deg.to_radians(), next.heading_deg.to_radians());
            let velocity = [v * dir.sin() + d.lateral[0], v * dir.cos() + d.lateral[1]];
            let cosine = (velocity[0] * chassis.sin() + velocity[1] * chassis.cos())
                / velocity[0].hypot(velocity[1]);
            assert!(cosine < 0.9, "sliding: {cosine}");
            let gain = (0.015 * (7.825 - v)).min(0.085) * cosine;
            assert!((d.speed - v - gain).abs() < 1e-9, "steer {steer}");
        }
    }

    #[test]
    fn a_stick_change_in_a_drift_turns_the_kart_less_within_two_updates() {
        let p = params();
        let mut s = at_speed(5.5);
        for _ in 0..60 {
            s = p.step(&s, drift_input(1, true));
        }
        let before = s.yaw_rate;
        for _ in 0..2 {
            s = p.step(&s, drift_input(-1, true));
        }
        // toward 0.0097 and away 0.0092 radians per update at full stick, with a filter that covers 99% in two updates
        let change = before - s.yaw_rate;
        assert!((1.0..1.2).contains(&change), "yaw rate change {change}");
    }

    /// The recurrences read from the game's memory (report section "Drift model v2"), against the values it stored in run `fG`.
    #[test]
    fn the_drift_angle_follows_the_recorded_values() {
        let p = params();
        let mut s = at_speed(5.5);
        let mut angles = Vec::new();
        for _ in 0..90 {
            s = p.step(&s, drift_input(1, true));
            angles.push(s.drift.unwrap().angle);
        }
        // update after the press (0 is the press itself): stored angle in radians
        for (k, stored) in [
            (1, 0.04),
            (8, 0.26926),
            (15, 0.42937),
            (16, 0.46643),
            (30, 0.72369),
        ] {
            assert!(
                (angles[k] - stored).abs() < 2e-4,
                "update {k}: {} against {stored}",
                angles[k]
            );
        }
        assert_eq!(*angles.last().unwrap(), 0.8, "the angle stops at 0.8 rad");
    }

    #[test]
    fn a_release_turns_the_motion_to_the_chassis_and_keeps_the_movement() {
        let p = params();
        let mut s = at_speed(5.5);
        for _ in 0..60 {
            s = p.step(&s, drift_input(1, true));
        }
        let (h, m) = (s.heading_deg, s.movement);
        s = p.step(&s, drift_input(0, false));
        let d = s.drift.unwrap();
        assert_eq!(d.phase, drift::Phase::Released);
        assert_eq!(d.angle, 0.0);
        assert!((s.heading_deg - h).abs() < 1.5, "the chassis does not jump");
        assert!((s.movement[0] - m[0]).hypot(s.movement[2] - m[2]) < 0.3);
    }

    #[test]
    fn a_stick_change_right_after_the_landing_acts_too() {
        let p = params();
        let yaw_at_32 = |change_at: usize| {
            let mut s = at_speed(5.5);
            for k in 0..32 {
                s = p.step(&s, drift_input(if k >= change_at { -1 } else { 1 }, true));
            }
            s.yaw_rate
        };
        // a change 5 updates after the landing and one 10 updates later both end below the no-change yaw
        let none = yaw_at_32(99);
        assert!(yaw_at_32(18) < none - 0.5, "{} vs {none}", yaw_at_32(18));
        assert!(yaw_at_32(28) < none - 0.5);
    }

    #[test]
    fn after_a_release_the_chassis_swings_back_and_the_lateral_part_persists() {
        let p = params();
        let mut s = at_speed(5.5);
        for _ in 0..60 {
            s = p.step(&s, drift_input(1, true));
        }
        let slip = |s: &State| {
            let d = s.drift.unwrap();
            (s.heading_deg - d.path_deg).abs()
        };
        let at_release = slip(&s);
        for _ in 0..10 {
            s = p.step(&s, drift_input(0, false));
        }
        let later = slip(&s);
        // slow straightening (about 1 degree per update), not the ground law's collapse in a few updates
        assert!(
            later < at_release && later > at_release - 20.0,
            "{at_release} -> {later}"
        );
    }

    #[test]
    fn a_press_during_the_release_starts_a_new_hop() {
        let p = params();
        let mut s = at_speed(5.5);
        for _ in 0..60 {
            s = p.step(&s, drift_input(1, true));
        }
        for _ in 0..5 {
            s = p.step(&s, drift_input(0, false));
        }
        assert_eq!(s.drift.unwrap().phase, drift::Phase::Released);
        s = p.step(&s, drift_input(1, true));
        assert_eq!(s.drift.unwrap().phase, drift::Phase::Hop);
    }

    /// Drifts for `hold` updates from `speed`, then lets go of `h`; the speeds along the motion from the release on.
    fn speeds_after(hold: u32, updates: u32) -> Vec<f64> {
        let p = params();
        let mut s = at_speed(6.0);
        for _ in 0..hold {
            s = p.step(&s, drift_input(1, true));
        }
        (0..updates)
            .map(|_| {
                s = p.step(&s, drift_input(0, false));
                s.drift.map_or(s.speed, |d| d.speed)
            })
            .collect()
    }

    /// Runs `fE`, `lD` and `lA` (tools/drift_boost_check.py): the length counts the update of the release.
    #[test]
    fn each_boost_stage_has_its_length_and_they_share_a_cap() {
        for (hold, length) in [(70, 33), (125, 96), (180, 159)] {
            let v = speeds_after(hold, 200);
            let end = (1..v.len())
                .find(|&k| (v[k] / v[k - 1] - 0.98).abs() < 1e-3)
                .unwrap();
            assert_eq!(end, length, "held for {hold} updates");
            let top = v.iter().copied().fold(0.0, f64::max);
            // stage 1 ends just before the cap from this entry speed
            assert!((8.72..8.72491).contains(&top), "top speed {top}");
        }
    }

    /// Runs `oE`, `oF` and `oG`: at full stick the speed gains 0.1235 per update up to the cap and stays there.
    #[test]
    fn steering_does_not_slow_a_boosted_kart() {
        let p = params();
        let mut s = at_speed(5.5);
        for _ in 0..180 {
            s = p.step(&s, drift_input(1, true));
        }
        for _ in 0..100 {
            s = p.step(&s, drift_input(-1, false));
        }
        let d = s.drift.unwrap();
        assert!(d.boost.is_some());
        assert!((d.speed - 1.115 * 7.825).abs() < 1e-3, "{}", d.speed);
    }

    /// Run `qG`: at the boost cap the kart still slides, and the whole movement stays at the cap (8.725), not only its forward
    /// part. The speed along the direction of motion and the lateral velocity are not changed by it.
    #[test]
    fn the_whole_movement_stays_below_the_cap_of_a_boost() {
        let p = params();
        let mut s = at_speed(6.5);
        for _ in 0..125 {
            s = p.step(&s, drift_input(1, true));
        }
        let cap = 1.115 * 7.825;
        let mut sliding = 0;
        for _ in 0..95 {
            s = p.step(&s, drift_input(-1, false));
            let d = s.drift.unwrap();
            let u = [
                d.direction_deg.to_radians().sin(),
                d.direction_deg.to_radians().cos(),
            ];
            let along = d.speed + d.lateral[0] * u[0] + d.lateral[1] * u[1];
            // the length alone may be above the cap: the game tests the part along the direction
            let moved = s.movement[0] * u[0] + s.movement[2] * u[1];
            assert!(moved < cap + 1e-9, "{moved}");
            if along > cap + 0.05 {
                sliding += 1;
                assert!((d.path_speed - cap).abs() < 1e-9);
            }
        }
        assert!(sliding > 0, "the cap never acted");
        // after the boost the cap falls by 0.2 per update to the throttle limit
        let mut caps = Vec::new();
        for _ in 0..8 {
            s = p.step(&s, drift_input(0, false));
            caps.extend(s.drift.map(|d| d.cap));
        }
        assert!((caps[0] - cap).abs() < 1e-9, "the last boosted update");
        for (k, want) in [(1, cap - 0.2), (4, cap - 0.8), (5, 7.825)] {
            assert!((caps[k] - want).abs() < 1e-9, "{k}: {}", caps[k]);
        }
    }

    /// The timer at kart +972 on the update of the release, all block captures: 17 without a stage and for stage 2, 19 for
    /// stages 1 and 3.
    #[test]
    fn the_grip_hold_after_a_release_depends_on_the_stage() {
        let p = params();
        for (updates, stage, hold) in [
            (40, None, 17),
            (70, Some(0), 19),
            (125, Some(1), 17),
            (180, Some(2), 19),
        ] {
            let mut s = at_speed(5.5);
            for _ in 0..updates {
                s = p.step(&s, drift_input(1, true));
            }
            s = p.step(&s, drift_input(0, false));
            let d = s.drift.unwrap();
            assert_eq!(d.boost.map(|b| b.0), stage);
            assert_eq!(d.hold, hold, "stage {stage:?}");
        }
    }

    /// Run `lG`: the drift ends at once and the charge (380) gives no boost.
    #[test]
    fn letting_go_of_the_throttle_ends_a_drift_without_a_boost() {
        let p = params();
        let mut s = at_speed(6.0);
        for _ in 0..90 {
            s = p.step(&s, drift_input(1, true));
        }
        assert!(s.drift.unwrap().charge > 244.0);
        s = p.step(
            &s,
            Input {
                throttle: false,
                ..drift_input(1, true)
            },
        );
        let d = s.drift.unwrap();
        assert_eq!(d.phase, drift::Phase::Released);
        assert!(d.boost.is_none());
        for _ in 0..40 {
            s = p.step(&s, drift_input(1, true));
            assert!(s.drift.is_none_or(|d| d.phase != drift::Phase::Active));
        }
    }

    /// Run `gJ`: a landing below half the reference speed starts no drift.
    #[test]
    fn a_slow_landing_starts_no_drift() {
        let p = params();
        let mut s = at_speed(1.9);
        for _ in 0..16 {
            s = p.step(&s, drift_input(-1, true));
        }
        let d = s.drift.unwrap();
        assert_eq!(d.phase, drift::Phase::Released);
        assert_eq!((d.angle, d.charge), (0.0, 0.0));
    }

    /// The drift state after 16 updates (the landing), with the stick `steer(k)` and `h` held for `held` updates.
    fn landing(steer: impl Fn(u32) -> i8, held: u32) -> DriftState {
        let p = params();
        let mut s = at_speed(6.5);
        for k in 0..16 {
            s = p.step(&s, drift_input(steer(k), k < held));
        }
        s.drift.unwrap()
    }

    /// The sign of the stick sum (4.5 at the press, 1 per update after it) gives the direction (item 69).
    #[test]
    fn enough_opposite_stick_in_the_hop_reverses_the_drift() {
        // 4.5 + 6 - 9 and 4.5 + 5 - 10
        for (left_updates, sum) in [(7, 1.5), (6, -0.5)] {
            let d = landing(|k| if k < left_updates { 1 } else { -1 }, 16);
            assert_eq!(d.stick_sum, sum);
            assert_eq!((d.phase, d.dir), (drift::Phase::Active, sum.signum()));
        }
    }

    /// Runs `dB` and `dF` of drift-v1: a hop without a direction loses grip too, for a shorter hold (item 70).
    #[test]
    fn a_plain_hop_loses_grip_at_the_landing() {
        let p = params();
        let mut s = at_speed(6.5);
        let mut keeps = vec![];
        for _ in 0..80 {
            s = p.step(&s, drift_input(0, true));
            keeps.push(s.drift.map(|d| d.keep));
        }
        assert_eq!(keeps[14], Some(0.75));
        assert_eq!(&keeps[15..17], &[Some(0.98); 2]);
        assert!((keeps[17].unwrap() - 0.975).abs() < 1e-9);
        // 46 steps of 0.005
        assert!(keeps[61].is_some() && keeps[62].is_none(), "{keeps:?}");
        assert!((s.heading_deg - 180.0).abs() < 1e-9);
    }

    /// A drift to the Left on the road for 40 updates, then `updates` with `h` held on grass.
    fn drift_onto_grass(updates: u32) -> Vec<State> {
        let p = params();
        let mut s = at_speed(6.5);
        for _ in 0..40 {
            s = p.step(&s, drift_input(1, true));
        }
        (0..updates)
            .map(|_| {
                s = p.step(
                    &s,
                    Input {
                        surface: Surface::OffRoad,
                        ..drift_input(1, true)
                    },
                );
                s.clone()
            })
            .collect()
    }

    /// X ended at their 12th update on grass (item 66).
    #[test]
    fn grass_ends_a_drift_at_the_12th_update() {
        let on_grass = drift_onto_grass(80);
        assert_eq!(on_grass[10].drift.unwrap().phase, drift::Phase::Active);
        let end = on_grass[11].drift.unwrap();
        assert_eq!(end.phase, drift::Phase::Released);
        assert!(end.boost.is_none());
        assert_eq!((end.keep, end.hold), (1.0, 17));
        // the grip of grass, and no way back to the ground laws, which have the grip of the road
        assert!((on_grass[79].drift.unwrap().keep - 0.95).abs() < 1e-9);
    }

    /// Run `sI` of drift-v9: the kart touches grass for the last 6 updates of the hop, and the drift ends 6 updates after the
    /// landing.
    #[test]
    fn grass_touched_in_the_hop_counts() {
        let p = params();
        let mut s = at_speed(7.0);
        let mut phases = vec![];
        for k in 0..30 {
            let surface = if k >= 10 {
                Surface::OffRoad
            } else {
                Surface::Road
            };
            s = p.step(
                &s,
                Input {
                    surface,
                    ..drift_input(1, true)
                },
            );
            phases.push(s.drift.unwrap().phase);
        }
        assert_eq!(phases[15..21], [drift::Phase::Active; 6]);
        assert_eq!(phases[21], drift::Phase::Released);
    }

    #[test]
    fn a_step_back_onto_the_road_resets_the_grass_counter() {
        let p = params();
        let mut s = drift_onto_grass(11).pop().unwrap();
        s = p.step(&s, drift_input(1, true));
        assert_eq!(s.drift.unwrap().off_road, 0.0);
        assert_eq!(s.drift.unwrap().phase, drift::Phase::Active);
    }

    /// Run `mR1` of drift-v4: 8.648, then 4.362 on the first update on grass: the surface halves the cap of a boost.
    #[test]
    fn grass_cuts_a_boost_at_once() {
        let p = params();
        let mut s = at_speed(7.5);
        for k in 0..120 {
            s = p.step(&s, drift_input(i8::from(k < 95), k < 95));
        }
        let before = s.drift.unwrap();
        assert!(before.boost.is_some() && before.speed > 8.0, "{before:?}");
        s = p.step(
            &s,
            Input {
                surface: Surface::OffRoad,
                ..drift_input(0, false)
            },
        );
        assert!((s.drift.unwrap().speed - 4.3624).abs() < 1e-3);
    }

    /// Run `gI`: the stick arrives after the press, and the stored angles are those of a target of 0.2 times the sum.
    #[test]
    fn a_late_stick_builds_the_hop_angle_slowly() {
        let p = params();
        let mut s = at_speed(5.7);
        let mut angles = vec![];
        for k in 0..15 {
            s = p.step(&s, drift_input(if k >= 6 { -1 } else { 0 }, true));
            angles.push(-s.drift.unwrap().angle.to_degrees());
        }
        for (got, want) in angles[6..]
            .iter()
            .zip([0.57, 1.69, 3.32, 5.45, 7.47, 9.39, 11.21, 12.94])
        {
            assert!((got - want).abs() < 0.01, "{got} {want}");
        }
    }

    /// `h` counts only at the landing: without it the angle folds into the motion, with the grip loss of a release.
    #[test]
    fn letting_go_of_h_in_the_hop_folds_the_angle_at_the_landing() {
        let held = landing(|_| 1, 16);
        assert_eq!(held.phase, drift::Phase::Active);
        let d = landing(|_| 1, 3);
        assert_eq!((d.phase, d.angle), (drift::Phase::Released, 0.0));
        assert_eq!((d.keep, d.hold), (0.98, 17));
        assert!(d.boost.is_none());
        assert!((d.swing + 0.012 * held.angle).abs() < 1e-9);
        assert!(d.speed < held.speed);
    }

    /// Runs `hold-away-a` and `mA`: the drift starts on the 42nd update of the stick; stored angles in radians.
    #[test]
    fn a_long_turn_starts_a_drift_by_itself() {
        let p = params();
        let mut s = at_speed(5.0);
        let mut angles = Vec::new();
        for k in 0..85 {
            assert_eq!(s.drift.is_some(), k > 41, "update {k}");
            s = p.step(&s, drift_input(-1, false));
            angles.extend(s.drift.map(|d| d.angle));
        }
        for (k, stored) in [(0, 0.008), (1, 0.01584), (9, 0.07317), (43, 0.23556)] {
            assert!(
                (angles[k] - stored).abs() < 1e-4,
                "{k}: {} against {stored}",
                angles[k]
            );
        }
        // the stick goes back: one more step of the angle, then it closes along a sine
        let mut fade = Vec::new();
        while let Some(d) = {
            s = p.step(&s, drift_input(0, false));
            s.drift
        } {
            assert_eq!(d.phase, drift::Phase::Fading);
            fade.push(d.angle);
        }
        for (k, stored) in [
            (0, 0.2388),
            (1, 0.2245),
            (10, 0.1040),
            (20, 0.0162),
            (27, 0.0),
        ] {
            assert!(
                (fade[k] - stored).abs() < 1.5e-4,
                "{k}: {} against {stored}",
                fade[k]
            );
        }
    }

    #[test]
    fn a_slow_turn_or_a_half_stick_starts_no_drift_soon() {
        let p = params();
        let mut slow = at_speed(1.0);
        let mut half = at_speed(5.0);
        for _ in 0..96 {
            if slow.speed < 3.8 {
                slow = p.step(&slow, drift_input(1, false));
                assert_eq!(slow.stick_sum, 0.0);
            }
            let input = Input {
                half_stick: true,
                ..drift_input(1, false)
            };
            half = p.step(&half, input);
            assert!(half.drift.is_none());
        }
        assert!((half.stick_sum - 45.0 * (1.0 - 0.99_f64.powi(96))).abs() < 1e-9);
    }

    /// The rotation of the automatic drift stops growing after 96 updates (item 67, runs `cL2` and `jB`).
    #[test]
    fn the_rotation_of_an_automatic_drift_has_a_limit() {
        let p = params();
        let mut s = at_speed(7.0);
        let mut own = vec![];
        for _ in 0..200 {
            let next = p.step(&s, drift_input(1, false));
            if let (Some(a), Some(b)) = (s.drift, next.drift) {
                let ground =
                    Params::rate_limit(&p.steering.forward, a.speed).to_radians() * b.stick;
                own.push((b.direction_deg - a.direction_deg).to_radians() - ground);
            }
            s = next;
        }
        assert!((own[0] - 2.0 * 0.000125).abs() < 1e-9);
        assert!((own[93] - 95.0 * 0.000125).abs() < 1e-9);
        assert!(own[94..].iter().all(|x| (x - 0.012).abs() < 1e-9));
    }

    /// Run `jB`: an automatic drift charges at 2 per update and gives the stage 1 boost past 244.
    #[test]
    fn an_automatic_drift_charges_a_boost() {
        let p = params();
        let boost_after = |updates: u32| {
            let mut s = at_speed(5.0);
            for _ in 0..42 + updates {
                s = p.step(&s, drift_input(1, false));
            }
            s = p.step(&s, drift_input(0, false));
            s.drift.unwrap().boost.map(|b| b.0)
        };
        assert_eq!(boost_after(100), None);
        assert_eq!(boost_after(130), Some(0));
    }

    #[test]
    fn interpolation_clamps_at_the_ends() {
        assert_eq!(interp(&[0.0, 1.0], &[2.0, 4.0], -1.0), 2.0);
        assert_eq!(interp(&[0.0, 1.0], &[2.0, 4.0], 0.5), 3.0);
        assert_eq!(interp(&[0.0, 1.0], &[2.0, 4.0], 9.0), 4.0);
    }
}
