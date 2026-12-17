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


## Prop and hand-attachment readiness

A structural audit of the current violinist GLB finds one mesh and one primitive
for the complete character. It contains no separately named bow or violin node,
and no separately named bow or violin mesh. The bow and violin are therefore
not exposed as independently addressable objects. The hand-tip joints have no
vertex weights; the strongest per-vertex weights observed for the hand joints
are 0.496 on RightHand and 0.274 on LeftHand.

These facts do not prove that bow or violin geometry is absent from the fused
mesh. They do mean the current file does not expose independent prop objects
or strong hand-tip attachment controls. The pixel-motion acceptance gate
measures visible changes inside the musician's bounding box; it is not proof
of bow-to-string contact.

The library record is explicitly marked prop_rig_review.status =
not_verified. Promotion to reviewed/production status is blocked until
separate prop geometry or audited prop vertex groups, reliable hand
attachment, and rendered contact across the bow cycle are verified. See
PROP-RIG-ASSESSMENT.md and PROP-RIG-ASSESSMENT.json for measurements.


## Alternative route under evaluation

The separate-prop Polyfork Seated String Player and the Mocai Playing Violin
capture are documented in MOTION-SOURCE-RESEARCH.md. The Polyfork character's
Mixamo-named rig and hand-parented prop groups could provide a better attachment
base; the Mocai Mixamo export could provide the playing motion. Neither is
integrated yet. The Mixamo animation file must be inspected and retargeted, and
bow-to-string contact must be verified in the actual render before promotion.
