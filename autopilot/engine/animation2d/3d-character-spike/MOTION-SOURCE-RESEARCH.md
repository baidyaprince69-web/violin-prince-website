# Violin performance motion and prop-rig research

This is an evaluation note, not a production registration. The alternative
character and motion file have not been added to the Character Library or
production renderer.

## Best structural character candidate: Polyfork Seated String Player

Source page: https://polyfork.dev/asset/seated-string-player-base
Direct GLB: https://polyfork.dev/cdn/seated-string-player-base.glb
Technical review: downloaded from the published CDN on 2026-12-17.

Pinned file facts from that review:

- 2,200,384 bytes
- SHA-256: 4c100647dc0a1f285486b79fa1337ae0c1864da35cf887d9adc94d3063bd8c5d
- Git blob SHA-1: 005a9247fee0f796e58ce6beb7e7f3b6200e5f93
- 6,210 triangles, 8 meshes, 4 skins, 22 joints
- Existing clips: Idle, Walk and Run; no violin-performance clip

Unlike the current fused Mint musician mesh, this GLB exposes distinct hand-parented
prop groups:

- LeftHand -> attach-held-violin -> violin -> violin-body / violin-metal
- RightHand -> attach-held-bow -> string-bow -> bow-body / bow-mounts / grip

The node hierarchy makes the instrument and bow independently addressable and
causes them to follow their respective hands. The model's default GLB pose is
not a violin-playing pose; separate prop nodes alone do not establish bow-to-
string contact. Its included clips are general Idle/Walk/Run motions.

### Licence choice if the GLB is later committed

Polyfork offers its free mesh files under either its own licence or CC BY 4.0.
The Polyfork licence permits commercial use and modification without attribution
but prohibits redistribution of the GLB itself. For a copy stored in this public
GitHub repository, use the CC BY 4.0 option and keep this credit line with the
asset:

Seated string player by Polyfork — https://polyfork.dev/asset/seated-string-player-base — CC BY 4.0.

The source module (.mjs) has separate terms and is not needed for the GLB-based
Three.js renderer. Do not include the source module under the mesh's CC BY grant.

Licence details: https://polyfork.dev/licensing

## Best motion candidate: Mocai Playing Violin

Source page: https://mocai.ai/motions/playing-violin
Licence: https://mocai.ai/motions/licence

The published motion is a real-performance capture, 12.1 seconds long at
30 frames per second (364 frames). The page lists standard-body GLB/FBX/BVH
formats and a Mixamo-rig FBX export. A free account is required to download.

The Mocai Free Motion Licence v1 allows commercial use, edits, retargeting,
blending, looping and shipping the motion inside a finished video or app.
It does not allow redistribution or resale of the motion file as a standalone
asset or pack. Keep the motion file out of the public Character Library; it
may be used as an input to the renderer and embedded in finished outputs.

## Proposed integration sequence

1. Obtain the Mixamo-rig FBX export of the Playing Violin motion.
2. Inspect its exact bone names, hierarchy, rest pose, frame rate and root motion.
3. Compare the source skeleton against the Polyfork 22-joint Mixamo-named rig;
   do not assume that matching names alone prove matching axes or rest pose.
4. Retarget the clip to the Polyfork character while keeping attach-held-violin
   parented to LeftHand and attach-held-bow parented to RightHand.
5. Render six opposing stroke samples and verify the bow remains on the string
   region while the violin stays in the chin/shoulder grip.
6. Run deterministic forward/backward/repeated-seek tests and inspect the
   complete 720x1280 scene before marking the prop rig verified.

## Current decision

- Current Mint violinist remains registered as a review-only fallback, with
  prop_rig_review.status = not_verified.
- Polyfork is a researched alternative, not yet registered or promoted.
- Mocai is a candidate motion input, not downloaded or integrated.
- No production picker, daily batch, private voice or publishing workflow has
  been changed.


## Mixamo-to-Polyfork retarget harness

A review-only retarget helper is now available at src/mixamo-violin-retarget.mjs. It normalizes common FBX Mixamo bone-name prefixes/separators, validates the required 20 body joints on both rigs, selects the largest SkinnedMesh from a loaded FBX/GLB root, and converts an AnimationClip using Three.js SkeletonUtils.retargetClip. The caller must still select the Polyfork body skinned mesh and FBX source skinned mesh. It preserves the target armature and returns tracks named for target bones.

Synthetic regression tests cover name mapping, missing-bone rejection, retargeted arm/hand track output, seekability, FPS/trim validation and primary SkinnedMesh selection. These tests prove adapter mechanics only. They do not replace inspection of the actual Mocai FBX source rest pose, bone axes, and prop contact in a rendered scene.
