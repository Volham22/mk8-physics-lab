//! Interactive viewer for the measured kart model: keyboard driving, a chase camera, a flat
//! plane and some ramps.
//!
//! The physics is `kart-rapier` (which drives `kart-dynamics` from the versioned model files).
//! This crate only draws it and turns keys into `kart_dynamics::Input`. Nothing here is a
//! measurement. The gravity that makes the kart fly off the ramps and the horizontal laws in
//! flight are fitted to Excitebike Arena captures (`models/mk8dx-4.0.0-gravity.v1.json`,
//! `models/mk8dx-4.0.0-air.v1.json`; Mario, standard equipment, one lane), the take-off rule was
//! tuned on replays of those captures (`tools/takeoff_eval.py`) and leaves the road about 4
//! updates early, and the kart's size on screen is a choice (native
//! units have no physical conversion). The 22.5 ms key delay measured on the emulator's injection
//! path is not applied: it belongs to that path, not to the game.
//!
//! `--excitebike` drives the start lane of Excitebike Arena instead: a road built from the
//! lane's measured height profile (`courses/excitebike-lane-profile.v1.json`), extruded flat
//! across the lane, which has not been checked. About a quarter of its bins were interpolated.
//!
//! `--figure8` drives a flat plane with a figure-8 road painted on it, to try drifts by feel. Not a measured course.
//!
//! Keys: A throttle, S brake, Left/Right steer (the last one pressed wins), E Mushroom, H hop and drift (stick toward the hop to drift, D for half stick), G gravity on/off, R reset.
//!
//! Drift visuals (cosmetic, nothing here feeds the model back): the hop is drawn as a lift of the
//! kart from the measured hop (vertical movement 0.95 at the press, gravity -0.1502 per update
//! squared, apex 3.5; report section "Hops and a drift scout"); the model's movement stays flat
//! during the hop. Sparks at the rear wheels appear once the charge counter passes a stage
//! threshold (blue, orange, purple: only the first stage was seen in the game, the other two
//! colours are a choice), grey smoke puffs leave the rear wheels during the steady drift (a choice,
//! not measured), and a flame shows behind the kart while a release boost runs. The motion itself is the drift
//! model v5 of `kart-dynamics` (report sections "Drift model v2" to "Drift model v5"), including the chassis swing back after a release
//! and a new hop pressed during one. The ramps and figure-8 places have a boost panel (orange) on their start straight, right of the
//! start line, at an invented place. Not modelled: walls, grass, slopes, and the drift's own speed law over a panel.

mod figure8;

use bevy::asset::RenderAssetUsages;
use bevy::mesh::PrimitiveTopology;
use bevy::prelude::*;
use kart_rapier::kart_dynamics as kd;
use kart_rapier::{EXCITEBIKE_START, Ground, Ramp, RapierKart};

/// Where the kart starts on the test ground: the Stadium grid height, on the x = 0 line.
/// Heading 180 degrees points along -z, as on the Stadium straight.
const TEST_START: ([f64; 3], f64) = ([0.0, 0.0, 60.0], 180.0);

/// Visual size of the kart in native units. A choice for readability, not a measurement.
const BODY: Vec3 = Vec3::new(3.0, 1.0, 6.0);
const WHEEL_RADIUS: f32 = 0.9;
const BELLY: f32 = 0.9;
/// Chase camera: distance behind the kart and height above it.
const CAMERA_DISTANCE: f32 = 16.0;
const CAMERA_HEIGHT: f32 = 7.0;
/// How far the camera turns from the chassis heading (0) toward the direction of travel (1) during a drift, where the
/// two are 45 to 51 degrees apart. A taste setting, not a measurement of the game's camera.
/// It also holds after a release: going back to the chassis heading there moves the camera suddenly.
const CAMERA_DRIFT_TRAVEL_BLEND: f32 = 0.7;

/// The test ground: the plane plus ramps along -z (all on the x = 0 line).
fn test_ramps() -> Vec<Ramp> {
    let ramp = |start_z, length, grade_deg, top_length, down_length| Ramp {
        start_z,
        center_x: 0.0,
        half_width: 60.0,
        length,
        grade_deg,
        top_length,
        down_length,
    };
    vec![
        // Gentle 5 degree hill with a descent.
        ramp(-400.0, 300.0, 5.0, 100.0, 300.0),
        // 10 degree hill with a descent.
        ramp(-1400.0, 300.0, 10.0, 100.0, 300.0),
        // Small kicker: 4 degrees, then a vertical drop.
        ramp(-2600.0, 100.0, 4.0, 0.0, 0.0),
        // Big jump: 12 degrees, then a vertical drop.
        ramp(-5000.0, 150.0, 12.0, 0.0, 0.0),
    ]
}

/// Boost panels of the viewer's own scenes, as x and z ranges on the flat plane: one on the start straight of the ramps and
/// of the figure-8, right of the start line, before the first hill and the crossing. Invented places, not panels of a course.
const PANELS: [([f32; 2], [f32; 2]); 1] = [([12.0, 42.0], [-200.0, -170.0])];

fn panels_of(place: Place) -> &'static [([f32; 2], [f32; 2])] {
    match place {
        Place::Ramps | Place::Figure8 => &PANELS,
        Place::Plane | Place::Excitebike => &[],
    }
}

/// A recorded drive to replay: the model is driven by the recorded key inputs from the recorded seed state, and a ghost
/// follows the recorded heading and position, so the two can be compared by eye (TODO item 17.10).
struct ReplayData {
    id: String,
    seed: (f64, f64, f64, [f64; 3]),
    inputs: Vec<kd::Input>,
    /// Recorded position (relative to the seed) and heading, one per update after the seed.
    ghost: Vec<([f64; 2], f64)>,
    /// A wall contact (`wall_contact` scenarios): the input row whose step is the contact and the wall normal on the road side.
    contact: Option<(usize, [f64; 2])>,
}

