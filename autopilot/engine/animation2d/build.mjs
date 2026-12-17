import { readFileSync, mkdirSync, writeFileSync, existsSync, copyFileSync } from "node:fs";
import { resolve, dirname, sep } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { build as bundle } from "esbuild";
import { compileMotionTracks } from "./src/motion-build.mjs";
import { gestureKeyframes } from "./src/contract.mjs";
import { fitCharacterToCanvas } from "./src/character-layout.mjs";
import { fingeringRolesForPerformanceCharacter } from "./src/full-body-performance-contract.mjs";
import { renderStagecraftMarkup, renderStagecraftForegroundMarkup, stagecraftMotionNodeIds, stagecraftNodeCounts } from "./src/stagecraft.mjs";

function parseArgs(argv) {
  const result = {};
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === "--allow-review-candidates") {
      result[argv[index]] = true;
    } else if (argv[index] === "--project" || argv[index] === "--out-dir") {
      result[argv[index]] = argv[index + 1];
      index += 1;
    }
  }
  return result;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function gestureKeyframeCount(name) {
  const gesture = gestureKeyframes(name);
  return Object.values(gesture).reduce((maximum, properties) => {
    const longest = Object.values(properties || {}).reduce((count, values) =>
      Math.max(count, Array.isArray(values) ? values.length : 0), 0);
    return Math.max(maximum, longest);
  }, 0);
}

function safe3DSceneId(value) {
  const result = String(value || "").toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
  if (!result || result.length > 48) {
    throw new TypeError("3D Character Library scene ids must contain 1–48 safe characters.");
  }
  return result;
}

function copy3DAsset(spikeRoot, sceneDirectory, relativePath) {
  const relative = String(relativePath || "");
  const parts = relative.split("/");
  if (
    parts.length < 2 || parts[0] !== "assets" ||
    relative.startsWith("/") || relative.includes("\\") ||
    parts.some(part => !part || part === "." || part === "..")
  ) {
    throw new TypeError("The selected 3D Character Library asset must use a safe local assets/ path.");
  }
  const source = resolve(spikeRoot, relative);
  if (!source.startsWith(spikeRoot + sep) || !existsSync(source)) {
    throw new Error("The selected 3D Character Library asset is missing: " + relative);
  }
  const destination = resolve(sceneDirectory, relative);
  mkdirSync(dirname(destination), { recursive: true });
  copyFileSync(source, destination);
}

async function build3DCharacterScene(scene, { outputDirectory, args, projectWidth, projectHeight }) {
  const request = scene.three_d_characters;
  if (request === undefined || request === null) return null;
  if (!request || typeof request !== "object" || Array.isArray(request)) {
    throw new TypeError("Scene " + scene.id + " three_d_characters must be an object.");
  }
  const purpose = String(request.purpose || "production").trim().toLowerCase();
  if (!["review", "production"].includes(purpose)) {
    throw new TypeError("Scene " + scene.id + " 3D character purpose must be review or production.");
  }
  if (purpose === "review" && args["--allow-review-candidates"] !== true) {
    throw new Error(
      "Scene " + scene.id + " uses review-only 3D Character Library candidates. " +
      "Build a non-publishable preview with --allow-review-candidates; scheduled production builds do not enable this flag."
    );
  }
  const performanceDemo = request.performance_demo === true;
  if (performanceDemo && purpose !== "review") {
    throw new Error(
      "The current violin/bow performance props are review-only. " +
      "A production 3D performance must use production-approved props."
    );
  }
  if (request.performance_demo !== undefined && typeof request.performance_demo !== "boolean") {
    throw new TypeError("three_d_characters.performance_demo must be boolean.");
  }
  const leftRole = String(request.left_role || "educator").trim();
  const rightRole = String(request.right_role || "musician").trim();
  if (!leftRole || !rightRole) {
    throw new TypeError("A 3D supporting-character scene needs left_role and right_role.");
  }
  if (Number(projectWidth) !== 720 || Number(projectHeight) !== 1280) {
    throw new TypeError("The current 3D Character Library adapter supports a 720×1280 composition.");
  }
  const sceneStart = Number(scene.start) || 0;
  const sceneDuration = Number(scene.duration);
  if (!Number.isFinite(sceneDuration) || sceneDuration <= 0) {
    throw new TypeError("3D Character Library scenes need a positive scene duration.");
  }

  const animationDirectory = dirname(fileURLToPath(import.meta.url));
  const spikeRoot = resolve(animationDirectory, "3d-character-spike");
  const outputId = safe3DSceneId(scene.id);
  const sceneDirectory = resolve(outputDirectory, "3d-scenes", outputId);
  mkdirSync(resolve(sceneDirectory, "dist"), { recursive: true });
  const layoutPath = resolve(sceneDirectory, "layout.json");
  const prepareScript = resolve(spikeRoot, "prepare_layout.py");
  const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const prepareArgs = [
    prepareScript,
    "--left-role", leftRole,
    "--right-role", rightRole,
    "--purpose", purpose,
    "--output-layout", layoutPath
  ];
  const performanceTimeline = request.performance_timeline;
  if (performanceDemo && performanceTimeline !== undefined) {
    if (!performanceTimeline || typeof performanceTimeline !== "object" || Array.isArray(performanceTimeline) ||
        performanceTimeline.schema_version !== 1 ||
        !String(performanceTimeline.source || "").trim()) {
      throw new TypeError("A 3D violin performance needs a schema-version-1 event timeline with source provenance.");
    }
    const eventMapSource = String(performanceTimeline.event_map_source || "");
    const creatorRecording = eventMapSource === "creator_recording_pitch_analysis";
    const builtinMidi = eventMapSource === "builtin_midi_arrangement";
    if (!creatorRecording && !builtinMidi) {
      throw new TypeError("3D violin performance timelines must identify creator_recording_pitch_analysis or builtin_midi_arrangement.");
    }
    if (builtinMidi && performanceTimeline.source !== "midi:builtin-sampled-violin-arrangement.mid") {
      throw new TypeError("The built-in MIDI event map must identify the registered Violin Prince arrangement.");
    }
    const bpm = Number(performanceTimeline.bpm);
    const confidence = Number(performanceTimeline.confidence);
    const eventDuration = Number(performanceTimeline.duration_seconds);
    const beatTimes = performanceTimeline.beat_times;
    const downbeats = performanceTimeline.downbeats;
    const noteEvents = performanceTimeline.note_events;
    const minimumNotes = builtinMidi ? 2 : 4;
    if (!Number.isFinite(bpm) || bpm < 40 || bpm > 240 ||
        !Number.isFinite(confidence) || confidence < 0.28 || confidence > 1 ||
        !Number.isFinite(eventDuration) || Math.abs(eventDuration - sceneDuration) > 0.08 ||
        !Array.isArray(beatTimes) || beatTimes.length < 2 ||
        !Array.isArray(downbeats) || !Array.isArray(noteEvents) ||
        noteEvents.length < minimumNotes || noteEvents.length > 1000) {
      throw new Error("3D violin performance events do not cover this scene with reliable beat and note timing.");
    }
    const eventDirectory = resolve(sceneDirectory, "assets/performance-events");
    mkdirSync(eventDirectory, { recursive: true });
    const eventFileName = creatorRecording ? "creator-recording.events.json" : "builtin-midi-arrangement.events.json";
    const eventFile = resolve(eventDirectory, eventFileName);
    writeFileSync(eventFile, JSON.stringify({
      schema_version: 1,
      source: String(performanceTimeline.source),
      event_map_source: eventMapSource,
      bpm,
      confidence,
      duration_seconds: eventDuration,
      beat_times: beatTimes,
      downbeats,
      note_events: noteEvents
    }, null, 2) + "\n", "utf8");
    prepareArgs.push("--performance-demo", "--performance-events-file", eventFile);
  } else if (performanceDemo) {
    const performanceEvents = String(
      request.performance_events ||
      "assets/performance-events/builtin-sampled-violin-arrangement.json"
    );
    prepareArgs.push("--performance-demo", "--performance-events", performanceEvents);
  } else if (
    request.performance_events !== undefined ||
    request.performance_timeline !== undefined
  ) {
    throw new TypeError("3D performance event data requires performance_demo:true.");
  }
  const prepared = spawnSync(python, prepareArgs, {
    cwd: spikeRoot,
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024
  });
  if (prepared.error || prepared.status !== 0) {
    const detail = prepared.error?.message || prepared.stderr || prepared.stdout || "unknown layout error";
    throw new Error("3D Character Library selection/layout failed for scene " + scene.id + ": " + detail.trim());
  }

  const layout = JSON.parse(readFileSync(layoutPath, "utf8"));
  const libraryPath = resolve(spikeRoot, "character-library.json");
  const library = JSON.parse(readFileSync(libraryPath, "utf8"));
  if (
    layout.schema_version !== 1 ||
    layout.canvas?.width !== 720 ||
    layout.canvas?.height !== 1280 ||
    layout.presenter_reserved !== true ||
    !Array.isArray(layout.actors) ||
    layout.actors.length !== 2 ||
    Boolean(layout.review_candidate) !== (purpose === "review")
  ) {
    throw new Error("Scene " + scene.id + " did not produce a valid two-actor presenter-safe 3D layout.");
  }
  const characterById = new Map(
    (library.characters || []).map(character => [character.id, character])
  );
  for (const actor of layout.actors) {
    const character = characterById.get(actor.character_id);
    if (!character || character.previewable !== true) {
      throw new Error("3D layout selected an unknown or non-previewable Character Library entry.");
    }
    if (purpose === "review" &&
        (character.status !== "candidate" || character.production_selectable !== false)) {
      throw new Error("3D review layout may select only explicitly inventoried review candidates.");
    }
    if (purpose === "production" &&
        (character.status !== "reviewed" || character.production_selectable !== true ||
         character.visual_review?.approved !== true ||
         !String(character.visual_review?.reference || "").trim())) {
      throw new Error("3D production layout may select only reviewed, explicitly production-selectable characters.");
    }
    copy3DAsset(spikeRoot, sceneDirectory, character.file);
  }

  const hasBowingActor = layout.actors.some(actor => actor.gesture === "bowing");
  if (hasBowingActor) {
    const propsManifestPath = resolve(spikeRoot, "PERFORMANCE-PROPS.json");
    const propsManifest = JSON.parse(readFileSync(propsManifestPath, "utf8"));
    if (purpose !== "review" || propsManifest.review_only !== true) {
      throw new Error("Review-only violin/bow props cannot be used by a production 3D character scene.");
    }
    copyFileSync(propsManifestPath, resolve(sceneDirectory, "PERFORMANCE-PROPS.json"));
    for (const prop of propsManifest.props || []) copy3DAsset(spikeRoot, sceneDirectory, prop.file);
  }
  copyFileSync(libraryPath, resolve(sceneDirectory, "character-library.json"));

  await bundle({
    entryPoints: [resolve(spikeRoot, "src/render.js")],
    bundle: true,
    format: "iife",
    platform: "browser",
    target: ["chrome120"],
    define: {
      __VP_3D_ROOT_SELECTOR__: JSON.stringify('[data-vp-3d-root="' + outputId + '"]')
    },
    outfile: resolve(sceneDirectory, "dist/render.js"),
    legalComments: "none"
  });

  const performanceDuration = Math.max(
    sceneDuration,
    ...layout.actors.map(actor => Number(actor.performance_timeline?.duration_seconds) || 0)
  );
  const compositionId = "vp-3d-" + outputId;
  const compositionDirectory = resolve(outputDirectory, "compositions");
  mkdirSync(compositionDirectory, { recursive: true });
  const compositionHtml = '<template>' +
    '<style>' +
    '*' + '{box-sizing:border-box}' +
    '#' + compositionId + '{position:absolute;inset:0;width:100%;height:100%;overflow:hidden;background:transparent}' +
    '#' + compositionId + ' canvas{position:absolute;inset:0;z-index:1;display:block;width:100%;height:100%;background:transparent}' +
    '</style>' +
    '<div id="' + escapeHtml(compositionId) + '" data-composition-id="' + escapeHtml(compositionId) +
    '" data-start="0" data-duration="' + performanceDuration +
    '" data-width="720" data-height="1280" data-vp-3d-root="' + escapeHtml(outputId) +
    '" data-vp3d-instance="' + escapeHtml(outputId) +
    '" data-library-base="./3d-scenes/' + escapeHtml(outputId) + '/">' +
    '<canvas id="' + escapeHtml(outputId) + '-3d-canvas" data-vp-3d-canvas class="clip" data-start="0" data-duration="' +
    performanceDuration + '" data-track-index="1"></canvas></div>' +
    '<script src="./3d-scenes/' + escapeHtml(outputId) + '/dist/render.js"></script>' +
    '</template>';
  writeFileSync(resolve(compositionDirectory, outputId + ".html"), compositionHtml, "utf8");

  const compositionMarkup = '<div id="' + escapeHtml(compositionId) +
    '" class="clip scene-3d-character-layer" data-composition-id="' + escapeHtml(compositionId) + '" data-composition-src="./compositions/' +
    escapeHtml(outputId) + '.html" data-start="' + sceneStart +
    '" data-duration="' + sceneDuration + '" data-width="720" data-height="1280"' +
    ' data-track-index="' + (34 + Number(scene.editorial_index || 0)) + '"></div>';
  return {
    markup: compositionMarkup,
    sceneId: scene.id,
    purpose,
    reviewOnly: purpose === "review",
    actorCount: layout.actors.length,
    selectedCharacterIds: layout.actors.map(actor => actor.character_id),
    performanceNoteCount: layout.actors.reduce(
      (sum, actor) => sum + (actor.performance_timeline?.note_events?.length || 0), 0
    ),
    directory: "3d-scenes/" + outputId
  };
}

