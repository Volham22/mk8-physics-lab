//! Headless Rapier adapter for the kart dynamics.
//!
//! `kart-dynamics` decides how the kart moves each game update. This crate owns a Rapier world
//! with a flat ground and one dynamic kart body, feeds the model's movement vector to the body as
//! its velocity, and steps the world by the same 1/60 s. The ground keeps the body from falling
//! and gives a contact to query. Rapier's collision response does not alter the horizontal motion
//! in this setup: friction and restitution are zero, rotations are locked and the heading is
//! applied from the model.
//!
//! Slopes (TODO item 13): the ground is flat or a triangle mesh. The model's speed is a speed
//! along the road, because the recorded signed speed is the movement projected on the ground
//! forward axis and the measured speed laws show no grade term (see the slope section of the
//! report). So the body moves at the model's speed along the road surface: its horizontal motion
//! is the model's heading and the vertical motion follows the surface under it. There is no
//! gravity and no airtime by default. Gravity can be switched on with [`RapierKart::set_gravity`]:
//! the kart then takes off where the road falls away, flies under the measured constant gravity
//! (`models/mk8dx-4.0.0-gravity.v1.json`) and lands where the road is met. In the air the model
//! follows the flight laws of `models/mk8dx-4.0.0-air.v1.json` (item 19): the speed laws act on the
//! horizontal movement and give way to a drag of 0.9975 per update after the apex of the flight
//! plus 4 updates; the path keeps rotating toward the heading for 6 updates after take-off and is
//! then held (steering turns the chassis only). The take-off rule (`TAKEOFF_GAP`) is an
//! **unmeasured choice**; it takes off about 4 updates before the game's gravity onset on every
//! ramp of Excitebike's start lane (probably the crawled mesh). Measured on Mario, standard
//! equipment and that one lane only. Collisions with walls are not modelled here. The drift (hop, steady drift, charge, release and mini-turbo of `kart-dynamics`, items 17, 23 and 24) runs through the same step as on flat ground.
//!
//! The engine runs headless through the `rapier` crate that `bevy_rapier3d` re-exports. No Bevy
//! app, window or renderer is created.

pub use bevy;
pub use bevy_rapier3d;
pub use kart_dynamics;

use bevy_rapier3d::rapier::prelude::*;
use kart_dynamics::{BoostPanels, Input, PanelLaw, Params, STEP_SECONDS, State, Surface};

/// Half extents of the kart's box in native units. The scale of native units against metres is
/// unknown, so this is a choice and only has to keep the box above the ground.
pub const KART_HALF_EXTENTS: [f32; 3] = [0.5, 0.25, 1.0];
const GROUND_HALF_EXTENT: f32 = 1.0e6;
/// How far above the body's centre the ground probe starts, and how far it reaches below.
const PROBE_UP: Real = 50.0;
const PROBE_LENGTH: Real = 200.0;
/// Largest vertical correction per update that keeps the body on the surface.
const MAX_SNAP_PER_UPDATE: Real = 5.0;

/// The road under the kart.
#[derive(Clone, Debug)]
pub enum Ground {
    /// A plane at y = 0.
    Flat,
    /// A triangle mesh in absolute coordinates, for slopes and banks.
    Mesh {
        vertices: Vec<[f32; 3]>,
        triangles: Vec<[u32; 3]>,
    },
}

impl Ground {
    /// A straight ramp rising along -z: flat for `z > start_z`, then climbing at `grade_deg`
    /// over `length` native units of horizontal run, then flat again. `half_width` is along x.
    pub fn ramp(start_z: f32, length: f32, grade_deg: f32, half_width: f32) -> Self {
        let rise = length * grade_deg.to_radians().tan();
        let far = 100_000.0;
        let x = half_width;
        let vertices = vec![
            [-x, 0.0, start_z + far],
            [x, 0.0, start_z + far],
            [-x, 0.0, start_z],
            [x, 0.0, start_z],
            [-x, rise, start_z - length],
            [x, rise, start_z - length],
            [-x, rise, start_z - length - far],
            [x, rise, start_z - length - far],
        ];
        let mut triangles = Vec::new();
        for row in 0..3u32 {
            let a = row * 2;
            triangles.push([a, a + 1, a + 2]);
            triangles.push([a + 1, a + 3, a + 2]);
        }
        Self::Mesh {
            vertices,
            triangles,
        }
    }

