import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { clone as cloneSkeleton } from "three/addons/utils/SkeletonUtils.js";
import { sampleSupportingPose } from "../rig-pose.mjs";

const READY_KEY = "vp-3d-character-spike";
const REQUIRED_BONES = ["spine_02", "Head", "upperarm_l", "lowerarm_l", "upperarm_r", "lowerarm_r"];
const root = document.getElementById("root");
const canvas = document.getElementById("character-canvas");
if (!root || !canvas) throw new Error("3D character spike root/canvas is missing.");

// HyperFrames 0.9.58's built-in Three.js deterministic adapter discovers this
// loading manager and dispatches "hf-seek" with the absolute composition time.
window.THREE = THREE;

const width = Number(root.dataset.width);
const height = Number(root.dataset.height);
if (width !== 720 || height !== 1280) {
  throw new Error("The 3D character spike must render at 720×1280.");
}

const renderer = new THREE.WebGLRenderer({
  canvas,
  alpha: true,
  antialias: true,
  preserveDrawingBuffer: true
});
renderer.setPixelRatio(1);
renderer.setSize(width, height, false);
renderer.setClearColor(0x000000, 0);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;

const scene = new THREE.Scene();
scene.background = null;
const aspect = width / height;
const viewHeight = 3.45;
const camera = new THREE.OrthographicCamera(
  -(viewHeight * aspect) / 2,
  (viewHeight * aspect) / 2,
  viewHeight / 2,
  -viewHeight / 2,
  0.1,
  100
);
camera.position.set(0, 1.2, 10);
camera.lookAt(0, 1.2, 0);
camera.updateMatrixWorld(true);

scene.add(new THREE.HemisphereLight(0xeaf2f3, 0x43505a, 1.45));
const keyLight = new THREE.DirectionalLight(0xffe5c7, 2.1);
keyLight.position.set(-3.5, 6, 5);
scene.add(keyLight);
const rimLight = new THREE.DirectionalLight(0x98c8c8, 0.65);
rimLight.position.set(4, 3, -4);
scene.add(rimLight);

const loader = new GLTFLoader();
const actors = [];
let shownTime = null;

function makeActor(gltf, { x, phase, gesture }) {
  const model = cloneSkeleton(gltf.scene);
  const group = new THREE.Group();
  group.add(model);

  const bounds = new THREE.Box3().setFromObject(model);
  const size = bounds.getSize(new THREE.Vector3());
  if (!Number.isFinite(size.y) || size.y <= 0.25) {
    throw new Error("The imported character has invalid world bounds.");
  }

  const targetHeight = 2.42;
  const scale = targetHeight / size.y;
  model.scale.setScalar(scale);
  model.position.y -= bounds.min.y * scale;
  group.position.set(x, 0, 0);
  scene.add(group);

  const bones = new Map();
  const rest = new Map();
  for (const name of REQUIRED_BONES) {
    const bone = model.getObjectByName(name);
    if (!bone || bone.isBone !== true) {
      throw new Error("The imported character is missing required rig bone: " + name);
    }
    bones.set(name, bone);
    rest.set(name, bone.quaternion.clone());
  }
  return { group, model, bones, rest, phase, gesture, targetHeight };
}

function applyActorPose(actor, timeSeconds) {
  const sampled = sampleSupportingPose(timeSeconds, actor.phase, actor.gesture);
  for (const [name, angles] of Object.entries(sampled)) {
    const bone = actor.bones.get(name);
    const base = actor.rest.get(name);
    const offset = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(angles[0], angles[1], angles[2], "XYZ")
    );
    bone.quaternion.copy(base).multiply(offset);
  }
}

function waitForGpu() {
  const gl = renderer.getContext();
  const pixel = new Uint8Array(4);
  gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  if (pixel[3] !== 0) {
    throw new Error("The 3D character canvas lost transparent alpha at its empty corner.");
  }
}

function renderAt(timeSeconds) {
  const time = Number(timeSeconds);
  if (!Number.isFinite(time) || time < 0) {
    throw new TypeError("HyperFrames supplied an invalid 3D character seek time.");
  }
  if (time === shownTime) return;
  for (const actor of actors) applyActorPose(actor, time);
  scene.updateMatrixWorld(true);
  renderer.render(scene, camera);
  waitForGpu();
  shownTime = time;
}

async function initialize() {
  const assetUrl = new URL("../assets/quaternius-superhero-male.glb", import.meta.url);
  const gltf = await loader.loadAsync(assetUrl.href);

  // The pair is deliberately duplicated from one rig fixture: it verifies
  // independent skeleton state and two-person composition, not finished roles.
  actors.push(makeActor(gltf, { x: -0.34, phase: 0, gesture: "listening" }));
  actors.push(makeActor(gltf, { x: 0.34, phase: 1.05, gesture: "explaining" }));

  await renderer.compileAsync(scene, camera);
  renderAt(0);
}

window.__hf = window.__hf || {};
window.__hf.buildReady = window.__hf.buildReady || {};
const ready = initialize();
window.__hf.buildReady[READY_KEY] = ready;

let seekQueue = ready;
window.addEventListener("hf-seek", (event) => {
  const time = Number(event.detail?.time);
  const next = seekQueue.then(() => ready).then(() => renderAt(time));
  seekQueue = next;
  event.detail.waitUntil(next);
});
