import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import * as THREE from "three";
import {
  mapViolinFirstPositionPitch,
  normalizeViolinPerformanceTimeline,
  sampleBeatSynchronizedBow,
  sampleViolinFingering
} from "../src/violin-fingering.mjs";
import {
  applyViolinistPlayingPose,
  attachViolinPerformanceProps,
  createBowProp,
  sampleBowStroke
} from "../3d-character-spike/src/violin-performance-preview.mjs";

function bone(parent, name, position = [0, 0, 0]) {
  const item = new THREE.Bone();
  item.name = name;
  item.position.set(...position);
  parent.add(item);
  return item;
}

function buildReviewRig() {
  const model = new THREE.Group();
  const spine = bone(model, "Spine2", [0, 1.22, 0]);
  for (const side of ["Left", "Right"]) {
    const sign = side === "Left" ? 1 : -1;
    const arm = bone(model, side + "Arm", [sign * 0.17, 1.45, 0.04]);
    const forearm = bone(arm, side + "ForeArm", [sign * 0.197, -0.156, 0.095]);
    const hand = bone(forearm, side + "Hand", [sign * 0.174, 0.104, 0.14]);
    for (const finger of ["Index", "Middle", "Ring", "Pinky", "Thumb"]) {
      const direction = finger === "Thumb" ? -1 : 1;
      const first = bone(hand, side + "Hand" + finger + "1", [direction * 0.005, 0.06, 0]);
      const second = bone(first, side + "Hand" + finger + "2", [0, 0.025, 0]);
      bone(second, side + "Hand" + finger + "3", [0, 0.02, 0]);
    }
  }
  model.updateMatrixWorld(true);
  return { model, spine };
}

test("bow stroke is deterministic, bounded and returns through the contact centre", () => {
  assert.equal(sampleBowStroke(0), 0);
  assert.ok(Math.abs(sampleBowStroke(1 / 3) - 0.12) < 1e-9);
  assert.ok(Math.abs(sampleBowStroke(2 / 3)) < 1e-9);
  assert.ok(Math.abs(sampleBowStroke(1) + 0.12) < 1e-9);
  assert.equal(sampleBowStroke(1 / 3, 0.5), sampleBowStroke(1 / 3, 0.5));
  assert.throws(() => sampleBowStroke(-0.1), /finite non-negative time/);
});

test("Ara playing pose reaches with both wrists and keeps the finger chains articulated", () => {
  const { model } = buildReviewRig();
  const initialLeftOffset = model.getObjectByName("LeftHand").position.clone();
  const pose = applyViolinistPlayingPose(THREE, model, 1 / 3);
  assert.ok(pose.leftWrist.distanceTo(new THREE.Vector3(0.32, 1.40, 0.28)) < 0.035);
  assert.ok(pose.rightWrist.distanceTo(new THREE.Vector3(-0.12, 1.39, 0.32)) < 0.045);
  assert.notDeepEqual(model.getObjectByName("LeftHandIndex1").rotation.toArray(), [0, 0, 0, "XYZ"]);
  assert.notDeepEqual(model.getObjectByName("RightHandIndex1").rotation.toArray(), [0, 0, 0, "XYZ"]);
  assert.ok(pose.stroke > 0.119);
  assert.ok(initialLeftOffset.distanceTo(model.getObjectByName("LeftHand").position) < 1e-9,
    "pose solving changes joint rotations, not the rig's local bone offsets");
});

test("violin follows the upper torso and separate bow follows the right wrist", () => {
  const { model, spine } = buildReviewRig();
  applyViolinistPlayingPose(THREE, model, 0);
  const violinScene = new THREE.Group();
  const violinMesh = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.8, 0.08), new THREE.MeshStandardMaterial());
  violinScene.add(violinMesh);
  const props = attachViolinPerformanceProps(THREE, model, violinScene, { bowScene: createBowProp(THREE) });
  assert.equal(props.violin.parent, spine);
  assert.equal(props.bow.parent.name, "RightHand");
  assert.ok(props.bow.children.some(child => child.name === "bow.frog"));
  assert.ok(props.bow.children.some(child => child.name === "bow.tip"));
  const wrist = new THREE.Vector3();
  const bowOrigin = new THREE.Vector3();
  model.getObjectByName("RightHand").getWorldPosition(wrist);
  props.bow.getWorldPosition(bowOrigin);
  assert.ok(wrist.distanceTo(bowOrigin) < 1e-6);
  assert.notEqual(props.violin, props.bow);
});


