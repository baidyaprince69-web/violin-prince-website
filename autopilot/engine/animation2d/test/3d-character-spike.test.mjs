import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { sampleSupportingPose } from "../3d-character-spike/rig-pose.mjs";

const root = new URL("../3d-character-spike/", import.meta.url);
const assetPath = fileURLToPath(new URL("assets/quaternius-superhero-male.glb", root));
const licensePath = fileURLToPath(new URL("assets/QUATERNIUS-LICENSE.txt", root));
const sourcePath = fileURLToPath(new URL("SOURCE.md", root));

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
