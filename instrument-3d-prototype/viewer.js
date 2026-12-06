import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/addons/renderers/CSS2DRenderer.js";
import { unzipSync, strFromU8 } from "fflate";

const LOW_POWER_MODE = (navigator.hardwareConcurrency || 4) <= 4 ||
  (Number.isFinite(navigator.deviceMemory) && navigator.deviceMemory <= 4);
const RENDER_PIXEL_RATIO_CAP = LOW_POWER_MODE ? 1 : 1.5;
const LABEL_LAYOUT_INTERVAL_MS = LOW_POWER_MODE ? 140 : 80;
const LABEL_LAYOUT_ANGLES = Array.from({ length: 24 }, (_, index) => index * Math.PI / 12);
const LABEL_LAYOUT_RINGS = [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384];
const $ = (selector) => document.querySelector(selector);
const viewer = $("#viewer");
const experience = $("#experience");
const loadingCard = $("#loading-card");
const loadingTitle = $("#loading-title");
const loadingCopy = $("#loading-copy");
const statusText = $("#model-status");
const statusDot = $("#state-dot");
const partsList = $("#parts-list");
const partsCount = $("#part-count");
const partsState = $("#parts-state");
const partsIntro = $("#parts-intro");
const compareModeButton = $("#compare-mode");
const compareCount = $("#compare-count");
const compareWorkspace = $("#compare-workspace");
const compareTitle = $("#compare-title");
const compareInstructions = $("#compare-instructions");
const compareCandidates = $("#compare-candidates");
const compareResults = $("#compare-results");
const compareClearButton = $("#compare-clear");
const creatorReviewDetails = $("#creator-review");
const creatorReviewSummary = $("#creator-review-progress");
const creatorReviewState = $("#creator-review-state");
const creatorReviewList = $("#creator-review-list");
const creatorReviewExportButton = $("#creator-review-export");
const creatorReviewImportButton = $("#creator-review-import");
const creatorReviewFileInput = $("#creator-review-file");
const creatorReviewApplyButton = $("#creator-review-apply");
const creatorReviewRestoreButton = $("#creator-review-restore");
const deviceDiagnosticRunButton = $("#device-diagnostic-run");
const deviceDiagnosticExportButton = $("#device-diagnostic-export");
const deviceDiagnosticSummary = $("#device-diagnostic-summary");
const deviceDiagnosticReport = $("#device-diagnostic-report");
const selectedPart = $("#selected-part");
const selectedPartInButton = $("#selected-part-in");
const selectedPartOutButton = $("#selected-part-out");
const selectedFocusButton = $("#selected-focus");
const selectedIsolateButton = $("#selected-isolate");
const selectedRestoreButton = $("#selected-restore");
const selectedCameraAngle = $("#selected-camera-angle");
const motionTuning = $("#motion-tuning");
const partsPanel = $(".parts-panel");
const explosionLayoutName = $("#explosion-layout-name");
const explosionLayoutButtons = [...document.querySelectorAll("[data-explosion-layout]")];
const motionSeparationInput = $("#motion-separation");
const motionSeparationValue = $("#motion-separation-value");
const focusZoomInput = $("#focus-zoom");
const focusZoomValue = $("#focus-zoom-value");
const motionAxisInputs = { x: $("#motion-offset-x"), y: $("#motion-offset-y"), z: $("#motion-offset-z") };
const motionAxisValues = { x: $("#motion-offset-x-value"), y: $("#motion-offset-y-value"), z: $("#motion-offset-z-value") };
const moveGizmoToggleButton = $("#move-gizmo-toggle");
const motionDistanceInput = $("#motion-distance");
const motionRotationInput = $("#motion-rotation");
const motionSpeedInput = $("#motion-speed");
const motionDistanceValue = $("#motion-distance-value");
const motionRotationValue = $("#motion-rotation-value");
const motionSpeedValue = $("#motion-speed-value");
const motionResetButton = $("#motion-reset");
const motionPresetName = $("#motion-preset-name");
const motionPresetButtons = [...document.querySelectorAll("[data-motion-preset]")];
const motionPathInputs = {
  enter: $("#motion-enter-style"),
  exit: $("#motion-exit-style")
};
const motionLabelInputs = {
  enter: $("#motion-label-enter"),
  exit: $("#motion-label-exit")
};
const timelineInputs = {
  enterDelay: $("#timeline-enter-delay"),
  enterDuration: $("#timeline-enter-duration"),
  holdDuration: $("#timeline-hold-duration"),
  exitDelay: $("#timeline-exit-delay"),
  exitDuration: $("#timeline-exit-duration")
};
const timelineTotal = $("#timeline-total");
const timelinePreviewButton = $("#timeline-preview");
const labelsButton = $("#labels-btn");
const assembleButton = $("#assemble-btn");
const explodeButton = $("#explode-btn");
const incomingButton = $("#incoming-btn");
const outgoingButton = $("#outgoing-btn");
const resetButton = $("#reset-btn");
const modelError = $("#model-error");
const errorCopy = $("#model-error-copy");
const scrollState = $("#scroll-state");
const fileInput = $("#model-file");
const chooseFileButton = $("#choose-file-btn");
const errorChooseFileButton = $("#choose-file-error-btn");
const loadingKicker = $("#loading-kicker");
const sceneStats = $("#scene-stats");
const hierarchyReport = $("#hierarchy-report");
const animationClips = $("#animation-clips");
const rigReadinessPanel = $("#rig-readiness");
const rigReadinessStatus = $("#rig-readiness-status");
const rigReadinessGrid = $("#rig-readiness-grid");
const rigReadinessNote = $("#rig-readiness-note");
const rigReadinessExportButton = $("#rig-readiness-export");
let lastRigReadinessReport = null;
const geometryIslands = $("#geometry-islands");
const sceneAudit = $("#scene-audit");
let activeIslandOverlays = [];
let activeIslandButton = null;
let candidateAssemblyReady = false;
let regionMotionGroups = [];
let componentSequenceMotion = null;
let selectedCandidateRegionId = null;
let focusedRegionId = null;
const componentFocusScales = new Map();
let explosionLayoutPreset = "studio";
let regionSeparationTransitions = new Map();
let reframeAfterSeparation = false;
const componentTuningOverrides = new Map();
const componentTimelineOverrides = new Map();
const DEFAULT_COMPONENT_TUNING = Object.freeze({
  presetId: "studio", separation: 1, offsetX: 0, offsetY: 0, offsetZ: 0, distance: 1, rotation: 1, speed: 1, arc: 1,
  enterStyle: "profile", exitStyle: "profile",
  labelEnterStyle: "rise", labelExitStyle: "focus"
});
const MOTION_PATH_STYLES = Object.freeze({
  profile: Object.freeze({ label: "Original path", arcScale: 1, arcOffset: [0, 0, 0], rotationScale: 1, rotationOffset: [0, 0, 0] }),
  glide: Object.freeze({ label: "Glide", arcScale: 0.28, arcOffset: [0, 0.035, 0], rotationScale: 0.35, rotationOffset: [0, 0, 0] }),
  lift: Object.freeze({ label: "Lift", arcScale: 0.62, arcOffset: [0, 0.48, 0], rotationScale: 0.72, rotationOffset: [0.08, 0, -0.06] }),
  sweep: Object.freeze({ label: "Sweep", arcScale: 0.84, arcOffset: [0.48, 0.06, -0.04], rotationScale: 0.9, rotationOffset: [0, 0.18, 0.04] }),
  orbit: Object.freeze({ label: "Orbit", arcScale: 1.35, arcOffset: [0.26, 0.3, -0.24], rotationScale: 1.35, rotationOffset: [0.12, -0.18, 0.1] }),
  twist: Object.freeze({ label: "Twist", arcScale: 0.88, arcOffset: [-0.12, 0.2, 0.22], rotationScale: 1.75, rotationOffset: [0.22, 0.12, -0.18] })
});
const LABEL_MOTION_STYLES = Object.freeze({
  fade: Object.freeze({ x: 0, y: 0, scale: 1, blur: 0 }),
  rise: Object.freeze({ x: 0, y: 13, scale: 0.97, blur: 0 }),
  slide: Object.freeze({ x: -15, y: 0, scale: 1, blur: 0 }),
  scale: Object.freeze({ x: 0, y: 2, scale: 0.84, blur: 0.4 }),
  focus: Object.freeze({ x: 0, y: 6, scale: 0.93, blur: 3 })
});
const MOTION_PRESETS = Object.freeze({
  studio: Object.freeze({ label: "Studio", distance: 1, rotation: 1, speed: 1, arc: 1 }),
  glide: Object.freeze({ label: "Glide", distance: 0.92, rotation: 0.55, speed: 0.78, arc: 1.3 }),
  orbit: Object.freeze({ label: "Orbit", distance: 1.12, rotation: 1.55, speed: 0.9, arc: 1.7 }),
  pulse: Object.freeze({ label: "Pulse", distance: 0.76, rotation: 0.38, speed: 1.45, arc: 0.55 }),
  drift: Object.freeze({ label: "Drift", distance: 1.32, rotation: 0.72, speed: 0.68, arc: 1.8 })
});
const EXPLOSION_LAYOUT_PRESETS = Object.freeze({
  compact: Object.freeze({ label: "Compact", scale: 0.76 }),
  studio: Object.freeze({ label: "Studio", scale: 1 }),
  wide: Object.freeze({ label: "Wide", scale: 1.34 })
});
let activeComponentHighlights = [];
let comparisonModeActive = false;
const comparedRegionIds = new Set();
const COMPARISON_LIMIT = 4;
const COMPARISON_COLORS = [0x176b62, 0x9a7138, 0x426d9a, 0x81577e];
const CREATOR_REVIEW_SCHEMA = "violin-prince-creator-review";
const CREATOR_REVIEW_VERSION = 1;
const CREATOR_REVIEW_MODEL_ID = "rigged-violin-static-reference-v1";
const CREATOR_REVIEW_STORAGE_KEY = "violin-prince-creator-review:" + CREATOR_REVIEW_MODEL_ID;
const CREATOR_REVIEW_STATUSES = new Set(["pending", "confirmed", "rename", "resegment"]);
let creatorReviewEntries = new Map();
let creatorReviewInitialized = false;
let creatorNamesApplied = false;
let deviceDiagnosticRunning = false;
let lastDeviceDiagnosticReport = null;

const candidateRegions = [
  {
    id: "top-plate", label: "Top plate", shortLabel: "TOP PLATE",
    confidence: "Visual match · provisional",
    note: "Front body plate with the two f-hole openings",
    expectedTriangles: 26172,
    members: [{ meshIndex: 0, ranks: [1, 23, 24] }]
  },
  {
    id: "back-plate", label: "Back plate", shortLabel: "BACK PLATE",
    confidence: "Visual match · provisional",
    note: "Matching rear body plate without f-hole openings",
    expectedTriangles: 20096,
    members: [{ meshIndex: 0, ranks: [2] }]
  },
  {
    id: "ribs", label: "Ribs / side walls", shortLabel: "RIBS",
    confidence: "Likely · visual review needed",
    note: "Narrow side surfaces around the body perimeter",
    expectedTriangles: 1360,
    members: [{ meshIndex: 0, ranks: [25, 26] }]
  },
  {
    id: "neck", label: "Neck / fingerboard", shortLabel: "NECK",
    confidence: "Visual match · provisional",
    note: "Central neck and fingerboard surfaces between body and pegbox",
    expectedTriangles: 11201,
    members: [{ meshIndex: 0, ranks: [3, 9, 31, 35, 59] }]
  },
  {
    id: "string-1", label: "String candidate 1", shortLabel: "STRING 1",
    confidence: "Likely · topology candidate",
    note: "First long-axis string-like geometry strip",
    expectedTriangles: 7608,
    labelOffset: [0.018, 0.012, -0.012],
    members: [{ meshIndex: 0, ranks: [4] }]
  },
  {
    id: "string-2", label: "String candidate 2", shortLabel: "STRING 2",
    confidence: "Likely · topology candidate",
    note: "Second long-axis string-like geometry strip",
    expectedTriangles: 7290,
    labelOffset: [-0.018, -0.008, -0.004],
    members: [{ meshIndex: 0, ranks: [5] }]
  },
  {
    id: "string-3", label: "String candidate 3", shortLabel: "STRING 3",
    confidence: "Likely · topology candidate",
    note: "Third long-axis string-like geometry strip",
    expectedTriangles: 4656,
    labelOffset: [0.018, 0.008, 0.004],
    members: [{ meshIndex: 0, ranks: [6] }]
  },
  {
    id: "string-4", label: "String candidate 4", shortLabel: "STRING 4",
    confidence: "Likely · topology candidate",
    note: "Fourth long-axis string-like geometry strip",
    expectedTriangles: 4272,
    labelOffset: [-0.018, -0.012, 0.012],
    members: [{ meshIndex: 0, ranks: [7] }]
  },
  {
    id: "scroll", label: "Scroll / pegbox housing", shortLabel: "SCROLL",
    confidence: "Visual match · provisional",
    note: "Upper scroll and pegbox housing, with the small auxiliary mesh",
    expectedTriangles: 3932,
    members: [
      { meshIndex: 0, ranks: [11, 18] },
      { meshIndex: 1, ranks: [1, 2, 3, 4, 5, 6, 7, 8, 9] }
    ]
  },
  {
    id: "peg-a", label: "Tuning peg assembly A", shortLabel: "PEG A",
    confidence: "Likely · spatially paired islands",
    note: "Upper-left tuning-peg candidate assembly",
    expectedTriangles: 2536,
    labelOffset: [-0.015, 0.008, -0.02],
    members: [{ meshIndex: 0, ranks: [13, 28, 36] }]
  },
  {
    id: "peg-b", label: "Tuning peg assembly B", shortLabel: "PEG B",
    confidence: "Likely · spatially paired islands",
    note: "Lower-left tuning-peg candidate assembly",
    expectedTriangles: 1860,
    labelOffset: [-0.015, -0.008, -0.02],
    members: [{ meshIndex: 0, ranks: [16, 37] }]
  },
  {
    id: "peg-c", label: "Tuning peg assembly C", shortLabel: "PEG C",
    confidence: "Likely · spatially paired islands",
    note: "Upper-right tuning-peg candidate assembly",
    expectedTriangles: 2536,
    labelOffset: [0.015, 0.008, 0.02],
    members: [{ meshIndex: 0, ranks: [15, 30, 33] }]
  },
  {
    id: "peg-d", label: "Tuning peg assembly D", shortLabel: "PEG D",
    confidence: "Likely · spatially paired islands",
    note: "Lower-right tuning-peg candidate assembly",
    expectedTriangles: 2536,
    labelOffset: [0.015, -0.008, 0.02],
    members: [{ meshIndex: 0, ranks: [14, 29, 34] }]
  },
  {
    id: "bridge", label: "Bridge", shortLabel: "BRIDGE",
    confidence: "Visual match · provisional",
    note: "Main transverse bridge geometry",
    expectedTriangles: 6919,
    members: [{ meshIndex: 0, ranks: [8, 10, 27, 32] }]
  },
  {
    id: "tailpiece-fittings", label: "Tailpiece fittings", shortLabel: "T. FITTINGS",
    confidence: "Likely · hardware candidate",
    note: "Small string-side fittings immediately above the tailpiece body",
    expectedTriangles: 3208,
    members: [{ meshIndex: 0, ranks: [38, 39, 40, 41, 42, 43, 44, 45, 47, 48] }]
  },
  {
    id: "tailpiece", label: "Tailpiece", shortLabel: "TAILPIECE",
    confidence: "Visual match · provisional",
    note: "Lower-end central tailpiece body and end hardware candidates",
    expectedTriangles: 7128,
    members: [{ meshIndex: 0, ranks: [12, 17, 19, 20, 21, 22] }]
  },
  {
    id: "unclassified", label: "Other / unclassified details", shortLabel: "OTHER DETAILS",
    confidence: "Unclassified",
    note: "Remaining small geometry not assigned to a named candidate group",
    expectedTriangles: 3984,
    members: [],
    unclassified: true
  }
];

candidateRegions.forEach((region) => {
  region.sourceLabel = region.label;
  region.sourceShortLabel = region.shortLabel;
});

const partNameRules = [
  [/bow.?hair|hair.?bow/i, "Bow hair"],
  [/bow.?stick|bow.?body/i, "Bow stick"],
  [/bow/i, "Bow"],
  [/finger.?board/i, "Fingerboard"],
  [/tail.?piece/i, "Tailpiece"],
  [/chin.?rest/i, "Chin rest"],
  [/tuning.?peg|peg/i, "Tuning pegs"],
  [/scroll/i, "Scroll"],
  [/bridge/i, "Bridge"],
  [/sound.?post/i, "Soundpost"],
  [/f.?hole/i, "F-holes"],
  [/string/i, "Strings"],
  [/neck/i, "Neck"],
  [/rib|side.?plate/i, "Ribs"],
  [/back.?plate/i, "Back plate"],
  [/top.?plate|belly|front.?plate/i, "Top plate"],
  [/body|violin/i, "Violin body"]
];

let scene;
let camera;
let renderer;
let labelRenderer;
let controls;
let modelWrapper;
let modelScene;
let partRecords = [];
let selectedRecord = null;
let labelsVisible = true;
const componentPickRaycaster = new THREE.Raycaster();
const componentPickNdc = new THREE.Vector2();
const moveGizmoRaycaster = new THREE.Raycaster();
let componentPointerDown = null;
let moveGizmoGroup = null;
let moveGizmoHandles = [];
let moveGizmoEnabled = false;
let moveGizmoWasReady = false;
let moveGizmoReferenceDistance = 0;
let moveGizmoDrag = null;
const MOVE_AXIS_DIRECTIONS = Object.freeze({
  x: new THREE.Vector3(1, 0, 0),
  y: new THREE.Vector3(0, 1, 0),
  z: new THREE.Vector3(0, 0, 1)
});
let explosionMotion = { from: 0, to: 0, startedAt: 0, duration: 850, active: false, expanded: false };
let defaultCameraPosition = new THREE.Vector3();
let defaultTarget = new THREE.Vector3();
let modelRadius = 0.4;
let lastCandidateLabelLayoutAt = 0;
let cameraTransition = null;
let explodedViewRequested = false;
let explodedCameraFramed = false;
let resumeAutoRotateAfterCameraTransition = false;
let isolatedRegionId = null;
let visibilityBeforeIsolation = null;

function getExplosionDistance() {
  return clamp(modelRadius * 0.72, 0.22, 0.38);
}
let scrollProgress = 0;
let resizeObserver;
let animationFrame = 0;
let loadAttempt = 0;
let modelMixer = null;
let modelAnimations = [];
let activeAnimationAction = null;
const modelClock = new THREE.Clock();

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function lerp(a, b, amount) {
  return a + (b - a) * amount;
}

function easeOutCubic(value) {
  return 1 - Math.pow(1 - value, 3);
}

function easeInCubic(value) {
  return value * value * value;
}