impl ReplayData {
    /// Reads scenario `id` from a scenario file written by `tools/drift_scenarios.py` or the other scenario exporters.
    fn load(path: &str, id: &str) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
        for line in text.lines().skip(1) {
            let v: serde_json::Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
            if v["id"].as_str() != Some(id) {
                continue;
            }
            let num = |x: &serde_json::Value| x.as_f64().unwrap_or(0.0);
            let m = &v["seed"]["movement"];
            let seed = (
                num(&v["seed"]["speed"]),
                num(&v["seed"]["yaw_rate"]),
                num(&v["seed"]["heading_deg"]),
                [num(&m[0]), num(&m[1]), num(&m[2])],
            );
            let inputs = v["inputs"]
                .as_array()
                .ok_or("no inputs")?
                .iter()
                .map(|r| kd::Input {
                    throttle: r["throttle"].as_bool().unwrap_or(false),
                    brake: r["brake"].as_bool().unwrap_or(false),
                    steer: r["steer"].as_i64().unwrap_or(0) as i8,
                    drift: r["drift"].as_bool().unwrap_or(false),
                    half_stick: r["stick_scale"].as_f64().is_some_and(|s| s < 0.75),
                    item: r["item"].as_bool().unwrap_or(false),
                    surface: match r["surface"].as_str() {
                        Some("off_road") => kd::Surface::OffRoad,
                        Some("boost_panel") => kd::Surface::BoostPanel,
                        _ => kd::Surface::Road,
                    },
                    ..kd::Input::default()
                })
                .collect();
            let ghost = v["reference"]
                .as_array()
                .ok_or("no reference")?
                .iter()
                .map(|r| {
                    let x = &r["values"];
                    (
                        [num(&x["position_x"]), num(&x["position_z"])],
                        num(&x["heading_deg"]),
                    )
                })
                .collect();
            let contact = v["contact"]["update"].as_u64().map(|k| {
                (
                    k as usize,
                    [
                        num(&v["contact"]["normal"][0]),
                        num(&v["contact"]["normal"][1]),
                    ],
                )
            });
            return Ok(Self {
                id: id.to_string(),
                seed,
                inputs,
                ghost,
                contact,
            });
        }
        Err(format!("scenario {id} not found in {path}"))
    }
}

#[derive(Resource)]
struct Replay {
    data: ReplayData,
    step: usize,
}

#[derive(Component)]
struct GhostVisual;

/// What the kart drives on.
#[derive(Clone, Copy, PartialEq)]
enum Place {
    /// The flat plane with ramps.
    Ramps,
    /// The flat plane without ramps: replays.
    Plane,
    /// The flat plane with the painted figure-8 road.
    Figure8,
    /// The measured start lane of Excitebike Arena.
    Excitebike,
}

#[derive(Resource)]
struct Sim {
    kart: RapierKart,
    ground: Ground,
    gravity_on: bool,
    start: ([f64; 3], f64),
    place: Place,
}

impl Sim {
    fn new(gravity_on: bool, place: Place) -> Self {
        let (ground, start) = match place {
            Place::Excitebike => (Ground::excitebike_lane(60.0), EXCITEBIKE_START),
            Place::Ramps => (Ground::with_ramps(&test_ramps()), TEST_START),
            Place::Plane | Place::Figure8 => (Ground::with_ramps(&[]), TEST_START),
        };
        let mut kart = Self::build(&ground, gravity_on, start);
        kart.set_boost_panels(Self::panels(place));
        Self {
            kart,
            ground,
            gravity_on,
            start,
            place,
        }
    }

    /// A flat plane with the model kart at the recorded seed state, no gravity.
    fn new_replay(data: &ReplayData) -> Self {
        let ground = Ground::with_ramps(&[]);
        let start = TEST_START;
        let mut sim = Self {
            kart: Self::build(&ground, false, start),
            ground,
            gravity_on: false,
            start,
            place: Place::Plane,
        };
        sim.restart_replay(data);
        sim
    }

    fn restart_replay(&mut self, data: &ReplayData) {
        let params = kd::Params::checked_in(kd::Racer::Mario, 0, kd::SteeringFit::Refit)
            .expect("checked-in model files");
        let (speed, yaw_rate, heading, movement) = data.seed;
        let state = params.seeded(speed, yaw_rate, heading, movement, self.start.0);
        self.kart = RapierKart::with_ground(params, state, &self.ground);
    }

    fn build(ground: &Ground, gravity_on: bool, start: ([f64; 3], f64)) -> RapierKart {
        let params = kd::Params::checked_in(kd::Racer::Mario, 0, kd::SteeringFit::Refit)
            .expect("checked-in model files");
        let mut kart =
            RapierKart::with_ground(params, kd::State::at_rest(start.0, start.1), ground);
        if gravity_on {
            kart.set_gravity(Some(RapierKart::measured_gravity()));
        }
        kart
    }

    fn reset(&mut self) {
        self.kart = Self::build(&self.ground, self.gravity_on, self.start);
        self.kart.set_boost_panels(Self::panels(self.place));
    }

    fn panels(place: Place) -> kd::BoostPanels {
        let triangles = panels_of(place)
            .iter()
            .flat_map(|(x, z)| {
                kd::BoostPanels::rectangle(x.map(f64::from), z.map(f64::from)).triangles
            })
            .collect();
        kd::BoostPanels { triangles }
    }
}