function renderSourceMeshLayer(layer, partId, styleText) {
  const mesh = layer.mesh_deformation || {};
  const columns = Math.max(2, Math.min(8, Number(mesh.columns) || 2));
  const rows = Math.max(2, Math.min(12, Number(mesh.rows) || 2));
  const width = Number(layer.width);
  const height = Number(layer.height);
  const vertices = [];
  for (let row = 0; row <= rows; row += 1) {
    for (let column = 0; column <= columns; column += 1) {
      vertices.push({
        x: width * column / columns,
        y: height * row / rows
      });
    }
  }
  const triangles = [];
  const at = (column, row) => row * (columns + 1) + column;
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const topLeft = at(column, row);
      const topRight = at(column + 1, row);
      const bottomLeft = at(column, row + 1);
      const bottomRight = at(column + 1, row + 1);
      triangles.push([topLeft, topRight, bottomRight], [topLeft, bottomRight, bottomLeft]);
    }
  }
  const defs = triangles.map((indices, index) => {
    const points = indices.map(vertexIndex => {
      const point = vertices[vertexIndex];
      return point.x.toFixed(3) + "," + point.y.toFixed(3);
    }).join(" ");
    const clipId = partId + "-mesh-clip-" + index;
    return '<clipPath id="' + escapeHtml(clipId) +
      '" clipPathUnits="userSpaceOnUse"><polygon points="' + points + '"></polygon></clipPath>';
  }).join("");
  const source = '<image href="' + escapeHtml(layer.src) +
    '" x="0" y="0" width="' + width + '" height="' + height +
    '" preserveAspectRatio="none"></image>';
  const groups = triangles.map((_triangle, index) => {
    const clipId = partId + "-mesh-clip-" + index;
    return '<g id="' + escapeHtml(partId + "-mesh-triangle-" + index) +
      '" clip-path="url(#' + escapeHtml(clipId) +
      ')" style="transform-box:view-box;transform-origin:0 0">' + source + '</g>';
  }).join("");
  return '<svg class="rig-part rig-part--mesh" id="' + escapeHtml(partId) +
    '" data-role="' + escapeHtml(layer.role) +
    '" data-mesh-triangles="' + triangles.length +
    '" aria-hidden="true" viewBox="0 0 ' + width + ' ' + height +
    '" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg" style="' +
    styleText + '">' + '<defs>' + defs + '</defs>' + groups + '</svg>';
}

function renderCharacter(character, scene, sceneIndex, characterIndex, canvasWidth, canvasHeight) {
  const action = (character.scene_actions || {})[scene.id] ||
    ((scene.character_actions || {})[character.id] || {});
  const layout = fitCharacterToCanvas(character, canvasWidth, canvasHeight);
  if (Array.isArray(character.scene_ids) && !character.scene_ids.includes(scene.id)) return "";
  if (action.visible === false) return "";
  const characterScale = Number(action.scale ?? character.scale ?? 1);
  const wrapperStyle = [
    "left:" + Number(action.x ?? character.x ?? 0) + "px",
    "top:" + Number(action.y ?? character.y ?? 0) + "px",
    "transform:translateY(28px) scale(" + characterScale + ")",
    "transform-origin:top left"
  ].join(";");
  const compositeBase = Boolean(character.base_art && character.base_art.src);
  const segmentedBodyMode = compositeBase &&
    character.performance_base_mode === "segmented_source_body";
  const canRenderHeadPlates = !compositeBase || segmentedBodyMode;
  const hasHeadPlates = canRenderHeadPlates && (
    Object.keys(character.head_variants || {}).length > 0 ||
    Object.keys(character.head_angles || {}).length > 0);
  const baseArt = compositeBase ? (() => {
    const asset = character.base_art;
    const style = [
      "position:absolute",
      "left:" + (layout.offsetX + Number(asset.x || 0) * layout.scale) + "px",
      "top:" + (layout.offsetY + Number(asset.y || 0) * layout.scale) + "px",
      "width:" + (Number(asset.width) * layout.scale) + "px",
      "height:" + (Number(asset.height) * layout.scale) + "px",
      "object-fit:contain",
      "transform-origin:0 0",
      "z-index:" + Number(asset.z_index ?? 10)
    ].join(";");
    return '<img class="rig-base-art" id="' + escapeHtml(scene.id + "-" + character.id + "-base-art") +
      '" alt="" draggable="false" src="' + escapeHtml(asset.src) +
      '" style="' + style + '">';
  })() : "";
  const jointForRole = {
    head: "neck",
    face: "neck",
    left_upper_arm: "left_shoulder",
    left_forearm: "left_elbow",
    left_hand: "left_wrist",
    right_upper_arm: "right_shoulder",
    right_forearm: "right_elbow",
    right_hand: "right_wrist",
    left_thigh: "left_hip",
    left_calf: "left_knee",
    left_foot: "left_ankle",
    right_thigh: "right_hip",
    right_calf: "right_knee",
    right_foot: "right_ankle",
    finger_index: "right_index_base",
    finger_index_middle: "right_index_pip",
    finger_index_tip: "right_index_dip",
    finger_middle: "right_middle_base",
    finger_middle_middle: "right_middle_pip",
    finger_middle_tip: "right_middle_dip",
    finger_ring: "right_ring_base",
    finger_ring_middle: "right_ring_pip",
    finger_ring_tip: "right_ring_dip",
    finger_little: "right_little_base",
    finger_little_middle: "right_little_pip",
    finger_little_tip: "right_little_dip"
  };
  const articulatedCompositeRoles = new Set([
    "left_upper_arm", "left_forearm", "left_hand",
    "right_upper_arm", "right_forearm", "right_hand",
    "left_thigh", "left_calf", "left_foot",
    "right_thigh", "right_calf", "right_foot",
    "finger_index", "finger_index_middle", "finger_index_tip",
    "finger_middle", "finger_middle_middle", "finger_middle_tip",
    "finger_ring", "finger_ring_middle", "finger_ring_tip",
    "finger_little", "finger_little_middle", "finger_little_tip",
    "source_motion_backplate"
  ]);
  const layers = (character.layers || [])
    .filter(layer => !compositeBase || articulatedCompositeRoles.has(String(layer.role || "")) ||
      (segmentedBodyMode && layer.role === "torso") || Boolean(layer.joint_surface))
    .map((layer) => {
    const jointName = jointForRole[layer.role];
    const joint = jointName ? (character.joints || {})[jointName] : null;
    const pivotX = joint
      ? ((Number(joint.x) * layout.sourceWidth - Number(layer.x)) / Number(layer.width)) * 100
      : Number(layer.pivot_x ?? 0.5) * 100;
    const pivotY = joint
      ? ((Number(joint.y) * layout.sourceHeight - Number(layer.y)) / Number(layer.height)) * 100
      : Number(layer.pivot_y ?? 0.5) * 100;
    // Motion tracks are precomputed layer-local matrices with pivot compensation.
    // Keep the CSS transform origin at the sprite origin to avoid applying pivots twice.
    const style = [
      "left:" + (layout.offsetX + Number(layer.x) * layout.scale) + "px",
      "top:" + (layout.offsetY + Number(layer.y) * layout.scale) + "px",
      "width:" + (Number(layer.width) * layout.scale) + "px",
      "height:" + (Number(layer.height) * layout.scale) + "px",
      "transform-origin:0 0",
      "z-index:" + Number(layer.z_index ?? 1)
    ];
    if (hasHeadPlates && (layer.role === "head" || layer.role === "face")) {
      style.push("opacity:0");
    }
    const styleText = style.join(";");
    const partId = scene.id + "-" + character.id + "-part-" + layer.id;
    if (layer.mesh_deformation) {
      return renderSourceMeshLayer(layer, partId, styleText);
    }
    return '<img class="rig-part" id="' + escapeHtml(partId) +
      '" data-role="' + escapeHtml(layer.role) +
      '" data-joint="' + escapeHtml(jointName || "") +
      '" alt="" draggable="false" src="' + escapeHtml(layer.src) +
      '" style="' + styleText + '">';
  }).join("");

  const props = Object.values(character.props || {})
    .filter(prop => {
      // A source-faithful violin backplate is already part of the articulated
      // torso sprite. Do not draw the same violin again as an independent prop.
      if (prop.id === "violin" &&
          character.base_art?.violin_source_underlay_preserved === true) return false;
      return !compositeBase || prop.id === "bow" ||
        (character.performance_base_mode === "segmented_source_body" && prop.id === "violin");
    })
    .map((prop) => {
    const style = [
      "left:" + (layout.offsetX + Number(prop.x) * layout.scale) + "px",
      "top:" + (layout.offsetY + Number(prop.y) * layout.scale) + "px",
      "width:" + (Number(prop.width) * layout.scale) + "px",
      "height:" + (Number(prop.height) * layout.scale) + "px",
      "transform-origin:0 0",
      "z-index:" + Number(prop.z_index ?? 25)
    ].join(";");
    const propId = scene.id + "-" + character.id + "-prop-" + prop.id;
    return '<img class="rig-prop" id="' + escapeHtml(propId) +
      '" data-prop="' + escapeHtml(prop.id) +
      '" data-attached-to="' + escapeHtml(prop.attach_to || "torso") +
      '" alt="" draggable="false" src="' + escapeHtml(prop.src) +
      '" style="' + style + '">';
  }).join("");

  const selectedPose = String(action.pose_asset || "").toLowerCase();
  const poseIsActive = Boolean(selectedPose && character.pose_assets &&
    Object.prototype.hasOwnProperty.call(character.pose_assets, selectedPose));
  const face = (character.layers || []).find((layer) => layer.role === "face") || {};
  const expressions = compositeBase ? "" : Object.entries(character.expressions || {}).map(([name, expression]) => {
    const neck = (character.joints || {}).neck;
    const expressionX = Number(expression.x ?? face.x ?? 0);
    const expressionY = Number(expression.y ?? face.y ?? 0);
    const expressionWidth = Number(expression.width ?? face.width ?? 1);
    const expressionHeight = Number(expression.height ?? face.height ?? 1);
    const pivotX = neck
      ? ((Number(neck.x) * layout.sourceWidth - expressionX) / expressionWidth) * 100
      : 50;
    const pivotY = neck
      ? ((Number(neck.y) * layout.sourceHeight - expressionY) / expressionHeight) * 100
      : 50;
    const style = [
      "left:" + (layout.offsetX + expressionX * layout.scale) + "px",
      "top:" + (layout.offsetY + expressionY * layout.scale) + "px",
      "width:" + (expressionWidth * layout.scale) + "px",
      "height:" + (expressionHeight * layout.scale) + "px",
      "transform-origin:0 0",
      "z-index:999"
    ].join(";");
    // Full-body pose plates already contain their own face. Never layer
    // the master-face expression crop over a complete pose illustration.
    const initial = (poseIsActive || hasHeadPlates)
      ? "opacity:0;"
      : (name === "neutral" ? "opacity:1;" : "opacity:0;");
    const expressionId = scene.id + "-" + character.id + "-expression-" + name;
    return '<img class="rig-expression" id="' + escapeHtml(expressionId) +
      '" data-expression="' + escapeHtml(name) +
      '" alt="" draggable="false" src="' + escapeHtml(expression.src) +
      '" style="' + style + ";" + initial + '">';
  }).join("");

  const poseAssets = compositeBase ? "" : Object.entries(character.pose_assets || {}).map(([name, pose]) => {
    const style = [
      "left:0px", "top:0px",
      "width:" + canvasWidth + "px",
      "height:" + canvasHeight + "px",
      "object-fit:contain",
      "z-index:90",
      "opacity:" + (name === selectedPose ? "1" : "0")
    ].join(";");
    const poseId = scene.id + "-" + character.id + "-pose-" + name;
    return '<img class="rig-pose" id="' + escapeHtml(poseId) +
      '" data-pose="' + escapeHtml(name) +
      '" alt="" draggable="false" src="' + escapeHtml(pose.src) +
      '" style="' + style + '">';
  }).join("");
  const selectedHeadAngle = String(action.head_angle || "front").toLowerCase();
  const selectedHeadExpression = String(action.head_expression || action.expression || "neutral").toLowerCase();
  const headVariantEntries = Object.entries(character.head_variants || {});
  const headAngleEntries = Object.entries(character.head_angles || {});
  const headVariants = canRenderHeadPlates ? headVariantEntries.map(([name, variant]) => {
    const style = [
      "position:absolute",
      "left:" + (layout.offsetX + Number(variant.x) * layout.scale) + "px",
      "top:" + (layout.offsetY + Number(variant.y) * layout.scale) + "px",
      "width:" + (Number(variant.width) * layout.scale) + "px",
      "height:" + (Number(variant.height) * layout.scale) + "px",
      "object-fit:contain",
      "transform-origin:0 0",
      "z-index:" + Number(variant.z_index ?? 85),
      "opacity:" + (!poseIsActive && selectedHeadAngle === "front" && name === selectedHeadExpression ? "1" : "0")
    ].join(";");
    const variantId = scene.id + "-" + character.id + "-head-variant-" + name;
    return '<img class="rig-head-variant" id="' + escapeHtml(variantId) +
      '" data-head-variant="' + escapeHtml(name) +
      '" alt="" draggable="false" src="' + escapeHtml(variant.src) +
      '" style="' + style + '">';
  }).join("") : "";
  const headAngles = canRenderHeadPlates ? headAngleEntries.map(([name, angle]) => {
    const style = [
      "position:absolute",
      "left:" + (layout.offsetX + Number(angle.x) * layout.scale) + "px",
      "top:" + (layout.offsetY + Number(angle.y) * layout.scale) + "px",
      "width:" + (Number(angle.width) * layout.scale) + "px",
      "height:" + (Number(angle.height) * layout.scale) + "px",
      "object-fit:contain",
      "transform-origin:0 0",
      "z-index:" + Number(angle.z_index ?? 85),
      "opacity:" + (!poseIsActive && selectedHeadAngle === name && name !== "front" ? "1" : "0")
    ].join(";");
    const angleId = scene.id + "-" + character.id + "-head-angle-" + name;
    return '<img class="rig-head-angle" id="' + escapeHtml(angleId) +
      '" data-head-angle="' + escapeHtml(name) +
      '" alt="" draggable="false" src="' + escapeHtml(angle.src) +
      '" style="' + style + '">';
  }).join("") : "";

  return '<div class="clip character-rig" id="' + escapeHtml(scene.id + "-" + character.id) +
    '" data-pose-active="' + (poseIsActive ? "true" : "false") +
    '" data-pose-name="' + escapeHtml(poseIsActive ? selectedPose : "") +
    '" data-head-plates="' + (hasHeadPlates ? "true" : "false") +
    '" data-head-angle="' + escapeHtml(selectedHeadAngle) +
    '" data-start="' + Number(scene.start) + '" data-duration="' + Number(scene.duration) +
    '" data-track-index="' + (40 + sceneIndex * 100 + characterIndex) +
    '" style="' + wrapperStyle + '"><div class="character-motion" id="' +
    escapeHtml(scene.id + "-" + character.id + "-motion") + '">' +
    baseArt + layers + expressions + props + poseAssets + headVariants + headAngles + '</div></div>';
}


