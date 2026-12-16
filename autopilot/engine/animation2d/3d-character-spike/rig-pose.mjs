// Absolute-time, project-authored neutral acting for the 3D technical rig fixture.
const TAU = Math.PI * 2;

export function sampleSupportingPose(timeSeconds, phaseOffset = 0) {
  const time = Number(timeSeconds);
  const phase = Number(phaseOffset);
  if (!Number.isFinite(time) || time < 0 || !Number.isFinite(phase)) {
    throw new TypeError("Supporting-character pose requires finite non-negative time and finite phase.");
  }

  const local = time + phase;
  const breath = Math.sin((local / 3.4) * TAU);
  const breathFollow = Math.sin((local / 3.4) * TAU - 0.42);
  const explain = Math.max(0, Math.sin((local / 4.8) * TAU + 0.35));
  const headTurn = Math.sin((local / 4.1) * TAU + 0.7);

  return {
    spine_02: [
      0.012 + 0.014 * breath,
      0.004 * breathFollow,
      0.002 * Math.sin((local / 5.8) * TAU)
    ],
    Head: [
      0.006 * breathFollow,
      0.038 * headTurn,
      0.012 * Math.sin((local / 3.1) * TAU)
    ],
    upperarm_l: [
      0.006 * explain,
      0.004 * headTurn,
      0.018 + 0.042 * explain
    ],
    lowerarm_l: [
      0.004 * explain,
      0,
      -0.018 - 0.028 * explain
    ],
    upperarm_r: [
      0,
      -0.004 * headTurn,
      -0.018 - 0.012 * explain
    ],
    lowerarm_r: [
      0.003 * breath,
      0,
      0.014 + 0.01 * explain
    ]
  };
}
