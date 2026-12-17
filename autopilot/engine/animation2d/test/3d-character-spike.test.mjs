import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import test from "node:test";
import * as THREE from "three";
import { createDeterministicAnimationPlayer } from "../3d-character-spike/src/animation-clip-player.mjs";
import { sampleSupportingPose } from "../3d-character-spike/rig-pose.mjs";
import { sampleViolinBowingPose } from "../3d-character-spike/violin-bow-pose.mjs";
import {
  findLargestSkinnedMesh,
  inspectMixamoBoneCompatibility,
  polyforkRequiredMixamoBones,
  retargetMixamoViolinClip
} from "../3d-character-spike/src/mixamo-violin-retarget.mjs";
import { validateCharacterLibraryManifest } from "../3d-character-spike/src/character-library.mjs";

const root = new URL("../3d-character-spike/", import.meta.url);
const assetPath = fileURLToPath(new URL("assets/quaternius-superhero-male.glb", root));
const licensePath = fileURLToPath(new URL("assets/QUATERNIUS-LICENSE.txt", root));
const sourcePath = fileURLToPath(new URL("SOURCE.md", root));
const manifestPath = fileURLToPath(new URL("character-library.json", root));
const propRigAssessmentPath = fileURLToPath(new URL("PROP-RIG-ASSESSMENT.json", root));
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
  assert.equal(library.charactersById.size, manifest.characters.length);
  assert.equal(library.rigProfilesById.size, 4);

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
  syntheticCandidate.hand_review = {
    status: "pending",
    reference: "HAND-QUALITY-REVIEW.md#synthetic-test"
  };
  syntheticCandidate.source = {
    creator: "Synthetic validator fixture",
    url: "https://example.invalid/test-only",
    git_blob_sha1: "0".repeat(40),
    sha256: "0".repeat(64)
  };
  embeddedOnly.characters.push(syntheticCandidate);
  embeddedOnly.review_candidate_ids.push(syntheticCandidate.id);
  const syntheticCandidateIndex = embeddedOnly.characters.findIndex(
    character => character.id === syntheticCandidate.id
  );
  assert.equal(
    validateCharacterLibraryManifest(embeddedOnly).charactersById.get(syntheticCandidate.id)
      .rig_profile_id,
    "opaque-embedded-clips-v1"
  );

  const missingGestureClip = structuredClone(embeddedOnly);
  delete missingGestureClip.characters[syntheticCandidateIndex].animation_clips.explaining;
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


  const unlistedCandidate = structuredClone(manifest);
  unlistedCandidate.review_candidate_ids.pop();
  assert.throws(
    () => validateCharacterLibraryManifest(unlistedCandidate),
    /every candidate character must be explicitly listed/
  );

  const duplicateCandidateList = structuredClone(manifest);
  duplicateCandidateList.review_candidate_ids.push(duplicateCandidateList.review_candidate_ids[0]);
  assert.throws(
    () => validateCharacterLibraryManifest(duplicateCandidateList),
    /review_candidate_ids must not contain duplicate/
  );

  const animatedCandidate = structuredClone(manifest);
  animatedCandidate.characters[0].animation_clips = {
    listening: { name: "idle", loop: true },
    explaining: { name: "wave", loop: false }
  };
  assert.equal(validateCharacterLibraryManifest(animatedCandidate).charactersById.size, manifest.characters.length);

  const invalidAnimation = structuredClone(manifest);
  invalidAnimation.characters[0].animation_clips = { dancing: "dance" };
  assert.throws(() => validateCharacterLibraryManifest(invalidAnimation), /may map listening, explaining or bowing only/);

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

