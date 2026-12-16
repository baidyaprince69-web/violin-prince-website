import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, mkdir, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { getEffect, renderVectorEffect } from "@pixerate/flair/catalog";
import { svgDuration, svgFrameMarkup } from "@pixerate/flair/vector";

test("Flair Equalizer produces deterministic, time-varying SVG frames", async () => {
  const effect = getEffect("equalizer");
  assert.ok(effect, "The Flair catalogue must contain the equalizer effect");
  assert.equal(effect.kind, "vector");

  const motion = renderVectorEffect(effect, { accent: "#C58A4A" });
  const durationMs = svgDuration(motion);
  assert.equal(durationMs, 750);

  const sampleTimes = [0, 125, 250, 375, 500, 625, 749];
  const frames = new Map();

  for (const timeMs of sampleTimes) {
    const markup = svgFrameMarkup(motion, { at: timeMs });
    assert.ok(markup?.startsWith("<svg"), `Expected SVG at ${timeMs} ms`);
    assert.match(markup, /#C58A4A/i, "The custom accent should be applied");
    assert.doesNotMatch(markup, /<script|onerror=|onclick=/i);
    frames.set(timeMs, markup);
  }

  assert.equal(frames.get(125), svgFrameMarkup(motion, { at: 125 }));
  assert.notEqual(frames.get(0), frames.get(125), "The visual must change over time");
  assert.notEqual(frames.get(125), frames.get(375), "Later timestamps must produce different frames");

  const outputDir = await mkdtemp(path.join(os.tmpdir(), "violin-prince-flair-"));
  await mkdir(outputDir, { recursive: true });
  const entries = [];

  for (const [timeMs, markup] of frames) {
    const filename = `equalizer-${String(timeMs).padStart(4, "0")}ms.svg`;
    await writeFile(path.join(outputDir, filename), markup, "utf8");
    entries.push({
      filename,
      time_ms: timeMs,
      bytes: Buffer.byteLength(markup),
      sha256: createHash("sha256").update(markup).digest("hex"),
    });
  }

  assert.equal(entries.length, sampleTimes.length);
  assert.ok(entries.every(entry => entry.bytes > 0 && entry.sha256.length === 64));
  console.log(JSON.stringify({
    effect: effect.id,
    duration_ms: durationMs,
    sampled_frames: entries,
    preview_dir: outputDir,
  }, null, 2));
});