function prefersReducedMotion() {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

function setStatus(message, state) {
  statusText.textContent = message;
  statusDot.classList.toggle("is-ready", state === "ready");
  statusDot.classList.toggle("is-error", state === "error");
}

function prettyNodeName(rawName, index) {
  const name = (rawName || "").trim();
  for (const rule of partNameRules) {
    if (rule[0].test(name)) return rule[1];
  }

  const readable = name
    .replace(/[._-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();

  if (!readable || /^(mesh|object|node|primitive)\s*\d*$/i.test(readable)) {
    return "Part " + String(index + 1).padStart(2, "0");
  }

  return readable
    .split(" ")
    .map((word) => word.length < 3 ? word.toUpperCase() : word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function describeRawNode(record) {
  if (record.rawName) return "GLB node: " + record.rawName;
  return "Unnamed mesh node · index " + String(record.index + 1).padStart(2, "0");
}

function createThreeScene() {
  scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x171510, 3.8, 9.5);

  camera = new THREE.PerspectiveCamera(34, 1, 0.01, 100);
  camera.position.set(0.8, 0.18, 1.5);

  const hemisphere = new THREE.HemisphereLight(0xf1e4ce, 0x38291c, 2.15);
  scene.add(hemisphere);

  const keyLight = new THREE.DirectionalLight(0xffe1b6, 3.0);
  keyLight.position.set(1.7, 2.1, 2.8);
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0xa8b7c8, 1.25);
  fillLight.position.set(-2.1, 0.7, 1.4);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(0xd49b58, 2.0);
  rimLight.position.set(-0.7, 1.8, -2.4);
  scene.add(rimLight);

  renderer = new THREE.WebGLRenderer({
    alpha: true,
    antialias: !LOW_POWER_MODE,
    powerPreference: "low-power"
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, RENDER_PIXEL_RATIO_CAP));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.setClearColor(0x000000, 0);
  renderer.domElement.setAttribute("aria-label", "Three-dimensional violin model. Click a component to inspect it; drag to rotate and scroll to zoom.");
  renderer.domElement.title = "Click a visible component to inspect it · Drag to rotate · Scroll to zoom";
  renderer.domElement.addEventListener("pointerdown", beginComponentPointerPick);
  renderer.domElement.addEventListener("pointermove", moveGizmoPointerMove);
  renderer.domElement.addEventListener("pointerup", finishComponentPointerPick);
  renderer.domElement.addEventListener("pointercancel", cancelComponentPointerPick);
  viewer.prepend(renderer.domElement);

  labelRenderer = new CSS2DRenderer();
  labelRenderer.setSize(viewer.clientWidth, viewer.clientHeight);
  labelRenderer.domElement.className = "label-layer";
  labelRenderer.domElement.setAttribute("aria-label", "Interactive component labels");
  viewer.appendChild(labelRenderer.domElement);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.065;
  controls.enablePan = false;
  controls.enableZoom = true;
  controls.rotateSpeed = 0.62;
  controls.zoomSpeed = 0.72;
  controls.minDistance = 0.55;
  controls.maxDistance = 4.2;
  controls.autoRotate = true;
  controls.autoRotateSpeed = 0.32;

  modelWrapper = new THREE.Group();
  modelWrapper.name = "Violin presentation wrapper";
  scene.add(modelWrapper);

  resizeObserver = new ResizeObserver(resizeRenderer);
  resizeObserver.observe(viewer);
  window.addEventListener("resize", resizeRenderer, { passive: true });
  resizeRenderer();
}


function getMoveGizmoHandleAtPoint(clientX, clientY) {
  if (!moveGizmoEnabled || !moveGizmoGroup?.visible || !camera || !renderer) return null;
  const rect = renderer.domElement.getBoundingClientRect();
  if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) return null;
  componentPickNdc.set(
    ((clientX - rect.left) / rect.width) * 2 - 1,
    -((clientY - rect.top) / rect.height) * 2 + 1
  );
  moveGizmoRaycaster.setFromCamera(componentPickNdc, camera);
  const hits = moveGizmoRaycaster.intersectObjects(moveGizmoHandles, false);
  return hits[0]?.object || null;
}

function getWorldAxisDragParameter(clientX, clientY, origin, axis) {
  const rect = renderer.domElement.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return null;
  componentPickNdc.set(
    ((clientX - rect.left) / rect.width) * 2 - 1,
    -((clientY - rect.top) / rect.height) * 2 + 1
  );
  moveGizmoRaycaster.setFromCamera(componentPickNdc, camera);
  const ray = moveGizmoRaycaster.ray;
  const fromOrigin = ray.origin.clone().sub(origin);
  const rayAxisDot = ray.direction.dot(axis);
  const denominator = 1 - rayAxisDot * rayAxisDot;
  if (denominator < 0.025) return null;
  return (axis.dot(fromOrigin) - rayAxisDot * ray.direction.dot(fromOrigin)) / denominator;
}

function beginMoveGizmoDrag(event) {
  const handle = getMoveGizmoHandleAtPoint(event.clientX, event.clientY);
  if (!handle || !selectedCandidateRegionId || !isMoveGizmoReady()) return false;
  const axisId = handle.userData.moveAxis;
  const axis = MOVE_AXIS_DIRECTIONS[axisId];
  const motion = getSelectedRegionMotion();
  if (!axis || !motion) return false;
  const origin = moveGizmoGroup.position.clone();
  const startParameter = getWorldAxisDragParameter(event.clientX, event.clientY, origin, axis);
  if (startParameter === null) {
    setStatus(axisId.toUpperCase() + " AXIS · CHANGE VIEW ANGLE", "ready");
    return false;
  }
  const offsetKey = "offset" + axisId.toUpperCase();
  const layoutUnit = motion.explodedPosition.length() * getExplosionLayoutScale();
  const savedAutoRotate = controls.autoRotate;
  const savedDamping = controls.enableDamping;
  controls.autoRotate = false;
  controls.enableDamping = false;
  controls.update();
  moveGizmoDrag = {
    pointerId: event.pointerId,
    axisId,
    axis: axis.clone(),
    motion,
    origin,
    startParameter,
    startOffset: motion.tuning[offsetKey] || 0,
    startGroupPosition: motion.group.position.clone(),
    layoutUnit: Math.max(0.0001, layoutUnit),
    savedAutoRotate,
    savedDamping
  };
  componentPointerDown = null;
  renderer.domElement.classList.add("is-moving-component");
  renderer.domElement.setPointerCapture?.(event.pointerId);
  event.preventDefault();
  event.stopImmediatePropagation();
  setStatus("MOVE · " + axisId.toUpperCase() + " AXIS", "ready");
  return true;
}

function updateMoveGizmoAxisReadout(motion) {
  for (const axisId of ["x", "y", "z"]) {
    const key = "offset" + axisId.toUpperCase();
    const value = motion.tuning[key] || 0;
    motionAxisInputs[axisId].value = String(value);
    motionAxisValues[axisId].value = (value > 0 ? "+" : "") + value.toFixed(2);
  }
}

function moveGizmoPointerMove(event) {
  if (!moveGizmoDrag || moveGizmoDrag.pointerId !== event.pointerId) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const drag = moveGizmoDrag;
  const currentParameter = getWorldAxisDragParameter(
    event.clientX, event.clientY, drag.origin, drag.axis
  );
  if (currentParameter === null) return;
  const worldDelta = currentParameter - drag.startParameter;
  const rawValue = drag.startOffset + worldDelta / drag.layoutUnit;
  const value = clamp(Math.round(rawValue / 0.05) * 0.05, -1.25, 1.25);
  const actualDelta = (value - drag.startOffset) * drag.layoutUnit;
  const key = "offset" + drag.axisId.toUpperCase();
  drag.motion.tuning[key] = Number(value.toFixed(2));
  drag.motion.tuning.presetId = "custom";
  componentTuningOverrides.set(drag.motion.region.id, { ...drag.motion.tuning });
  drag.motion.group.position.copy(drag.startGroupPosition).addScaledVector(drag.axis, actualDelta);
  moveGizmoGroup.position.copy(drag.origin).addScaledVector(drag.axis, actualDelta);
  updateMoveGizmoAxisReadout(drag.motion);
}

function finishMoveGizmoDrag(event, cancelled = false) {
  if (!moveGizmoDrag || (event && moveGizmoDrag.pointerId !== event.pointerId)) return false;
  const drag = moveGizmoDrag;
  moveGizmoDrag = null;
  renderer.domElement.classList.remove("is-moving-component");
  if (drag.motion && regionMotionGroups.includes(drag.motion)) {
    drag.motion.group.position.copy(getRegionExplosionTarget(drag.motion));
    if (moveGizmoGroup) positionMoveGizmo(drag.motion);
    syncMotionTuningControls(drag.motion.region.id);
  }
  controls.enableDamping = drag.savedDamping;
  controls.autoRotate = drag.savedAutoRotate;
  controls.enabled = true;
  if (event) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (renderer.domElement.hasPointerCapture?.(event.pointerId)) {
      renderer.domElement.releasePointerCapture(event.pointerId);
    }
  }
  setStatus(cancelled ? "MOVE CANCELLED · LAST POSITION KEPT" : "PART POSITION UPDATED · " + drag.axisId.toUpperCase(), "ready");
  return true;
}

function beginComponentPointerPick(event) {
  if (event.button !== 0) return;
  if (beginMoveGizmoDrag(event)) return;
  componentPointerDown = { pointerId: event.pointerId, x: event.clientX, y: event.clientY };
}

function cancelComponentPointerPick(event) {
  if (finishMoveGizmoDrag(event, true)) return;
  if (!componentPointerDown || componentPointerDown.pointerId === event.pointerId) {
    componentPointerDown = null;
  }
}

function getCandidateRegionAtPoint(clientX, clientY) {
  if (!renderer || !camera || !modelScene) return null;
  const rect = renderer.domElement.getBoundingClientRect();
  if (clientX < rect.left || clientX > rect.right || clientY < rect.top ||
      clientY > rect.bottom || rect.width <= 0 || rect.height <= 0) return null;

  componentPickNdc.set(
    ((clientX - rect.left) / rect.width) * 2 - 1,
    -((clientY - rect.top) / rect.height) * 2 + 1
  );
  componentPickRaycaster.setFromCamera(componentPickNdc, camera);
  scene.updateMatrixWorld(true);
  modelScene.updateMatrixWorld(true);

  const targets = [];
  if (candidateAssemblyReady) {
    for (const motion of regionMotionGroups) {
      if (!motion.group.visible) continue;
      motion.group.traverse((object) => {
        if (object.isMesh && object.visible) targets.push(object);
      });
    }
  } else {
    for (const record of partRecords) {
      if (record.mesh?.visible) targets.push(record.mesh);
    }
  }

  const intersections = componentPickRaycaster.intersectObjects(targets, false);
  if (!intersections.length) return null;
  if (!candidateAssemblyReady) {
    if (!buildCandidateAssembly()) return null;
    return getCandidateRegionAtPoint(clientX, clientY);
  }

  for (const intersection of intersections) {
    let current = intersection.object;
    while (current && !current.userData?.regionId) current = current.parent;
    const regionId = current?.userData?.regionId;
    if (!regionId) continue;
    const motion = regionMotionGroups.find((item) => item.region.id === regionId);
    if (motion?.group.visible) return motion;
  }
  return null;
}

function finishComponentPointerPick(event) {
  if (finishMoveGizmoDrag(event)) return;
  const start = componentPointerDown;
  componentPointerDown = null;
  if (!start || start.pointerId !== event.pointerId) return;
  if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > 7) return;
  const motion = getCandidateRegionAtPoint(event.clientX, event.clientY);
  if (!motion) return;
  if (comparisonModeActive) {
    const wasSelected = comparedRegionIds.has(motion.region.id);
    const wasFull = comparedRegionIds.size >= COMPARISON_LIMIT;
    selectCandidateRegion(motion.region, motion.region.button);
    if (wasFull && !wasSelected) return;
    setStatus("COMPARE PICK · " + motion.region.label.toUpperCase() +
      " · " + comparedRegionIds.size + "/" + COMPARISON_LIMIT, "ready");
    return;
  }
  selectCandidateRegion(motion.region, motion.region.button);
  setStatus("VIEWPORT PICK · " + motion.region.label.toUpperCase(), "ready");
}

function resizeRenderer() {
  if (!renderer || !camera || !viewer) return;
  const width = Math.max(1, viewer.clientWidth);
  const height = Math.max(1, viewer.clientHeight);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, RENDER_PIXEL_RATIO_CAP));
  renderer.setSize(width, height, false);
  labelRenderer.setSize(width, height);
  if (explodedCameraFramed) frameExplodedAssembly();
  else if (focusedRegionId) focusSelectedComponent();
  else if (modelRadius > 0.01) fitCamera(false);
}

function fitCamera(resetTarget) {
  if (!camera || !controls || !modelWrapper) return;
  const portraitFactor = camera.aspect < 0.78 ? 1.16 : 1;
  const distance = Math.max(1.45, modelRadius * 4.25 * portraitFactor);
  const direction = new THREE.Vector3(1, 0.18, 0.4).normalize();
  defaultCameraPosition.copy(direction.multiplyScalar(distance));
  defaultTarget.set(0, 0, 0);

  if (resetTarget !== false) {
    camera.position.copy(defaultCameraPosition);
    controls.target.copy(defaultTarget);
    controls.update();
  }

  controls.minDistance = Math.max(0.42, modelRadius * 1.35);
  controls.maxDistance = Math.max(2.5, modelRadius * 9.5);
}

function getMeshCenter(mesh) {
  mesh.geometry.computeBoundingBox();
  const center = mesh.geometry.boundingBox.getCenter(new THREE.Vector3());
  return mesh.localToWorld(center);
}

function getExplodeOffset(mesh, worldCenter, fullCenter, index, modelSize, meshCount) {
  let direction = worldCenter.clone().sub(fullCenter);
  if (direction.lengthSq() < 0.0001) {
    const angle = (index / Math.max(1, meshCount)) * Math.PI * 2;
    direction.set(Math.cos(angle), ((index % 3) - 1) * 0.22, Math.sin(angle));
  }
  direction.normalize();

  const distance = clamp(modelSize * 0.23, 0.075, 0.22) * (0.82 + (index % 4) * 0.07);
  const parent = mesh.parent;
  const localCenter = parent.worldToLocal(worldCenter.clone());
  const expandedWorld = worldCenter.clone().add(direction.multiplyScalar(distance));
  const localExpanded = parent.worldToLocal(expandedWorld);
  return localExpanded.sub(localCenter);
}

function addPartMarker(record) {
  const marker = document.createElement("button");
  marker.type = "button";
  marker.className = "model-pin";
  marker.textContent = String(record.index + 1).padStart(2, "0");
  marker.title = record.label + " · " + describeRawNode(record);
  marker.setAttribute("aria-label", "Select " + record.label);
  marker.addEventListener("click", (event) => {
    event.stopPropagation();
    selectPart(record);
  });

  const markerObject = new CSS2DObject(marker);
  record.mesh.geometry.computeBoundingBox();
  markerObject.position.copy(record.mesh.geometry.boundingBox.getCenter(new THREE.Vector3()));
  markerObject.position.y += Math.max(0.006, modelRadius * 0.014);
  record.mesh.add(markerObject);
  record.marker = marker;
  record.markerObject = markerObject;
}

function getTriangleCount(geometry) {
  const vertexCount = geometry.index?.count ?? geometry.attributes.position?.count ?? 0;
  return Math.floor(vertexCount / 3);
}

function analyseGeometryIslands(geometry) {
  const position = geometry.attributes.position;
  const index = geometry.index;
  if (!position || !index) {
    return { connected: false, islandCount: null, largest: [] };
  }

  const vertexCount = position.count;
  const indices = index.array;
  const parent = new Uint32Array(vertexCount);
  const rank = new Uint8Array(vertexCount);

  for (let i = 0; i < vertexCount; i++) parent[i] = i;

  function find(value) {
    let root = value;
    while (parent[root] !== root) {
      parent[root] = parent[parent[root]];
      root = parent[root];
    }
    while (parent[value] !== value) {
      const next = parent[value];
      parent[value] = root;
      value = next;
    }
    return root;
  }

  function union(left, right) {
    let rootLeft = find(left);
    let rootRight = find(right);
    if (rootLeft === rootRight) return;
    if (rank[rootLeft] < rank[rootRight]) {
      const swap = rootLeft;
      rootLeft = rootRight;
      rootRight = swap;
    }
    parent[rootRight] = rootLeft;
    if (rank[rootLeft] === rank[rootRight]) rank[rootLeft]++;
  }

  for (let i = 0; i + 2 < indices.length; i += 3) {
    union(indices[i], indices[i + 1]);
    union(indices[i + 1], indices[i + 2]);
  }

  const vertexCounts = new Map();
  const vertexRoots = new Uint32Array(vertexCount);
  for (let i = 0; i < vertexCount; i++) {
    const root = find(i);
    vertexRoots[i] = root;
    vertexCounts.set(root, (vertexCounts.get(root) || 0) + 1);
  }

  const triangleCounts = new Map();
  for (let i = 0; i + 2 < indices.length; i += 3) {
    const root = find(indices[i]);
    triangleCounts.set(root, (triangleCounts.get(root) || 0) + 1);
  }

  const vertexBounds = new Map();
  for (let i = 0; i < vertexCount; i++) {
    const root = vertexRoots[i];
    let bounds = vertexBounds.get(root);
    const x = position.getX(i);
    const y = position.getY(i);
    const z = position.getZ(i);
    if (!bounds) {
      bounds = { min: [x, y, z], max: [x, y, z] };
      vertexBounds.set(root, bounds);
    } else {
      bounds.min[0] = Math.min(bounds.min[0], x);
      bounds.min[1] = Math.min(bounds.min[1], y);
      bounds.min[2] = Math.min(bounds.min[2], z);
      bounds.max[0] = Math.max(bounds.max[0], x);
      bounds.max[1] = Math.max(bounds.max[1], y);
      bounds.max[2] = Math.max(bounds.max[2], z);
    }
  }

  const faceRoots = new Int32Array(indices.length / 3);
  const largest = [...triangleCounts.entries()]
    .map(([root, triangles]) => ({
      root,
      triangles,
      vertices: vertexCounts.get(root) || 0,
      bounds: vertexBounds.get(root) || null
    }))
    .sort((a, b) => b.triangles - a.triangles)
    .slice(0, 80);

  for (let face = 0; face < faceRoots.length; face++) {
    faceRoots[face] = find(indices[face * 3]);
  }

  return {
    connected: true,
    islandCount: triangleCounts.size,
    largest,
    faceRoots
  };
}

function collectParts(root) {
  const meshes = [];
  const allNodes = [];
  const bounds = new THREE.Box3().setFromObject(root);
  const fullCenter = bounds.getCenter(new THREE.Vector3());
  const size = bounds.getSize(new THREE.Vector3());
  const modelSize = Math.max(size.x, size.y, size.z, 0.2);
  let boneCount = 0;
  let groupCount = 0;
  let skinnedMeshCount = 0;
  let triangleCount = 0;

  root.traverse((object) => {
    if (object !== root) allNodes.push(object);
    if (object.isBone) boneCount++;
    if (object.isGroup) groupCount++;
    if (object.isSkinnedMesh) skinnedMeshCount++;

    if (object.isMesh && object.geometry) {
      meshes.push(object);
      triangleCount += getTriangleCount(object.geometry);
    }
  });

  partRecords = meshes.map((mesh, index) => {
    mesh.geometry.computeBoundingBox();
    const rawName = mesh.name || mesh.parent?.name || "";
    const worldCenter = getMeshCenter(mesh);
    const basePosition = mesh.position.clone();
    const explodeOffset = getExplodeOffset(mesh, worldCenter, fullCenter, index, modelSize, meshes.length);

    const record = {
      index,
      mesh,
      rawName,
      nodePath: getObjectPath(mesh, root),
      label: prettyNodeName(rawName, index),
      triangleCount: getTriangleCount(mesh.geometry),
      geometryIslands: analyseGeometryIslands(mesh.geometry),
      materialCount: Array.isArray(mesh.material) ? mesh.material.length : 1,
      worldCenter,
      basePosition,
      explodedPosition: basePosition.clone().add(explodeOffset),
      originalMaterial: mesh.material,
      highlightMaterial: null,
      marker: null,
      row: null
    };

    addPartMarker(record);
    return record;
  });

  return {
    bounds,
    size,
    nodeCount: allNodes.length,
    meshCount: meshes.length,
    boneCount,
    groupCount,
    skinnedMeshCount,
    triangleCount,
    allNodes
  };
}

function getObjectPath(object, root) {
  const path = [];
  let current = object;
  while (current && current !== root) {
    path.unshift(current.name || "[" + current.type + "]");
    current = current.parent;
  }
  return path.join(" / ");
}


function readAttributeComponent(attribute, index, component) {
  if (!attribute || component >= attribute.itemSize) return 0;
  if (component === 0) return attribute.getX(index);
  if (component === 1) return attribute.getY(index);
  if (component === 2) return attribute.getZ(index);
  if (component === 3) return attribute.getW(index);
  return 0;
}

function inspectSkinnedMesh(mesh) {
  const geometry = mesh.geometry;
  const position = geometry?.getAttribute("position");
  const skinIndex = geometry?.getAttribute("skinIndex") || geometry?.getAttribute("JOINTS_0");
  const skinWeight = geometry?.getAttribute("skinWeight") || geometry?.getAttribute("WEIGHTS_0");
  const bones = Array.isArray(mesh.skeleton?.bones) ? mesh.skeleton.bones : [];
  const attributesMatch = Boolean(
    position && skinIndex && skinWeight &&
    skinIndex.itemSize >= 4 && skinWeight.itemSize >= 4 &&
    skinIndex.count === position.count && skinWeight.count === position.count
  );
  let weightedVertices = 0;
  let invalidWeightSumVertices = 0;
  let outOfRangeJointInfluences = 0;

  if (attributesMatch) {
    for (let vertex = 0; vertex < position.count; vertex++) {
      let sum = 0;
      let hasInfluence = false;
      for (let component = 0; component < 4; component++) {
        const weight = readAttributeComponent(skinWeight, vertex, component);
        const joint = readAttributeComponent(skinIndex, vertex, component);
        if (!Number.isFinite(weight) || weight < -0.0001) {
          invalidWeightSumVertices++;
          continue;
        }
        sum += weight;
        if (weight > 0.0001) {
          hasInfluence = true;
          if (!Number.isFinite(joint) || joint < 0 || Math.floor(joint) !== joint || joint >= bones.length) {
            outOfRangeJointInfluences++;
          }
        }
      }
      if (hasInfluence) {
        weightedVertices++;
        if (Math.abs(sum - 1) > 0.05) invalidWeightSumVertices++;
      }
    }
  }

  return {
    name: mesh.name || "(unnamed skinned mesh)",
    nodePath: mesh.name || "(unnamed)",
    vertexCount: position?.count || 0,
    skeletonBoneCount: bones.length,
    hasSkinIndex: Boolean(skinIndex),
    hasSkinWeight: Boolean(skinWeight),
    attributesMatch,
    weightedVertices,
    invalidWeightSumVertices,
    outOfRangeJointInfluences,
    usable: Boolean(
      attributesMatch && bones.length > 0 && weightedVertices > 0 &&
      outOfRangeJointInfluences === 0
    )
  };
}

function collectRigReadiness(root, measured, clips) {
  const meshes = [];
  const bones = [];
  const namedBowMeshes = [];
  const morphTargetNames = new Set();
  let morphTargetCount = 0;
  let meshesWithMorphTargets = 0;
  let meshesWithSkinAttributes = 0;

  root.traverse((object) => {
    if (object.isBone) bones.push(object);
    if (!object.isMesh || !object.geometry) return;

    meshes.push(object);
    const geometry = object.geometry;
    const attributes = geometry.attributes || {};
    if (attributes.skinIndex || attributes.JOINTS_0 || attributes.skinWeight || attributes.WEIGHTS_0) {
      meshesWithSkinAttributes++;
    }

    const morphAttributes = geometry.morphAttributes || {};
    let meshMorphCount = 0;
    for (const [attributeName, targets] of Object.entries(morphAttributes)) {
      if (!Array.isArray(targets)) continue;
      meshMorphCount += targets.length;
      targets.forEach((target, index) => {
        const name = geometry.morphTargetDictionary
          ? Object.keys(geometry.morphTargetDictionary).find((key) => geometry.morphTargetDictionary[key] === index)
          : null;
        morphTargetNames.add(name || attributeName + " " + (index + 1));
      });
    }
    morphTargetCount += meshMorphCount;
    if (meshMorphCount) meshesWithMorphTargets++;

    const namePath = getObjectPath(object, root) || object.name || "";
    if (/\bbow\b/i.test(namePath)) {
      namedBowMeshes.push({ name: object.name || "(unnamed)", nodePath: namePath });
    }
  });

  const skinnedMeshes = meshes.filter((mesh) => mesh.isSkinnedMesh).map(inspectSkinnedMesh);
  const usableSkinMeshes = skinnedMeshes.filter((mesh) => mesh.usable);
  const skeletonBoneCount = new Set(
    meshes.filter((mesh) => mesh.isSkinnedMesh)
      .flatMap((mesh) => Array.isArray(mesh.skeleton?.bones) ? mesh.skeleton.bones : [])
  ).size;
  const animationClips = (Array.isArray(clips) ? clips : []).map((clip, index) => {
    const tracks = Array.isArray(clip.tracks) ? clip.tracks : [];
    const boneTracks = tracks.filter((track) =>
      /(?:^|\.)bones\[[^\]]+\]\.(?:position|quaternion|scale)/i.test(track.name || "")
    );
    return {
      name: clip.name || "Animation " + (index + 1),
      durationSeconds: Number.isFinite(clip.duration) ? Number(clip.duration.toFixed(3)) : null,
      trackCount: tracks.length,
      boneTargetTrackCount: boneTracks.length,
      trackNameSamples: tracks.slice(0, 8).map((track) => track.name)
    };
  });

  const hasUsableSkinBinding = usableSkinMeshes.length > 0;
  const checks = [
    {
      id: "skinned-mesh",
      label: "Skinned mesh",
      value: skinnedMeshes.length ? skinnedMeshes.length + " found" : "None found",
      state: skinnedMeshes.length ? "pass" : "fail",
      detail: skinnedMeshes.length
        ? skinnedMeshes.map((mesh) => mesh.name).join(", ")
        : "No Three.js SkinnedMesh objects were created from this file."
    },
    {
      id: "joint-weights",
      label: "Joint + weight bindings",
      value: usableSkinMeshes.length + " / " + skinnedMeshes.length + " usable",
      state: hasUsableSkinBinding ? "pass" : "fail",
      detail: hasUsableSkinBinding
        ? usableSkinMeshes.reduce((sum, mesh) => sum + mesh.weightedVertices, 0).toLocaleString() + " vertices have non-zero joint weights."
        : "No skinned mesh has matching skinIndex / skinWeight attributes, non-zero vertex weights, and in-range joint references. These are the runtime equivalents of glTF JOINTS_0 / WEIGHTS_0."
    },
    {
      id: "bone-hierarchy",
      label: "Bone hierarchy",
      value: measured.boneCount + " scene bones",
      state: measured.boneCount ? "pass" : "fail",
      detail: skeletonBoneCount
        ? skeletonBoneCount + " bones are referenced by one or more skinned-mesh skeletons."
        : "Scene nodes named like an armature are not sufficient; no skinned-mesh skeleton references these bones."
    },
    {
      id: "animation-clips",
      label: "Embedded animation",
      value: animationClips.length + " clips",
      state: animationClips.length ? "pass" : "warn",
      detail: animationClips.length
        ? animationClips.map((clip) => clip.name + " · " + clip.trackCount + " tracks · " + clip.boneTargetTrackCount + " explicit bone tracks").join("; ")
        : "No animation clips are embedded. A valid weighted rig could still be animated by custom bone controls, but clips are not supplied."
    },
    {
      id: "morph-targets",
      label: "Morph targets",
      value: morphTargetCount + " targets",
      state: morphTargetCount ? "pass" : "warn",
      detail: meshesWithMorphTargets
        ? meshesWithMorphTargets + " meshes expose morph targets: " + [...morphTargetNames].slice(0, 8).join(", ")
        : "No morph targets found. They are optional and do not replace a skeletal rig for finger, arm, or bow motion."
    },
    {
      id: "bow-mesh",
      label: "Named bow mesh",
      value: namedBowMeshes.length ? namedBowMeshes.length + " found" : "Not found",
      state: namedBowMeshes.length ? "pass" : "warn",
      detail: namedBowMeshes.length
        ? namedBowMeshes.map((item) => item.nodePath).join("; ")
        : "No mesh node name contains “bow”. The bow may be combined into another mesh or named differently; confirm visually before assigning it a control."
    }
  ];

  return {
    schema: "violin-prince-rig-readiness",
    version: 1,
    model: {
      name: root.name || "Imported model",
      nodeCount: measured.nodeCount,
      meshCount: measured.meshCount,
      triangleCount: measured.triangleCount,
      boneNodeCount: measured.boneCount
    },
    summary: {
      skinReady: hasUsableSkinBinding,
      label: hasUsableSkinBinding ? "SKINNED MESH STRUCTURE FOUND" : "STATIC / NON-SKINNED MODEL",
      note: hasUsableSkinBinding
        ? "Usable skin weights and joint references are present. This confirms structural skinning data only; an animator still needs to verify the skeleton hierarchy, influence quality, hand controls, and bow linkage."
        : "This model cannot drive natural finger, arm, or bow articulation through a skeleton as loaded. The current Part in / Part out and exploded motions are presentation transforms, not skeletal animation. Import a replacement GLB with a skinned mesh and valid JOINTS_0 / WEIGHTS_0 bindings."
    },
    metrics: {
      skinnedMeshCount: skinnedMeshes.length,
      usableSkinnedMeshCount: usableSkinMeshes.length,
      meshesWithSkinAttributes,
      skeletonBoneCount,
      animationClipCount: animationClips.length,
      morphTargetCount,
      meshesWithMorphTargets,
      namedBowMeshCount: namedBowMeshes.length
    },
    checks,
    skinnedMeshes,
    namedBowMeshes,
    animationClips,
    morphTargetNames: [...morphTargetNames],
    interpretation: "Automated structural inspection only. It does not certify deformation quality, anatomical correctness, hand/finger rigging, bow grip, or mechanical articulation. A visual animator review remains required."
  };
}

