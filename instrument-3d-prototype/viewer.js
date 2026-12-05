import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/addons/renderers/CSS2DRenderer.js";
import { unzipSync, strFromU8 } from "fflate";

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
const selectedPart = $("#selected-part");
const labelsButton = $("#labels-btn");
const assembleButton = $("#assemble-btn");
const explodeButton = $("#explode-btn");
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
const geometryIslands = $("#geometry-islands");
let activeIslandOverlays = [];
let activeIslandButton = null;

const candidateRegions = [
  {
    id: "body",
    label: "Body surface candidates",
    confidence: "High · region only",
    note: "Two dominant body surfaces and paired outer-side candidates",
    members: [{ meshIndex: 0, ranks: [1, 2, 25, 26] }]
  },
  {
    id: "neck",
    label: "Neck / string-path candidates",
    confidence: "Medium · region only",
    note: "Elongated islands following the instrument's long axis",
    members: [{ meshIndex: 0, ranks: [3, 4, 5, 6, 7, 9, 31, 35, 59] }]
  },
  {
    id: "scroll",
    label: "Scroll / pegbox candidates",
    confidence: "Medium · region only",
    note: "Dense cluster around the upper scroll and pegbox end",
    members: [
      { meshIndex: 0, ranks: [11, 13, 14, 15, 16, 18, 28, 29, 30, 33, 34, 36, 37] },
      { meshIndex: 1, ranks: [1, 2, 3, 4, 5, 6, 7, 8, 9] }
    ]
  },
  {
    id: "bridge",
    label: "Bridge-area candidates",
    confidence: "Low · visual review needed",
    note: "Small transverse islands near the central string crossing",
    members: [{ meshIndex: 0, ranks: [8, 10, 27, 32, 38, 39, 40, 41, 42, 43, 44, 45, 47, 48] }]
  },
  {
    id: "f-holes",
    label: "F-hole-area candidates",
    confidence: "Low · visual review needed",
    note: "Paired curved surfaces in the central body region",
    members: [{ meshIndex: 0, ranks: [23, 24] }]
  },
  {
    id: "tail",
    label: "Tail-end candidates",
    confidence: "Medium · region only",
    note: "Lower-end cluster including a long central surface",
    members: [{ meshIndex: 0, ranks: [12, 17, 19, 20, 21, 22] }]
  }
];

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
let explosionMotion = { from: 0, to: 0, startedAt: 0, duration: 850 };
let currentExplosion = 0;
let defaultCameraPosition = new THREE.Vector3();
let defaultTarget = new THREE.Vector3();
let modelRadius = 0.4;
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
    antialias: true,
    powerPreference: "low-power"
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.setClearColor(0x000000, 0);
  renderer.domElement.setAttribute("aria-label", "Three-dimensional violin model. Drag to rotate and scroll to zoom.");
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
  resizeRenderer();
}

function resizeRenderer() {
  if (!renderer || !camera || !viewer) return;
  const width = Math.max(1, viewer.clientWidth);
  const height = Math.max(1, viewer.clientHeight);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.setSize(width, height, false);
  labelRenderer.setSize(width, height);
  if (modelRadius > 0.01) fitCamera(false);
}