function renderMotionGraphic(scene) {
  const data = scene.graphic_data;
  if (!data || typeof data !== "object") return "";
  const type = String(data.type || "").toLowerCase();
  const prefix = scene.id + "-graphic";
  const start = Number(scene.start) || 0;
  const duration = Number(scene.duration) || 1;
  const withPresenter = scene.visual_composition?.layout === "graphic_left_presenter_right";
  const layoutClass = withPresenter ? "motion-graphic motion-graphic--with-presenter" : "motion-graphic motion-graphic--full";
  const heading = escapeHtml(data.title || scene.graphic_label || "KEY DETAIL");
  const detail = escapeHtml(data.detail || scene.graphic_detail || "");
  const itemLabel = (item) => typeof item === "string"
    ? item : (item?.label || item?.display || item?.title || "");
  const items = Array.isArray(data.items) ? data.items : [];

  if (["process_flow", "signal_path", "comparison"].includes(type)) {
    if (items.length < 2 || items.length > 4) {
      throw new Error("Motion graphic " + scene.id + " requires two to four process items.");
    }
    const rowGap = 88;
    const firstY = 34;
    const connectorPaths = items.slice(0, -1).map((_item, index) => {
      const from = firstY + index * rowGap + 23;
      const to = firstY + (index + 1) * rowGap - 23;
      return '<path class="graphic-connector" id="' + prefix + '-connector-' + index +
        '" pathLength="1" d="M 27 ' + from + ' L 27 ' + to + '"></path>';
    }).join("");
    const rows = items.map((item, index) => {
      const top = 10 + index * rowGap;
      const label = escapeHtml(itemLabel(item));
      const number = String(index + 1).padStart(2, "0");
      return '<div class="graphic-step" id="' + prefix + '-node-' + index +
        '" style="top:' + top + 'px">' +
        '<span class="graphic-node-index">' + number + '</span>' +
        '<span class="graphic-step-label">' + label + '</span></div>';
    }).join("");
    return '<div class="clip ' + layoutClass + ' graphic-flow-overlay" id="' + prefix +
      '" data-start="' + start + '" data-duration="' + duration +
      '" data-track-index="30">' +
      '<p class="graphic-eyebrow">VISUAL EXPLANATION</p>' +
      '<h3 class="graphic-heading" id="' + prefix + '-heading">' + heading + '</h3>' +
      (detail ? '<p class="graphic-detail">' + detail + '</p>' : '') +
      '<div class="graphic-flow">' +
      '<svg class="graphic-flow-lines" viewBox="0 0 300 ' + (firstY + (items.length - 1) * rowGap + 30) +
      '" preserveAspectRatio="none" aria-hidden="true">' + connectorPaths + '</svg>' +
      rows + '</div></div>';
  }

  if (type === "arch_heights") {
    if (items.length < 2 || items.length > 4) {
      throw new Error("Animated arch-height chart " + scene.id + " requires two to four values.");
    }
    const numeric = items.map((item) => {
      const value = Number(item?.value);
      if (!Number.isFinite(value) || value <= 0) {
        throw new Error("Animated arch-height chart " + scene.id + " contains an invalid value.");
      }
      return value;
    });
    const maximum = Math.max(...numeric);
    const bars = items.map((item, index) => {
      const height = Math.max(8, Math.round(numeric[index] / maximum * 100));
      return '<div class="graphic-bar-column" id="' + prefix + '-node-' + index + '">' +
        '<div class="graphic-bar-value">' + escapeHtml(item.display || String(numeric[index])) + '</div>' +
        '<div class="graphic-bar-track"><div class="graphic-bar-fill" id="' + prefix +
        '-bar-' + index + '" style="height:' + height + '%"></div></div>' +
        '<div class="graphic-bar-label">' + escapeHtml(item.label || ("ITEM " + (index + 1))) + '</div>' +
        '</div>';
    }).join("");
    return '<div class="clip ' + layoutClass + ' graphic-bars-overlay" id="' + prefix +
      '" data-start="' + start + '" data-duration="' + duration +
      '" data-track-index="30"><p class="graphic-eyebrow">VISUAL COMPARISON</p>' +
      '<h3 class="graphic-heading" id="' + prefix + '-heading">' + heading + '</h3>' +
      '<div class="graphic-bars">' + bars + '</div></div>';
  }

  if (type === "waveform") {
    const points = [];
    for (let index = 0; index <= 48; index += 1) {
      const x = 8 + index * 5.8;
      const envelope = 0.25 + 0.75 * Math.abs(Math.sin(index / 48 * Math.PI));
      const y = 76 + Math.sin(index / 48 * Math.PI * 8) * 27 * envelope;
      points.push((index === 0 ? "M " : "L ") + x.toFixed(1) + " " + y.toFixed(1));
    }
    return '<div class="clip ' + layoutClass + ' graphic-wave-overlay" id="' + prefix +
      '" data-start="' + start + '" data-duration="' + duration +
      '" data-track-index="30"><p class="graphic-eyebrow">SIGNAL IN MOTION</p>' +
      '<h3 class="graphic-heading" id="' + prefix + '-heading">' + heading + '</h3>' +
      '<svg class="graphic-wave" viewBox="0 0 300 150" role="img" aria-label="Animated illustrative waveform">' +
      '<path id="' + prefix + '-wave" class="graphic-wave-path" pathLength="1" d="' +
      points.join(" ") + '"></path><circle id="' + prefix + '-wave-marker" class="graphic-wave-marker" ' +
      'cx="8" cy="76" r="6"></circle></svg>' +
      (detail ? '<p class="graphic-detail">' + detail + '</p>' : '') + '</div>';
  }

  throw new Error("Unsupported motion graphic type in scene " + scene.id + ": " + type);
}