test("production promotion uses the existing complete-scene visual review only", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const promoted = structuredClone(manifest);
  const candidate = promoted.characters.find(character => character.id === "ara.adult-educator");
  assert.ok(candidate, "test requires the Ara educator review candidate");
  candidate.status = "reviewed";
  candidate.production_selectable = true;
  candidate.visual_review = { approved: true, reference: "review/scene-composite.png" };
  delete candidate.hand_review;
  promoted.review_candidate_ids = promoted.review_candidate_ids.filter(id => id !== candidate.id);

  const library = validateCharacterLibraryManifest(promoted);
  assert.equal(library.charactersById.get(candidate.id).production_selectable, true);

  const missingSceneReview = structuredClone(promoted);
  missingSceneReview.characters.find(character => character.id === candidate.id).visual_review = {
    approved: false, reference: "review/scene-composite.png"
  };
  assert.throws(
    () => validateCharacterLibraryManifest(missingSceneReview),
    /approved complete-scene visual-review evidence/
  );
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


test("Mint/EvonX role-specific GLBs remain pinned historical comparisons and are not active candidates", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const library = validateCharacterLibraryManifest(manifest);
  const expected = [
    {
      id: "mint.scientist.lab-coat",
      file: "assets/mint-scientist.glb",
      bytes: 2116620,
      triangles: 19470,
      sha1: "46e8423b6c904917c2d1649bdae865ff7c78dbf8",
      sha256: "b7d044664794ebade9b2fc0a825c20f4219b3a64a88685778b0e6255df7d1d33",
      sourceUrl: "https://mint.gg/free-3d-models/scientist-in-lab-coat"
    },
    {
      id: "mint.educator.school-teacher",
      file: "assets/mint-educator.glb",
      bytes: 2008912,
      triangles: 19684,
      sha1: "58a5ae07c1ff157d727e631d3fac668b14318d44",
      sha256: "40a37512d45592a369055cc3d217a49d766197e4ef9d2aab91cab28efc968cd8",
      sourceUrl: "https://mint.gg/free-3d-models/school-teacher-character"
    },
    {
      id: "mint.musician.violinist",
      file: "assets/mint-musician.glb",
      bytes: 1725740,
      triangles: 18950,
      sha1: "e6486851aaa23e2963e24e5a5c4a361c2770d393",
      sha256: "e7a5808ea6bc82decb7ddaddf22acac9ca8d85f4a2db98179ef58b1182e6e677",
      sourceUrl: "https://mint.gg/free-3d-models/violinist-character"
    }
  ];
  assert.deepEqual(manifest.review_candidate_ids, ["ara.adult-educator", "ara.studio-violinist"]);
  assert.equal(library.charactersById.size, 6);
  assert.equal(library.rigProfilesById.get("mint-evonx-humanoid-24-v1").pose_adapter,
    "embedded_clips_only_v1");
  assert.equal(library.rigProfilesById.get("mint-evonx-violin-bow-v1").pose_adapter,
    "violin_bow_v1");

  for (const item of expected) {
    const character = library.charactersById.get(item.id);
    assert.ok(character, "candidate must resolve by its stable library id");
    assert.equal(character.status, "retired");
    assert.equal(character.previewable, true);
    assert.equal(character.production_selectable, false);
    assert.equal(character.source.url, item.sourceUrl);
    assert.equal(character.source.git_blob_sha1, item.sha1);
    assert.equal(character.source.sha256, item.sha256);
    assert.equal(character.license.evidence_file, "assets/MINT-EVONX-LICENSE.txt");

    const bytes = readFileSync(fileURLToPath(new URL(item.file, root)));
    assert.equal(bytes.length, item.bytes);
    const gitBlobSha = createHash("sha1")
      .update(Buffer.from("blob " + bytes.length + "\0"))
      .update(bytes)
      .digest("hex");
    assert.equal(gitBlobSha, item.sha1);
    assert.equal(createHash("sha256").update(bytes).digest("hex"), item.sha256);

    const gltf = parseGlb(bytes);
    assert.equal(gltf.asset?.version, "2.0");
    assert.equal(gltf.meshes?.length, 1);
    assert.equal(gltf.materials?.length, 1);
    assert.equal(gltf.skins?.length, 1);
    assert.equal(gltf.skins[0].joints.length, 24);
    assert.equal(new Set(gltf.skins[0].joints).size, 24);
    if (item.id === "mint.musician.violinist") {
      const jointNames = new Set(gltf.skins[0].joints.map(index => gltf.nodes[index]?.name));
      const expectedJoints = ["RightUpperArm", "RightLowerArm", "RightHand", "LeftUpperArm", "LeftLowerArm", "LeftHand", "Chest"];
      for (const name of expectedJoints) assert.ok(jointNames.has(name), "missing bow joint: " + name);
      const profile = library.rigProfilesById.get(character.rig_profile_id);
      assert.deepEqual(Object.values(profile.pose_bone_map).sort(), expectedJoints.sort());
    }
    assert.equal(gltf.images?.length, 3);
    assert.ok(!gltf.buffers?.some(buffer => buffer.uri), "candidate GLB must not need external buffers");
    assert.ok(!gltf.images?.some(image => image.uri), "candidate GLB must not need external textures");

    const primitive = gltf.meshes[0].primitives[0];
    const positionCount = gltf.accessors[primitive.attributes.POSITION].count;
    assert.equal(gltf.accessors[primitive.attributes.JOINTS_0].count, positionCount);
    assert.equal(gltf.accessors[primitive.attributes.WEIGHTS_0].count, positionCount);
    assert.equal(countTriangles(gltf), item.triangles);
    assert.deepEqual(primitive.targets || [], [], "candidate has no facial morph targets");
    assert.deepEqual(
      (gltf.animations || []).map(clip => clip.name),
      ["Idle", "Walk", "Wave", "Dance", "Victory"]
    );
    assert.equal(character.metrics.bytes, item.bytes);
    assert.equal(character.metrics.triangles, item.triangles);
    assert.equal(character.metrics.meshes, 1);
    assert.equal(character.metrics.skins, 1);
    assert.equal(character.metrics.joints, 24);
    for (const gesture of ["listening", "explaining"]) {
      assert.ok(
        (gltf.animations || []).some(clip => clip.name === character.animation_clips[gesture].name),
        item.id + " must map " + gesture + " to an embedded clip"
      );
    }
  }

  const license = readFileSync(
    fileURLToPath(new URL("assets/MINT-EVONX-LICENSE.txt", root)),
    "utf8"
  );
  assert.match(license, /CC0 1\.0 Universal/);
  assert.match(license, /EvonX/);
  assert.match(license, /not a violin-playing animation/i);
});


