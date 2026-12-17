# 3D Character Library source evaluation

This is a source and admission review for the isolated 3D Character Library. Three Mint/EvonX models have been imported as non-production review candidates; none has been admitted to the production picker or renderer. Every model must pass visual review, licence verification, GLB/rig validation and the local performance budget before it can be production-selected.

## Admission requirements

- Distinct, recognisable role identity (for example, scientist, educator or musician), not a second copy of a generic base body.
- A skinned glTF 2.0/GLB with an inspectable humanoid skeleton and a supported pose/animation contract.
- Verified commercial-use rights and a pinned source file identity.
- Embedded resources; no remote textures or runtime downloads.
- Initial budget: 4 MiB per GLB, 40,000 triangles, up to 12 mesh parts, up to 12 skin bindings and 96 unique joint nodes.
- A front/side visual review, a portrait-frame render, a no-overlap check beside the Violin Prince presenter, and seek determinism before any production flag is enabled.

## Sources reviewed

| Source | Useful properties | Current decision |
|---|---|---|
| [Quaternius Universal Base Characters](https://quaternius.itch.io/universal-base-characters) | Six humanoid bases, average about 13k triangles, retargetable rig, CC0 1.0. | Accepted only as the current technical rig fixture. The pack is a set of base bodies, not a complete scientist/educator/musician cast. |
| [Mint scientist, school teacher and violinist](https://mint.gg/free-3d-models/scientist-in-lab-coat) | Three distinct role-specific models, each originally a static CC0 GLB (18,950–19,684 triangles). Auto-rigged using [EvonX Free Auto Rigger](https://evonx.ai/tools/auto-rigger); each final candidate is 1.73–2.12 MB, one skinned mesh, one skin, 24 named joints, full vertex weights and five embedded clips (`Idle`, `Walk`, `Wave`, `Dance`, `Victory`). | **Imported as review-only candidates.** Scientist, educator and violinist now have stable IDs, pinned SHA-1/SHA-256, source URLs and CC0 evidence in the isolated manifest. They remain `production_selectable: false`. The generic Wave clip is not violin bowing; the musician currently stays in Idle for both adapter gestures. No facial morph targets or lip-sync. A portrait composition beside the approved presenter and role-specific motion review are still required before promotion. |
| [3D Valley Character Creator](https://3dvalley.com/tools/create/character-creator) | Live page claims MakeHuman CC0 body/clothing assets, Quaternius CC0 animation data, 84 animation clips and 52 ARKit facial shapes plus 15 visemes. A real generic GLB export was retrieved and parsed: 17,486,000 bytes, 62,609 triangles, 11 meshes, 10 materials/textures, 53 unique joints, 84 clips and 67 facial morph target names per mesh. | **Strongest realistic-human candidate, but not yet a role-specific asset.** The generic sample was optimized to 2,248,552 bytes and 32,457 triangles, retaining 11 skinned mesh parts, 11 skin bindings sharing 53 unique joints, 67 facial morph names and the two neutral clips `Idle_Loop` / `Idle_Talking_Loop`. It loaded in Three.js 0.180.0. Customized formal-outfit exports did not complete reliably, so no scientist/educator/musician model has been generated or admitted. The generic sample is not registered in the manifest. |
| [Grab3D Character Mixer](https://grab3d.com/tools/character-mixer/) | Browser-built CC0 characters from 198 modular parts in three styles; shared 19-bone rig and five packaged clips. | Not selected as the main role source yet. The inspected Low Poly top/armor choices were fantasy/adventure clothing rather than clear lab, teaching or music identities; no role-specific export was admitted. Other styles still need a focused review if this route is revisited. |
| [Gobkit CC0 character packs](https://gobkit.com/freebies) | The no-login manifest identifies role-named GLBs including WhiteCoatDoctor, ClassTeacher, ArtTeacher and BandDrummer. Four downloaded files measured 494,280–657,596 bytes and 3,036–3,908 triangles; each had one mesh, one skin, 13 joints, embedded texture, and named Idle, Walk and Run clips. SHA-256 pins: WhiteCoatDoctor 80bbe66b778fff093f8405795b77ed4df8ecca6c0f101dc2ef8102f7f67d4ed7; ClassTeacher f8d277759bd265c0e73c3bcff23422c7965f56b9811560f7e79a8f3dc1340308; BandDrummer b4c0c123503c64159ed73ad9eeabea725c6acc96bf0969c3bc3835cc8addaf86; ArtTeacher 79762bb25d76e7b8b4daf458bce47fa72316c8d93036a0e42e37c3476bc1b093. | Technically within budget, visually rejected for the main cast. The inspected previews are deliberately blocky/toy-like 32-bit characters, which do not match the desired cinematic supporting-character style. WhiteCoatDoctor is a doctor, not a scientist; BandDrummer is a drummer, not a general or violin musician. The exported joint names are opaque IDs, so any later use must be embedded_clips_only_v1 until a human-readable retarget map is independently verified. No model was added to the manifest or production library. |
| [Grab3D Scientist](https://grab3d.com/models/characters/scientist/) and [Teacher](https://grab3d.com/models/characters/teacher/) | Distinct CC0 role models with rigged walk/run options. Their light versions are reported at roughly 206k and 217k triangles, with downloadable files around 16–20 MB. | Not admitted: substantially above this project's initial geometry and file-size budget. Revisit only after a skin-preserving optimization proves quality and rig integrity. |
| [Grab3D Guitarist](https://grab3d.com/models/characters/guitarist/) | Distinct CC0 musician-like character with rigged walk/run. Its light version is reported at roughly 290k triangles and 23 MB. | Not admitted: exceeds the current budget by a wide margin. |
| [Mint cartoon scientist](https://mint.gg/free-3d-models/cartoon-scientist-character) and [cartoon teacher](https://mint.gg/free-3d-models/cartoon-teacher-character) | Stylised CC0 GLBs around 19k triangles and roughly 1.6 MB. | Not admitted: the published files are static meshes without a skeleton. They need a separately validated rigging step before they can behave as animated characters. |

## Next admission sequence

1. Generate one scientist, one educator and one musician candidate from a consistent source/style.
2. Inspect each export's GLB metadata, real triangle counts, joint names, weights, textures, facial targets and clip names.
3. Optimize only when the rig and silhouette survive the reduction; pin the resulting local files and provenance.
4. Add candidate entries to this manifest with `production_selectable: false`.
5. Capture and review each character in the actual portrait composition.
6. Promote only approved entries to `status: reviewed` with a recorded visual-review reference. Production picker integration is a separate, explicit step after those approvals.


## Inspection log

- Grab3D Character Mixer: the public Low Poly editor loaded without sign-up. Its inspected top/armor selector offered adventure/fantasy clothing choices; no unambiguous lab coat, teacher outfit or music-specific design was identified in that style. No generated GLB was added.
- Gobkit: the open manifest at https://gobkit.com/api/free lists pack metadata and direct GLB URLs and declares the free packs CC0 1.0. Four role-named models were downloaded and parsed directly. All four satisfy the file-size and triangle ceiling, but their human-scale renders have exaggerated, blocky toy proportions. They are therefore retained as rejected visual references, not promoted to role entries.
- Gobkit rig note: these files contain a skinned 13-joint hierarchy, but the bone node names are opaque identifiers. Their embedded clips can be used by exact name; this does not constitute a semantic bone-retarget map. The isolated adapter now supports an embedded-clip-only rig profile for this case.
- 3D Valley: a real generic GLB was exported. The 17,486,000-byte original contains 84 clips and 67 facial morph target names per mesh. The isolated preparation tool reduced it to 2,248,552 bytes while retaining the 53-joint shared rig, 11 skinned mesh parts and the neutral idle/talking clips. The output loaded in Three.js 0.180.0. This validates the export/optimization/import route, but not role-specific design: the downloaded sample is a generic adult in a plain top and trousers, and subsequent outfit-customized downloads did not complete reliably. No 3D Valley model is admitted to the library.


## 3D Valley optimization proof

- Source export SHA-256: `f12cd53f623d252ced23bb8af326dd234c3140f42b2cc7341f44abe0728076d1` (17,486,000 bytes).
- Optimized test GLB SHA-256: `425764f1a7b6fe688525d6e9097348ad1e986d50160f286b36543f43e63d991b` (2,248,552 bytes).
- Verified in Three.js r180 / GLTFLoader: 11 skinned mesh nodes, 53 unique skeleton bones, 67 morph target names, and `Idle_Loop` plus `Idle_Talking_Loop`. Forward and backward AnimationMixer absolute-time seeks were exercised.
- The GLB contains 11 skin bindings that all reference the same 53 joint nodes; the budget distinguishes mesh parts, skin bindings and unique joints. This is not a 583-bone rig.
- The preparation script and dependencies are stored in `3d-character-spike/asset-tools/`. The sample GLB itself is not committed or registered; keep source creator exports local and add a character only after role-specific appearance, rights, rig, performance and visual review all pass.


## Mint/EvonX candidate inspection log

- The original Mint scientist, educator and violinist files were static meshes; the current repository GLBs are separate auto-rigged exports, not unmodified original files.
- The three exports were generated with EvonX's free auto-rigger. Their embedded clips are pinned by exact names and are tested by the repository. Each has one skinned mesh, one skin, 24 named humanoid joints, full vertex-weight accessor coverage, three embedded image resources and no external buffer/texture URLs.
- The actual GLBs were loaded in Three.js 0.180.0 and reviewed side by side in a contact sheet. The scientist has a visible lab coat/flask identity, the educator has a teacher/book identity, and the musician visibly holds a violin and bow.
- The generic Wave animation was checked visually. It is usable only as a broad arm gesture for the scientist/educator; it pulls the violinist's bow arm away from the violin. The violinist therefore maps both adapter gestures to Idle until a bowing clip is developed.
- The files contain no facial morph targets, so these assets do not provide lip-sync or facial performance.
- All three are listed in `review_candidate_ids` with `status: candidate` and `production_selectable: false`. This does not alter the production catalog or picker.
