import { normalizeViolinPerformanceTimeline, sampleBeatSynchronizedBow, sampleViolinFingering } from "../../src/violin-fingering.mjs";
/**
 * Review-only violin-playing pose and prop attachments for Ara Mixamo-style
 * supporting characters. This is deliberately separate from production
 * Stagecraft and does not change the Character Library's approval workflow.
 */

const POSE = Object.freeze({
  leftElbow: [0.34, 1.28, 0.11],
  leftWrist: [0.32, 1.40, 0.28],
  rightElbow: [-0.33, 1.28, 0.13],
  rightWrist: [-0.24, 1.39, 0.32],
  bowStrokeAmplitude: 0.12,
  bowStrokeHz: 0.75
});

function requiredBone(model, name) {
  const bone = model.getObjectByName(name);
  if (!bone || bone.isBone !== true) {
    throw new Error("Ara violinist preview is missing rig bone: " + name);
  }
  return bone;
}

function aimSegment(THREE, model, boneName, childName, targetPosition) {
  const bone = requiredBone(model, boneName);
  const child = requiredBone(model, childName);
  const target = new THREE.Vector3(...targetPosition);
  model.updateMatrixWorld(true);

  const start = new THREE.Vector3();
  const end = new THREE.Vector3();
  bone.getWorldPosition(start);
  child.getWorldPosition(end);
  const currentDirection = end.sub(start).normalize();
  const desiredDirection = target.sub(start).normalize();
  const worldDelta = new THREE.Quaternion().setFromUnitVectors(
    currentDirection,
    desiredDirection
  );
  const worldRotation = new THREE.Quaternion();
  bone.getWorldQuaternion(worldRotation);
  worldRotation.premultiply(worldDelta);

  const parentRotation = new THREE.Quaternion();
  bone.parent.getWorldQuaternion(parentRotation);
  bone.quaternion.copy(parentRotation.invert().multiply(worldRotation));
  model.updateMatrixWorld(true);
}

const fingerRestByModel = new WeakMap();
const FINGER_BONES = ["Index", "Middle", "Ring", "Pinky"];
const DIGIT_FOR_FINGER = {
  finger_index: "Index",
  finger_middle: "Middle",
  finger_ring: "Ring",
  finger_little: "Pinky"
};

function getFingerRest(model) {
  let rest = fingerRestByModel.get(model);
  if (rest) return rest;
  rest = new Map();
  for (const side of ["Left", "Right"]) {
    for (const finger of [...FINGER_BONES, "Thumb"]) {
      for (let segment = 1; segment <= 4; segment += 1) {
        const bone = model.getObjectByName(side + "Hand" + finger + segment);
        if (bone?.isBone) rest.set(bone.name, bone.quaternion.clone());
      }
    }
  }
  fingerRestByModel.set(model, rest);
  return rest;
}

function setLocalFingerCurl(THREE, model, rest, side, finger, angles, axis = "x") {
  for (let segment = 1; segment <= 4; segment += 1) {
    const name = side + "Hand" + finger + segment;
    const bone = model.getObjectByName(name);
    const base = rest.get(name);
    if (!bone?.isBone || !base) continue;
    const offset = new THREE.Quaternion().setFromAxisAngle(
      axis === "z" ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(1, 0, 0),
      Number(angles[segment - 1] || 0)
    );
    bone.quaternion.copy(base).multiply(offset);
  }
}

function applyFingerContacts(THREE, model, assignment) {
  const rest = getFingerRest(model);
  const leftFinger = assignment?.status === "first_position"
    ? DIGIT_FOR_FINGER[assignment.finger] : null;
  const pressure = leftFinger ? Math.max(0, Math.min(1, Number(assignment.pressure) || 0)) : 0;
  for (const finger of FINGER_BONES) {
    const selected = finger === leftFinger;
    const base = selected ? [0.12, 0.15, 0.11, 0.035] : [0.08, 0.10, 0.075, 0.025];
    const press = selected ? [0.48, 0.62, 0.48, 0.18] : [0, 0, 0, 0];
    setLocalFingerCurl(THREE, model, rest, "Left", finger,
      base.map((value, index) => value + press[index] * pressure));
    setLocalFingerCurl(THREE, model, rest, "Right", finger,
      [-0.94, -0.78, -0.58, -0.30]);
  }
  setLocalFingerCurl(THREE, model, rest, "Left", "Thumb", [0, 0, 0, 0.32], "z");
  setLocalFingerCurl(THREE, model, rest, "Right", "Thumb", [0, 0, 0, 0.42], "z");
}

/** Deterministic bow stroke, using measured beat times when available. */
export function sampleBowStroke(timeSeconds, phase = 0, timeline = null) {
  return sampleBeatSynchronizedBow(timeSeconds, timeline, {
    amplitude: POSE.bowStrokeAmplitude,
    fallbackHz: POSE.bowStrokeHz,
    phase
  }).offset;
}

