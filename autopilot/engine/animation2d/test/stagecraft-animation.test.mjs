import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  buildStagecraftMotion,
  renderStagecraftMarkup,
  renderStagecraftForegroundMarkup,
  stagecraftMotionNodeIds,
  stagecraftNodeCounts
} from "../src/stagecraft.mjs";
import {
  compileMotionTracks,
  directorDepthPlaneParallaxKeyframes
} from "../src/motion-build.mjs";

for (const environment of ["city_night", "forest_dusk", "space", "concert_stage", "laboratory", "abstract"]) {
  test(environment + " produces a moving vector environment", () => {
    const scene = { id: "stage-test", start: 1, duration: 6, stagecraft: { environment } };
    const markup = renderStagecraftMarkup(scene);
    const ids = stagecraftMotionNodeIds(scene);
    const tracks = buildStagecraftMotion(scene);
    assert.ok(markup.includes("<svg"));
    assert.ok(markup.includes("scene-stagecraft--" + environment));
    assert.ok(markup.includes('class="clip scene-stagecraft'));
    if (environment === "laboratory") {
      assert.ok(markup.includes('stroke="#9ad7d5"'), "laboratory should retain its full-frame grid");
      assert.ok(markup.includes('fill="#62d7d1"'), "laboratory should retain soft atmospheric light");
      assert.ok(!markup.includes('rx="26"'), "laboratory must not render a rounded display card");
      assert.ok(!markup.includes('fill="#092a3a"'), "laboratory must not render a filled information panel");
    }
    if (environment === "concert_stage") {
      assert.ok(markup.includes('class="concert-stage-architecture"'));
      assert.ok(markup.includes("beam-teal"), "concert hall must include volumetric light shafts");
      assert.ok(markup.includes("velvet"), "concert hall must include velvet curtain material");
      assert.ok(stagecraftNodeCounts(scene).environment >= 14,
        "premium concert stage must animate lighting and atmospheric depth");
      const foreground = renderStagecraftForegroundMarkup(scene);
      assert.ok(foreground.includes('class="clip scene-stagecraft-foreground"'));
      assert.ok(foreground.includes("audience-fade"), "foreground audience plate must establish cinematic depth");
    }
    assert.ok(markup.includes('data-start="1"'));
    assert.ok(markup.includes('data-duration="6"'));
    assert.ok(ids.length >= 3);
    for (const id of ids) {
      const track = tracks.find(item => item.target === id && item.property === "transform");
      assert.ok(track, "missing transform track for " + id);
      assert.equal(track.loop, true);
      assert.equal(track.start, 1);
      assert.notDeepEqual(track.values[0], track.values[1]);
    }
    assert.equal(stagecraftNodeCounts(scene).total, ids.length);
  });
}

test("long generated scene and object identifiers shorten deterministically without changing the node namespace", () => {
  const scene = {
    id: "melody-stories-counterpoint-performance-payoff-scene-description-that-is-very-long",
    start: 0,
    duration: 4,
    stagecraft: {
      environment: "abstract",
      objects: [
        {
          id: "independent-melodic-lines-weave-together-in-a-rich-polyphonic-texture-left-voice",
          kind: "music_note", x: .25, y: .35, motion: "float"
        },
        {
          id: "independent-melodic-lines-weave-together-in-a-rich-polyphonic-texture-right-voice",
          kind: "music_note", x: .75, y: .65, motion: "sway"
        }
      ]
    }
  };
  const ids = stagecraftMotionNodeIds(scene);
  assert.ok(ids.length > 0);
  assert.ok(ids.every(id => /^[a-z0-9_-]+$/.test(id)), "generated SVG node IDs must remain safe");
  assert.ok(ids.every(id => {
    const suffix = id.split("-stagecraft-").at(-1);
    return suffix.length <= 48 && /^[a-z0-9_-]+$/.test(suffix);
  }), "each shortened Stagecraft component must fit its 48-character contract");
  const objectIds = ids.filter(id => id.includes("-stagecraft-object-"));
  assert.equal(objectIds.length, 2);
  assert.equal(new Set(ids).size, ids.length, "shortened IDs must remain unique within the scene");
  assert.ok(ids.some(id => id.includes("-stagecraft-object-")), "object IDs retain their established namespace");
  assert.deepEqual(stagecraftMotionNodeIds(scene), ids, "shortened IDs must be stable across builds");
});

