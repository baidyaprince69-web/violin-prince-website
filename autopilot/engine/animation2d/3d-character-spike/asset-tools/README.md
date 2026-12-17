# Offline character GLB optimizer

This is a development-time preparation tool. It is not bundled into or imported by the production renderer.

## Run

```sh
npm install
npm run optimize -- input.glb output.glb
```

Requires Node.js 22 or newer. The direct dependencies are pinned in `package.json`.

## Processing contract

- Accepts only a self-contained GLB 2.0 file with embedded textures and at least one skinned mesh.
- Keeps only `Idle_Loop` and `Idle_Talking_Loop`. It fails if either required neutral clip is absent.
- Uses a two-stage optimization pipeline: geometry simplification and initial texture compression; then a second read/quantize/resize/write pass.
- Preserves facial morph targets; the output is rejected unless at least 15 and no more than 67 morph targets remain on a primitive.
- Converts embedded textures to WebP and declares `EXT_texture_webp` as required. Quantized attributes declare `KHR_mesh_quantization` as required.
- Reopens the final GLB and measures its bytes, triangles, mesh parts, skin bindings, unique joint nodes, morph targets and clip names.
- Fails closed above 4 MiB, 40,000 triangles, 12 mesh parts, 12 skin bindings or 96 unique joint nodes.

The checked sample reduced from 17,486,000 bytes to 2,248,552 bytes, 62,609 to 32,457 triangles, with 11 skinned mesh parts, 11 skin bindings sharing 53 unique joints, 67 morph target names per mesh and the two approved neutral clips. The sample was a generic person, not a reviewed role character; it is deliberately not part of the Character Library manifest.
