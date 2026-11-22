//! Shared v1 telemetry and experiment data types.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const VERSION: u32 = 1;
pub const MAX_SUBSCRIPTION_FRAMES: u32 = 10_000;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Sample {
    pub frame: u64,
    pub time_ns: u64,
    pub values: BTreeMap<String, Option<f64>>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Experiment {
    pub version: u32,
    pub name: String,
    pub profile: String,
    pub frames: u32,
    pub channels: Vec<String>,
}

impl Experiment {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.version != VERSION {
            return Err("unsupported experiment version");
        }
        if self.name.is_empty() || self.profile.is_empty() {
            return Err("name and profile must be nonempty");
        }
        if !(1..=MAX_SUBSCRIPTION_FRAMES).contains(&self.frames) {
            return Err("frames is outside the supported range");
        }
        let unique_channels: BTreeSet<_> = self.channels.iter().collect();
        if self.channels.is_empty()
            || self.channels.iter().any(String::is_empty)
            || unique_channels.len() != self.channels.len()
        {
            return Err("channels must be nonempty and unique");
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn distinguishes_zero_null_and_absent_channels() {
        let sample: Sample = serde_json::from_str(
            r#"{"frame":0,"time_ns":0,"values":{"observed":0,"unavailable":null}}"#,
        )
        .unwrap();
        assert_eq!(sample.values.get("observed"), Some(&Some(0.0)));
        assert_eq!(sample.values.get("unavailable"), Some(&None));
        assert_eq!(sample.values.get("absent"), None);
    }
}
