import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { clone as cloneSkeleton } from "three/addons/utils/SkeletonUtils.js";
import { sampleSupportingPose } from "../rig-pose.mjs";

const READY_KEY = "vp-3d-character-spike";
const REQUIRED_BONES = ["spine_02", "Head", "upperarm_l", "lowerarm_l", "upperarm_r", "lowerarm_r"];
const root = document.getElementById("root");
const canvas = document.getElementById("character-canvas");
if (!root || !canvas) throw new Error("3D character spike root/canvas is missing.");

// HyperFrames 0.9.58's deterministic Three.js adapter discovers this loading
// manager and dispatches "hf-seek" with the absolute composition time.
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
const viewHeight = 4.0;
const viewWidth = viewHeight * aspect;
const cameraCenterY = 0.9;
const camera = new THREE.OrthographicCamera(
  -viewWidth / 2,
  viewWidth / 2,
  viewHeight / 2,
  -viewHeight / 2,
  0.1,
  100
);
camera.position.set(0, cameraCenterY, 10);
camera.lookAt(0, cameraCenterY, 0);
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

function validatePlacement(placement) {
  const values = [
    placement?.x,
    placement?.y,
    placement?.width_fraction,
    placement?.height_fraction,
    placement?.phase
  ].filter(value => value !== undefined);
  if (values.some(value => !Number.isFinite(Number(value)))) {
    throw new TypeError("The smart placer returned non-finite 3D character coordinates.");
  }
  const x = Number(placement.x);
  const y = Number(placement.y);
  const actorWidth = Number(placement.width_fraction);
  const actorHeight = Number(placement.height_fraction);
  if (
    x < 0.015 || x > 0.985 || y < 0.02 || y > 0.98 ||
    actorWidth < 0.08 || actorWidth > 0.34 ||
    actorHeight < 0.24 || actorHeight > 0.58 ||
    x - actorWidth / 2 < 0.015 || x + actorWidth / 2 > 0.985 ||
    y - actorHeight / 2 < 0.02 || y + actorHeight / 2 > 0.98
  ) {
    throw new RangeError("The smart placer returned a 3D actor outside the 720×1280 canvas.");
  }
  return { x, y, width_fraction: actorWidth, height_fraction: actorHeight };
}

function applyPoseToBones(bones, rest, timeSeconds, phase, gesture) {
  const sampled = sampleSupportingPose(timeSeconds, phase, gesture);
  for (const [name, angles] of Object.entries(sampled)) {
    const bone = bones.get(name);
    const base = rest.get(name);
    const offset = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(angles[0], angles[1], angles[2], "XYZ")
    );
    bone.quaternion.copy(base).multiply(offset);
  }
}

function makeActor(gltf, placement) {
  const safePlacement = validatePlacement(placement);
  const phase = Number(placement.phase || 0);
  const gesture = String(placement.gesture || "listening");
  const model = cloneSkeleton(gltf.scene);
  const group = new THREE.Group();
  group.add(model);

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

  // Fit from the requested neutral gesture, not the source T-pose. This gives
  // the smart placer a truthful full-body footprint after the arms are lowered.
  applyPoseToBones(bones, rest, 0, phase, gesture);
  model.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(model);
  const size = bounds.getSize(new THREE.Vector3());
  if (!Number.isFinite(size.y) || size.y <= 0.25 || !Number.isFinite(size.x) || size.x <= 0) {
    throw new Error("The imported character has invalid world bounds.");
  }

  const widthAvailable = viewWidth * safePlacement.width_fraction * 0.94;
  const heightAvailable = viewHeight * safePlacement.height_fraction * 0.94;
  const modelAspect = size.x / size.y;
  const targetHeight = Math.min(heightAvailable, widthAvailable / modelAspect);
  if (!Number.isFinite(targetHeight) || targetHeight <= 0.25) {
    throw new Error("The smart placement box is too small for the imported full-body character.");
  }

  const scale = targetHeight / size.y;
  model.scale.setScalar(scale);
  model.position.y -= bounds.min.y * scale;

  // smart_place_visual_assets returns normalized centre coordinates and a
  // full-body portrait rectangle. Convert its exact output into camera space.
  const worldX = (safePlacement.x - 0.5) * viewWidth;
  const boxBottom = safePlacement.y + safePlacement.height_fraction / 2;
  const worldBottom = cameraCenterY + viewHeight * (0.5 - boxBottom);
  group.position.set(worldX, worldBottom, 0);
  scene.add(group);

  return {
    group,
    model,
    bones,
    rest,
    phase,
    gesture,
    placement: safePlacement,
    targetHeight
  };
}

function applyActorPose(actor, timeSeconds) {
  applyPoseToBones(actor.bones, actor.rest, timeSeconds, actor.phase, actor.gesture);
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
  const layoutUrl = new URL("../layout.json", import.meta.url);
  const layoutResponse = await fetch(layoutUrl.href, { cache: "no-store" });
  if (!layoutResponse.ok) {
    throw new Error("The smart placer layout is missing: " + layoutResponse.status);
  }
  const layout = await layoutResponse.json();
  if (
    layout.schema_version !== 1 ||
    layout.canvas?.width !== width ||
    layout.canvas?.height !== height ||
    layout.presenter_reserved !== true ||
    !Array.isArray(layout.actors) ||
    layout.actors.length !== 2
  ) {
    throw new Error("The generated 3D layout is not a valid two-character presenter-safe placement.");
  }

  const assetUrl = new URL("../assets/quaternius-superhero-male.glb", import.meta.url);
  const gltf = await loader.loadAsync(assetUrl.href);
  for (const placement of layout.actors) {
    actors.push(makeActor(gltf, placement));
  }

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