/// Keys as of the last frame. `item` waits here until a fixed step takes it, so a press between
/// two steps is not lost.
#[derive(Resource, Default)]
struct Keys {
    throttle: bool,
    brake: bool,
    steer: i8,
    /// The arrow pressed last was Left: it wins while both are down.
    left_last: bool,
    item: bool,
    /// H: hop and drift (R in the game).
    drift: bool,
    /// D: the half-stick modifier of the drift laws.
    half: bool,
}

/// The kart's last tilt on the road, kept while it is in the air (the chassis pitch and roll in
/// flight are not modelled: the captures show the chassis pitching 9 to 30 degrees, unmeasured as a
/// law).
#[derive(Resource, Default)]
struct Tilt(Quat);

/// Vertical lift of the drawn kart during a drift hop, in native units (cosmetic).
#[derive(Resource, Default)]
struct Lift(f32);

/// Vertical movement at the hop press and gravity per update squared, as measured (report section
/// "Hops and a drift scout").
const HOP_RISE: f64 = 0.95;
const HOP_GRAVITY: f64 = -0.1502;

/// Height above the road `k` updates after the `h` press: the sum of the vertical movements, floored
/// at the road (the hop lasts 13 to 14 updates, the apex is 3.5).
fn hop_height(k: u32) -> f64 {
    let k = f64::from(k);
    (HOP_RISE * k + HOP_GRAVITY * k * (k - 1.0) / 2.0).max(0.0)
}

/// The drift laws, for the stage thresholds.
#[derive(Resource)]
struct Law(kd::DriftLaw);

/// A smoke puff: left in world space where it was spawned, it rises, grows, then shrinks away.
#[derive(Component)]
struct Smoke {
    age: f32,
}
#[derive(Resource)]
struct SmokeAssets {
    mesh: Handle<Mesh>,
    material: Handle<StandardMaterial>,
}
const SMOKE_LIFE: f32 = 0.7;
const SMOKE_RISE: f32 = 5.0;
const SMOKE_SIZE: f32 = 3.0;

#[derive(Component)]
struct Spark;
#[derive(Component)]
struct Flame;
#[derive(Resource)]
struct SparkMaterials {
    stages: [Handle<StandardMaterial>; 3],
    flame: Handle<StandardMaterial>,
}

#[derive(Component)]
struct KartVisual;
#[derive(Component)]
struct Hud;

fn replay_args() -> Option<ReplayData> {
    let args: Vec<String> = std::env::args().collect();
    let i = args.iter().position(|a| a == "--replay")?;
    let (Some(path), Some(id)) = (args.get(i + 1), args.get(i + 2)) else {
        eprintln!("usage: kart-viewer --replay SCENARIOS.ndjson ID");
        std::process::exit(2);
    };
    match ReplayData::load(path, id) {
        Ok(data) => Some(data),
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(2);
        }
    }
}

fn place_args() -> Place {
    let has = |name: &str| std::env::args().any(|arg| arg == name);
    match (has("--excitebike"), has("--figure8")) {
        (true, true) => {
            eprintln!("--excitebike and --figure8 are different places: give one");
            std::process::exit(2);
        }
        (true, false) => Place::Excitebike,
        (false, true) => Place::Figure8,
        (false, false) => Place::Ramps,
    }
}

fn main() {
    let replay = replay_args();
    let place = place_args();
    let mut app = App::new();
    app.add_plugins(DefaultPlugins.set(WindowPlugin {
        primary_window: Some(Window {
            title: "MK8 physics lab - kart viewer".into(),
            ..default()
        }),
        ..default()
    }))
    .insert_resource(Time::<Fixed>::from_hz(1.0 / kd::STEP_SECONDS))
    .insert_resource(match &replay {
        Some(data) => Sim::new_replay(data),
        None => Sim::new(true, place),
    })
    .init_resource::<Keys>()
    .insert_resource(Tilt(Quat::IDENTITY))
    .init_resource::<Lift>()
    .insert_resource(Law(
        kd::DriftLaw::checked_in().expect("checked-in drift model")
    ))
    .insert_resource(Road(figure8::centre_line()))
    .insert_resource(ClearColor(Color::srgb(0.55, 0.72, 0.92)))
    .add_systems(Startup, setup)
    .add_systems(
        Update,
        (
            read_keys,
            place_kart,
            drift_effects,
            update_smoke,
            chase_camera,
            hud,
        )
            .chain(),
    )
    .add_systems(FixedUpdate, (step_sim, spawn_smoke).chain());
    if let Some(data) = replay {
        app.insert_resource(Replay { data, step: 0 })
            .add_systems(Update, place_ghost);
    }
    app.run();
}

