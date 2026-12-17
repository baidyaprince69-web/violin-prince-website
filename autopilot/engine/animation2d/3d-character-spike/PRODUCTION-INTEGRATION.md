# Character Library integration with Motion and Autopilot

The 3D Character Library is integrated into the normal Motion builder as an optional, scene-level native HyperFrames sub-composition. The existing Stagecraft Object Library and 2D character path remain unchanged. A 3D scene is rendered on a transparent 720×1280 layer, with its own local GLB assets and a frame-accurate Three.js seek handler.

## Production scene contract

A project scene can select two supporting characters by semantic role:

```json
{
  "three_d_characters": {
    "purpose": "production",
    "left_role": "educator",
    "right_role": "musician"
  }
}
```

The builder calls the shared Character Library picker with `purpose="production"`, places the selected roles through the existing smart layout, packages the selected GLB assets locally, and mounts the result through `data-composition-src`. The 3D renderer is driven by HyperFrames `hf-seek`; no independent animation clock or nested browser frame is used.

## Non-publishable review preview

To exercise models still marked as candidates, a scene can opt into a review-only performance render:

```json
{
  "three_d_characters": {
    "purpose": "review",
    "left_role": "educator",
    "right_role": "musician",
    "performance_demo": true,
    "performance_events": "assets/performance-events/builtin-sampled-violin-arrangement.json"
  }
}
```

Build this only as a preview with the explicit `--allow-review-candidates` switch. The MIDI event sidecar is generated from the existing 24-second, 80 BPM arrangement in `autopilot/engine/violin_sampler.py`. It contains 24 note events and does not require an additional audio recording.

Review builds are marked in `motion-report.json` with `requires_non_publishable_review_export: true`. The production HyperFrames pipeline has a second fail-closed check and rejects any report with review-only 3D candidates. The scheduled publisher does not pass the review override.

## Current eligibility

`ara.adult-educator` and `ara.studio-violinist` remain `candidate`, `previewable: true`, and `production_selectable: false`. Therefore production-purpose role selection does not choose them. This is the existing complete-scene review status, not a new hand-specific approval form. The current violin and bow props are also review-only.

Once a Character Library entry and its required props are marked production-selectable through the existing full-scene review, the same `purpose: "production"` scene contract can select it without changing the renderer or adding another library.

## Compatibility

The first 3D adapter supports 720×1280 scenes. Projects without `three_d_characters` continue through the existing 2D character and Stagecraft Object Library pipeline without generating a 3D sub-composition.


## Master Director supporting-character preview

The Master Director plan may optionally include `supporting_character_scene` on an individual shot when a pair of supporting roles genuinely improves the scene:

```json
{
  "supporting_character_scene": {
    "left_role": "educator",
    "right_role": "musician",
    "musician_action": "violin_performance",
    "reason": "Show a second musician demonstrating the measured phrase."
  }
}
```

The current review catalog supplies the educator and musician roles. These are supporting characters alongside the existing Violin Prince presenter; they do not replace or alter the creator's original character rig.

When `musician_action` is `violin_performance`, the project compiler takes the shot-local beat grid and pitch events from the decoded creator recording. The 3D builder stages those events as a local, scene-scoped JSON file and passes them to the existing beat-synchronized bow and first-position fingering renderer. The event map must identify `creator_recording_pitch_analysis`, have confidence of at least 0.28, cover the scene duration, and contain at least four measured notes. Sampled/demo MIDI cannot satisfy this creator-recording requirement.

The educator can be shown with a listening/explaining musician scene without a violin performance. Performance bowing is never assumed from the musician role alone.

These 3D supporting-character scenes are for the Master Director's unpublished review export only. The manual render_procedural_director_preview.py route is the only route that passes allow_review_candidates=true. The shared HyperFrames renderer defaults to false and rejects the override when production_mode is true. The daily publisher has a separate plan-level guard and still rejects any review-only supporting-character request before rendering. The scheduled Director prompt is also given rendering_intent=scheduled_public_production and is instructed to omit this field. No public or scheduled output is enabled by this integration.

For a violin-performance shot, the compiler slices the creator-recording beat grid and note events to the shot's own start and duration, then normalizes them to the local 3D scene clock. The staged event map keeps the original recording source label, source-analysis provenance and confidence. A shot must contain at least two measured beats and four valid notes; the map must pass the confidence threshold. Events from sampled/demo MIDI are refused for creator-recording performances.

The system's existing violin sampler also has a registered 24-second Standard MIDI arrangement (80 BPM, 32 beats, 24 notes) and a matching event sidecar. When the base audio is explicitly labelled `sampled_violin_cc0` with `sampled_violin_arrangement_note_events`, the Director uses that exact built-in MIDI arrangement for supporting-musician bowing. It slices notes and beats into each shot's local clock, marks the source as `builtin_midi_arrangement`, and does not label it as creator-recording analysis. These short built-in phrase shots require at least two valid note events; creator-recording maps retain the four-note minimum. Unrelated or uploaded audio maps do not silently fall back to the built-in phrase.