function renderAmbientMotif(scene) {
  const mode = String(scene.visual_mode || "").toLowerCase();
  if (mode === "macro_illustration") {
    const prefix = scene.id + "-motif";
    return '<svg class="visual-motif visual-motif--rings" viewBox="0 0 480 480" aria-hidden="true">' +
      '<circle id="' + prefix + '-ring-outer" cx="240" cy="240" r="186"></circle>' +
      '<circle id="' + prefix + '-ring-inner" cx="240" cy="240" r="128"></circle>' +
      '<circle id="' + prefix + '-ring-core" cx="240" cy="240" r="68"></circle>' +
      '<path id="' + prefix + '-ring-sweep" d="M 240 54 A 186 186 0 0 1 425 240"></path>' +
      '</svg>';
  }
  if (mode === "cover_performance") {
    const prefix = scene.id + "-motif";
    const bars = Array.from({ length: 18 }, (_value, index) => {
      const height = 28 + Math.round((0.5 + 0.5 * Math.sin(index * 0.83)) * 48);
      return '<span class="visualizer-bar" id="' + prefix + '-bar-' + index +
        '" style="height:' + height + 'px"></span>';
    }).join("");
    return '<div class="visual-motif visual-motif--spectrum" aria-hidden="true">' + bars + '</div>';
  }
  return "";
}

const args = parseArgs(process.argv.slice(2));
const projectPath = resolve(args["--project"] || "project.example.json");
const outputDir = resolve(args["--out-dir"] || ".validation");
const project = JSON.parse(readFileSync(projectPath, "utf8"));
if (!Array.isArray(project.scenes) || project.scenes.length < 1) {
  throw new Error("A HyperFrames project requires at least one scene.");
}
const width = Math.max(1, Math.floor(Number(project.width) || 720));
const height = Math.max(1, Math.floor(Number(project.height) || 1280));
const fps = Math.max(1, Math.floor(Number(project.fps) || 25));
const duration = Number(project.duration_seconds);
const directorPalette = project.director_palette || {};
const validHex = (value, fallback) =>
  /^#[0-9a-fA-F]{6}$/.test(String(value || "")) ? String(value) : fallback;
const themeStyle = [
  "--vp-dominant:" + validHex(directorPalette.dominant, "#050b13"),
  "--vp-secondary:" + validHex(directorPalette.secondary, "#f4ead9"),
  "--vp-accent:" + validHex(directorPalette.accent, "#e7d4ad")
].join(";");

if (!Number.isFinite(duration) || duration <= 0) {
  throw new Error("duration_seconds must be positive.");
}
project.motion_tracks = compileMotionTracks(project, { fps });

const threeDCharacterLayers = new Map();
for (const scene of project.scenes) {
  const built = await build3DCharacterScene(scene, {
    outputDirectory: outputDir, args, projectWidth: width, projectHeight: height
  });
  if (built) threeDCharacterLayers.set(scene.id, built);
}