fn ground_mesh(ground: &Ground, plane_tiles: usize) -> Mesh {
    let Ground::Mesh {
        vertices,
        triangles,
    } = ground
    else {
        panic!("the viewer's ground is a mesh");
    };
    let mut positions: Vec<[f32; 3]> = Vec::new();
    let mut normals: Vec<[f32; 3]> = Vec::new();
    let mut colors: Vec<[f32; 4]> = Vec::new();
    // The plane's tiles come first (two triangles each) and are drawn as a checker so that speed
    // can be seen; everything after is a ramp.
    for (index, tri) in triangles.iter().enumerate() {
        let p: Vec<Vec3> = tri
            .iter()
            .map(|&i| Vec3::from(vertices[i as usize]))
            .collect();
        let normal = (p[1] - p[0]).cross(p[2] - p[0]).normalize_or_zero();
        let flat = p.iter().all(|v| v.y == 0.0);
        let color = if plane_tiles == 0 {
            // A measured lane: flat road green, slopes orange.
            if normal.y > 0.995 {
                [0.32, 0.58, 0.32, 1.0]
            } else {
                [0.85, 0.55, 0.20, 1.0]
            }
        } else if index < plane_tiles * plane_tiles * 2 {
            let tile = index / 2;
            if (tile / plane_tiles + tile % plane_tiles).is_multiple_of(2) {
                [0.30, 0.55, 0.30, 1.0]
            } else {
                [0.34, 0.60, 0.34, 1.0]
            }
        } else if flat {
            [0.45, 0.45, 0.50, 1.0]
        } else if normal.y.abs() < 0.01 {
            [0.55, 0.30, 0.20, 1.0]
        } else {
            [0.85, 0.55, 0.20, 1.0]
        };
        for v in p {
            positions.push(v.to_array());
            normals.push(normal.to_array());
            colors.push(color);
        }
    }
    Mesh::new(
        PrimitiveTopology::TriangleList,
        RenderAssetUsages::RENDER_WORLD,
    )
    .with_inserted_attribute(Mesh::ATTRIBUTE_POSITION, positions)
    .with_inserted_attribute(Mesh::ATTRIBUTE_NORMAL, normals)
    .with_inserted_attribute(Mesh::ATTRIBUTE_COLOR, colors)
}

/// A kart: a body, a nose block that shows the front, and four wheels.
fn spawn_kart(
    commands: &mut Commands,
    meshes: &mut Assets<Mesh>,
    materials: &mut Assets<StandardMaterial>,
    body: Color,
    nose: Color,
) -> Entity {
    let body_material = materials.add(body);
    let nose_material = materials.add(nose);
    let wheel_material = materials.add(Color::srgb(0.08, 0.08, 0.08));
    let wheel = meshes.add(Cylinder::new(WHEEL_RADIUS, 0.8));
    commands
        .spawn((Transform::default(), Visibility::default()))
        .with_children(|parent| {
            parent.spawn((
                Mesh3d(meshes.add(Cuboid::new(BODY.x, BODY.y, BODY.z))),
                MeshMaterial3d(body_material),
                Transform::from_xyz(0.0, BELLY + BODY.y * 0.5, 0.0),
            ));
            parent.spawn((
                Mesh3d(meshes.add(Cuboid::new(BODY.x * 0.6, BODY.y * 0.8, 1.6))),
                MeshMaterial3d(nose_material),
                Transform::from_xyz(0.0, BELLY + BODY.y * 0.5, -BODY.z * 0.5 + 0.2),
            ));
            for (x, z) in [(1.7, -1.9), (-1.7, -1.9), (1.7, 1.9), (-1.7, 1.9)] {
                parent.spawn((
                    Mesh3d(wheel.clone()),
                    MeshMaterial3d(wheel_material.clone()),
                    Transform::from_xyz(x, WHEEL_RADIUS * 0.5 + 0.1, z)
                        .with_rotation(Quat::from_rotation_z(std::f32::consts::FRAC_PI_2)),
                ));
            }
        })
        .id()
}