test("bow attachment preserves the wrist position under smart-placer scale and translation", () => {
  const parent = new THREE.Group();
  parent.position.set(-0.7, 0.4, 0.2);
  const { model } = buildReviewRig();
  model.scale.setScalar(0.42);
  parent.add(model);
  parent.updateMatrixWorld(true);
  applyViolinistPlayingPose(THREE, model, 0.4);
  const violinScene = new THREE.Group();
  violinScene.add(new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.8, 0.08), new THREE.MeshStandardMaterial()));
  const props = attachViolinPerformanceProps(THREE, model, violinScene, { bowScene: createBowProp(THREE) });
  const wrist = new THREE.Vector3();
  const bowOrigin = new THREE.Vector3();
  model.getObjectByName("RightHand").getWorldPosition(wrist);
  props.bow.getWorldPosition(bowOrigin);
  assert.ok(wrist.distanceTo(bowOrigin) < 1e-6);
});

test("standalone bow GLB is a small separate prop and is not fused or skinned", () => {
  const file = new URL("../3d-character-spike/assets/review-props/bow.glb", import.meta.url);
  const bytes = readFileSync(file);
  assert.equal(bytes.readUInt32LE(0), 0x46546c67);
  assert.ok(bytes.length < 20_000);
  const jsonLength = bytes.readUInt32LE(12);
  const gltf = JSON.parse(bytes.subarray(20, 20 + jsonLength).toString("utf8"));
  assert.equal(gltf.asset.version, "2.0");
  assert.equal(gltf.meshes.length, 5);
  assert.equal(gltf.skins?.length ?? 0, 0);
  assert.equal(gltf.animations?.length ?? 0, 0);
  assert.deepEqual(new Set(gltf.nodes.map(node => node.name).filter(Boolean)),
    new Set(["review.violin-bow", "bow.frog", "bow.tip", "bow.screw"]));
  const manifest = JSON.parse(readFileSync(new URL("../3d-character-spike/PERFORMANCE-PROPS.json", import.meta.url), "utf8"));
  assert.equal(manifest.review_only, true);
  assert.equal(manifest.hand_contact.contact_region.startsWith("Fingerboard"), true);
  assert.equal(manifest.hand_contact.right_hand_contact_region, "Bow frog/grip");
  const bow = manifest.props.find(prop => prop.id === "review.violin-bow");
  assert.equal(bow.file, "assets/review-props/bow.glb");
  assert.equal(bow.attachment.bone, "RightHand");
  assert.equal(bow.animation.phase_seekable, true);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), "771d5d108477945187920ebbcf26cb5cdc87d47772163016cbfe9b240a95b606");
});


test("violin playing targets follow the character when scaled and moved by the smart placer", () => {
  const parent = new THREE.Group();
  parent.position.set(-0.7, 0.4, 0.2);
  const { model } = buildReviewRig();
  model.scale.setScalar(0.42);
  parent.add(model);
  parent.updateMatrixWorld(true);
  applyViolinistPlayingPose(THREE, model, 0.2);
  const leftWrist = new THREE.Vector3();
  const rightWrist = new THREE.Vector3();
  model.getObjectByName("LeftHand").getWorldPosition(leftWrist);
  model.getObjectByName("RightHand").getWorldPosition(rightWrist);
  const expectedLeft = model.localToWorld(new THREE.Vector3(0.32, 1.40, 0.28));
  const expectedRight = model.localToWorld(new THREE.Vector3(-0.24, 1.39, 0.32));
  assert.ok(leftWrist.distanceTo(expectedLeft) < 0.04);
  assert.ok(rightWrist.distanceTo(expectedRight) < 0.05);
});


const testTimeline = normalizeViolinPerformanceTimeline(JSON.parse(readFileSync(
  new URL("../3d-character-spike/assets/performance-events/first-position-demo.json", import.meta.url),
  "utf8"
)), { duration: 4 });

test("3D review uses the shared animation-engine MIDI mapper for every first-position finger", () => {
  assert.deepEqual(
    [64, 67, 72, 83].map(note => {
      const mapped = mapViolinFirstPositionPitch(note);
      return [mapped.string, mapped.finger, mapped.finger_number];
    }),
    [["D", "finger_index", 1], ["D", "finger_ring", 3], ["A", "finger_middle", 2], ["E", "finger_little", 4]]
  );
  assert.equal(mapViolinFirstPositionPitch(69).status, "open_string");
  assert.equal(mapViolinFirstPositionPitch(84).status, "outside_first_position");
});