    /// A road built from a measured height profile along z (one lane), extruded flat across
    /// `half_width` either side of `lane_x`. `heights[i]` is the height at
    /// `z_first + i * bin_z`. That the road is flat across the lane is an assumption.
    pub fn from_lane_profile(
        lane_x: f32,
        half_width: f32,
        z_first: f32,
        bin_z: f32,
        heights: &[f32],
    ) -> Self {
        // Keep only the bins that bend the profile by more than `PROFILE_TOLERANCE`: a quad per
        // bin puts an internal edge every unit of z, and the kart (several units per update)
        // catches on them and bounces on flat road.
        // The bins are noisy (reads and 1-unit binning), which makes a ramp's slope jump between
        // bins and throws the kart off the lip too hard, so the heights are first averaged
        // over `PROFILE_SMOOTHING` bins either side.
        let points: Vec<(f32, f32)> = (0..heights.len())
            .map(|i| {
                let (lo, hi) = (
                    i.saturating_sub(PROFILE_SMOOTHING),
                    (i + PROFILE_SMOOTHING).min(heights.len() - 1),
                );
                let mean = heights[lo..=hi].iter().sum::<f32>() / (hi - lo + 1) as f32;
                (z_first + i as f32 * bin_z, mean)
            })
            .collect();
        let mut keep = vec![false; points.len()];
        if let Some(last) = keep.len().checked_sub(1) {
            keep[0] = true;
            keep[last] = true;
            simplify(&points, 0, last, &mut keep);
        }
        let mut vertices = Vec::new();
        for (&(z, h), _) in points.iter().zip(&keep).filter(|(_, k)| **k) {
            vertices.push([lane_x - half_width, h, z]);
            vertices.push([lane_x + half_width, h, z]);
        }
        let heights = vertices.len() / 2;
        let mut triangles = Vec::new();
        // Rows run along +z; the winding keeps the normals up (+y).
        for row in 0..heights.saturating_sub(1) as u32 {
            let a = row * 2;
            triangles.push([a, a + 2, a + 1]);
            triangles.push([a + 1, a + 2, a + 3]);
        }
        Self::Mesh {
            vertices,
            triangles,
        }
    }

    /// Excitebike Arena's start lane (x = -462) from the checked-in crawl profile
    /// (`courses/excitebike-lane-profile.v1.json`), `half_width` either side. About a third of its
    /// bins are interpolated across the crawl's own flights.
    pub fn excitebike_lane(half_width: f32) -> Self {
        let doc: serde_json::Value = serde_json::from_str(EXCITEBIKE_LANE).expect("profile JSON");
        let number = |key: &str| doc[key].as_f64().expect("profile number") as f32;
        let heights: Vec<f32> = doc["heights"]
            .as_array()
            .expect("profile heights")
            .iter()
            .map(|v| v.as_f64().expect("height") as f32)
            .collect();
        Self::from_lane_profile(
            number("lane_x"),
            half_width,
            number("z_first"),
            number("bin_z"),
            &heights,
        )
    }

    /// The flat plane at y = 0 with wedge ramps on it, as one mesh.
    pub fn with_ramps(ramps: &[Ramp]) -> Self {
        // The plane is tiled: a ray against a single huge triangle is only accurate to a few
        // tenths in f32 (seen as a bounce after landing), against 1e-4 for a 1,000-unit tile.
        let (half_extent, tile) = (20_000.0f32, 1_000.0f32);
        let n = (2.0 * half_extent / tile) as u32;
        let mut vertices: Vec<[f32; 3]> = Vec::new();
        for i in 0..=n {
            for j in 0..=n {
                vertices.push([
                    -half_extent + i as f32 * tile,
                    0.0,
                    -half_extent + j as f32 * tile,
                ]);
            }
        }
        let mut triangles = Vec::new();
        for i in 0..n {
            for j in 0..n {
                let a = i * (n + 1) + j;
                let b = a + 1;
                let c = a + n + 1;
                let d = c + 1;
                // Counter-clockwise seen from above (+y normal).
                triangles.push([a, b, c]);
                triangles.push([b, d, c]);
            }
        }
        for r in ramps {
            let rise = r.length * r.grade_deg.to_radians().tan();
            let (x0, x1) = (r.center_x - r.half_width, r.center_x + r.half_width);
            let profile = [
                (r.start_z, 0.0),
                (r.start_z - r.length, rise),
                (r.start_z - r.length - r.top_length, rise),
                (r.start_z - r.length - r.top_length - r.down_length, 0.0),
            ];
            let base = vertices.len() as u32;
            for (z, y) in profile {
                vertices.push([x0, y, z]);
                vertices.push([x1, y, z]);
            }
            for row in 0..3u32 {
                let a = base + row * 2;
                triangles.push([a, a + 1, a + 2]);
                triangles.push([a + 1, a + 3, a + 2]);
            }
        }
        Self::Mesh {
            vertices,
            triangles,
        }
    }
}
/// Where the Excitebike start lane begins: x, y, z of the start line and the heading (-z).
pub const EXCITEBIKE_START: ([f64; 3], f64) = ([-462.0, 1001.7769, 1912.4087], 180.0);
const EXCITEBIKE_LANE: &str = include_str!("../../../courses/excitebike-lane-profile.v1.json");
/// Half-width, in bins, of the moving average applied to a measured profile.
const PROFILE_SMOOTHING: usize = 3;
/// Largest height error, in native units, that merging profile bins may introduce.
const PROFILE_TOLERANCE: f32 = 0.3;