test("story-specific props are separate, moving SVG objects", () => {
  const scene = {
    id: "object-test", start: 0, duration: 4,
    stagecraft: {
      environment: "space",
      objects: [
        { id: "note", kind: "music_note", x: .2, y: .3, motion: "float", color: "#f0d49a" },
        { id: "gear", kind: "gear", x: .5, y: .5, motion: "rotate", size: 50 },
        { id: "comet", kind: "comet", x: .8, y: .7, motion: "travel_left" }
      ]
    }
  };
  const markup = renderStagecraftMarkup(scene);
  const ids = stagecraftMotionNodeIds(scene);
  const tracks = buildStagecraftMotion(scene);
  assert.ok(markup.includes(">♪</text>"));
  assert.ok(markup.includes("<polygon"));
  assert.equal(stagecraftNodeCounts(scene).objects, 3);
  for (const id of ids.filter(value => value.includes("-object-"))) {
    assert.ok(tracks.some(track => track.target === id && track.property === "transform"));
  }
});

test("violin props render a recognizable instrument with body, neck, strings and f-holes", () => {
  const scene = {
    id: "violin-prop-test", start: 0, duration: 4,
    stagecraft: {
      environment: "concert_stage",
      objects: [{
        id: "hero-violin", kind: "violin", x: .5, y: .55, size: 110,
        color: "#d7a56e", motion: "float", amplitude: 3,
        period_seconds: 5, depth_plane: "midground"
      }]
    }
  };
  const markup = renderStagecraftMarkup(scene);
  const ids = stagecraftMotionNodeIds(scene);
  assert.ok(markup.includes('class="stagecraft-violin"'));
  assert.ok(markup.includes('M0 -52 C-16 -72'), "the violin body silhouette must be authored");
  assert.ok(markup.includes('M-8 -54 L-6 -194'), "the neck and fingerboard must be visible");
  assert.ok(markup.includes('M-31 -8'), "both f-holes must be present");
  assert.ok(markup.includes('M-4 -224 L-4 66'), "the four strings must span the instrument");
  assert.equal(stagecraftNodeCounts(scene).objects, 1);
  assert.equal(ids.length > 0, true);
  assert.ok(buildStagecraftMotion(scene).some(track => track.target.includes("object-hero-violin")));
});

test("purpose-based object library props render as original animated SVG assets", () => {
  const cases = [
    ["microscope", "microscope"],
    ["book", "book"],
    ["lightbulb", "lightbulb"],
    ["smartphone", "smartphone"],
    ["laptop", "laptop"],
    ["camera", "camera"],
    ["atom", "atom"],
    ["dna", "dna"],
    ["plant", "plant"],
    ["clock", "clock"],
    ["house", "house"],
    ["car", "car"],
    ["magnifying_glass", "magnifying-glass"]
  ];
  for (const [kind, id] of cases) {
    const scene = {
      id: "library-" + id, start: 0, duration: 3,
      stagecraft: {
        environment: "abstract",
        objects: [{ id: "catalog-object", kind, x: .2, y: .25, motion: "float", size: 34 }]
      }
    };
    const markup = renderStagecraftMarkup(scene);
    assert.ok(markup.includes("stagecraft-node"), kind + " should render an SVG node");
    assert.equal(stagecraftNodeCounts(scene).objects, 1);
    assert.ok(buildStagecraftMotion(scene).some(track => track.target.includes("object-catalog-object")));
  }
});

