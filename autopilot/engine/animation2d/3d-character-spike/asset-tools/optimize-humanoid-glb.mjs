#!/usr/bin/env node
import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { NodeIO } from '@gltf-transform/core';
import { EXTTextureWebP, KHRMeshQuantization } from '@gltf-transform/extensions';
import { dedup, prune, quantize, simplify, sparse, textureCompress } from '@gltf-transform/functions';
import { MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const BUDGET = Object.freeze({
  maxBytes: 4 * 1024 * 1024,
  maxTriangles: 55_000,
  maxMeshes: 12,
  maxSkins: 12,
  maxJoints: 96,
  minFingerJoints: 40,
  minWeightedFingerJoints: 30
});
const FINGER_BONE = /^(Left|Right)Hand(Thumb|Index|Middle|Ring|Pinky)[1-4]$/;
const EXTENSIONS = [EXTTextureWebP, KHRMeshQuantization];

function hash(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function weightValue(value, accessor) {
  if (!accessor.getNormalized()) return value;
  const type = accessor.getComponentType();
  if (type === 5121) return value / 255;
  if (type === 5123) return value / 65535;
  throw new Error(`Unsupported normalized skin-weight component type: ${type}`);
}

function inspect(root, byteLength) {
  const skins = root.listSkins();
  if (skins.length !== 1) {
    throw new Error(`This humanoid optimizer requires exactly one shared skin; found ${skins.length}.`);
  }
  const joints = skins[0].listJoints();
  const jointNames = joints.map((joint) => joint.getName());
  if (jointNames.some((name) => !name)) throw new Error('Every skeleton joint must have a stable name.');
  const fingerNames = new Set(jointNames.filter((name) => FINGER_BONE.test(name)));
  if (fingerNames.size < BUDGET.minFingerJoints) {
    throw new Error(`Expected both hands with five four-bone finger chains; found ${fingerNames.size}/40 named finger joints.`);
  }

  let triangles = 0;
  const weightedFingerNames = new Set();
  let weightRows = 0;
  let weightSumMin = Infinity;
  let weightSumMax = -Infinity;
  let invalidWeightRows = 0;
  const morphProfile = [];

  for (const mesh of root.listMeshes()) {
    for (const primitive of mesh.listPrimitives()) {
      if (primitive.getMode() !== 4) throw new Error('Only triangle-list primitives are supported.');
      const index = primitive.getIndices();
      const vertices = index ? index.getCount() : primitive.getAttribute('POSITION')?.getCount();
      if (!Number.isSafeInteger(vertices)) throw new Error('A primitive has no valid POSITION accessor.');
      triangles += Math.floor(vertices / 3);
      morphProfile.push(primitive.listTargets().length);

      for (const set of [0, 1]) {
        const jointsAccessor = primitive.getAttribute(`JOINTS_${set}`);
        const weightsAccessor = primitive.getAttribute(`WEIGHTS_${set}`);
        if (!jointsAccessor && !weightsAccessor) continue;
        if (!jointsAccessor || !weightsAccessor) throw new Error(`JOINTS_${set} and WEIGHTS_${set} must appear together.`);
        if (jointsAccessor.getCount() !== weightsAccessor.getCount()) throw new Error(`JOINTS_${set}/WEIGHTS_${set} vertex counts differ.`);
        if (weightsAccessor.getCount() !== primitive.getAttribute('POSITION').getCount()) {
          throw new Error(`WEIGHTS_${set} vertex count does not match POSITION.`);
        }
        const jointValues = jointsAccessor.getArray();
        const weightValues = weightsAccessor.getArray();
        for (let row = 0; row < weightsAccessor.getCount(); row += 1) {
          let partial = 0;
          for (let component = 0; component < 4; component += 1) {
            const offset = row * 4 + component;
            const rawWeight = weightValue(weightValues[offset], weightsAccessor);
            const jointIndex = jointValues[offset];
            if (!Number.isFinite(rawWeight) || rawWeight < -1e-6) throw new Error('Invalid skin weight encountered.');
            if (!Number.isInteger(jointIndex) || jointIndex < 0 || jointIndex >= jointNames.length) {
              throw new Error(`Skin joint index ${jointIndex} exceeds the shared skeleton.`);
            }
            partial += rawWeight;
            if (rawWeight > 0.001 && fingerNames.has(jointNames[jointIndex])) {
              weightedFingerNames.add(jointNames[jointIndex]);
            }
          }
          if (set === 0) {
            weightRows += 1;
            // WEIGHTS_1, when present, is added below after the paired accessor has been decoded.
            let total = partial;
            const extra = primitive.getAttribute('WEIGHTS_1');
            if (extra) {
              const jointExtra = primitive.getAttribute('JOINTS_1');
              if (!jointExtra || jointExtra.getCount() !== extra.getCount()) {
                throw new Error('JOINTS_1 and WEIGHTS_1 must appear together with matching vertex counts.');
              }
              const extraWeights = extra.getArray();
              const extraJoints = jointExtra.getArray();
              for (let component = 0; component < 4; component += 1) {
                const offset = row * 4 + component;
                const value = weightValue(extraWeights[offset], extra);
                const extraJointIndex = extraJoints[offset];
                if (!Number.isInteger(extraJointIndex) || extraJointIndex < 0 || extraJointIndex >= jointNames.length) {
                  throw new Error(`Additional skin joint index ${extraJointIndex} exceeds the shared skeleton.`);
                }
                if (value > 0.001 && fingerNames.has(jointNames[extraJointIndex])) {
                  weightedFingerNames.add(jointNames[extraJoints[offset]]);
                }
                total += value;
              }
            }
            weightSumMin = Math.min(weightSumMin, total);
            weightSumMax = Math.max(weightSumMax, total);
            if (Math.abs(total - 1) > 0.003) invalidWeightRows += 1;
          }
        }
      }
    }
  }

  if (weightedFingerNames.size < BUDGET.minWeightedFingerJoints) {
    throw new Error(`Only ${weightedFingerNames.size} finger joints deform vertices; at least ${BUDGET.minWeightedFingerJoints} are required.`);
  }
  if (!weightRows || invalidWeightRows) {
    throw new Error(`Skin weights are not normalized: ${invalidWeightRows}/${weightRows} vertex rows are outside tolerance.`);
  }

  const animations = root.listAnimations().map((animation) => {
    const fingerTargets = new Set(animation.listChannels()
      .map((channel) => channel.getTargetNode()?.getName())
      .filter((name) => name && fingerNames.has(name)));
    return { name: animation.getName(), channels: animation.listChannels().length, fingerTargets: fingerTargets.size };
  });
  if (!animations.length) throw new Error('The source has no embedded animation clips to preserve.');
  // Clips may intentionally leave the fingers still (for example, idle or
  // listening). Record each clip's actual finger channels and compare before
  // and after optimization; do not require every clip to animate every digit.

  return {
    bytes: byteLength,
    triangles,
    meshes: root.listMeshes().length,
    skins: skins.length,
    joints: joints.length,
    fingerJoints: fingerNames.size,
    weightedFingerJoints: weightedFingerNames.size,
    weightRows,
    weightSum: { min: weightSumMin, max: weightSumMax, invalidRows: invalidWeightRows },
    morphTargetsPerPrimitive: morphProfile,
    animations
  };
}

function assertBudget(metrics) {
  const failures = [];
  if (metrics.bytes > BUDGET.maxBytes) failures.push(`file ${metrics.bytes} B > ${BUDGET.maxBytes} B`);
  if (metrics.triangles > BUDGET.maxTriangles) failures.push(`triangles ${metrics.triangles} > ${BUDGET.maxTriangles}`);
  if (metrics.meshes > BUDGET.maxMeshes) failures.push(`meshes ${metrics.meshes} > ${BUDGET.maxMeshes}`);
  if (metrics.skins > BUDGET.maxSkins) failures.push(`skins ${metrics.skins} > ${BUDGET.maxSkins}`);
  if (metrics.joints > BUDGET.maxJoints) failures.push(`joints ${metrics.joints} > ${BUDGET.maxJoints}`);
  if (failures.length) throw new Error('Optimized humanoid failed the Character Library budget: ' + failures.join('; '));
}

async function main() {
  const [input, output, ratioText = '1'] = process.argv.slice(2);
  if (!input || !output) {
    throw new Error('Usage: node optimize-humanoid-glb.mjs <input.glb> <output.glb> [simplify-ratio 0.5–1.0]');
  }
  const ratio = Number(ratioText);
  if (!Number.isFinite(ratio) || ratio < 0.5 || ratio > 1) throw new Error('Simplify ratio must be a number from 0.5 to 1.0.');
  const inputPath = path.resolve(input);
  const outputPath = path.resolve(output);
  if (inputPath === outputPath) throw new Error('Input and output paths must be different.');
  const sourceBytes = await fs.readFile(inputPath);
  if (sourceBytes.toString('ascii', 0, 4) !== 'glTF' || sourceBytes.readUInt32LE(4) !== 2) {
    throw new Error('Input must be a binary glTF 2.0 (GLB) file.');
  }
  const io = new NodeIO().registerExtensions(EXTENSIONS);
  const sourceDocument = await io.read(inputPath);
  const sourceRoot = sourceDocument.getRoot();
  if (!sourceRoot.listMeshes().length || !sourceRoot.listSkins().length) throw new Error('Input must contain a skinned humanoid mesh.');
  if (sourceRoot.listBuffers().some((buffer) => buffer.getURI())) throw new Error('External buffer URIs are not accepted.');
  if (sourceRoot.listTextures().some((texture) => !texture.getImage())) throw new Error('Every texture must be embedded.');
  const sourceMetrics = inspect(sourceRoot, sourceBytes.length);
  const sourceAnimations = sourceMetrics.animations
    .map((animation) => ({ name: animation.name, channels: animation.channels, fingerTargets: animation.fingerTargets }))
    .sort((a, b) => a.name.localeCompare(b.name));
  const sourceJoints = sourceRoot.listSkins()[0].listJoints().map((joint) => joint.getName()).sort();

  await MeshoptSimplifier.ready;
  const transforms = [dedup()];
  if (ratio < 1) transforms.push(simplify({ simplifier: MeshoptSimplifier, ratio, error: 0.02, lockBorder: true }));
  transforms.push(
    textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [512, 512], quality: 62, effort: 6 }),
    quantize({
      quantizePosition: 14,
      quantizeNormal: 10,
      quantizeTexcoord: 10,
      quantizeWeight: 10,
      quantizeColor: 8,
      pattern: /^(POSITION|NORMAL|TEXCOORD|JOINTS|WEIGHTS|COLOR)(_|$)/
    }),
    sparse({ ratio: 0.55 }),
    prune()
  );

  const stagePath = path.join(path.dirname(outputPath), `.${path.basename(outputPath)}.${process.pid}.stage.glb`);
  try {
    await sourceDocument.transform(...transforms);
    sourceDocument.createExtension(EXTTextureWebP).setRequired(true);
    sourceDocument.createExtension(KHRMeshQuantization).setRequired(true);
    await fs.mkdir(path.dirname(outputPath), { recursive: true });
    await io.write(stagePath, sourceDocument);
    const optimizedBytes = await fs.readFile(stagePath);
    const optimizedDocument = await io.read(stagePath);
    const optimizedRoot = optimizedDocument.getRoot();
    const optimizedMetrics = inspect(optimizedRoot, optimizedBytes.length);
    const optimizedAnimations = optimizedMetrics.animations
      .map((animation) => ({ name: animation.name, channels: animation.channels, fingerTargets: animation.fingerTargets }))
      .sort((a, b) => a.name.localeCompare(b.name));
    const optimizedJoints = optimizedRoot.listSkins()[0].listJoints().map((joint) => joint.getName()).sort();
    if (JSON.stringify(sourceAnimations) !== JSON.stringify(optimizedAnimations)) {
      throw new Error('Optimization changed an embedded animation name, channel count or finger-target count.');
    }
    if (JSON.stringify(sourceJoints) !== JSON.stringify(optimizedJoints)) {
      throw new Error('Optimization changed the shared skeleton joint names.');
    }
    if (JSON.stringify(sourceMetrics.morphTargetsPerPrimitive) !== JSON.stringify(optimizedMetrics.morphTargetsPerPrimitive)) {
      throw new Error('Optimization changed the per-primitive morph-target counts.');
    }
    assertBudget(optimizedMetrics);
    await fs.rename(stagePath, outputPath);
    console.log(JSON.stringify({
      input: path.basename(inputPath),
      inputSha256: hash(sourceBytes),
      output: path.basename(outputPath),
      outputSha256: hash(optimizedBytes),
      simplificationRatio: ratio,
      source: sourceMetrics,
      optimized: optimizedMetrics,
      budget: BUDGET,
      extensionsRequired: ['KHR_mesh_quantization', 'EXT_texture_webp']
    }, null, 2));
  } finally {
    await fs.rm(stagePath, { force: true });
  }
}

main().catch((error) => {
  console.error('Humanoid GLB optimization failed:', error.message);
  process.exitCode = 1;
});
