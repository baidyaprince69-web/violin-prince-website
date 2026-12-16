# Violin Prince Multi-Library Visual Asset System

Catalogue version **1.4.0** registers 40 verified asset entries across 11 purpose-based libraries. The same deterministic picker searches across these libraries for every shot, then sends selected assets to a collision-aware placement pass.

## Libraries

| Library | Purpose |
|---|---|
| Character Library | Violin Prince identity, active presenter rig, expressions, authored poses and a separately tracked performance-source profile. |
| Musical Instrument Library | Violin, cello, piano, guitar, drums and violin-specific visual plates. |
| Audio Production Library | Studio, playback, synthesizer, microphone, turntable and waveform visuals. |
| Music Theory Library | Notes, melody and pitch structures. |
| Science and Research Library | Microscope, atom, DNA, magnifying glass and mechanical concepts. |
| Education and Learning Library | Books, ideas, explainers and teaching visuals. |
| Everyday Objects and Technology Library | Phone, laptop, camera and clock. |
| Nature, Places and Transport Library | Plants, houses and cars. |
| Mechanics and Machinery Library | Gears and motion systems. |
| Technical Visuals Library | Purpose-built transparent diagrams and anatomy plates. |
| Cinematic Stagecraft Library | Atmosphere and transition accents; decorative-only assets remain excluded from default semantic selection. |

The registry is additive: assets may belong to more than one library, and each library records the asset IDs it exposes. The catalogue validator checks both sides of that relationship, source paths, licences, renderer kinds, animation behaviours and the active character manifest.

## Character Library status

The active character entry is tied to the actual runtime bundle at `autopilot/engine/assets/characters/violin-prince-rig/character.json`, not just a moodboard/reference folder. Its current active profile exposes the registered presenter expressions and pose plates. The separate `violin-prince-performance` source, finger regions and instrument props are recorded as a performance profile that still requires its own runtime validation; the catalogue does not claim that source is already an approved interchangeable full-body character.

## Smart picker

`pick_visual_assets` performs one deterministic search across all registered libraries. It ranks verified concept matches, supports preferred libraries, excludes decorative-only assets by default, avoids reselecting object kinds already authored in a shot, selects the active character only when the director shows the presenter, and returns selected asset/library IDs, source and licence bindings, compatible movement behaviour, required-concept gaps, character profile metadata and a provenance record of which libraries were searched.

The renderer now uses the selected character library entry to resolve the runtime rig bundle. Selected vector objects, CC0 cutouts and local illustration plates are all routed into the scene; catalogue object selection is no longer only a report.

## Smart placer

`smart_place_visual_assets` provides deterministic, collision-aware layouts. The placement pass reserves the presenter silhouette and graphic area, accounts for objects already placed by the director, checks overlap between catalogue assets, and returns normalized positions plus any blocked placements. The renderer applies the resulting coordinates before producing the Motion project.

Images use top-left normalized coordinates; SVG vector objects use normalized centre coordinates. Presenter shots preferentially use the side safe areas. The placement report is recorded with each shot so blocked or partial placements are visible to CI and review tooling rather than silently hidden.

## Asset sourcing and provenance

- Repository-authored vector objects and plates are deterministic local renderers.
- Eight Mint cutouts are downloaded from their exact recorded source URLs and accepted only after SHA-256, format, dimensions and alpha-channel checks.
- No unverified third-party source is admitted automatically. Additional external libraries require exact source, licence and pinned identity evidence.

## Rendering limitations

Mint PNG cutouts are still images; motion animates their placement rather than internal pixels. The new science, education, everyday-technology, nature and transport objects are original animated vector props, not photorealistic 3D models. New library adapters can add richer sourced assets later without changing the picker's library-search contract.

A missing required concept remains an explicit asset gap. The engine must not substitute an unrelated decorative object.