fn setup(
    mut commands: Commands,
    sim: Res<Sim>,
    replay: Option<Res<Replay>>,
    mut meshes: ResMut<Assets<Mesh>>,
    mut materials: ResMut<Assets<StandardMaterial>>,
) {
    commands.spawn((
        Mesh3d(meshes.add(ground_mesh(
            &sim.ground,
            if sim.place == Place::Excitebike {
                0
            } else {
                40
            },
        ))),
        MeshMaterial3d(materials.add(StandardMaterial {
            base_color: Color::WHITE,
            perceptual_roughness: 1.0,
            ..default()
        })),
    ));

    if sim.place == Place::Figure8 {
        figure8::spawn(&mut commands, &mut meshes, &mut materials);
    }
    for (x, z) in panels_of(sim.place) {
        commands.spawn((
            Mesh3d(meshes.add(Cuboid::new(x[1] - x[0], 0.1, z[1] - z[0]))),
            MeshMaterial3d(materials.add(StandardMaterial {
                base_color: Color::srgb(1.0, 0.6, 0.05),
                emissive: LinearRgba::rgb(0.9, 0.35, 0.0),
                ..default()
            })),
            // Above the paint of the figure-8 road.
            Transform::from_xyz((x[0] + x[1]) * 0.5, 0.15, (z[0] + z[1]) * 0.5),
        ));
    }

    // Posts along both sides of the line every 100 units, to see speed and distance.
    let post = meshes.add(Cuboid::new(1.0, 8.0, 1.0));
    let post_material = materials.add(Color::srgb(0.9, 0.9, 0.9));
    let (lane_x, base_y, first_z) = (
        sim.start.0[0] as f32,
        sim.start.0[1] as f32,
        sim.start.0[2] as f32,
    );
    let posts = match sim.place {
        Place::Excitebike => 34,
        Place::Figure8 => -3, // none: the road has its own
        Place::Ramps | Place::Plane => 200,
    };
    for i in -2..=posts {
        let z = (first_z + 40.0 - i as f32 * 100.0).round();
        for x in [lane_x - 80.0, lane_x + 80.0] {
            let y = if sim.place == Place::Excitebike {
                // Posts stand on the road at their z, which has no height of its own here.
                base_y
            } else {
                0.0
            };
            commands.spawn((
                Mesh3d(post.clone()),
                MeshMaterial3d(post_material.clone()),
                Transform::from_xyz(x, y + 4.0, z),
            ));
        }
    }

    let kart = spawn_kart(
        &mut commands,
        &mut meshes,
        &mut materials,
        Color::srgb(0.85, 0.12, 0.12),
        Color::srgb(0.95, 0.85, 0.15),
    );
    commands.entity(kart).insert(KartVisual);
    let glow = |c: Color| StandardMaterial {
        base_color: c,
        emissive: c.to_linear() * 4.0,
        unlit: true,
        ..default()
    };
    let spark_materials = SparkMaterials {
        stages: [
            materials.add(glow(Color::srgb(0.2, 0.55, 1.0))),
            materials.add(glow(Color::srgb(1.0, 0.55, 0.1))),
            materials.add(glow(Color::srgb(0.75, 0.25, 1.0))),
        ],
        flame: materials.add(glow(Color::srgb(1.0, 0.8, 0.2))),
    };
    let spark_mesh = meshes.add(Cuboid::new(0.7, 0.7, 0.7));
    commands.entity(kart).with_children(|parent| {
        for x in [1.7, -1.7] {
            parent.spawn((
                Spark,
                Mesh3d(spark_mesh.clone()),
                MeshMaterial3d(spark_materials.stages[0].clone()),
                Transform::from_xyz(x, 0.5, BODY.z * 0.5 + 0.4),
                Visibility::Hidden,
            ));
        }
        parent.spawn((
            Flame,
            Mesh3d(meshes.add(Cuboid::new(1.2, 1.0, 3.0))),
            MeshMaterial3d(spark_materials.flame.clone()),
            Transform::from_xyz(0.0, BELLY + 0.5, BODY.z * 0.5 + 2.0),
            Visibility::Hidden,
        ));
    });
    commands.insert_resource(spark_materials);
    commands.insert_resource(SmokeAssets {
        mesh: meshes.add(Sphere::new(1.0)),
        material: materials.add(StandardMaterial {
            base_color: Color::srgba(0.88, 0.88, 0.88, 0.55),
            unlit: true,
            alpha_mode: AlphaMode::Blend,
            ..default()
        }),
    });
    if replay.is_some() {
        // The recorded run: a blue kart with a white nose.
        let ghost = spawn_kart(
            &mut commands,
            &mut meshes,
            &mut materials,
            Color::srgb(0.15, 0.35, 0.9),
            Color::WHITE,
        );
        commands.entity(ghost).insert(GhostVisual);
    }

    if let Some(data) = replay
        .as_ref()
        .and_then(|r| r.data.contact.map(|c| (c, &r.data)))
    {
        // The wall: a thin slab through the recorded kart position at the contact, 8.2 units behind it along the normal (the
        // contact distance measured against the Stadium mesh in items 38 and 40), 6 high and 80 wide.
        let ((k, n), d) = data;
        let rel = d.ghost.get(k).map_or([0.0, 0.0], |g| g.0);
        let start = Sim::new_replay(d).start.0;
        let (nx, nz) = (n[0] as f32, n[1] as f32);
        let centre = Vec3::new(
            (start[0] + rel[0]) as f32 - nx * 8.2,
            3.0,
            (start[2] + rel[1]) as f32 - nz * 8.2,
        );
        commands.spawn((
            Mesh3d(meshes.add(Cuboid::new(0.4, 6.0, 80.0))),
            MeshMaterial3d(materials.add(StandardMaterial {
                base_color: Color::srgb(0.75, 0.2, 0.2),
                ..default()
            })),
            Transform::from_translation(centre)
                .with_rotation(Quat::from_rotation_y((-nz).atan2(nx))),
        ));
    }

    commands.spawn((
        DirectionalLight {
            illuminance: 14_000.0,
            ..default()
        },
        Transform::from_xyz(0.4, 1.0, 0.3).looking_at(Vec3::ZERO, Vec3::Y),
    ));
    commands.spawn((
        Camera3d::default(),
        Transform::from_xyz(0.0, 12.0, 90.0).looking_at(Vec3::new(0.0, 2.0, 60.0), Vec3::Y),
    ));
    commands.spawn((
        Text::new(""),
        Node {
            position_type: PositionType::Absolute,
            top: px(10),
            left: px(10),
            ..default()
        },
        Hud,
    ));
}

/// The stick from the arrow keys. With both down the last one pressed wins, so a player who adds the other arrow steers
/// against the drift instead of centring the stick. A choice for the keyboard, not a rule of the game.
fn steer(left: bool, right: bool, left_last: bool) -> i8 {
    match (left, right) {
        (true, true) => {
            if left_last {
                1
            } else {
                -1
            }
        }
        _ => i8::from(left) - i8::from(right),
    }
}

fn read_keys(
    input: Res<ButtonInput<KeyCode>>,
    mut keys: ResMut<Keys>,
    mut sim: ResMut<Sim>,
    mut tilt: ResMut<Tilt>,
    mut replay: Option<ResMut<Replay>>,
) {
    keys.throttle = input.pressed(KeyCode::KeyA);
    keys.brake = input.pressed(KeyCode::KeyS);
    if input.just_pressed(KeyCode::ArrowLeft) {
        keys.left_last = true;
    } else if input.just_pressed(KeyCode::ArrowRight) {
        keys.left_last = false;
    }
    keys.steer = steer(
        input.pressed(KeyCode::ArrowLeft),
        input.pressed(KeyCode::ArrowRight),
        keys.left_last,
    );
    keys.item |= input.just_pressed(KeyCode::KeyE);
    keys.drift = input.pressed(KeyCode::KeyH);
    keys.half = input.pressed(KeyCode::KeyD);
    if input.just_pressed(KeyCode::KeyG) {
        sim.gravity_on = !sim.gravity_on;
        let gravity = sim.gravity_on.then(RapierKart::measured_gravity);
        sim.kart.set_gravity(gravity);
    }
    if input.just_pressed(KeyCode::KeyR) {
        if let Some(replay) = replay.as_mut() {
            replay.step = 0;
            sim.restart_replay(&replay.data);
            return;
        }
        sim.reset();
        tilt.0 = Quat::IDENTITY;
        keys.item = false;
    }
}

