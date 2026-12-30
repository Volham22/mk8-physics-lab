//! A figure-8 road painted on the flat test plane (`--figure8`), to try drifts by feel (TODO item 56).
//!
//! Not a measured course: the size is a choice. The road is paint only. The plane beside it has the same physics (no
//! grass, no walls), so leaving it costs nothing.
//!
//! Two straights cross at a right angle and a three-quarter circle joins their ends on each side. From the start the
//! kart drives along -z, crosses the middle, turns 270 degrees Right, crosses again and turns 270 degrees Left.

use bevy::asset::RenderAssetUsages;
use bevy::mesh::PrimitiveTopology;
use bevy::prelude::*;
use std::f32::consts::{FRAC_PI_2, PI};

/// Radius of the centre line, native units. Between the measured radii of a drift with a neutral stick (342) and with the
/// stick half out (666, both at entry speed 7.1), so that it takes stick changes to hold a drift on the road.
pub const RADIUS: f32 = 400.0;
pub const HALF_WIDTH: f32 = 60.0;
/// The crossing. The kart starts at z = 60, 350 units before it.
const CENTRE: Vec2 = Vec2::new(0.0, -290.0);
/// Points per straight and per loop (one point about every 20 units).
const STRAIGHT_POINTS: usize = 40;
const LOOP_POINTS: usize = 94;

/// The centre line as (x, z) points in driving order, closed: the last point is followed by the first.
pub fn centre_line() -> Vec<Vec2> {
    let mut points = Vec::new();
    let mut straight = |from: Vec2, to: Vec2| {
        for i in 0..STRAIGHT_POINTS {
            points.push(CENTRE + from.lerp(to, i as f32 / STRAIGHT_POINTS as f32));
        }
    };
    let r = RADIUS;
    straight(Vec2::new(0.0, r), Vec2::new(0.0, -r));
    // Loops: the angle is atan2(z, x) around the loop's centre. Right turns raise it, Left turns lower it.
    let turn = |points: &mut Vec<Vec2>, centre: Vec2, start: f32, sign: f32| {
        for i in 0..LOOP_POINTS {
            let a = start + sign * 1.5 * PI * i as f32 / LOOP_POINTS as f32;
            points.push(CENTRE + centre + r * Vec2::new(a.cos(), a.sin()));
        }
    };
    turn(&mut points, Vec2::new(r, -r), PI, 1.0);
    for i in 0..STRAIGHT_POINTS {
        let t = i as f32 / STRAIGHT_POINTS as f32;
        points.push(CENTRE + Vec2::new(r, 0.0).lerp(Vec2::new(-r, 0.0), t));
    }
    turn(&mut points, Vec2::new(-r, r), -FRAC_PI_2, -1.0);
    points
}

/// Distance of (x, z) from the nearest centre line.
pub fn offset(line: &[Vec2], p: Vec2) -> f32 {
    (0..line.len())
        .map(|i| {
            let (a, b) = (line[i], line[(i + 1) % line.len()]);
            let t = ((p - a).dot(b - a) / (b - a).length_squared()).clamp(0.0, 1.0);
            p.distance(a.lerp(b, t))
        })
        .fold(f32::INFINITY, f32::min)
}

/// Unit vector to the driver's right at point `i`.
fn right(line: &[Vec2], i: usize) -> Vec2 {
    let n = line.len();
    let d = (line[(i + 1) % n] - line[(i + n - 1) % n]).normalize();
    // Facing -z (0, -1), the right is +x.
    Vec2::new(-d.y, d.x)
}

/// A strip along the line between two side offsets, at height `y`; `dash` keeps every other group of that many points.
fn strip(line: &[Vec2], from: f32, to: f32, y: f32, dash: Option<usize>) -> Mesh {
    let n = line.len();
    let mut positions: Vec<[f32; 3]> = Vec::new();
    let corner = |i: usize, side: f32| {
        let p = line[i % n] + right(line, i % n) * side;
        [p.x, y, p.y]
    };
    for i in 0..n {
        if dash.is_some_and(|d| (i / d) % 2 == 1) {
            continue;
        }
        let (a, b) = (corner(i, from), corner(i, to));
        let (c, d) = (corner(i + 1, from), corner(i + 1, to));
        // Counter-clockwise seen from above.
        positions.extend([a, b, c, b, d, c]);
    }
    let normals = vec![[0.0, 1.0, 0.0]; positions.len()];
    Mesh::new(
        PrimitiveTopology::TriangleList,
        RenderAssetUsages::RENDER_WORLD,
    )
    .with_inserted_attribute(Mesh::ATTRIBUTE_POSITION, positions)
    .with_inserted_attribute(Mesh::ATTRIBUTE_NORMAL, normals)
}

