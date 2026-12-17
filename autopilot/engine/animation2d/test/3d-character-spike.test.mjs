import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import test from "node:test";
import * as THREE from "three";
import { createDeterministicAnimationPlayer } from "../3d-character-spike/src/animation-clip-player.mjs";
import { sampleSupportingPose } from "../3d-character-spike/rig-pose.mjs";
import { validateCharacterLibraryManifest } from "../3d-character-spike/src/character-library.mjs";

const root = new URL("../3d-character-spike/", import.meta.url);
const assetPath = fileURLToPath(new URL("assets/quaternius-superhero-male.glb", root));
const licensePath = fileURLToPath(new URL("assets/QUATERNIUS-LICENSE.txt", root));
const sourcePath = fileURLToPath(new URL("SOURCE.md", root));
const manifestPath = fileURLToPath(new URL("character-library.json", root));
const layoutPath = fileURLToPath(new URL("layout.json", root));

function parseGlb(bytes) {
  assert.equal(bytes.toString("ascii", 0, 4), "glTF", "GLB magic");
  assert.equal(bytes.readUInt32LE(4), 2, "GLB version");
  assert.equal(bytes.readUInt32LE(8), bytes.length, "GLB declared byte length");
  const jsonLength = bytes.readUInt32LE(12);
  assert.equal(bytes.readUInt32LE(16), 0x4e4f534a, "first GLB chunk must be JSON");
  return JSON.parse(bytes.toString("utf8", 20, 20 + jsonLength));
}

function countTriangles(gltf) {
  return gltf.meshes.reduce((total, mesh) => total + mesh.primitives.reduce((meshTotal, primitive) => {
    assert.equal(primitive.mode ?? 4, 4, "the current adapter expects triangle primitives");
    const accessor = primitive.indices === undefined
      ? gltf.accessors[primitive.attributes.POSITION]
      : gltf.accessors[primitive.indices];
    assert.ok(accessor && Number.isSafeInteger(accessor.count), "triangle geometry needs a valid accessor");
    return meshTotal + Math.floor(accessor.count / 3);
  }, 0), 0);
}