test("Ara educator and violinist role GLBs preserve hand rigs, normalized weights and animation channels", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const expected = [
    {
      id: "ara.adult-educator",
      file: "assets/ara-adult-educator.glb",
      report: "assets/ARA-EDUCATOR-OPTIMIZATION.json",
      bytes: 2919012,
      triangles: 52350,
      sha1: "b23a766cb4ce1ffc9ce55a1a2c6b1c242379ee36",
      sha256: "996945a9d1b68437911fe660ecdb2b92ff17fced062b7ee324dbf3c2188e1d10",
      clips: ["Idle", "Talk with gestures", "Point at the board"]
    },
    {
      id: "ara.studio-violinist",
      file: "assets/ara-studio-violinist.glb",
      report: "assets/ARA-VIOLINIST-OPTIMIZATION.json",
      bytes: 1978868,
      triangles: 34082,
      sha1: "5461da789280af6cebdbdf61ca6f818f1cf7c699",
      sha256: "cf00a50e162ef5dd6100bc904f7b145a90d23f8a8d5e0464ad604eeb6ddd8bf6",
      clips: ["Idle", "Talk with gestures"]
    }
  ];
  assert.deepEqual(manifest.review_candidate_ids, expected.map(item => item.id));
  for (const item of expected) {
    const character = manifest.characters.find(entry => entry.id === item.id);
    assert.ok(character);
    assert.equal(character.status, "candidate");
    assert.equal(character.previewable, true);
    assert.equal(character.production_selectable, false);
    assert.deepEqual(character.animation_clips, {
      listening: { name: "Idle", loop: true },
      explaining: { name: "Talk with gestures", loop: true }
    });

    const bytes = readFileSync(fileURLToPath(new URL(item.file, root)));
    assert.equal(bytes.length, item.bytes);
    assert.equal(createHash("sha1").update(Buffer.from("blob " + bytes.length + "\0")).update(bytes).digest("hex"), item.sha1);
    assert.equal(createHash("sha256").update(bytes).digest("hex"), item.sha256);
    const gltf = parseGlb(bytes);
    assert.equal(gltf.meshes.length, 1);
    assert.equal(gltf.skins.length, 1);
    assert.equal(gltf.skins[0].joints.length, 69);
    const jointNames = new Set(gltf.skins[0].joints.map(index => gltf.nodes[index]?.name));
    for (const side of ["Left", "Right"]) {
      for (const finger of ["Thumb", "Index", "Middle", "Ring", "Pinky"]) {
        for (let segment = 1; segment <= 4; segment += 1) {
          assert.ok(jointNames.has(`${side}Hand${finger}${segment}`), `missing ${side} ${finger} segment ${segment}`);
        }
      }
    }
    assert.deepEqual(gltf.animations.map(clip => clip.name), item.clips);
    assert.equal(character.metrics.bytes, item.bytes);
    assert.equal(character.metrics.triangles, item.triangles);
    assert.equal(character.metrics.joints, 69);

    const reportText = readFileSync(fileURLToPath(new URL(item.report, root)), "utf8");
    const report = JSON.parse(reportText.slice(reportText.indexOf("{")));
    assert.equal(report.outputSha256, item.sha256);
    assert.equal(report.optimized.bytes, item.bytes);
    assert.equal(report.optimized.triangles, item.triangles);
    assert.equal(report.optimized.fingerJoints, 40);
    assert.equal(report.optimized.weightedFingerJoints, 30);
    assert.equal(report.optimized.weightSum.invalidRows, 0);
    assert.ok(Math.abs(report.optimized.weightSum.min - 1) < 1e-6);
    assert.ok(Math.abs(report.optimized.weightSum.max - 1) < 1e-6);
    assert.deepEqual(report.optimized.animations.map(clip => clip.name), item.clips);
    assert.ok(report.optimized.animations.every(clip => clip.fingerTargets === 40));
  }
});