function renderRigReadinessAudit(root, measured, clips) {
  lastRigReadinessReport = {
    ...collectRigReadiness(root, measured, clips),
    exportedAt: new Date().toISOString()
  };
  rigReadinessStatus.textContent = lastRigReadinessReport.summary.label;
  rigReadinessStatus.dataset.state = lastRigReadinessReport.summary.skinReady ? "pass" : "fail";
  rigReadinessGrid.replaceChildren();

  for (const check of lastRigReadinessReport.checks) {
    const card = document.createElement("article");
    card.className = "rig-check is-" + check.state;

    const heading = document.createElement("div");
    heading.className = "rig-check-heading";
    const label = document.createElement("strong");
    label.textContent = check.label;
    const value = document.createElement("span");
    value.textContent = check.value;
    heading.append(label, value);

    const detail = document.createElement("p");
    detail.textContent = check.detail;
    card.append(heading, detail);
    rigReadinessGrid.appendChild(card);
  }

  rigReadinessNote.textContent = lastRigReadinessReport.summary.note;
  rigReadinessExportButton.disabled = false;
}

function exportRigReadinessReport() {
  if (!lastRigReadinessReport) return;
  const payload = {
    ...lastRigReadinessReport,
    exportedAt: new Date().toISOString()
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "violin-prince-rig-readiness.json";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
  rigReadinessNote.textContent = "Rig-readiness JSON exported locally. The report contains structural inspection only; it does not upload the model.";
}

function renderHierarchyReport(root, measured) {
  const lines = [];
  const maxLines = 220;

  root.traverse((object) => {
    if (lines.length >= maxLines) return;

    let depth = 0;
    let current = object.parent;
    while (current && current !== root.parent) {
      depth++;
      if (current === root) break;
      current = current.parent;
    }

    const flags = [];
    if (object.isMesh) {
      flags.push(getTriangleCount(object.geometry) + " tris");
      flags.push((Array.isArray(object.material) ? object.material.length : 1) + " mat");
    }
    if (object.isSkinnedMesh) flags.push("skinned");
    if (object.isBone) flags.push("bone");
    if (object.isGroup) flags.push("group");
    if (object.children?.length) flags.push(object.children.length + " children");

    const name = object.name || "(unnamed)";
    const suffix = flags.length ? "  [" + flags.join(" · ") + "]" : "";
    lines.push("  ".repeat(Math.max(0, depth)) + object.type + "  " + name + suffix);
  });

  if (measured.nodeCount + 1 > maxLines) {
    lines.push("… " + (measured.nodeCount + 1 - maxLines) + " more scene nodes omitted from this compact report");
  }

  hierarchyReport.textContent = lines.join("\n");
}

function renderAnimationControls(clips) {
  animationClips.replaceChildren();

  if (!clips.length || !modelMixer) {
    const note = document.createElement("span");
    note.className = "panel-intro";
    note.textContent = "No animation clips are embedded in this model.";
    animationClips.appendChild(note);
    return;
  }

  const stopButton = document.createElement("button");
  stopButton.type = "button";
  stopButton.className = "animation-clip-button";
  stopButton.textContent = "Stop clips";
  stopButton.addEventListener("click", () => {
    modelMixer?.stopAllAction();
    activeAnimationAction = null;
    animationClips.querySelectorAll(".animation-clip-button").forEach((button) => {
      button.classList.remove("is-active");
    });
    setStatus("MODEL READY", "ready");
  });
  animationClips.appendChild(stopButton);

  clips.forEach((clip, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "animation-clip-button";
    button.textContent = (clip.name || "Animation " + (index + 1)) + " · " + clip.duration.toFixed(1) + "s";
    button.title = "Play embedded animation clip: " + (clip.name || "Animation " + (index + 1));
    button.addEventListener("click", () => {
      if (!modelMixer) return;
      modelMixer.stopAllAction();
      activeAnimationAction = modelMixer.clipAction(clip);
      activeAnimationAction.reset();
      activeAnimationAction.setLoop(THREE.LoopRepeat, Infinity);
      activeAnimationAction.play();

      animationClips.querySelectorAll(".animation-clip-button").forEach((item) => {
        item.classList.toggle("is-active", item === button);
      });
      setStatus("PLAYING · " + (clip.name || "ANIMATION " + (index + 1)), "ready");
    });
    animationClips.appendChild(button);
  });
}

function createGeometryFromVertexIndices(sourceGeometry, vertexIndices) {
  if (!vertexIndices.length) return null;
  const geometry = new THREE.BufferGeometry();

  for (const [name, attribute] of Object.entries(sourceGeometry.attributes)) {
    if (attribute.isInterleavedBufferAttribute) {
      throw new Error("Interleaved vertex attributes are not supported by the candidate splitter.");
    }

    const ArrayType = attribute.array.constructor;
    const output = new ArrayType(vertexIndices.length * attribute.itemSize);

    for (let i = 0; i < vertexIndices.length; i++) {
      const sourceOffset = vertexIndices[i] * attribute.itemSize;
      const targetOffset = i * attribute.itemSize;
      for (let component = 0; component < attribute.itemSize; component++) {
        output[targetOffset + component] = attribute.array[sourceOffset + component];
      }
    }

    geometry.setAttribute(
      name,
      new THREE.BufferAttribute(output, attribute.itemSize, attribute.normalized)
    );
  }

  if (!geometry.attributes.position) {
    geometry.dispose();
    throw new Error("A separated geometry group has no position attribute.");
  }

  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  return geometry;
}

function candidateRegionAssignments() {
  const rootAssignments = partRecords.map(() => new Map());

  for (const region of candidateRegions) {
    if (region.unclassified) continue;

    for (const member of region.members) {
      const record = partRecords[member.meshIndex];
      if (!record?.geometryIslands?.largest) {
        throw new Error("Missing source mesh for region " + region.label);
      }

      for (const rank of member.ranks) {
        const island = record.geometryIslands.largest[rank - 1];
        if (!island) {
          throw new Error("Missing topology island " + rank + " for " + region.label);
        }
        if (rootAssignments[member.meshIndex].has(island.root)) {
          throw new Error("A topology island was assigned to more than one candidate region.");
        }
        rootAssignments[member.meshIndex].set(island.root, region.id);
      }
    }
  }

  return rootAssignments;
}

function createRegionPivot(group) {
  group.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(group);
  if (bounds.isEmpty()) throw new Error("Cannot create an animation pivot for an empty component.");

  const pivotCenter = bounds.getCenter(new THREE.Vector3());
  group.worldToLocal(pivotCenter);

  const pivot = new THREE.Group();
  pivot.name = "Animation pivot · " + group.name;
  pivot.position.copy(pivotCenter);

  // Re-parent every separated mesh without changing its assembled world transform.
  // The inverse center translation makes the new pivot rotate around the component itself.
  const inverseCenter = new THREE.Matrix4().makeTranslation(
    -pivotCenter.x,
    -pivotCenter.y,
    -pivotCenter.z
  );

  for (const child of [...group.children]) {
    const originalMatrix = child.matrix.clone();
    group.remove(child);
    child.matrix.copy(inverseCenter).multiply(originalMatrix);
    child.matrixWorldNeedsUpdate = true;
    pivot.add(child);
  }

  group.add(pivot);
  group.updateMatrixWorld(true);
  return pivot;
}

function createRegionLabel(region, group) {
  if (region.unclassified) return null;

  const anchor = document.createElement("div");
  anchor.className = "model-pin-region-anchor";
  anchor.style.pointerEvents = "none";
  const leader = document.createElement("span");
  leader.className = "model-pin-region-leader";
  leader.setAttribute("aria-hidden", "true");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "model-pin model-pin-region";
  anchor.append(leader, button);
  button.textContent = region.shortLabel;
  button.style.setProperty("--layout-offset-x", "0px");
  button.style.setProperty("--layout-offset-y", "0px");
  button.setAttribute("aria-label", "Select " + region.label);
  button.style.opacity = "0";
  button.style.pointerEvents = "none";
  button.tabIndex = -1;
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    selectCandidateRegion(region, region.button || button);
  });

  const bounds = new THREE.Box3().setFromObject(group);
  if (bounds.isEmpty()) return null;

  const center = bounds.getCenter(new THREE.Vector3());
  group.worldToLocal(center);
  const marker = new CSS2DObject(anchor);
  marker.position.copy(center);
  if (region.labelOffset) {
    marker.position.add(new THREE.Vector3(...region.labelOffset));
  }
  group.add(marker);
  region.labelElement = button;
  region.labelAnchorElement = anchor;
  region.labelLeaderElement = leader;
  region.labelObject = marker;
  return marker;
}

function updateCandidateLabelLayout() {
  if (!candidateAssemblyReady || !camera || !viewer.clientWidth || !viewer.clientHeight) return;

  const width = viewer.clientWidth;
  const height = viewer.clientHeight;
  const projectedItems = [];
  const worldPosition = new THREE.Vector3();

  for (const motion of regionMotionGroups) {
    const region = motion.region;
    const label = region.labelElement;
    const marker = region.labelObject;
    if (!label || !marker || Number.parseFloat(label.style.opacity || "0") < 0.08) continue;

    marker.getWorldPosition(worldPosition);
    const projected = worldPosition.clone().project(camera);
    const inDepth = projected.z >= -1 && projected.z <= 1;
    const x = (projected.x * 0.5 + 0.5) * width;
    const y = (-projected.y * 0.5 + 0.5) * height;
    const measured = label.getBoundingClientRect();
    const labelWidth = Math.max(42, measured.width || label.textContent.length * 5.8 + 20);
    const labelHeight = Math.max(20, measured.height || 24);

    region.labelAnchorElement.style.visibility = inDepth ? "visible" : "hidden";
    if (!inDepth) continue;

    projectedItems.push({
      region,
      label,
      x,
      y,
      width: labelWidth,
      height: labelHeight,
      priority: region.id === selectedCandidateRegionId ? -1 : candidateRegions.indexOf(region)
    });
  }

  projectedItems.sort((a, b) => a.priority - b.priority);
  const placed = [];
  const angles = LABEL_LAYOUT_ANGLES;
  const rings = LABEL_LAYOUT_RINGS;

  for (const item of projectedItems) {
    let best = null;
    for (const angle of angles) {
      const dxUnit = Math.cos(angle);
      const dyUnit = Math.sin(angle);
      const edgeDistance = Math.abs(dxUnit) * item.width * 0.5 + Math.abs(dyUnit) * item.height * 0.5 + 18;

      for (const ring of rings) {
        const distance = edgeDistance + ring;
        const dx = dxUnit * distance;
        const dy = dyUnit * distance;
        const collisionGap = 4;
        const safeX = clamp(item.x + dx, item.width * 0.5 + 8, width - item.width * 0.5 - 8);
        const safeY = clamp(item.y + dy, item.height * 0.5 + 8, height - item.height * 0.5 - 8);
        const placedDx = safeX - item.x;
        const placedDy = safeY - item.y;
        const left = safeX - item.width * 0.5 - collisionGap;
        const right = safeX + item.width * 0.5 + collisionGap;
        const top = safeY - item.height * 0.5 - collisionGap;
        const bottom = safeY + item.height * 0.5 + collisionGap;
        const overflow = Math.max(0, 8 - left) + Math.max(0, right - (width - 8)) +
          Math.max(0, 8 - top) + Math.max(0, bottom - (height - 8));
        let overlapArea = 0;
        for (const other of placed) {
          const overlapWidth = Math.max(0, Math.min(right, other.right) - Math.max(left, other.left));
          const overlapHeight = Math.max(0, Math.min(bottom, other.bottom) - Math.max(top, other.top));
          overlapArea += overlapWidth * overlapHeight;
        }
        let anchorHits = 0;
        for (const other of projectedItems) {
          if (other === item) continue;
          if (other.x >= left - 5 && other.x <= right + 5 && other.y >= top - 5 && other.y <= bottom + 5) anchorHits += 1;
        }
        const score = overlapArea * 800 + (overlapArea > 0 ? 5000 : 0) + overflow * 220 + anchorHits * 700 + ring * 0.18 + distance * 0.035;
        if (!best || score < best.score) {
          best = { dx: placedDx, dy: placedDy, score, left, right, top, bottom };
        }
      }
    }

    if (!best) continue;
    item.label.style.setProperty("--layout-offset-x", best.dx.toFixed(1) + "px");
    item.label.style.setProperty("--layout-offset-y", best.dy.toFixed(1) + "px");
    const distance = Math.hypot(best.dx, best.dy);
    const angle = Math.atan2(best.dy, best.dx);
    const unitX = Math.abs(Math.cos(angle));
    const unitY = Math.abs(Math.sin(angle));
    const labelEdge = unitX * item.width * 0.5 + unitY * item.height * 0.5;
    const leaderLength = Math.max(0, distance - labelEdge - 3);
    item.region.labelAnchorElement.style.setProperty("--leader-angle", angle.toFixed(4) + "rad");
    item.region.labelAnchorElement.style.setProperty("--leader-length", leaderLength.toFixed(1) + "px");
    item.region.labelLeaderElement.style.opacity = item.label.style.opacity || "0";
    placed.push(best);
  }
}

function buildCandidateAssembly() {
  if (candidateAssemblyReady) return true;

  const expectedSignature = [
    { triangles: 116821, islands: 581 },
    { triangles: 473, islands: 9 }
  ];

  if (partRecords.length !== expectedSignature.length) {
    setStatus("COMPONENT MAP DOES NOT MATCH THIS GLB", "error");
    return false;
  }

  for (let i = 0; i < expectedSignature.length; i++) {
    const record = partRecords[i];
    const expected = expectedSignature[i];
    if (
      record.triangleCount !== expected.triangles ||
      record.geometryIslands.islandCount !== expected.islands ||
      record.mesh.isSkinnedMesh ||
      Object.values(record.mesh.geometry.morphAttributes || {}).some((items) => items.length)
    ) {
      setStatus("COMPONENT SPLIT REQUIRES THE INSPECTED STATIC GLB", "error");
      return false;
    }
    if (!record.mesh.geometry.index) {
      setStatus("COMPONENT SPLIT REQUIRES INDEXED GEOMETRY", "error");
      return false;
    }
  }

  clearGeometryIslandSelection();
  clearCandidateRegionHighlight();
  if (selectedRecord) selectedRecord.row?.classList.remove("is-selected");
  for (const record of partRecords) clearHighlight(record);
  selectedRecord = null;
  selectedPart.querySelector(".selected-index").textContent = "—";
  selectedPart.querySelector(".selected-copy strong").textContent = "No component selected";
  selectedPart.querySelector(".selected-copy small").textContent =
    "Select a candidate group or topology island to inspect it.";

  const plans = [];
  const generatedGeometries = [];
  const createdRegionGroups = [];

  try {
    const rootAssignments = candidateRegionAssignments();

    for (let meshIndex = 0; meshIndex < partRecords.length; meshIndex++) {
      const record = partRecords[meshIndex];
      const sourceGeometry = record.mesh.geometry;
      const indexArray = sourceGeometry.index.array;
      const faceRoots = record.geometryIslands.faceRoots;
      const faceBuckets = new Map(candidateRegions.map((region) => [region.id, []]));
      const assignedRoots = rootAssignments[meshIndex];

      for (let face = 0; face < faceRoots.length; face++) {
        const regionId = assignedRoots.get(faceRoots[face]) || "unclassified";
        const bucket = faceBuckets.get(regionId);
        if (!bucket) throw new Error("Unknown candidate region " + regionId);
        const offset = face * 3;
        bucket.push(indexArray[offset], indexArray[offset + 1], indexArray[offset + 2]);
      }

      const regionCounts = new Map();
      const regionGeometries = new Map();

      for (const region of candidateRegions) {
        const vertices = faceBuckets.get(region.id);
        const triangles = vertices.length / 3;
        regionCounts.set(region.id, triangles);

        if (triangles > 0) {
          const geometry = createGeometryFromVertexIndices(sourceGeometry, vertices);
          generatedGeometries.push(geometry);
          regionGeometries.set(region.id, geometry);
        }
      }

      plans.push({ record, regionCounts, regionGeometries, sourceGeometry });
    }

    for (const region of candidateRegions) {
      const actual = plans.reduce(
        (sum, plan) => sum + (plan.regionCounts.get(region.id) || 0),
        0
      );
      if (actual !== region.expectedTriangles) {
        throw new Error(
          region.label + " triangle audit failed. Expected " +
          region.expectedTriangles + ", found " + actual + "."
        );
      }
    }

    const totalActual = plans.reduce(
      (sum, plan) => sum + [...plan.regionCounts.values()].reduce((a, b) => a + b, 0),
      0
    );
    if (totalActual !== 117294) {
      throw new Error("Component split coverage failed. Expected 117294 triangles, found " + totalActual + ".");
    }

    modelScene.updateMatrixWorld(true);
    const modelInverse = modelScene.matrixWorld.clone().invert();
    const newRegionGroups = new Map();

    for (const region of candidateRegions) {
      const group = new THREE.Group();
      group.name = "Candidate component · " + region.label;
      group.userData.regionId = region.id;
      modelScene.add(group);
      createdRegionGroups.push(group);
      newRegionGroups.set(region.id, group);
    }

    for (const plan of plans) {
      const { record, regionGeometries } = plan;
      record.originalGeometry = plan.sourceGeometry;
      record.regionMeshes = new Map();
      record.regionByRoot = rootAssignments[record.index];

      record.mesh.updateWorldMatrix(true, false);
      const relativeMatrix = modelInverse.clone().multiply(record.mesh.matrixWorld.clone());

      for (const [regionId, geometry] of regionGeometries) {
        const region = candidateRegions.find((item) => item.id === regionId);
        const mesh = new THREE.Mesh(geometry, record.originalMaterial || record.mesh.material);
        mesh.name = region.label + " · " + (record.rawName || "source mesh " + (record.index + 1));
        mesh.castShadow = record.mesh.castShadow;
        mesh.receiveShadow = record.mesh.receiveShadow;
        mesh.frustumCulled = record.mesh.frustumCulled;
        mesh.renderOrder = record.mesh.renderOrder;
        mesh.matrixAutoUpdate = false;
        mesh.matrix.copy(relativeMatrix);
        mesh.matrixWorldNeedsUpdate = true;

        newRegionGroups.get(regionId).add(mesh);
        record.regionMeshes.set(regionId, mesh);
      }

      if (record.marker) {
        record.mesh.remove(record.markerObject);
        record.marker.remove();
        record.marker = null;
        record.markerObject = null;
      }
      record.mesh.visible = false;
    }

    const explosionDistance = clamp(modelRadius * 0.72, 0.22, 0.38);
    // Directions are authored for a readable three-quarter exploded drawing:
    // large plates separate laterally, the neck/scroll rise, and small hardware
    // fans around the pegbox rather than collapsing into one screen-space cluster.
    const directions = {
      "top-plate": [0.12, 0.16, 1],
      "back-plate": [-0.12, 0.16, -1],
      ribs: [0.12, -1, 0.12],
      neck: [1, 0.62, 0.08],
      "string-1": [-0.5, 0, 1],
      "string-2": [-1, 0, -0.15],
      "string-3": [1, 0, 0.15],
      "string-4": [0.5, 0, -1],
      scroll: [-0.2, 1, 0.85],
      "peg-a": [-0.55, 0.72, 1],
      "peg-b": [-0.55, -0.34, 1],
      "peg-c": [0.55, 0.72, -1],
      "peg-d": [0.55, -0.34, -1],
      bridge: [0.24, -1, 0.2],
      "tailpiece-fittings": [0.9, -0.62, -0.72],
      tailpiece: [-0.35, -1, 0.68],
      unclassified: [-1, -0.72, 0.88]
    };
    const spacingScale = {
      "top-plate": 1.55, "back-plate": 1.55, ribs: 1.4, neck: 1.25,
      "string-1": 1.35, "string-2": 1.25, "string-3": 1.25, "string-4": 1.35,
      scroll: 1.2, "peg-a": 1.4, "peg-b": 1.4, "peg-c": 1.4, "peg-d": 1.4,
      bridge: 1.35, "tailpiece-fittings": 1.4, tailpiece: 1.35, unclassified: 1.2
    };

    const animationProfiles = {
      "top-plate": { enterDelay: 0, exitDelay: 1280, duration: 820, enterOffset: 2.15, exitOffset: 2.25, arc: [0.08, 0.34, -0.12], enterRotation: [0.025, -0.16, 0.045], exitRotation: [-0.035, 0.2, -0.055] },
      "back-plate": { enterDelay: 90, exitDelay: 1190, duration: 820, enterOffset: 2.1, exitOffset: 2.2, arc: [-0.08, -0.3, 0.14], enterRotation: [-0.025, 0.14, -0.035], exitRotation: [0.035, -0.18, 0.05] },
      ribs: { enterDelay: 180, exitDelay: 1100, duration: 660, enterOffset: 2.05, exitOffset: 2.2, arc: [0.2, 0.08, 0.28], enterRotation: [0.11, 0.025, 0.08], exitRotation: [-0.13, -0.02, -0.1] },
      neck: { enterDelay: 260, exitDelay: 1020, duration: 760, enterOffset: 2.2, exitOffset: 2.3, arc: [0.22, 0.1, 0.12], enterRotation: [0.04, -0.035, 0.075], exitRotation: [-0.06, 0.045, -0.09] },
      "string-1": { enterDelay: 360, exitDelay: 840, duration: 540, enterOffset: 2.25, exitOffset: 2.35, arc: [-0.1, 0.035, 0.08], enterRotation: [0.012, -0.025, 0.018], exitRotation: [-0.015, 0.03, -0.02] },
      "string-2": { enterDelay: 430, exitDelay: 770, duration: 560, enterOffset: 2.2, exitOffset: 2.3, arc: [-0.04, 0.025, 0.12], enterRotation: [0.01, -0.018, 0.012], exitRotation: [-0.012, 0.022, -0.015] },
      "string-3": { enterDelay: 500, exitDelay: 700, duration: 580, enterOffset: 2.15, exitOffset: 2.25, arc: [0.04, -0.025, -0.12], enterRotation: [-0.01, 0.018, -0.012], exitRotation: [0.012, -0.022, 0.015] },
      "string-4": { enterDelay: 570, exitDelay: 630, duration: 600, enterOffset: 2.1, exitOffset: 2.2, arc: [0.1, -0.035, -0.08], enterRotation: [-0.012, 0.025, -0.018], exitRotation: [0.015, -0.03, 0.02] },
      scroll: { enterDelay: 670, exitDelay: 560, duration: 700, enterOffset: 2.3, exitOffset: 2.4, arc: [0.16, 0.18, 0.1], enterRotation: [0.12, -0.14, 0.08], exitRotation: [-0.15, 0.18, -0.1] },
      "peg-a": { enterDelay: 760, exitDelay: 490, duration: 580, enterOffset: 2.35, exitOffset: 2.45, arc: [-0.14, 0.1, -0.18], enterRotation: [0.08, -0.1, 0.12], exitRotation: [-0.1, 0.13, -0.15] },
      "peg-b": { enterDelay: 820, exitDelay: 430, duration: 600, enterOffset: 2.3, exitOffset: 2.4, arc: [-0.12, -0.08, 0.18], enterRotation: [-0.07, 0.1, -0.11], exitRotation: [0.09, -0.13, 0.14] },
      "peg-c": { enterDelay: 880, exitDelay: 370, duration: 620, enterOffset: 2.25, exitOffset: 2.35, arc: [0.12, 0.1, 0.18], enterRotation: [0.07, 0.11, 0.1], exitRotation: [-0.09, -0.14, -0.13] },
      "peg-d": { enterDelay: 940, exitDelay: 310, duration: 640, enterOffset: 2.2, exitOffset: 2.3, arc: [0.14, -0.08, -0.18], enterRotation: [-0.08, -0.1, 0.12], exitRotation: [0.1, 0.13, -0.15] },
      bridge: { enterDelay: 1040, exitDelay: 220, duration: 660, enterOffset: 2.15, exitOffset: 2.25, arc: [-0.18, 0.14, 0.04], enterRotation: [0.1, -0.06, 0.06], exitRotation: [-0.13, 0.08, -0.08] },
      "tailpiece-fittings": { enterDelay: 1120, exitDelay: 140, duration: 540, enterOffset: 2.1, exitOffset: 2.2, arc: [0.15, -0.08, -0.14], enterRotation: [-0.08, 0.12, 0.06], exitRotation: [0.1, -0.15, -0.08] },
      tailpiece: { enterDelay: 1200, exitDelay: 70, duration: 680, enterOffset: 2.05, exitOffset: 2.15, arc: [0.12, -0.22, 0.08], enterRotation: [0.09, 0.12, -0.06], exitRotation: [-0.12, -0.16, 0.08] },
      unclassified: { enterDelay: 1280, exitDelay: 0, duration: 520, enterOffset: 2, exitOffset: 2.1, arc: [-0.1, -0.12, 0.18], enterRotation: [0.045, -0.055, 0.065], exitRotation: [-0.06, 0.075, -0.085] }
    };

    regionMotionGroups = [];
    for (const region of candidateRegions) {
      const group = newRegionGroups.get(region.id);
      group.updateMatrixWorld(true);

      const direction = new THREE.Vector3(...directions[region.id]).normalize();
      const pivot = createRegionPivot(group);
      const motion = {
        region,
        group,
        pivot,
        basePosition: group.position.clone(),
        explodedPosition: direction.multiplyScalar(explosionDistance * (spacingScale[region.id] || 1)),
        animation: animationProfiles[region.id] || {
          enterDelay: 0, exitDelay: 0, duration: 650, enterOffset: 2.1, exitOffset: 2.2,
          arc: [0, 0.12, 0], enterRotation: [0, 0, 0], exitRotation: [0, 0, 0]
        },
        tuning: getComponentTuning(region.id)
      };
      group.userData.basePosition = motion.basePosition.clone();
      group.userData.explodedPosition = motion.explodedPosition.clone();
      regionMotionGroups.push(motion);
      createRegionLabel(region, group);
    }

    candidateAssemblyReady = true;
    initializeCreatorReview();
    viewer.classList.add("is-component-pick-ready");
    if (selectedCandidateRegionId) syncMotionTuningControls(selectedCandidateRegionId);
    sceneAudit.open = true;
    partsIntro.textContent = "Click any visible component in the 3D view, its callout label, or its name below to select it. Then Focus, Isolate, or adjust its independent exploded position and motion.";
    setStatus("CANDIDATE COMPONENTS READY · 17 GROUPS", "ready");
    return true;
  } catch (error) {
    for (const group of createdRegionGroups) {
      group.parent?.remove(group);
      for (const object of group.children) {
        if (object.isCSS2DObject) object.element?.remove();
      }
    }
    for (const geometry of generatedGeometries) geometry.dispose();
    for (const region of candidateRegions) {
      region.labelAnchorElement?.remove();
      region.labelElement?.remove();
      region.labelAnchorElement = null;
      region.labelElement = null;
      region.labelLeaderElement = null;
      region.labelObject = null;
      region.button?.classList.remove("is-active");
    }
    for (const record of partRecords) {
      if (record.marker) {
        record.mesh.remove(record.markerObject);
        record.marker.remove();
      }
      record.mesh.visible = true;
      record.marker = null;
      record.markerObject = null;
      record.originalGeometry = null;
      record.regionMeshes = null;
      record.regionByRoot = null;
    }
    for (const record of partRecords) addPartMarker(record);
    candidateAssemblyReady = false;
    regionMotionGroups = [];
    console.error("Candidate component assembly failed:", error);
    setStatus("COMPONENT SPLIT FAILED · ORIGINAL MODEL PRESERVED", "error");
    return false;
  }
}

