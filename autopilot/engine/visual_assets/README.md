# Violin Prince Visual Asset Catalogue v1

This folder is the local source of truth for reusable characters, visual plates, stagecraft objects and animation behaviours.

## Current scope

- Reuses the approved Violin Prince reference directory.
- Registers the existing authored stagecraft objects and the currently supported motions.
- Registers existing deterministic local vector illustration modes.
- Registers character gestures already implemented by the animation engine.
- Excludes decorative geometry from automatic selection.
- Records source paths and licence evidence for every asset.
- Rejects unknown source kinds, stale renderer references and missing licence records.

No external asset pack is imported in v1. External assets remain blocked until the exact source and licence are recorded and reviewed.

## Picker contract

The Python function pick_visual_assets selects at most one visual plate and up to four compatible stagecraft objects, including eight pinned Mint CC0 transparent PNG cutouts. It returns selected asset IDs, render bindings, behaviour IDs and a provenance record.

Required concepts that are not represented by a verified catalogue asset are returned as asset_gaps. The caller must treat status=asset_gap as a blocked visual requirement; it must not fill the gap with an unrelated decorative object.

Example request fields:

- topic, narration, description
- shot_purpose
- required_concepts: concepts that must be represented
- concept_tags: supporting subject tags
- preferred_behaviors
- max_objects (1-4)
- include_character
- allow_decorative

## Important v1 limitation

Mint PNG cutouts are fetched lazily from the exact source URL into the isolated render project and accepted only after SHA-256, format, dimensions and alpha validation. The assets are still images; the existing seekable Motion stagecraft behaviours animate their placement. The catalogue continues to report missing technical cutaways such as a soundpost as asset gaps.
