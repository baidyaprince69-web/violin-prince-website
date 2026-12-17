import assert from "node:assert/strict";
import test from "node:test";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const animationDirectory = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const buildScript = resolve(animationDirectory, "build.mjs");
const spikeDirectory = resolve(animationDirectory, "3d-character-spike");

function fixtureProject(purpose = "review", performanceSource = "builtin") {
  const creatorTimeline = {
    schema_version: 1,
    source: "creator_uploaded_pcm_autocorrelation",
    event_map_source: "creator_recording_pitch_analysis",
    confidence: 0.94,
    bpm: 80,
    duration_seconds: 24,
    beat_times: Array.from({ length: 32 }, (_, index) => index * 0.75),
    downbeats: Array.from({ length: 8 }, (_, index) => index * 3),
    note_events: Array.from({ length: 24 }, (_, index) => ({
      time: index * 0.75 + 0.1,
      note: 60 + index % 12,
      velocity: 84,
      duration_seconds: 0.42
    }))
  };
  const builtinMidiTimeline = {
    schema_version: 1,
    source: "midi:builtin-sampled-violin-arrangement.mid",
    event_map_source: "builtin_midi_arrangement",
    confidence: 1,
    bpm: 80,
    duration_seconds: 3,
    beat_times: [0, 0.75, 1.5, 2.25],
    downbeats: [0],
    note_events: [
      { time: 0, note: 64, velocity: 60, duration_seconds: 1.5 },
      { time: 1.5, note: 67, velocity: 58, duration_seconds: 0.75 },
      { time: 2.25, note: 69, velocity: 64, duration_seconds: 0.75 }
    ]
  };
  return {
    title: "3D Character Library native composition bridge test",
    width: 720,
    height: 1280,
    fps: 25,
    duration_seconds: performanceSource === "builtin-timeline" ? 3 : 24,
    scenes: [{
      id: "midi-character-scene",
      start: 0,
      duration: performanceSource === "builtin-timeline" ? 3 : 24,
      visual_mode: "full_body_performance",
      background_color: "#080d15",
      three_d_characters: {
        purpose,
        left_role: "educator",
        right_role: "musician",
        ...(purpose === "review" ? {
          performance_demo: true,
          ...(performanceSource === "creator"
            ? { performance_timeline: creatorTimeline }
            : performanceSource === "builtin-timeline"
              ? { performance_timeline: builtinMidiTimeline }
              : { performance_events: "assets/performance-events/builtin-sampled-violin-arrangement.json" })
        } : {})
      }
    }],
    characters: []
  };
}

function runBuild(project, options = {}) {
  const temporary = mkdtempSync(resolve(tmpdir(), "vp-3d-character-bridge-"));
  const projectPath = resolve(temporary, "project.json");
  const outputDirectory = resolve(temporary, "composition");
  writeFileSync(projectPath, JSON.stringify(project, null, 2));
  const args = [buildScript, "--project", projectPath, "--out-dir", outputDirectory];
  if (options.allowReviewCandidates) args.push("--allow-review-candidates");
  const result = spawnSync(process.execPath, args, {
    cwd: animationDirectory,
    encoding: "utf8",
    timeout: 120_000,
    maxBuffer: 8 * 1024 * 1024
  });
  return { temporary, outputDirectory, result };
}

