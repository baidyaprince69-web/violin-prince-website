# 3D Character Library source evaluation

This is a source review, not an imported-asset claim. None of the candidate model files below has been added to the production library. Every model must pass visual review, licence verification, GLB/rig validation and the local performance budget before it can be selected by production.

## Admission requirements

- Distinct, recognisable role identity (for example, scientist, educator or musician), not a second copy of a generic base body.
- A skinned glTF 2.0/GLB with an inspectable humanoid skeleton and a supported pose/animation contract.
- Verified commercial-use rights and a pinned source file identity.
- Embedded resources; no remote textures or runtime downloads.
- Initial budget: 4 MiB per GLB, 40,000 triangles, eight meshes and 96 joints.
- A front/side visual review, a portrait-frame render, a no-overlap check beside the Violin Prince presenter, and seek determinism before any production flag is enabled.

## Sources reviewed

| Source | Useful properties | Current decision |
|---|---|---|
| [Quaternius Universal Base Characters](https://quaternius.itch.io/universal-base-characters) | Six humanoid bases, average about 13k triangles, retargetable rig, CC0 1.0. | Accepted only as the current technical rig fixture. The pack is a set of base bodies, not a complete scientist/educator/musician cast. |
| [3D Valley Character Creator](https://3dvalley.com/tools/create/character-creator) | Its live page describes downloadable rigged GLBs, MakeHuman CC0 body/clothing assets, Quaternius CC0 animations, 84 animations, 52 ARKit facial shapes and 15 visemes. | Still the best visual-style candidate, but not yet validated as an export source in this session: its editor loaded a sample character, while the GLB download control remained disabled after starter and body/outfit interactions. No model file, size, rig or facial-target export has been verified. |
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
- 3D Valley: the public creator page rendered a sample character and exposed body, face, hair, outfit and extras controls. The download button remained disabled in this browser session, so its stated 84-clip and facial-shape output is not yet verified against an exported GLB.
