import * as THREE from "three";

/**
 * Creates a deterministic player for one embedded glTF animation clip.
 * The caller seeks with absolute composition time; it never advances by delta.
 */
export function createDeterministicAnimationPlayer(root, animations, configuration) {
  if (!root || !Array.isArray(animations)) {
    throw new TypeError("Embedded animation playback requires a root and an animation list.");
  }

  const clipName = typeof configuration === "string"
    ? configuration
    : configuration?.name;
  const loop = typeof configuration === "string"
    ? true
    : configuration?.loop ?? true;
  if (
    typeof clipName !== "string" ||
    !clipName.trim() ||
    typeof loop !== "boolean"
  ) {
    throw new TypeError("Embedded animation configuration must include a clip name and optional loop flag.");
  }

  const matches = animations.filter(clip => clip?.name === clipName);
  if (matches.length !== 1) {
    throw new Error(
      matches.length === 0
        ? "The Character Library requested missing GLB animation clip: " + clipName
        : "The GLB contains an ambiguous duplicate animation clip name: " + clipName
    );
  }

  const clip = matches[0];
  if (!Number.isFinite(clip.duration) || clip.duration <= 0) {
    throw new Error("The GLB animation clip has an invalid duration: " + clipName);
  }

  const mixer = new THREE.AnimationMixer(root);
  const action = mixer.clipAction(clip);
  action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, loop ? Infinity : 1);
  action.clampWhenFinished = !loop;
  action.play();

  return Object.freeze({
    clipName,
    duration: clip.duration,
    loop,
    seek(timeSeconds, phaseOffset = 0) {
      const time = Number(timeSeconds);
      const phase = Number(phaseOffset);
      if (!Number.isFinite(time) || time < 0 || !Number.isFinite(phase) || phase < 0) {
        throw new TypeError("Embedded animation seek requires finite non-negative time and phase.");
      }
      mixer.setTime(time + phase);
    }
  });
}