function clearCandidateRegionHighlight() {
  for (const entry of activeComponentHighlights) {
    entry.mesh.material = entry.original;
    if (Array.isArray(entry.highlight)) {
      entry.highlight.forEach((material) => material.dispose());
    } else {
      entry.highlight.dispose();
    }
  }
  activeComponentHighlights = [];
}

function highlightComponentMesh(mesh, color = 0x176b62) {
  if (!mesh?.material) return;
  const original = mesh.material;
  const cloneOne = (material) => {
    const clone = material.clone();
    if (clone.emissive) {
      clone.emissive.set(color);
      clone.emissiveIntensity = 0.65;
    }
    return clone;
  };
  const highlight = Array.isArray(original) ? original.map(cloneOne) : cloneOne(original);
  mesh.material = highlight;
  activeComponentHighlights.push({ mesh, original, highlight });
}

function highlightCandidateRegions(regionIds) {
  clearCandidateRegionHighlight();
  regionIds.forEach((regionId, index) => {
    const motion = regionMotionGroups.find((entry) => entry.region.id === regionId);
    if (!motion) return;
    const color = COMPARISON_COLORS[index % COMPARISON_COLORS.length];
    motion.group.traverse((object) => {
      if (object.isMesh) highlightComponentMesh(object, color);
    });
  });
}

function highlightCandidateRegion(regionId) {
  highlightCandidateRegions([regionId]);
}

function clearGeometryIslandSelection() {
  for (const entry of activeIslandOverlays) {
    entry.parent.remove(entry.object);
    entry.object.geometry.dispose();
    entry.object.material.dispose();
  }
  activeIslandOverlays = [];
  activeIslandButton?.classList.remove("is-active");
  activeIslandButton = null;
}

function buildIslandOverlay(record, island) {
  const source = record.originalGeometry || record.mesh.geometry;
  const sourcePositions = source.attributes.position;
  const sourceNormals = source.attributes.normal;
  const sourceIndices = source.index.array;
  const faceRoots = record.geometryIslands.faceRoots;
  const positions = new Float32Array(island.triangles * 9);
  const normals = sourceNormals ? new Float32Array(island.triangles * 9) : null;
  let cursor = 0;

  for (let face = 0; face < faceRoots.length; face++) {
    if (faceRoots[face] !== island.root) continue;
    const offset = face * 3;
    for (let corner = 0; corner < 3; corner++) {
      const vertex = sourceIndices[offset + corner];
      positions[cursor] = sourcePositions.getX(vertex);
      positions[cursor + 1] = sourcePositions.getY(vertex);
      positions[cursor + 2] = sourcePositions.getZ(vertex);
      if (normals) {
        normals[cursor] = sourceNormals.getX(vertex);
        normals[cursor + 1] = sourceNormals.getY(vertex);
        normals[cursor + 2] = sourceNormals.getZ(vertex);
      }
      cursor += 3;
    }
  }

  if (!cursor) return null;

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions.subarray(0, cursor), 3));
  if (normals) {
    geometry.setAttribute("normal", new THREE.BufferAttribute(normals.subarray(0, cursor), 3));
  } else {
    geometry.computeVertexNormals();
  }
  geometry.computeBoundingSphere();

  const material = new THREE.MeshBasicMaterial({
    color: 0x69e0d1,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.9,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -1
  });

  const overlay = new THREE.Mesh(geometry, material);
  overlay.name = "Topology island " + String(island.rank).padStart(2, "0");
  overlay.renderOrder = 10;
  overlay.frustumCulled = false;
  return overlay;
}

function attachIslandOverlay(record, island) {
  const overlay = buildIslandOverlay(record, island);
  if (!overlay) return false;
  const regionId = record.regionByRoot?.get(island.root);
  const parent = candidateAssemblyReady
    ? (record.regionMeshes?.get(regionId || "unclassified") || record.mesh)
    : record.mesh;
  parent.add(overlay);
  activeIslandOverlays.push({ parent, object: overlay });
  return true;
}

function getComponentTuning(regionId) {
  const stored = componentTuningOverrides.get(regionId);
  return stored ? { ...DEFAULT_COMPONENT_TUNING, ...stored } : { ...DEFAULT_COMPONENT_TUNING };
}

function getExplosionLayoutScale() {
  return EXPLOSION_LAYOUT_PRESETS[explosionLayoutPreset]?.scale || 1;
}

function getRegionExplosionTarget(motion) {
  const layoutScale = getExplosionLayoutScale();
  const target = motion.basePosition.clone().addScaledVector(
    motion.explodedPosition,
    motion.tuning.separation * layoutScale
  );
  const offsetUnit = motion.explodedPosition.length() * layoutScale;
  target.x += motion.tuning.offsetX * offsetUnit;
  target.y += motion.tuning.offsetY * offsetUnit;
  target.z += motion.tuning.offsetZ * offsetUnit;
  return target;
}

function isExplodedCompositionActive() {
  return explodedViewRequested || explodedCameraFramed || explodeButton.classList.contains("is-active");
}

function queueRegionSeparationTransition(motion, duration = 520) {
  regionSeparationTransitions.set(motion.region.id, {
    from: motion.group.position.clone(),
    to: getRegionExplosionTarget(motion),
    startedAt: performance.now(),
    duration: prefersReducedMotion() ? 1 : duration
  });
}

function syncExplosionLayoutControls() {
  const preset = EXPLOSION_LAYOUT_PRESETS[explosionLayoutPreset] || EXPLOSION_LAYOUT_PRESETS.studio;
  explosionLayoutName.value = preset.label.toUpperCase();
  explosionLayoutButtons.forEach((button) => {
    const active = button.dataset.explosionLayout === explosionLayoutPreset;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
}

function applyExplosionLayoutPreset(presetId) {
  const preset = EXPLOSION_LAYOUT_PRESETS[presetId];
  if (!preset) return;
  explosionLayoutPreset = presetId;
  syncExplosionLayoutControls();

  if (candidateAssemblyReady && isExplodedCompositionActive()) {
    explosionMotion.active = false;
    componentSequenceMotion = null;
    regionSeparationTransitions.clear();
    for (const motion of regionMotionGroups) queueRegionSeparationTransition(motion, 620);
    reframeAfterSeparation = true;
    setStatus("LAYOUT · " + preset.label.toUpperCase(), "ready");
  } else {
    setStatus("LAYOUT SAVED · NEXT EXPLODE", "ready");
  }
}

function getStyledArc(baseArc, styleId) {
  const style = MOTION_PATH_STYLES[styleId] || MOTION_PATH_STYLES.profile;
  return new THREE.Vector3(...baseArc)
    .multiplyScalar(style.arcScale)
    .add(new THREE.Vector3(...style.arcOffset));
}

function getStyledRotation(baseRotation, styleId, rotationMultiplier = 1) {
  const style = MOTION_PATH_STYLES[styleId] || MOTION_PATH_STYLES.profile;
  return new THREE.Vector3(...baseRotation)
    .multiplyScalar(style.rotationScale)
    .add(new THREE.Vector3(...style.rotationOffset))
    .multiplyScalar(rotationMultiplier);
}

function updateSelectedMotionPath(direction, styleId) {
  if (!selectedCandidateRegionId || !MOTION_PATH_STYLES[styleId]) return;
  const key = direction === "enter" ? "enterStyle" : "exitStyle";
  const tuning = getComponentTuning(selectedCandidateRegionId);
  tuning[key] = styleId;
  componentTuningOverrides.set(selectedCandidateRegionId, tuning);
  const motion = regionMotionGroups.find((item) => item.region.id === selectedCandidateRegionId);
  if (motion) motion.tuning = { ...tuning };
  syncMotionTuningControls(selectedCandidateRegionId);
  setStatus((direction === "enter" ? "ENTRANCE" : "EXIT") + " PATH · " +
    MOTION_PATH_STYLES[styleId].label.toUpperCase(), "ready");
}

function updateSelectedLabelMotion(direction, styleId) {
  if (!selectedCandidateRegionId || !LABEL_MOTION_STYLES[styleId]) return;
  const key = direction === "enter" ? "labelEnterStyle" : "labelExitStyle";
  const tuning = getComponentTuning(selectedCandidateRegionId);
  tuning[key] = styleId;
  componentTuningOverrides.set(selectedCandidateRegionId, tuning);
  const motion = regionMotionGroups.find((item) => item.region.id === selectedCandidateRegionId);
  if (motion) motion.tuning = { ...tuning };
  syncMotionTuningControls(selectedCandidateRegionId);
  setStatus("LABEL " + (direction === "enter" ? "IN" : "OUT") + " · " +
    styleId.toUpperCase(), "ready");
}

function syncMotionTuningControls(regionId = null) {
  const enabled = Boolean(regionId);
  const values = enabled ? getComponentTuning(regionId) : DEFAULT_COMPONENT_TUNING;
  motionSeparationInput.value = String(values.separation);
  motionSeparationValue.value = values.separation.toFixed(2) + "×";
  syncComponentFocusControls(regionId);
  for (const axis of ["x", "y", "z"]) {
    const value = values["offset" + axis.toUpperCase()] || 0;
    motionAxisInputs[axis].value = String(value);
    motionAxisValues[axis].value = (value > 0 ? "+" : "") + value.toFixed(2);
    motionAxisInputs[axis].disabled = !enabled;
  }
  motionDistanceInput.value = String(values.distance);
  motionRotationInput.value = String(values.rotation);
  motionSpeedInput.value = String(values.speed);
  motionDistanceValue.value = values.distance.toFixed(2) + "×";
  motionRotationValue.value = values.rotation.toFixed(2) + "×";
  motionSpeedValue.value = values.speed.toFixed(2) + "×";
  motionSeparationInput.disabled = !enabled;
  motionDistanceInput.disabled = !enabled;
  motionRotationInput.disabled = !enabled;
  motionSpeedInput.disabled = !enabled;
  motionResetButton.disabled = !enabled;
  motionPresetName.value = MOTION_PRESETS[values.presetId]?.label || "Custom";
  motionPresetButtons.forEach((button) => {
    const isActive = button.dataset.motionPreset === values.presetId;
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-pressed", String(isActive));
    button.disabled = !enabled;
  });
  motionPathInputs.enter.value = values.enterStyle || "profile";
  motionPathInputs.exit.value = values.exitStyle || "profile";
  motionPathInputs.enter.disabled = !enabled;
  motionPathInputs.exit.disabled = !enabled;
  motionLabelInputs.enter.value = values.labelEnterStyle || "rise";
  motionLabelInputs.exit.value = values.labelExitStyle || "focus";
  motionLabelInputs.enter.disabled = !enabled;
  motionLabelInputs.exit.disabled = !enabled;
  motionTuning.setAttribute("aria-label", enabled
    ? "Motion settings for " + regionId
    : "Select a candidate component to edit its motion settings");
  syncComponentTimelineControls(regionId);
}

function getComponentTimeline(regionId) {
  const motion = regionMotionGroups.find((item) => item.region.id === regionId);
  const duration = motion?.animation.duration || 650;
  return {
    enterDelay: 0,
    enterDuration: duration,
    holdDuration: 800,
    exitDelay: 0,
    exitDuration: duration,
    ...(componentTimelineOverrides.get(regionId) || {})
  };
}

function syncComponentTimelineControls(regionId = null) {
  const enabled = Boolean(regionId);
  const values = enabled ? getComponentTimeline(regionId) : {
    enterDelay: 0, enterDuration: 650, holdDuration: 800, exitDelay: 0, exitDuration: 650
  };
  for (const [key, input] of Object.entries(timelineInputs)) {
    input.value = String(values[key]);
    input.disabled = !enabled;
  }
  const cycleDuration = values.enterDelay + values.enterDuration +
    values.holdDuration + values.exitDelay + values.exitDuration;
  timelineTotal.value = (cycleDuration / 1000).toFixed(2) + "s CYCLE";
  timelinePreviewButton.disabled = !enabled;
}

function updateSelectedTimeline(key, rawValue) {
  if (!selectedCandidateRegionId || !Object.hasOwn(timelineInputs, key)) return;
  const input = timelineInputs[key];
  const numeric = Number(rawValue);
  if (!Number.isFinite(numeric)) return;
  const min = Number(input.min);
  const max = Number(input.max);
  const step = Number(input.step) || 1;
  const value = clamp(Math.round(numeric / step) * step, min, max);
  const overrides = { ...(componentTimelineOverrides.get(selectedCandidateRegionId) || {}), [key]: value };
  componentTimelineOverrides.set(selectedCandidateRegionId, overrides);
  syncComponentTimelineControls(selectedCandidateRegionId);
  setStatus("TIMELINE UPDATED · NEXT PREVIEW", "ready");
}

function previewSelectedTimeline() {
  if (!selectedCandidateRegionId) return;
  if (!candidateAssemblyReady && !buildCandidateAssembly()) return;
  syncMotionTuningControls(selectedCandidateRegionId);
  const timeline = getComponentTimeline(selectedCandidateRegionId);
  playComponentSequence("enter", selectedCandidateRegionId, {
    cycle: {
      holdDuration: timeline.holdDuration,
      exitDelay: timeline.exitDelay,
      exitDuration: timeline.exitDuration
    }
  });
}

function updateSelectedMotionTuning(key, rawValue) {
  if (!selectedCandidateRegionId) return;
  const limits = { separation: [0.45, 1.9], offsetX: [-1.25, 1.25], offsetY: [-1.25, 1.25], offsetZ: [-1.25, 1.25], distance: [0.5, 2.75], rotation: [0, 2.5], speed: [0.5, 2] };
  const range = limits[key];
  if (!range) return;
  const value = clamp(Number(rawValue), range[0], range[1]);
  const tuning = getComponentTuning(selectedCandidateRegionId);
  tuning[key] = value;
  tuning.presetId = "custom";
  tuning.arc = 1;
  componentTuningOverrides.set(selectedCandidateRegionId, tuning);
  const motion = regionMotionGroups.find((item) => item.region.id === selectedCandidateRegionId);
  if (motion) motion.tuning = { ...tuning };
  syncMotionTuningControls(selectedCandidateRegionId);
  if (["separation", "offsetX", "offsetY", "offsetZ"].includes(key) && motion && isExplodedCompositionActive()) {
    explosionMotion.active = false;
    componentSequenceMotion = null;
    regionSeparationTransitions.clear();
    queueRegionSeparationTransition(motion);
    reframeAfterSeparation = true;
    setStatus(key === "separation" ? "PART SEPARATION · LIVE" : "AXIS OFFSET · LIVE", "ready");
  } else {
    setStatus(key === "separation" ? "PART SPACING SAVED · NEXT EXPLODE" : "MOTION SETTINGS SAVED · NEXT MOVEMENT", "ready");
  }
}

function applySelectedMotionPreset(presetId) {
  if (!selectedCandidateRegionId) return;
  const preset = MOTION_PRESETS[presetId];
  if (!preset) return;
  const tuning = { ...getComponentTuning(selectedCandidateRegionId), ...preset, presetId };
  delete tuning.label;
  componentTuningOverrides.set(selectedCandidateRegionId, tuning);
  const motion = regionMotionGroups.find((item) => item.region.id === selectedCandidateRegionId);
  if (motion) motion.tuning = { ...tuning };
  syncMotionTuningControls(selectedCandidateRegionId);
  setStatus("PRESET APPLIED · " + preset.label.toUpperCase(), "ready");
}

function resetSelectedMotionTuning() {
  if (!selectedCandidateRegionId) return;
  componentTuningOverrides.delete(selectedCandidateRegionId);
  componentTimelineOverrides.delete(selectedCandidateRegionId);
  const motion = regionMotionGroups.find((item) => item.region.id === selectedCandidateRegionId);
  if (motion) motion.tuning = { ...DEFAULT_COMPONENT_TUNING };
  syncMotionTuningControls(selectedCandidateRegionId);
  if (motion && isExplodedCompositionActive()) {
    explosionMotion.active = false;
    componentSequenceMotion = null;
    regionSeparationTransitions.clear();
    queueRegionSeparationTransition(motion);
    reframeAfterSeparation = true;
  }
  setStatus("STUDIO + TIMELINE DEFAULTS RESTORED", "ready");
}

function getPresetProgress(progress, mode, presetId) {
  const t = clamp(progress, 0, 1);
  switch (presetId) {
    case "glide":
      return t * t * (3 - 2 * t);
    case "orbit":
      return 0.5 - Math.cos(Math.PI * t) * 0.5;
    case "pulse":
      return mode === "enter"
        ? 1 - Math.pow(1 - t, 4)
        : Math.pow(t, 4);
    case "drift":
      return t * t * t * (t * (t * 6 - 15) + 10);
    case "studio":
    default:
      return mode === "enter" ? easeOutCubic(t) : easeInCubic(t);
  }
}

function selectGeometryIsland(record, island, button) {
  if (comparisonModeActive) setComparisonMode(false);
  clearGeometryIslandSelection();
  clearCandidateRegionHighlight();
  if (selectedRecord) {
    selectedRecord.row?.classList.remove("is-selected");
    clearHighlight(selectedRecord);
  }
  selectedRecord = null;
  selectedCandidateRegionId = null;
  selectedPartInButton.disabled = true;
  selectedPartOutButton.disabled = true;
  selectedFocusButton.disabled = true;
  selectedCameraAngle.disabled = true;
  selectedIsolateButton.disabled = true;
  if (visibilityBeforeIsolation) restoreComponentVisibility();
  syncMotionTuningControls(null);
  if (!attachIslandOverlay(record, island)) return;

  activeIslandButton = button;
  button.classList.add("is-active");

  const dimensions = island.bounds
    ? island.bounds.min.map((value, axis) =>
        (island.bounds.max[axis] - value).toFixed(3)
      ).join(" × ")
    : "bounds unavailable";

  selectedPart.querySelector(".selected-index").textContent =
    String(island.rank).padStart(2, "0");
  selectedPart.querySelector(".selected-copy strong").textContent =
    "Topology island " + String(island.rank).padStart(2, "0");
  selectedPart.querySelector(".selected-copy small").textContent =
    island.triangles.toLocaleString() + " triangles · local span " + dimensions;

  setStatus("ISLAND " + String(island.rank).padStart(2, "0") + " HIGHLIGHTED", "ready");
}

function getSelectedRegionMotion() {
  if (!selectedCandidateRegionId || !candidateAssemblyReady) return null;
  return regionMotionGroups.find((motion) => motion.region.id === selectedCandidateRegionId) || null;
}

function isMoveGizmoReady() {
  return Boolean(
    moveGizmoEnabled && selectedCandidateRegionId && candidateAssemblyReady &&
    isExplodedCompositionActive() && !explosionMotion.active &&
    !componentSequenceMotion && regionSeparationTransitions.size === 0 &&
    !moveGizmoDrag
  );
}

function createMoveGizmo() {
  if (moveGizmoGroup) return moveGizmoGroup;
  moveGizmoGroup = new THREE.Group();
  moveGizmoGroup.name = "World-axis component move handles";
  moveGizmoGroup.renderOrder = 1000;
  const axisStyles = {
    x: { color: 0xd7a66c, label: "X" },
    y: { color: 0x9bd5c7, label: "Y" },
    z: { color: 0x8fb6df, label: "Z" }
  };
  const length = clamp(camera.position.distanceTo(controls.target) * 0.15, 0.22, 0.36);
  const handleRadius = 0.047;
  for (const axisId of ["x", "y", "z"]) {
    const direction = MOVE_AXIS_DIRECTIONS[axisId];
    const style = axisStyles[axisId];
    const end = direction.clone().multiplyScalar(length);
    const lineGeometry = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), end]);
    const lineMaterial = new THREE.LineBasicMaterial({ color: style.color, transparent: true, opacity: 0.9, depthTest: false, depthWrite: false });
    const line = new THREE.Line(lineGeometry, lineMaterial);
    line.renderOrder = 1000;
    moveGizmoGroup.add(line);

    const handleGeometry = new THREE.SphereGeometry(handleRadius, 12, 8);
    const handleMaterial = new THREE.MeshBasicMaterial({ color: style.color, depthTest: false, depthWrite: false });
    const handle = new THREE.Mesh(handleGeometry, handleMaterial);
    handle.position.copy(end);
    handle.userData.moveAxis = axisId;
    handle.renderOrder = 1001;
    moveGizmoGroup.add(handle);
    moveGizmoHandles.push(handle);

    const labelElement = document.createElement("span");
    labelElement.className = "move-axis-label move-axis-label--" + axisId;
    labelElement.textContent = style.label;
    const axisLabel = new CSS2DObject(labelElement);
    axisLabel.position.copy(end).multiplyScalar(1.28);
    axisLabel.renderOrder = 1002;
    moveGizmoGroup.add(axisLabel);
  }
  const center = new THREE.Mesh(
    new THREE.SphereGeometry(0.018, 10, 8),
    new THREE.MeshBasicMaterial({ color: 0xf3eee4, depthTest: false, depthWrite: false })
  );
  center.renderOrder = 1002;
  moveGizmoGroup.add(center);
  moveGizmoGroup.visible = false;
  scene.add(moveGizmoGroup);
  return moveGizmoGroup;
}