test("production Motion builder mounts two 3D GLB roles as a native scene with all built-in violin MIDI events", { timeout: 120_000 }, () => {
  const built = runBuild(fixtureProject("review"), { allowReviewCandidates: true });
  try {
    assert.equal(built.result.status, 0, built.result.stderr || built.result.stdout);
    const report = JSON.parse(readFileSync(resolve(built.outputDirectory, "motion-report.json"), "utf8"));
    const parentHtml = readFileSync(resolve(built.outputDirectory, "index.html"), "utf8");
    const subComposition = readFileSync(
      resolve(built.outputDirectory, "compositions/midi-character-scene.html"), "utf8"
    );
    const layout = JSON.parse(readFileSync(
      resolve(built.outputDirectory, "3d-scenes/midi-character-scene/layout.json"), "utf8"
    ));

    assert.equal(report.status, "passed");
    assert.equal(report.three_d_character_scene_count, 1);
    assert.equal(report.three_d_character_review_only_scene_count, 1);
    assert.equal(report.three_d_character_actor_count, 2);
    assert.equal(report.three_d_character_performance_note_count, 24);
    assert.equal(report.requires_non_publishable_review_export, true);
    assert.match(parentHtml, /data-composition-src="\.\/compositions\/midi-character-scene\.html"/);
    assert.match(parentHtml, /data-composition-id="vp-3d-midi-character-scene"/);
    assert.match(subComposition, /^<template>/);
    assert.match(subComposition, /data-composition-id="vp-3d-midi-character-scene"/);
    assert.match(subComposition, /data-vp-3d-root="midi-character-scene"/);
    assert.match(subComposition, /dist\/render\.js/);
    assert.doesNotMatch(parentHtml, /<iframe/);
    assert.doesNotMatch(parentHtml, /vp-3d-character-seek/);
    assert.equal(layout.actors.length, 2);
    assert.equal(layout.actors[0].character_id, "ara.adult-educator");
    assert.equal(layout.actors[1].character_id, "ara.studio-violinist");
    assert.equal(layout.actors[1].gesture, "bowing");
    assert.equal(layout.actors[1].performance_timeline.note_events.length, 24);
    assert.equal(layout.actors[1].performance_timeline.bpm, 80);

    for (const [file, expectedBytes] of [
      ["3d-scenes/midi-character-scene/assets/ara-adult-educator.glb", 2919012],
      ["3d-scenes/midi-character-scene/assets/ara-studio-violinist.glb", 1978868],
      ["3d-scenes/midi-character-scene/assets/review-props/violin.glb", 1938668],
      ["3d-scenes/midi-character-scene/assets/review-props/bow.glb", 14452]
    ]) {
      assert.equal(statSync(resolve(built.outputDirectory, file)).size, expectedBytes, file);
    }
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("creator-recording event timeline is staged into the same 3D violin performance adapter", { timeout: 120_000 }, () => {
  const built = runBuild(fixtureProject("review", "creator"), { allowReviewCandidates: true });
  try {
    assert.equal(built.result.status, 0, built.result.stderr || built.result.stdout);
    const eventPath = resolve(
      built.outputDirectory,
      "3d-scenes/midi-character-scene/assets/performance-events/creator-recording.events.json"
    );
    const source = JSON.parse(readFileSync(eventPath, "utf8"));
    const layout = JSON.parse(readFileSync(
      resolve(built.outputDirectory, "3d-scenes/midi-character-scene/layout.json"), "utf8"
    ));
    const performance = layout.actors[1].performance_timeline;
    assert.equal(source.event_map_source, "creator_recording_pitch_analysis");
    assert.equal(source.source, "creator_uploaded_pcm_autocorrelation");
    assert.equal(source.note_events.length, 24);
    assert.equal(performance.event_map_source, "creator_recording_pitch_analysis");
    assert.equal(performance.source, "creator_uploaded_pcm_autocorrelation");
    assert.equal(performance.note_events.length, 24);
    assert.equal(performance.bpm, 80);
    assert.equal(performance.beat_times.length, 32);
    assert.equal(performance.downbeats.length, 8);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("shot-local built-in MIDI timeline is staged through the same 3D violin performance adapter", { timeout: 120_000 }, () => {
  const built = runBuild(fixtureProject("review", "builtin-timeline"), { allowReviewCandidates: true });
  try {
    assert.equal(built.result.status, 0, built.result.stderr || built.result.stdout);
    const eventPath = resolve(
      built.outputDirectory,
      "3d-scenes/midi-character-scene/assets/performance-events/builtin-midi-arrangement.events.json"
    );
    const source = JSON.parse(readFileSync(eventPath, "utf8"));
    const layout = JSON.parse(readFileSync(
      resolve(built.outputDirectory, "3d-scenes/midi-character-scene/layout.json"), "utf8"
    ));
    const performance = layout.actors[1].performance_timeline;
    assert.equal(source.event_map_source, "builtin_midi_arrangement");
    assert.equal(source.source, "midi:builtin-sampled-violin-arrangement.mid");
    assert.equal(source.note_events.length, 3);
    assert.equal(performance.event_map_source, "builtin_midi_arrangement");
    assert.equal(performance.duration_seconds, 3);
    assert.equal(performance.note_events.length, 3);
    assert.equal(performance.beat_times.length, 4);
    assert.equal(performance.bpm, 80);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("built-in MIDI timeline rejects an unregistered source label", { timeout: 120_000 }, () => {
  const project = fixtureProject("review", "builtin-timeline");
  project.scenes[0].three_d_characters.performance_timeline.source = "midi:unregistered.mid";
  const built = runBuild(project, { allowReviewCandidates: true });
  try {
    assert.notEqual(built.result.status, 0);
    assert.match(built.result.stderr + built.result.stdout, /registered Violin Prince arrangement/);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("creator-recording event data with low confidence is rejected before GLB rendering", { timeout: 120_000 }, () => {
  const project = fixtureProject("review", "creator");
  project.scenes[0].three_d_characters.performance_timeline.confidence = 0.12;
  const built = runBuild(project, { allowReviewCandidates: true });
  try {
    assert.notEqual(built.result.status, 0);
    assert.match(
      built.result.stderr + built.result.stdout,
      /reliable beat and note timing|confidence/
    );
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("review-only 3D candidates fail closed without the explicit non-publishable preview flag", { timeout: 120_000 }, () => {
  const built = runBuild(fixtureProject("review"));
  try {
    assert.notEqual(built.result.status, 0);
    assert.match(built.result.stderr + built.result.stdout, /--allow-review-candidates/);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("production selection cannot silently promote the current review-only Ara candidates", { timeout: 120_000 }, () => {
  const built = runBuild(fixtureProject("production"));
  try {
    assert.notEqual(built.result.status, 0);
    assert.match(built.result.stderr + built.result.stdout, /production.*character|no_production_approved_character/i);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});

test("ordinary production scenes keep the existing 2D and Stagecraft route unchanged", { timeout: 120_000 }, () => {
  const project = {
    title: "Existing 2D path stays unchanged",
    width: 720,
    height: 1280,
    fps: 25,
    duration_seconds: 4,
    scenes: [{ id: "existing-2d-scene", start: 0, duration: 4, background_color: "#101b2b" }],
    characters: []
  };
  const built = runBuild(project);
  try {
    assert.equal(built.result.status, 0, built.result.stderr || built.result.stdout);
    const report = JSON.parse(readFileSync(resolve(built.outputDirectory, "motion-report.json"), "utf8"));
    const html = readFileSync(resolve(built.outputDirectory, "index.html"), "utf8");
    assert.equal(report.three_d_character_scene_count, 0);
    assert.equal(report.requires_non_publishable_review_export, false);
    assert.doesNotMatch(html, /data-composition-src="\.\/compositions\//);
    assert.equal(existsSync(resolve(built.outputDirectory, "compositions")), false);
  } finally {
    rmSync(built.temporary, { recursive: true, force: true });
  }
});
