import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

test("remote import manifest pins each reviewed GLB and visual asset by SHA-256 and size", () => {
  const manifest = JSON.parse(readFileSync(
    new URL("../3d-character-spike/assets/REMOTE-ASSET-IMPORT.json", import.meta.url),
    "utf8"
  ));
  assert.equal(manifest.schema_version, 1);
  assert.equal(manifest.assets.length, 12);
  assert.ok(manifest.assets.every(item =>
    item.url.startsWith("https://d2ol7oe51mr4n9.cloudfront.net/") &&
    Number.isInteger(item.bytes) && item.bytes > 0 &&
    /^[0-9a-f]{64}$/.test(item.sha256)
  ));
  assert.equal(new Set(manifest.assets.map(item => item.path)).size, manifest.assets.length);
  for (const item of manifest.assets) {
    assert.ok(!item.path.startsWith("/") && !item.path.split("/").includes(".."));
  }
});