function fitCamera(resetTarget) {
  if (!camera || !controls || !modelWrapper) return;
  const portraitFactor = camera.aspect < 0.78 ? 1.16 : 1;
  const distance = Math.max(1.15, modelRadius * 3.45 * portraitFactor);
  const direction = new THREE.Vector3(0.53, 0.18, 1).normalize();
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

function clearGeometryIslandSelection() {
  for (const entry of activeIslandOverlays) {
    entry.parent.remove(entry.object);
    entry.object.geometry.dispose();
    entry.object.material.dispose();
  }
  activeIslandOverlays = [];
  activeIslandButton?.classList.remove("is-active");
  activeIslandButton = null;

  selectedPart.querySelector(".selected-index").textContent = "—";
  selectedPart.querySelector(".selected-copy strong").textContent = "No component selected";
  selectedPart.querySelector(".selected-copy small").textContent =
    "Select a mesh, candidate zone, or topology island to inspect it.";
  setStatus("MODEL READY", "ready");
}

function buildIslandOverlay(record, island) {
  const source = record.mesh.geometry;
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
  record.mesh.add(overlay);
  activeIslandOverlays.push({ parent: record.mesh, object: overlay });
  return true;
}

function selectGeometryIsland(record, island, button) {
  clearGeometryIslandSelection();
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

function selectCandidateRegion(region, button) {
  clearGeometryIslandSelection();

  let selectedTriangles = 0;
  let selectedIslands = 0;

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

  if (!selectedIslands) {
    setStatus("CANDIDATE REGION NOT AVAILABLE", "error");
    return;
  }

  activeIslandButton = button;
  button.classList.add("is-active");

  selectedPart.querySelector(".selected-index").textContent =
    String(selectedIslands).padStart(2, "0");
  selectedPart.querySelector(".selected-copy strong").textContent = region.label;
  selectedPart.querySelector(".selected-copy small").textContent =
    selectedIslands + " topology islands · " + selectedTriangles.toLocaleString() +
    " triangles · " + region.confidence;

  setStatus(region.id.toUpperCase() + " REGION HIGHLIGHTED", "ready");
}

function renderGeometryIslandAudit(records) {
  geometryIslands.replaceChildren();

  const note = document.createElement("p");
  note.className = "geometry-island-note";
  note.textContent = "Candidate zones group topology IDs by measured position and shape. They are inspection aids, not approved physical-part labels.";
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
    button.title = region.note + " · " + region.confidence;

    const name = document.createElement("strong");
    name.textContent = region.label;

    const confidence = document.createElement("small");
    confidence.textContent = region.confidence;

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

    result.largest.slice(0, 30).forEach((island, index) => {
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
  clearGeometryIslandSelection();
  if (selectedRecord && selectedRecord !== record) clearHighlight(selectedRecord);
  selectedRecord = record;
  clearHighlight(record);
  applyHighlight(record);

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
}

function deselectPart() {
  if (selectedRecord) clearHighlight(selectedRecord);
  selectedRecord = null;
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
}

function getCurrentExplosion(now) {
  const elapsed = clamp((now - explosionMotion.startedAt) / explosionMotion.duration, 0, 1);
  const amount = easeOutCubic(elapsed);
  return lerp(explosionMotion.from, explosionMotion.to, amount);
}

function setExploded(exploded) {
  const now = performance.now();
  const current = getCurrentExplosion(now);
  explosionMotion = {
    from: current,
    to: exploded ? 1 : 0,
    startedAt: now,
    duration: 900
  };
  assembleButton.classList.toggle("is-active", !exploded);
  explodeButton.classList.toggle("is-active", exploded);
  assembleButton.setAttribute("aria-pressed", String(!exploded));
  explodeButton.setAttribute("aria-pressed", String(exploded));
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
  setExploded(false);
  deselectPart();
  clearGeometryIslandSelection();
  fitCamera(true);
}

function setModelControlsEnabled(enabled) {
  [assembleButton, explodeButton, labelsButton, resetButton].forEach((button) => {
    button.disabled = !enabled;
  });
}

function disposeObjectTree(root) {
  if (!root) return;
  root.traverse((object) => {
    if (object.geometry) object.geometry.dispose();
    if (object.material) {
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) {
        for (const value of Object.values(material)) {
          if (value && value.isTexture) value.dispose();
        }
        material.dispose();
      }
    }
  });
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
    modelWrapper.remove(modelScene);
    disposeObjectTree(modelScene);
  }

  partRecords = [];
  selectedRecord = null;
  modelScene = gltf.scene;
  modelWrapper.add(modelScene);

  const boundsBeforeCenter = new THREE.Box3().setFromObject(modelScene);
  const center = boundsBeforeCenter.getCenter(new THREE.Vector3());
  modelScene.position.sub(center);
  modelScene.updateMatrixWorld(true);

  const centeredBounds = new THREE.Box3().setFromObject(modelScene);
  const sphere = centeredBounds.getBoundingSphere(new THREE.Sphere());
  modelRadius = Math.max(sphere.radius, 0.2);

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

  const attempt = ++loadAttempt;
  modelError.hidden = true;
  loadingCard.classList.remove("is-hidden");
  loadingKicker.textContent = "READING ORIGINAL ASSET";
  loadingTitle.textContent = "Opening " + file.name;
  loadingCopy.textContent = "Parsing the model locally in this browser. The file is not uploaded to the website or GitHub.";
  setStatus("READING ORIGINAL MODEL", "loading");
  setModelControlsEnabled(false);

  let cleanup = null;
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

    if (attempt !== loadAttempt) {
      cleanup?.();
      return;
    }

    installModel(gltf, file.name);
    cleanup?.();
  } catch (error) {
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
  currentExplosion = getCurrentExplosion(now);

  for (const record of partRecords) {
    record.mesh.position.lerpVectors(record.basePosition, record.explodedPosition, currentExplosion);
  }

  if (controls) controls.update();
  if (renderer) renderer.render(scene, camera);
  if (modelMixer) modelMixer.update(modelClock.getDelta());
  else modelClock.getDelta();

  if (labelRenderer) labelRenderer.render(scene, camera);
}

assembleButton.addEventListener("click", () => setExploded(false));
explodeButton.addEventListener("click", () => setExploded(true));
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
  renderer?.dispose();
});