function positionMoveGizmo(motion) {
  if (!motion || !moveGizmoGroup) return;
  scene.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(motion.group);
  if (bounds.isEmpty()) return;
  bounds.getCenter(moveGizmoGroup.position);
  if (!moveGizmoReferenceDistance) {
    moveGizmoReferenceDistance = Math.max(0.05, camera.position.distanceTo(moveGizmoGroup.position));
  }
  updateMoveGizmoScale();
  moveGizmoGroup.updateMatrixWorld(true);
}

function updateMoveGizmoScale() {
  if (!moveGizmoGroup || !camera || !moveGizmoReferenceDistance) return;
  const cameraDistance = Math.max(0.025, camera.position.distanceTo(moveGizmoGroup.position));
  const scale = clamp(cameraDistance / moveGizmoReferenceDistance, 0.08, 3.0);
  if (Math.abs(moveGizmoGroup.scale.x - scale) > 0.001) moveGizmoGroup.scale.setScalar(scale);
}

function syncMoveGizmoAvailability(forceReposition = false) {
  const hasSelection = Boolean(!comparisonModeActive && selectedCandidateRegionId && candidateAssemblyReady);
  const exploded = isExplodedCompositionActive();
  if (!hasSelection || !exploded) moveGizmoEnabled = false;

  if (moveGizmoEnabled) {
    const hasMotion = explosionMotion.active || Boolean(componentSequenceMotion) || regionSeparationTransitions.size > 0;
    if (hasMotion) {
      if (moveGizmoGroup?.visible) moveGizmoGroup.visible = false;
      moveGizmoWasReady = false;
    } else {
      createMoveGizmo();
      const becameReady = !moveGizmoWasReady;
      if (forceReposition || becameReady) {
        const motion = getSelectedRegionMotion();
        if (motion) positionMoveGizmo(motion);
      }
      if (!moveGizmoGroup.visible) moveGizmoGroup.visible = true;
      moveGizmoWasReady = true;
    }
  } else {
    if (moveGizmoGroup?.visible) moveGizmoGroup.visible = false;
    moveGizmoWasReady = false;
  }

  const disabled = !(hasSelection && exploded);
  const label = moveGizmoEnabled ? "Hide handles" : "Show handles";
  const pressed = String(moveGizmoEnabled);
  if (moveGizmoToggleButton.disabled !== disabled) moveGizmoToggleButton.disabled = disabled;
  if (moveGizmoToggleButton.textContent !== label) moveGizmoToggleButton.textContent = label;
  if (moveGizmoToggleButton.getAttribute("aria-pressed") !== pressed) moveGizmoToggleButton.setAttribute("aria-pressed", pressed);
  if (viewer.classList.contains("is-move-gizmo-active") !== moveGizmoEnabled) {
    viewer.classList.toggle("is-move-gizmo-active", moveGizmoEnabled);
  }
}

function transitionCameraTo(position, target, targetUp = camera.up, duration = 650) {
  if (!camera || !controls) return;
  controls.autoRotate = false;
  controls.enableDamping = false;
  controls.update();
  cameraTransition = {
    startedAt: performance.now(), duration: prefersReducedMotion() ? 1 : duration,
    fromPosition: camera.position.clone(), toPosition: position.clone(),
    fromTarget: controls.target.clone(), toTarget: target.clone(),
    fromUp: camera.up.clone(), toUp: targetUp.clone()
  };
}

function frameExplodedAssembly() {
  if (!camera || !controls || !regionMotionGroups.length) return;
  focusedRegionId = null;
  const bounds = new THREE.Box3();
  for (const motion of regionMotionGroups) {
    if (motion.group.visible) bounds.expandByObject(motion.group);
  }
  if (bounds.isEmpty()) return;

  const center = bounds.getCenter(new THREE.Vector3());
  const direction = camera.position.clone().sub(controls.target).normalize();
  if (direction.lengthSq() < 0.0001) direction.set(1, 0.18, 0.4).normalize();
  const screenRight = new THREE.Vector3().crossVectors(camera.up, direction).normalize();
  const screenUp = new THREE.Vector3().crossVectors(direction, screenRight).normalize();
  const halfVertical = THREE.MathUtils.degToRad(camera.getEffectiveFOV() * 0.5);
  const halfHorizontal = Math.atan(Math.tan(halfVertical) * Math.max(0.01, camera.aspect));
  let maxHorizontal = 0;
  let maxVertical = 0;
  let maxTowardCamera = 0;
  for (let corner = 0; corner < 8; corner++) {
    const point = new THREE.Vector3(
      corner & 1 ? bounds.max.x : bounds.min.x,
      corner & 2 ? bounds.max.y : bounds.min.y,
      corner & 4 ? bounds.max.z : bounds.min.z
    ).sub(center);
    maxHorizontal = Math.max(maxHorizontal, Math.abs(point.dot(screenRight)));
    maxVertical = Math.max(maxVertical, Math.abs(point.dot(screenUp)));
    maxTowardCamera = Math.max(maxTowardCamera, point.dot(direction));
  }
  const fitMargin = camera.aspect < 0.78 ? 1.16 : 1.12;
  const horizontalDistance = maxTowardCamera + fitMargin * maxHorizontal / Math.max(0.06, Math.tan(halfHorizontal));
  const verticalDistance = maxTowardCamera + fitMargin * maxVertical / Math.max(0.06, Math.tan(halfVertical));
  const distance = Math.max(horizontalDistance, verticalDistance, modelRadius * 3.0);
  const targetPosition = center.clone().addScaledVector(direction, distance);

  transitionCameraTo(targetPosition, center, camera.up, 760);
  controls.minDistance = Math.max(0.025, modelRadius * 0.72);
  controls.maxDistance = Math.max(2.5, distance * 2.8, modelRadius * 18);
  explodedCameraFramed = true;
  setStatus("EXPLODED VIEW · ALL PARTS FRAMED", "ready");
}

function frameAssembledOverview() {
  if (!camera || !controls) return;
  focusedRegionId = null;
  transitionCameraTo(defaultCameraPosition, defaultTarget, new THREE.Vector3(0, 1, 0), 680);
  explodedCameraFramed = false;
  resumeAutoRotateAfterCameraTransition = true;
}

function getComponentFocusDistance(bounds, direction, targetUp) {
  const center = bounds.getCenter(new THREE.Vector3());
  const right = new THREE.Vector3().crossVectors(targetUp, direction).normalize();
  const up = new THREE.Vector3().crossVectors(direction, right).normalize();
  const halfVertical = THREE.MathUtils.degToRad(camera.getEffectiveFOV() * 0.5);
  const halfHorizontal = Math.atan(Math.tan(halfVertical) * Math.max(0.01, camera.aspect));
  let maxHorizontal = 0;
  let maxVertical = 0;
  let maxTowardCamera = 0;

  for (let corner = 0; corner < 8; corner++) {
    const point = new THREE.Vector3(
      corner & 1 ? bounds.max.x : bounds.min.x,
      corner & 2 ? bounds.max.y : bounds.min.y,
      corner & 4 ? bounds.max.z : bounds.min.z
    ).sub(center);
    maxHorizontal = Math.max(maxHorizontal, Math.abs(point.dot(right)));
    maxVertical = Math.max(maxVertical, Math.abs(point.dot(up)));
    maxTowardCamera = Math.max(maxTowardCamera, point.dot(direction));
  }

  const fitMargin = camera.aspect < 0.78 ? 1.2 : 1.12;
  const horizontalDistance = maxTowardCamera +
    fitMargin * maxHorizontal / Math.max(0.06, Math.tan(halfHorizontal));
  const verticalDistance = maxTowardCamera +
    fitMargin * maxVertical / Math.max(0.06, Math.tan(halfVertical));
  const radius = Math.max(bounds.getSize(new THREE.Vector3()).length() * 0.5, 0.018);
  return Math.max(horizontalDistance, verticalDistance, radius * 1.15, 0.04);
}

function syncComponentFocusControls(regionId = null) {
  const enabled = Boolean(regionId);
  const scale = enabled ? (componentFocusScales.get(regionId) || 1) : 1;
  focusZoomInput.value = String(scale);
  focusZoomValue.value = scale.toFixed(2) + "×";
  focusZoomInput.disabled = !enabled;
}

function updateSelectedFocusZoom(rawValue) {
  if (!selectedCandidateRegionId) return;
  const scale = clamp(Number(rawValue), 0.75, 1.65);
  componentFocusScales.set(selectedCandidateRegionId, scale);
  syncComponentFocusControls(selectedCandidateRegionId);
  if (focusedRegionId === selectedCandidateRegionId) focusSelectedComponent();
  else setStatus("FOCUS ZOOM SAVED · NEXT FOCUS", "ready");
}

function focusSelectedComponent() {
  const motion = getSelectedRegionMotion();
  if (!motion || !camera || !controls) return;
  motion.group.updateWorldMatrix(true, true);
  const bounds = new THREE.Box3().setFromObject(motion.group);
  if (bounds.isEmpty()) return;
  const center = bounds.getCenter(new THREE.Vector3());
  const view = selectedCameraAngle.value || "three-quarter";
  const directions = {
    "three-quarter": new THREE.Vector3(1, 0.18, 0.4).normalize(),
    front: new THREE.Vector3(1, 0, 0),
    side: new THREE.Vector3(0, 0, 1),
    back: new THREE.Vector3(-1, 0, 0),
    top: new THREE.Vector3(0, 1, 0)
  };
  const direction = (directions[view] || directions["three-quarter"]).clone();
  const targetUp = view === "top"
    ? new THREE.Vector3(0, 0, -1)
    : new THREE.Vector3(0, 1, 0);
  const fitDistance = getComponentFocusDistance(bounds, direction, targetUp);
  const focusScale = componentFocusScales.get(motion.region.id) || 1;
  const distance = fitDistance / focusScale;
  resumeAutoRotateAfterCameraTransition = false;
  focusedRegionId = motion.region.id;
  transitionCameraTo(center.clone().addScaledVector(direction, distance), center, targetUp, 620);
  controls.minDistance = Math.max(0.012, fitDistance / 2.2);
  controls.maxDistance = Math.max(2.5, distance * 8, modelRadius * 18);
  setStatus("FOCUS · " + motion.region.label.toUpperCase() + " · " + view.replace("-", " ").toUpperCase(), "ready");
}

function isolateSelectedComponent() {
  const motion = getSelectedRegionMotion();
  if (!motion || !candidateAssemblyReady || isolatedRegionId === motion.region.id) return;
  if (visibilityBeforeIsolation) restoreComponentVisibility();
  visibilityBeforeIsolation = new Map(regionMotionGroups.map((item) => [item.region.id, item.group.visible]));
  for (const item of regionMotionGroups) item.group.visible = item.region.id === motion.region.id;
  isolatedRegionId = motion.region.id;
  selectedIsolateButton.textContent = "Isolated";
  selectedIsolateButton.setAttribute("aria-pressed", "true");
  selectedRestoreButton.disabled = false;
  setStatus("SOLO VIEW · " + motion.region.label.toUpperCase(), "ready");
}

function restoreComponentVisibility() {
  if (!visibilityBeforeIsolation) return;
  for (const item of regionMotionGroups) {
    if (visibilityBeforeIsolation.has(item.region.id)) item.group.visible = visibilityBeforeIsolation.get(item.region.id);
  }
  visibilityBeforeIsolation = null;
  isolatedRegionId = null;
  selectedIsolateButton.textContent = "Isolate";
  selectedIsolateButton.setAttribute("aria-pressed", "false");
  selectedRestoreButton.disabled = true;
  setStatus("ALL COMPONENTS RESTORED", "ready");
}

function comparisonColor(index) {
  return "#" + COMPARISON_COLORS[index % COMPARISON_COLORS.length].toString(16).padStart(6, "0");
}

function buildComparisonChoices() {
  compareCandidates.replaceChildren();
  for (const region of candidateRegions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "compare-candidate-button";
    button.dataset.regionId = region.id;
    button.setAttribute("aria-pressed", "false");
    button.title = region.note + " · " + region.confidence;
    const check = document.createElement("span");
    check.className = "compare-candidate-check";
    check.textContent = "✓";
    const name = document.createElement("span");
    name.className = "compare-candidate-name";
    name.textContent = region.label;
    const count = document.createElement("span");
    count.className = "compare-candidate-count";
    count.textContent = region.expectedTriangles.toLocaleString();
    button.append(check, name, count);
    button.addEventListener("click", () => toggleComparedRegion(region));
    compareCandidates.appendChild(button);
  }
}

function getComparisonMetrics(region) {
  const islandCount = region.unclassified ? 1 : region.members.reduce((sum, member) => sum + member.ranks.length, 0);
  const motion = regionMotionGroups.find((entry) => entry.region.id === region.id);
  let dimensions = "Not available";
  if (motion?.group) {
    motion.group.updateMatrixWorld(true);
    const bounds = new THREE.Box3().setFromObject(motion.group);
    if (!bounds.isEmpty()) {
      const size = bounds.getSize(new THREE.Vector3());
      dimensions = [size.x, size.y, size.z].map((value) => value.toFixed(3)).join(" × ");
    }
  }
  return { islandCount, triangles: region.expectedTriangles, dimensions };
}

function updateComparisonUI() {
  compareModeButton.textContent = comparisonModeActive ? "Exit comparison" : "Compare parts";
  compareModeButton.setAttribute("aria-pressed", String(comparisonModeActive));
  compareWorkspace.hidden = !comparisonModeActive;
  partsPanel.classList.toggle("is-comparing", comparisonModeActive);
  compareCount.textContent = comparedRegionIds.size + " / " + COMPARISON_LIMIT + " selected";
  compareClearButton.disabled = comparedRegionIds.size === 0;
  if (!comparisonModeActive) {
    clearCandidateRegionHighlight();
    return;
  }
  compareTitle.textContent = comparedRegionIds.size >= 2
    ? comparedRegionIds.size + " components selected"
    : comparedRegionIds.size === 1 ? "Choose one more component" : "Choose components to inspect together";
  compareInstructions.textContent = comparedRegionIds.size >= 2
    ? "Each component is highlighted in a different colour. Compare mapped triangles, topology islands, confidence and bounding span."
    : "Choose two to four parts below, or click visible components in the 3D view. Each selected part gets its own highlight. Spans use the source model's coordinate units.";
  compareCandidates.querySelectorAll("[data-region-id]").forEach((button) => {
    const index = [...comparedRegionIds].indexOf(button.dataset.regionId);
    const selected = index >= 0;
    button.classList.toggle("is-compared", selected);
    button.setAttribute("aria-pressed", String(selected));
    button.style.setProperty("--compare-accent", selected ? comparisonColor(index) : "transparent");
    const check = button.querySelector(".compare-candidate-check");
    if (check) check.textContent = selected ? "✓" : "+";
  });
  compareResults.replaceChildren();
  if (comparedRegionIds.size < 2) {
    const empty = document.createElement("p");
    empty.className = "compare-empty";
    empty.textContent = comparedRegionIds.size === 1
      ? "Add at least one more component to see a side-by-side comparison."
      : "Select at least two components to compare their geometry.";
    compareResults.appendChild(empty);
    highlightCandidateRegions([...comparedRegionIds]);
    return;
  }
  [...comparedRegionIds].forEach((regionId, index) => {
    const region = candidateRegions.find((item) => item.id === regionId);
    if (!region) return;
    const metrics = getComparisonMetrics(region);
    const card = document.createElement("article");
    card.className = "compare-card";
    card.style.setProperty("--compare-accent", comparisonColor(index));
    const heading = document.createElement("div");
    heading.className = "compare-card-heading";
    const swatch = document.createElement("span");
    swatch.className = "compare-card-swatch";
    const copy = document.createElement("div");
    copy.className = "compare-card-copy";
    const name = document.createElement("strong");
    name.textContent = region.label;
    const confidence = document.createElement("small");
    confidence.textContent = getCreatorReviewDisplayStatus(region);
    copy.append(name, confidence);
    heading.append(swatch, copy);
    const note = document.createElement("p");
    note.className = "compare-card-note";
    note.textContent = region.note;
    const metricsGrid = document.createElement("div");
    metricsGrid.className = "compare-card-metrics";
    const values = [["TRIANGLES",metrics.triangles.toLocaleString()],["ISLANDS",String(metrics.islandCount)],["SPAN · SCENE UNITS",metrics.dimensions]];
    for (const [label, value] of values) {
      const metric = document.createElement("div");
      metric.className = "compare-metric";
      const key = document.createElement("span");
      key.textContent = label;
      const amount = document.createElement("strong");
      amount.textContent = value;
      metric.append(key, amount);
      metricsGrid.appendChild(metric);
    }
    card.append(heading, note, metricsGrid);
    compareResults.appendChild(card);
  });
  highlightCandidateRegions([...comparedRegionIds]);
}

function toggleComparedRegion(region) {
  if (!comparisonModeActive || !region) return;
  if (comparedRegionIds.has(region.id)) comparedRegionIds.delete(region.id);
  else {
    if (comparedRegionIds.size >= COMPARISON_LIMIT) {
      setStatus("COMPARISON LIMIT · REMOVE A PART FIRST", "error");
      return;
    }
    comparedRegionIds.add(region.id);
  }
  updateComparisonUI();
  setStatus("COMPARE · " + comparedRegionIds.size + " OF " + COMPARISON_LIMIT + " SELECTED", "ready");
}

function setComparisonMode(enabled) {
  if (enabled === comparisonModeActive) return;
  if (enabled) {
    if (!candidateAssemblyReady && !buildCandidateAssembly()) return;
    if (visibilityBeforeIsolation) restoreComponentVisibility();
    clearGeometryIslandSelection();
    if (selectedRecord) {
      selectedRecord.row?.classList.remove("is-selected");
      clearHighlight(selectedRecord);
      selectedRecord = null;
    }
    comparisonModeActive = true;
    comparedRegionIds.clear();
    if (selectedCandidateRegionId) comparedRegionIds.add(selectedCandidateRegionId);
    moveGizmoEnabled = false;
    syncMoveGizmoAvailability(true);
    selectedPartInButton.disabled = true;
    selectedPartOutButton.disabled = true;
    selectedFocusButton.disabled = true;
    selectedCameraAngle.disabled = true;
    selectedIsolateButton.disabled = true;
    selectedRestoreButton.disabled = true;
    syncMotionTuningControls(null);
    selectedPart.querySelector(".selected-index").textContent = "CMP";
    selectedPart.querySelector(".selected-copy strong").textContent = "Multi-component comparison";
    selectedPart.querySelector(".selected-copy small").textContent = "Select 2–4 candidate components. Highlight colours stay consistent with the comparison cards.";
    buildComparisonChoices();
    updateComparisonUI();
    sceneAudit.open = false;
    setStatus("COMPARE MODE · SELECT COMPONENTS", "ready");
    return;
  }
  comparisonModeActive = false;
  comparedRegionIds.clear();
  updateComparisonUI();
  if (selectedCandidateRegionId) {
    const previous = candidateRegions.find((region) => region.id === selectedCandidateRegionId);
    if (previous) {
      selectCandidateRegion(previous, previous.button);
      return;
    }
  }
  selectedPart.querySelector(".selected-index").textContent = "—";
  selectedPart.querySelector(".selected-copy strong").textContent = "No component selected";
  selectedPart.querySelector(".selected-copy small").textContent = "Select a candidate group or topology island to inspect it.";
  syncMotionTuningControls(null);
  syncMoveGizmoAvailability(true);
  setStatus("SINGLE COMPONENT INSPECTION", "ready");
}



function getCreatorSourceLabel(region) {
  return region.sourceLabel || region.label;
}

function getCreatorSourceShortLabel(region) {
  return region.sourceShortLabel || region.shortLabel;
}

function getCreatorApprovedLabel(region) {
  const entry = getCreatorReviewEntry(region.id);
  if (entry.status === "rename" && entry.approvedLabel.trim() &&
      entry.approvedLabel.trim() !== getCreatorSourceLabel(region)) {
    return entry.approvedLabel.trim();
  }
  return getCreatorSourceLabel(region);
}

function getCreatorReviewDisplayStatus(region) {
  const entry = getCreatorReviewEntry(region.id);
  if (!creatorNamesApplied) return region.confidence;
  if (entry.status === "confirmed") return "Creator-confirmed identity";
  if (entry.status === "rename" && getCreatorApprovedLabel(region) !== getCreatorSourceLabel(region)) {
    return "Creator-approved name · geometry grouping remains provisional";
  }
  if (entry.status === "resegment") return "Regrouping requested · provisional";
  return region.confidence;
}

function getCreatorCalloutLabel(region, fullLabel) {
  if (fullLabel === getCreatorSourceLabel(region)) return getCreatorSourceShortLabel(region);
  const normalized = fullLabel.toLocaleUpperCase().replace(/\s+/g, " ").trim();
  return normalized.length > 18 ? normalized.slice(0, 17).trimEnd() + "…" : normalized;
}

