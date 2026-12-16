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

The Python function pick_visual_assets selects at most one visual plate and up to four compatible stagecraft objects. It returns selected asset IDs, render bindings, behaviour IDs and a provenance record.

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

The picker is a tested selection layer, not yet an automatic renderer integration. It can select assets already implemented by the stagecraft and local illustration engines. It does not claim that unsupported items such as a soundpost cutaway, animated sound-wave propagation, a piano, or a cello already exist. Those need real assets and renderer behaviours before the catalogue can select them.
