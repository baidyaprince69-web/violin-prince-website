# Violinist prop-rig assessment

**Status: NOT VERIFIED — keep this character review-only.**

## Structural inventory

- GLB SHA-256: e7a5808ea6bc82decb7ddaddf22acac9ca8d85f4a2db98179ef58b1182e6e677
- Scene nodes: 26
- Meshes / primitives: 1 / 1
- Skins / joints: 1 / 24
- Named bow nodes: none
- Named violin/instrument nodes: none
- Separately named prop meshes: none

## Hand-joint weights

| Joint | Vertices with weight | At least 0.1 | At least 0.25 | At least 0.5 | Maximum vertex weight |
|---|---:|---:|---:|---:|---:|
| RightHand | 996 | 687 | 239 | 0 | 0.496 |
| LeftHand | 807 | 807 | 289 | 0 | 0.274 |
| RightHandTip | 0 | 0 | 0 | 0 | 0.000 |
| LeftHandTip | 0 | 0 | 0 | 0 | 0.000 |

## Why contact is not verified

The GLB contains one mesh and one primitive for the complete character. It does not expose separately named bow or violin nodes/meshes. Both hand-tip joints have no weighted vertices. The strongest per-vertex weight on RightHand is 0.496; on LeftHand it is 0.274.

This does not prove the bow or violin geometry is absent from the fused mesh. It means the file does not expose independently addressable props or reliable hand-tip attachment controls. The pixel-motion acceptance check measures visible changes inside the musician's bounding box; it is not proof that the bow remains in contact with the strings.

## Required before promotion

- Expose bow and violin as independent named objects or provide audited prop vertex groups.
- Provide reliable hand attachment controls with meaningful hand/finger weights.
- Verify bow-to-string contact and the supporting-hand grip across the rendered stroke cycle.

The violinist therefore remains status: candidate and production_selectable: false.
