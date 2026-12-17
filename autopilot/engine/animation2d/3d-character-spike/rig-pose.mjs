// Absolute-time, project-authored neutral acting for the 3D technical rig fixture.
// Quaternius' authored T-pose is converted into a relaxed standing pose at the
// shoulder joints; the second instance demonstrates a distinct explaining pose.
const TAU = Math.PI * 2;

export function sampleSupportingPose(timeSeconds, phaseOffset = 0, gesture = "listening") {
  const time = Number(timeSeconds);
  const phase = Number(phaseOffset);
  if (!Number.isFinite(time) || time < 0 || !Number.isFinite(phase)) {
    throw new TypeError("Supporting-character pose requires finite non-negative time and finite phase.");
  }
  if (!["listening", "explaining"].includes(gesture)) {
    throw new TypeError("Supporting-character gesture must be listening or explaining.");
  }

  const local = time + phase;
  const breath = Math.sin((local / 3.4) * TAU);
  const breathFollow = Math.sin((local / 3.4) * TAU - 0.42);
  const explainPulse = Math.max(0, Math.sin((local / 4.8) * TAU + 0.35));
  const headTurn = Math.sin((local / 4.1) * TAU + 0.7);
  const explaining = gesture === "explaining";

  return {
    spine_02: [
      0.012 + 0.014 * breath,
      0.004 * breathFollow,
      0.002 * Math.sin((local / 5.8) * TAU)
    ],
    Head: [
      0.006 * breathFollow,
      (explaining ? 0.024 : 0.038) * headTurn,
      0.012 * Math.sin((local / 3.1) * TAU)
    ],
    // In this rig, the left and right upper-arm local Z axes are mirrored.
    // These opposing signs lower both arms from the source T-pose.
    // Keep the outer arm lowered on both actors. The explaining actor
    // raises the opposite (inward-facing) arm so the gesture stays on-screen.
    upperarm_l: [
      0.008 * breath,
      0.004 * headTurn,
      -0.96 + 0.025 * explainPulse
    ],
    lowerarm_l: [
      0.004 * explainPulse,
      0,
      -0.18 - 0.018 * breath
    ],
    upperarm_r: [
      0,
      -0.004 * headTurn,
      explaining ? 0.36 + 0.045 * explainPulse : 0.96 - 0.025 * explainPulse
    ],
    lowerarm_r: [
      0.003 * breath,
      0,
      explaining ? 0.32 + 0.025 * explainPulse : 0.18 + 0.018 * breath
    ]
  };
}