test("Ara violinist keeps the violin and bow as separate review-only props", () => {
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const musician = manifest.characters.find(character => character.id === "ara.studio-violinist");
  assert.ok(musician);
  assert.equal(musician.status, "candidate");
  assert.equal(musician.production_selectable, false);
  assert.equal(musician.performance_profile, "violin_performance_preview_v1");
  assert.equal(musician.performance_props_manifest, "PERFORMANCE-PROPS.json");

  const props = JSON.parse(readFileSync(fileURLToPath(new URL("../3d-character-spike/PERFORMANCE-PROPS.json", import.meta.url)), "utf8"));
  assert.equal(props.review_only, true);
  assert.equal(props.role_character_id, musician.id);
  const violin = props.props.find(item => item.id === "review.violin");
  const bow = props.props.find(item => item.id === "review.violin-bow");
  assert.equal(violin.file, "assets/review-props/violin.glb");
  assert.equal(violin.attachment.bone, "Spine2");
  assert.equal(bow.file, "assets/review-props/bow.glb");
  assert.equal(bow.attachment.bone, "RightHand");
  assert.equal(props.event_input.raw_midi_parser_included, true);
  assert.deepEqual(props.event_input.midi_formats_supported, [0, 1]);

  const violinGlb = parseGlb(readFileSync(fileURLToPath(new URL("../3d-character-spike/assets/review-props/violin.glb", import.meta.url))));
  const bowGlb = parseGlb(readFileSync(fileURLToPath(new URL("../3d-character-spike/assets/review-props/bow.glb", import.meta.url))));
  assert.equal(violinGlb.skins?.length ?? 0, 0);
  assert.equal(bowGlb.skins?.length ?? 0, 0);
  assert.notEqual(violin.file, bow.file);
  assert.equal(props.limits?.production_selectable ?? musician.production_selectable, false);
});