fn step_sim(mut sim: ResMut<Sim>, mut keys: ResMut<Keys>, replay: Option<ResMut<Replay>>) {
    if let Some(mut replay) = replay {
        // Replay: the recorded inputs drive the model; at the end the model holds its last input.
        if let Some(input) = replay.data.inputs.get(replay.step).copied() {
            // `--wall-law`: the contact of the scenario goes through the wall law; without it the model drives through the wall.
            if let Some((k, normal)) = replay.data.contact
                && k == replay.step
                && std::env::args().any(|a| a == "--wall-law")
            {
                sim.kart.set_wall_contact(
                    kd::WallLaw::checked_in().expect("checked-in wall law"),
                    normal,
                );
            }
            sim.kart.step(input);
            replay.step += 1;
        }
        return;
    }
    let input = kd::Input {
        throttle: keys.throttle,
        brake: keys.brake,
        steer: keys.steer,
        surface: kd::Surface::Road,
        item: std::mem::take(&mut keys.item),
        airborne: false,
        path_hold: false,
        air_drag: None,
        drift: keys.drift,
        half_stick: keys.half,
    };
    sim.kart.step(input);
}

/// The recorded run, drawn at its recorded position and heading for the current replay step.
fn place_ghost(
    sim: Res<Sim>,
    replay: Res<Replay>,
    mut ghost: Query<&mut Transform, With<GhostVisual>>,
) {
    let Ok(mut transform) = ghost.single_mut() else {
        return;
    };
    let i = replay.step.min(replay.data.ghost.len()).saturating_sub(1);
    let Some((rel, heading)) = replay.data.ghost.get(i) else {
        return;
    };
    let seed = sim.start.0;
    transform.translation = Vec3::new(
        (seed[0] + rel[0]) as f32,
        sim.kart.body_position()[1] as f32,
        (seed[2] + rel[1]) as f32,
    );
    transform.rotation = yaw(*heading);
}

fn yaw(heading_deg: f64) -> Quat {
    // The model's forward is (sin h, cos h) in (x, z); the mesh's forward is -z.
    Quat::from_rotation_y((heading_deg - 180.0).to_radians() as f32)
}

fn place_kart(
    sim: Res<Sim>,
    mut tilt: ResMut<Tilt>,
    mut lift: ResMut<Lift>,
    mut kart: Query<&mut Transform, With<KartVisual>>,
) {
    let Ok(mut transform) = kart.single_mut() else {
        return;
    };
    if !sim.kart.is_airborne()
        && let Some(n) = sim.kart.ground_normal()
    {
        tilt.0 = Quat::from_rotation_arc(Vec3::Y, Vec3::new(n[0] as f32, n[1] as f32, n[2] as f32));
    }
    let p = sim.kart.body_position();
    // The hop lifts the drawn kart only; the physics body stays on the road.
    lift.0 = match sim.kart.state().drift {
        Some(d) if d.phase == kd::drift::Phase::Hop => hop_height(d.k) as f32,
        _ => 0.0,
    };
    transform.translation = Vec3::new(p[0] as f32, p[1] as f32 + lift.0, p[2] as f32);
    transform.rotation = tilt.0 * yaw(sim.kart.state().heading_deg);
}

/// One puff per rear wheel per update while the steady drift runs (the hop and the release make none).
fn spawn_smoke(
    mut commands: Commands,
    sim: Res<Sim>,
    assets: Res<SmokeAssets>,
    kart: Query<&Transform, With<KartVisual>>,
) {
    let drifting = sim
        .kart
        .state()
        .drift
        .is_some_and(|d| d.phase == kd::drift::Phase::Active);
    let (true, Ok(kart)) = (drifting, kart.single()) else {
        return;
    };
    for x in [1.7, -1.7] {
        let at = kart.transform_point(Vec3::new(x, 0.5, BODY.z * 0.5 + 0.3));
        commands.spawn((
            Smoke { age: 0.0 },
            Mesh3d(assets.mesh.clone()),
            MeshMaterial3d(assets.material.clone()),
            Transform::from_translation(at).with_scale(Vec3::splat(0.01)),
        ));
    }
}

/// Puffs rise, swell for the first third of their life, then shrink to nothing.
fn update_smoke(
    mut commands: Commands,
    time: Res<Time>,
    mut puffs: Query<(Entity, &mut Smoke, &mut Transform)>,
) {
    let dt = time.delta_secs();
    for (entity, mut puff, mut transform) in &mut puffs {
        puff.age += dt;
        let t = puff.age / SMOKE_LIFE;
        if t >= 1.0 {
            commands.entity(entity).despawn();
            continue;
        }
        let size = if t < 0.33 { t / 0.33 } else { (1.0 - t) / 0.67 };
        transform.scale = Vec3::splat(SMOKE_SIZE * size.max(0.01));
        transform.translation.y += SMOKE_RISE * dt;
    }
}

/// The boost stage reached by the charge, if any.
fn charge_stage(law: &kd::DriftLaw, d: &kd::DriftState) -> Option<usize> {
    law.stage(d.charge)
}

type SparkParts = (
    &'static mut Visibility,
    &'static mut MeshMaterial3d<StandardMaterial>,
);

