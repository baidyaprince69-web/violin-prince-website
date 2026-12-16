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
