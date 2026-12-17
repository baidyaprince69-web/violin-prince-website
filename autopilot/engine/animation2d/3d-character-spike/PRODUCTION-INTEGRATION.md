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

These 3D supporting-character scenes are for the Master Director's unpublished review export only. The dedicated Master Director preview route explicitly enables review candidates; the daily publisher does not. The daily-pipeline scene guard still rejects any review-only 3D character report. No public or scheduled output is enabled by this integration.