/// Sparks at the rear wheels while a drift holds a charged stage, a flame while a release boost runs.
fn drift_effects(
    sim: Res<Sim>,
    law: Res<Law>,
    materials: Res<SparkMaterials>,
    mut sparks: Query<SparkParts, (With<Spark>, Without<Flame>)>,
    mut flame: Query<&mut Visibility, (With<Flame>, Without<Spark>)>,
) {
    let drift = sim.kart.state().drift;
    let stage = drift
        .filter(|d| d.phase == kd::drift::Phase::Active)
        .and_then(|d| charge_stage(&law.0, &d));
    for (mut visibility, mut material) in &mut sparks {
        *visibility = if stage.is_some() {
            Visibility::Inherited
        } else {
            Visibility::Hidden
        };
        if let Some(s) = stage {
            material.0 = materials.stages[s].clone();
        }
    }
    let boosting = drift.is_some_and(|d| d.boost.is_some()) || sim.kart.state().boosting();
    for mut visibility in &mut flame {
        *visibility = if boosting {
            Visibility::Inherited
        } else {
            Visibility::Hidden
        };
    }
}

/// The camera keeps a fixed distance behind the kart. Only the direction it looks along and its
/// height above the kart are smoothed: smoothing the position would let the kart outrun the
/// camera by speed / rate (about 60 units at top speed), which looks much faster than it is.
/// The horizontal direction the chase camera looks along: the chassis heading, turned toward the travel in a drift.
fn camera_forward(state: &kd::State) -> Vec3 {
    let h = state.heading_deg.to_radians();
    let forward = Vec3::new(h.sin() as f32, 0.0, h.cos() as f32);
    if state.drift.is_none() {
        return forward;
    }
    let travel =
        Vec3::new(state.movement[0] as f32, 0.0, state.movement[2] as f32).normalize_or(forward);
    forward
        .lerp(travel, CAMERA_DRIFT_TRAVEL_BLEND)
        .normalize_or(forward)
}

fn chase_camera(
    time: Res<Time>,
    sim: Res<Sim>,
    lift: Res<Lift>,
    kart: Query<&Transform, (With<KartVisual>, Without<Camera3d>)>,
    mut camera: Query<&mut Transform, With<Camera3d>>,
    mut smoothed: Local<Option<(Vec3, f32)>>,
) {
    let (Ok(kart), Ok(mut camera)) = (kart.single(), camera.single_mut()) else {
        return;
    };
    let forward = camera_forward(sim.kart.state());
    let (mut dir, mut height) = smoothed.unwrap_or((forward, CAMERA_HEIGHT));
    let blend = 1.0 - (-6.0 * time.delta_secs()).exp();
    dir = dir.lerp(forward, blend).normalize_or(forward);
    height += (CAMERA_HEIGHT - height) * blend;
    *smoothed = Some((dir, height));
    // The camera ignores the hop's lift, so a drift hop reads as the kart jumping, not the view.
    let base = kart.translation - Vec3::Y * lift.0;
    camera.translation = base - dir * CAMERA_DISTANCE + Vec3::Y * height;
    camera.look_at(base + Vec3::Y * 2.0 + dir * 8.0, Vec3::Y);
}

/// The centre line of the figure-8 road, for the HUD.
#[derive(Resource)]
struct Road(Vec<Vec2>);

fn hud(
    sim: Res<Sim>,
    law: Res<Law>,
    road: Res<Road>,
    replay: Option<Res<Replay>>,
    mut text: Query<&mut Text, With<Hud>>,
) {
    let Ok(mut text) = text.single_mut() else {
        return;
    };
    let state = sim.kart.state();
    let p = sim.kart.body_position();
    if let Some(replay) = replay {
        // Model (red) against the recording (blue): the error a player would see between the two karts.
        let i = replay.step.min(replay.data.ghost.len()).saturating_sub(1);
        let (rel, heading) = replay.data.ghost.get(i).copied().unwrap_or(([0.0; 2], 0.0));
        let seed = sim.start.0;
        let dx = p[0] - (seed[0] + rel[0]);
        let dz = p[2] - (seed[2] + rel[1]);
        let dh = (state.heading_deg - heading + 180.0).rem_euclid(360.0) - 180.0;
        let phase = drift_line(&law.0, state);
        text.0 = format!(
            "REPLAY {}  update {}/{}   R restarts\n\
             model (red) speed {:+.3}  heading {:.1}   {}\n\
             model minus recording (blue): position {:.1} units ({:+.1}, {:+.1})   heading {:+.1} deg\n\
             The model is driven by the recorded key inputs from the recorded seed state.",
            replay.data.id,
            replay.step,
            replay.data.inputs.len(),
            state.speed,
            state.heading_deg.rem_euclid(360.0),
            phase,
            dx.hypot(dz),
            dx,
            dz,
            dh,
        );
        return;
    }
    let gravity = match sim.kart.gravity() {
        Some(g) => format!(
            "ON, {:.1} units/s^2 (Excitebike fit; held on fresh flights)",
            g[1]
        ),
        None => "OFF".to_string(),
    };
    let drift = drift_line(&law.0, state);
    let road = if sim.place == Place::Figure8 {
        let off = figure8::offset(&road.0, Vec2::new(p[0] as f32, p[2] as f32));
        let side = if off > figure8::HALF_WIDTH {
            "BESIDE"
        } else {
            "on"
        };
        format!(
            "figure-8 (not a measured course): {side} the road, {off:.0} units from its centre line\n"
        )
    } else {
        String::new()
    };
    text.0 = format!(
        "{road}speed {:+.3} /update   heading {:.1} deg   grade {:.1} deg\n\
         x {:.0}  y {:.1}  z {:.0}   {}   boost {}\n\
         drift {}\n\
         gravity {}\n\
         A throttle  S brake  Left/Right steer  E mushroom  G gravity  R reset\n\
         H hop and drift (hold H, press a stick direction within 0.25 s of the press to drift; D = half stick; release H for the mini-turbo)\n\
         Ground laws are measured; gravity and the air law are fitted to Excitebike Arena flights (Mario, one lane); the take-off rule is a choice.",
        state.speed,
        state.heading_deg.rem_euclid(360.0),
        sim.kart.grade_degrees().unwrap_or(0.0),
        p[0],
        p[1],
        p[2],
        if sim.kart.is_airborne() {
            "AIRBORNE"
        } else {
            "on road"
        },
        if state.boosting() { "ON" } else { "off" },
        drift,
        gravity,
    );
}