/// Draws the road, its edge and centre lines, and posts beside it that show the speed.
pub fn spawn(
    commands: &mut Commands,
    meshes: &mut Assets<Mesh>,
    materials: &mut Assets<StandardMaterial>,
) {
    let line = centre_line();
    let mut paint = |mesh: Mesh, color: Color| {
        commands.spawn((
            Mesh3d(meshes.add(mesh)),
            MeshMaterial3d(materials.add(StandardMaterial {
                base_color: color,
                perceptual_roughness: 1.0,
                ..default()
            })),
        ));
    };
    let white = Color::srgb(0.92, 0.92, 0.92);
    // The edge lines lie under the road, so that the crossing stays open.
    paint(
        strip(&line, -HALF_WIDTH - 3.0, HALF_WIDTH + 3.0, 0.04, None),
        white,
    );
    paint(
        strip(&line, -HALF_WIDTH, HALF_WIDTH, 0.08, None),
        Color::srgb(0.33, 0.33, 0.37),
    );
    paint(strip(&line, -1.0, 1.0, 0.12, Some(2)), white);

    let post = meshes.add(Cuboid::new(1.0, 8.0, 1.0));
    let colors = [Color::srgb(0.85, 0.2, 0.2), white].map(|c| materials.add(c));
    for i in (0..line.len()).step_by(5) {
        for side in [-1.0, 1.0] {
            let p = line[i] + right(&line, i) * side * (HALF_WIDTH + 8.0);
            if offset(&line, p) < HALF_WIDTH + 4.0 {
                continue; // it would stand on the other road at the crossing
            }
            commands.spawn((
                Mesh3d(post.clone()),
                MeshMaterial3d(colors[i / 5 % 2].clone()),
                Transform::from_xyz(p.x, 4.0, p.y),
            ));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_line_is_closed_smooth_and_turns_right_then_left() {
        let line = centre_line();
        let n = line.len();
        let mut turned = Vec::new();
        for i in 0..n {
            let (a, b, c) = (line[i], line[(i + 1) % n], line[(i + 2) % n]);
            assert!((15.0..25.0).contains(&a.distance(b)), "step {i}");
            let angle = (b - a).angle_to(c - b).to_degrees();
            assert!(angle.abs() < 3.5, "corner of {angle} degrees at {i}");
            turned.push(angle);
        }
        let right: f32 = turned.iter().filter(|a| **a > 0.0).sum();
        let left: f32 = turned.iter().filter(|a| **a < 0.0).sum();
        assert!((right - 270.0).abs() < 1.0 && (left + 270.0).abs() < 1.0);
    }

    #[test]
    fn the_kart_starts_on_the_road_and_drives_along_it() {
        let line = centre_line();
        let (p, heading) = crate::TEST_START;
        assert_eq!(heading, 180.0); // along -z
        for ahead in [0.0, 300.0, 700.0] {
            assert!(offset(&line, Vec2::new(p[0] as f32, p[2] as f32 - ahead)) < 0.01);
        }
        // the first loop is on the right (+x), and the inside of a loop is not road
        assert!(offset(&line, CENTRE + Vec2::new(2.0 * RADIUS, -RADIUS)) < 0.2);
        assert!(offset(&line, CENTRE + Vec2::new(RADIUS, -RADIUS)) > RADIUS - 1.0);
    }

    #[test]
    fn the_right_side_of_the_start_straight_is_plus_x() {
        let r = right(&centre_line(), 10);
        assert!((r - Vec2::X).length() < 1e-4, "{r}");
    }

    /// The road does its job if one drift can be held around a loop with the keyboard's stick positions.
    #[test]
    fn one_drift_fits_a_whole_loop() {
        use kart_rapier::kart_dynamics as kd;
        let mut kart = crate::Sim::new(true, crate::Place::Figure8).kart;
        let line = centre_line();
        let centre = CENTRE + Vec2::new(RADIUS, -RADIUS);
        let (mut widest, mut turned, mut last) = (0.0f32, 0.0f64, None);
        for _ in 0..1200 {
            let p = kart.body_position();
            let p = Vec2::new(p[0] as f32, p[2] as f32);
            let drift = p.y < CENTRE.y - RADIUS + 120.0 || last.is_some();
            let wide = p.distance(centre) - RADIUS;
            let steer = match kart.state().drift.map(|d| d.phase) {
                _ if !drift => 0,
                Some(kd::drift::Phase::Active) if wide < -8.0 => 1, // inside the line: stick out
                Some(kd::drift::Phase::Active) if wide < 8.0 => 0,
                _ => -1, // Right
            };
            kart.step(kd::Input {
                throttle: true,
                steer,
                drift,
                ..kd::Input::default()
            });
            if let Some(d) = kart.state().drift {
                turned += last.map_or(0.0, |l: f64| l - d.path_deg);
                last = Some(d.path_deg);
                widest = widest.max(offset(&line, p));
                if turned > 270.0 {
                    break;
                }
            }
        }
        assert!(turned > 270.0, "turned {turned} degrees");
        assert!(widest < HALF_WIDTH, "{widest} units from the centre line");
    }

    #[test]
    fn the_road_faces_up() {
        let mesh = strip(&centre_line(), -HALF_WIDTH, HALF_WIDTH, 0.0, None);
        let p = mesh
            .attribute(Mesh::ATTRIBUTE_POSITION)
            .and_then(|a| a.as_float3())
            .unwrap();
        for t in p.chunks(3) {
            let [a, b, c] = [t[0], t[1], t[2]].map(Vec3::from);
            assert!((b - a).cross(c - a).y > 0.0);
        }
    }
}