const motionSceneReports = (project.scenes || []).map((scene) => {
  const prefix = scene.id + "-graphic";
  const data = scene.graphic_data || null;
  const type = String(data?.type || "").toLowerCase();
  const expectedGraphicItems = type === "waveform" ? 1 :
    (Array.isArray(data?.items) ? data.items.length : 0);
  const graphicMotionCount = new Set(project.motion_tracks
    .filter((track) =>
      String(track.target || "").startsWith(prefix + "-node-") ||
      track.target === prefix + "-wave"
    )
    .map((track) => track.target)).size;
  if (data && graphicMotionCount < expectedGraphicItems) {
    throw new Error("Scene " + scene.id + " planned a " + type +
      " graphic but produced only " + graphicMotionCount +
      " animated graphic elements; refusing a static infographic.");
  }
  const visibleCharacters = (project.characters || []).filter((character) => {
    const action = (character.scene_actions || {})[scene.id] ||
      ((scene.character_actions || {})[character.id] || {});
    return action.visible !== false;
  });
  const animatedPresenterCount = visibleCharacters.filter((character) => {
    const action = (character.scene_actions || {})[scene.id] ||
      ((scene.character_actions || {})[character.id] || {});
    if (!action.gesture && !action.pose && !action.keyframes) return false;
    const characterPrefix = scene.id + "-" + character.id + "-part-";
    const hasArticulatedTracks = project.motion_tracks.some((track) =>
      String(track.target || "").startsWith(characterPrefix)
    );
    const gestureName = String(action.gesture || "").trim().toLowerCase();
    const pointingGestureHasMultipleBeats = !["point_left", "point_right"].includes(gestureName) ||
      gestureKeyframeCount(gestureName) >= 4;
    return hasArticulatedTracks && pointingGestureHasMultipleBeats;
  }).length;
  if (visibleCharacters.some((character) => {
    const action = (character.scene_actions || {})[scene.id] ||
      ((scene.character_actions || {})[character.id] || {});
    return Boolean(action.gesture || action.pose || action.keyframes);
  }) && animatedPresenterCount < 1) {
    throw new Error("Scene " + scene.id +
      " requires articulated presenter motion; pointing gestures must contain multiple emphasis beats.");
  }
  const fullBodyPerformanceCharacters = visibleCharacters.filter((character) => {
    const action = (character.scene_actions || {})[scene.id] ||
      ((scene.character_actions || {})[character.id] || {});
    return action.instrument_performance === true ||
      String(action.gesture || "").trim().toLowerCase() === "violin_performance";
  });
  let animatedFullBodyPartCount = 0;
  let animatedFingeringControlCount = 0;
  let animatedFingerSegmentCount = 0;
  let animatedInstrumentPropCount = 0;
  let preservedCompositeBaseCount = 0;
  let animatedLimbSegmentCount = 0;
  let sourceJointSurfaceLayerCount = 0;
  let deformableBodyLayerCount = 0;
  let deformationMeshTriangleTrackCount = 0;
  let jointSurfaceMeshTriangleTrackCount = 0;
  let jointSurfaceTransformTrackCount = 0;
  for (const character of fullBodyPerformanceCharacters) {
    const compositeBaseMode = Boolean(character.base_art && character.base_art.src);
    const requiredLegs = [
      "left_thigh", "left_calf", "left_foot",
      "right_thigh", "right_calf", "right_foot"
    ];
    const fingeringContract = fingeringRolesForPerformanceCharacter(character);
    const requiredFingers = fingeringContract.controlRoles;
    const requiredFingerSegments = fingeringContract.segmentRoles;
    const articulatedArmRoles = [
      "left_upper_arm", "left_forearm", "left_hand",
      "right_upper_arm", "right_forearm", "right_hand"
    ];
    const requiredRoles = compositeBaseMode
      ? [...articulatedArmRoles, ...requiredLegs, ...requiredFingers]
      : [...requiredLegs, ...requiredFingers];
    const roleSet = new Set((character.layers || []).map((layer) => String(layer.role || "")));
    const propSet = new Set(Object.keys(character.props || {}));
    if (compositeBaseMode) {
      preservedCompositeBaseCount += 1;
      if (character.performance_base_mode === "segmented_source_body") {
        const minimumLimbZ = Math.min(...(character.layers || [])
          .filter(layer => articulatedArmRoles.includes(layer.role) ||
            requiredLegs.includes(layer.role) || requiredFingers.includes(layer.role))
          .map(layer => Number(layer.z_index ?? 0)));
        if (character.base_art.mode !== "segmented_source_body" ||
            Number(character.base_art.z_index ?? 999) >= minimumLimbZ ||
            character.base_art.source_alpha_preserved !== true ||
            character.base_art.source_pixels_outside_cut_mask_preserved !== true) {
          throw new Error("Scene " + scene.id + " segmented base must preserve source alpha and untouched pixels.");
        }
      } else if (character.base_art.mode !== "intact_full_body_with_bow_and_finger_cutouts") {
        throw new Error("Scene " + scene.id + " composite base has an unsupported source mode.");
      }
    }
    for (const role of requiredRoles) {
      if (!roleSet.has(role)) {
        throw new Error("Scene " + scene.id + " full-body performance rig is missing layer " + role + ".");
      }
      const target = scene.id + "-" + character.id + "-part-" +
        (character.layers || []).find((layer) => layer.role === role).id;
      const track = project.motion_tracks.find((item) =>
        item.target === target && item.property === "transform" &&
        item.values.some(value => value !== item.values[0])
      );
      if (!track) {
        throw new Error("Scene " + scene.id + " full-body performance part " + role +
          " has no changing frame-seekable transform track.");
      }
      if (requiredLegs.includes(role)) animatedFullBodyPartCount += 1;
      if (requiredFingers.includes(role)) animatedFingeringControlCount += 1;
    }
    for (const role of requiredFingerSegments) {
      if (!roleSet.has(role)) {
        throw new Error("Scene " + scene.id + " fretting hand is missing phalanx layer " + role + ".");
      }
      const layer = (character.layers || []).find(item => item.role === role);
      const target = scene.id + "-" + character.id + "-part-" + layer.id;
      const track = project.motion_tracks.find(item =>
        item.target === target && item.property === "transform" &&
        item.values.some(value => value !== item.values[0])
      );
      if (!track) {
        throw new Error("Scene " + scene.id + " fretting phalanx " + role +
          " has no changing frame-seekable transform track.");
      }
      animatedFingerSegmentCount += 1;
    }
    const sourceViolinUnderlay = character.base_art?.violin_source_underlay_preserved === true;
    const requiredProps = sourceViolinUnderlay ? ["bow"] : ["violin", "bow"];
    if (sourceViolinUnderlay && !propSet.has("violin")) {
      throw new Error("Scene " + scene.id + " source violin underlay requires violin provenance metadata.");
    }
    for (const propId of requiredProps) {
      if (!propSet.has(propId)) {
        throw new Error("Scene " + scene.id + " full-body performance is missing the " + propId + " prop.");
      }
      const target = scene.id + "-" + character.id + "-prop-" + propId;
      const track = project.motion_tracks.find((item) =>
        item.target === target && item.property === "transform" &&
        item.values.some((value) => value !== item.values[0])
      );
      if (!track) {
        throw new Error("Scene " + scene.id + " instrument prop " + propId +
          " has no changing attachment/performance transform track.");
      }
      animatedInstrumentPropCount += 1;
    }
    animatedLimbSegmentCount += requiredRoles.filter(role =>
      [...articulatedArmRoles, ...requiredLegs].includes(role)
    ).length;

    // The lower body uses source-faithful IMG sprites and hierarchical
    // hip/knee/ankle transforms. Keep only torso and upper-limb surfaces on
    // the clipped SVG mesh path until those leg meshes pass rendered QA.
    const deformableRoles = [];
    for (const role of deformableRoles) {
      const layer = (character.layers || []).find(item => item.role === role);
      if (!layer?.mesh_deformation) {
        throw new Error("Scene " + scene.id + " body surface " + role +
          " is missing its source-mesh deformation profile.");
      }
      const expectedPrefix = scene.id + "-" + character.id + "-part-" + layer.id + "-mesh-triangle-";
      const triangleTracks = project.motion_tracks.filter(item =>
        String(item.target || "").startsWith(expectedPrefix) &&
        item.property === "transform" && Array.isArray(item.values) && item.values.length > 1
      );
      const expectedTriangles = Number(layer.mesh_deformation.columns) *
        Number(layer.mesh_deformation.rows) * 2;
      if (triangleTracks.length !== expectedTriangles) {
        throw new Error("Scene " + scene.id + " mesh " + role + " expected " +
          expectedTriangles + " triangle tracks but got " + triangleTracks.length + ".");
      }
      if (!triangleTracks.some(track =>
        track.values.some(value => value !== track.values[0])
      )) {
        throw new Error("Scene " + scene.id + " mesh " + role +
          " has triangle tracks but no frame-sampled deformation.");
      }
      deformableBodyLayerCount += 1;
      deformationMeshTriangleTrackCount += triangleTracks.length;
    }
    const forbiddenMeshRoles = new Set([
      "finger_index", "finger_index_middle", "finger_index_tip",
      "finger_middle", "finger_middle_middle", "finger_middle_tip",
      "finger_ring", "finger_ring_middle", "finger_ring_tip",
      "finger_little", "finger_little_middle", "finger_little_tip",
      "left_foot", "right_foot"
    ]);
    if ((character.layers || []).some(layer =>
      forbiddenMeshRoles.has(String(layer.role || "")) && layer.mesh_deformation
    )) {
      throw new Error("Finger-segment and foot artwork must remain outside the continuous palm/body mesh.");
    }
    const invalidPalmMeshes = (character.layers || []).filter(layer => {
      const role = String(layer.role || "");
      if (!["left_hand", "right_hand"].includes(role) || !layer.mesh_deformation) return false;
      const mesh = layer.mesh_deformation;
      return mesh.profile !== "limb_joint" ||
        String(mesh.driver_role || "") !== role ||
        Number(mesh.columns) !== 3 ||
        Number(mesh.rows) !== 3;
    });
    if (invalidPalmMeshes.length) {
      throw new Error(
        "Palm meshes must use their own wrist-driven 3x3 limb_joint source-texture mesh: " +
        invalidPalmMeshes.map(layer => layer.role).join(", ")
      );
    }
    const jointSurfaceLayers = (character.layers || []).filter(layer => layer.joint_surface);
    const unexpectedJointSurfaceLayers = (character.layers || []).filter(layer =>
      String(layer.role || "").startsWith("joint_surface_")
    );
    const allowedJointPairs = {
      left_hip: ["torso", "left_thigh"],
      right_hip: ["torso", "right_thigh"],
      left_knee: ["left_thigh", "left_calf"],
      right_knee: ["right_thigh", "right_calf"],
      left_ankle: ["left_calf", "left_foot"],
      right_ankle: ["right_calf", "right_foot"]
    };
    const allowedArmJointPairs = {
      arm_left_elbow: ["left_upper_arm", "left_forearm"],
      arm_right_elbow: ["right_upper_arm", "right_forearm"],
      arm_left_wrist: ["left_forearm", "left_hand"],
      arm_right_wrist: ["right_forearm", "right_hand"]
    };
    const invalidJointSurfaceLayers = jointSurfaceLayers.filter(layer => {
      const surface = layer.joint_surface || {};
      const role = String(layer.role || "");
      const jointName = role.startsWith("joint_surface_")
        ? role.slice("joint_surface_".length) : "";
      const expectedPair = allowedJointPairs[jointName];
      const expectedArmPair = allowedArmJointPairs[jointName];
      if (expectedArmPair) {
        const overlapPixels = Number(surface.source_overlap_pixels);
        const opaqueCorePixels = Number(surface.opaque_core_source_pixels);
        return surface.surface_outline_profile !==
            "exact_parent_child_source_alpha_intersection" ||
          surface.source_pixel_provenance !==
            "untouched_source_pixels_inside_exact_parent_child_alpha_intersection" ||
          surface.synthetic_geometry_added !== false ||
          !Number.isInteger(overlapPixels) ||
          overlapPixels < 120 || overlapPixels > 900 ||
          !Number.isInteger(opaqueCorePixels) ||
          opaqueCorePixels < 24 || opaqueCorePixels > overlapPixels ||
          Number(surface.edge_feather_px) !== 0.5 ||
          surface.parent_role !== expectedArmPair[0] ||
          surface.child_role !== expectedArmPair[1] ||
          Boolean(layer.mesh_deformation);
      }
      const polygon = surface.source_space_polygon;
      return !expectedPair ||
        surface.surface_outline_profile !== "artist_source_polygon" ||
        surface.artist_artwork_status !== "artist_approved" ||
        !Array.isArray(polygon) || polygon.length < 3 ||
        surface.parent_role !== expectedPair[0] ||
        surface.child_role !== expectedPair[1] ||
        Boolean(layer.mesh_deformation);
    });
    if (invalidJointSurfaceLayers.length !== 0 ||
        unexpectedJointSurfaceLayers.length !== jointSurfaceLayers.length) {
      throw new Error("Scene " + scene.id +
        " contains a joint surface that is not an approved lower-body source-pixel polygon or an exact parent/child arm source-alpha intersection; synthetic capsules and unapproved surfaces are forbidden.");
    }
    const jointSurfaceTransformPrefix = scene.id + "-" + character.id + "-part-joint_surface_";
    const jointSurfaceTransformTracks = project.motion_tracks.filter(item =>
      String(item.target || "").startsWith(jointSurfaceTransformPrefix) &&
      item.property === "transform" &&
      !String(item.target || "").includes("-mesh-triangle-")
    );
    jointSurfaceTransformTrackCount = jointSurfaceTransformTracks.length;
    if (jointSurfaceTransformTracks.length !== jointSurfaceLayers.length) {
      throw new Error("Scene " + scene.id + " expected one parent/child blended rigid transform per approved joint surface; got " +
        jointSurfaceTransformTracks.length + " for " + jointSurfaceLayers.length + " patches.");
    }
    for (const layer of jointSurfaceLayers) {
      const target = scene.id + "-" + character.id + "-part-" + layer.id;
      const transformTrack = project.motion_tracks.find(item =>
        item.target === target && item.property === "transform" &&
        Array.isArray(item.values) && item.values.length > 1
      );
      if (!transformTrack || !transformTrack.values.some(value => value !== transformTrack.values[0])) {
        throw new Error("Scene " + scene.id + " joint surface " + layer.role +
          " is missing its changing parent/child blended rigid transform.");
      }
    }
    sourceJointSurfaceLayerCount += jointSurfaceLayers.length;
    if (deformableBodyLayerCount !== 0 ||
        jointSurfaceMeshTriangleTrackCount !== 0 ||
        deformationMeshTriangleTrackCount !== 0 ||
        jointSurfaceTransformTrackCount !== jointSurfaceLayers.length) {
      throw new Error("Scene " + scene.id +
        " must render every source body and joint surface as a rigid image sprite with hierarchical transforms; SVG mesh tracks are disabled.");
    }
    if (compositeBaseMode) {
      const baseTarget = scene.id + "-" + character.id + "-base-art";
      if (!project.motion_tracks.some((item) =>
        item.target === baseTarget && item.property === "transform" &&
        item.values.some((value) => value !== item.values[0])
      )) {
        throw new Error("Scene " + scene.id + " complete-body base has no coordinated breathing/sway transform.");
      }
    }
  }

  const presenterPoseAssets = visibleCharacters.flatMap((character) => {
    const action = (character.scene_actions || {})[scene.id] ||
      ((scene.character_actions || {})[character.id] || {});
    const selected = String(action.pose_asset || "").trim().toLowerCase();
    if (!selected) return [];
    const available = Object.keys(character.pose_assets || {})
      .map((name) => name.toLowerCase());
    if (!available.includes(selected)) {
      throw new Error("Scene " + scene.id + " requests unknown presenter pose asset: " + selected);
    }
    return [selected];
  });

  const stagecraftCounts = stagecraftNodeCounts(scene);
  const stagecraftObjectPrefix = scene.id + "-stagecraft-object-";
  const stagecraftCameraParallaxTracks = project.motion_tracks.filter(track =>
    track.camera_parallax_depth_plane &&
    ["background", "midground", "foreground"].includes(track.camera_parallax_depth_plane) &&
    track.target === scene.id + "-stagecraft-plane-" + track.camera_parallax_depth_plane &&
    track.property === "transform"
  );
  const expectedMusicSyncCount = Array.isArray(scene.stagecraft?.music_sync_cues)
    ? scene.stagecraft.music_sync_cues.length : 0;
  if (scene.stagecraft && scene.director_camera?.movement &&
      String(scene.director_camera.movement).toLowerCase() !== "locked_off" &&
      stagecraftCameraParallaxTracks.length !== 3) {
    throw new Error("Scene " + scene.id +
      " requires camera-linked background, midground and foreground parallax tracks.");
  }
  const musicSyncTracks = project.motion_tracks.filter(track =>
    Boolean(track.music_sync_event) &&
    String(track.target || "").startsWith(stagecraftObjectPrefix) &&
    track.property === "filter" && track.loop !== true
  );
  const presenterSyncPrefix = scene.id + "-";
  const presenterMusicSyncTracks = project.motion_tracks.filter(track =>
    String(track.music_sync_event || "").startsWith("performer_") &&
    String(track.target || "").startsWith(presenterSyncPrefix)
  );
  const presenterBowStrokeTrackCount = presenterMusicSyncTracks.filter(
    track => track.music_sync_event === "performer_bow_stroke"
  ).length;
  const presenterFingerNoteTrackCount = presenterMusicSyncTracks.filter(
    track => track.music_sync_event === "performer_finger_note"
  ).length;
  const presenterBodyBalanceTrackCount = presenterMusicSyncTracks.filter(
    track => track.music_sync_event === "performer_body_balance"
  ).length;
  const presenterWeightShiftTrackCount = presenterMusicSyncTracks.filter(
    track => track.music_sync_event === "performer_weight_shift"
  ).length;
  const presenterBowTransformTracks = presenterMusicSyncTracks.filter(track =>
    track.music_sync_event === "performer_bow_stroke" &&
    track.target === presenterSyncPrefix + "violin-prince-prop-bow" &&
    track.property === "transform"
  );
  const presenterBowHandTransform = presenterMusicSyncTracks.find(track =>
    track.music_sync_event === "performer_bow_stroke" &&
    track.target === presenterSyncPrefix + "violin-prince-part-left_hand" &&
    track.property === "transform"
  );
  const presenterCharacter = (project.characters || []).find(character => character.id === "violin-prince");
  const presenterBowProp = presenterCharacter?.props?.bow;
  const presenterBowHand = (presenterCharacter?.layers || []).find(layer => layer.role === "left_hand");
  const bowTranslationTrackCount = project.motion_tracks.filter(track =>
    track.target === presenterSyncPrefix + "violin-prince-prop-bow" &&
    track.property === "translate"
  ).length;
  const parseCssMatrix = value => {
    const match = String(value).match(/^matrix\(([^)]+)\)$/);
    if (!match) return null;
    const values = match[1].split(",").map(Number);
    return values.length === 6 && values.every(Number.isFinite)
      ? { a: values[0], b: values[1], c: values[2], d: values[3], e: values[4], f: values[5] }
      : null;
  };
  const transformLocalPoint = (matrix, point, scale, layer) => ({
    x: Number(layer.x || 0) * scale + matrix.a * point.x * scale +
      matrix.c * point.y * scale + matrix.e,
    y: Number(layer.y || 0) * scale + matrix.b * point.x * scale +
      matrix.d * point.y * scale + matrix.f
  });
  let bowTipPositions = [];
  let bowGripAttachmentErrorMaxPx = Number.POSITIVE_INFINITY;
  if (presenterBowTransformTracks.length === 1 && presenterBowHandTransform &&
      presenterBowProp && presenterBowHand) {
    const fitted = fitCharacterToCanvas(presenterCharacter, project.width, project.height);
    const scale = Number(fitted.scale) || 1;
    const width = Number(presenterBowProp.width) || 1;
    const height = Number(presenterBowProp.height) || 1;
    const grip = {
      x: Number(presenterBowProp.pivot_x ?? 0.5) * width,
      y: Number(presenterBowProp.pivot_y ?? 0.5) * height
    };
    const gripOnHand = {
      x: Number(presenterBowProp.x || 0) + grip.x - Number(presenterBowHand.x || 0),
      y: Number(presenterBowProp.y || 0) + grip.y - Number(presenterBowHand.y || 0)
    };
    const rawAxis = presenterBowProp.stroke_axis || { x: 0.58, y: -0.81 };
    const axisLength = Math.hypot(Number(rawAxis.x), Number(rawAxis.y));
    const axis = axisLength > 0.001
      ? { x: Number(rawAxis.x) / axisLength, y: Number(rawAxis.y) / axisLength }
      : { x: 0.58, y: -0.81 };
    const edgeLimits = [];
    if (axis.x > 1e-6) edgeLimits.push((width - grip.x) / axis.x);
    else if (axis.x < -1e-6) edgeLimits.push((0 - grip.x) / axis.x);
    if (axis.y > 1e-6) edgeLimits.push((height - grip.y) / axis.y);
    else if (axis.y < -1e-6) edgeLimits.push((0 - grip.y) / axis.y);
    const tipDistance = Math.min(...edgeLimits.filter(value => Number.isFinite(value) && value > 0));
    const bowTip = { x: grip.x + axis.x * tipDistance, y: grip.y + axis.y * tipDistance };
    const bowMatrices = presenterBowTransformTracks[0].values || [];
    const handMatrices = presenterBowHandTransform.values || [];
    const count = Math.min(bowMatrices.length, handMatrices.length);
    const errors = [];
    for (let index = 0; index < count; index += 1) {
      const bowMatrix = parseCssMatrix(bowMatrices[index]);
      const handMatrix = parseCssMatrix(handMatrices[index]);
      if (!bowMatrix || !handMatrix) continue;
      const bowGripPoint = transformLocalPoint(bowMatrix, grip, scale, presenterBowProp);
      const handGripPoint = transformLocalPoint(handMatrix, gripOnHand, scale, presenterBowHand);
      errors.push(Math.hypot(bowGripPoint.x - handGripPoint.x, bowGripPoint.y - handGripPoint.y));
      bowTipPositions.push(transformLocalPoint(bowMatrix, bowTip, scale, presenterBowProp));
    }
    bowGripAttachmentErrorMaxPx = errors.length ? Math.max(...errors) : Number.POSITIVE_INFINITY;
  }
  const bowSlideXRange = bowTipPositions.length
    ? Math.max(...bowTipPositions.map(point => point.x)) - Math.min(...bowTipPositions.map(point => point.x)) : 0;
  const bowSlideYRange = bowTipPositions.length
    ? Math.max(...bowTipPositions.map(point => point.y)) - Math.min(...bowTipPositions.map(point => point.y)) : 0;
  const bowSlideTravelRangePx = Math.hypot(bowSlideXRange, bowSlideYRange);
  const presenterFingeringTrack = presenterMusicSyncTracks.find(track =>
    track.music_sync_event === "performer_finger_note" &&
    Array.isArray(track.music_sync_fingering_map)
  );
  const presenterFingeringMap = presenterFingeringTrack?.music_sync_fingering_map || [];
  const presenterFingeringSummary = presenterFingeringTrack?.music_sync_fingering_summary || {
    method: "unavailable", status: "missing_map", mapped_note_count: 0,
    open_string_note_count: 0, unsupported_note_count: 0, invalid_note_count: 0
  };
  if (scene.visual_mode === "full_body_performance" &&
      presenterFingerNoteTrackCount > 0 &&
      (!presenterFingeringTrack || presenterFingeringSummary.status === "missing_map")) {
    throw new Error("Full-body performance fingering tracks require pitch-to-string provenance.");
  }
  if (scene.visual_mode === "full_body_performance" &&
      fullBodyPerformanceCharacters.length > 0 &&
      (presenterBowStrokeTrackCount < 4 || presenterBowTransformTracks.length !== 1 ||
       !presenterBowHandTransform || bowSlideTravelRangePx < 26 ||
       bowGripAttachmentErrorMaxPx > 0.5 || bowTranslationTrackCount !== 0)) {
    throw new Error(
      "Full-body performance requires a hand-attached bow transform, at least 26px of measured bow-tip travel, a grip error no greater than 0.5px, and no independent bow translation."
    );
  }
  if (musicSyncTracks.length !== expectedMusicSyncCount) {
    throw new Error("Scene " + scene.id + " has " + musicSyncTracks.length +
      " measured music-sync animation tracks for " + expectedMusicSyncCount + " cues.");
  }
  const stagecraftTargets = new Set(project.motion_tracks
    .filter(track => track.property === "transform" && track.loop === true)
    .map(track => track.target));
  const expectedStagecraftIds = stagecraftMotionNodeIds(scene);
  const animatedStagecraftNodeCount = expectedStagecraftIds.filter(id => stagecraftTargets.has(id)).length;
  if (stagecraftCounts.total && animatedStagecraftNodeCount !== stagecraftCounts.total) {
    throw new Error("Scene " + scene.id + " stagecraft is missing looping motion tracks; static stagecraft is blocked.");
  }
  const visualLayers = Array.isArray(scene.visual_layers) ? scene.visual_layers : [];
  let independentLayerMotionCount = 0;
  if (String(scene.visual_mode || "").toLowerCase() === "director_shot") {
    if (visualLayers.length < 3) {
      throw new Error("Director shot " + scene.id + " needs at least three separate visual layers.");
    }
    const roles = new Set(visualLayers.map((layer) => String(layer.role || "").toLowerCase()));
    if (!roles.has("background") || !roles.has("subject")) {
      throw new Error("Director shot " + scene.id + " is missing a separate background or subject layer.");
    }
    if (!["foreground", "atmosphere", "graphic"].some((role) => roles.has(role))) {
      throw new Error("Director shot " + scene.id + " needs a foreground, atmosphere or graphic depth layer.");
    }
    const layerIds = new Set();
    const zIndexes = new Set();
    for (const layer of visualLayers) {
      const layerId = String(layer.id || "");
      const role = String(layer.role || "").toLowerCase();
      if (!layerId || layerIds.has(layerId)) {
        throw new Error("Director shot " + scene.id + " has a missing or duplicate visual layer ID.");
      }
      layerIds.add(layerId);
      const z = Number(layer.z_index);
      if (!Number.isInteger(z) || z < 0 || zIndexes.has(z)) {
        throw new Error("Director shot " + scene.id + " has an invalid or duplicated layer depth order.");
      }
      zIndexes.add(z);
      if (!layer.image || !existsSync(resolve(outputDir, layer.image))) {
        throw new Error("Director shot " + scene.id + " is missing staged layer asset " + layerId + ".");
      }
      if (role !== "background") {
        if (String(layer.asset_mode || "") !== "transparent_png" || !layer.asset_has_alpha) {
          throw new Error("Director shot " + scene.id + " layer " + layerId +
            " is not a verified transparent cutout.");
        }
      }
      const motionType = String(layer.motion?.type || "locked").toLowerCase();
      if (role !== "background" && motionType !== "locked") {
        independentLayerMotionCount += 1;
      }
    }
    const actualLayerMotionCount = new Set(project.motion_tracks
      .filter((track) =>
        String(track.target || "").startsWith(scene.id + "-layer-") &&
        track.property === "transform"
      )
      .map((track) => track.target)).size;
    if (actualLayerMotionCount < independentLayerMotionCount || independentLayerMotionCount < 2) {
      throw new Error("Director shot " + scene.id + " requested " + independentLayerMotionCount +
        " independently animated foreground/subject layers but Motion generated " +
        actualLayerMotionCount + ".");
    }
  }
  return {
    scene_id: scene.id,
    graphic_type: type,
    expected_graphic_items: expectedGraphicItems,
    animated_graphic_items: graphicMotionCount,
    visible_character_count: visibleCharacters.length,
    animated_presenter_count: animatedPresenterCount,
    presenter_gesture_keyframes: visibleCharacters.reduce((maximum, character) => {
      const action = (character.scene_actions || {})[scene.id] ||
        ((scene.character_actions || {})[character.id] || {});
      return Math.max(maximum, gestureKeyframeCount(action.gesture));
    }, 0),
    presenter_pose_asset_count: presenterPoseAssets.length,
    presenter_pose_assets: presenterPoseAssets,
    full_body_performance_character_count: fullBodyPerformanceCharacters.length,
    animated_full_body_parts: animatedFullBodyPartCount,
    animated_fingering_controls: animatedFingeringControlCount,
    animated_finger_segments: animatedFingerSegmentCount,
    animated_instrument_props: animatedInstrumentPropCount,
    preserved_composite_base_count: preservedCompositeBaseCount,
    animated_limb_segment_count: animatedLimbSegmentCount || 0,
    source_joint_surface_layer_count: sourceJointSurfaceLayerCount,
    deformable_body_layer_count: deformableBodyLayerCount,
    deformation_mesh_triangle_track_count: deformationMeshTriangleTrackCount,
    joint_surface_mesh_triangle_track_count: jointSurfaceMeshTriangleTrackCount,
    joint_surface_transform_track_count: jointSurfaceTransformTrackCount,
    full_body_visual_mode: preservedCompositeBaseCount > 0
      ? (fullBodyPerformanceCharacters.some(character => character.performance_base_mode === "segmented_source_body")
        ? "segmented_source_body" : "intact_composite_base")
      : "segmented_limb_rig",
    independent_layer_motion_count: independentLayerMotionCount,
    rendered_layer_count: visualLayers.length,
    stagecraft_environment: scene.stagecraft?.environment || "",
    animated_stagecraft_environment_nodes: stagecraftCounts.environment,
    animated_stagecraft_objects: stagecraftCounts.objects,
    animated_stagecraft_nodes: animatedStagecraftNodeCount,
    stagecraft_depth_plane_node_counts: {
      background: stagecraftCounts.background_depth,
      midground: stagecraftCounts.midground_depth,
      foreground: stagecraftCounts.foreground_depth
    },
    stagecraft_camera_parallax_track_count: stagecraftCameraParallaxTracks.length,
    stagecraft_camera_parallax_depth_planes: stagecraftCameraParallaxTracks
      .map(track => track.camera_parallax_depth_plane),
    music_sync_event_count: musicSyncTracks.length,
    music_sync_events: musicSyncTracks.map(track => ({event: track.music_sync_event, time_seconds: track.start, timing_source: track.music_sync_timing_source})),
    presenter_music_sync_track_count: presenterMusicSyncTracks.length,
    presenter_bow_stroke_track_count: presenterBowStrokeTrackCount,
    presenter_bow_attached_transform_track_count: presenterBowTransformTracks.length,
    bow_attached_tip_travel_range_px: Number(bowSlideTravelRangePx.toFixed(2)),
    bow_attached_tip_x_range_px: Number(bowSlideXRange.toFixed(2)),
    bow_attached_tip_y_range_px: Number(bowSlideYRange.toFixed(2)),
    bow_grip_attachment_error_max_px: Number.isFinite(bowGripAttachmentErrorMaxPx)
      ? Number(bowGripAttachmentErrorMaxPx.toFixed(4)) : null,
    presenter_bow_translation_track_count: bowTranslationTrackCount,
    presenter_finger_note_track_count: presenterFingerNoteTrackCount,
    presenter_fingering_map: presenterFingeringMap,
    presenter_fingering_summary: presenterFingeringSummary,
    presenter_body_balance_track_count: presenterBodyBalanceTrackCount,
    presenter_weight_shift_track_count: presenterWeightShiftTrackCount,
    presenter_sync_timing_sources: [...new Set(presenterMusicSyncTracks.map(track => track.music_sync_timing_source))]
  };
});
const motionReport = {
  status: "passed",
  renderer: "Motion + HyperFrames",
  total_motion_tracks: project.motion_tracks.length,
  animated_graphic_scene_count: motionSceneReports.filter((scene) => scene.expected_graphic_items > 0).length,
  animated_graphic_item_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_graphic_items, 0),
  animated_presenter_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_presenter_count, 0),
  presenter_pose_asset_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_pose_asset_count, 0),
  full_body_performance_scene_count: motionSceneReports.filter((scene) => scene.full_body_performance_character_count > 0).length,
  animated_full_body_part_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_full_body_parts, 0),
  animated_fingering_control_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_fingering_controls, 0),
  animated_finger_segment_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_finger_segments, 0),
  animated_instrument_prop_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_instrument_props, 0),
  preserved_composite_base_count: motionSceneReports.reduce((sum, scene) => sum + scene.preserved_composite_base_count, 0),
  animated_limb_segment_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_limb_segment_count, 0),
  source_joint_surface_layer_count: motionSceneReports.reduce((sum, scene) => sum + scene.source_joint_surface_layer_count, 0),
  deformable_body_layer_count: motionSceneReports.reduce((sum, scene) => sum + scene.deformable_body_layer_count, 0),
  deformation_mesh_triangle_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.deformation_mesh_triangle_track_count, 0),
  joint_surface_mesh_triangle_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.joint_surface_mesh_triangle_track_count, 0),
  joint_surface_transform_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.joint_surface_transform_track_count, 0),
  independent_layer_motion_count: motionSceneReports.reduce((sum, scene) => sum + scene.independent_layer_motion_count, 0),
  rendered_layer_count: motionSceneReports.reduce((sum, scene) => sum + scene.rendered_layer_count, 0),
  animated_stagecraft_environment_node_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_stagecraft_environment_nodes, 0),
  animated_stagecraft_object_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_stagecraft_objects, 0),
  animated_stagecraft_node_count: motionSceneReports.reduce((sum, scene) => sum + scene.animated_stagecraft_nodes, 0),
  animated_stagecraft_scene_count: motionSceneReports.filter(scene => scene.animated_stagecraft_nodes > 0).length,
  stagecraft_camera_parallax_track_count: motionSceneReports.reduce(
    (sum, scene) => sum + scene.stagecraft_camera_parallax_track_count, 0),
  stagecraft_camera_parallax_scene_count: motionSceneReports.filter(
    scene => scene.stagecraft_camera_parallax_track_count === 3
  ).length,
  stagecraft_camera_parallax_depth_planes: [...new Set(
    motionSceneReports.flatMap(scene => scene.stagecraft_camera_parallax_depth_planes)
  )],
  music_sync_event_count: motionSceneReports.reduce((sum, scene) => sum + scene.music_sync_event_count, 0),
  music_sync_events: motionSceneReports.flatMap(scene => scene.music_sync_events),
  presenter_music_sync_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_music_sync_track_count, 0),
  presenter_bow_stroke_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_bow_stroke_track_count, 0),
  presenter_bow_attached_transform_track_count: motionSceneReports.reduce(
    (sum, scene) => sum + scene.presenter_bow_attached_transform_track_count, 0),
  bow_attached_tip_travel_range_px: Math.max(0, ...motionSceneReports.map(scene => scene.bow_attached_tip_travel_range_px)),
  bow_grip_attachment_error_max_px: Math.max(0, ...motionSceneReports.map(scene =>
    Number(scene.bow_grip_attachment_error_max_px ?? 999))),
  presenter_bow_translation_track_count: motionSceneReports.reduce(
    (sum, scene) => sum + scene.presenter_bow_translation_track_count, 0),
  presenter_fingering_map_status: motionSceneReports.some(scene => scene.presenter_fingering_summary?.status === "manual_review_required")
    ? "manual_review_required" : (motionSceneReports.some(scene => scene.presenter_fingering_map?.length)
      ? "first_position_mapped" : "unavailable"),
  presenter_fingering_unsupported_note_count: motionSceneReports.reduce(
    (sum, scene) => sum + Number(scene.presenter_fingering_summary?.unsupported_note_count || 0) +
      Number(scene.presenter_fingering_summary?.invalid_note_count || 0), 0),
  presenter_finger_note_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_finger_note_track_count, 0),
  presenter_body_balance_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_body_balance_track_count, 0),
  presenter_weight_shift_track_count: motionSceneReports.reduce((sum, scene) => sum + scene.presenter_weight_shift_track_count, 0),
  presenter_sync_timing_sources: [...new Set(motionSceneReports.flatMap(scene => scene.presenter_sync_timing_sources))],
  three_d_character_scene_count: threeDCharacterLayers.size,
  three_d_character_review_only_scene_count: [...threeDCharacterLayers.values()].filter(scene => scene.reviewOnly).length,
  three_d_character_actor_count: [...threeDCharacterLayers.values()].reduce((sum, scene) => sum + scene.actorCount, 0),
  three_d_character_performance_note_count: [...threeDCharacterLayers.values()].reduce((sum, scene) => sum + scene.performanceNoteCount, 0),
  three_d_character_scenes: [...threeDCharacterLayers.values()],
  requires_non_publishable_review_export: [...threeDCharacterLayers.values()].some(scene => scene.reviewOnly),
  scenes: motionSceneReports
};