test("each role candidate can be staged in the 720x1280 presenter-safe review layout", () => {
  const layoutScript = fileURLToPath(new URL("../3d-character-spike/prepare_layout.py", import.meta.url));
  const animationRoot = fileURLToPath(new URL("..", import.meta.url));
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const expectedCandidates = manifest.review_candidate_ids;

  for (const candidateId of expectedCandidates) {
    execFileSync(process.env.PYTHON || "python", [layoutScript, "--candidate-id", candidateId], {
      cwd: animationRoot,
      stdio: "pipe"
    });
    const layout = JSON.parse(readFileSync(layoutPath, "utf8"));
    const library = validateCharacterLibraryManifest(manifest);
    assert.equal(layout.review_candidate, true);
    assert.deepEqual(layout.canvas, { width: 720, height: 1280 });
    assert.equal(layout.presenter_reserved, true);
    assert.equal(layout.diagnostics?.collision_free, true);
    assert.equal(layout.actors?.length, 2);
    assert.ok(layout.actors.every(actor => actor.character_id === candidateId));
    assert.deepEqual(
      layout.actors.map(actor => actor.gesture).sort(),
      ["explaining", "listening"]
    );
    const candidate = library.charactersById.get(candidateId);
    assert.equal(candidate.production_selectable, false);

    const boxes = [];
    for (const actor of layout.actors) {
      const left = actor.x - actor.width_fraction / 2;
      const right = actor.x + actor.width_fraction / 2;
      const top = actor.y - actor.height_fraction / 2;
      const bottom = actor.y + actor.height_fraction / 2;
      assert.equal(actor.width_fraction, 0.2);
      assert.equal(actor.height_fraction, 0.48);
      assert.ok(left >= 0.015 && right <= 0.985);
      assert.ok(top >= 0.02 && bottom <= 0.98);
      assert.ok(right <= 0.235 || left >= 0.765,
        "review candidate must stay outside the reserved presenter silhouette");
      boxes.push({ left, right, top, bottom });
    }
    const [first, second] = boxes;
    const overlaps = first.left < second.right && second.left < first.right
      && first.top < second.bottom && second.top < first.bottom;
    assert.equal(overlaps, false, "listening and explaining copies must not overlap");
  }

  execFileSync(process.env.PYTHON || "python", [
    layoutScript,
    "--left-candidate-id", "ara.adult-educator",
    "--right-candidate-id", "ara.studio-violinist"
  ], { cwd: animationRoot, stdio: "pipe" });
  const composite = JSON.parse(readFileSync(layoutPath, "utf8"));
  assert.equal(composite.review_candidate, true);
  assert.deepEqual(composite.actors.map(actor => actor.character_id), [
    "ara.adult-educator", "ara.studio-violinist"
  ]);
  assert.deepEqual(composite.actors.map(actor => actor.gesture), ["listening", "explaining"]);
  assert.equal(composite.presenter_background, null);

  // Leave the standard technical-fixture preview ready for the workflow render.
  execFileSync(process.env.PYTHON || "python", [layoutScript], {
    cwd: animationRoot,
    stdio: "pipe"
  });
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
    assert.equal(actor.width_fraction, 0.2);
    assert.equal(actor.height_fraction, 0.48);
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

test("violin bow pose sampling is deterministic, bounded and retains the supporting-arm grip", () => {
  const reference = sampleViolinBowingPose(0.31, 0.17);
  sampleViolinBowingPose(1.8, 0.17);
  sampleViolinBowingPose(0.02, 0.17);
  assert.deepEqual(sampleViolinBowingPose(0.31, 0.17), reference);
  assert.notDeepEqual(sampleViolinBowingPose(0.60, 0.17), reference);

  for (const key of ["support_upper_arm", "support_lower_arm", "support_hand"]) {
    assert.deepEqual(reference[key], [0, 0, 0], "the violin-supporting grip must remain fixed");
  }
  for (const angles of Object.values(reference)) {
    assert.equal(angles.length, 3);
    for (const angle of angles) {
      assert.ok(Number.isFinite(angle));
      assert.ok(Math.abs(angle) <= 0.45, "the bow controller must remain within its bounded review angular budget");
    }
  }

  assert.throws(() => sampleViolinBowingPose(-0.1), /finite non-negative time/);
  assert.throws(() => sampleViolinBowingPose(Number.NaN), /finite non-negative time/);
  assert.throws(() => sampleViolinBowingPose(1, Number.POSITIVE_INFINITY), /finite non-negative time/);
});

function createSyntheticSkinnedMesh(names, prefix = "") {
  const geometry = new THREE.BufferGeometry();
  const material = new THREE.MeshBasicMaterial();
  const mesh = new THREE.SkinnedMesh(geometry, material);
  const bones = [];
  let parent = mesh;
  for (const name of names) {
    const bone = new THREE.Bone();
    bone.name = prefix + name;
    parent.add(bone);
    bones.push(bone);
    parent = bone;
  }
  mesh.bind(new THREE.Skeleton(bones));
  mesh.updateMatrixWorld(true);
  return mesh;
}

test("Mixamo-to-Polyfork retarget map covers the required violinist body joints", () => {
  const target = createSyntheticSkinnedMesh(polyforkRequiredMixamoBones);
  const source = createSyntheticSkinnedMesh(polyforkRequiredMixamoBones, "mixamorig");
  const compatibility = inspectMixamoBoneCompatibility(target, source);
  assert.equal(compatibility.compatible, true);
  assert.equal(compatibility.mappedBoneCount, polyforkRequiredMixamoBones.length);
  assert.equal(compatibility.nameMap.LeftForeArm, "mixamorigLeftForeArm");
  assert.equal(compatibility.nameMap.RightHand, "mixamorigRightHand");

  const missingSource = createSyntheticSkinnedMesh(
    polyforkRequiredMixamoBones.filter(name => name !== "RightForeArm"),
    "mixamorig"
  );
  const incompatible = inspectMixamoBoneCompatibility(target, missingSource);
  assert.equal(incompatible.compatible, false);
  assert.ok(incompatible.missingSource.includes("RightForeArm"));
});

test("Mixamo violin clip retargeter produces target-named, seekable arm tracks", () => {
  const target = createSyntheticSkinnedMesh(polyforkRequiredMixamoBones);
  const source = createSyntheticSkinnedMesh(polyforkRequiredMixamoBones, "mixamorig");
  const angles = [-0.25, 0.3, -0.15];
  const quaternions = [];
  for (const angle of angles) {
    const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), angle);
    quaternions.push(q.x, q.y, q.z, q.w);
  }
  const clip = new THREE.AnimationClip("playing-violin-fixture", 1, [
    new THREE.QuaternionKeyframeTrack(
      ".bones[mixamorigRightForeArm].quaternion",
      [0, 0.5, 1],
      quaternions
    )
  ]);

  const result = retargetMixamoViolinClip(target, source, clip, { fps: 30 });
  assert.equal(result.fps, 30);
  assert.equal(result.sourceDuration, 1);
  assert.ok(result.trackCount >= polyforkRequiredMixamoBones.length);
  assert.ok(result.clip.tracks.some(track => track.name.includes("bones[RightForeArm]")));
  assert.ok(result.clip.tracks.some(track => track.name.includes("bones[LeftHand]")));
  assert.ok(result.clip.tracks.every(track => !track.name.includes("mixamorig")));

  const mixer = new THREE.AnimationMixer(target);
  mixer.clipAction(result.clip).play();
  mixer.setTime(0);
  const atStart = target.skeleton.bones.find(bone => bone.name === "RightForeArm").quaternion.clone();
  mixer.setTime(0.5);
  const atMiddle = target.skeleton.bones.find(bone => bone.name === "RightForeArm").quaternion.clone();
  assert.notDeepEqual(atMiddle.toArray(), atStart.toArray());

  assert.throws(() => retargetMixamoViolinClip(target, source, clip, { fps: 8 }), /12 and 120 FPS/);
  assert.throws(() => retargetMixamoViolinClip(target, source, clip, { trim: [0.8, 1.2] }), /valid/);
});

test("largest-skinned-mesh selection rejects missing or non-skinned roots", () => {
  const group = new THREE.Group();
  assert.throws(() => findLargestSkinnedMesh(group), /no SkinnedMesh/);
  const small = createSyntheticSkinnedMesh(["Hips"]);
  small.name = "small";
  small.geometry.setAttribute("position", new THREE.Float32BufferAttribute([0,0,0],3));
  const large = createSyntheticSkinnedMesh(["Hips"]);
  large.name = "large";
  large.geometry.setAttribute("position", new THREE.Float32BufferAttribute([0,0,0,1,0,0],3));
  group.add(small,large);
  assert.equal(findLargestSkinnedMesh(group).name, "large");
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
