# Quaternius GLB rig fixture

This is an isolated technical fixture for the 3D character adapter spike. It is **not** registered in the production Character Library and must not be described as a finished scientist, educator, musician or Violin Prince model.

## Identity and provenance

- Original creator: Quaternius
- Original pack: [Universal Base Characters — Standard](https://quaternius.com/packs/universalbasecharacters.html)
- Free distribution: [Universal Base Characters on itch.io](https://quaternius.itch.io/universal-base-characters)
- Original source model: `Superhero_Male_FullBody`
- Licence: [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/)
- Verbatim licence notice: `assets/QUATERNIUS-LICENSE.txt`
- Standard archive SHA-256 recorded by the upstream asset preparation project: `fdbf1804c90dfc1ea03e992bff7da2dfd1a79318e13270a660180f9308455f40`
- Vendored source file: [programasweights/avatar — public/assets/character.glb](https://github.com/programasweights/avatar/blob/main/public/assets/character.glb)
- Upstream Git blob SHA-1: `b3fd79533fdb9fcedd077744f7e120920eb6cc97`
- Vendored file SHA-256: `d6f3b64cab629f6ddca9ba063811aeffd3663a8a4e49ade47cd9505dc2bbd70f`
- Vendored file size: 741,320 bytes
- Measured geometry: 14,318 triangles, 3 meshes and 65 joints

The GLB is an upstream-prepared, texture-free derivative of the Quaternius Standard model. Its mesh geometry, normals, skin weights, bone names and bind transforms are retained; its material is a matte jade material. The upstream preparation record and source hash are documented in the linked asset repository. Only the CC0 model asset and original Quaternius notice are reused here; no upstream application code is copied.

## Fixture inspection

The GLB 2.0 JSON declares three meshes, one material, one skin with 65 joints, 69 nodes and no embedded animation clips or external buffer/image URIs. This spike authors only neutral, deterministic supporting-character motion in project code: breathing, head/listening movement and small explanatory arm motion.

The file's Git blob SHA-1 is checked in the Node test against the exact vendored bytes. The test also parses the GLB header and verifies the skin, required bone names, geometry, material and closed dependency set.

## Use restrictions inside this repository

- Fixture only; do not expose it as a selectable production character.
- Do not replace or retarget the approved Violin Prince presenter rig.
- The two actors in the spike are independent clones of this same fixture to test the renderer and placement; they are not two distinct character designs.
- A role-appropriate visual model and human visual review are required before the Character Library can promote any external character.