/// Douglas-Peucker: marks the points between `a` and `b` that lie further than
/// `PROFILE_TOLERANCE` from the chord.
fn simplify(points: &[(f32, f32)], a: usize, b: usize, keep: &mut [bool]) {
    if b <= a + 1 {
        return;
    }
    let ((za, ya), (zb, yb)) = (points[a], points[b]);
    let (mut worst, mut worst_at) = (0.0f32, a);
    for (i, &(z, y)) in points.iter().enumerate().take(b).skip(a + 1) {
        let chord = ya + (yb - ya) * (z - za) / (zb - za);
        let error = (y - chord).abs();
        if error > worst {
            (worst, worst_at) = (error, i);
        }
    }
    if worst > PROFILE_TOLERANCE {
        keep[worst_at] = true;
        simplify(points, a, worst_at, keep);
        simplify(points, worst_at, b, keep);
    }
}
const MAX_SPEED_PER_SECOND: Real = 10_000.0;
/// How far the road must fall below the kart's ballistic path (its last movement plus gravity) in
/// one update before the kart leaves the road, in native units. Chosen from the replay of the
/// Excitebike captures on the crawled road profile (`tools/takeoff_eval.py`): on `r1` and `e1`
/// values of 0.1 to 0.2 gave the best per-update agreement, and 0.2 against 0 on the held-out
/// `e2` gave 91.3% against 89.7% with half the spurious hops. One lane of one course.
const TAKEOFF_GAP: Real = 0.2;

/// A wedge-shaped ramp on the flat plane, rising along -z.
#[derive(Clone, Copy, Debug)]
pub struct Ramp {
    /// z where the slope starts, at the plane's height.
    pub start_z: f32,
    /// Centre line in x.
    pub center_x: f32,
    pub half_width: f32,
    /// Horizontal run of the climb.
    pub length: f32,
    pub grade_deg: f32,
    /// Flat top after the climb.
    pub top_length: f32,
    /// Horizontal run of the descent behind the top; zero is a vertical drop (a jump lip).
    pub down_length: f32,
}

/// A kart driven by the dynamics model inside a Rapier world.
pub struct RapierKart {
    world: PhysicsWorld,
    body: RigidBodyHandle,
    kart_collider: ColliderHandle,
    ground_collider: ColliderHandle,
    params: Params,
    state: State,
    origin: [f64; 3],
    /// Gravity in native units per second squared, or `None` (the default): the kart then
    /// always follows the road.
    gravity: Option<Vector>,
    /// Ballistic velocity (per second) while the kart is off the road.
    air_velocity: Option<Vector>,
    /// The body's height at the start of the previous update, to get its last vertical movement.
    previous_y: Option<Real>,
    /// The air law and the gravity it is tied to, loaded once.
    air_law: kart_dynamics::AirLaw,
    gravity_per_update: f64,
    /// Updates since take-off (0 at the first airborne update) and the vertical movement of the
    /// last ground update, per update.
    air_updates: u32,
    takeoff_rise: f64,
    /// A wall contact for the next update (`set_wall_contact`): the law and the horizontal wall normal on the road side.
    pending_contact: Option<(kart_dynamics::WallLaw, [f64; 2])>,
    /// The boost panels of the place (`set_boost_panels`) and the panel law.
    panels: BoostPanels,
    panel_law: PanelLaw,
}

impl RapierKart {
    /// Places the kart on flat ground at y = 0 with the given initial state. The Rapier body
    /// works in coordinates relative to the initial position, so f32 stays precise far from the
    /// course origin.
    pub fn new(params: Params, initial: State) -> Self {
        Self::with_ground(params, initial, &Ground::Flat)
    }