function refreshCreatorApprovedNames() {
  if (!candidateAssemblyReady) return;
  for (const region of candidateRegions) {
    const entry = getCreatorReviewEntry(region.id);
    const label = creatorNamesApplied ? getCreatorApprovedLabel(region) : getCreatorSourceLabel(region);
    region.label = label;
    region.shortLabel = creatorNamesApplied ? getCreatorCalloutLabel(region, label) : getCreatorSourceShortLabel(region);
    const statusCopy = getCreatorReviewDisplayStatus(region);
    if (region.button) {
      const name = region.button.querySelector("strong");
      const confidence = region.button.querySelector("small");
      if (name) name.textContent = label;
      if (confidence) confidence.textContent = statusCopy;
      region.button.title = region.note + " · " + statusCopy;
      region.button.setAttribute("aria-label", "Inspect " + label + ". " + statusCopy);
      region.button.dataset.creatorReviewStatus = entry.status;
      region.button.classList.toggle("is-creator-confirmed", creatorNamesApplied &&
        (entry.status === "confirmed" || (entry.status === "rename" && label !== getCreatorSourceLabel(region))));
    }
    if (region.labelElement) {
      region.labelElement.textContent = region.shortLabel;
      region.labelElement.setAttribute("aria-label", "Select " + label);
      region.labelElement.title = label + " · " + statusCopy;
    }
    const motion = regionMotionGroups.find((item) => item.region.id === region.id);
    if (motion?.group) {
      motion.group.name = "Candidate component · " + label;
      motion.group.userData.creatorApprovedLabel = creatorNamesApplied ? label : null;
    }
  }
  if (selectedCandidateRegionId) {
    const active = candidateRegions.find((region) => region.id === selectedCandidateRegionId);
    if (active) {
      selectedPart.querySelector(".selected-copy strong").textContent = active.label;
      selectedPart.querySelector(".selected-copy small").textContent =
        active.note + " · " + active.confidence + " · " + getCreatorReviewDisplayStatus(active);
    }
  }
  if (comparisonModeActive) {
    buildComparisonChoices();
    updateComparisonUI();
  }
}

function applyCreatorApprovedNames() {
  if (!candidateAssemblyReady) return;
  const approvedCount = candidateRegions.filter((region) => {
    const entry = getCreatorReviewEntry(region.id);
    return entry.status === "confirmed" ||
      (entry.status === "rename" && getCreatorApprovedLabel(region) !== getCreatorSourceLabel(region));
  }).length;
  if (!approvedCount) {
    creatorReviewState.textContent = "There are no confirmed identities or completed renames to apply yet.";
    return;
  }
  creatorNamesApplied = true;
  refreshCreatorApprovedNames();
  persistCreatorReview();
  renderCreatorReview();
  creatorReviewState.textContent = approvedCount + " creator-approved label decision(s) applied to the viewer. Geometry grouping remains provisional where noted.";
  setStatus("CREATOR-APPROVED LABELS APPLIED · " + approvedCount, "ready");
}

function restoreCreatorProvisionalNames() {
  if (!creatorNamesApplied) return;
  creatorNamesApplied = false;
  refreshCreatorApprovedNames();
  persistCreatorReview();
  renderCreatorReview();
  creatorReviewState.textContent = "Provisional candidate names restored. Your review decisions are still saved.";
  setStatus("PROVISIONAL COMPONENT NAMES RESTORED", "ready");
}

function getDefaultCreatorReviewEntry(region) { return { status:"pending", approvedLabel:getCreatorSourceLabel(region), correctionNotes:"" }; }
function normalizeCreatorReviewEntry(region, entry={}) {
  const status=CREATOR_REVIEW_STATUSES.has(entry.status)?entry.status:"pending";
  const approvedLabel=String(entry.approvedLabel??getCreatorSourceLabel(region)).trim().slice(0,48);
  const correctionNotes=String(entry.correctionNotes||"").trim().slice(0,280);
  return {status,approvedLabel:status==="rename"?approvedLabel:getCreatorSourceLabel(region),correctionNotes:status==="resegment"?correctionNotes:""};
}
function getCreatorReviewEntry(id) {
  const region=candidateRegions.find(item=>item.id===id);
  if(!region)return {status:"pending",approvedLabel:"",correctionNotes:""};
  if(!creatorReviewEntries.has(id))creatorReviewEntries.set(id,getDefaultCreatorReviewEntry(region));
  return creatorReviewEntries.get(id);
}
function serializeCreatorReviewEntries() {
  return candidateRegions.map(region=>{
    const entry=normalizeCreatorReviewEntry(region,getCreatorReviewEntry(region.id));
    return {id:region.id,candidateLabel:getCreatorSourceLabel(region),status:entry.status,approvedLabel:entry.status==="rename"?entry.approvedLabel:"",correctionNotes:entry.status==="resegment"?entry.correctionNotes:"",expectedTriangles:region.expectedTriangles,confidence:region.confidence};
  });
}
function persistCreatorReview() {
  try {
    localStorage.setItem(CREATOR_REVIEW_STORAGE_KEY,JSON.stringify({schema:CREATOR_REVIEW_SCHEMA,version:CREATOR_REVIEW_VERSION,modelId:CREATOR_REVIEW_MODEL_ID,appliedNames:creatorNamesApplied,reviews:serializeCreatorReviewEntries()}));
    return true;
  } catch(error) {
    console.warn("Creator review could not be stored:",error);
    creatorReviewState.textContent="Browser storage is unavailable. Export your review JSON to keep a copy.";
    return false;
  }
}
function applyImportedCreatorReview(payload) {
  if(!payload||payload.schema!==CREATOR_REVIEW_SCHEMA||payload.version!==CREATOR_REVIEW_VERSION||payload.modelId!==CREATOR_REVIEW_MODEL_ID||!Array.isArray(payload.reviews))throw new Error("This is not a compatible review file for the inspected violin model.");
  const known=new Map(candidateRegions.map(region=>[region.id,region])),incoming=new Map();
  for(const item of payload.reviews) {
    if(!item||typeof item.id!=="string"||!known.has(item.id))continue;
    if(!CREATOR_REVIEW_STATUSES.has(item.status))throw new Error("Unsupported review decision for "+item.id+".");
    const region=known.get(item.id),entry=normalizeCreatorReviewEntry(region,item);
    if(item.candidateLabel && item.candidateLabel !== getCreatorSourceLabel(region)) throw new Error("The review file's candidate label does not match this component: " + item.id + ".");
    if(item.status==="rename"&&(!entry.approvedLabel||entry.approvedLabel===getCreatorSourceLabel(region)))throw new Error("A renamed component needs a different approved name: "+getCreatorSourceLabel(region)+".");
    incoming.set(item.id,entry);
  }
  creatorReviewEntries=new Map(candidateRegions.map(region=>[region.id,incoming.get(region.id)||getDefaultCreatorReviewEntry(region)]));
  creatorNamesApplied = payload.appliedNames === true;
  refreshCreatorApprovedNames();
  persistCreatorReview();renderCreatorReview();
  creatorReviewState.textContent="Review file imported. Check the decisions, then export an updated copy.";
}
function initializeCreatorReview() {
  if(!creatorReviewInitialized) {
    creatorReviewEntries=new Map(candidateRegions.map(region=>[region.id,getDefaultCreatorReviewEntry(region)]));
    try { const saved=localStorage.getItem(CREATOR_REVIEW_STORAGE_KEY);if(saved)applyImportedCreatorReview(JSON.parse(saved)); }
    catch(error) { creatorReviewEntries=new Map(candidateRegions.map(region=>[region.id,getDefaultCreatorReviewEntry(region)]));console.warn("Saved creator review could not be restored:",error); }
    creatorReviewInitialized=true;
  }
  creatorReviewDetails.hidden=false;creatorReviewExportButton.disabled=false;creatorReviewImportButton.disabled=false;renderCreatorReview();
}
function renderCreatorReview() {
  if(!candidateAssemblyReady)return;
  creatorReviewList.replaceChildren();
  let confirmed=0,renamed=0,regroup=0,pending=0,incomplete=0;
  for(const [index,region] of candidateRegions.entries()) {
    const entry=getCreatorReviewEntry(region.id);
    if(entry.status==="confirmed")confirmed++;
    else if(entry.status==="rename"){renamed++;if(!entry.approvedLabel.trim()||entry.approvedLabel===region.label)incomplete++;}
    else if(entry.status==="resegment")regroup++;else pending++;
    const card=document.createElement("article");card.className="creator-review-card";card.dataset.regionId=region.id;
    const heading=document.createElement("div");heading.className="creator-review-card-heading";
    const title=document.createElement("div");title.className="creator-review-card-title";
    const number=document.createElement("span");number.className="creator-review-number";number.textContent=String(index+1).padStart(2,"0");
    const name=document.createElement("strong");name.textContent=getCreatorSourceLabel(region);
    const meta=document.createElement("small");
    meta.textContent=region.confidence+" · "+region.expectedTriangles.toLocaleString()+" triangles" +
      (entry.status==="rename" && entry.approvedLabel ? " · Proposed: " + entry.approvedLabel :
       entry.status==="confirmed" ? " · Creator-confirmed" :
       entry.status==="resegment" ? " · Regrouping requested" : "");
    title.append(number,name,meta);
    const inspect=document.createElement("button");inspect.type="button";inspect.className="creator-review-inspect";inspect.textContent="Inspect";
    inspect.addEventListener("click",()=>{if(comparisonModeActive)setComparisonMode(false);selectCandidateRegion(region,region.button);focusSelectedComponent();});
    heading.append(title,inspect);
    const decision=document.createElement("label");decision.className="creator-review-field";
    const decisionText=document.createElement("span");decisionText.textContent="YOUR DECISION";
    const select=document.createElement("select");select.setAttribute("aria-label","Review decision for "+region.label);
    for(const [value,label] of [["pending","Not reviewed"],["confirmed","Identity confirmed"],["rename","Rename component"],["resegment","Needs regrouping"]]) {
      const option=document.createElement("option");option.value=value;option.textContent=label;select.appendChild(option);
    }
    select.value=entry.status;decision.append(decisionText,select);
    const renameField=document.createElement("label");renameField.className="creator-review-field creator-review-rename";renameField.hidden=entry.status!=="rename";
    const renameLabel=document.createElement("span");renameLabel.textContent="APPROVED NAME";
    const renameInput=document.createElement("input");renameInput.type="text";renameInput.maxLength=48;renameInput.value=entry.approvedLabel;renameInput.placeholder="Enter a different component name";renameInput.setAttribute("aria-label","Approved name for "+region.label);renameField.append(renameLabel,renameInput);
    const noteField=document.createElement("label");noteField.className="creator-review-field creator-review-note";noteField.hidden=entry.status!=="resegment";
    const noteLabel=document.createElement("span");noteLabel.textContent="WHAT NEEDS CORRECTION?";
    const noteInput=document.createElement("textarea");noteInput.maxLength=280;noteInput.rows=2;noteInput.value=entry.correctionNotes;noteInput.placeholder="Describe the surfaces that should be regrouped";noteInput.setAttribute("aria-label","Correction notes for "+region.label);noteField.append(noteLabel,noteInput);
    const update=patch=>{creatorReviewEntries.set(region.id,normalizeCreatorReviewEntry(region,{...getCreatorReviewEntry(region.id),...patch}));if(creatorNamesApplied)refreshCreatorApprovedNames();persistCreatorReview();renderCreatorReview();};
    select.addEventListener("change",()=>{const next=select.value;creatorReviewEntries.set(region.id,normalizeCreatorReviewEntry(region,{...getCreatorReviewEntry(region.id),status:next,approvedLabel:next==="rename"?"":getCreatorSourceLabel(region),correctionNotes:""}));if(creatorNamesApplied)refreshCreatorApprovedNames();persistCreatorReview();renderCreatorReview();});
    renameInput.addEventListener("change",()=>update({approvedLabel:renameInput.value}));
    renameInput.addEventListener("keydown",event=>{if(event.key==="Enter")renameInput.blur();});
    noteInput.addEventListener("change",()=>update({correctionNotes:noteInput.value}));
    card.append(heading,decision,renameField,noteField);creatorReviewList.appendChild(card);
  }
  const reviewed=confirmed+regroup+(renamed-incomplete);
  creatorReviewSummary.textContent=reviewed+" / "+candidateRegions.length+" reviewed";
  creatorReviewApplyButton.disabled = confirmed + renamed - incomplete === 0;
  creatorReviewRestoreButton.disabled = !creatorNamesApplied;
  creatorReviewState.textContent=confirmed+" confirmed · "+(renamed-incomplete)+" complete renames · "+regroup+" flagged · "+pending+" pending"+
    (creatorNamesApplied ? " · Approved names are applied" : " · Provisional names are displayed")+
    (incomplete?" · "+incomplete+" rename needs a different name":"");
}
function exportCreatorReview() {
  if(!candidateAssemblyReady)return;
  const payload={schema:CREATOR_REVIEW_SCHEMA,version:CREATOR_REVIEW_VERSION,modelId:CREATOR_REVIEW_MODEL_ID,appliedNames:creatorNamesApplied,model:{source:"user-supplied rigged_violin.glb",triangles:117294,note:"Topology-backed candidate regions. Review decisions do not prove mechanical identity."},exportedAt:new Date().toISOString(),reviews:serializeCreatorReviewEntries()};
  const blob=new Blob([JSON.stringify(payload,null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),anchor=document.createElement("a");
  anchor.href=url;anchor.download="violin-prince-component-review.json";document.body.appendChild(anchor);anchor.click();anchor.remove();URL.revokeObjectURL(url);
  creatorReviewState.textContent="Review JSON exported. Keep this file and share it when your component decisions are ready.";
}
async function importCreatorReviewFile(file) {
  if(!file)return;
  try {if(file.size>256*1024)throw new Error("The review file is larger than 256 KB.");applyImportedCreatorReview(JSON.parse(await file.text()));}
  catch(error){creatorReviewState.textContent=error.message||"The review file could not be imported.";setStatus("CREATOR REVIEW IMPORT FAILED","error");}
  finally{creatorReviewFileInput.value="";}
}
function selectCandidateRegion(region, button) {
  if (comparisonModeActive) {
    toggleComparedRegion(region);
    return;
  }
  if (visibilityBeforeIsolation && isolatedRegionId !== region.id) restoreComponentVisibility();
  clearGeometryIslandSelection();
  clearCandidateRegionHighlight();
  if (selectedRecord) {
    selectedRecord.row?.classList.remove("is-selected");
    clearHighlight(selectedRecord);
  }
  selectedRecord = null;

  if (!candidateAssemblyReady && !buildCandidateAssembly()) return;

  let selectedTriangles = 0;
  let selectedIslands = 0;

  if (candidateAssemblyReady) {
    highlightCandidateRegion(region.id);
    selectedTriangles = region.expectedTriangles;
    selectedIslands = region.members.reduce((sum, member) => sum + member.ranks.length, 0);
    if (region.unclassified) selectedIslands = 1;
  } else {
    for (const member of region.members) {
      const record = partRecords[member.meshIndex];
      if (!record?.geometryIslands?.largest) continue;

      for (const rank of member.ranks) {
        const island = record.geometryIslands.largest[rank - 1];
        if (!island) continue;
        if (attachIslandOverlay(record, island)) {
          selectedTriangles += island.triangles;
          selectedIslands++;
        }
      }
    }

    if (region.unclassified) {
      selectedTriangles = region.expectedTriangles;
      selectedIslands = 1;
    }
  }

  if (!selectedIslands) {
    setStatus("CANDIDATE REGION NOT AVAILABLE", "error");
    return;
  }

  activeIslandButton = button;
  button.classList.add("is-active");
  selectedCandidateRegionId = region.id;
  selectedPartInButton.disabled = false;
  selectedPartOutButton.disabled = false;
  selectedFocusButton.disabled = false;
  selectedCameraAngle.disabled = false;
  selectedIsolateButton.disabled = false;
  selectedIsolateButton.textContent = isolatedRegionId === region.id ? "Isolated" : "Isolate";
  selectedIsolateButton.setAttribute("aria-pressed", String(isolatedRegionId === region.id));
  selectedRestoreButton.disabled = !visibilityBeforeIsolation;
  sceneAudit.open = false;
  syncMotionTuningControls(region.id);

  selectedPart.querySelector(".selected-index").textContent =
    String(selectedIslands).padStart(2, "0");
  selectedPart.querySelector(".selected-copy strong").textContent = region.label;
  syncComponentFocusControls(region.id);
  selectedPart.querySelector(".selected-copy small").textContent =
    region.note + " · " + selectedIslands + " topology islands · " +
    selectedTriangles.toLocaleString() + " triangles · " + region.confidence;
  selectedPart.querySelector(".selected-copy small").title =
    region.note + " | " + region.confidence + " | " +
    selectedIslands + " mapped topology islands | " +
    selectedTriangles.toLocaleString() + " mapped triangles";

  syncMoveGizmoAvailability(true);
  setStatus(region.id.toUpperCase() + " REGION SELECTED", "ready");
}

function renderGeometryIslandAudit(records) {
  geometryIslands.replaceChildren();

  const note = document.createElement("p");
  note.className = "geometry-island-note";
  note.textContent = "Select a connected island to highlight its exact triangles. These are topology IDs, not approved physical-part names. Showing up to 80 large islands per mesh.";
  geometryIslands.appendChild(note);

  const regionHeading = document.createElement("strong");
  regionHeading.className = "geometry-island-mesh";
  regionHeading.textContent = "CANDIDATE REGIONS";
  geometryIslands.appendChild(regionHeading);

  const regionList = document.createElement("div");
  regionList.className = "geometry-region-list";

  for (const region of candidateRegions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "geometry-region-button";
    button.dataset.regionId = region.id;
    button.title = region.note + " · " + region.confidence;
    region.button = button;

    const name = document.createElement("strong");
    name.textContent = region.label;

    const confidence = document.createElement("small");
    confidence.textContent = getCreatorReviewDisplayStatus(region);

    const detail = document.createElement("span");
    detail.textContent = region.note;

    button.append(name, confidence, detail);
    button.addEventListener("click", () => selectCandidateRegion(region, button));
    regionList.appendChild(button);
  }

  geometryIslands.appendChild(regionList);

  const islandHeading = document.createElement("strong");
  islandHeading.className = "geometry-island-mesh";
  islandHeading.textContent = "INDIVIDUAL ISLANDS";
  geometryIslands.appendChild(islandHeading);

  for (const record of records) {
    const result = record.geometryIslands;
    const meshHeading = document.createElement("strong");
    meshHeading.className = "geometry-island-mesh";
    meshHeading.textContent = (record.rawName || "Unnamed mesh") + " · " +
      (result.connected ? result.islandCount.toLocaleString() + " islands" : "connectivity unavailable");
    geometryIslands.appendChild(meshHeading);

    if (!result.connected || !result.largest.length) continue;

    const list = document.createElement("div");
    list.className = "geometry-island-list";

    result.largest.slice(0, 80).forEach((island, index) => {
      island.rank = index + 1;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "geometry-island-button";
      button.title = "Highlight topology island " + island.rank +
        ". This is not a confirmed semantic violin part.";

      const rank = document.createElement("span");
      rank.className = "geometry-island-rank";
      rank.textContent = String(island.rank).padStart(2, "0");

      const detail = document.createElement("span");
      detail.className = "geometry-island-button-copy";

      const count = document.createElement("strong");
      count.textContent = island.triangles.toLocaleString() + " triangles";

      const span = document.createElement("small");
      span.textContent = island.bounds
        ? "Span " + island.bounds.min.map((value, axis) =>
            (island.bounds.max[axis] - value).toFixed(3)
          ).join(" × ")
        : "Dimensions unavailable";

      detail.append(count, span);
      button.append(rank, detail);
      button.addEventListener("click", () => selectGeometryIsland(record, island, button));
      list.appendChild(button);
    });

    geometryIslands.appendChild(list);
  }
}

function renderSceneAudit(measured, clips) {
  const metrics = [
    measured.nodeCount + " nodes",
    measured.meshCount + " meshes",
    measured.skinnedMeshCount + " skinned",
    measured.boneCount + " bones",
    measured.triangleCount.toLocaleString() + " triangles",
    clips.length + " animation clips"
  ];
  sceneStats.textContent = metrics.join("  /  ");
  renderRigReadinessAudit(modelScene, measured, clips);
  renderGeometryIslandAudit(partRecords);
  renderHierarchyReport(modelScene, measured);
  renderAnimationControls(clips);
}

function createPartRow(record) {
  const row = document.createElement("button");
  row.type = "button";
  row.className = "component-row";
  row.setAttribute("aria-label", "Inspect " + record.label + ". " + describeRawNode(record));

  const number = document.createElement("span");
  number.className = "component-number";
  number.textContent = String(record.index + 1).padStart(2, "0");

  const name = document.createElement("span");
  name.className = "component-name";
  name.textContent = record.label;
  name.title = describeRawNode(record);

  row.append(number, name);
  row.addEventListener("click", () => selectPart(record));
  record.row = row;
  return row;
}

function buildInspector() {
  partsList.replaceChildren();

  if (!partRecords.length) {
    partsList.textContent = "No mesh nodes were found in this GLB.";
    partsState.textContent = "EMPTY";
    partsCount.textContent = "00";
    partsIntro.textContent = "The viewer loaded, but there were no mesh objects to label.";
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const record of partRecords) fragment.appendChild(createPartRow(record));
  partsList.appendChild(fragment);

  partsCount.textContent = String(partRecords.length).padStart(2, "0");
  partsState.textContent = "LIVE NODES";
  const mergedMesh = partRecords.find((record) =>
    record.geometryIslands.connected &&
    record.geometryIslands.islandCount > 10 &&
    record.triangleCount > 0.7 * partRecords.reduce((sum, item) => sum + item.triangleCount, 0)
  );
  partsIntro.textContent = mergedMesh
    ? "The largest mesh contains " + mergedMesh.geometryIslands.islandCount.toLocaleString() +
      " disconnected geometry islands. These are not named physical parts; the current Assemble / Explode controls move top-level mesh nodes only."
    : "Names are read from the GLB mesh nodes. Select a marker or list item to identify its exact node.";
}

function clearHighlight(record) {
  if (!record || !record.highlightMaterial) return;
  record.mesh.material = record.originalMaterial;
  if (Array.isArray(record.highlightMaterial)) {
    record.highlightMaterial.forEach((material) => material.dispose());
  } else {
    record.highlightMaterial.dispose();
  }
  record.highlightMaterial = null;
}

function applyHighlight(record) {
  const source = record.originalMaterial;
  const highlightOne = (material) => {
    const clone = material.clone();
    if (clone.emissive) {
      clone.emissive.set(0x6f481d);
      clone.emissiveIntensity = 0.85;
    }
    return clone;
  };

  record.highlightMaterial = Array.isArray(source)
    ? source.map(highlightOne)
    : highlightOne(source);
  record.mesh.material = record.highlightMaterial;
}

function selectPart(record) {
  if (comparisonModeActive) setComparisonMode(false);
  clearGeometryIslandSelection();
  clearCandidateRegionHighlight();
  if (selectedRecord && selectedRecord !== record) clearHighlight(selectedRecord);
  selectedRecord = record;
  clearHighlight(record);

  if (candidateAssemblyReady && record.regionMeshes) {
    for (const mesh of record.regionMeshes.values()) highlightComponentMesh(mesh);
  } else {
    applyHighlight(record);
  }

  for (const part of partRecords) {
    const isSelected = part === record;
    part.row?.classList.toggle("is-selected", isSelected);
    if (part.marker) {
      part.marker.classList.toggle("is-selected", isSelected);
      part.marker.replaceChildren();
      if (isSelected) {
        const number = document.createElement("span");
        number.textContent = String(part.index + 1).padStart(2, "0");
        const name = document.createElement("span");
        name.className = "pin-name";
        name.textContent = part.label;
        part.marker.append(number, name);
      } else {
        part.marker.textContent = String(part.index + 1).padStart(2, "0");
      }
    }
  }

  selectedPart.querySelector(".selected-index").textContent = String(record.index + 1).padStart(2, "0");
  selectedPart.querySelector(".selected-copy strong").textContent = record.label;
  selectedPart.querySelector(".selected-copy small").textContent = describeRawNode(record);
  selectedCandidateRegionId = null;
  selectedPartInButton.disabled = true;
  selectedPartOutButton.disabled = true;
  selectedFocusButton.disabled = true;
  selectedCameraAngle.disabled = true;
  selectedIsolateButton.disabled = true;
  if (visibilityBeforeIsolation) restoreComponentVisibility();
  syncMotionTuningControls(null);
}

function deselectPart() {
  if (comparisonModeActive) {
    comparisonModeActive = false;
    comparedRegionIds.clear();
    updateComparisonUI();
  }
  if (candidateAssemblyReady) clearCandidateRegionHighlight();
  if (selectedRecord) clearHighlight(selectedRecord);
  selectedRecord = null;
  selectedCandidateRegionId = null;
  selectedPartInButton.disabled = true;
  selectedPartOutButton.disabled = true;
  selectedFocusButton.disabled = true;
  selectedCameraAngle.disabled = true;
  selectedIsolateButton.disabled = true;
  if (visibilityBeforeIsolation) restoreComponentVisibility();
  syncMotionTuningControls(null);
  for (const part of partRecords) {
    part.row?.classList.remove("is-selected");
    if (part.marker) {
      part.marker.classList.remove("is-selected");
      part.marker.replaceChildren();
      part.marker.textContent = String(part.index + 1).padStart(2, "0");
    }
  }
  selectedPart.querySelector(".selected-index").textContent = "—";
  selectedPart.querySelector(".selected-copy strong").textContent = "No component selected";
  selectedPart.querySelector(".selected-copy small").textContent = "Select a marker or component name to inspect it.";
  focusedRegionId = null;
  syncComponentFocusControls(null);
}

function getCurrentExplosion(now) {
  const elapsed = clamp((now - explosionMotion.startedAt) / explosionMotion.duration, 0, 1);
  return lerp(explosionMotion.from, explosionMotion.to, easeOutCubic(elapsed));
}

function setRegionLabelProgress(region, progress) {
  const label = region.labelElement;
  if (!label) return;
  const visibleProgress = clamp(progress, 0, 1);
  const currentProgress = Number.parseFloat(label.style.opacity || "0");
  const direction = visibleProgress > currentProgress + 0.0001
    ? "enter"
    : visibleProgress < currentProgress - 0.0001
      ? "exit"
      : (label.dataset.motionDirection || "enter");
  label.dataset.motionDirection = direction;
  const tuning = getComponentTuning(region.id);
  const styleId = direction === "enter"
    ? (tuning.labelEnterStyle || "rise")
    : (tuning.labelExitStyle || "focus");
  const style = LABEL_MOTION_STYLES[styleId] || LABEL_MOTION_STYLES.fade;
  const eased = easeOutCubic(visibleProgress);
  const hidden = 1 - eased;
  label.style.opacity = String(visibleProgress);
  label.style.setProperty("--label-offset-x", (style.x * hidden).toFixed(2) + "px");
  label.style.setProperty("--label-offset-y", (style.y * hidden).toFixed(2) + "px");
  label.style.setProperty("--label-scale", String(1 + (style.scale - 1) * hidden));
  label.style.setProperty("--label-blur", (style.blur * hidden).toFixed(2) + "px");
  const interactive = visibleProgress > 0.25;
  label.style.pointerEvents = interactive ? "auto" : "none";
  label.tabIndex = interactive ? 0 : -1;
}

function setExploded(exploded) {
  if (exploded && !candidateAssemblyReady && !buildCandidateAssembly()) return;
  if (!candidateAssemblyReady) return;

  const returnToOverview = !exploded && (explodedViewRequested || explodedCameraFramed);
  regionSeparationTransitions.clear();
  reframeAfterSeparation = false;
  explodedViewRequested = exploded;
  if (exploded) {
    explodedCameraFramed = false;
    resumeAutoRotateAfterCameraTransition = false;
    if (controls) controls.autoRotate = false;
  } else if (returnToOverview) {
    frameAssembledOverview();
  }
  componentSequenceMotion = null;
  incomingButton.classList.remove("is-active");
  outgoingButton.classList.remove("is-active");
  incomingButton.setAttribute("aria-pressed", "false");
  outgoingButton.setAttribute("aria-pressed", "false");

  for (const motion of regionMotionGroups) {
    motion.transitionFrom = motion.group.position.clone();
    motion.transitionTo = exploded
      ? getRegionExplosionTarget(motion)
      : motion.basePosition.clone();
    motion.transitionDuration = (prefersReducedMotion() ? 1 : 900) / motion.tuning.speed;
    const opacity = Number.parseFloat(motion.region.labelElement?.style.opacity ?? "0");
    motion.transitionLabelFrom = Number.isFinite(opacity) ? opacity : (exploded ? 0 : 1);
    motion.transitionLabelTo = exploded ? 1 : 0;
    motion.transitionRotationFrom = new THREE.Vector3(
      motion.pivot.rotation.x,
      motion.pivot.rotation.y,
      motion.pivot.rotation.z
    );
    const transitionStyleId = exploded
      ? (motion.tuning.exitStyle || "profile")
      : (motion.tuning.enterStyle || "profile");
    const transitionProfile = exploded ? motion.animation.exitRotation : motion.animation.enterRotation;
    motion.transitionRotationTo = exploded
      ? getStyledRotation(transitionProfile, transitionStyleId, motion.tuning.rotation)
      : new THREE.Vector3(0, 0, 0);
    motion.transitionArc = getStyledArc(motion.animation.arc, transitionStyleId)
      .multiplyScalar(getExplosionDistance() * motion.tuning.separation * getExplosionLayoutScale() * motion.tuning.arc);
  }

  explosionMotion = {
    from: 0,
    to: 1,
    startedAt: performance.now(),
    duration: prefersReducedMotion() ? 1 : 900,
    active: true,
    expanded: exploded
  };
  assembleButton.classList.toggle("is-active", !exploded);
  explodeButton.classList.toggle("is-active", exploded);
  assembleButton.setAttribute("aria-pressed", String(!exploded));
  explodeButton.setAttribute("aria-pressed", String(exploded));
}

function playComponentSequence(mode, targetRegionId = null, sequenceOptions = null) {
  if (mode !== "enter" && mode !== "exit") return;
  if (!candidateAssemblyReady && !buildCandidateAssembly()) return;
  if (!candidateAssemblyReady) return;

  if (targetRegionId) {
    const targetRegion = candidateRegions.find((region) => region.id === targetRegionId);
    if (!targetRegion) return;
    selectCandidateRegion(targetRegion, targetRegion.button);
  }

  const previousPresetExpanded = componentSequenceMotion
    ? (componentSequenceMotion.targetRegionId
      ? componentSequenceMotion.previousPresetExpanded
      : componentSequenceMotion.mode === "exit")
    : explodeButton.classList.contains("is-active");

  explosionMotion.active = false;
  regionSeparationTransitions.clear();
  reframeAfterSeparation = false;
  incomingButton.classList.toggle("is-active", mode === "enter");
  outgoingButton.classList.toggle("is-active", mode === "exit");
  incomingButton.setAttribute("aria-pressed", String(mode === "enter"));
  outgoingButton.setAttribute("aria-pressed", String(mode === "exit"));
  assembleButton.classList.remove("is-active");
  explodeButton.classList.remove("is-active");
  assembleButton.setAttribute("aria-pressed", "false");
  explodeButton.setAttribute("aria-pressed", "false");

  const now = performance.now();
  const reduceMotion = prefersReducedMotion();
  let totalDuration = 0;
  for (const motion of regionMotionGroups) {
    if (targetRegionId && motion.region.id !== targetRegionId) continue;
    const profile = motion.animation;
    const isEntrance = mode === "enter";
    const currentPosition = motion.group.position.clone();
    const isAtRest = currentPosition.distanceTo(motion.basePosition) < getExplosionDistance() * 0.06;
    const separationScale = motion.tuning.separation * getExplosionLayoutScale();
    const from = isEntrance && isAtRest
      ? motion.basePosition.clone().addScaledVector(motion.explodedPosition, profile.enterOffset * separationScale)
      : currentPosition;
    const to = isEntrance
      ? motion.basePosition.clone()
      : motion.basePosition.clone().addScaledVector(motion.explodedPosition, profile.exitOffset * separationScale);
    const currentRotation = new THREE.Vector3(
      motion.pivot.rotation.x,
      motion.pivot.rotation.y,
      motion.pivot.rotation.z
    );

    motion.sequenceFrom = from;
    motion.sequenceTo = to;
    const pathStyleId = isEntrance
      ? (motion.tuning.enterStyle || "profile")
      : (motion.tuning.exitStyle || "profile");
    const rotationProfile = isEntrance ? profile.enterRotation : profile.exitRotation;
    motion.sequenceArc = getStyledArc(profile.arc, pathStyleId).multiplyScalar(
      getExplosionDistance() * motion.tuning.distance * motion.tuning.separation * getExplosionLayoutScale() * motion.tuning.arc
    );
    motion.sequencePresetId = motion.tuning.presetId;
    motion.sequenceRotationFrom = isEntrance && isAtRest
      ? getStyledRotation(profile.enterRotation, pathStyleId, motion.tuning.rotation)
      : currentRotation;
    motion.sequenceRotationTo = isEntrance
      ? new THREE.Vector3(0, 0, 0)
      : getStyledRotation(rotationProfile, pathStyleId, motion.tuning.rotation);
    const timelineOverrides = componentTimelineOverrides.get(motion.region.id) || {};
    const delayKey = isEntrance ? "enterDelay" : "exitDelay";
    const durationKey = isEntrance ? "enterDuration" : "exitDuration";
    const defaultDelay = targetRegionId ? 0 : (isEntrance ? profile.enterDelay : profile.exitDelay);
    const defaultDuration = profile.duration;
    const configuredDelay = Object.hasOwn(timelineOverrides, delayKey)
      ? timelineOverrides[delayKey]
      : defaultDelay;
    const configuredDuration = Object.hasOwn(timelineOverrides, durationKey)
      ? timelineOverrides[durationKey]
      : defaultDuration;
    const delayOverride = sequenceOptions?.delayOverride;
    const durationOverride = sequenceOptions?.durationOverride;
    motion.sequenceDelay = reduceMotion ? 0
      : (Number.isFinite(delayOverride) ? delayOverride : configuredDelay) / motion.tuning.speed;
    motion.sequenceDuration = reduceMotion ? 1
      : (Number.isFinite(durationOverride) ? durationOverride : configuredDuration) / motion.tuning.speed;
    totalDuration = Math.max(totalDuration, motion.sequenceDelay + motion.sequenceDuration);
    motion.group.position.copy(from);
    setRegionLabelProgress(motion.region, isEntrance ? 0 : 1);
  }

  componentSequenceMotion = {
    mode,
    targetRegionId,
    previousPresetExpanded,
    startedAt: now,
    duration: totalDuration,
    cycle: mode === "enter" ? (sequenceOptions?.cycle || null) : null
  };
  setStatus(mode === "enter" ? "PLAYING · COMPONENT ENTRANCE" : "PLAYING · COMPONENT EXIT", "loading");
}

function setLabelsVisible(visible) {
  labelsVisible = visible;
  labelRenderer.domElement.style.display = visible ? "block" : "none";
  labelsButton.setAttribute("aria-pressed", String(visible));
}

function updateScrollExperience() {
  const maxScroll = Math.max(1, experience.offsetHeight - window.innerHeight);
  scrollProgress = clamp((window.scrollY - experience.offsetTop) / maxScroll, 0, 1);

  const enterProgress = easeOutCubic(clamp(scrollProgress / 0.14, 0, 1));
  const exitProgress = easeInCubic(clamp((scrollProgress - 0.81) / 0.19, 0, 1));
  const scale = lerp(0.76, 1, enterProgress) * lerp(1, 0.84, exitProgress);
  const verticalOffset = lerp(-0.11, 0, enterProgress) + lerp(0, 0.17, exitProgress);

  if (modelWrapper) {
    modelWrapper.scale.setScalar(scale);
    modelWrapper.position.y = verticalOffset;
  }

  if (labelRenderer) labelRenderer.domElement.style.opacity = String(1 - exitProgress * 0.52);

  if (scrollProgress < 0.14) {
    scrollState.textContent = "ENTRANCE";
  } else if (scrollProgress < 0.81) {
    scrollState.textContent = "ASSEMBLED HOLD";
  } else {
    scrollState.textContent = "EXIT";
  }
}

function resetView() {
  regionSeparationTransitions.clear();
  reframeAfterSeparation = false;
  cameraTransition = null;
  if (controls) controls.enableDamping = true;
  explodedViewRequested = false;
  explodedCameraFramed = false;
  resumeAutoRotateAfterCameraTransition = false;
  selectedCameraAngle.value = "three-quarter";
  if (visibilityBeforeIsolation) restoreComponentVisibility();
  if (controls) controls.autoRotate = true;
  setExploded(false);
  deselectPart();
  clearGeometryIslandSelection();
  clearCandidateRegionHighlight();
  fitCamera(true);
  setStatus("ASSEMBLED OVERVIEW", "ready");
}


function getDeviceDiagnosticContext() {
  const gl = renderer?.getContext?.();
  const attributes = gl?.getContextAttributes?.() || {};
  return {
    schema: "violin-prince-device-diagnostic",
    version: 1,
    testedAt: new Date().toISOString(),
    device: {
      logicalCpuThreads: Number.isFinite(navigator.hardwareConcurrency) ? navigator.hardwareConcurrency : null,
      deviceMemoryGB: Number.isFinite(navigator.deviceMemory) ? navigator.deviceMemory : null,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      devicePixelRatio: window.devicePixelRatio || 1
    },
    rendering: {
      lowPowerMode: LOW_POWER_MODE,
      rendererPixelRatio: renderer?.getPixelRatio?.() ?? null,
      canvasPixels: renderer ? { width: renderer.domElement.width, height: renderer.domElement.height } : null,
      antialias: typeof attributes.antialias === "boolean" ? attributes.antialias : null,
      webglVersion: gl ? gl.getParameter(gl.VERSION) : null
    },
    model: {
      loaded: Boolean(modelScene),
      sourceMeshCount: partRecords.length,
      sourceTriangles: partRecords.reduce((sum, record) => sum + (record.triangleCount || 0), 0),
      candidateComponentCount: regionMotionGroups.length,
      exploded: isExplodedCompositionActive(),
      animationClipCount: modelAnimations.length
    }
  };
}

async function runDeviceDiagnostics() {
  if (!renderer || !modelScene || deviceDiagnosticRunning) return;
  deviceDiagnosticRunning = true;
  deviceDiagnosticRunButton.disabled = true;
  deviceDiagnosticRunButton.textContent = "Testing…";
  deviceDiagnosticSummary.textContent = "Measuring the current view for five seconds. Keep the page in the foreground.";
  deviceDiagnosticReport.hidden = true;
  let observer = null;
  const longTaskDurations = [];
  const longTaskApiSupported = typeof PerformanceObserver !== "undefined";
  try {
    if (longTaskApiSupported) {
      try {
        observer = new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) longTaskDurations.push(entry.duration);
        });
        observer.observe({ type: "longtask", buffered: false });
      } catch {
        observer = null;
      }
    }
    const startedAt = performance.now();
    const intervals = [];
    let previousFrame = null;
    let frameCount = 0;
    await new Promise((resolve) => {
      const sampleFrame = (now) => {
        if (previousFrame !== null) intervals.push(now - previousFrame);
        previousFrame = now;
        frameCount++;
        if (now - startedAt >= 5000) resolve();
        else requestAnimationFrame(sampleFrame);
      };
      requestAnimationFrame(sampleFrame);
    });
    observer?.disconnect();
    observer = null;
    const elapsedMs = performance.now() - startedAt;
    const sortedIntervals = [...intervals].sort((a, b) => a - b);
    const intervalTotal = intervals.reduce((sum, value) => sum + value, 0);
    const percentile = (fraction) => sortedIntervals.length
      ? sortedIntervals[Math.min(sortedIntervals.length - 1, Math.ceil(sortedIntervals.length * fraction) - 1)]
      : null;
    const base = getDeviceDiagnosticContext();
    lastDeviceDiagnosticReport = {
      ...base,
      measurement: {
        requestedDurationMs: 5000,
        elapsedMs: Number(elapsedMs.toFixed(1)),
        frameCount,
        averageFps: Number((intervals.length / Math.max(0.001, elapsedMs / 1000)).toFixed(2)),
        averageFrameIntervalMs: intervals.length ? Number((intervalTotal / intervals.length).toFixed(2)) : null,
        p95FrameIntervalMs: percentile(0.95) === null ? null : Number(percentile(0.95).toFixed(2)),
        maxFrameIntervalMs: sortedIntervals.length ? Number(sortedIntervals[sortedIntervals.length - 1].toFixed(2)) : null,
        longTaskApiSupported,
        longTaskCount: longTaskDurations.length,
        longTaskTotalMs: Number(longTaskDurations.reduce((sum, value) => sum + value, 0).toFixed(1)),
        longTaskMaxMs: longTaskDurations.length ? Number(Math.max(...longTaskDurations).toFixed(1)) : 0
      },
      interpretation: "Local browser measurement only. Results depend on background applications, browser power mode, thermals, drivers, and the current 3D view. Compare on the target computer; this report is not a hardware certification."
    };
    const perf = lastDeviceDiagnosticReport.measurement;
    deviceDiagnosticSummary.textContent = perf.averageFps.toFixed(1) + " FPS average · " +
      (perf.p95FrameIntervalMs ?? "n/a") + " ms p95 frame interval · " + perf.longTaskCount + " long tasks";
    deviceDiagnosticReport.textContent = JSON.stringify(lastDeviceDiagnosticReport, null, 2);
    deviceDiagnosticReport.hidden = false;
    deviceDiagnosticExportButton.disabled = false;
    setStatus("DEVICE TEST COMPLETE · " + perf.averageFps.toFixed(1) + " FPS", "ready");
  } catch (error) {
    observer?.disconnect();
    deviceDiagnosticSummary.textContent = "Device test failed: " + (error.message || "unknown browser error");
    setStatus("DEVICE TEST FAILED", "error");
  } finally {
    deviceDiagnosticRunning = false;
    deviceDiagnosticRunButton.disabled = !modelScene;
    deviceDiagnosticRunButton.textContent = "Run 5-second test";
  }
}

