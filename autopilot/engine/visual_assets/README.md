# Violin Prince Multi-Library Visual Asset System

Catalogue version **1.5.0** registers **43 verified entries** across **11 purpose-based libraries**. One deterministic picker searches these libraries for each shot, then sends selected assets to a collision-aware placement pass.

## Libraries

| Library | Purpose |
|---|---|
| Character Library | Violin Prince's active presenter rig plus role-based supporting scientist, educator and musician characters. |
| Musical Instrument Library | Violin, cello, piano, guitar, drums and violin-specific visual plates. |
| Audio Production Library | Studio, playback, synthesizer, microphone, turntable and waveform visuals. |
| Music Theory Library | Notes, melody and pitch structures. |
| Science and Research Library | Microscope, atom, DNA, magnifying glass, mechanical concepts and scientist cast. |
| Education and Learning Library | Books, ideas, explainers, teaching visuals and educator cast. |
| Everyday Objects and Technology Library | Phone, laptop, camera and clock. |
| Nature, Places and Transport Library | Plants, houses and cars. |
| Mechanics and Machinery Library | Gears and motion systems. |
| Technical Visuals Library | Purpose-built transparent diagrams and anatomy plates. |
| Cinematic Stagecraft Library | Atmosphere and transition accents; decorative-only assets remain excluded from default semantic selection. |

The registry is additive: assets may belong to more than one library, and each library records the asset IDs it exposes. The validator checks both directions of that relationship, source paths, licences, renderer kinds, animation behaviours and the active character manifest.

## Character Library

The library distinguishes two different kinds of character assets:

- **Creator presenter:** `character.violin-prince` is bound to the actual articulated runtime bundle at `autopilot/engine/assets/characters/violin-prince-rig/character.json`. Its six expressions and six authored pose assets remain in the existing runtime. The separate full-body performance source is tracked as requiring its own runtime validation.
- **Supporting cast:** `character.scientist`, `character.educator` and `character.musician` are original vector characters built into the stagecraft renderer. They have safe, loopable whole-character movement and semantic role tags. They are supporting illustrative cast, not separate bone-articulated rigs and not replacements for the Violin Prince presenter.

A visible presenter shot explicitly selects the presenter role. Supporting characters are selected separately only when the shot's topic or narration matches their role tags; the picker does not substitute one for the other.

## Smart picker

`pick_visual_assets` performs one deterministic search across all registered libraries. It ranks verified concept matches, supports preferred libraries without making irrelevant assets eligible, excludes decorative-only assets by default, avoids reselecting objects already authored in a shot, and distinguishes the creator presenter from supporting cast. Each result includes asset/library IDs, source and licence bindings, compatible movement, role metadata, required-concept gaps and picker provenance.

The renderer stages the selected presenter bundle and routes selected supporting characters, vector props, CC0 cutouts and local illustration plates into the actual scene.

## Smart placer

`smart_place_visual_assets` provides deterministic, collision-aware layouts. The placement pass reserves the presenter silhouette and graphic area, accounts for objects already placed by the director, checks overlap between catalogue assets, and returns normalized positions plus any blocked placements. The renderer applies the resulting coordinates before producing the Motion project.

Images use top-left normalized coordinates; SVG vector objects and supporting characters use normalized centre coordinates. Presenter shots preferentially use side safe areas. Each shot records placement results so blocked or partial placements remain visible to validation rather than silently disappearing.

## External library evaluation

The source review considered the MIT-licensed Posecraft 2D character/animation project and its example character format, plus the CC0 2D pack index from Tiddybub. Those repositories contain reusable assets, but their existing character art is a different game/sprite style and their runtimes are not drop-in replacements for the current Violin Prince Motion pipeline. A separate CC0 Quaternius GLB example was also reviewed; it is a 3D asset and is not claimed to be rendered by this 2D pipeline. These are future adapter/source candidates, not silently imported production assets.

## Asset sourcing and provenance

- Repository-authored vector objects, supporting characters and plates are deterministic local renderers.
- Eight Mint cutouts are retrieved from exact recorded source URLs and accepted only after SHA-256, format, dimensions and alpha-channel validation.
- No unverified third-party source is admitted automatically. Additional external libraries require exact source, licence and pinned identity evidence.

## Rendering limitations

Mint PNG cutouts are still images; motion animates their placement rather than internal pixels. The science, education, everyday-technology, nature and transport props are original animated vector artwork, not photorealistic 3D models. Supporting cast currently uses whole-character vector motion, not detailed skeletal or facial animation. New character adapters can be added without changing the picker's role/library-search contract.

A missing required concept remains an explicit asset gap. The engine must not substitute an unrelated decorative object.