    /// Like [`RapierKart::new`] on the given ground. The body starts on the surface under the
    /// initial position.
    pub fn with_ground(params: Params, initial: State, ground: &Ground) -> Self {
        let mut world = PhysicsWorld::default();
        world.integration_parameters.dt = STEP_SECONDS as Real;
        // The kart follows the road surface; there is no measured gravity (see the module docs).
        world.gravity = Vector::new(0.0, 0.0, 0.0);
        // Rapier clamps speed at 400 units per second by default, and the model reaches 469.
        world.integration_parameters.normalized_max_linear_velocity = MAX_SPEED_PER_SECOND;
        let origin = initial.position;
        let ground_builder = match ground {
            Ground::Flat => ColliderBuilder::cuboid(GROUND_HALF_EXTENT, 1.0, GROUND_HALF_EXTENT)
                .translation(Vector::new(0.0, -1.0, 0.0)),
            Ground::Mesh {
                vertices,
                triangles,
            } => {
                // The body works relative to its start, so the mesh is shifted the same way.
                let shifted = vertices
                    .iter()
                    .map(|v| {
                        Vector::new(
                            v[0] - origin[0] as f32,
                            v[1] - origin[1] as f32,
                            v[2] - origin[2] as f32,
                        )
                    })
                    .collect();
                ColliderBuilder::trimesh(shifted, triangles.clone()).expect("a valid road mesh")
            }
        }
        .friction(0.0)
        .restitution(0.0);
        let ground_collider = world.insert_collider(ground_builder.build(), None);
        // One step with nothing moving builds the broad phase that the road probe queries.
        world.step();
        let start_height = Self::surface(&world, 0.0, 0.0, 0.0, None).map_or(0.0, |(h, _)| h);
        let body_builder = RigidBodyBuilder::dynamic()
            .translation(Vector::new(0.0, start_height + KART_HALF_EXTENTS[1], 0.0))
            .lock_rotations()
            .can_sleep(false);
        let body = world.insert_body(body_builder);
        // A ball of the box's half height: it rides over kinks in the road without catching,
        // which a box's corners would. Walls need the box again (collisions, TODO item 15).
        let collider = ColliderBuilder::ball(KART_HALF_EXTENTS[1])
            .friction(0.0)
            .restitution(0.0)
            .build();
        let kart_collider = world.insert_collider(collider, Some(body));
        Self {
            world,
            body,
            kart_collider,
            ground_collider,
            params,
            state: initial,
            origin,
            gravity: None,
            air_velocity: None,
            previous_y: None,
            air_law: kart_dynamics::AirLaw::checked_in().expect("checked-in air law"),
            gravity_per_update: kart_dynamics::Gravity::checked_in()
                .expect("checked-in gravity model")
                .per_update,
            air_updates: 0,
            takeoff_rise: 0.0,
            pending_contact: None,
            panels: BoostPanels::default(),
            panel_law: PanelLaw::checked_in().expect("checked-in boost panel model"),
        }
    }

    /// The boost panels of the place (none by default), as triangles seen from above in absolute coordinates. A kart on the
    /// road whose footprint meets one drives that update on [`Surface::BoostPanel`].
    pub fn set_boost_panels(&mut self, panels: BoostPanels) {
        self.panels = panels;
    }

    /// Replaces the air law (the checked-in one by default); used to compare variants.
    pub fn set_air_law(&mut self, law: kart_dynamics::AirLaw) {
        self.air_law = law;
    }

    pub fn params(&self) -> &Params {
        &self.params
    }

    /// The model's state, in absolute coordinates.
    pub fn state(&self) -> &State {
        &self.state
    }

    /// The road's height and unit normal under a point (relative coordinates), if any.
    fn surface(
        world: &PhysicsWorld,
        x: Real,
        z: Real,
        y_hint: Real,
        skip: Option<RigidBodyHandle>,
    ) -> Option<(Real, Vector)> {
        let filter = QueryFilter {
            exclude_rigid_body: skip,
            ..QueryFilter::default()
        };
        let ray = Ray::new(
            Vector::new(x, y_hint + PROBE_UP, z),
            Vector::new(0.0, -1.0, 0.0),
        );
        let (_, hit) = world.cast_ray_and_get_normal(&ray, PROBE_LENGTH, false, filter)?;
        Some((y_hint + PROBE_UP - hit.time_of_impact, hit.normal))
    }

    /// Switches gravity on (`Some`) or off (`None`, the default). With it on the kart leaves the
    /// road where the road falls away and flies ballistically until the road is met again.
    pub fn set_gravity(&mut self, gravity: Option<[f32; 3]>) {
        self.gravity = gravity.map(|g| Vector::new(g[0], g[1], g[2]));
        if self.gravity.is_none() {
            self.air_velocity = None;
        }
    }

    /// The gravity measured on Excitebike Arena (`models/mk8dx-4.0.0-gravity.v1.json`), in native
    /// units per second squared. It is a fit to two exploratory captures, not yet scored on
    /// fresh data.
    pub fn measured_gravity() -> [f32; 3] {
        let g = kart_dynamics::Gravity::checked_in().expect("checked-in gravity model");
        [0.0, g.per_second_squared() as f32, 0.0]
    }

    pub fn gravity(&self) -> Option<[f32; 3]> {
        self.gravity.map(|g| [g.x, g.y, g.z])
    }

    /// Whether the kart is off the road (only possible with gravity on).
    pub fn is_airborne(&self) -> bool {
        self.air_velocity.is_some()
    }