mkdirSync(resolve(outputDir, "dist"), { recursive: true });
writeFileSync(resolve(outputDir, "motion-report.json"),
  JSON.stringify(motionReport, null, 2) + "\n", "utf8");
const sceneIds = new Set();
const markup = project.scenes.map((scene, index) => {
  if (sceneIds.has(scene.id)) throw new Error("Scene ids must be unique: " + scene.id);
  sceneIds.add(scene.id);
  const start = Number(scene.start) || 0;
  const sceneDuration = Number(scene.duration);
  if (!scene.id || !Number.isFinite(sceneDuration) || sceneDuration <= 0) {
    throw new Error("Every scene needs an id and positive duration.");
  }
  const presenterLayout = scene.visual_composition?.layout === "graphic_left_presenter_right";
  const backgroundClass = presenterLayout
    ? "clip scene-background scene-background--presenter-layout"
    : "clip scene-background";
  const visualLayers = Array.isArray(scene.visual_layers) ? scene.visual_layers : [];
  const layeredMarkup = visualLayers.map((layer, layerIndex) => {
    const role = String(layer.role || "foreground").toLowerCase();
    const isBackground = role === "background";
    const layerId = isBackground
      ? scene.id + "-background"
      : scene.id + "-layer-" + String(layer.id || layerIndex + 1);
    const className = isBackground
      ? backgroundClass + " scene-layer scene-layer--background"
      : "clip scene-layer scene-layer--" + escapeHtml(role);
    const objectFit = isBackground ? "cover" : "contain";
    const style = [
      "z-index:" + Number(layer.z_index ?? (10 + layerIndex)),
      "object-fit:" + objectFit
    ].join(";");
    return '<img class="' + className + '" id="' + escapeHtml(layerId) +
      '" data-start="' + start + '" data-duration="' + sceneDuration +
      '" data-track-index="' + (index * 100 + Number(layer.z_index ?? layerIndex + 1)) +
      '" src="' + escapeHtml(layer.image) + '" style="' + style +
      '" alt="" draggable="false">';
  }).join("");
  const background = layeredMarkup || (scene.image
    ? '<img class="' + backgroundClass + '" id="' + escapeHtml(scene.id) +
      '-background" data-start="' + start + '" data-duration="' + sceneDuration +
      '" data-track-index="' + index + '" src="' + escapeHtml(scene.image) +
      '" alt="" draggable="false">'
    : '<div class="clip scene-background" id="' + escapeHtml(scene.id) +
      '-background" data-start="' + start + '" data-duration="' + sceneDuration +
      '" data-track-index="' + index + '" style="background:' +
      escapeHtml(scene.background_color || "#101b2b") + '"></div>');
  const titleClass = presenterLayout ? "clip scene-title scene-title--with-presenter" : "clip scene-title";
  const captionClass = presenterLayout
    ? "clip scene-caption scene-caption--with-presenter"
    : (index === 0 ? "clip scene-caption scene-caption--intro" : "clip scene-caption");
  const chapter = escapeHtml(scene.graphic_label || (index === 0 ? "THE HOOK" : index === project.scenes.length - 1 ? "THE PAYOFF" : "THE DETAIL"));
  const editorialPosition = Number(scene.editorial_index);
  const editorialIndex = String(
    Number.isFinite(editorialPosition) ? editorialPosition + 1 : index + 1
  ).padStart(2, "0");
  const editorialTotal = String(scene.editorial_total || project.scenes.length).padStart(2, "0");
  const brand = '<div class="clip scene-brand" id="' + escapeHtml(scene.id) +
    '-brand" data-start="' + (start + 0.04) + '" data-duration="' +
    Math.max(0.25, sceneDuration - 0.04) + '" data-track-index="' + (9 + index * 3) + '">' +
    '<span class="scene-brand__name">VIOLIN PRINCE</span>' +
    '<span class="scene-brand__separator"></span>' +
    '<span class="scene-brand__chapter">' + chapter + '</span>' +
    '<span class="scene-brand__index">' + editorialIndex + ' / ' + editorialTotal + '</span>' +
    '</div>';
  const titleText = String(scene.title || (index === 0 ? project.title : "")).trim();
  const title = titleText
    ? '<div class="' + titleClass + '" id="' + escapeHtml(scene.id) +
      '-title" data-start="' + (start + 0.18) + '" data-duration="' +
      Math.max(0.25, sceneDuration - 0.18) + '" data-track-index="' + (10 + index * 3) + '">' +
      escapeHtml(titleText) + '</div>'
    : "";
  const caption = '<div class="' + captionClass + '" id="' + escapeHtml(scene.id) +
    '-caption" data-start="' + (start + 0.52) + '" data-duration="' +
    Math.max(0.25, sceneDuration - 0.52) + '" data-track-index="' + (11 + index * 3) + '">' +
    escapeHtml(scene.caption || "") + '</div>';
  const grade = '<div class="clip scene-grade" id="' + escapeHtml(scene.id) +
    '-grade" data-start="' + start + '" data-duration="' + sceneDuration +
    '" data-track-index="' + (8 + index * 3) + '"></div>';
  const graphic = renderMotionGraphic(scene);
  const atmosphere = renderAmbientMotif(scene);
  const stagecraftMarkup = renderStagecraftMarkup(scene, width, height, index);
  const threeDCharacterMarkup = threeDCharacterLayers.get(scene.id)?.markup || "";
  const characters = (project.characters || []).map((character, characterIndex) =>
    renderCharacter(character, scene, index, characterIndex, width, height)
  ).join("");
  const foregroundStagecraft = renderStagecraftForegroundMarkup(scene, width, height, index);
  const cameraWorld = '<div class="scene-camera-world" id="' + escapeHtml(scene.id + "-camera-world") + '">' +
    background + grade + atmosphere + stagecraftMarkup + threeDCharacterMarkup + characters + foregroundStagecraft + '</div>';
  return cameraWorld + brand + title + caption + graphic;
}).join("");

