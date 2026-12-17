import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { clone as cloneSkeleton } from "three/addons/utils/SkeletonUtils.js";
import { sampleSupportingPose } from "../rig-pose.mjs";
import { sampleViolinBowingPose } from "../violin-bow-pose.mjs";
import { validateCharacterLibraryManifest } from "./character-library.mjs";
import { createDeterministicAnimationPlayer } from "./animation-clip-player.mjs";
import { applyViolinistPlayingPose, attachViolinPerformanceProps } from "./violin-performance-preview.mjs";
import { normalizeViolinPerformanceTimeline } from "../../src/violin-fingering.mjs";

const ROOT_SELECTOR = typeof __VP_3D_ROOT_SELECTOR__ === "string"
  ? __VP_3D_ROOT_SELECTOR__
  : '[data-vp-3d-root="standalone-review"]';
const root = document.querySelector(ROOT_SELECTOR);
const canvas = root?.querySelector("canvas[data-vp-3d-canvas]");
if (!root || !canvas) throw new Error("3D character root/canvas is missing.");
const compositionId = String(root.dataset.compositionId || "");
const READY_KEY = "vp-3d-character-" + String(root.dataset.vp3dInstance || compositionId || "standalone-review");
const libraryBasePath = String(root.dataset.libraryBase || "");
const libraryBaseSegments = libraryBasePath.split("/");
if (
  libraryBasePath !== "./" &&
  (!libraryBasePath.startsWith("./3d-scenes/") ||
   !libraryBasePath.endsWith("/") ||
   libraryBaseSegments.includes("..") ||
   libraryBasePath.includes("\\") ||
   libraryBasePath.includes("://"))
) {
  throw new Error("3D Character Library assets need a safe, local libraryBase path.");
}
const libraryBaseUrl = new URL(libraryBasePath, document.baseURI);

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
const modelCache = new Map();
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
  if (typeof placement?.character_id !== "string" || !placement.character_id.trim()) {
    throw new TypeError("Every 3D actor placement must reference a Character Library id.");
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

function applyPoseToBones(bones, rest, rigProfile, timeSeconds, phase, gesture) {
  const sampled = rigProfile.pose_adapter === "violin_bow_v1"
    ? sampleViolinBowingPose(timeSeconds, phase)
    : sampleSupportingPose(timeSeconds, phase, gesture);
  for (const [poseKey, angles] of Object.entries(sampled)) {
    const bone = bones.get(poseKey);
    const base = rest.get(poseKey);
    if (!bone || !base) {
      throw new Error("The selected rig profile is missing pose bone: " + poseKey);
    }
    const offset = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(angles[0], angles[1], angles[2], "XYZ")
    );
    bone.quaternion.copy(base).multiply(offset);
  }
}

function makeActor(gltf, placement, rigProfile, character, performanceProps = null) {
  const safePlacement = validatePlacement(placement);
  const phase = Number(placement.phase || 0);
  const gesture = String(placement.gesture || "listening");
  const model = cloneSkeleton(gltf.scene);
  const group = new THREE.Group();
  group.add(model);

  const bones = new Map();
  const rest = new Map();
  const usesProceduralPose = rigProfile.pose_adapter === "supporting_pose_v1";
  const usesViolinBowing = rigProfile.pose_adapter === "violin_bow_v1" && gesture === "bowing";
  const usesBonePose = usesProceduralPose || usesViolinBowing;
  if (usesViolinBowing && character.role !== "musician") {
    throw new Error("The violin-bow pose is reserved for registered musician characters.");
  }
  if (usesBonePose) {
    for (const [poseKey, boneName] of Object.entries(rigProfile.pose_bone_map)) {
      const bone = model.getObjectByName(boneName);
      if (!bone || bone.isBone !== true) {
        throw new Error("The imported character is missing rig bone " + boneName + " for pose " + poseKey);
      }
      bones.set(poseKey, bone);
      rest.set(poseKey, bone.quaternion.clone());
    }
  }

  // Embedded-clip-only profiles deliberately do not invent semantic bone names.
  // An explicit Ara performance demo samples its neutral embedded Idle clip,
  // then layers the reusable hand/prop playing pose over that base animation.
  const usesViolinPerformance = gesture === "bowing" &&
    character.performance_profile === "violin_performance_preview_v1";
  const performanceTimeline = usesViolinPerformance
    ? normalizeViolinPerformanceTimeline(placement.performance_timeline || {}, {
      duration: Number(root.dataset.duration) || 4
    })
    : null;
  if (usesViolinPerformance && (character.role !== "musician" || !performanceProps?.violin || !performanceProps?.bow)) {
    throw new Error("The explicit violin performance demo requires a musician and its separate violin/bow props.");
  }
  const clipConfiguration = usesViolinPerformance
    ? character.animation_clips?.listening
    : character.animation_clips?.[gesture];
  if (!usesBonePose && !clipConfiguration) {
    throw new Error("An embedded-clip-only character must map the selected gesture: " + gesture);
  }
  const animationPlayer = !usesBonePose && clipConfiguration
    ? createDeterministicAnimationPlayer(model, gltf.animations || [], clipConfiguration)
    : null;
  if (animationPlayer) {
    animationPlayer.seek(0, phase);
    if (usesViolinPerformance) applyViolinistPlayingPose(THREE, model, 0, phase, performanceTimeline);
  } else {
    // Fit from the requested neutral gesture, not the source T-pose. This gives
    // the smart placer a truthful full-body footprint after the arms are lowered.
    applyPoseToBones(bones, rest, rigProfile, 0, phase, gesture);
  }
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
  const attachedProps = usesViolinPerformance
    ? attachViolinPerformanceProps(THREE, model, performanceProps.violin.scene, { bowScene: performanceProps.bow.scene })
    : null;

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
    rigProfile,
    animationPlayer,
    usesViolinPerformance,
    performanceTimeline,
    attachedProps,
    phase,
    gesture,
    placement: safePlacement,
    targetHeight
  };
}