    /// Advances one game update: the model first, then the engine. The body moves at the model's
    /// speed along the road: horizontally by the model's heading, vertically so that the
    /// velocity lies in the road plane, plus a correction that keeps it on the surface.
    ///
    /// With gravity on (the measured value, see [`RapierKart::measured_gravity`]): if the road
    /// under the next position is more than `TAKEOFF_GAP` below the ballistic path (the kart's
    /// movement continued, plus one update of gravity), the kart takes off with that movement
    /// and falls under gravity from that update on, as in the captures. While airborne the model
    /// keeps stepping on the input with the air flags set (`Input::airborne`, `path_hold` after
    /// the path-freeze delay, `air_drag` after the apex plus delay, from `AirLaw`), the body's
    /// velocity is ballistic vertically, and the kart lands where the road is met. Landing on an
    /// up-slope multiplies the speed by `AirLaw::landing_uphill_speed_gain` (1.0, not adopted).
    pub fn step(&mut self, mut input: Input) {
        if self.air_velocity.is_some() {
            input.airborne = true;
            input.path_hold = self.air_updates >= self.air_law.path_freeze_delay_updates;
            input.air_drag = self
                .air_law
                .drag_active(self.air_updates, self.takeoff_rise, self.gravity_per_update)
                .then_some(self.air_law.drag_per_update);
            self.air_updates += 1;
        }
        if !input.airborne && input.surface == Surface::Road {
            // The update is boosted if the kart is on a panel where it ends, as the model would drive without one.
            let body = self.body_position();
            let ahead = [
                body[0] + self.state.movement[0],
                body[1],
                body[2] + self.state.movement[2],
            ];
            if self
                .panels
                .touched(&self.panel_law, ahead, self.state.heading_deg)
            {
                input.surface = Surface::BoostPanel;
            }
        }
        let before = self.state.clone();
        self.state = self.params.step(&self.state, input);
        if let Some((law, normal)) = self.pending_contact.take() {
            self.state = law.contact(&before, &self.state, normal);
        }
        let per_second = 1.0 / STEP_SECONDS as Real;
        let dt = STEP_SECONDS as Real;
        let body = &self.world.bodies[self.body];
        let (x, y, z) = (
            body.translation().x,
            body.translation().y,
            body.translation().z,
        );
        // The kart's last vertical movement, per update: what it carries over a crest.
        let last_rise = self.previous_y.map_or(0.0, |previous| y - previous);
        self.previous_y = Some(y);
        if let (Some(velocity), Some(g)) = (self.air_velocity, self.gravity) {
            // Vertical: gravity. Horizontal: the model's movement, which follows the air law
            // (flags set at the top of `step`).
            let velocity = Vector::new(
                (self.state.movement[0] / STEP_SECONDS) as Real,
                velocity.y,
                (self.state.movement[2] / STEP_SECONDS) as Real,
            ) + g * dt;
            self.world.bodies[self.body].set_linvel(velocity, true);
            self.world.step();
            let t = self.world.bodies[self.body].translation();
            let landed = Self::surface(&self.world, t.x, t.z, t.y, Some(self.body))
                .is_some_and(|(h, n)| t.y <= h + KART_HALF_EXTENTS[1] / n.y.max(1e-3));
            self.air_velocity = if landed { None } else { Some(velocity) };
            if landed {
                self.apply_landing_gain(t.x, t.z, t.y);
            }
            return;
        }
        let mx = (self.state.movement[0] * per_second as f64) as Real;
        let mz = (self.state.movement[2] * per_second as f64) as Real;
        let (mut vx, mut vy, mut vz) = (mx, 0.0, mz);
        if let Some((height, n)) = Self::surface(&self.world, x, z, y, Some(self.body)) {
            // Keep the along-road speed: lift the horizontal motion into the road plane and
            // rescale so its length equals the model's speed.
            let flat = (mx * mx + mz * mz).sqrt();
            if n.y > 1e-3 && flat > 0.0 {
                let climb = -(n.x * mx + n.z * mz) / n.y;
                let scale = flat / (flat * flat + climb * climb).sqrt();
                vx = mx * scale;
                vz = mz * scale;
                vy = climb * scale;
            }
            if let Some(g) = self.gravity {
                let ahead = (x + vx * dt, z + vz * dt);
                // The ballistic path continues the last movement, not the slope under the kart:
                // after a crest the road falls away from where the kart was heading, and a
                // test on the new slope's vertical speed would follow the road down instead.
                let ballistic_y = y + last_rise + g.y * dt * dt;
                let road_ahead =
                    Self::surface(&self.world, ahead.0, ahead.1, ballistic_y, Some(self.body))
                        .map(|(h, nn)| h + KART_HALF_EXTENTS[1] / nn.y.max(1e-3));
                if road_ahead.is_none_or(|h| ballistic_y - h > TAKEOFF_GAP) {
                    let leaving = Vector::new(vx, last_rise * per_second + g.y * dt, vz);
                    self.air_velocity = Some(leaving);
                    self.air_updates = 0;
                    self.takeoff_rise = f64::from(last_rise);
                    self.world.bodies[self.body].set_linvel(leaving, true);
                    self.world.step();
                    return;
                }
            }
            let error = height + KART_HALF_EXTENTS[1] / n.y.max(1e-3) - y;
            vy += error.clamp(-MAX_SNAP_PER_UPDATE, MAX_SNAP_PER_UPDATE) * per_second;
        }
        self.world.bodies[self.body].set_linvel(Vector::new(vx, vy, vz), true);
        self.world.step();
    }

