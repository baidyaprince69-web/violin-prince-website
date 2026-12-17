# Violinist bowing and presenter-composite review

This is an isolated first-pass animation test. It does not promote the violinist
to the production picker or modify the production renderer.

## Verified rig contract

The imported musician GLB contains a single skinned mesh and a 24-joint skin.
The adapter checks the named joints RightUpperArm, RightLowerArm, RightHand,
LeftUpperArm, LeftLowerArm, LeftHand, and Chest before enabling its procedural
bow pose.

## Motion approach

The bow controller samples absolute composition time. A restrained 1.18-second
stroke cycle changes the bow arm while leaving the instrument-supporting arm
at its authored grip. It is deterministic under forward, backward, and repeated
seeks. This is a review prototype, not a final performance rig. The current
model still has no facial morph targets or lip-sync.

## Combined visual evidence

The 3D workflow builds a 720x1280 portrait stage from the approved full-body
Violin Prince reference artwork. Its baked-in checkerboard is removed with a
border-connected colour mask, and the full figure, violin and bow are centred
without stretching. The scientist and violinist occupy the left and right safe
zones at a larger scale, so the composition reads as one cast rather than an
upper presenter panel over a separated lower row.

The six bow-cycle snapshots are checked in pixel space inside the violinist's
placement box. At least three samples must differ from the baseline by 900 or
more pixels, in addition to deterministic joint tests. The uploaded images
still require visual inspection; measurable motion alone is not proof of a
convincing performance.

Both supporting characters remain review-only (status candidate,
production_selectable false). No production picker, upload schedule, voice,
or publishing workflow is changed.
