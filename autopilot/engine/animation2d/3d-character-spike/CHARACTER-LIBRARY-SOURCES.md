# Character Library source assessment — 17 December 2026

## Current direction

Ara 3D Gen is now the preferred authoring path for new role-specific review candidates. The Mint/EvonX scientist, educator and violinist files remain as historical comparison models only: their hands were rejected after direct visual review and they have been removed from the active role picker.

The live review manifest now contains two generated adult role designs: `ara.adult-educator` and `ara.studio-violinist`. They use separate reproducible `.ara-character.json` recipes and were exported as 65-bone Mixamo-compatible game rigs with finger chains, optional face bones and embedded neutral/talking/teaching clips. They are non-production candidates.

## New candidate measurements

| Candidate | File size | Triangles | Joints | Finger joints | Weighted finger joints |
|---|---:|---:|---:|---:|---:|
| Adult educator | 2.92 MB | 52,350 | 69 | 40 | 30 |
| Studio violinist | 1.98 MB | 34,082 | 69 | 40 | 30 |

Both exports passed the reusable optimizer's normalized skin-weight check. The original animation clip names, channel counts and per-clip finger target counts were identical before and after optimization. The current review budget is 4 MiB and 55,000 triangles per character; this accommodates the educator without changing the production renderer.

The models are generated with Ara 3D Gen 0.30.0 from the recipes under `assets/recipes/`. The Ara project identifies its MakeHuman-derived character data as CC0 1.0 and its source code as MIT. Its licensing notice says exported characters may be used in commercial and non-commercial work; the included motion library contains CMU-derived material and the required acknowledgement / no-direct-resale condition is recorded in `assets/ARA-3D-GEN-LICENSE.txt`.

## Instrument prop

A separate CC0 violin GLB is kept at `assets/review-props/violin.glb` as a static review prop. It is 1.94 MB, one mesh, three embedded textures and 19,018 triangles. It has no skeleton or clips. The isolated review adapter attaches it to the upper torso and aims the musician's left hand at the fingerboard region. A separate CC0 bow prop follows the right wrist. These attachments are review-only, not production registered. See `assets/VIOLIN-PROP-LICENSE.txt` and `PERFORMANCE-PROPS.json`.

## Visual review

The actual hand close-ups are in `assets/ARA-ROLE-HAND-REVIEW.jpg`; the educator's pointing gesture is in `assets/ARA-EDUCATOR-POINT-POSE.jpg`; the full-body comparison is in `assets/ARA-ROLE-FULLBODY.jpg`. The sampled talking and teaching poses show separated fingers and a distinct thumb; no obvious fusion was seen in these captured frames. This remains a normal candidate review, not a new standalone gate.

## Selection and production boundary

`character_picker.py` selects the new candidates by role or tags in the isolated review route. The two Mint/EvonX rejected samples stay in the manifest for historical comparison but are no longer in `review_candidate_ids`. The Ara candidates remain `status: candidate` and `production_selectable: false`. Production selection still uses the existing `status: reviewed`, `production_selectable: true` and approved complete-scene `visual_review` record. Hand appearance is included in that same visual review; no second hand-approval field is required.

The production catalog, production picker, Stagecraft renderer, publisher and Violin Prince presenter remain unchanged.


## Separate violin performance props

The musician candidate has an explicit `--performance-demo` path in the isolated adapter; default role previews remain unchanged. It has a separate CC0 violin prop (`assets/review-props/violin.glb`) and a separate original CC0 bow prop (`assets/review-props/bow.glb`). The reusable preview module attaches the violin to `Spine2`, the bow to `RightHand`, and aims the left wrist at the fingerboard. An optional validated beat/pitch-event JSON sidecar drives first-position finger selection and beat-synchronized bow direction. The included six-note event file is authored test data, not a real recording. See `PERFORMANCE-PROPS.json` for attachment transforms and limitations, and `HAND-QUALITY-REVIEW.md` for enlarged hand-contact renders. The bow is a 14,452-byte, five-mesh static GLB (140 triangles); the violin is a 1,938,668-byte static GLB. Neither prop is fused into the humanoid mesh.


The six-state MIDI event fixture and live adapter render are documented in `HAND-QUALITY-REVIEW.md`. Note events use the shared standard-tuning first-position map extracted to `autopilot/engine/animation2d/src/violin-fingering.mjs`; raw MIDI files can now be converted to that sidecar by the dependency-free Standard MIDI File importer; the six-event fixture remains synthetic test data.


### System violin MIDI source

The complete Character Library performance preview is driven by the existing note-event sequence in autopilot/engine/violin_sampler.py. The deterministic 24-second, 80 BPM phrase is exported as assets/performance-events/builtin-sampled-violin-arrangement.mid and imported to the matching JSON sidecar. This reuses the system's existing violin arrangement and avoids introducing a second melody source.
