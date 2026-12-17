import { retargetClip } from "three/addons/utils/SkeletonUtils.js";

const REQUIRED_POLYFORK_BONES = [
  "Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
  "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
  "RightShoulder", "RightArm", "RightForeArm", "RightHand",
  "LeftUpLeg", "LeftLeg", "LeftFoot",
  "RightUpLeg", "RightLeg", "RightFoot"
];

function normalizeBoneName(name) {
  if (typeof name !== "string" || !name.trim()) return "";
  return name
    .replace(/^mixamorig[\s:_-]*/i, "")
    .replace(/[^a-z0-9]/gi, "")
    .toLowerCase();
}

function assertSkinnedMesh(mesh, label) {
  if (!mesh || mesh.isSkinnedMesh !== true || !mesh.skeleton?.bones?.length) {
    throw new TypeError(label + " must be a SkinnedMesh with a non-empty skeleton.");
  }
}

function indexBones(bones, label) {
  const index = new Map();
  for (const bone of bones) {
    const key = normalizeBoneName(bone?.name);
    if (!key) continue;
    if (index.has(key)) {
      throw new TypeError(label + " contains duplicate normalized bone name: " + key);
    }
    index.set(key, bone.name);
  }
  return index;
}

export function findLargestSkinnedMesh(root) {
  if (!root || root.isObject3D !== true || typeof root.traverse !== "function") {
    throw new TypeError("A loaded Three.js Object3D root is required.");
  }
  const candidates = [];
  root.traverse(node => {
    if (node?.isSkinnedMesh === true && node.skeleton?.bones?.length) {
      candidates.push(node);
    }
  });
  candidates.sort((a, b) =>
    (b.geometry?.attributes?.position?.count || 0) -
    (a.geometry?.attributes?.position?.count || 0)
  );
  if (!candidates.length) {
    throw new Error("The loaded character/motion file contains no SkinnedMesh.");
  }
  return candidates[0];
}

export function inspectMixamoBoneCompatibility(targetMesh, sourceMesh) {
  assertSkinnedMesh(targetMesh, "Target mesh");
  assertSkinnedMesh(sourceMesh, "Source mesh");

  const targetIndex = indexBones(targetMesh.skeleton.bones, "Target skeleton");
  const sourceIndex = indexBones(sourceMesh.skeleton.bones, "Source skeleton");
  const missingTarget = REQUIRED_POLYFORK_BONES.filter(
    name => !targetIndex.has(normalizeBoneName(name))
  );
  const missingSource = REQUIRED_POLYFORK_BONES.filter(
    name => !sourceIndex.has(normalizeBoneName(name))
  );

  const nameMap = {};
  for (const targetName of REQUIRED_POLYFORK_BONES) {
    const key = normalizeBoneName(targetName);
    if (targetIndex.has(key) && sourceIndex.has(key)) {
      nameMap[targetIndex.get(key)] = sourceIndex.get(key);
    }
  }

  return {
    compatible: missingTarget.length === 0 && missingSource.length === 0,
    targetBoneCount: targetMesh.skeleton.bones.length,
    sourceBoneCount: sourceMesh.skeleton.bones.length,
    requiredBoneCount: REQUIRED_POLYFORK_BONES.length,
    mappedBoneCount: Object.keys(nameMap).length,
    missingTarget,
    missingSource,
    nameMap
  };
}

export function retargetMixamoViolinClip(
  targetMesh,
  sourceMesh,
  sourceClip,
  { fps = 30, trim, scale = 1 } = {}
) {
  assertSkinnedMesh(targetMesh, "Target mesh");
  assertSkinnedMesh(sourceMesh, "Source mesh");
  if (!sourceClip || !Array.isArray(sourceClip.tracks) || sourceClip.tracks.length === 0) {
    throw new TypeError("A non-empty source AnimationClip is required.");
  }
  if (!Number.isFinite(sourceClip.duration) || sourceClip.duration <= 0) {
    throw new RangeError("Source animation duration must be positive and finite.");
  }
  if (!Number.isFinite(fps) || fps < 12 || fps > 120) {
    throw new RangeError("Retarget frame rate must be between 12 and 120 FPS.");
  }
  if (!Number.isFinite(scale) || scale <= 0 || scale > 10) {
    throw new RangeError("Retarget scale must be greater than zero and at most 10.");
  }
  if (
    trim !== undefined &&
    (!Array.isArray(trim) || trim.length !== 2 ||
      !trim.every(Number.isFinite) || trim[0] < 0 ||
      trim[1] <= trim[0] || trim[1] > sourceClip.duration)
  ) {
    throw new RangeError("Trim must be a valid [start, end] range within the source clip.");
  }

  const compatibility = inspectMixamoBoneCompatibility(targetMesh, sourceMesh);
  if (!compatibility.compatible) {
    throw new Error(
      "Mixamo source and Polyfork target skeletons do not match the required body map. " +
      "Missing target: [" + compatibility.missingTarget.join(", ") + "]; " +
      "missing source: [" + compatibility.missingSource.join(", ") + "]."
    );
  }

  const retargetedClip = retargetClip(targetMesh, sourceMesh, sourceClip, {
    getBoneName: targetBone => compatibility.nameMap[targetBone.name],
    fps,
    trim,
    hip: compatibility.nameMap.Hips,
    scale,
    useFirstFramePosition: false,
    preserveBoneMatrix: true,
    preserveBonePositions: true,
    useTargetMatrix: false
  });

  const trackNames = retargetedClip.tracks.map(track => track.name);
  const requiredTracks = ["LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"];
  const missingTracks = requiredTracks.filter(name =>
    !trackNames.some(track => track.includes("bones[" + name + "]"))
  );
  if (missingTracks.length) {
    throw new Error("Retargeted clip is missing required arm/hand tracks: " + missingTracks.join(", "));
  }

  return {
    clip: retargetedClip,
    compatibility,
    fps,
    sourceDuration: sourceClip.duration,
    retargetedDuration: retargetedClip.duration,
    trackCount: retargetedClip.tracks.length
  };
}

export const polyforkRequiredMixamoBones = Object.freeze([...REQUIRED_POLYFORK_BONES]);