function applyActorPose(actor, timeSeconds) {
  if (actor.animationPlayer) {
    actor.animationPlayer.seek(timeSeconds, actor.phase);
    if (actor.usesViolinPerformance) {
      applyViolinistPlayingPose(THREE, actor.model, timeSeconds, actor.phase, actor.performanceTimeline);
    }
    return;
  }
  applyPoseToBones(
    actor.bones,
    actor.rest,
    actor.rigProfile,
    timeSeconds,
    actor.phase,
    actor.gesture
  );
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
  const manifestUrl = new URL("character-library.json", libraryBaseUrl);
  const manifestResponse = await fetch(manifestUrl.href, { cache: "no-store" });
  if (!manifestResponse.ok) {
    throw new Error("The 3D Character Library manifest is missing: " + manifestResponse.status);
  }
  const characterLibrary = validateCharacterLibraryManifest(await manifestResponse.json());

  const layoutUrl = new URL("layout.json", libraryBaseUrl);
  const layoutResponse = await fetch(layoutUrl.href, { cache: "no-store" });
  if (!layoutResponse.ok) {
    throw new Error("The smart placer layout is missing: " + layoutResponse.status);
  }
  const layout = await layoutResponse.json();
  if (layout.presenter_background !== undefined && layout.presenter_background !== null) {
    if (typeof layout.presenter_background !== "string" ||
        !layout.presenter_background.startsWith("assets/") ||
        layout.presenter_background.includes("..")) {
      throw new Error("The presenter reference must be a safe local asset path.");
    }
    const presenterReference = document.getElementById("presenter-reference");
    if (!presenterReference) throw new Error("The optional presenter reference layer is missing.");
    presenterReference.src = new URL(layout.presenter_background, libraryBaseUrl).href;
    presenterReference.hidden = false;
    await presenterReference.decode();
  }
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

  const performancePropCache = new Map();
  for (const placement of layout.actors) {
    validatePlacement(placement);
    const character = characterLibrary.charactersById.get(placement.character_id);
    if (!character || character.previewable !== true) {
      throw new Error("The 3D layout references an unknown or non-previewable Character Library entry.");
    }
    const rigProfile = characterLibrary.rigProfilesById.get(character.rig_profile_id);
    if (!rigProfile) {
      throw new Error("The selected Character Library entry has no supported rig profile.");
    }

    let gltf = modelCache.get(character.id);
    if (!gltf) {
      const assetUrl = new URL(character.file, libraryBaseUrl);
      gltf = await loader.loadAsync(assetUrl.href);
      modelCache.set(character.id, gltf);
    }
    let performanceProps = null;
    if (placement.gesture === "bowing" && character.performance_profile === "violin_performance_preview_v1") {
      const manifestPath = character.performance_props_manifest;
      if (manifestPath !== "PERFORMANCE-PROPS.json") {
        throw new Error("The violin performance props manifest path is not an approved local file.");
      }
      if (!performancePropCache.has("violin-performance-preview-v1")) {
        const propsResponse = await fetch(new URL(manifestPath, libraryBaseUrl).href, { cache: "no-store" });
        if (!propsResponse.ok) throw new Error("The violin performance props manifest is missing: " + propsResponse.status);
        const propsManifest = await propsResponse.json();
        const violinConfig = propsManifest.props?.find(prop => prop.id === "review.violin");
        const bowConfig = propsManifest.props?.find(prop => prop.id === "review.violin-bow");
        if (!propsManifest.review_only || propsManifest.role_character_id !== character.id ||
            violinConfig?.attachment?.bone !== "Spine2" || bowConfig?.attachment?.bone !== "RightHand") {
          throw new Error("The violin performance prop manifest does not match the selected Ara review musician.");
        }
        for (const prop of [violinConfig, bowConfig]) {
          if (typeof prop.file !== "string" || !prop.file.startsWith("assets/") || prop.file.includes("..")) {
            throw new Error("The violin performance prop must use a safe local asset path.");
          }
        }
        const [violin, bow] = await Promise.all([
          loader.loadAsync(new URL(violinConfig.file, libraryBaseUrl).href),
          loader.loadAsync(new URL(bowConfig.file, libraryBaseUrl).href)
        ]);
        performancePropCache.set("violin-performance-preview-v1", { violin, bow });
      }
      performanceProps = performancePropCache.get("violin-performance-preview-v1");
    }
    actors.push(makeActor(gltf, placement, rigProfile, character, performanceProps));
  }

  await renderer.compileAsync(scene, camera);
  renderAt(0);
}

const ready = initialize();
window.__hf = window.__hf || {};
window.__hf.buildReady = window.__hf.buildReady || {};
window.__hf.buildReady[READY_KEY] = ready;

// HyperFrames mounts each GLB actor scene as a native sub-composition.
if (!root.hasAttribute("data-no-timeline") && compositionId) {
  window.__timelines = window.__timelines || {};
  const duration = Number(root.dataset.duration) || 0;
  window.__timelines[compositionId] = {
    play() {},
    pause() {},
    seek() {},
    time() { return 0; },
    duration() { return duration; },
    totalDuration() { return duration; },
    add() {},
    paused() { return true; },
    set() {},
    getChildren() { return []; }
  };
}

let seekQueue = ready;
window.addEventListener("hf-seek", (event) => {
  const time = Number(event.detail?.time);
  const next = seekQueue.then(() => ready).then(() => renderAt(time));
  seekQueue = next;
  event.detail.waitUntil(next);
});