    /// Landing on an up-slope keeps the 3D speed (about 7% more than the horizontal speed the
    /// flight ended with): see `AirLaw::landing_uphill_speed_gain`.
    fn apply_landing_gain(&mut self, x: Real, z: Real, y: Real) {
        let Some((_, n)) = Self::surface(&self.world, x, z, y, Some(self.body)) else {
            return;
        };
        let (mx, mz) = (self.state.movement[0], self.state.movement[2]);
        let uphill = f64::from(n.x) * mx + f64::from(n.z) * mz < 0.0;
        let grade = f64::from(n.y.clamp(-1.0, 1.0)).acos().to_degrees();
        if uphill && grade >= self.air_law.landing_uphill_min_grade_deg {
            let gain = self.air_law.landing_uphill_speed_gain;
            self.state.speed *= gain;
            self.state.movement[0] *= gain;
            self.state.movement[2] *= gain;
        }
    }

    /// The next `step` is a contact with a flat vertical wall: the wall law (TODO item 43) is applied on top of the ground step.
    /// Rapier does not detect the contact and does not respond to it: the walls are not colliders yet, the world supplies the contact.
    pub fn set_wall_contact(&mut self, law: kart_dynamics::WallLaw, normal: [f64; 2]) {
        self.pending_contact = Some((law, normal));
    }

    /// The unit normal of the road under the kart.
    pub fn ground_normal(&self) -> Option<[f64; 3]> {
        let t = self.world.bodies[self.body].translation();
        let (_, n) = Self::surface(&self.world, t.x, t.z, t.y, Some(self.body))?;
        Some([f64::from(n.x), f64::from(n.y), f64::from(n.z)])
    }

    /// The body's velocity in native units per second.
    pub fn velocity(&self) -> [f64; 3] {
        let v = self.world.bodies[self.body].linvel();
        [f64::from(v.x), f64::from(v.y), f64::from(v.z)]
    }

    /// The angle of the road under the kart, in degrees from horizontal (positive uphill along
    /// the model's heading is not distinguished here; this is the slope magnitude).
    pub fn grade_degrees(&self) -> Option<f64> {
        let t = self.world.bodies[self.body].translation();
        let (_, n) = Self::surface(&self.world, t.x, t.z, t.y, Some(self.body))?;
        Some(f64::from(n.y.clamp(-1.0, 1.0).acos()).to_degrees())
    }

    /// The body's position in the same absolute coordinates as the model's position.
    pub fn body_position(&self) -> [f64; 3] {
        let t = self.world.bodies[self.body].translation();
        [
            self.origin[0] + f64::from(t.x),
            self.origin[1] + f64::from(t.y) - f64::from(KART_HALF_EXTENTS[1]),
            self.origin[2] + f64::from(t.z),
        ]
    }

    /// Height of the box's underside above the road surface under it, which should stay near
    /// zero.
    pub fn clearance(&self) -> f64 {
        let t = self.world.bodies[self.body].translation();
        let (ground, cos) = Self::surface(&self.world, t.x, t.z, t.y, Some(self.body))
            .map_or((0.0, 1.0), |(h, n)| (h, n.y));
        f64::from(t.y - ground) - f64::from(KART_HALF_EXTENTS[1]) / f64::from(cos.max(1e-3))
    }