test("supporting character library profiles render as original SVG cast members", () => {
  const cases = [
    ["scientist", "scientist"],
    ["educator", "educator"],
    ["musician", "musician"]
  ];
  for (const [kind, id] of cases) {
    const scene = {
      id: "cast-" + id, start: 0, duration: 4,
      stagecraft: {
        environment: "laboratory",
        objects: [{
          id: "supporting-character",
          kind,
          x: .88,
          y: .52,
          size: 64,
          motion: "sway",
          depth_plane: "midground"
        }]
      }
    };
    const markup = renderStagecraftMarkup(scene);
    assert.ok(markup.includes("stagecraft-node"), kind + " should render a vector character");
    assert.equal(stagecraftNodeCounts(scene).objects, 1);
    assert.ok(buildStagecraftMotion(scene).some(track =>
      track.target.includes("object-supporting-character") && track.property === "transform"
    ));
  }
});

test("measured music cues create timed non-looping accents on animated props", () => {
  const scene = {
    id: "sync-test", start: 2, duration: 4,
    stagecraft: {
      environment: "concert_stage",
      objects: [{ id: "music-note", kind: "music_note", x: .5, y: .4, motion: "float" }],
      music_sync_cues: [{
        time_seconds: 3.5,
        requested_time_seconds: 3.5,
        event: "String reveal",
        reason: "The reveal lands on the measured beat.",
        timing_source: "decoded_audio_beat_grid",
        alignment_error_seconds: 0
      }]
    }
  };
  const tracks = buildStagecraftMotion(scene);
  const pulse = tracks.find(item => item.music_sync_event === "String reveal");
  assert.ok(pulse);
  assert.equal(pulse.property, "filter");
  assert.equal(pulse.start, 3.5);
  assert.equal(pulse.loop, false);
  assert.ok(pulse.target.includes("object-music-note"));
  assert.equal(pulse.music_sync_timing_source, "decoded_audio_beat_grid");
});

test("music cues outside the scene or without measured timing are rejected", () => {
  const base = {
    id: "sync-invalid", start: 2, duration: 4,
    stagecraft: {
      environment: "concert_stage",
      objects: [{ id: "note", kind: "music_note" }],
      music_sync_cues: [{
        time_seconds: 6.1,
        requested_time_seconds: 6.1,
        event: "Late cue",
        reason: "It is outside the scene.",
        timing_source: "decoded_audio_beat_grid",
        alignment_error_seconds: 0
      }]
    }
  };
  assert.throws(() => buildStagecraftMotion(base), /occur inside the animated scene/);
  base.stagecraft.music_sync_cues[0].time_seconds = 3;
  base.stagecraft.music_sync_cues[0].timing_source = "guessed_timing";
  assert.throws(() => buildStagecraftMotion(base), /aligned to a measured audio beat or onset/);
});


test("catalogued instrument PNGs render on a normal-blend image plane with independent motion", () => {
  const scene = {
    id: "mint-image-test", start: 0, duration: 4,
    stagecraft: {
      environment: "abstract",
      objects: [],
      image_assets: [{
        id: "mint-violin",
        image_src: "assets/visual-instruments/mint-cc0/violin.png",
        x: .28, y: .52, size: 180, motion: "sway",
        period_seconds: 4, depth_plane: "midground"
      }]
    }
  };
  const markup = renderStagecraftMarkup(scene);
  const ids = stagecraftMotionNodeIds(scene);
  const counts = stagecraftNodeCounts(scene);
  const tracks = buildStagecraftMotion(scene);
  assert.ok(markup.includes("scene-stagecraft-images--midground"));
  assert.ok(markup.includes('class="stagecraft-image-node"'));
  assert.ok(markup.includes('src="assets/visual-instruments/mint-cc0/violin.png"'));
  assert.ok(ids.includes("mint-image-test-stagecraft-object-mint-violin"));
  assert.ok(tracks.some(track => track.target === "mint-image-test-stagecraft-object-mint-violin" && track.property === "transform"));
  assert.equal(counts.objects, 1);
  assert.ok(!markup.includes('mix-blend-mode'), "image blending is controlled separately from SVG light effects");
});


