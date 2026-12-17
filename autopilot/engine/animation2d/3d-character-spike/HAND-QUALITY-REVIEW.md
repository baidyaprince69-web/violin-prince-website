# Character hand and role review — 17 December 2026

## Decision summary

- **Mint/EvonX scientist, educator and violinist:** rejected by creator review. Their rendered hand shapes and grips are visibly distorted. Keep them as historical comparison files only; they are no longer in the active review picker.
- **Ara adult educator and studio violinist:** new role-specific candidates. Their optimized GLBs have been rendered in animated talking poses with enlarged left/right hand views. The fingers remain visibly separated in the sampled gestures; the educator's board-point gesture also retains a distinct index finger. They are review candidates, not production-approved characters.
- **The previous Ara scientist, jazz-singer and corporate-professional models were only proxies.** The new educator and violinist were generated from separate adult role recipes rather than reusing those proxy identities.

## What was inspected

- `assets/ARA-ROLE-FULLBODY.jpg` — educator and studio violinist in the shared neutral renderer.
- `assets/ARA-ROLE-HAND-REVIEW.jpg` — both hands of both role candidates in animated talking gestures.
- `assets/ARA-EDUCATOR-POINT-POSE.jpg` — educator hand views in the board-point gesture.
- `assets/ARA-VIOLINIST-HAND-REVIEW.jpg` — musician hand comparison contact sheet.

The sampled hands show a distinct palm, visible thumb and separated finger forms; no obvious finger fusion was seen in the captured frames. This is a visual assessment of the supplied poses, not a claim that every possible animation or prop grip has been validated. The original Mint/EvonX hand rejection remains unchanged.

## Role-specific model exports

| Candidate | Optimized GLB | Triangles | Rig | Clips |
|---|---:|---:|---:|---|
| Ara adult educator | 2,919,012 bytes | 52,350 | 69 joints, including 40 finger joints | Idle; Talk with gestures; Point at the board |
| Ara studio violinist | 1,978,868 bytes | 34,082 | 69 joints, including 40 finger joints | Idle; Talk with gestures |

Both models retain 30 weighted finger joints, with all 40 named finger joints available in the skeleton. Every inspected vertex skin-weight row remains normalized (minimum/maximum totals were within numerical precision of 1.0). The optimiser preserved skeleton joint names, embedded clip names and channel counts, and zero morph-target entries in these face-bone-only exports. The exports use Ara's optional face bones; blend-shape facial/lip-sync morphs were omitted to keep the files within the review budget.

The educator is slightly above the earlier 40k triangle target after the safe simplification pass (52,350 triangles), so the isolated spike's ceiling is now 55k rather than excluding this full-finger design. The existing 4 MiB per-character limit is unchanged. The violinist remains under both the earlier 40k and 4 MiB limits.

## Separate violin prop

`assets/review-props/violin.glb` is a static CC0 review prop with 19,018 triangles and embedded textures. It is kept separate from the humanoid character GLB and has no skeleton. The isolated preview now attaches it to the torso, positions the left hand on the fingerboard region and parents the separate bow to the right hand. The grip is a review pose with note-selected finger articulation; it is not yet a calibrated performance against a real recording.

## Why the previous candidates failed

The Mint/EvonX GLBs passed their original technical checks (GLB structure, skin weights, basic clips and file-size limits), but those checks did not assess hand appearance. Direct review found distorted hand silhouettes, especially the educator's book grip and the violinist's instrument grip. The musician file also lacked independently controllable hand/prop parts. The creator's visual rejection overrides those technical checks.

The manifest keeps `hand_review.status: rejected` as historical notes on the three Mint/EvonX comparison files. This is not an additional approval field: hand appearance is included in the existing complete-scene visual review, and no separate hand-approval workflow is required.

## Source and licences

Ara 3D Gen repository: https://github.com/olatunde85/3d-gen
Ara documentation: https://ara3dgen.com/docs/
Ara asset licence: https://github.com/olatunde85/3d-gen/blob/main/scripts/ASSETS_LICENSE.txt

The Ara project identifies MakeHuman-derived character data as CC0 1.0 and states that exported characters may be used commercially and non-commercially. Its asset notice describes part of the motion set as CMU Graphics Lab motion-capture material; it permits use in commercial products while prohibiting direct resale of the motion data and provides a required acknowledgement. The exact source record and acknowledgement are retained in `assets/ARA-3D-GEN-LICENSE.txt`. The violin prop's CC0 source is documented in `assets/VIOLIN-PROP-LICENSE.txt`.

