# External Visual Asset and Motion Source Audit

**Audit date:** 2026-12-16  
**Scope:** Reusable musical-instrument artwork/models, motion-effect libraries, animation systems, licences, and compatibility with the existing Autopilot renderer.  
**Status:** Research and compatibility review only. No third-party asset files have been downloaded or added to the production renderer.

## Executive decision

Prioritise an individual-model evaluation of **Mint's CC0 musical-instrument collection** and a quality comparison against **Vinish.Dev's detailed CC BY 4.0 models**. Use **Flair** as the first motion-library compatibility candidate. Keep the current Motion + HyperFrames production renderer; do not replace it with Remotion, Blender, Rive, or a separate video pipeline.

No source is approved for production merely because its landing page advertises a licence. Individual files, licence evidence, model structure, render quality, and deterministic frame seeking must pass the checks below.

## 1. Instrument and object sources

| Source | Publicly stated contents and formats | Licence | Audit decision |
|---|---|---|---|
| [Mint — Musical Instruments and Audio Gear](https://mint.gg/free-3d-models/collection/musical-instruments-and-audio-gear) | 84 downloadable GLB models: 68 realistic, 12 stylised, 4 low-poly. The collection lists violin, cello, grand/digital/upright pianos, acoustic/classical/electric/bass guitars, drums, harp, brass/woodwinds, microphones, speakers, headphones, turntables and studio equipment. Approx. 8,912–19,988 triangles per model; typical files around 1–3 MB. | The collection page states CC0 1.0 for all 84 models, commercial use, no attribution, individual download without an account. Bulk ZIP packs are paid; do not purchase or depend on them. | **Primary broad-source candidate.** Download selected models individually. Prefer a consistent style family; do not mix realistic, stylised and low-poly assets in one shot without an intentional art direction. Verify the exact individual model page and embedded file metadata before acceptance. |
| [Vinish.Dev — Musical Instruments](https://vinish.dev/free-3d-models/musical-instruments) | 14 models, including violin + bow, cello, grand piano, keyboard, drum kit, acoustic/electric/bass guitars, brass and studio objects. GLB/glTF, with OBJ/STL exports. Violin and cello have detailed modeled construction. The grand piano includes separate Lid and Lid_Prop nodes and an Open_Lid animation clip. | CC BY 4.0. Commercial use and modification are allowed, with credit. The model metadata and ZIP include credit details. | **Quality/animation benchmark.** Strong option for detailed hero instruments and the animated piano-lid demonstration. Keep the supplied attribution and mark modified files. |
| [Sam Meese — Simple Instruments](https://sammeese.itch.io/simple-instruments-assets) | Small 993 KB pack containing cello, cello bow, violin, violin bow, drum, harp, whistle and seed-pod shaker. OBJ and GLB with textures and a Blender file. | CC0 1.0. | **Lightweight backup.** Useful when small file size or simple geometry matters. The creator tags the pack low-poly/simple, so visually review it before using it in premium shots. |
| [FreeSVG — Music Instruments](https://freesvg.org/collections/music-instruments) | 332 SVG/PNG illustrations in a mixed collection, including instrument silhouettes and violin art. | The collection is marked CC0/public domain. | **2D/diagram source.** Curate individual files only. Quality, detail and style vary; do not use the whole collection without visual review. |
| [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Violin_soundpost.jpg) | Technical and photographic references, including a soundpost image. | Licence varies by file; the cited soundpost file is marked public domain. | **Reference/educational source.** Check each file's own licence and provenance; not a coherent animated object library. |

### Candidate model shortlist for the first inspection

1. Mint realistic Violin, Cello, Grand Piano, Acoustic Guitar, Drum Kit, Studio Condenser Microphone and Studio Monitor Speaker.
2. Mint stylised Cartoon Violin, Cartoon Cello and Cartoon Piano only if that collection proves visually coherent and appropriate for the channel.
3. Vinish.Dev Violin and Grand Piano for the detailed geometry/animation benchmark.
4. Sam Meese Violin, Cello and Harp as low-poly alternatives, not as the default visual style.

The candidate shortlist is not an approval to download or publish the models. First inspect the individual pages, GLB contents, textures, node hierarchy, animation clips, file sizes and licence metadata.

## 2. Motion and animation sources

| Source | Publicly documented capability | Licence / runtime | Audit decision |
|---|---|---|---|
| [Flair](https://github.com/Pixerate/flair) · [live gallery](https://pixerate.github.io/flair/) · [npm](https://www.npmjs.com/package/@pixerate/flair) | The project README describes a catalogue of 824 effects, including 240 animated SVG effects, 549 WebGL shader effects, motion primitives, camera moves, transitions and shape morphs. It exposes timestamp-based SVG frame generation and Node export for SVG, PNG frames, MP4/WebM and other formats. | MIT. Current npm page reports version 0.173.1. Node export uses headless Chrome and FFmpeg. | **First motion candidate to smoke-test.** Best documented fit for deterministic SVG/frame output. Test only a small subset; do not import the entire effect catalogue into production blindly. |
| [Opus Motion Library](https://github.com/GovinduSasanka/opus-motion-library) · [gallery](https://govindusasanka.github.io/opus-motion-library/) | README describes 616 parameterised motions, 97 transitions, 148 styles and 33 recipes, plus a sample film. | MIT, but its main setup is Remotion 4 / React 19 / Node 20+ / FFmpeg. | **Secondary reference/source.** Valuable for motion-design patterns and possibly isolated components. Not the preferred runtime because it introduces a separate Remotion-based composition stack. |
| [LottieFiles](https://lottiefiles.com/) | Individual ready-made animated SVG/Lottie files; music-themed equalizers, waves and spectrum graphics are available. | Free files use the Lottie Simple License. Commercial use and modification are allowed, but redistributed/modified files retain that licence; the licence prohibits collecting files to build a similar or competing service. | **Selective individual use only.** Do not bulk-download or mirror the animation library into this repository. Record each asset's licence and preserve the licence with any distributed derivative. |
| [OpenBone](https://github.com/UXCentury/open-bone) | Open-source 2D skeletal rigging, weighted meshes, inverse kinematics, physics, audio timeline, lip-sync and multi-runtime export. | MIT. | **Optional authoring tool, not an asset source.** Not needed for the first visual-library integration. |
| [Rigby2D](https://github.com/jaisurya-dev-art/rigby2d) | Open-source 2D skeletal editor, AutoRig, meshes/IK, film export and multiple runtimes; public beta. | Repository states MIT OR Apache-2.0. | **Optional alternative editor.** Do not add alongside OpenBone or replace the existing renderer without a specific need. |
| [Phase-viz](https://github.com/7g3n/phase-viz) | Open-source audio-reactive 3D visualiser using Three.js/WebGL/Web Audio with browser MP4 export. | MIT. | **Technique/reference source.** Potentially useful for audio-reactive backgrounds, but not the primary reusable instrument library. |

### Lottie usage boundary

The Lottie Simple License permits commercial use and modification of free public animations, but redistributed files/derivatives remain under that same licence and the licence prohibits collecting the files to replicate or develop a similar/competing service. Therefore, only individually selected animations should be considered for use inside completed videos; do not make a downloadable Lottie mirror or bulk repository of these files.

## 3. Existing production renderer compatibility

Repository code inspected on 2026-12-16:

- `autopilot/engine/animation2d/package.json`: Node.js >=22; currently pins `hyperframes@0.9.58` and `motion@14.14.0`.
- `autopilot/engine/animation2d/src/stagecraft.mjs`: builds inline SVG and currently supports ten object kinds (`orb`, `spark`, `leaf`, `light_streak`, `music_note`, `gear`, `ring`, `comet`, `particle`, `violin`) with ten transform-style motions.
- `autopilot/engine/animation2d/src/motion-build.mjs` and `player.mjs`: sample Motion keyframes at build time and use paused native WAAPI animations for HyperFrames' frame seeking.
- `autopilot/engine/hyperframes_pipeline.py`: the procedural 2D director path calls the procedural project builder and explicitly refuses `shot_images` or `layer_assets`; the current procedural composition is not a general GLB/PNG asset loader.
- `autopilot/engine/director_shot_renderer.py`: the legacy layered-image path verifies image assets, but this is a different input mode from the procedural 2D path.

### Compatibility conclusions

**GLB instruments:** They cannot currently be dropped directly into the stagecraft catalogue. They require a 3D scene layer or an explicit conversion/overlay stage. The lowest-disruption candidate is to load a selected GLB with Three.js/GLTFLoader inside the existing seekable HyperFrames HTML composition. For frame-perfect output, expose deterministic time seeking (for example, setting a GLTF AnimationMixer to an exact time) and render before capture. Test Chromium software-WebGL in GitHub Actions; do not assume it works until the test passes. A static screenshot/PNG conversion is a fallback, not a substitute for validating animated GLB clips.

**Flair SVG effects:** Its timestamp-based vector/frame API is a better initial fit. Test whether its output can be sampled or exported as a transparent overlay at the exact project frame rate and composited by the existing HyperFrames page. Prefer an SVG/frame integration over introducing a second video renderer.

**Opus Motion:** Do not install its full Remotion runtime into the production pipeline at this stage. Treat it as an optional source of individually reviewed motion snippets or design references.

**LottieFiles:** Do not import or mirror a collection. Use only individually selected files after verifying their individual license page and the Simple License restrictions.

## 4. Required compatibility test gates

No third-party asset becomes production-selectable until these gates pass:

1. **Source provenance:** exact individual source page, creator, model/asset name, direct format, licence name and URL, attribution text (if needed), modification status and a stored source record.
2. **File inspection:** valid GLB/glTF or SVG; expected textures and materials; no missing external dependencies; reasonable file size; node names/parts and animation clips recorded; visually review orientation, scale, camera framing and quality.
3. **Style review:** choose one coherent source/style family for a given video. Reject unrelated low-poly/cartoon/realistic mixtures unless the shot intentionally calls for a contrast.
4. **Frame determinism:** same input and requested timestamp produce the same frame; exact animation seek; no dependence on wall-clock timers or random runtime state.
5. **CI render test:** headless render in GitHub Actions, including software-WebGL where relevant; verify transparency, dimensions, FPS, no missing textures, and FFmpeg/ffprobe output.
6. **Production isolation:** test through a manual/non-publishing workflow first. Do not alter upload scheduling, publishing, private voice, or the current daily production route during evaluation.
7. **Catalogue registration:** only after passing the preceding gates, register the local asset path, source provenance, verified licence, semantic tags, supported animation IDs and preview evidence in `catalog.v1.json`.

## 5. Recommended next actions

1. Download and inspect only a small representative sample: Mint Violin, Cello and Grand Piano; compare Vinish.Dev Violin and Grand Piano; optionally inspect Sam Meese Violin as the lightweight alternative.
2. Run one offline GLB/Three.js headless rendering spike inside the existing HyperFrames seek model. Keep it isolated and manual. If WebGL capture or deterministic seeking fails, stop before integrating a broader GLB library.
3. Run a Flair smoke test using one animated SVG effect and one transparent overlay effect, exporting at 720x1280 and 25 fps. Compare deterministic frames and performance with current stagecraft output.
4. Choose the winning source(s) based on actual rendered previews, not catalogue size or marketing claims.
5. Only then connect the external-asset selection result from the visual picker to the renderer, with tests and a guarded manual preview workflow.

## Source links

- Mint collection: https://mint.gg/free-3d-models/collection/musical-instruments-and-audio-gear
- Mint category catalogue: https://mint.gg/free-3d-models/category/music
- Vinish.Dev models and licence: https://vinish.dev/free-3d-models/musical-instruments
- Sam Meese pack and CC0: https://sammeese.itch.io/simple-instruments-assets
- FreeSVG collection: https://freesvg.org/collections/music-instruments
- Flair source, MIT: https://github.com/Pixerate/flair
- Flair npm package: https://www.npmjs.com/package/@pixerate/flair
- Opus Motion Library: https://github.com/GovinduSasanka/opus-motion-library
- Lottie Simple License: https://lottiefiles.com/page/license
- OpenBone: https://github.com/UXCentury/open-bone
- Rigby2D: https://github.com/jaisurya-dev-art/rigby2d
- Phase-viz: https://github.com/7g3n/phase-viz
- HyperFrames frame capture package: https://www.npmjs.com/package/@hyperframes/engine


## 6. Additional 2D cutout and SVG discoveries (2026-12-16 follow-up)

These sources may be a lower-friction route than GLB for shots that only need a 2D instrument plate.

| Source | Coverage and format | Licence / restrictions | Audit decision |
|---|---|---|---|
| [Mint transparent music/audio renders](https://mint.gg/free-3d-models/png/collection/music-and-audio) | 33 transparent 1200×1200 renders. 23 are instruments: acoustic guitar, banjo, bass guitar, cello, clarinet, concert harp, conga/djembe/drum kit, electric guitar, grand piano, harmonica, mandolin, marimba, snare, synth keyboard, timpani, trombone, trumpet, ukulele, upright piano, violin and xylophone. 10 are audio/electronics including speakers, DJ controller, amplifier and studio condenser microphone. PNGs have a real alpha channel. | CC0 1.0. Commercial use, modification and redistribution allowed without attribution. Each PNG is generated from a linked published GLB. | **Best immediate 2D cutout candidate.** The transparent PNGs can be evaluated without a GLB loader. They still need visual/style review and an explicit supported image-layer route; the current procedural Director route does not accept arbitrary image layers directly. |
| [FreeSVG — Music Instruments](https://freesvg.org/collections/music-instruments) | 332 SVG/PNG illustrations, including violin silhouettes, violin drawings and other instruments. | CC0 / public domain. Commercial use and modification allowed. | **Strong 2D vector pool.** Search and curate individual pieces; the collection has mixed visual styles and quality. |
| [IconHub — Orchestral Musical Instrument pack](https://iconhub.com/packs/orchestral-musical-instrument) | 24 consistent lineal-colour stickers in SVG, PNG and React formats; includes violin, piano, harp, guitar, tambourine, flute, banjo, brass and percussion. Full-pack download needs a free verified account. | IconHub's own royalty-free terms permit use in video and commercial projects without attribution, but forbid redistribution as standalone files/packs and bulk scraping. | **Useful for small secondary icons and diagrams**, not realistic hero instruments. Do not mirror the set in the repository as a reusable public asset pack. |
| [InfySVG — Musical Instruments](https://infysvg.com/free-svg/instrument) | 214 instrument SVG designs and transparent PNG cutouts; catalogue includes violin, cello, piano, violin-with-bow, guitar, harp, sitar, tabla, flute, trumpet and percussion. | Free for personal and commercial use, no attribution. No resale or redistribution of source files as files/bundles; no logo/trademark use. | **Useful source for individual diagram components**, subject to visual selection. Do not redistribute source vector files as a library. |
| [Plotcaster — Musical Instrument SVG](https://www.plotcaster.com/svg/musical-instruments/) | 25 proportion-based SVG designs: violin with bow, brass, woodwinds, string instruments, percussion, line art, engraving, stained-glass and a band set. | Free personal and commercial use; cannot resell or share source files or bundles. | **Potential detailed line-art source.** Useful for educational diagrams but inspect the exact style and file layers before selection. |
| [itch.io — CC0 + Music asset search](https://itch.io/game-assets/free/tag-cc0/tag-music) | Search index reports 36 results tagged both CC0 and Music; content types include sprites, backgrounds, icons and 2D/3D assets. | The CC0 tag describes the public-domain permission, but each actual pack still needs its own file and licence check. | **Discovery index only.** Search individual assets; do not assume all 36 are instrument assets. |

### Consequence for renderer choice

Do not force every shot through a new 3D pipeline. The best source format depends on the shot:

- **Transparent PNG cutouts:** best for a quick hero instrument, instrument family lineup, static prop with parallax, or layered explainer. They need transparent-image compositing, not a GLB renderer.
- **SVG drawings:** best for flat technical diagrams, silhouettes, simplified labels and line-draw animations.
- **GLB models:** best for orbit/turntable shots, camera moves, spatial placement, or assets with genuine model-level animation clips.
- **Flair or current Motion/HyperFrames SVG animations:** best for animated vectors, transitions, callouts, waveform/spectrum motion and background treatments.

The new candidates do not invalidate the earlier recommendation to test Flair; they add a much simpler candidate image path that should be considered before adopting Three.js for every instrument shot.

## 7. Additional source exclusions and caveats

- [HeadJams](https://github.com/marx1980/HeadJams) contains a custom SVG violin drawing function, but its repository listing has no declared licence file or repository licence metadata. It is not cleared for reuse.
- [Neothesia](https://github.com/PolyMeilex/Neothesia) is a substantial MIDI/piano visualiser project, but its repository is GPL-3.0. Use it as a reference for piano-roll visualisation only; do not import its code or assume its bundled content is suitable for the project's current licence policy.
- Sketchfab search results for violin models often use CC BY or other model-specific terms; check the model page rather than treating a downloadable model as CC0.
- [Smithsonian Open Access 3D dataset](https://huggingface.co/datasets/hugging-3d/smithsonian-open-access-3d) includes thousands of CC0 GLB scans, but its documented holdings are mostly museum natural-history/cultural objects, not a focused musical-instrument pack. It is a secondary search source, not a first-choice source for this project.

## 8. Revised next-step order

1. Compare the **Mint transparent violin, cello, grand piano, harp, drum kit and studio microphone PNGs** visually; these are the simplest route to test and avoid the 3D runtime question for ordinary hero shots.
2. Compare a small **FreeSVG** violin and instrument SVG shortlist for diagrams.
3. Use **Vinish.Dev's GLB violin/piano** only when a shot needs the detailed object to rotate or use the piano-lid animation.
4. Smoke-test **Flair** for transparent, timestamped SVG effects.
5. Only if the first three formats cannot meet a shot, test a Three.js GLB overlay in HyperFrames.

No new assets or runtime dependencies have been downloaded or installed as part of this follow-up audit.


## 9. Character animation and audio-reactive visualizer follow-up

### Humanoid animation libraries

| Source | What it supplies | Licence / access | Fit for Violin Prince |
|---|---|---|---|
| [Quaternius Universal Animation Library](https://quaternius.itch.io/universal-animation-library) | 120+ humanoid animations on a universal retarget-friendly skeleton, covering locomotion, emotes, swimming/crawling, sitting, and other movements. The free Standard download is 15 MB; the Pro and Source tiers are paid. | CC0 1.0. The standard pack is name-your-own-price with a $0 option. | **Potential future 3D motion source only.** The existing Violin Prince presenter is a 2D cutout/part rig, so these GLB/FBX/Blender humanoid clips are not drop-in animation data for it. They must not replace the approved character identity. |
| [Cinevva Character Animation Library](https://app.cinevva.com/tools/animations) | Browser tool exposes 260 Quaternius CC0 motion clips and 99 MakeHuman Community CC0 poses. It retargets selected clips to an uploaded humanoid GLB/FBX and exports one GLB. | CC0 motion clips and poses; local preview/retarget/export is stated to be free with no sign-in. Custom prompted-motion generation uses credits. | **Useful for a later 3D Violin Prince model**, provided we create/obtain a matching rigged humanoid model. It does not animate the current separated 2D PNG character. Do not import its proprietary `@cinevva/rt` runtime; the platform documentation says it is not licensed for third-party use. |
| [MakeHuman Community poses](https://static.makehumancommunity.org/assets/assetpacks/index.html) | Community pose asset packs include sitting, sports, standing, and dramatic/fantasy poses. | Listed pose packs use CC0. Other asset categories have their own licence; check each pack. | Secondary 3D humanoid pose source only. |
| [Tiddybub/2d-assets](https://github.com/Tiddybub/2d-assets) | Curated GitHub catalogue of 1,101 CC0 packs, including 29 character packs and 21 effects packs. Each pack has its original files and a SOURCE.md. | Repository states all archived assets are CC0; verify each pack's source file before importing. | Broad discovery source, but the catalogue is mostly game art. No curated music-instrument family was identified, and generic characters should not replace the Violin Prince character. |
| [RGS Dev — Modular Animated Vector Characters](https://rgsdev.itch.io/free-cc0-modular-animated-vector-characters-2d) | 8 pre-made characters, separated body parts, plus idle, walk, roll, jump, hit and death motions. | CC0. A 69 MB downloadable pack. | Technically 2D, but it is a generic white modular fantasy-character pack with a different style. **Not a character-library candidate for the channel identity.** Keep only as an example of a modular sprite rig format. |

### Audio-reactive visualizer repositories

| Project | Publicly documented capability | Confirmed licence | Audit decision |
|---|---|---|---|
| [Phase-viz](https://github.com/7g3n/phase-viz) | Three.js/WebGL visualiser with 3D, waveform and image-FX modes, browser audio analysis, visual presets, and MP4 export through WebCodecs with an FFmpeg.wasm fallback. | MIT (repository LICENSE verified). | **Strong reference / possible overlay candidate.** It is a full React 19 + Three.js application with its own export engine and WebGL requirements; do not replace HyperFrames with it. |
| [Cymatic](https://github.com/coreyepstein/cymatic) | WebGPU/WebGL visualiser library with 12 cinematic presets, a live gallery, audio analysis, and offline frame-perfect music-video export. | MIT (repository LICENSE and package.json verified). | **Worth a focused evaluation** for selected audio-reactive overlays and presets. It is a full TypeScript/pnpm monorepo, so test its offline frame API and output compatibility before adopting any package. |
| [Fluid Music Visualizer](https://github.com/oliver-kopcik/fluid-music-visualizer) | Fluid simulation driven by audio analysis; README describes deterministic frame-accurate export, seeded random streams, fixed timestep and reproducibility tests. | MIT (repository LICENSE verified, including notice for Pavel Dobryakov's upstream MIT fluid simulation). | **Useful technique/reference project.** Very strong determinism idea and rich musical colour/flow visuals, but it produces a particular abstract fluid visual rather than reusable instruments. It has very little adoption, so treat it as an isolated research project. |
| [Fosfora](https://github.com/kevinraymond/fosfora) | Native VJ/audio-reactive visualizer with 58 effects, an eight-layer stack, GPU shaders and MIDI/OSC controls. | Apache-2.0 repository metadata; read subcomponent notices before reuse. | **Inspiration only.** A real-time native VJ application is not a direct headless HyperFrames component. |
| [PulseForge](https://github.com/TheAwaken1/PulseForge) | Described as a local audio-visualizer editor with PixiJS layered graphics and frame-perfect MP4 exports. | The README claims MIT, but the repository has no root LICENSE file and GitHub returns no SPDX licence. | **Do not import until the licence is clarified.** Interesting features, but not cleared for reuse. |
| [Neothesia](https://github.com/PolyMeilex/Neothesia) | MIDI/piano-roll visualiser application. | GPL-3.0. | **Reference only.** Do not import its code into this project under the current licence policy. |

### Further character-source observations

- [Free Game Dev Assets — Characters](https://tmhsdigital.github.io/Free-Game-Dev-Assets/category/characters/) is a useful index for CC0 rigged 3D characters (KayKit, Kenney, MakeHuman and Quaternius among others). It is not a reason to replace our owned presenter.
- [KayKit Skeletons](https://tyrbo.ai/free-game-assets/kaykit-character-pack-skeletons) are four low-poly rigs with 95 shared CC0 animations, but the characters are fantasy skeletons; not appropriate for Violin Prince's artist identity.
- [Kenney Animated Characters](https://kenney.nl/assets/animated-characters) are CC0 generic low-poly people. They can serve as non-presenter background crowd elements only after visual approval; they are not a Violin Prince replacement.
- [Rive's character-animation runtime](https://rive.app/use-cases/character-animation) is MIT and has no runtime fee, but Rive community files are separate works with their own rights. The existence of an MIT runtime does not make every downloadable Rive file CC0 or MIT. No specific community file has yet passed licence review for this project.

## 10. Final source ranking for the current 2D-first workflow

1. **Mint transparent instrument PNGs (CC0)** — easiest route to detailed hero instruments and studio props without introducing a 3D renderer.
2. **FreeSVG instrument collection (CC0)** — largest permissive SVG source found for instrument diagrams, but requires style filtering.
3. **FreeSVG / selected public-domain technical diagrams** — good for music-science and instrument anatomy shots.
4. **Flair (MIT)** — strongest initial SVG/effect library candidate; selected timestamp-based effects should be tested against our renderer.
5. **Cymatic (MIT) and Phase-viz (MIT)** — audio-reactive effect references and possible isolated overlays, not full renderer replacements.
6. **Quaternius/Cinevva CC0 humanoid animations** — only for a separate future 3D character rig; not the current 2D Violin Prince character.
7. **LottieFiles and other non-CC0 file libraries** — use selected licensed animations in finished video output only; do not build a mirrored asset repository.

## 11. Current task boundary

The current work remains source discovery and documentation. No GLB, PNG, SVG, Lottie, character model, animation clip, new dependency, or renderer integration has been added to the production repository. The next implementation decision should be made only after the selected transparent PNG and Flair frame-output paths are inspected with exact files and test frames. Do not change daily publishing, upload scheduling, private voice, or the existing character identity during these evaluations.


## 12. Renderer handoff clarified from the production code (2026-12-16)

The code inspection confirms that the earlier statement "the current procedural Director route does not accept arbitrary image layers" needs a more precise distinction:

### Existing layered-image path can already take transparent PNG assets

`autopilot/engine/director_shot_renderer.py` exposes:

`build_director_hyperframes_project(director_plan, image_paths, project_dir, layer_assets=...)`

The existing contract:
- one opaque full-frame background is supplied per shot;
- transparent PNG subject, foreground and graphic layers are supplied via `layer_assets`, keyed by shot ID and layer ID;
- the layer map must contain exactly the planned non-background layers;
- image files are checked through Pillow for supported format, dimensions, alpha properties and duplicate content;
- staged media metadata includes SHA-256, width, height, format, alpha and file size;
- each layer is copied into the HyperFrames project and receives its own planned Motion treatment.

Therefore, **Mint CC0 transparent PNGs are compatible with the existing legacy layered-image renderer's asset format**. They do not require a new renderer just to be staged as a transparent visual layer.

### Current procedural v3 route explicitly refuses those layers

`autopilot/engine/hyperframes_pipeline.py` checks `director_plan.render_mode`:
- `layered_images` calls the existing layer renderer with `shot_images` and `layer_assets`;
- `procedural_2d` explicitly refuses non-empty `shot_images` or `layer_assets` with: "Procedural Director mode refuses generated scene plates or cutout image layers."

Procedural v3 instead builds its environments and objects as independent vector/Motion elements and uses the articulated presenter rig.

### Integration decision

Do **not** switch production videos back to legacy layered-image rendering merely to use a downloaded PNG pack. Do **not** weaken the procedural v3 fail-closed check.

The next safe implementation should be one of:
1. a picker output/asset adapter that stages selected transparent PNGs only for a separately validated `layered_images`/manual-preview route; or
2. a narrowly scoped procedural-v3 image-layer feature that explicitly models an external PNG as a deterministic scene object (position, scale, opacity, z-order and time-based motion), with validation and CI tests.

The second route is the desired long-term choice if external cutouts materially improve the cinematic v3 videos. It must be added without changing the character rig, publishing workflow, or daily upload schedule.

## 13. Mint source correction and current exact inventory

Use the canonical [Mint Music and Audio transparent PNG collection](https://mint.gg/free-3d-models/png/collection/music-and-audio), not similarly named overlapping category collections. Its current index lists **33 total cutouts: 23 musical instruments + 10 electronics/audio objects**.

The 23 instruments are: Acoustic Guitar, Banjo, Bass Guitar, Cello, Clarinet, Concert Harp, Conga Drum, Djembe Drum, Drum Kit, Electric Guitar, Grand Piano, Harmonica, Mandolin, Marimba, Snare Drum, Synthesizer Keyboard, Timpani Kettle Drum, Trombone, Trumpet, Ukulele, Upright Piano, Violin, Xylophone.

The 10 electronics/audio objects are: Audio Cassette Tape, Bookshelf Speaker, DJ Controller, Guitar Amplifier, Portable Speaker, Smart Speaker, Studio Condenser Microphone, Turntable Record Player, Vintage Wooden Radio and Retro Boombox.

A similarly named Mint category and a concert-gear subcollection have different counts. Keep those model records distinct in the eventual manifest; do not merge them by name without source IDs.

Mint also lists a separate CC0 model called [Violinist Character](https://mint.gg/free-3d-models/violinist-character). It is not to be used as the Violin Prince presenter, and no generic or downloaded character should replace the approved identity. Its existence is only a source-discovery note.

### Outstanding binary validation

No Mint PNG has yet been downloaded into this repository or validated by the project's own Pillow/HyperFrames runner. The collection page documents 1200 × 1200 true-alpha PNGs and CC0 1.0, but our next source gate remains:
- resolve the direct Download PNG URL for each individual chosen model;
- download a small representative sample in a separate non-publishing Actions job;
- validate PNG signature, dimensions, alpha channel and non-empty non-white foreground bounds;
- produce a contact-sheet preview and source manifest in the workflow artifact;
- approve a coherent visual subset before importing any binaries or connecting the picker.

The source page and individual model page remain the authority for the current licence and downloaded-file identity.