    /// Whether the narrow phase currently reports a touching contact with the ground.
    pub fn on_ground(&self) -> bool {
        !self.is_airborne()
            && self
                .world
                .narrow_phase
                .contact_pair(self.kart_collider, self.ground_collider)
                .is_some_and(|pair| pair.has_any_active_contact())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use kart_dynamics::{Racer, SteeringFit};

    fn kart() -> RapierKart {
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        RapierKart::new(params, State::at_rest([185.6, 0.0, 60.0], 180.0))
    }

    #[test]
    fn a_boost_panel_on_the_way_boosts_the_kart() {
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        // The kart starts at z = 60 and heads along -z; the panel is 30 units long from z = -100.
        let mut with = kart();
        with.set_boost_panels(BoostPanels::rectangle([170.0, 200.0], [-130.0, -100.0]));
        let mut without = kart();
        let mut first = None;
        for i in 0..400 {
            with.step(drive);
            without.step(drive);
            if first.is_none() && with.state().speed > without.state().speed + 0.2 {
                first = Some((i, with.body_position()[2]));
            }
            if first.is_some_and(|(k, _)| i == k + 40) {
                assert!(
                    (with.state().speed - 9.39).abs() < 0.01,
                    "{}",
                    with.state().speed
                );
            }
        }
        let (_, z) = first.expect("boosted");
        // The first boosted update ends on the panel, its front edge met by the 2-unit footprint.
        assert!((-108.0..=-98.0).contains(&z), "z {z}");
        assert!(!with.state().boosting() && with.state().speed < 7.83);
    }

    #[test]
    fn stays_on_flat_ground_while_driving_and_matches_the_model() {
        let mut k = kart();
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        for i in 0..600 {
            let steer = if (200..260).contains(&i) { 1 } else { 0 };
            k.step(Input { steer, ..drive });
        }
        assert!(k.clearance().abs() < 0.02, "clearance {}", k.clearance());
        assert!(k.on_ground());
        let model = k.state().position;
        let body = k.body_position();
        let error = ((model[0] - body[0]).powi(2) + (model[2] - body[2]).powi(2)).sqrt();
        assert!(error < 0.05, "horizontal error {error}");
        assert!(k.state().speed > 6.0);
    }

    #[test]
    fn climbs_a_ramp_at_the_models_speed_along_the_road() {
        // 10 degrees from z = -100 for 400 units of run, then flat. The kart heads along -z.
        let ground = Ground::ramp(-100.0, 400.0, 10.0, 500.0);
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        let mut k =
            RapierKart::with_ground(params, State::at_rest([0.0, 0.0, 0.0], 180.0), &ground);
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        let mut path = 0.0;
        let mut model_distance = 0.0;
        let mut previous = k.body_position();
        let mut worst_clearance: f64 = 0.0;
        for _ in 0..500 {
            k.step(drive);
            let p = k.body_position();
            path += ((p[0] - previous[0]).powi(2)
                + (p[1] - previous[1]).powi(2)
                + (p[2] - previous[2]).powi(2))
            .sqrt();
            model_distance += k.state().speed;
            previous = p;
            worst_clearance = worst_clearance.max(k.clearance().abs());
        }
        let rise = 400.0 * 10f64.to_radians().tan();
        let p = k.body_position();
        assert!(p[2] < -500.0, "z {}", p[2]);
        assert!((p[1] - rise).abs() < 0.2, "height {} against {rise}", p[1]);
        assert!(worst_clearance < 0.1, "clearance {worst_clearance}");
        // The distance the body covers equals the sum of the model's speeds to 0.5%.
        assert!(
            (path - model_distance).abs() < 0.005 * model_distance,
            "path {path} against {model_distance}"
        );
    }

    #[test]
    fn grade_is_reported_on_the_slope_and_zero_on_flat() {
        let ground = Ground::ramp(-100.0, 400.0, 10.0, 500.0);
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        let mut k =
            RapierKart::with_ground(params, State::at_rest([0.0, 0.0, 0.0], 180.0), &ground);
        assert!(k.grade_degrees().unwrap() < 0.5);
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        while k.body_position()[2] > -250.0 {
            k.step(drive);
        }
        let g = k.grade_degrees().unwrap();
        assert!((g - 10.0).abs() < 0.5, "grade {g}");
    }

    fn jump_ground() -> Ground {
        // A 10 degree wedge of 100 units of run that ends in a vertical drop, on the plane.
        Ground::with_ramps(&[Ramp {
            start_z: -200.0,
            center_x: 0.0,
            half_width: 50.0,
            length: 100.0,
            grade_deg: 10.0,
            top_length: 0.0,
            down_length: 0.0,
        }])
    }

    fn jump_kart(gravity: bool) -> RapierKart {
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        let mut k = RapierKart::with_ground(
            params,
            State::at_rest([0.0, 0.0, 0.0], 180.0),
            &jump_ground(),
        );
        if gravity {
            k.set_gravity(Some(RapierKart::measured_gravity()));
        }
        k
    }

    #[test]
    fn composed_ground_gives_the_same_climb_as_the_single_ramp() {
        let mut k = jump_kart(false);
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        let rise = 100.0 * 10f64.to_radians().tan();
        let mut top = 0.0f64;
        for _ in 0..200 {
            k.step(drive);
            top = top.max(k.body_position()[1]);
            assert!(!k.is_airborne());
        }
        // One update of travel along the slope past the lip is allowed (no gravity: the next
        // update snaps back to the plane).
        assert!((top - rise).abs() < 1.5, "top {top} against {rise}");
    }

    #[test]
    fn with_gravity_the_kart_leaves_the_lip_flies_and_lands_on_the_plane() {
        let mut k = jump_kart(true);
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        let (mut flew, mut apex) = (false, 0.0f64);
        // 1,500 updates end well inside the plane (the flight lands within a few dozen updates).
        for _ in 0..1500 {
            k.step(drive);
            flew |= k.is_airborne();
            apex = apex.max(k.body_position()[1]);
        }
        assert!(flew, "never left the road");
        let rise = 100.0 * 10f64.to_radians().tan();
        assert!(apex > rise + 1.0, "apex {apex} against lip {rise}");
        assert!(
            !k.is_airborne(),
            "still in the air at {:?} v {:?}",
            k.body_position(),
            k.velocity()
        );
        assert!(k.clearance().abs() < 0.1, "clearance {}", k.clearance());
        assert!(k.body_position()[1].abs() < 0.1);
    }

    #[test]
    fn leaves_the_crest_where_a_climb_turns_into_a_descent_whatever_the_phase() {
        // A 5 degree hill with a short top and a descent of the same grade. The kart reaches the
        // crest at a different fraction of an update for each start offset; testing the new
        // slope's vertical speed instead of the last movement missed the take-off for some.
        for offset in 0..14 {
            let ground = Ground::with_ramps(&[Ramp {
                start_z: -300.0 - offset as f32 * 0.5,
                center_x: 0.0,
                half_width: 50.0,
                length: 200.0,
                grade_deg: 5.0,
                top_length: 60.0,
                down_length: 200.0,
            }]);
            let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
            let mut k =
                RapierKart::with_ground(params, State::at_rest([0.0, 0.0, 0.0], 180.0), &ground);
            k.set_gravity(Some(RapierKart::measured_gravity()));
            let drive = Input {
                throttle: true,
                ..Input::default()
            };
            let mut flights = 0;
            let mut was = false;
            for _ in 0..400 {
                k.step(drive);
                let now = k.is_airborne();
                flights += usize::from(now && !was);
                was = now;
                if k.body_position()[2] < -620.0 {
                    break;
                }
            }
            // One flight off the climb's crest and one off the top's end.
            assert!(flights >= 2, "offset {offset}: {flights} flights");
        }
    }

    #[test]
    fn gravity_off_never_leaves_the_road_over_the_same_lip() {
        let mut k = jump_kart(false);
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        for _ in 0..400 {
            k.step(drive);
            assert!(!k.is_airborne());
        }
        // It followed the drop down to the plane (5 units per update at most).
        assert!(k.clearance().abs() < 0.1, "clearance {}", k.clearance());
    }

    #[test]
    fn excitebike_first_jump_flies_like_the_captured_one() {
        // Captured (r1, e1 to e3, throttle held from the start): the first big jump leaves at
        // z 962 with a vertical movement of +2.9 to +3.1, is more than 1 unit above the road for 49
        // updates, peaks 46.5 above the start line's height and lands near z 642. The course is
        // the profile crawled from the same lane (in-sample geometry) and nothing here was
        // fitted to these flights: gravity came from other flights and the take-off rule from
        // replays, so this checks the course mesh and the airborne code together.
        let ground = Ground::excitebike_lane(40.0);
        let params = Params::checked_in(Racer::Mario, 0, SteeringFit::Refit).unwrap();
        let (position, heading) = EXCITEBIKE_START;
        let mut k = RapierKart::with_ground(params, State::at_rest(position, heading), &ground);
        k.set_gravity(Some(RapierKart::measured_gravity()));
        let drive = Input {
            throttle: true,
            ..Input::default()
        };
        let (mut start, mut landing, mut apex) = (None, None, 0.0f64);
        for i in 0..400 {
            k.step(drive);
            let p = k.body_position();
            if start.is_none() && k.is_airborne() && p[2] < 1000.0 {
                start = Some((i, p[2]));
            }
            if let Some((_, _)) = start
                && landing.is_none()
            {
                apex = apex.max(p[1] - position[1]);
                if !k.is_airborne() {
                    landing = Some((i, p[2]));
                }
            }
        }
        let ((a, z0), (b, z1)) = (start.unwrap(), landing.unwrap());
        eprintln!(
            "first jump: take-off z {z0:.0}, {} updates in the air, apex {apex:.1}, landing z {z1:.0}",
            b - a
        );
        assert!((z0 - 962.0).abs() < 15.0, "take-off at z {z0}");
        assert!((40..=60).contains(&(b - a)), "flight of {} updates", b - a);
        assert!((z1 - 642.0).abs() < 40.0, "landing at z {z1}");
        assert!((apex - 46.5).abs() < 8.0, "apex {apex} above the start");
    }

    #[test]
    fn rests_without_input() {
        let mut k = kart();
        for _ in 0..120 {
            k.step(Input::default());
        }
        assert!(k.clearance().abs() < 0.02);
        assert_eq!(k.state().speed, 0.0);
        let body = k.body_position();
        assert!((body[0] - 185.6).abs() < 1e-3 && (body[2] - 60.0).abs() < 1e-3);
    }
}