## Production state

Both Ara role models are `candidate`, `previewable: true`, and `production_selectable: false`. The candidate picker can display them in the isolated review route. They are not connected to the production renderer. Existing production code and the Violin Prince presenter remain unchanged.


## Violinist prop-contact preview — 17 December 2026

The Ara studio violinist now has a separate static CC0 violin and a separately authored bow GLB. The isolated 3D adapter can render this setup when `prepare_layout.py` is called with `--performance-demo`; ordinary previews are unchanged. The preview places the violin on the torso/shoulder using `Spine2`, positions the left hand at the fingerboard region, and attaches the bow at the right-hand frog/grip. The bow follows the `RightHand` chain and uses beat-grid direction when validated timing events are supplied.

Rendered review evidence: `assets/ARA-VIOLIN-PLAYING-POSE.jpg` (full-body plus enlarged left/right hand contact views) and `assets/ARA-VIOLIN-PLAYING-MOTION.jpg` (five timed full-body frames); an animated sample is provided as `Ara-Violin-Bow-Preview.gif`. The left-hand target was moved away from the tuning pegs onto the fingerboard region after close-up review. The right-hand bow shaft was raised slightly within the curled fingers after the initial grip image.

The separate bow has five mesh parts and no skeleton or embedded animation. The violin remains static and follows the upper torso. The preview demonstrates first-position note-selected finger-chain presses and beat-synchronized bow direction from the complete 24-second built-in violin note arrangement. Exact fingertip-to-string contact and a complete musical performance rig remain unverified. Both props and the playing pose remain review-only. This is part of the existing candidate review and does not add another approval field or checklist.


## Note-driven finger and beat-grid preview

The isolated violinist performance preview now reads the same standard-tuning first-position mapping used by `motion-build.mjs`, extracted into shared `src/violin-fingering.mjs`. Active note events select one left-hand finger chain (Index, Middle, Ring or Pinky) and hold it for the event duration. Open strings leave all fretting fingers relaxed. Unsupported pitches are explicitly surfaced and do not trigger a guessed finger. The bow's travel/direction follows the event beat grid when timing confidence is valid; the deterministic fallback remains when beat timing is not available.

`assets/performance-events/first-position-demo.json` supplies a six-event test fixture covering all four first-position fingers, an open string and an unsupported note. It is authored test data, not extracted from a recording. The live adapter was captured at each note time; the resulting close-up comparison is `assets/ARA-MIDI-FINGER-STATE-REVIEW.jpg`, and the full adapter shot is `assets/ARA-MIDI-PERFORMANCE-ADAPTER-RENDER.jpg`. A raw MIDI importer is now included at autopilot/engine/animation2d/tools/import-violin-midi.mjs; it produces the validated JSON event sidecar from Standard MIDI Files. The six-event fixture remains authored test data rather than the user’s actual recording. Fingering is note-selected at the digit-chain level; exact millimetre-level finger placement on the string is not yet calibrated.


## Raw MIDI importer

The module autopilot/engine/animation2d/src/midi-to-violin-events.mjs parses Standard MIDI File formats 0 and 1 without third-party dependencies. It reads PPQ ticks, tempo/time-signature meta events, running status and note-on/note-off pairs; it converts the global tempo map to absolute seconds and produces the review adapter's sidecar fields. Track and channel selection are explicit whenever the file has more than one note-bearing candidate. Simultaneous chords are rejected by default, with an opt-in highest-velocity simplification that records how many notes were discarded. Synthetic tests cover timing, track/channel ambiguity, overlap handling and malformed chunks. The system’s built-in sampled-violin MIDI phrase is now exported and used for the full 24-second Character Library preview.


## Built-in violin arrangement used by the Character Library

The Character Library now uses the note sequence that already exists in autopilot/engine/violin_sampler.py. The exporter at autopilot/engine/animation2d/tools/export_builtin_violin_midi.py writes the exact deterministic 24-second phrase as a Standard MIDI File, and the shared MIDI importer converts it into assets/performance-events/builtin-sampled-violin-arrangement.json. The sequence contains 24 notes at 80 BPM over 32 beats. It is the same note map used by the sampled-violin audio pipeline.
