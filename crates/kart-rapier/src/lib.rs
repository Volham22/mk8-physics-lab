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
//! gravity and no airtime: no free flight was observed in any capture, so a gravity constant
//! would be invented. Collisions with walls and boosts are not modelled here.
//!
//! The engine runs headless through the `rapier` crate that `bevy_rapier3d` re-exports. No Bevy
//! app, window or renderer is created.

pub use bevy;
pub use bevy_rapier3d;
pub use kart_dynamics;

use bevy_rapier3d::rapier::prelude::*;
use kart_dynamics::{Input, Params, STEP_SECONDS, State};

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
}
const MAX_SPEED_PER_SECOND: Real = 10_000.0;

/// A kart driven by the dynamics model inside a Rapier world.
pub struct RapierKart {
    world: PhysicsWorld,
    body: RigidBodyHandle,
    kart_collider: ColliderHandle,
    ground_collider: ColliderHandle,
    params: Params,
    state: State,
    origin: [f64; 3],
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
        }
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

    /// Advances one game update: the model first, then the engine. The body moves at the model's
    /// speed along the road: horizontally by the model's heading, vertically so that the
    /// velocity lies in the road plane, plus a correction that keeps it on the surface.
    pub fn step(&mut self, input: Input) {
        self.state = self.params.step(&self.state, input);
        let per_second = 1.0 / STEP_SECONDS;
        let body = &self.world.bodies[self.body];
        let (x, y, z) = (
            body.translation().x,
            body.translation().y,
            body.translation().z,
        );
        let mx = (self.state.movement[0] * per_second) as Real;
        let mz = (self.state.movement[2] * per_second) as Real;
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
            let error = height + KART_HALF_EXTENTS[1] / n.y.max(1e-3) - y;
            vy += error.clamp(-MAX_SNAP_PER_UPDATE, MAX_SNAP_PER_UPDATE) * per_second as Real;
        }
        self.world.bodies[self.body].set_linvel(Vector::new(vx, vy, vz), true);
        self.world.step();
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
        self.world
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
