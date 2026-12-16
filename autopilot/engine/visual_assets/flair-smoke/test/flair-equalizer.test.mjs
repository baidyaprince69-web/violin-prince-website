import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { getEffect, renderVectorEffect } from "@pixerate/flair/catalog";
import { exportEffect } from "@pixerate/flair/node";
import {
  svgAnimatedMarkup,
  svgFrameMarkup,
  svgMotionIssues,
} from "@pixerate/flair/vector";

const ACCENT = "#D6A85E";
const equalizer = getEffect("equalizer");

assert.ok(equalizer, "Flair must include its music Equalizer vector effect");
assert.equal(equalizer.kind, "vector", "Equalizer must be a vector effect");

const motion = renderVectorEffect(equalizer, { accent: ACCENT });

test("the music equalizer is a valid animated SVG asset", () => {
  assert.deepEqual(svgMotionIssues(motion), []);
  assert.match(motion.svg, /<svg\b/);
  assert.match(motion.svg, /<g\s+id="bar0"/);
  assert.equal(motion.animate?.length, 15);
});

test("timestamped SVG frames are deterministic and respond to time", () => {
  const at0 = svgFrameMarkup(motion, { at: 0 });
  const at250 = svgFrameMarkup(motion, { at: 250 });
  const at250Again = svgFrameMarkup(motion, { at: 250 });

  assert.ok(at0, "Flair should produce the first frame");
  assert.ok(at250, "Flair should produce the 250 ms frame");
  assert.equal(at250, at250Again, "the same timestamp must produce byte-identical markup");
  assert.notEqual(at0, at250, "the equalizer should visibly change between 0 and 250 ms");
  assert.match(at250, new RegExp(ACCENT, "i"), "the accent colour may be normalised to lowercase");
  assert.doesNotMatch(at250, /<script\b|\son\w+=/i, "the rendered SVG must contain no script or inline event handler");
});

test("Flair can export the catalog effect as a standalone animated SVG", async () => {
  const directory = mkdtempSync(join(tmpdir(), "violin-prince-flair-"));
  const outputPath = join(directory, "equalizer.svg");

  try {
    const animated = svgAnimatedMarkup(motion, {
      duration: 1500,
      fps: 25,
      loop: false,
      idSuffix: "vp-flair-smoke",
    });
    assert.ok(animated, "Flair should build a self-contained animated SVG");
    assert.match(animated, /<animate/);

    await exportEffect(equalizer, {
      outputPath,
      duration: 1.5,
      fps: 25,
      width: 720,
      height: 720,
      values: { accent: ACCENT },
    });

    assert.ok(existsSync(outputPath), "Flair should write the requested SVG");
    const exported = readFileSync(outputPath, "utf8");
    assert.match(exported, /<svg\b/);
    assert.match(exported, /<animate/);
    assert.doesNotMatch(exported, /<script\b/i);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
