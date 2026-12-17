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


## General finger-rigged humanoid optimizer

Use `npm run optimize-humanoid -- input.glb output.glb [simplify-ratio]` for a single-skin humanoid GLB with named five-finger chains and embedded finger-animation tracks. The optional ratio is from 0.5 to 1.0; use `1` for texture compression/quantization only, and lower values only after comparing the rendered hand poses.

This path preserves every embedded animation clip, all named skeleton joints and all morph-target counts. It verifies the 40 named finger joints, that at least 30 finger joints deform the mesh, each clip keeps its original finger-animation channel set (idle and body gestures may leave fingers still), and all decoded vertex skin-weight rows remain normalized. It then enforces the Character Library review budget of 4 MiB, 55,000 triangles, 12 meshes, 12 skins and 96 joints. It fails closed instead of dropping clips or silently accepting degraded rig data.

The optimizer is a development-time preparation tool, not part of the production renderer. Its output still needs actual front/side, portrait-composite and animated hand review; a numerical budget pass is not visual approval.