test("measured MIDI events select one active finger and release it after its note duration", () => {
  assert.equal(testTimeline.summary.mapped_note_count, 4);
  assert.equal(testTimeline.summary.open_string_note_count, 1);
  assert.equal(testTimeline.summary.unsupported_note_count, 1);
  assert.equal(sampleViolinFingering(0.2, testTimeline).finger, "finger_index");
  assert.equal(sampleViolinFingering(0.72, testTimeline).finger, "finger_ring");
  assert.equal(sampleViolinFingering(1.25, testTimeline).finger, "finger_middle");
  assert.equal(sampleViolinFingering(1.75, testTimeline).finger, "finger_little");
  assert.equal(sampleViolinFingering(2.25, testTimeline).status, "open_string");
  assert.equal(sampleViolinFingering(2.75, testTimeline).status, "outside_first_position");
  assert.equal(sampleViolinFingering(3.2, testTimeline), null);
  assert.ok(sampleViolinFingering(0.2, testTimeline).pressure > 0);
  assert.throws(() => sampleViolinFingering(-1, testTimeline), /finite and non-negative/);
});

test("beat-grid timing alternates bow direction on each measured beat", () => {
  const start = sampleBeatSynchronizedBow(0, testTimeline);
  const midpointOne = sampleBeatSynchronizedBow(0.25, testTimeline);
  const nextBeat = sampleBeatSynchronizedBow(0.5, testTimeline);
  const midpointTwo = sampleBeatSynchronizedBow(0.75, testTimeline);
  assert.equal(start.source, "measured_beat_grid");
  assert.ok(start.offset > 0.12, "downbeat has a small accent");
  assert.ok(Math.abs(midpointOne.offset) < 1e-8);
  assert.ok(Math.abs(nextBeat.offset + 0.12) < 1e-8);
  assert.equal(midpointOne.direction, -midpointTwo.direction);
  assert.equal(midpointOne.beat_index, 0);
  assert.equal(midpointTwo.beat_index, 1);
});

test("left-hand 3D fingers change with the MIDI assignment and reset on open or unsupported notes", () => {
  const { model } = buildReviewRig();
  const atIndex = applyViolinistPlayingPose(THREE, model, 0.2, 0, testTimeline);
  const indexPressed = model.getObjectByName("LeftHandIndex1").quaternion.clone();
  const ringAtRest = model.getObjectByName("LeftHandRing1").quaternion.clone();
  assert.equal(atIndex.fingering.finger, "finger_index");

  const atRing = applyViolinistPlayingPose(THREE, model, 0.72, 0, testTimeline);
  const indexReleased = model.getObjectByName("LeftHandIndex1").quaternion.clone();
  const ringPressed = model.getObjectByName("LeftHandRing1").quaternion.clone();
  assert.equal(atRing.fingering.finger, "finger_ring");
  assert.ok(indexPressed.angleTo(indexReleased) > 0.1);
  assert.ok(ringAtRest.angleTo(ringPressed) > 0.1);

  const open = applyViolinistPlayingPose(THREE, model, 2.25, 0, testTimeline);
  assert.equal(open.fingering.status, "open_string");
  const openIndex = model.getObjectByName("LeftHandIndex1").quaternion.clone();
  const unsupported = applyViolinistPlayingPose(THREE, model, 2.75, 0, testTimeline);
  assert.equal(unsupported.fingering.status, "outside_first_position");
  assert.ok(openIndex.angleTo(model.getObjectByName("LeftHandIndex1").quaternion) < 1e-6);
});


test("a new MIDI onset terminates an earlier sustained note without reactivating it later", () => {
  const overlap = normalizeViolinPerformanceTimeline({
    bpm:120,confidence:1,duration_seconds:2,beat_times:[0,0.5,1,1.5],
    note_events:[
      {time:0.1,note:64,velocity:80,duration_seconds:1.2},
      {time:0.4,note:67,velocity:80,duration_seconds:0.15}
    ]
  },{duration:2});
  assert.equal(overlap.note_events[0].duration_seconds,0.30000000000000004);
  assert.equal(sampleViolinFingering(0.2,overlap).finger,"finger_index");
  assert.equal(sampleViolinFingering(0.45,overlap).finger,"finger_ring");
  assert.equal(sampleViolinFingering(0.7,overlap),null);
});