test("catalogue image cutouts respect background, midground and foreground depth planes", () => {
  const scene = {
    id: "image-depth-test", start: 0, duration: 4,
    stagecraft: {
      environment: "abstract",
      objects: [],
      image_assets: [
        {
          id: "background-violin",
          image_src: "assets/visual-instruments/mint-cc0/violin.png",
          x: .2, y: .5, size: 120, motion: "float", depth_plane: "background"
        },
        {
          id: "midground-violin",
          image_src: "assets/visual-instruments/mint-cc0/violin.png",
          x: .5, y: .5, size: 120, motion: "float", depth_plane: "midground"
        },
        {
          id: "foreground-violin",
          image_src: "assets/visual-instruments/mint-cc0/violin.png",
          x: .8, y: .5, size: 120, motion: "float", depth_plane: "foreground"
        }
      ]
    }
  };
  const markup = renderStagecraftMarkup(scene);
  assert.ok(markup.includes('class="clip scene-stagecraft-images scene-stagecraft-images--background"'));
  assert.ok(markup.includes('class="clip scene-stagecraft-images scene-stagecraft-images--midground"'));
  assert.ok(markup.includes('class="clip scene-stagecraft-images scene-stagecraft-images--foreground"'));
  assert.ok(markup.indexOf("background-violin") < markup.indexOf("midground-violin"));
  assert.ok(markup.indexOf("midground-violin") < markup.indexOf("foreground-violin"));
  const buildSource = readFileSync(
    resolve(dirname(fileURLToPath(import.meta.url)), "../build.mjs"),
    "utf8"
  );
  assert.ok(buildSource.includes(".scene-stagecraft-images--background{z-index:1}"));
  assert.ok(buildSource.includes(".scene-stagecraft-images--midground{z-index:6}"));
  assert.ok(buildSource.includes(".scene-stagecraft-images--foreground{z-index:40}"));
  assert.equal(stagecraftNodeCounts(scene).objects, 3);
});

test("original transparent local vector plates render on the independent image plane", () => {
  const scene = {
    id: "vector-plate-test", start: 0, duration: 5,
    stagecraft: {
      environment: "abstract",
      objects: [],
      image_assets: [{
        id: "plate-violin-mechanism",
        image_src: "assets/visual-plates/local-vector/plate-violin-mechanism.png",
        x: .72, y: .52, size: 200, motion: "float",
        period_seconds: 8.4, depth_plane: "midground"
      }]
    }
  };
  const markup = renderStagecraftMarkup(scene);
  const ids = stagecraftMotionNodeIds(scene);
  const tracks = buildStagecraftMotion(scene);
  assert.ok(markup.includes("scene-stagecraft-images"));
  assert.ok(markup.includes('src="assets/visual-plates/local-vector/plate-violin-mechanism.png"'));
  assert.ok(ids.includes("vector-plate-test-stagecraft-object-plate-violin-mechanism"));
  assert.ok(tracks.some(track => track.target === "vector-plate-test-stagecraft-object-plate-violin-mechanism"));
  assert.equal(stagecraftNodeCounts(scene).objects, 1);
});

test("image_asset stagecraft objects reject remote URLs and path traversal", () => {
  for (const image_src of [
    "https://mint.gg/free-3d-models/png/violin.png",
    "assets/visual-instruments/mint-cc0/../../private.png",
    "assets/visual-plates/local-vector/../../private.png"
  ]) {
    assert.throws(() => renderStagecraftMarkup({
      id: "unsafe-image-test",
      stagecraft: {
        environment: "abstract",
        objects: [{ id: "unsafe", kind: "image_asset", image_src }]
      }
    }), /catalogued local PNG path/);
  }
});

test("invalid environment, object kind, duplicate id and color are rejected", () => {
  assert.throws(() => renderStagecraftMarkup({ id:"bad", stagecraft:{ environment:"photo" } }), /Unsupported stagecraft environment/);
  assert.throws(() => renderStagecraftMarkup({ id:"bad", stagecraft:{ environment:"space", objects:[{id:"x",kind:"jpeg"}] } }), /Unsupported stagecraft object kind/);
  assert.throws(() => renderStagecraftMarkup({ id:"bad", stagecraft:{ environment:"space", objects:[{id:"x"},{id:"x"}] } }), /IDs must be unique/);
  assert.throws(() => renderStagecraftMarkup({ id:"bad", stagecraft:{ environment:"space", objects:[{id:"x",color:"url(javascript:alert(1))"}] } }), /six-digit hexadecimal/);
});


