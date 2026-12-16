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
| [3D Valley Character Creator](https://3dvalley.com/tools/create/character-creator) | Its page describes downloadable rigged GLBs, MakeHuman CC0 body/clothing assets, Quaternius CC0 animation clips, 84 animations, 52 ARKit facial shapes and 15 visemes. | **Secondary expressive-character route.** Use if facial acting/lip-sync is important and generated GLBs pass the same strict size, geometry and rig checks. Export metrics, skeleton names and facial-target names remain unverified. |
| [Grab3D Character Mixer](https://grab3d.com/tools/character-mixer/) | Browser-built CC0 characters from 198 modular parts in three styles; shared 19-bone rig, five packaged clips and a stated cap below 20,000 triangles. | **Primary low-poly acquisition route.** Generate scientist, educator and musician designs from the modular parts; confirm the outfit/accessory choices actually communicate each role, then inspect each export and its size/rig. The source page states no facial blend shapes. |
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