/** Apply a frame-seekable playing pose after the embedded idle clip is sampled. */
export function applyViolinistPlayingPose(THREE, model, timeSeconds, phase = 0, timeline = null) {
  const strokeState = sampleBeatSynchronizedBow(timeSeconds, timeline, {
    amplitude: POSE.bowStrokeAmplitude,
    fallbackHz: POSE.bowStrokeHz,
    phase
  });
  const assignment = sampleViolinFingering(timeSeconds, timeline);
  const stringOffsets = { G: -0.012, D: -0.004, A: 0.004, E: 0.012 };
  const fingerboardOffset = assignment?.status === "first_position"
    ? (stringOffsets[assignment.string] || 0) : 0;
  model.updateMatrixWorld(true);
  const toWorld = (localPoint) => model.localToWorld(new THREE.Vector3(...localPoint)).toArray();
  aimSegment(THREE, model, "LeftArm", "LeftForeArm", toWorld(POSE.leftElbow));
  aimSegment(THREE, model, "LeftForeArm", "LeftHand", toWorld([
    POSE.leftWrist[0], POSE.leftWrist[1], POSE.leftWrist[2] + fingerboardOffset
  ]));
  aimSegment(THREE, model, "RightArm", "RightForeArm", toWorld([
    POSE.rightElbow[0] + strokeState.offset * 0.55,
    POSE.rightElbow[1] + strokeState.direction * 0.008,
    POSE.rightElbow[2]
  ]));
  aimSegment(THREE, model, "RightForeArm", "RightHand", toWorld([
    POSE.rightWrist[0] + strokeState.offset,
    POSE.rightWrist[1] + strokeState.direction * 0.012,
    POSE.rightWrist[2]
  ]));
  applyFingerContacts(THREE, model, assignment);
  model.updateMatrixWorld(true);
  return {
    stroke: strokeState.offset,
    bowDirection: strokeState.direction,
    bowTimingSource: strokeState.source,
    beatIndex: strokeState.beat_index,
    fingering: assignment,
    leftWrist: worldPosition(THREE, requiredBone(model, "LeftHand")),
    rightWrist: worldPosition(THREE, requiredBone(model, "RightHand"))
  };
}

function worldPosition(THREE, object) {
  const position = new THREE.Vector3();
  object.getWorldPosition(position);
  return position;
}

function addRod(THREE, group, start, end, radius, material) {
  const a = new THREE.Vector3(...start);
  const b = new THREE.Vector3(...end);
  const direction = b.clone().sub(a);
  const mesh = new THREE.Mesh(
    new THREE.CylinderGeometry(radius, radius, direction.length(), 10),
    material
  );
  mesh.position.copy(a.add(b).multiplyScalar(0.5));
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize());
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  group.add(mesh);
  return mesh;
}

/** Build a separate bow prop whose grip origin is at the right wrist. */
export function createBowProp(THREE) {
  const bow = new THREE.Group();
  bow.name = "review.violin-bow";
  const wood = new THREE.MeshStandardMaterial({
    color: 0x3a261a, roughness: 0.55, metalness: 0.18
  });
  const hair = new THREE.MeshStandardMaterial({ color: 0xe9dfc9, roughness: 0.7 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x17191c, roughness: 0.4, metalness: 0.45 });
  addRod(THREE, bow, [-0.13, 0.02, 0], [0.82, -0.055, 0], 0.006, wood);
  addRod(THREE, bow, [-0.12, 0.012, 0.006], [0.80, -0.063, 0.006], 0.0025, hair);

  const frog = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.028, 0.03), dark);
  frog.name = "bow.frog";
  frog.position.set(0.015, 0.015, 0);
  bow.add(frog);
  const tip = new THREE.Mesh(new THREE.ConeGeometry(0.009, 0.035, 8), wood);
  tip.name = "bow.tip";
  tip.position.set(0.82, -0.055, 0);
  tip.rotation.z = -Math.PI / 2 - 0.079;
  bow.add(tip);
  const screw = new THREE.Mesh(new THREE.CylinderGeometry(0.005, 0.005, 0.035, 8), dark);
  screw.name = "bow.screw";
  screw.position.set(-0.055, 0.016, 0);
  screw.rotation.z = Math.PI / 2;
  bow.add(screw);
  return bow;
}

/** Attach the static violin to the upper torso and the bow to the right hand. */
export function attachViolinPerformanceProps(THREE, model, violinScene, { bowScene = null } = {}) {
  if (!violinScene || !violinScene.isObject3D) {
    throw new TypeError("A loaded static violin GLB scene is required.");
  }
  const torso = requiredBone(model, "Spine2");
  const rightHand = requiredBone(model, "RightHand");
  const violin = violinScene.clone(true);
  violin.name = "review.violin-prop";
  violin.scale.setScalar(0.335);
  violin.rotation.z = -Math.PI / 2;
  violin.position.set(0.25, 1.415, 0.23);
  model.add(violin);
  model.updateMatrixWorld(true);
  torso.attach(violin);

  const bow = bowScene && bowScene.isObject3D
    ? bowScene.clone(true)
    : createBowProp(THREE);
  bow.name = "review.violin-bow";
  const wristWorld = worldPosition(THREE, rightHand);
  const wristInModelSpace = model.worldToLocal(wristWorld.clone());
  bow.position.copy(wristInModelSpace);
  bow.quaternion.setFromAxisAngle(new THREE.Vector3(0, 0, 1), 0.05);
  model.add(bow);
  model.updateMatrixWorld(true);
  rightHand.attach(bow);
  model.updateMatrixWorld(true);

  return { violin, bow, violinParent: torso, bowParent: rightHand };
}