/// One line for the HUD: phase, direction, slip, charge against the stage thresholds, boost.
fn drift_line(law: &kd::DriftLaw, state: &kd::State) -> String {
    use kd::drift::Phase;
    let Some(d) = state.drift else {
        return "none".to_string();
    };
    // in a hop the stick sum so far is what a landing now would take
    let side = match if d.phase == Phase::Hop {
        d.stick_sum
    } else {
        d.dir
    } {
        x if x > 0.0 => "left",
        x if x < 0.0 => "right",
        _ => "no direction yet",
    };
    let slip = wrap_deg(state.heading_deg - d.path_deg).abs();
    let stage = match law.stage(d.charge) {
        Some(s) => format!("stage {}", s + 1),
        None => "no stage".to_string(),
    };
    match d.phase {
        Phase::Hop => format!("HOP {side}, update {}", d.k),
        Phase::Active => format!(
            "DRIFT {side}, slip {slip:.0} deg, charge {:.0} ({stage})",
            d.charge
        ),
        Phase::Automatic => format!(
            "AUTOMATIC DRIFT {side}, slip {slip:.0} deg, charge {:.0} ({stage})",
            d.charge
        ),
        Phase::Released | Phase::Fading => match d.boost {
            Some((s, left)) => format!("RELEASED, stage {} boost, {left} updates left", s + 1),
            None => "RELEASED, no boost".to_string(),
        },
    }
}

fn wrap_deg(deg: f64) -> f64 {
    (deg + 180.0).rem_euclid(360.0) - 180.0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hop_height_matches_the_measured_apex_and_duration() {
        let apex = (0..20).map(hop_height).fold(0.0, f64::max);
        assert!((apex - 3.5).abs() < 0.2, "apex {apex}");
        assert_eq!(hop_height(0), 0.0);
        assert!(hop_height(12) > 0.0);
        assert_eq!(
            hop_height(15),
            0.0,
            "on the road again after 13 to 14 updates"
        );
    }

    /// The viewer's own path: keys -> `RapierKart` -> drift state, with the sparks' stage and a boost at the release.
    #[test]
    fn a_held_drift_reaches_a_stage_and_releases_a_boost() {
        let law = kd::DriftLaw::checked_in().unwrap();
        let sim = Sim::new(true, Place::Ramps);
        let mut kart = sim.kart;
        let input = |steer, drift| kd::Input {
            throttle: true,
            steer,
            drift,
            ..kd::Input::default()
        };
        for _ in 0..300 {
            kart.step(input(0, false));
        }
        let mut lifted = false;
        for k in 0..130 {
            kart.step(input(if k >= 3 { 1 } else { 0 }, true));
            if let Some(d) = kart.state().drift {
                lifted |= d.phase == kd::drift::Phase::Hop && hop_height(d.k) > 1.0;
            }
        }
        let d = kart.state().drift.expect("drifting");
        assert!(lifted && d.phase == kd::drift::Phase::Active);
        assert!(law.stage(d.charge).is_some(), "charge {}", d.charge);
        assert!(drift_line(&law, kart.state()).starts_with("DRIFT left"));
        // The camera sits between the chassis heading and the direction of travel, closer to the travel.
        let s = kart.state();
        let h = s.heading_deg.to_radians();
        let chassis = Vec3::new(h.sin() as f32, 0.0, h.cos() as f32);
        let travel = Vec3::new(s.movement[0] as f32, 0.0, s.movement[2] as f32).normalize();
        let camera = camera_forward(s);
        assert!(camera.angle_between(travel) < camera.angle_between(chassis));
        assert!(camera.angle_between(chassis) > 0.4);
        kart.step(input(0, false));
        assert!(kart.state().drift.is_some_and(|d| d.boost.is_some()));
    }

    /// The viewer's panel: straight from the start misses it, a kart over it is boosted.
    #[test]
    fn the_panel_of_the_ramps_place_boosts_a_kart_that_drives_over_it() {
        let throttle = kd::Input {
            throttle: true,
            ..kd::Input::default()
        };
        let drive = |x: f64| {
            let mut sim = Sim::new(true, Place::Ramps);
            sim.start = ([x, 0.0, 60.0], 180.0);
            sim.reset();
            (0..120).any(|_| {
                sim.kart.step(throttle);
                sim.kart.state().boosting()
            })
        };
        assert!(!drive(TEST_START.0[0]));
        assert!(drive(27.0));
    }

    #[test]
    fn the_last_arrow_pressed_wins_while_both_are_down() {
        assert_eq!(steer(true, true, true), 1);
        assert_eq!(steer(true, true, false), -1);
        assert_eq!(steer(true, false, false), 1);
        assert_eq!(steer(false, true, true), -1);
        assert_eq!(steer(false, false, true), 0);
    }
}
