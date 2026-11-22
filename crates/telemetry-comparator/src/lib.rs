//! Align telemetry by frame and compare paired observations.

use std::collections::BTreeMap;
use telemetry_schema::Sample;

#[derive(Debug, Default, PartialEq)]
pub struct Comparison {
    pub paired: usize,
    pub missing_reference: usize,
    pub missing_candidate: usize,
    pub mean_absolute_error: Option<f64>,
}

/// Compares frames present in either input. A frame absent from both inputs is
/// outside this comparison and must be accounted for by stream gap tracking.
pub fn compare_channel(
    reference: &[Sample],
    candidate: &[Sample],
    channel: &str,
) -> Result<Comparison, &'static str> {
    let mut frames = BTreeMap::<u64, [Option<f64>; 2]>::new();
    for (index, samples) in [reference, candidate].into_iter().enumerate() {
        if samples
            .windows(2)
            .any(|pair| pair[0].frame >= pair[1].frame)
        {
            return Err("frames must be strictly increasing");
        }
        for sample in samples {
            let value = sample.values.get(channel).copied().flatten();
            if value.is_some_and(|value| !value.is_finite()) {
                return Err("telemetry values must be finite");
            }
            frames.entry(sample.frame).or_default()[index] = value;
        }
    }

    let mut result = Comparison::default();
    let mut mean = 0.0;
    for [left, right] in frames.into_values() {
        result.missing_reference += usize::from(left.is_none());
        result.missing_candidate += usize::from(right.is_none());
        if let (Some(left), Some(right)) = (left, right) {
            let error = (left - right).abs();
            if !error.is_finite() {
                return Err("absolute error is outside the finite range");
            }
            result.paired += 1;
            mean += (error - mean) / result.paired as f64;
        }
    }
    result.mean_absolute_error = (result.paired > 0).then_some(mean);
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(frame: u64, value: Option<f64>) -> Sample {
        Sample {
            frame,
            time_ns: frame,
            values: BTreeMap::from([("test".into(), value)]),
        }
    }

    #[test]
    fn aligns_by_frame_and_preserves_missing_values() {
        let reference = [sample(0, Some(0.0)), sample(1, None), sample(2, Some(4.0))];
        let candidate = [sample(0, Some(2.0)), sample(1, Some(8.0)), sample(3, None)];
        assert_eq!(
            compare_channel(&reference, &candidate, "test"),
            Ok(Comparison {
                paired: 1,
                missing_reference: 2,
                missing_candidate: 2,
                mean_absolute_error: Some(2.0),
            })
        );
        assert_eq!(
            compare_channel(&reference, &candidate, "absent")
                .unwrap()
                .mean_absolute_error,
            None
        );
    }
}