test("3D Character Library manifest is explicit, locally pinned and fail-closed", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const library = validateCharacterLibraryManifest(manifest);
  assert.equal(library.charactersById.size, 1);
  assert.equal(library.rigProfilesById.size, 1);

  const fixtureId = manifest.preview_fixture_ids[0];
  const fixture = library.charactersById.get(fixtureId);
  assert.equal(fixture.status, "technical_fixture");
  assert.equal(fixture.role, "fixture");
  assert.equal(fixture.production_selectable, false);
  assert.equal(fixture.license.id, "CC0-1.0");
  assert.equal(fixture.source.git_blob_sha1, "b3fd79533fdb9fcedd077744f7e120920eb6cc97");

  const embeddedOnly = structuredClone(manifest);
  embeddedOnly.rig_profiles["opaque-embedded-clips-v1"] = {
    pose_adapter: "embedded_clips_only_v1",
    required_bones: [],
    pose_bone_map: {}
  };
  const syntheticCandidate = structuredClone(fixture);
  syntheticCandidate.id = "test.opaque-rig-candidate";
  syntheticCandidate.label = "Synthetic opaque-rig candidate (validator test only)";
  syntheticCandidate.role = "generic_supporting";
  syntheticCandidate.status = "candidate";
  syntheticCandidate.file = "assets/test-opaque-rig-candidate.glb";
  syntheticCandidate.rig_profile_id = "opaque-embedded-clips-v1";
  syntheticCandidate.tags = ["synthetic-test", "embedded-clips-only"];
  syntheticCandidate.animation_clips = {
    listening: { name: "Idle", loop: true },
    explaining: { name: "Walk", loop: true }
  };
  syntheticCandidate.source = {
    creator: "Synthetic validator fixture",
    url: "https://example.invalid/test-only",
    git_blob_sha1: "0".repeat(40),
    sha256: "0".repeat(64)
  };
  embeddedOnly.characters.push(syntheticCandidate);
  assert.equal(
    validateCharacterLibraryManifest(embeddedOnly).charactersById.get(syntheticCandidate.id)
      .rig_profile_id,
    "opaque-embedded-clips-v1"
  );

  const missingGestureClip = structuredClone(embeddedOnly);
  delete missingGestureClip.characters[1].animation_clips.explaining;
  assert.throws(
    () => validateCharacterLibraryManifest(missingGestureClip),
    /must map both listening and explaining/
  );

  const fakeBoneMap = structuredClone(embeddedOnly);
  fakeBoneMap.rig_profiles["opaque-embedded-clips-v1"].pose_bone_map = { Head: "mystery-1" };
  fakeBoneMap.rig_profiles["opaque-embedded-clips-v1"].required_bones = ["mystery-1"];
  assert.throws(
    () => validateCharacterLibraryManifest(fakeBoneMap),
    /must not claim procedural bone mappings/
  );

  const animatedCandidate = structuredClone(manifest);
  animatedCandidate.characters[0].animation_clips = {
    listening: { name: "idle", loop: true },
    explaining: { name: "wave", loop: false }
  };
  assert.equal(validateCharacterLibraryManifest(animatedCandidate).charactersById.size, 1);

  const invalidAnimation = structuredClone(manifest);
  invalidAnimation.characters[0].animation_clips = { dancing: "dance" };
  assert.throws(() => validateCharacterLibraryManifest(invalidAnimation), /may map listening and\/or explaining/);

  const invalidClipName = structuredClone(manifest);
  invalidClipName.characters[0].animation_clips = { listening: { name: "", loop: true } };
  assert.throws(() => validateCharacterLibraryManifest(invalidClipName), /invalid embedded animation/);

  const duplicate = structuredClone(manifest);
  duplicate.characters.push(structuredClone(duplicate.characters[0]));
  assert.throws(() => validateCharacterLibraryManifest(duplicate), /duplicate character id/);

  const traversal = structuredClone(manifest);
  traversal.characters[0].file = "assets/../../outside.glb";
  assert.throws(() => validateCharacterLibraryManifest(traversal), /approved local GLB path/);

  const presenter = structuredClone(manifest);
  presenter.characters[0].role = "presenter";
  assert.throws(() => validateCharacterLibraryManifest(presenter), /presenter rig is separate/);

  const premature = structuredClone(manifest);
  premature.characters[0].production_selectable = true;
  assert.throws(() => validateCharacterLibraryManifest(premature), /technical fixtures cannot be assigned/);

  const missingProvenance = structuredClone(manifest);
  missingProvenance.characters[0].source.git_blob_sha1 = "";
  assert.throws(() => validateCharacterLibraryManifest(missingProvenance), /incomplete source provenance/);

  assert.equal(library.performanceBudget.max_meshes_per_character, 12);
  assert.equal(library.performanceBudget.max_skins_per_character, 12);

  const excessiveMeshes = structuredClone(manifest);
  excessiveMeshes.characters[0].metrics.meshes = manifest.performance_budget.max_meshes_per_character + 1;
  assert.throws(() => validateCharacterLibraryManifest(excessiveMeshes), /exceeds the approved file, mesh or rig budget/);

  const excessiveSkins = structuredClone(manifest);
  excessiveSkins.characters[0].metrics.skins = manifest.performance_budget.max_skins_per_character + 1;
  assert.throws(() => validateCharacterLibraryManifest(excessiveSkins), /exceeds the approved file, mesh or rig budget/);
});

