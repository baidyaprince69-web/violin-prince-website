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

The 3D workflow renders the saved Violin Prince presenter-rig review project,
then places one real presenter frame at its native aspect ratio in the upper
panel of a 720x1280 portrait review canvas. The transparent 3D layer stages the
scientist in the left safe zone and the violinist in the right safe zone below
that panel, and captures six bow-cycle samples.

The review artifact checks relative scale, overlap, clipping, visible violin
and bow continuity, and the bow-hand sweep. A creator must still inspect the
uploaded snapshots; passing CI is not visual approval.

Both supporting characters remain review-only (status candidate,
production_selectable false). No production picker, upload schedule, voice,
or publishing workflow is changed.
