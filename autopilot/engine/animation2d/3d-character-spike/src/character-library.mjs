const CHARACTER_ID = /^[a-z0-9]+(?:[._-][a-z0-9]+)*$/;
const LOCAL_GLB_PATH = /^assets\/[a-z0-9]+(?:-[a-z0-9]+)*\.glb$/;
const SHA1 = /^[a-f0-9]{40}$/;
const SHA256 = /^[a-f0-9]{64}$/;
const ROLES = new Set(["fixture", "generic_supporting", "scientist", "educator", "musician"]);
const STATUSES = new Set(["technical_fixture", "candidate", "reviewed"]);
const HAND_REVIEW_STATUSES = new Set(["pending", "approved", "rejected"]);
const REQUIRED_POSE_KEYS = [
  "spine_02",
  "Head",
  "upperarm_l",
  "lowerarm_l",
  "upperarm_r",
  "lowerarm_r"
];

const VIOLIN_BOW_POSE_KEYS = ["bow_upper_arm", "bow_lower_arm", "bow_hand", "support_upper_arm", "support_lower_arm", "support_hand", "chest"];
const POSE_ADAPTERS = new Set(["supporting_pose_v1", "embedded_clips_only_v1", "violin_bow_v1"]);
const SUPPORTED_GESTURES = new Set(["listening", "explaining", "bowing"]);

function validateAnimationClips(animationClips, characterId) {
  if (!isRecord(animationClips)) {
    fail("character " + characterId + " animation_clips must be an object.");
  }
  const gestures = Object.keys(animationClips);
  if (
    gestures.length < 1 ||
    gestures.some(gesture => !SUPPORTED_GESTURES.has(gesture))
  ) {
    fail("character " + characterId + " animation_clips may map listening, explaining or bowing only.");
  }
  for (const [gesture, configuration] of Object.entries(animationClips)) {
    const clipName = typeof configuration === "string"
      ? configuration
      : isRecord(configuration) ? configuration.name : null;
    const loop = typeof configuration === "string"
      ? true
      : isRecord(configuration) ? configuration.loop : undefined;
    if (
      typeof clipName !== "string" ||
      !/^[A-Za-z0-9][A-Za-z0-9 _.-]{0,119}$/.test(clipName.trim()) ||
      (loop !== undefined && typeof loop !== "boolean")
    ) {
      fail("character " + characterId + " has an invalid embedded animation for " + gesture + ".");
    }
  }
  return animationClips;
}

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function fail(message) {
  throw new TypeError("Invalid 3D Character Library manifest: " + message);
}