test("Quaternius rig fixture meets the manifest's GLB, rig and performance budgets", () => {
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

  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const library = validateCharacterLibraryManifest(manifest);
  const fixture = library.charactersById.get(manifest.preview_fixture_ids[0]);
  const budget = library.performanceBudget;
  assert.equal(fixture.metrics.bytes, bytes.length);
  assert.equal(fixture.metrics.meshes, gltf.meshes.length);
  assert.equal(fixture.metrics.materials, gltf.materials.length);
  assert.equal(fixture.metrics.skins, gltf.skins.length);
  assert.equal(fixture.metrics.joints, gltf.skins[0].joints.length);
  assert.equal(fixture.metrics.triangles, countTriangles(gltf));
  assert.equal(createHash("sha256").update(bytes).digest("hex"), fixture.source.sha256);
  assert.ok(countTriangles(gltf) <= budget.max_triangles_per_character,
    "fixture must stay inside the per-character triangle budget");
  assert.ok(countTriangles(gltf) > 0);

  const nodeNames = new Set(gltf.nodes.map(node => node.name).filter(Boolean));
  const profile = library.rigProfilesById.get(fixture.rig_profile_id);
  for (const name of profile.required_bones) {
    assert.ok(nodeNames.has(name), "missing rig bone: " + name);
  }

  const license = readFileSync(licensePath, "utf8");
  const source = readFileSync(sourcePath, "utf8");
  assert.match(license, /CC0 1\.0 Universal/);
  assert.match(source, /b3fd79533fdb9fcedd077744f7e120920eb6cc97/);
  assert.match(source, /production Character Library/i);
});

test("3D preview consumes manifest-backed full-body placements from the presenter-safe smart placer", () => {
  // Generate the fixture from the actual Python placer in every workflow.
  // This keeps the Autopilot and presenter-review test paths self-contained.
  const layoutScript = fileURLToPath(new URL("../3d-character-spike/prepare_layout.py", import.meta.url));
  const animationRoot = fileURLToPath(new URL("..", import.meta.url));
  execFileSync(process.env.PYTHON || "python", [layoutScript], {
    cwd: animationRoot,
    stdio: "pipe"
  });
  const layout = JSON.parse(readFileSync(layoutPath, "utf8"));
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const library = validateCharacterLibraryManifest(manifest);
  assert.equal(layout.schema_version, 1);
  assert.deepEqual(layout.canvas, { width: 720, height: 1280 });
  assert.equal(layout.presenter_reserved, true);
  assert.equal(layout.diagnostics?.collision_free, true);
  assert.equal(layout.actors?.length, 2);

  const boxes = [];
  for (const actor of layout.actors) {
    assert.ok(library.charactersById.has(actor.character_id),
      "every actor must resolve to a registered Character Library entry");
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

test("embedded GLB clips are evaluated at exact absolute times, including backward seeks", () => {
  const root = new THREE.Object3D();
  const track = new THREE.NumberKeyframeTrack(
    ".position[x]",
    [0, 1, 2],
    [0, 2, 0]
  );
  const clip = new THREE.AnimationClip("idle", 2, [track]);
  const player = createDeterministicAnimationPlayer(root, [clip], {
    name: "idle",
    loop: true
  });

  player.seek(0.75);
  assert.ok(Math.abs(root.position.x - 1.5) < 1e-6);

  player.seek(0.25);
  assert.ok(Math.abs(root.position.x - 0.5) < 1e-6);

  player.seek(0.75);
  assert.ok(Math.abs(root.position.x - 1.5) < 1e-6);

  player.seek(2.25);
  assert.ok(Math.abs(root.position.x - 0.5) < 1e-6);

  player.seek(0.75, 0.25);
  assert.ok(Math.abs(root.position.x - 2) < 1e-6);

  assert.throws(() => player.seek(-0.1), /finite non-negative time and phase/);
  assert.throws(() => player.seek(Number.NaN), /finite non-negative time and phase/);
  assert.throws(() => createDeterministicAnimationPlayer(root, [clip], "walk"), /missing GLB animation clip/);
});

test("embedded clip-only profiles do not require fabricated procedural bone names", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  manifest.rig_profiles["opaque-embedded-clips-v1"] = {
    pose_adapter: "embedded_clips_only_v1",
    required_bones: [],
    pose_bone_map: {}
  };
  const accepted = validateCharacterLibraryManifest(manifest);
  assert.equal(accepted.rigProfilesById.get("opaque-embedded-clips-v1").required_bones.length, 0);
});