function exportDeviceDiagnosticReport() {
  if (!lastDeviceDiagnosticReport) return;
  const blob = new Blob([JSON.stringify(lastDeviceDiagnosticReport, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "violin-prince-device-diagnostic.json";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function setModelControlsEnabled(enabled) {
  deviceDiagnosticRunButton.disabled = !enabled || deviceDiagnosticRunning;
  deviceDiagnosticExportButton.disabled = !enabled || !lastDeviceDiagnosticReport;
  compareModeButton.disabled = !enabled;
  [assembleButton, explodeButton, incomingButton, outgoingButton, selectedPartInButton, selectedPartOutButton, labelsButton, resetButton].forEach((button) => {
    button.disabled = !enabled;
  });
  selectedFocusButton.disabled = !enabled || !selectedCandidateRegionId;
  selectedCameraAngle.disabled = !enabled || !selectedCandidateRegionId;
  selectedIsolateButton.disabled = !enabled || !selectedCandidateRegionId;
  selectedRestoreButton.disabled = !enabled || !visibilityBeforeIsolation;
  explosionLayoutButtons.forEach((button) => { button.disabled = !enabled; });
}

function disposeObjectTree(root) {
  if (!root) return;
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();
  const imageBitmaps = new Set();

  const collectImageBitmaps = (image) => {
    if (Array.isArray(image)) {
      image.forEach(collectImageBitmaps);
      return;
    }
    if (typeof ImageBitmap !== "undefined" && image instanceof ImageBitmap) {
      imageBitmaps.add(image);
    }
  };

  root.traverse((object) => {
    if (object.geometry && !geometries.has(object.geometry)) {
      geometries.add(object.geometry);
      object.geometry.dispose();
    }

    if (object.material) {
      const list = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of list) {
        if (!material || materials.has(material)) continue;
        materials.add(material);
        for (const value of Object.values(material)) {
          if (value?.isTexture && !textures.has(value)) {
            textures.add(value);
            collectImageBitmaps(value.image || value.source?.data);
            value.dispose();
          }
        }
        material.dispose();
      }
    }
  });

  // Three.js disposes GPU texture resources, but ImageBitmap pixel buffers
  // must also be closed explicitly to release their CPU-side memory.
  for (const bitmap of imageBitmaps) bitmap.close();
}

function installModel(gltf, fileName) {
  clearGeometryIslandSelection();
  deselectPart();
  if (modelMixer && modelScene) {
    modelMixer.stopAllAction();
    modelMixer.uncacheRoot(modelScene);
  }
  modelMixer = null;
  activeAnimationAction = null;
  modelAnimations = [];

  if (modelScene) {
    for (const region of candidateRegions) {
      region.labelAnchorElement?.remove();
      region.labelElement?.remove();
      region.labelAnchorElement = null;
      region.labelElement = null;
      region.labelLeaderElement = null;
      region.labelObject = null;
      region.button = null;
    }
    modelWrapper.remove(modelScene);
    disposeObjectTree(modelScene);
  }

  if (visibilityBeforeIsolation) restoreComponentVisibility();
  cameraTransition = null;
  if (controls) controls.enableDamping = true;
  explodedViewRequested = false;
  explodedCameraFramed = false;
  resumeAutoRotateAfterCameraTransition = false;
  regionSeparationTransitions.clear();
  reframeAfterSeparation = false;
  if (controls) controls.autoRotate = true;
  candidateAssemblyReady = false;
  lastDeviceDiagnosticReport = null;
  deviceDiagnosticRunButton.disabled = true;
  deviceDiagnosticExportButton.disabled = true;
  deviceDiagnosticSummary.textContent = "Load the inspected violin to enable the five-second device test.";
  deviceDiagnosticReport.hidden = true;
  deviceDiagnosticReport.textContent = "";
  creatorReviewDetails.hidden = true;
  creatorReviewInitialized = false;
  creatorReviewEntries = new Map();
  creatorNamesApplied = false;
  for (const region of candidateRegions) {
    region.label = getCreatorSourceLabel(region);
    region.shortLabel = getCreatorSourceShortLabel(region);
  }
  viewer.classList.remove("is-component-pick-ready");
  componentPointerDown = null;
  if (moveGizmoDrag) finishMoveGizmoDrag(null, true);
  moveGizmoEnabled = false;
  if (moveGizmoGroup) moveGizmoGroup.visible = false;
  moveGizmoWasReady = false;
  moveGizmoReferenceDistance = 0;
  if (moveGizmoGroup) moveGizmoGroup.scale.setScalar(1);
  regionMotionGroups = [];
  regionSeparationTransitions.clear();
  reframeAfterSeparation = false;
  componentTuningOverrides.clear();
  componentTimelineOverrides.clear();
  componentFocusScales.clear();
  focusedRegionId = null;
  syncComponentFocusControls(null);
  syncMotionTuningControls(null);
  componentSequenceMotion = null;
  explosionMotion = {
    from: 0, to: 0, startedAt: performance.now(), duration: 850, active: false, expanded: false
  };
  incomingButton.classList.remove("is-active");
  outgoingButton.classList.remove("is-active");
  incomingButton.setAttribute("aria-pressed", "false");
  outgoingButton.setAttribute("aria-pressed", "false");
  assembleButton.classList.add("is-active");
  explodeButton.classList.remove("is-active");
  assembleButton.setAttribute("aria-pressed", "true");
  explodeButton.setAttribute("aria-pressed", "false");
  activeComponentHighlights = [];
  partRecords = [];
  selectedRecord = null;
  selectedCandidateRegionId = null;
  selectedPartInButton.disabled = true;
  selectedPartOutButton.disabled = true;
  modelScene = gltf.scene;
  modelWrapper.add(modelScene);

  // The page's scroll experience may already have scaled or shifted modelWrapper.
  // Bounds must be measured in the model's own coordinate space, not under that
  // presentation transform, otherwise the root is offset twice and the violin
  // can be pushed out of the camera frustum.
  const presentationPosition = modelWrapper.position.clone();
  const presentationQuaternion = modelWrapper.quaternion.clone();
  const presentationScale = modelWrapper.scale.clone();
  modelWrapper.position.set(0, 0, 0);
  modelWrapper.quaternion.identity();
  modelWrapper.scale.set(1, 1, 1);
  modelWrapper.updateMatrixWorld(true);

  const boundsBeforeCenter = new THREE.Box3().setFromObject(modelScene);
  const center = boundsBeforeCenter.getCenter(new THREE.Vector3());
  modelScene.position.sub(center);
  modelScene.updateMatrixWorld(true);

  const centeredBounds = new THREE.Box3().setFromObject(modelScene);
  const sphere = centeredBounds.getBoundingSphere(new THREE.Sphere());
  modelRadius = Math.max(sphere.radius, 0.2);

  modelWrapper.position.copy(presentationPosition);
  modelWrapper.quaternion.copy(presentationQuaternion);
  modelWrapper.scale.copy(presentationScale);
  modelWrapper.updateMatrixWorld(true);

  const measured = collectParts(modelScene);
  modelAnimations = Array.isArray(gltf.animations) ? gltf.animations : [];
  modelMixer = modelAnimations.length ? new THREE.AnimationMixer(modelScene) : null;
  modelClock.start();

  buildInspector();
  renderSceneAudit(measured, modelAnimations);
  fitCamera(true);
  updateScrollExperience();
  setLabelsVisible(true);
  setModelControlsEnabled(partRecords.length > 0);

  loadingCard.classList.add("is-hidden");
  modelError.hidden = true;

  if (!partRecords.length) {
    setStatus("MODEL LOADED · NO MESH NODES", "error");
  } else {
    setStatus("MODEL LOADED · " + partRecords.length + " MESH NODES", "ready");
  }

  console.info("Original violin model loaded", {
    fileName,
    nodeCount: measured.nodeCount,
    meshNodeCount: measured.meshCount,
    skinnedMeshCount: measured.skinnedMeshCount,
    boneCount: measured.boneCount,
    triangleCount: measured.triangleCount,
    animationClips: modelAnimations.map((clip) => ({ name: clip.name, duration: clip.duration })),
    nodeNames: partRecords.map((part) => part.rawName || "(unnamed)"),
    assetCopyright: gltf.parser?.json?.asset?.copyright || "(not provided in asset metadata)"
  });

  if (partRecords.length) selectPart(partRecords[0]);
  if (partRecords.length === 1) {
    partsIntro.textContent = "This file contains one render mesh. Check the Scene & rig audit for its complete node and bone hierarchy.";
  } else {
    partsIntro.textContent = "Loaded " + partRecords.length + " mesh objects from " + fileName + ". Select a marker or list item to inspect the corresponding node.";
  }
}

function showLoadError(error) {
  console.error("Original violin GLB parse failed:", error);
  loadingCard.classList.add("is-hidden");
  modelError.hidden = false;
  setStatus("GLB COULD NOT BE READ", "error");
  errorCopy.textContent = "This file could not be read as a valid GLB or Sketchfab glTF ZIP. Choose the original model download, not an OBJ or STL export.";
  setModelControlsEnabled(Boolean(partRecords.length));
}

function parseGltfData(loader, data, resourcePath = "") {
  return new Promise((resolve, reject) => {
    loader.parse(data, resourcePath, resolve, reject);
  });
}

function mimeTypeForPath(path) {
  const extension = path.split(".").pop()?.toLowerCase();
  const types = {
    bin: "application/octet-stream",
    png: "image/png",
    jpg: "image/jpeg",
    jpeg: "image/jpeg",
    webp: "image/webp",
    gif: "image/gif",
    ktx2: "image/ktx2"
  };
  return types[extension] || "application/octet-stream";
}

async function parseSketchfabZip(buffer) {
  const archive = unzipSync(new Uint8Array(buffer));
  const names = Object.keys(archive);
  const glbPath = names.find((name) => /\.glb$/i.test(name));

  if (glbPath) {
    const bytes = archive[glbPath];
    const glbBuffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    return { gltf: await parseGltfData(new GLTFLoader(), glbBuffer), cleanup: null };
  }

  const gltfPath = names.find((name) => /\.gltf$/i.test(name));
  if (!gltfPath) {
    throw new Error("The ZIP contains neither a .glb nor a .gltf scene.");
  }

  const slash = gltfPath.lastIndexOf("/");
  const modelDirectory = slash >= 0 ? gltfPath.slice(0, slash + 1) : "";
  const manager = new THREE.LoadingManager();
  const objectUrls = new Map();

  for (const name of names) {
    const fileBytes = archive[name];
    if (!fileBytes || name.endsWith("/")) continue;
    const blob = new Blob([fileBytes], { type: mimeTypeForPath(name) });
    objectUrls.set(name.replace(/\\/g, "/"), URL.createObjectURL(blob));
  }

  manager.setURLModifier((requestedUrl) => {
    let resolvedPath = requestedUrl;
    try {
      const parsed = new URL(
        requestedUrl,
        "https://violin-prince-archive.invalid/" + modelDirectory
      );
      resolvedPath = decodeURIComponent(parsed.pathname).replace(/^\/+/, "");
    } catch {
      resolvedPath = decodeURIComponent(String(requestedUrl)).replace(/^\.\//, "");
    }

    const normalized = resolvedPath.replace(/\\/g, "/");
    const exact = objectUrls.get(normalized);
    if (exact) return exact;

    const withoutRoot = normalized.startsWith(modelDirectory)
      ? normalized.slice(modelDirectory.length)
      : normalized;
    const basename = withoutRoot.split("/").pop();
    const matches = [...objectUrls.entries()].filter(
      ([name]) => name.split("/").pop() === basename
    );
    if (matches.length === 1) return matches[0][1];

    return requestedUrl;
  });

  try {
    const jsonText = strFromU8(archive[gltfPath]);
    const gltf = await parseGltfData(
      new GLTFLoader(manager),
      jsonText,
      "https://violin-prince-archive.invalid/" + modelDirectory
    );
    return {
      gltf,
      cleanup: () => objectUrls.forEach((url) => URL.revokeObjectURL(url))
    };
  } catch (error) {
    objectUrls.forEach((url) => URL.revokeObjectURL(url));
    throw error;
  }
}

async function loadModelFile(file) {
  if (!file) return;

  // Any new selection supersedes an older parse, including rejected files.
  const attempt = ++loadAttempt;
  const extension = file.name.split(".").pop()?.toLowerCase();
  const isGlb = extension === "glb" || file.type === "model/gltf-binary";
  const isZip = extension === "zip" ||
    file.type === "application/zip" ||
    file.type === "application/x-zip-compressed";

  if (!isGlb && !isZip) {
    showLoadError(new Error("Expected a .glb file or a Sketchfab .zip download."));
    return;
  }

  if (file.size > 50 * 1024 * 1024) {
    showLoadError(new Error("The selected model archive is larger than this prototype's 50 MB safety limit."));
    return;
  }

  modelError.hidden = true;
  loadingCard.classList.remove("is-hidden");
  loadingKicker.textContent = "READING ORIGINAL ASSET";
  loadingTitle.textContent = "Opening " + file.name;
  loadingCopy.textContent = "Parsing the model locally in this browser. The file is not uploaded to the website or GitHub.";
  setStatus("READING ORIGINAL MODEL", "loading");
  setModelControlsEnabled(false);

  let cleanup = null;
  let parsedScene = null;
  try {
    const buffer = await file.arrayBuffer();
    if (attempt !== loadAttempt) return;

    let gltf;
    if (isGlb) {
      gltf = await parseGltfData(new GLTFLoader(), buffer);
    } else {
      const parsed = await parseSketchfabZip(buffer);
      gltf = parsed.gltf;
      cleanup = parsed.cleanup;
    }
    parsedScene = gltf.scene;

    if (attempt !== loadAttempt) {
      disposeObjectTree(parsedScene);
      cleanup?.();
      return;
    }

    installModel(gltf, file.name);
    parsedScene = null;
    cleanup?.();
  } catch (error) {
    if (parsedScene && parsedScene !== modelScene) {
      disposeObjectTree(parsedScene);
    }
    cleanup?.();
    if (attempt === loadAttempt) showLoadError(error);
  }
}

function openModelPicker() {
  fileInput.click();
}

function installDropTarget() {
  viewer.addEventListener("dragenter", (event) => {
    event.preventDefault();
    viewer.classList.add("is-dragging");
  });

  viewer.addEventListener("dragover", (event) => {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    viewer.classList.add("is-dragging");
  });

  viewer.addEventListener("dragleave", (event) => {
    if (event.target === viewer) viewer.classList.remove("is-dragging");
  });

  viewer.addEventListener("drop", (event) => {
    event.preventDefault();
    viewer.classList.remove("is-dragging");
    const file = event.dataTransfer?.files?.[0];
    if (file) loadModelFile(file);
  });
}

function animate() {
  animationFrame = requestAnimationFrame(animate);
  const now = performance.now();

  if (candidateAssemblyReady && componentSequenceMotion?.mode === "hold") {
    const heldSequence = componentSequenceMotion;
    if (now >= heldSequence.exitAt) {
      playComponentSequence("exit", heldSequence.targetRegionId, {
        delayOverride: 0,
        durationOverride: heldSequence.exitDuration
      });
    }
  } else if (candidateAssemblyReady && componentSequenceMotion) {
    const sequence = componentSequenceMotion;
    for (const motion of regionMotionGroups) {
      if (sequence.targetRegionId && motion.region.id !== sequence.targetRegionId) continue;
      const localTime = now - sequence.startedAt - motion.sequenceDelay;
      const rawProgress = clamp(localTime / motion.sequenceDuration, 0, 1);
      const progress = getPresetProgress(rawProgress, sequence.mode, motion.sequencePresetId);
      motion.group.position.lerpVectors(motion.sequenceFrom, motion.sequenceTo, progress);
      motion.group.position.addScaledVector(motion.sequenceArc, Math.sin(Math.PI * progress));
      motion.pivot.rotation.set(
        lerp(motion.sequenceRotationFrom.x, motion.sequenceRotationTo.x, progress),
        lerp(motion.sequenceRotationFrom.y, motion.sequenceRotationTo.y, progress),
        lerp(motion.sequenceRotationFrom.z, motion.sequenceRotationTo.z, progress)
      );
      const labelProgress = sequence.mode === "enter"
        ? clamp((rawProgress - 0.28) / 0.58, 0, 1)
        : 1 - easeOutCubic(rawProgress);
      setRegionLabelProgress(motion.region, labelProgress);
    }

    if (now >= sequence.startedAt + sequence.duration) {
      for (const motion of regionMotionGroups) {
        if (sequence.targetRegionId && motion.region.id !== sequence.targetRegionId) continue;
        motion.group.position.copy(motion.sequenceTo);
        motion.pivot.rotation.set(
          motion.sequenceRotationTo.x,
          motion.sequenceRotationTo.y,
          motion.sequenceRotationTo.z
        );
        setRegionLabelProgress(motion.region, sequence.mode === "enter" ? 1 : 0);
      }
      if (sequence.cycle && sequence.mode === "enter") {
        incomingButton.classList.remove("is-active");
        outgoingButton.classList.remove("is-active");
        incomingButton.setAttribute("aria-pressed", "false");
        outgoingButton.setAttribute("aria-pressed", "false");
        componentSequenceMotion = {
          mode: "hold",
          targetRegionId: sequence.targetRegionId,
          previousPresetExpanded: sequence.previousPresetExpanded,
          startedAt: now,
          exitAt: now + (prefersReducedMotion() ? 0 : sequence.cycle.holdDuration + sequence.cycle.exitDelay),
          exitDuration: sequence.cycle.exitDuration
        };
        setStatus("HOLDING · TIMELINE PREVIEW", "ready");
      } else {
        componentSequenceMotion = null;
        incomingButton.classList.remove("is-active");
        outgoingButton.classList.remove("is-active");
        incomingButton.setAttribute("aria-pressed", "false");
        outgoingButton.setAttribute("aria-pressed", "false");
        const presetExpanded = sequence.targetRegionId
          ? sequence.previousPresetExpanded
          : sequence.mode === "exit";
        assembleButton.classList.toggle("is-active", !presetExpanded);
        explodeButton.classList.toggle("is-active", presetExpanded);
        assembleButton.setAttribute("aria-pressed", String(!presetExpanded));
        explodeButton.setAttribute("aria-pressed", String(presetExpanded));
        if (!sequence.targetRegionId) {
          if (sequence.mode === "exit") {
            explodedViewRequested = true;
            frameExplodedAssembly();
          } else if (explodedViewRequested || explodedCameraFramed) {
            explodedViewRequested = false;
            frameAssembledOverview();
          }
        }
        setStatus(sequence.mode === "enter" ? "COMPONENT ENTRANCE COMPLETE" : "COMPONENT EXIT COMPLETE", "ready");
      }
    }
  } else if (candidateAssemblyReady && explosionMotion.active) {
    let allTransitionsComplete = true;
    for (const motion of regionMotionGroups) {
      const elapsed = clamp((now - explosionMotion.startedAt) / motion.transitionDuration, 0, 1);
      const amount = getPresetProgress(
        elapsed,
        explosionMotion.expanded ? "exit" : "enter",
        motion.tuning.presetId
      );
      motion.group.position.lerpVectors(motion.transitionFrom, motion.transitionTo, amount);
      setRegionLabelProgress(
        motion.region,
        lerp(motion.transitionLabelFrom, motion.transitionLabelTo, amount)
      );
      motion.group.position.addScaledVector(motion.transitionArc, Math.sin(Math.PI * amount));
      motion.pivot.rotation.set(
        lerp(motion.transitionRotationFrom.x, motion.transitionRotationTo.x, amount),
        lerp(motion.transitionRotationFrom.y, motion.transitionRotationTo.y, amount),
        lerp(motion.transitionRotationFrom.z, motion.transitionRotationTo.z, amount)
      );
      if (elapsed < 1) allTransitionsComplete = false;
    }
    if (allTransitionsComplete) {
      explosionMotion.active = false;
      if (explosionMotion.expanded && explodedViewRequested) frameExplodedAssembly();
    }
  } else if (!candidateAssemblyReady) {
    const amount = explosionMotion.active ? getCurrentExplosion(now) : explosionMotion.to;
    for (const record of partRecords) {
      record.mesh.position.lerpVectors(record.basePosition, record.explodedPosition, amount);
    }
    if (explosionMotion.active && amount >= 1) explosionMotion.active = false;
  }

  if (candidateAssemblyReady && regionSeparationTransitions.size) {
    for (const [regionId, transition] of [...regionSeparationTransitions.entries()]) {
      const motion = regionMotionGroups.find((item) => item.region.id === regionId);
      if (!motion) {
        regionSeparationTransitions.delete(regionId);
        continue;
      }
      const raw = clamp((now - transition.startedAt) / transition.duration, 0, 1);
      motion.group.position.lerpVectors(transition.from, transition.to, easeOutCubic(raw));
      if (raw >= 1) {
        motion.group.position.copy(transition.to);
        regionSeparationTransitions.delete(regionId);
      }
    }
    if (!regionSeparationTransitions.size && reframeAfterSeparation) {
      reframeAfterSeparation = false;
      if (isExplodedCompositionActive()) frameExplodedAssembly();
    }
  }

  if (cameraTransition && camera && controls) {
    const transition = cameraTransition;
    const raw = clamp((now - transition.startedAt) / transition.duration, 0, 1);
    const amount = easeOutCubic(raw);
    camera.position.lerpVectors(transition.fromPosition, transition.toPosition, amount);
    controls.target.lerpVectors(transition.fromTarget, transition.toTarget, amount);
    if (transition.fromUp && transition.toUp) {
      camera.up.lerpVectors(transition.fromUp, transition.toUp, amount).normalize();
    }
    if (raw >= 1) {
      camera.position.copy(transition.toPosition);
      controls.target.copy(transition.toTarget);
      if (transition.toUp) camera.up.copy(transition.toUp);
      controls.update();
      camera.position.copy(transition.toPosition);
      camera.lookAt(transition.toTarget);
      controls.enableDamping = true;
      cameraTransition = null;
      if (resumeAutoRotateAfterCameraTransition) {
        resumeAutoRotateAfterCameraTransition = false;
        controls.autoRotate = true;
      }
    }
  }
  if (controls) controls.update();
  if (candidateAssemblyReady && now - lastCandidateLabelLayoutAt >= LABEL_LAYOUT_INTERVAL_MS) {
    lastCandidateLabelLayoutAt = now;
    camera.updateMatrixWorld(true);
    modelScene?.updateMatrixWorld(true);
    updateCandidateLabelLayout();
  }
  syncMoveGizmoAvailability();
  updateMoveGizmoScale();
  if (renderer) renderer.render(scene, camera);
  if (modelMixer) modelMixer.update(modelClock.getDelta());
  else modelClock.getDelta();

  if (labelRenderer) labelRenderer.render(scene, camera);
}

assembleButton.addEventListener("click", () => setExploded(false));
explodeButton.addEventListener("click", () => setExploded(true));
incomingButton.addEventListener("click", () => playComponentSequence("enter"));
outgoingButton.addEventListener("click", () => playComponentSequence("exit"));
selectedPartInButton.addEventListener("click", () => {
  if (selectedCandidateRegionId) playComponentSequence("enter", selectedCandidateRegionId);
});
selectedPartOutButton.addEventListener("click", () => {
  if (selectedCandidateRegionId) playComponentSequence("exit", selectedCandidateRegionId);
});
selectedFocusButton.addEventListener("click", focusSelectedComponent);
compareModeButton.addEventListener("click", () => setComparisonMode(!comparisonModeActive));
compareClearButton.addEventListener("click", () => {
  comparedRegionIds.clear();
  updateComparisonUI();
  setStatus("COMPARISON CLEARED", "ready");
});
creatorReviewExportButton.addEventListener("click", exportCreatorReview);
creatorReviewImportButton.addEventListener("click", () => creatorReviewFileInput.click());
creatorReviewFileInput.addEventListener("change", () => importCreatorReviewFile(creatorReviewFileInput.files?.[0]));
creatorReviewApplyButton.addEventListener("click", applyCreatorApprovedNames);
creatorReviewRestoreButton.addEventListener("click", restoreCreatorProvisionalNames);
deviceDiagnosticRunButton.addEventListener("click", runDeviceDiagnostics);
deviceDiagnosticExportButton.addEventListener("click", exportDeviceDiagnosticReport);
selectedCameraAngle.addEventListener("change", focusSelectedComponent);
selectedIsolateButton.addEventListener("click", isolateSelectedComponent);
selectedRestoreButton.addEventListener("click", restoreComponentVisibility);
moveGizmoToggleButton.addEventListener("click", () => {
  if (!selectedCandidateRegionId || !isExplodedCompositionActive()) return;
  moveGizmoEnabled = !moveGizmoEnabled;
  syncMoveGizmoAvailability(true);
  setStatus(moveGizmoEnabled ? "WORLD-AXIS MOVE HANDLES READY" : "MOVE HANDLES HIDDEN", "ready");
});
explosionLayoutButtons.forEach((button) => {
  button.addEventListener("click", () => applyExplosionLayoutPreset(button.dataset.explosionLayout));
});
syncExplosionLayoutControls();
motionSeparationInput.addEventListener("input", () => updateSelectedMotionTuning("separation", motionSeparationInput.value));
focusZoomInput.addEventListener("input", () => updateSelectedFocusZoom(focusZoomInput.value));
motionAxisInputs.x.addEventListener("input", () => updateSelectedMotionTuning("offsetX", motionAxisInputs.x.value));
motionAxisInputs.y.addEventListener("input", () => updateSelectedMotionTuning("offsetY", motionAxisInputs.y.value));
motionAxisInputs.z.addEventListener("input", () => updateSelectedMotionTuning("offsetZ", motionAxisInputs.z.value));
motionDistanceInput.addEventListener("input", () => updateSelectedMotionTuning("distance", motionDistanceInput.value));
motionRotationInput.addEventListener("input", () => updateSelectedMotionTuning("rotation", motionRotationInput.value));
motionSpeedInput.addEventListener("input", () => updateSelectedMotionTuning("speed", motionSpeedInput.value));
motionResetButton.addEventListener("click", resetSelectedMotionTuning);
motionPresetButtons.forEach((button) => {
  button.addEventListener("click", () => applySelectedMotionPreset(button.dataset.motionPreset));
});
motionPathInputs.enter.addEventListener("change", () =>
  updateSelectedMotionPath("enter", motionPathInputs.enter.value));
motionPathInputs.exit.addEventListener("change", () =>
  updateSelectedMotionPath("exit", motionPathInputs.exit.value));
motionLabelInputs.enter.addEventListener("change", () =>
  updateSelectedLabelMotion("enter", motionLabelInputs.enter.value));
motionLabelInputs.exit.addEventListener("change", () =>
  updateSelectedLabelMotion("exit", motionLabelInputs.exit.value));
for (const [key, input] of Object.entries(timelineInputs)) {
  input.addEventListener("change", () => updateSelectedTimeline(key, input.value));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") input.blur();
  });
}
timelinePreviewButton.addEventListener("click", previewSelectedTimeline);
rigReadinessExportButton.addEventListener("click", exportRigReadinessReport);
motionTuning.addEventListener("toggle", () => {
  partsPanel.classList.toggle("is-motion-open", motionTuning.open);
  if (!motionTuning.open) return;
  sceneAudit.open = false;
  const body = motionTuning.querySelector(".motion-tuning-body");
  if (body) body.scrollTop = 0;
  requestAnimationFrame(() => {
    const panelRect = partsPanel.getBoundingClientRect();
    const motionRect = motionTuning.getBoundingClientRect();
    const targetTop = partsPanel.scrollTop + motionRect.top - panelRect.top - 8;
    partsPanel.scrollTo({
      top: Math.max(0, targetTop),
      behavior: prefersReducedMotion() ? "auto" : "smooth"
    });
  });
});
labelsButton.addEventListener("click", () => setLabelsVisible(!labelsVisible));
resetButton.addEventListener("click", resetView);
chooseFileButton.addEventListener("click", openModelPicker);
errorChooseFileButton.addEventListener("click", openModelPicker);
fileInput.addEventListener("change", () => {
  const file = fileInput.files?.[0];
  if (file) loadModelFile(file);
  fileInput.value = "";
});
window.addEventListener("scroll", updateScrollExperience, { passive: true });
window.addEventListener("resize", updateScrollExperience, { passive: true });

try {
  createThreeScene();
  updateScrollExperience();
  setStatus("WAITING FOR ORIGINAL GLB", "idle");
  setModelControlsEnabled(false);
  installDropTarget();
  animate();
} catch (error) {
  console.error(error);
  showLoadError(error);
}

window.addEventListener("pagehide", () => {
  cancelAnimationFrame(animationFrame);
  resizeObserver?.disconnect();
  controls?.dispose();
  if (moveGizmoGroup) {
    moveGizmoGroup.traverse((object) => {
      object.geometry?.dispose?.();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      materials.filter(Boolean).forEach((material) => {
        if (material.map) material.map.dispose();
        material.dispose();
      });
    });
  }
  renderer?.dispose();
});
