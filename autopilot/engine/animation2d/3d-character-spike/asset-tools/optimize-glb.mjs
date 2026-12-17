#!/usr/bin/env node
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { createHash } from 'node:crypto';
import { NodeIO } from '@gltf-transform/core';
import { EXTTextureWebP, KHRMeshQuantization } from '@gltf-transform/extensions';
import { dedup, prune, quantize, resample, simplify, sparse, textureCompress } from '@gltf-transform/functions';
import { MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const SAFE_ANIMATIONS = new Set([
  'Idle_Loop',
  'Idle_Talking_Loop'
]);
const REQUIRED_ANIMATIONS = new Set(['Idle_Loop', 'Idle_Talking_Loop']);
const BUDGET = Object.freeze({
  maxBytes: 4 * 1024 * 1024,
  maxTriangles: 40000,
  maxMeshes: 12,
  maxSkins: 12,
  maxUniqueJoints: 96,
  maxMorphTargets: 67
});

function countTriangles(root) {
  let triangles = 0;
  for (const mesh of root.listMeshes()) {
    for (const primitive of mesh.listPrimitives()) {
      if (primitive.getMode() !== 4) {
        throw new Error('Only triangle-list primitives are admitted by this optimizer.');
      }
      const indices = primitive.getIndices();
      const vertices = indices ? indices.getCount() : primitive.getAttribute('POSITION')?.getCount();
      if (!Number.isSafeInteger(vertices)) throw new Error('A mesh primitive has no valid position/index accessor.');
      triangles += Math.floor(vertices / 3);
    }
  }
  return triangles;
}

function collectMetrics(root, bytes) {
  const uniqueJoints = new Set(root.listSkins().flatMap(skin => skin.listJoints()));
  const maxMorphTargets = Math.max(0, ...root.listMeshes().flatMap(mesh =>
    mesh.listPrimitives().map(primitive => primitive.listTargets().length)));
  const totalMorphTargetSlots = root.listMeshes().reduce((sum, mesh) =>
    sum + mesh.listPrimitives().reduce((part, primitive) => part + primitive.listTargets().length, 0), 0);
  return {
    bytes: bytes.length,
    sha256: createHash('sha256').update(bytes).digest('hex'),
    triangles: countTriangles(root),
    meshes: root.listMeshes().length,
    skins: root.listSkins().length,
    uniqueJoints: uniqueJoints.size,
    maxMorphTargets,
    totalMorphTargetSlots,
    materials: root.listMaterials().length,
    textures: root.listTextures().length,
    textureBytes: root.listTextures().reduce((sum, texture) => sum + (texture.getImage()?.byteLength || 0), 0),
    animations: root.listAnimations().map(animation => ({
      name: animation.getName(),
      channels: animation.listChannels().length
    }))
  };
}

function assertWithinBudget(metrics) {
  const failures = [];
  if (metrics.bytes > BUDGET.maxBytes) failures.push(`file ${metrics.bytes} B > ${BUDGET.maxBytes} B`);
  if (metrics.triangles > BUDGET.maxTriangles) failures.push(`triangles ${metrics.triangles} > ${BUDGET.maxTriangles}`);
  if (metrics.meshes > BUDGET.maxMeshes) failures.push(`meshes ${metrics.meshes} > ${BUDGET.maxMeshes}`);
  if (metrics.skins > BUDGET.maxSkins) failures.push(`skins ${metrics.skins} > ${BUDGET.maxSkins}`);
  if (metrics.uniqueJoints > BUDGET.maxUniqueJoints) failures.push(`unique joints ${metrics.uniqueJoints} > ${BUDGET.maxUniqueJoints}`);
  if (metrics.maxMorphTargets < 15 || metrics.maxMorphTargets > BUDGET.maxMorphTargets) {
    failures.push(`morph targets per primitive ${metrics.maxMorphTargets} outside 15–${BUDGET.maxMorphTargets}`);
  }
  const names = new Set(metrics.animations.map(animation => animation.name));
  for (const name of REQUIRED_ANIMATIONS) if (!names.has(name)) failures.push(`required safe clip missing: ${name}`);
  for (const animation of metrics.animations) {
    if (!SAFE_ANIMATIONS.has(animation.name)) failures.push(`unapproved animation remained: ${animation.name}`);
  }
  if (failures.length) throw new Error('Optimized GLB failed admission checks: ' + failures.join('; '));
}

async function main() {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) {
    throw new Error('Usage: npm run optimize -- <input.glb> <output.glb>');
  }
  const inputPath = path.resolve(input);
  const outputPath = path.resolve(output);
  if (inputPath === outputPath) throw new Error('Input and output paths must be different.');
  const sourceBytes = await fs.readFile(inputPath);
  if (sourceBytes.toString('ascii', 0, 4) !== 'glTF' || sourceBytes.readUInt32LE(4) !== 2) {
    throw new Error('Input must be a binary glTF 2.0 (GLB) file.');
  }

  await MeshoptSimplifier.ready;
  const io = new NodeIO().registerExtensions([EXTTextureWebP, KHRMeshQuantization]);
  const document = await io.read(inputPath);
  const root = document.getRoot();
  if (!root.listSkins().length || !root.listMeshes().length) {
    throw new Error('Input must contain at least one skinned mesh.');
  }
  if (root.listBuffers().some(buffer => Boolean(buffer.getURI()))) {
    throw new Error('External buffer URIs are not accepted; input must be self-contained.');
  }
  if (root.listTextures().some(texture => !texture.getImage())) {
    throw new Error('Every texture must be embedded in the GLB.');
  }

  const originalAnimations = root.listAnimations().length;
  for (const animation of [...root.listAnimations()]) {
    if (!SAFE_ANIMATIONS.has(animation.getName())) animation.dispose();
  }
  const remainingNames = new Set(root.listAnimations().map(animation => animation.getName()));
  for (const name of REQUIRED_ANIMATIONS) {
    if (!remainingNames.has(name)) throw new Error(`Required neutral animation clip not found: ${name}`);
  }

  const stagePath = path.join(os.tmpdir(), `vp-character-stage-${process.pid}.glb`);
  let textureBytesBefore = 0;
  try {
    // Stage 1: remove unneeded animation data, simplify geometry and convert
    // source textures to a browser-friendly embedded format. Serializing and
    // reopening normalizes accessors before the quantization pass.
    await document.transform(
      dedup(),
      simplify({ simplifier: MeshoptSimplifier, ratio: 0.60, error: 0.008, lockBorder: true }),
      sparse({ ratio: 0.55 }),
      textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [1024, 1024], quality: 78, effort: 5 }),
      prune()
    );
    await io.write(stagePath, document);

    // Stage 2: quantize the reopened GLB, reduce texture dimensions, then
    // compact sparse accessors. Keep only the exact neutral clip allowlist.
    const optimizedDocument = await io.read(stagePath);
    const optimizedRoot = optimizedDocument.getRoot();
    await optimizedDocument.transform(
      resample(),
      quantize({
        quantizePosition: 12,
        quantizeNormal: 8,
        quantizeTexcoord: 10,
        quantizeWeight: 8,
        quantizeColor: 8,
        quantizeGeneric: 10,
        pattern: /^(POSITION|NORMAL|TEXCOORD|JOINTS|WEIGHTS|COLOR)(_|$)/,
        patternTargets: /^(POSITION|NORMAL)(_|$)/
      })
    );

    for (const texture of optimizedRoot.listTextures()) {
      const original = texture.getImage();
      if (!original) continue;
      textureBytesBefore += original.byteLength;
      const compressed = await sharp(Buffer.from(original))
        .resize({ width: 512, height: 512, fit: 'inside', withoutEnlargement: true })
        .webp({ quality: 68, effort: 6 })
        .toBuffer();
      texture.setImage(new Uint8Array(compressed)).setMimeType('image/webp');
    }

    optimizedDocument.createExtension(EXTTextureWebP).setRequired(true);
    optimizedDocument.createExtension(KHRMeshQuantization).setRequired(true);
    await optimizedDocument.transform(sparse({ ratio: 0.55 }), prune());
    await fs.mkdir(path.dirname(outputPath), { recursive: true });
    await io.write(outputPath, optimizedDocument);
  } finally {
    await fs.rm(stagePath, { force: true });
  }

  const verifiedBytes = await fs.readFile(outputPath);
  const verifiedDocument = await io.read(outputPath);
  const metrics = collectMetrics(verifiedDocument.getRoot(), verifiedBytes);
  assertWithinBudget(metrics);
  const sourceReport = {
    input: path.basename(inputPath),
    inputBytes: sourceBytes.length,
    inputSha256: createHash('sha256').update(sourceBytes).digest('hex'),
    originalAnimationCount: originalAnimations,
    output: path.basename(outputPath),
    optimizer: 'GLTF-Transform + MeshoptSimplifier + Sharp',
    safeAnimationAllowlist: [...SAFE_ANIMATIONS],
    textureBytesBefore,
    metrics,
    budget: BUDGET,
    extensionsRequired: ['KHR_mesh_quantization', 'EXT_texture_webp']
  };
  console.log(JSON.stringify(sourceReport, null, 2));
}

main().catch(error => {
  console.error('Character asset optimization failed:', error.message);
  process.exitCode = 1;
});