const html = '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1">' +
  '<title>' + escapeHtml(project.title || "Violin Prince") + '</title>' +
  '<style>' +
  '@font-face{font-family:DMSerifDisplay;src:url("./assets/fonts/DMSerifDisplay-Regular.woff2") format("woff2");font-weight:400;font-display:swap}' +
  '@font-face{font-family:DMSans;src:url("./assets/fonts/DMSans.woff2") format("woff2");font-weight:100 900;font-style:normal;font-display:swap}' +
  'html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#050b13}' +
  '#root{position:relative;width:' + width + 'px;height:' + height + 'px;overflow:hidden;background:var(--vp-dominant,#050b13);color:var(--vp-secondary,#f4ead9)}' +
  '.scene-background{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transform:scale(1.06);will-change:transform,opacity}' +
  '.scene-camera-world{position:absolute;inset:0;width:100%;height:100%;z-index:1;transform-origin:50% 50%;will-change:transform}' +
  '.scene-layer{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;will-change:transform,opacity,filter;transform-origin:50% 50%}' +
  '.scene-layer:not(.scene-layer--background){opacity:0;object-position:center center}' +
  '.scene-background--presenter-layout{filter:none}' +
  '.scene-grade{position:absolute;inset:0;z-index:5;pointer-events:none;background:radial-gradient(ellipse at 50% 43%,rgba(238,199,143,.10) 0%,rgba(238,199,143,0) 40%),radial-gradient(ellipse at 18% 61%,rgba(78,145,154,.09) 0%,rgba(78,145,154,0) 42%),radial-gradient(ellipse at 84% 57%,rgba(177,122,82,.09) 0%,rgba(177,122,82,0) 40%),radial-gradient(ellipse at 50% 44%,rgba(0,0,0,0) 34%,rgba(2,5,12,.42) 100%),linear-gradient(180deg,rgba(3,7,14,.25) 0%,rgba(3,8,15,.02) 34%,rgba(3,8,15,.08) 68%,rgba(3,8,15,.44) 100%)}' +
  '.scene-brand{position:absolute;left:0;right:0;top:0;height:112px;z-index:48;display:flex;align-items:flex-start;gap:12px;padding:36px 7% 0;box-sizing:border-box;background:linear-gradient(180deg,rgba(4,8,16,.66) 0%,rgba(4,10,18,.24) 58%,rgba(4,10,18,0) 100%);color:var(--vp-accent,#e7d4ad);font:700 10px/1 DMSans,Arial,sans-serif;letter-spacing:.22em;text-transform:uppercase;text-shadow:0 2px 12px rgba(0,0,0,.75);opacity:0}' +
  '.scene-brand__name{color:var(--vp-secondary,#f6ead6)}' +
  '.scene-brand__separator{width:1px;height:13px;background:var(--vp-accent,rgba(190,151,91,.7));margin-top:-1px}' +
  '.scene-brand__chapter{color:var(--vp-accent,#c7aa79);font-weight:500;letter-spacing:.15em}' +
  '.scene-brand__index{margin-left:auto;color:rgba(240,226,203,.72);font-size:11px;letter-spacing:.18em}' +
  '.scene-title,.scene-caption{position:absolute;left:7%;right:7%;opacity:0;text-shadow:0 6px 28px rgba(0,0,0,.72);z-index:22}' +
  '.scene-title{top:18%;max-width:86%;color:var(--vp-secondary,#fbf0df);font:400 50px/.99 DMSerifDisplay,Georgia,serif;letter-spacing:-.025em}' +
  '.scene-caption{top:18.5%;color:var(--vp-accent,#e8c98d);font:700 15px/1.25 DMSans,Arial,sans-serif;letter-spacing:.17em;text-transform:uppercase;max-width:82%}' +
  '.scene-caption--intro{top:31%;max-width:86%;font-size:14px;letter-spacing:.19em}' +
  '.scene-title--with-presenter{left:5%;right:auto;top:14%;width:43%;font-size:28px;line-height:1.02}' +
  '.scene-caption--with-presenter{left:5%;right:auto;top:18.5%;width:41%;max-width:41%;font-size:13px;letter-spacing:.12em}' +
  '.character-rig{position:absolute;width:100%;height:100%;opacity:0;transform-origin:top left;z-index:38}' +
  '.character-motion{position:absolute;inset:0;width:100%;height:100%;transform-origin:50% 70%;will-change:transform}' +
  '.scene-stagecraft{position:absolute;inset:0;width:100%;height:100%;z-index:2;overflow:hidden;pointer-events:none;mix-blend-mode:screen}' +
  '.scene-3d-character-layer{position:absolute;inset:0;width:100%;height:100%;border:0;z-index:34;overflow:hidden;background:transparent;pointer-events:none}' +
  '.scene-stagecraft svg{display:block;width:100%;height:100%;overflow:visible}' +
  '.scene-stagecraft-images{position:absolute;inset:0;width:100%;height:100%;overflow:hidden;pointer-events:none;mix-blend-mode:normal}' +
  '.scene-stagecraft-images--background{z-index:1}' +
  '.scene-stagecraft-images--midground{z-index:6}' +
  '.scene-stagecraft-images--foreground{z-index:40}' +
  '.stagecraft-image-position{position:absolute;transform:translate(-50%,-50%);transform-origin:center;pointer-events:none}' +
  '.stagecraft-image-node{display:block;width:100%;height:100%;object-fit:contain;max-width:none;pointer-events:none;transform-origin:center;will-change:transform,opacity;filter:drop-shadow(0 10px 22px rgba(0,0,0,.34))}' +
  '.scene-stagecraft-foreground{position:absolute;inset:0;width:100%;height:100%;z-index:45;overflow:hidden;pointer-events:none}' +
  '.scene-stagecraft-foreground svg{display:block;width:100%;height:100%;overflow:visible}' +
  '.stagecraft-depth-plane{transform-box:view-box;transform-origin:50% 50%;will-change:transform}' +
  '.stagecraft-depth-plane--background{isolation:isolate}' +
  '.stagecraft-depth-plane--midground,.stagecraft-depth-plane--foreground{pointer-events:none}' +
  '.stagecraft-node{transform-box:fill-box;transform-origin:center;will-change:transform,opacity}' +
  '.rig-base-art{position:absolute;object-fit:contain;max-width:none;pointer-events:none;will-change:transform}' +
  '.rig-part,.rig-expression,.rig-pose,.rig-prop{position:absolute;object-fit:contain;max-width:none;pointer-events:none}' +
  '.rig-part--mesh{display:block;overflow:visible}' +
  '.motion-graphic{position:absolute;left:auto;top:auto;right:auto;bottom:auto;width:86%;height:auto;z-index:34;overflow:visible;color:#f4ead9;opacity:0;padding:0;border:0;background:none;box-shadow:none;border-radius:0;text-shadow:0 3px 16px rgba(0,0,0,.82),0 1px 3px rgba(0,0,0,.95)}' +
  '.motion-graphic--full{left:7%;top:27%;width:86%;min-height:0}' +
  '.motion-graphic--with-presenter{left:5%;top:27%;width:40%;min-height:0;padding:0}' +
  '.graphic-eyebrow{margin:0 0 11px;color:var(--vp-secondary,#70b9b2);font:700 11px/1.2 DMSans,Arial,sans-serif;letter-spacing:.21em;text-transform:uppercase}' +
  '.graphic-heading{margin:0;color:var(--vp-secondary,#fbf0df);font:400 25px/1.08 DMSerifDisplay,Georgia,serif;letter-spacing:-.01em}' +
  '.graphic-detail{margin:12px 0 0;color:#b9c7c9;font:400 14px/1.38 DMSans,Arial,sans-serif;letter-spacing:.01em}' +
  '.graphic-flow{position:relative;height:290px;margin-top:14px}' +
  '.graphic-flow-lines{position:absolute;inset:0;width:100%;height:100%;overflow:visible}' +
  '.graphic-connector{fill:none;stroke:#6ab7b0;stroke-width:2;stroke-linecap:round;stroke-dasharray:1;stroke-dashoffset:1;filter:drop-shadow(0 0 5px rgba(106,183,176,.28))}' +
  '.graphic-step{position:absolute;left:0;right:0;display:flex;align-items:center;gap:13px;min-height:54px;opacity:0;transform:translateY(18px) scale(.96)}' +
  '.graphic-node-index{display:inline-block;flex:0 0 28px;width:28px;height:auto;border:0;border-radius:0;background:none;color:#eacb8b;font:700 12px/1.2 DMSans,Arial,sans-serif;letter-spacing:.06em;box-shadow:none;text-shadow:0 2px 9px rgba(0,0,0,.9)}' +
  '.graphic-step-label{color:#f5ecde;font:500 17px/1.2 DMSans,Arial,sans-serif;letter-spacing:.025em;overflow-wrap:anywhere}' +
  '.graphic-bars{display:flex;align-items:flex-end;justify-content:space-around;gap:12px;height:280px;margin-top:24px;padding:12px 4px 0;border-bottom:1px solid rgba(183,199,214,.35)}' +
  '.graphic-bar-column{display:flex;flex:1;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:9px;opacity:0}' +
  '.graphic-bar-value,.graphic-bar-label{font:600 12px/1.15 system-ui,sans-serif;color:#dce6ed;text-align:center}' +
  '.graphic-bar-track{display:flex;align-items:flex-end;justify-content:center;width:min(48px,70%);height:68%;background:rgba(74,190,185,.09);border:1px solid rgba(74,190,185,.2);border-radius:9px;overflow:hidden}' +
  '.graphic-bar-fill{width:100%;transform:scaleY(0);transform-origin:bottom;background:linear-gradient(180deg,#ebca8b,#4abeb9);border-radius:8px 8px 0 0;box-shadow:0 0 22px rgba(74,190,185,.24)}' +
  '.graphic-wave{width:100%;height:210px;margin-top:32px;overflow:visible}' +
  '.graphic-wave-path{fill:none;stroke:var(--vp-accent,#ebca8b);stroke-width:3.5;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:1;filter:drop-shadow(0 0 8px rgba(74,190,185,.42))}' +
  '.graphic-wave-marker{fill:#f7f1e6;stroke:#4abeb9;stroke-width:3}' +
  '.visual-motif{position:absolute;z-index:25;pointer-events:none;mix-blend-mode:screen}' +
  '.visual-motif--rings{right:-7%;top:24%;width:66%;height:50%;opacity:.48;overflow:visible}' +
  '.visual-motif--rings circle{fill:none;stroke:#4abeb9;stroke-width:1.4;stroke-opacity:.6;transform-box:fill-box;transform-origin:center}' +
  '.visual-motif--rings circle:nth-child(2){stroke:#ebca8b;stroke-opacity:.48;stroke-dasharray:5 12}' +
  '.visual-motif--rings circle:nth-child(3){stroke:#f7f1e6;stroke-opacity:.35;stroke-dasharray:2 9}' +
  '.visual-motif--rings path{fill:none;stroke:#ebca8b;stroke-width:3;stroke-linecap:round;stroke-dasharray:2 8;filter:drop-shadow(0 0 8px rgba(235,202,139,.6))}' +
  '.visual-motif--spectrum{left:8%;right:8%;bottom:22%;height:92px;display:flex;align-items:center;justify-content:center;gap:7px;opacity:.58}' +
  '.visualizer-bar{display:block;flex:1;max-width:17px;border-radius:9px 9px 3px 3px;transform:scaleY(.22);transform-origin:center bottom;background:linear-gradient(180deg,#f7f1e6 0%,#ebca8b 42%,#4abeb9 100%);box-shadow:0 0 14px rgba(74,190,185,.24)}' +
  // Expression plates replace the base face crop; showing both creates a ghosted double face.
  '.rig-part[data-role="face"]{opacity:0}' +
  '.character-rig[data-head-plates="true"]:not([data-pose-active="true"]) .rig-part[data-role="head"],.character-rig[data-head-plates="true"]:not([data-pose-active="true"]) .rig-part[data-role="face"]{opacity:0}' +
  '.character-rig[data-head-plates="true"] .rig-expression{opacity:0}' +
  '.character-rig[data-pose-active="true"] .rig-head-variant,.character-rig[data-pose-active="true"] .rig-head-angle{opacity:0!important}' +
  '.rig-head-variant,.rig-head-angle{pointer-events:none}' +
  '.character-rig[data-pose-active="true"] .rig-part{opacity:0}' +
  '.character-rig[data-pose-active="true"]:not([data-pose-name="resting_hands"]) .rig-expression{opacity:0}' +
  '</style></head><body><div id="root" data-composition-id="root" data-start="0"' +
  ' data-duration="' + duration + '" data-fps="' + fps + '"' +
  ' data-width="' + width + '" data-height="' + height + '" style="' + themeStyle + '">' + markup +
  '</div><script>window.VP_PROJECT=' + JSON.stringify(project).replace(/</g, "\\u003c") +
  ';</script><script src="./dist/player.js"></script>' +
  '</body></html>';

writeFileSync(resolve(outputDir, "index.html"), html, "utf8");
await bundle({
  entryPoints: [new URL("./src/player.mjs", import.meta.url).pathname],
  bundle: true,
  format: "iife",
  platform: "browser",
  target: ["chrome120"],
  outfile: resolve(outputDir, "dist/player.js"),
  legalComments: "none"
});
