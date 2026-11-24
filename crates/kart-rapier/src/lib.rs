//! Headless Rapier adapter for the kart dynamics.
//!
//! `kart-dynamics` decides how the kart moves each game update. This crate owns a Rapier world
//! with a flat ground and one dynamic kart body, feeds the model's movement vector to the body as
//! its velocity, and steps the world by the same 1/60 s. The ground keeps the body from falling
//! and gives a contact to query. Rapier's collision response does not alter the horizontal motion
//! in this setup: friction and restitution are zero, rotations are locked and the heading is
//! applied from the model. Collisions with walls, slopes and boosts are not modelled yet, because
//! the dynamics has no measured law for them.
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
        let mut world = PhysicsWorld::default();
        world.integration_parameters.dt = STEP_SECONDS as Real;
        // Rapier clamps speed at 400 units per second by default, and the model reaches 469.
        world.integration_parameters.normalized_max_linear_velocity = MAX_SPEED_PER_SECOND;
        let ground = ColliderBuilder::cuboid(GROUND_HALF_EXTENT, 1.0, GROUND_HALF_EXTENT)
            .translation(Vector::new(0.0, -1.0, 0.0))
            .friction(0.0)
            .restitution(0.0)
            .build();
        let ground_collider = world.insert_collider(ground, None);
        let body_builder = RigidBodyBuilder::dynamic()
            .translation(Vector::new(0.0, KART_HALF_EXTENTS[1], 0.0))
            .lock_rotations()
            .can_sleep(false);
        let body = world.insert_body(body_builder);
        let collider = ColliderBuilder::cuboid(
            KART_HALF_EXTENTS[0],
            KART_HALF_EXTENTS[1],
            KART_HALF_EXTENTS[2],
        )
        .friction(0.0)
        .restitution(0.0)
        .build();
        let kart_collider = world.insert_collider(collider, Some(body));
        let origin = initial.position;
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

    /// Advances one game update: the model first, then the engine with the model's movement.
    pub fn step(&mut self, input: Input) {
        self.state = self.params.step(&self.state, input);
        let per_second = 1.0 / STEP_SECONDS;
        let body = &mut self.world.bodies[self.body];
        let vy = body.linvel().y;
        body.set_linvel(
            Vector::new(
                (self.state.movement[0] * per_second) as Real,
                vy,
                (self.state.movement[2] * per_second) as Real,
            ),
            true,
        );
        self.world.step();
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

    /// Height of the box's underside above the ground plane, which should stay near zero.
    pub fn clearance(&self) -> f64 {
        f64::from(self.world.bodies[self.body].translation().y) - f64::from(KART_HALF_EXTENTS[1])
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