export function validateCharacterLibraryManifest(manifest) {
  if (!isRecord(manifest) || manifest.schema_version !== 1) {
    fail("schema_version must be 1.");
  }
  if (!isRecord(manifest.performance_budget)) {
    fail("performance_budget is required.");
  }
  const budget = manifest.performance_budget;
  for (const key of [
    "max_glb_bytes",
    "max_triangles_per_character",
    "max_meshes_per_character",
    "max_skins_per_character",
    "max_joints_per_character"
  ]) {
    if (!Number.isSafeInteger(budget[key]) || budget[key] <= 0) {
      fail("performance_budget." + key + " must be a positive integer.");
    }
  }
  if (!isRecord(manifest.rig_profiles) || !Object.keys(manifest.rig_profiles).length) {
    fail("at least one rig profile is required.");
  }

  const rigProfilesById = new Map();
  for (const [profileId, profile] of Object.entries(manifest.rig_profiles)) {
    if (!CHARACTER_ID.test(profileId) || !isRecord(profile)) {
      fail("rig profile identifiers and values must be valid.");
    }
    if (!POSE_ADAPTERS.has(profile.pose_adapter)) {
      fail("unsupported pose adapter for rig profile " + profileId + ".");
    }
    if (!Array.isArray(profile.required_bones)) {
      fail("rig profile " + profileId + " must declare required_bones.");
    }
    if (
      profile.required_bones.some(name => typeof name !== "string" || !name.trim()) ||
      new Set(profile.required_bones).size !== profile.required_bones.length
    ) {
      fail("rig profile " + profileId + " has invalid or duplicate required bones.");
    }
    if (!isRecord(profile.pose_bone_map)) {
      fail("rig profile " + profileId + " must declare pose_bone_map.");
    }
    if (profile.pose_adapter === "supporting_pose_v1") {
      if (profile.required_bones.length < 6) {
        fail("procedural rig profile " + profileId + " must define at least six required bones.");
      }
      for (const poseKey of REQUIRED_POSE_KEYS) {
        const boneName = profile.pose_bone_map[poseKey];
        if (
          typeof boneName !== "string" ||
          !boneName.trim() ||
          !profile.required_bones.includes(boneName)
        ) {
          fail("rig profile " + profileId + " does not map pose bone " + poseKey + ".");
        }
      }
    } else if (profile.pose_adapter === "violin_bow_v1") {
      if (profile.required_bones.length < VIOLIN_BOW_POSE_KEYS.length) {
        fail("violin-bow rig profile " + profileId + " must define all bow and support bones.");
      }
      for (const poseKey of VIOLIN_BOW_POSE_KEYS) {
        const boneName = profile.pose_bone_map[poseKey];
        if (typeof boneName !== "string" || !boneName.trim() || !profile.required_bones.includes(boneName)) {
          fail("violin-bow rig profile " + profileId + " does not map pose bone " + poseKey + ".");
        }
      }
    } else if (
      profile.required_bones.length !== 0 ||
      Object.keys(profile.pose_bone_map).length !== 0
    ) {
      fail("embedded-clip-only rig profile " + profileId + " must not claim procedural bone mappings.");
    }
    rigProfilesById.set(profileId, profile);
  }

  if (!Array.isArray(manifest.characters) || manifest.characters.length < 1) {
    fail("characters must be a non-empty array.");
  }
  const charactersById = new Map();
  for (const character of manifest.characters) {
    if (!isRecord(character)) fail("each character entry must be an object.");
    const id = character.id;
    if (typeof id !== "string" || !CHARACTER_ID.test(id)) {
      fail("each character must have a stable lowercase id.");
    }
    if (charactersById.has(id)) fail("duplicate character id " + id + ".");
    if (typeof character.label !== "string" || !character.label.trim()) {
      fail("character " + id + " must have a label.");
    }
    if (!ROLES.has(character.role) || character.role === "presenter") {
      fail("character " + id + " has an unsupported role; the presenter rig is separate.");
    }
    if (!STATUSES.has(character.status)) {
      fail("character " + id + " has an unsupported review status.");
    }
    if (typeof character.file !== "string" || !LOCAL_GLB_PATH.test(character.file)) {
      fail("character " + id + " must use an approved local GLB path.");
    }
    if (!rigProfilesById.has(character.rig_profile_id)) {
      fail("character " + id + " references an unknown rig profile.");
    }
    if (!Array.isArray(character.tags) || character.tags.length < 1 ||
        character.tags.some(tag => typeof tag !== "string" || !tag.trim())) {
      fail("character " + id + " must declare semantic tags.");
    }

    const rigProfile = rigProfilesById.get(character.rig_profile_id);
    if (rigProfile.pose_adapter === "violin_bow_v1") {
      if (character.role !== "musician") {
        fail("violin-bow rig profile " + character.rig_profile_id + " may only be assigned to a musician.");
      }
      const propReview = character.prop_rig_review;
      if (
        !isRecord(propReview) ||
        !["not_verified", "verified"].includes(propReview.status) ||
        typeof propReview.report !== "string" ||
        !/^[A-Z0-9-]+\.md$/.test(propReview.report) ||
        typeof propReview.reason_code !== "string" ||
        !propReview.reason_code.trim()
      ) {
        fail("violin-bow character " + id + " must declare its prop_rig_review status, report and reason_code.");
      }
      if (character.status === "reviewed" && propReview.status !== "verified") {
        fail("violin-bow character " + id + " cannot be promoted before prop interaction is verified.");
      }
    }
    if (character.animation_clips !== undefined) {
      validateAnimationClips(character.animation_clips, id);
    }
    if (rigProfile.pose_adapter === "embedded_clips_only_v1") {
      const clips = validateAnimationClips(character.animation_clips, id);
      if (!clips.listening || !clips.explaining) {
        fail("embedded-clip-only character " + id + " must map both listening and explaining.");
      }
    }
    if (!isRecord(character.metrics)) fail("character " + id + " must declare metrics.");
    const metrics = character.metrics;
    for (const key of ["bytes", "meshes", "materials", "skins", "joints", "triangles"]) {
      if (!Number.isSafeInteger(metrics[key]) || metrics[key] < 0) {
        fail("character " + id + " has an invalid " + key + " metric.");
      }
    }
    if (
      metrics.bytes > budget.max_glb_bytes ||
      metrics.meshes > budget.max_meshes_per_character ||
      metrics.skins < 1 ||
      metrics.skins > budget.max_skins_per_character ||
      metrics.joints < 1 ||
      metrics.joints > budget.max_joints_per_character ||
      metrics.triangles < 1 ||
      metrics.triangles > budget.max_triangles_per_character
    ) {
      fail("character " + id + " exceeds the approved file, mesh or rig budget.");
    }
    if (!isRecord(character.source) ||
        typeof character.source.creator !== "string" ||
        typeof character.source.url !== "string" ||
        !character.source.url.startsWith("https://") ||
        !SHA1.test(String(character.source.git_blob_sha1 || "")) ||
        !SHA256.test(String(character.source.sha256 || ""))) {
      fail("character " + id + " has incomplete source provenance.");
    }
    if (!isRecord(character.license) ||
        character.license.id !== "CC0-1.0" ||
        character.license.status !== "verified" ||
        typeof character.license.url !== "string" ||
        !character.license.url.startsWith("https://") ||
        typeof character.license.evidence_file !== "string" ||
        !/^assets\/[A-Za-z0-9-]+\.txt$/.test(character.license.evidence_file)) {
      fail("character " + id + " lacks a verified CC0 provenance record.");
    }
    if (character.previewable !== true) {
      fail("character " + id + " must be explicitly enabled for isolated preview.");
    }
    if (character.status !== "technical_fixture") {
      const handReview = character.hand_review;
      if (
        !isRecord(handReview) ||
        !HAND_REVIEW_STATUSES.has(handReview.status) ||
        typeof handReview.reference !== "string" ||
        !handReview.reference.trim()
      ) {
        fail("character " + id + " needs a hand_review status and evidence reference.");
      }
      if (character.status === "reviewed" && handReview.status !== "approved") {
        fail("reviewed character " + id + " needs approved hand-anatomy evidence.");
      }
    }

    if (character.status === "technical_fixture") {
      if (character.role !== "fixture" || character.production_selectable !== false) {
        fail("technical fixtures cannot be assigned a production role.");
      }
    } else if (character.status === "candidate") {
      if (character.role === "fixture" || character.production_selectable !== false) {
        fail("candidate characters must remain non-production.");
      }
    } else if (
      character.role === "fixture" ||
      character.production_selectable !== true ||
      !isRecord(character.visual_review) ||
      character.visual_review.approved !== true ||
      typeof character.visual_review.reference !== "string" ||
      !character.visual_review.reference.trim() ||
      !isRecord(character.hand_review) ||
      character.hand_review.status !== "approved" ||
      typeof character.hand_review.reference !== "string" ||
      !character.hand_review.reference.trim()
    ) {
      fail("reviewed characters need approved visual and hand-anatomy evidence before production selection.");
    }
    charactersById.set(id, character);
  }

  if (!Array.isArray(manifest.preview_fixture_ids) || manifest.preview_fixture_ids.length < 1) {
    fail("preview_fixture_ids must list at least one technical fixture.");
  }
  for (const id of manifest.preview_fixture_ids) {
    const entry = charactersById.get(id);
    if (!entry || entry.status !== "technical_fixture" || entry.role !== "fixture") {
      fail("preview_fixture_ids may contain only registered technical fixtures.");
    }
  }


  if (!Array.isArray(manifest.review_candidate_ids) || manifest.review_candidate_ids.length < 1) {
    fail("review_candidate_ids must list at least one isolated review candidate.");
  }
  const reviewCandidateIds = new Set();
  for (const id of manifest.review_candidate_ids) {
    const entry = charactersById.get(id);
    if (!entry || entry.status !== "candidate" || entry.production_selectable !== false) {
      fail("review_candidate_ids may contain only registered non-production candidates.");
    }
    if (reviewCandidateIds.has(id)) {
      fail("review_candidate_ids must not contain duplicate character ids.");
    }
    reviewCandidateIds.add(id);
  }
  for (const entry of charactersById.values()) {
    if (entry.status === "candidate" && !reviewCandidateIds.has(entry.id)) {
      fail("every candidate character must be explicitly listed in review_candidate_ids.");
    }
  }

  return { charactersById, rigProfilesById, performanceBudget: budget };
}
