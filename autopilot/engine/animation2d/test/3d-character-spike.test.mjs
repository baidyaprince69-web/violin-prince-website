import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import test from "node:test";
import { sampleSupportingPose } from "../3d-character-spike/rig-pose.mjs";

const root = new URL("../3d-character-spike/", import.meta.url);
const assetPath = fileURLToPath(new URL("assets/quaternius-superhero-male.glb", root));
const licensePath = fileURLToPath(new URL("assets/QUATERNIUS-LICENSE.txt", root));
const sourcePath = fileURLToPath(new URL("SOURCE.md", root));
const layoutPath = fileURLToPath(new URL("layout.json", root));

function parseGlb(bytes) {
  assert.equal(bytes.toString("ascii", 0, 4), "glTF", "GLB magic");
  assert.equal(bytes.readUInt32LE(4), 2, "GLB version");
  assert.equal(bytes.readUInt32LE(8), bytes.length, "GLB declared byte length");
  const jsonLength = bytes.readUInt32LE(12);
  assert.equal(bytes.readUInt32LE(16), 0x4e4f534a, "first GLB chunk must be JSON");
  return JSON.parse(bytes.toString("utf8", 20, 20 + jsonLength));
}

test("Quaternius rig fixture is byte-pinned and has a closed CC0 asset record", () => {
  const bytes = readFileSync(assetPath);
  const gitBlobSha = createHash("sha1")
    .update(Buffer.from("blob " + bytes.length + "\0"))
    .update(bytes)
    .digest("hex");
  assert.equal(bytes.length, 741320);
  assert.equal(gitBlobSha, "b3fd79533fdb9fcedd077744f7e120920eb6cc97");

  const gltf = parseGlb(bytes);
  assert.equal(gltf.asset?.version, "2.0");
  assert.equal(gltf.meshes?.length, 3);
  assert.equal(gltf.materials?.length, 1);
  assert.equal(gltf.skins?.length, 1);
  assert.equal(gltf.skins[0].joints.length, 65);
  assert.equal(gltf.nodes?.length, 69);
  assert.deepEqual(gltf.animations || [], []);
  assert.ok(!gltf.buffers?.some(buffer => buffer.uri), "GLB must not require external buffers");
  assert.ok(!gltf.images?.some(image => image.uri), "GLB must not require external images");

  const nodeNames = new Set(gltf.nodes.map(node => node.name).filter(Boolean));
  for (const name of [
    "spine_02", "Head", "upperarm_l", "lowerarm_l", "upperarm_r", "lowerarm_r"
  ]) assert.ok(nodeNames.has(name), "missing rig bone: " + name);

  const license = readFileSync(licensePath, "utf8");
  const source = readFileSync(sourcePath, "utf8");
  assert.match(license, /CC0 1\.0 Universal/);
  assert.match(source, /b3fd79533fdb9fcedd077744f7e120920eb6cc97/);
  assert.match(source, /production Character Library/i);
});

test("3D preview consumes two full-body placements from the presenter-safe smart placer", () => {
  // Generate the fixture from the actual Python placer in every workflow.
  // This keeps the Autopilot and presenter-review test paths self-contained.
  const layoutScript = fileURLToPath(new URL("../3d-character-spike/prepare_layout.py", import.meta.url));
  const animationRoot = fileURLToPath(new URL("..", import.meta.url));
  execFileSync(process.env.PYTHON || "python", [layoutScript], {
    cwd: animationRoot,
    stdio: "pipe"
  });
  const layout = JSON.parse(readFileSync(layoutPath, "utf8"));
  assert.equal(layout.schema_version, 1);
  assert.deepEqual(layout.canvas, { width: 720, height: 1280 });
  assert.equal(layout.presenter_reserved, true);
  assert.equal(layout.diagnostics?.collision_free, true);
  assert.equal(layout.actors?.length, 2);
  assert.deepEqual(
    layout.actors.map(actor => actor.id),
    ["character3d.listener", "character3d.explainer"]
  );

  const boxes = [];
  for (const actor of layout.actors) {
    assert.ok(actor.x >= 0 && actor.x <= 1);
    assert.ok(actor.y >= 0 && actor.y <= 1);
    assert.ok(actor.width_fraction > 0 && actor.height_fraction > 0);
    const left = actor.x - actor.width_fraction / 2;
    const right = actor.x + actor.width_fraction / 2;
    const top = actor.y - actor.height_fraction / 2;
    const bottom = actor.y + actor.height_fraction / 2;
    assert.ok(left >= 0.015 && right <= 0.985, "actor must fit horizontally");
    assert.ok(top >= 0.02 && bottom <= 0.98, "actor must fit vertically");
    assert.ok(
      right <= 0.235 || left >= 0.765,
      "3D supporting character must remain outside the reserved presenter silhouette"
    );
    boxes.push({ left, right, top, bottom });
  }

  const [first, second] = boxes;
  const horizontalOverlap = first.left < second.right && second.left < first.right;
  const verticalOverlap = first.top < second.bottom && second.top < first.bottom;
  assert.equal(horizontalOverlap && verticalOverlap, false, "3D actor bounds must not overlap");
});

test("authored supporting poses are stable across repeated and out-of-order sampling", () => {
  const expected = sampleSupportingPose(1.2, 0.25, "listening");
  sampleSupportingPose(0.1, 0.25);
  sampleSupportingPose(2.8, 0.25);
  assert.deepEqual(sampleSupportingPose(1.2, 0.25), expected);

  const otherActor = sampleSupportingPose(1.2, 1.05, "explaining");
  assert.notDeepEqual(otherActor, expected);

  // The explaining character raises the inward-facing arm; the outer arm
  // remains lowered to avoid clipping at the side of a portrait frame.
  assert.ok(otherActor.upperarm_l[2] < -0.8);
  assert.ok(otherActor.upperarm_r[2] > 0.3);
  assert.ok(otherActor.lowerarm_r[2] > 0.3);

  assert.notDeepEqual(sampleSupportingPose(1.2, 0.25, "explaining"), expected);

  for (const pose of [expected, otherActor, sampleSupportingPose(0, 0, "listening"), sampleSupportingPose(3.9, 0, "explaining")]) {
    for (const angles of Object.values(pose)) {
      assert.equal(angles.length, 3);
      for (const angle of angles) {
        assert.ok(Number.isFinite(angle));
        assert.ok(Math.abs(angle) <= 1.1, "fixture gesture must remain within the authored safe pose range");
      }
    }
  }
});

test("pose sampler rejects invalid or negative seek values", () => {
  assert.throws(() => sampleSupportingPose(-0.1), /finite non-negative time/);
  assert.throws(() => sampleSupportingPose(Number.NaN), /finite non-negative time/);
  assert.throws(() => sampleSupportingPose(1, Number.POSITIVE_INFINITY), /finite phase/);
  assert.throws(() => sampleSupportingPose(1, 0, "unknown"), /gesture must be listening or explaining/);
});
