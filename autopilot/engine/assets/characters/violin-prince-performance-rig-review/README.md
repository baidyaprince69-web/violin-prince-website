# Violin Prince — Full-body performance rig review

This is an isolated **blueprint and asset-integrity milestone** built from the
20 approved cutouts produced from the exact Gemini-generated parts sheet.

## What is included

- `performance-rig-spec.json` — proposed full-body hierarchy, instrument group,
  hand-grip attachment points, alternate hand/prop variants and renderer gaps.
- `validate_performance_rig.py` — checks all 20 transparent PNGs against the
  approved cutout manifest, validates paths, dimensions, alpha channels, parent
  links and hierarchy cycles.
- `test_performance_rig_spec.py` — offline tests for the blueprint contract.

## Source and pose policy

The Gemini image remains the **only pixel source** for the separated layers.
`MAIN MAIN.png` is recorded as a positional pose reference only; none of its
pixels are copied into these cutouts.

## Important status

This milestone is **not an assembled character rig**. It intentionally does
not invent assembled coordinates or joint pivots from the cutout sheet's
scattered source positions. The next stage is to calibrate the body layout and
joint anchors against the full-body violin-playing reference, produce an
assembled still, then extend the animation hierarchy for hips, legs, violin and
bow attachments behind an opt-in review feature.

The current Motion renderer supports the existing upper-body torso/head/arm
hierarchy. It does not yet implement pelvis/leg chains or prop attachment
constraints. This review folder does not replace or modify the existing
`violin-prince-rig`, daily presenter, publishing workflow, or `main` branch.

**Publishing is disabled. Production approval is false.**
