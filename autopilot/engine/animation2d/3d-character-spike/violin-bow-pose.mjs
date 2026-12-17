const TAU = Math.PI * 2;
const BOW_STROKE_SECONDS = 1.18;

// Review-only first-pass stroke. The violin-supporting arm stays at rest;
// the bow arm makes a small deterministic sweep around its authored pose.
export function sampleViolinBowingPose(timeSeconds, phaseOffset = 0) {
  const time = Number(timeSeconds);
  const phase = Number(phaseOffset);
  if (!Number.isFinite(time) || time < 0 || !Number.isFinite(phase)) {
    throw new TypeError("Violin bow pose requires finite non-negative time and finite phase.");
  }
  const cycle = (time + phase) * TAU / BOW_STROKE_SECONDS;
  const stroke = Math.sin(cycle);
  const returnEase = Math.sin(cycle + Math.PI / 2);
  return {
    bow_upper_arm: [0, 0.075 * stroke, 0.018 * stroke],
    bow_lower_arm: [0.012 * stroke, 0, -0.065 * stroke],
    bow_hand: [0, 0, 0.018 * stroke],
    support_upper_arm: [0, 0, 0],
    support_lower_arm: [0, 0, 0],
    support_hand: [0, 0, 0],
    chest: [0.003 * returnEase, 0, 0]
  };
}