test("non-Director daily performance scenes receive camera-linked stagecraft depth tracks", () => {
  const project = {
    title: "Daily stagecraft parallax integration",
    width: 720,
    height: 1280,
    fps: 25,
    duration_seconds: 2.2,
    scenes: [{
      id: "scene-procedural-performance",
      start: 0,
      duration: 2.2,
      visual_mode: "cover_performance",
      director_camera: { movement: "dolly_in", shot_size: "medium" },
      camera_motion_start_offset: 0,
      camera_motion_duration: 2.2,
      stagecraft: {
        environment: "concert_stage",
        objects: [
          { id: "music-note", kind: "music_note", x: .2, y: .3, motion: "float" },
          { id: "light", kind: "light_streak", x: .8, y: .7, motion: "travel_left" }
        ]
      }
    }]
  };

  const tracks = compileMotionTracks(project, { fps: 25 });
  const parallax = tracks.filter(track => track.camera_parallax_depth_plane);
  assert.deepEqual(
    parallax.map(track => track.camera_parallax_depth_plane).sort(),
    ["background", "foreground", "midground"]
  );
  for (const plane of ["background", "midground", "foreground"]) {
    const track = parallax.find(item => item.camera_parallax_depth_plane === plane);
    assert.equal(track.target, "scene-procedural-performance-stagecraft-plane-" + plane);
    assert.equal(track.property, "transform");
    assert.equal(track.duration, 2.2);
    assert.equal(track.camera_parallax_source, "scene_camera");
    assert.notDeepEqual(track.values[0], track.values[track.values.length - 1]);
  }
});


