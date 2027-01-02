//! Boost panels: the parameters of `models/mk8dx-4.0.0-boost-panel.v1.json` and the test of whether a kart is on one.
//!
//! The panels themselves belong to the world, which supplies them as triangles seen from above. The game does not test
//! the point under the kart's position: a small rectangle about it agrees better with the ground code the game records
//! (the exact points it tests are not identified).

use serde::Deserialize;

/// The parameters of the panel law.
#[derive(Debug, Clone, Deserialize)]
pub struct PanelLaw {
    pub accel_extra: f64,
    pub cap_scale: f64,
    /// Boosted updates from an update on a panel, that one included.
    pub duration_updates: u32,
    /// The rectangle about the kart that meets a panel: this far ahead and behind along the heading,
    pub footprint_half_length: f64,
    /// and this far to each side.
    pub footprint_half_width: f64,
}

impl PanelLaw {
    pub fn checked_in() -> Result<Self, String> {
        let doc: serde_json::Value =
            serde_json::from_str(super::BOOST_PANEL).map_err(|err| err.to_string())?;
        super::parse(&doc["parameters"], "boost panel")
    }
}

/// The boost panels of a place: triangles as (x, z) corners.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct BoostPanels {
    pub triangles: Vec<[[f64; 2]; 3]>,
}

impl BoostPanels {
    /// A rectangle with sides along x and z.
    pub fn rectangle(x: [f64; 2], z: [f64; 2]) -> Self {
        let corner = |i: usize, j: usize| [x[i], z[j]];
        Self {
            triangles: vec![
                [corner(0, 0), corner(1, 0), corner(1, 1)],
                [corner(0, 0), corner(1, 1), corner(0, 1)],
            ],
        }
    }

    /// Whether the kart at `position` (x, y, z) with this heading is on a panel: the ends, sides and middle of its
    /// footprint are tested.
    pub fn touched(&self, law: &PanelLaw, position: [f64; 3], heading_deg: f64) -> bool {
        let (sin, cos) = heading_deg.to_radians().sin_cos();
        let (length, width) = (law.footprint_half_length, law.footprint_half_width);
        [-length, 0.0, length].into_iter().any(|ahead| {
            [-width, 0.0, width].into_iter().any(|across| {
                self.contains([
                    position[0] + ahead * sin - across * cos,
                    position[2] + ahead * cos + across * sin,
                ])
            })
        })
    }

    fn contains(&self, p: [f64; 2]) -> bool {
        let side = |a: [f64; 2], b: [f64; 2]| {
            (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        };
        self.triangles.iter().any(|t| {
            let s = [side(t[0], t[1]), side(t[1], t[2]), side(t[2], t[0])];
            s.iter().all(|v| *v >= -1e-6) || s.iter().all(|v| *v <= 1e-6)
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_footprint_reaches_past_the_position_along_and_across_the_heading() {
        let law = PanelLaw::checked_in().unwrap();
        let panel = BoostPanels::rectangle([-10.0, 10.0], [-40.0, -20.0]);
        let at = |x: f64, z: f64, heading: f64| panel.touched(&law, [x, 0.0, z], heading);
        // Along -z (heading 180): the front of the footprint meets the panel 2 units early.
        assert!(at(0.0, -18.0, 180.0));
        assert!(!at(0.0, -17.9, 180.0));
        // Beside it: 2 units of width.
        assert!(at(12.0, -30.0, 180.0));
        assert!(!at(12.1, -30.0, 180.0));
        // Turned by 90 degrees, the length is along x.
        assert!(at(-12.0, -30.0, 90.0));
        assert!(!at(-12.1, -30.0, 90.0));
        assert!(!BoostPanels::default().touched(&law, [0.0; 3], 0.0));
    }
}