test("stagecraft enters the real Motion composition with independent loop tracks", () => {
  const engineDirectory = resolve(dirname(fileURLToPath(import.meta.url)), "..");
  const buildScript = resolve(engineDirectory, "build.mjs");
  const temporary = mkdtempSync(resolve(tmpdir(), "vp-stagecraft-build-"));
  try {
    const projectPath = resolve(temporary, "project.json");
    const outputDirectory = resolve(temporary, "composition");
    const project = {
      title: "Procedural stagecraft integration proof",
      width: 720,
      height: 1280,
      fps: 25,
      duration_seconds: 4,
      scenes: [{
        id: "night-drive",
        start: 0,
        duration: 4,
        visual_mode: "full_body_performance",
        director_camera: { movement: "truck_left", shot_size: "wide", direction: "left" },
        editorial_index: 1,
        editorial_total: 8,
        caption: "The city moves around the performer",
        stagecraft: {
          environment: "city_night",
          music_sync_cues: [{
            time_seconds: 1.5, requested_time_seconds: 1.5,
            event: "Beat accent", reason: "The visual reveal lands on the measured beat.",
            timing_source: "decoded_audio_beat_grid", alignment_error_seconds: 0
          }],
          objects: [
            { id: "foreground-note", kind: "music_note", x: .82, y: .32, size: 28, color: "#e8c98f", motion: "float", depth_plane: "midground" },
            { id: "passing-light", kind: "light_streak", x: .23, y: .81, size: 54, color: "#66d9d5", motion: "travel_right", depth_plane: "foreground" }
          ]
        }
      }],
      characters: [{
        id: "violin-prince",
        canvas: { width: 720, height: 1280 },
        layers: []
      }]
    };
    writeFileSync(projectPath, JSON.stringify(project, null, 2));
    const result = spawnSync(process.execPath, [
      buildScript, "--project", projectPath, "--out-dir", outputDirectory
    ], { cwd: engineDirectory, encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr || result.stdout);

    const report = JSON.parse(readFileSync(resolve(outputDirectory, "motion-report.json"), "utf8"));
    const html = readFileSync(resolve(outputDirectory, "index.html"), "utf8");
    assert.equal(report.status, "passed");
    assert.equal(report.animated_stagecraft_scene_count, 1);
    assert.ok(report.animated_stagecraft_environment_node_count >= 4);
    assert.equal(report.animated_stagecraft_object_count, 2);
    assert.equal(report.music_sync_event_count, 1);
    assert.equal(report.music_sync_events[0].event, "Beat accent");
    assert.ok(report.animated_stagecraft_node_count >= 6);
    assert.equal(report.stagecraft_camera_parallax_track_count, 3);
    assert.equal(report.stagecraft_camera_parallax_scene_count, 1);
    assert.deepEqual(report.stagecraft_camera_parallax_depth_planes,
      ["background", "midground", "foreground"]);
    assert.ok(report.scenes[0].stagecraft_depth_plane_node_counts.background >= 1);
    assert.ok(report.scenes[0].stagecraft_depth_plane_node_counts.midground >= 1);
    assert.ok(report.scenes[0].stagecraft_depth_plane_node_counts.foreground >= 3);
    assert.ok(html.includes("scene-stagecraft--city_night"));
    assert.ok(html.includes(">02 / 08</span>"),
      "zero-based Director editorial index 1 must display as shot 02 of 08");
    assert.ok(html.includes("night-drive-stagecraft-plane-background"));
    assert.ok(html.includes("night-drive-stagecraft-plane-midground"));
    assert.ok(html.includes("night-drive-stagecraft-plane-foreground"));
    assert.ok(html.includes("night-drive-stagecraft-traffic-a"));
    assert.ok(html.includes("night-drive-stagecraft-object-foreground-note"));
    assert.ok(html.includes('"camera_parallax_depth_plane":"foreground"'));
    assert.ok(html.includes('"loop":true'), "composition must preserve looping track metadata");
    assert.ok(html.includes('"music_sync_event":"Beat accent"'), "composition must preserve the timed music cue animation");
    assert.ok(html.includes('id="night-drive-camera-world"'), "the environment must be placed in a camera-controlled scene world");
    assert.ok(html.includes('"target":"night-drive-camera-world"'), "the existing shot-camera move must target the complete scene world");

    // Depth-plane parallax must wrap only the environment SVG. The frozen
    // performer is a sibling in the scene world, not a child of any depth plane.
    const stagecraftRoot = html.indexOf('id="night-drive-stagecraft"');
    const stagecraftRootEnd = html.indexOf("</div>", stagecraftRoot);
    const performerRoot = html.indexOf(
      'class="clip character-rig" id="night-drive-violin-prince"'
    );
    assert.ok(stagecraftRoot >= 0 && stagecraftRootEnd > stagecraftRoot,
      "the environment must render as its own stagecraft container");
    assert.ok(performerRoot > stagecraftRootEnd,
      "the performer rig must be emitted outside the transformed environment-layer container");
    for (const plane of ["background", "midground"]) {
      const planeId = 'id="night-drive-stagecraft-plane-' + plane + '"';
      assert.ok(html.includes(planeId), "missing " + plane + " environment plane");
      assert.ok(html.indexOf(planeId) < stagecraftRootEnd,
        plane + " plane must remain inside the behind-performer environment container");
    }
    const foregroundOverlay = html.indexOf(
      'class="clip scene-stagecraft-foreground" id="night-drive-stagecraft-foreground"'
    );
    const foregroundPlane = html.indexOf('id="night-drive-stagecraft-plane-foreground"');
    assert.ok(foregroundOverlay > performerRoot,
      "the separate foreground layer must be emitted after the presenter rig");
    assert.ok(foregroundPlane > foregroundOverlay,
      "the foreground plane must be inside the post-presenter overlay");
    assert.ok(!html.slice(stagecraftRoot, stagecraftRootEnd).includes("night-drive-stagecraft-plane-foreground"),
      "foreground SVG props must not stay trapped behind the presenter in the environment container");
    assert.ok(html.indexOf("night-drive-violin-prince") < foregroundOverlay,
      "foreground SVG props must follow the presenter, not cover it before it is drawn");

    const lint = spawnSync(resolve(engineDirectory, "node_modules/.bin/hyperframes"), [
      "lint", outputDirectory
    ], { cwd: engineDirectory, encoding: "utf8" });
    assert.equal(lint.status, 0, lint.stderr || lint.stdout || "HyperFrames rejected the procedural stagecraft composition");
  } finally {
    rmSync(temporary, { recursive: true, force: true });
  }
});

test("float and bob motions use valid comma-separated CSS translate arguments", () => {
  const scene = {
    id: "motion-css-test",
    start: 0,
    duration: 4,
    stagecraft: {
      environment: "abstract",
      objects: [
        { id: "float-note", kind: "music_note", x: .35, y: .35, motion: "float", amplitude: 24 },
        { id: "bob-orb", kind: "orb", x: .65, y: .65, motion: "bob", amplitude: 18 }
      ]
    }
  };
  const tracks = buildStagecraftMotion(scene);
  for (const id of stagecraftMotionNodeIds(scene).filter(value => value.includes("-object-"))) {
    const track = tracks.find(item => item.target === id && item.property === "transform");
    assert.ok(track, "missing ambient motion for " + id);
    for (const value of track.values) {
      if (String(value).includes("translate(")) {
        const transform = String(value).slice(String(value).indexOf("translate("), String(value).indexOf(")") + 1);
        assert.ok(transform.includes(","), "two-axis translate must separate coordinates with a comma: " + value);
      }
    }
  }
});


test("every environment has its own moving near-camera depth plane", () => {
  for (const environment of ["city_night", "forest_dusk", "space", "concert_stage", "laboratory", "abstract"]) {
    const scene = { id: "depth-" + environment, start: 0, duration: 8, stagecraft: { environment } };
    const ids = stagecraftMotionNodeIds(scene);
    const nearIds = ids.filter(value => value.includes("-depth-foreground-"));
    const markup = renderStagecraftMarkup(scene);
    const foregroundMarkup = renderStagecraftForegroundMarkup(scene);
    const counts = stagecraftNodeCounts(scene);
    const tracks = buildStagecraftMotion(scene);

    assert.ok(nearIds.length >= 1, environment + " must define a near-camera element");
    assert.equal(counts.foreground_depth, nearIds.length);
    assert.ok(!markup.includes('data-depth-plane="foreground"'),
      environment + " foreground elements must be moved out of the behind-presenter container");
    assert.ok(foregroundMarkup.includes('data-depth-plane="foreground"'),
      environment + " must mark the near plane in its separate overlay");
    assert.ok(foregroundMarkup.includes("stagecraft-node--foreground"),
      environment + " must render a distinct foreground node class above the presenter");
    for (const id of nearIds) {
      const track = tracks.find(item => item.target === id && item.property === "transform");
      assert.ok(track, environment + " is missing independent foreground motion for " + id);
      assert.equal(track.loop, true);
      assert.equal(track.start, 0);
      assert.ok(track.duration <= scene.duration);
    }
  }
});



test("story objects render into explicit background, midground and foreground planes", () => {
  const scene = {
    id: "story-depth-planes", start: 0, duration: 4,
    stagecraft: {
      environment: "concert_stage",
      objects: [
        { id: "far-lights", kind: "spark", x: .2, y: .2, depth_plane: "background" },
        { id: "story-core", kind: "orb", x: .5, y: .5, depth_plane: "midground" },
        { id: "lens-trail", kind: "light_streak", x: .8, y: .8, depth_plane: "foreground" }
      ]
    }
  };
  const html = renderStagecraftMarkup(scene);
  const foregroundHtml = renderStagecraftForegroundMarkup(scene);
  const counts = stagecraftNodeCounts(scene);
  assert.ok(html.includes('id="story-depth-planes-stagecraft-plane-background"'));
  assert.ok(html.includes('id="story-depth-planes-stagecraft-plane-midground"'));
  assert.ok(!html.includes('id="story-depth-planes-stagecraft-plane-foreground"'));
  assert.ok(foregroundHtml.includes('id="story-depth-planes-stagecraft-plane-foreground"'));
  assert.ok(html.includes('data-depth-plane="background"'));
  const backgroundStart = html.indexOf('id="story-depth-planes-stagecraft-plane-background"');
  const midgroundStart = html.indexOf('id="story-depth-planes-stagecraft-plane-midground"');
  const foregroundStart = foregroundHtml.indexOf('id="story-depth-planes-stagecraft-plane-foreground"');
  const backgroundObject = html.indexOf('id="story-depth-planes-stagecraft-object-far-lights"');
  const midgroundObject = html.indexOf('id="story-depth-planes-stagecraft-object-story-core"');
  const foregroundObject = foregroundHtml.indexOf('id="story-depth-planes-stagecraft-object-lens-trail"');
  assert.ok(backgroundObject > backgroundStart && backgroundObject < midgroundStart,
    "background-authored story object must be inside the background plane");
  assert.ok(midgroundObject > midgroundStart,
    "midground-authored story object must be inside the behind-presenter midground plane");
  assert.ok(foregroundObject > foregroundStart,
    "foreground-authored story object must be inside the separate above-presenter foreground plane");
  assert.equal(counts.background_depth, 2);
  assert.ok(counts.midground_depth >= 1, "the concert environment also contributes midground nodes");
  assert.ok(counts.foreground_depth >= 1, "the story foreground object must be counted");
  assert.equal(counts.objects, 3);
  assert.throws(() => renderStagecraftMarkup({
    id: "bad-depth", stagecraft: { environment: "space", objects: [
      { id: "bad", kind: "spark", depth_plane: "foreground-ish" }
    ]}
  }), /depth_plane must be background, midground or foreground/);
});

test("shot camera movement drives graduated background, midground and foreground parallax", () => {
  const camera = { movement: "truck_left", shot_size: "wide" };
  const background = directorDepthPlaneParallaxKeyframes(camera, 0, "background");
  const midground = directorDepthPlaneParallaxKeyframes(camera, 0, "midground");
  const foreground = directorDepthPlaneParallaxKeyframes(camera, 0, "foreground");
  const firstTranslate = values => Number(String(values[0]).match(/translateX\((-?[0-9.]+)px\)/)?.[1]);
  assert.equal(background.length, 2);
  assert.equal(midground.length, 2);
  assert.equal(foreground.length, 2);
  assert.ok(Math.abs(firstTranslate(background)) < Math.abs(firstTranslate(midground)));
  assert.ok(Math.abs(firstTranslate(midground)) < Math.abs(firstTranslate(foreground)));

  const scene = {
    id: "director-parallax-shot",
    start: 2,
    duration: 3,
    visual_mode: "full_body_performance",
    editorial_index: 1,
    director_camera: camera,
    stagecraft: { environment: "forest_dusk", objects: [
      { id: "far-beacon", kind: "spark", depth_plane: "background" },
      { id: "story-pulse", kind: "orb", depth_plane: "midground" },
      { id: "near-leaf", kind: "leaf", depth_plane: "foreground" }
    ]}
  };
  const tracks = compileMotionTracks({ scenes: [scene], characters: [] }, { fps: 25 });
  const planeTracks = ["background", "midground", "foreground"].map(plane =>
    tracks.find(track =>
      track.target === "director-parallax-shot-stagecraft-plane-" + plane &&
      track.property === "transform"
    )
  );
  assert.ok(planeTracks.every(Boolean), "all depth planes must receive camera-linked transform tracks");
  assert.deepEqual(planeTracks.map(track => track.camera_parallax_depth_plane),
    ["background", "midground", "foreground"]);
  assert.ok(planeTracks.every(track => track.camera_parallax_source === "master_director_shot_camera"));
  assert.ok(planeTracks.every(track => track.start === 2 && track.duration === 3));
});

