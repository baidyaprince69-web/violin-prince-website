# Violin 3D Prototype

An isolated Three.js prototype for the Violin Prince Instrument section.

## Open locally

Serve the repository root with any static HTTP server, then visit:

instrument-3d-prototype/

For example, from the repository root:

    python -m http.server 8000

Then open:

    http://localhost:8000/instrument-3d-prototype/

The prototype uses browser ES modules, an import map, Three.js 0.170.0, the corresponding Three.js addons, and fflate from jsDelivr. It does not require a build step.

## Model source and attribution

Selected replacement candidate: **Rigged Violin** by AGUNG.IHACKSTUFF.

Model page: https://sketchfab.com/3d-models/rigged-violin-5861a7409a354c5abb3def9e94101385  
Platform: Sketchfab  
Published: December 20, 2023  
Reported mesh size: 117,300 triangles and 59,000 vertices  
Licence: Creative Commons Attribution (CC BY)  
Sketchfab licence and download guidance: https://sketchfab.com/developers/download-api/guidelines

The creator describes it as a fully rigged violin and says it includes a disassembled presentation. The downloaded GLB was subsequently inspected locally on December 6, 2026. The file parses successfully and visibly contains a conventional acoustic violin, but its delivered glTF data does **not** contain a usable skin or animation clips. See the measured audit below; the listing description must not be treated as proof of the downloaded file's rigging.

Open the Sketchfab page and download the original GLB or glTF ZIP, then load it locally with the file button or drag it into the viewer. Sketchfab's official Download API requires an authenticated user; use the model page's official Download 3D Model action. Do not use third-party extraction tools or bypass access restrictions.

The page footer credits the model creator and links to the source. The viewer parses the selected file locally in the browser and does not upload it to this repository or another server.

## What the prototype does

- Loads the original GLB with GLTFLoader.
- Reads the loaded scene's mesh nodes at runtime and displays their actual names in the inspector.
- Creates numbered CSS2D markers attached to the corresponding mesh objects.
- Selecting a row or marker highlights that mesh and expands its label.
- Provides animated Assemble and Explode controls. The current explode offsets are calculated from each mesh's position relative to the model bounds; this is a general-purpose prototype treatment, not a hand-authored mechanical separation rig.
- Provides a labels toggle and camera reset.
- Uses OrbitControls for rotation and zoom.
- Uses a scroll-driven entrance, assembled hold, and exit treatment.
- Caps device pixel ratio at 1.5 and disables real-time shadow maps to keep the viewer light on lower-powered devices.

## Uploaded-file audit — December 6, 2026

The user-supplied `rigged_violin.glb` was parsed locally. The model file is not committed to this repository.

| Measured property | Result |
|---|---:|
| File size | 9.90 MB |
| glTF scene nodes | 15 |
| Mesh objects | 2 |
| Main mesh geometry | 65,532 vertices / 116,821 triangles |
| Secondary mesh geometry | 300 vertices / 473 triangles |
| Total triangles | 117,294 |
| Materials | 1 |
| Embedded textures | 3 × 1024 × 1024 |
| glTF skin definitions | 0 |
| Embedded animation clips | 0 |
| `JOINTS_0` / `WEIGHTS_0` attributes | Absent |
| Vertex-connected geometry islands in the main indexed mesh | 581 |

The scene has an armature-named node chain (`Armature_63`, `root_62`, `hips_61`, `spine_52`, `chest_51`, `shoulder.L_31`, `upper_arm.L_30`, `lower_arm.L_29`, `hand.L_28`). However, the GLB contains no `skins` array, no joint/weight vertex attributes, and no animation clips. These nodes are therefore not a working skin-driven rig in this downloaded file.

The two mesh nodes are generic rather than named physical parts. The primary mesh holds nearly all geometry. Its 581 vertex-connected islands are useful topology clues, not 581 verified violin components: duplicated vertices, UV seams, and disconnected surfaces can split one physical part into multiple islands. No separately named bow mesh is present in the scene graph.

**Conclusion:** this upload is a usable visual/texture reference for the violin, but it is not a validated rigged asset and cannot provide the advertised embedded animation preview. The current mesh-level Assemble / Explode interaction does not yet create a true component-aware exploded view. The prototype now reports geometry-island counts and explicitly avoids assigning invented component names.

## Candidate component separation — first physical grouping

A four-view topology inspection separated the two largest body islands. Main-mesh island 1 is the front/top plate: its surface contains the two f-hole openings. Main-mesh island 2 is the matching back plate and has no f-hole openings. Islands 25 and 26 are narrower body-side surfaces and are grouped provisionally as ribs/side walls.

The prototype now separates all 117,294 indexed triangles into eight geometry groups. The first seven are provisional named physical groups; the remainder stays visible as **Other / unclassified details** rather than being silently discarded.

| Candidate component | Topology IDs | Triangles |
|---|---|---:|
| Top plate + f-hole edges | Main mesh 1, 23, 24 | 26,172 |
| Back plate | Main mesh 2 | 20,096 |
| Ribs / side walls | Main mesh 25, 26 | 1,360 |
| Neck / fingerboard / strings | Main mesh 3–7, 9, 31, 35, 59 | 35,027 |
| Scroll / pegbox & tuners | Main mesh 11, 13–16, 18, 28–30, 33–34, 36–37; auxiliary mesh 1–9 | 13,400 |
| Bridge | Main mesh 8, 10, 27, 32, 38–45, 47–48 | 10,127 |
| Tailpiece | Main mesh 12, 17, 19–22 | 7,128 |
| Other / unclassified details | All remaining geometry | 3,984 |
| **Total** | **Both meshes** | **117,294** |

The **Explode components** control lazily builds separate non-indexed BufferGeometries from the original indexed triangles while copying every source per-vertex attribute by its original vertex index. The delivered GLB has 11 attributes per mesh: `POSITION`, `NORMAL`, `TANGENT`, and `TEXCOORD_0` through `TEXCOORD_7`. The original source meshes are hidden, not deleted; the newly separated meshes retain the source material, texture coordinates, normals, tangents, and relative transforms. **Assemble** returns the eight groups to their exact source transforms. Region labels appear as the assembly opens.

The split is guarded by the inspected GLB signature (two meshes, 116,821 and 473 triangles, 581 and 9 islands), and by a per-group triangle-count check. An independent local partition check confirmed that every original face is assigned exactly once, that the eight totals sum to 117,294, and that all 11 original per-vertex attributes are present in both source meshes. If any group count differs from the audited totals, the split aborts and the original model remains visible. These groups are a visually supported first pass, not a substitute for a future artist-approved component review. Browser rendering, pointer interaction, and desktop/mobile layout still require a visual run.

## Important validation boundary

The browser viewer accepts the original downloaded GLB or a Sketchfab glTF ZIP. It parses the file locally; the source model is not uploaded to the repository. Mesh names, node hierarchy, triangle counts, skin data, animation clips, and indexed geometry-island counts are read from the loaded asset.

The topology explorer now lists the 30 largest connected islands per mesh. Selecting an entry adds a temporary highlighted overlay to that exact indexed triangle group and reports its triangle count and local bounding-box span. The selection is an inspection aid only; it does not detach or move the island, and does not claim that the island is a complete physical violin part.

A spatial review image was generated locally from the uploaded GLB to compare front and side projections. The largest islands are concentrated in the body surfaces, neck/scroll assembly, bridge area, f-hole region, and tail-end region. This is a location-based observation, not a verified semantic decomposition.

| Topology ranks | Observed region | Interpretation confidence |
|---|---|---|
| 1–2 | Main body surfaces | High for body location; front/back naming not established |
| 3, 9, 11, 13–18, 28–37 | Scroll and pegbox area | High for region; individual peg/scroll labels not verified |
| 4–7 | Long narrow geometry following the neck/string path | Medium; likely neck/fingerboard/string-related geometry, exact grouping unconfirmed |
| 8, 10, 27 | Central crosswise geometry around the bridge position | Medium; bridge-area candidate only |
| 23–26 | Upper body, including the f-hole and side/rib region | Medium; several surfaces overlap in projection |
| 17, 19–22 | Lower body/tail-end region | Medium; tailpiece/end-button grouping not confirmed |

Physical component grouping, meaningful exploded offsets, and desktop/mobile review remain future work. This PR remains a draft until those steps are completed and the model is approved.

## Verification record — component split

- JavaScript syntax parse: passed.
- Main mesh: 116,821 triangles / 581 indexed connected islands.
- Auxiliary mesh: 473 triangles / 9 indexed connected islands.
- Seven provisional physical groups + one unclassified group: 117,294 triangles total.
- Independent partition audit: all source faces assigned once; no dropped or duplicated triangles.
- Vertex attributes copied: `POSITION`, `NORMAL`, `TANGENT`, `TEXCOORD_0`–`TEXCOORD_7`.
- Browser interaction and visual appearance: not yet verified in an actual browser session.

## Isolation

This directory is standalone. It is not imported by index.html, does not replace the live Instrument section, and does not modify any of the site's video or playlist data. The 55-video spiral remains untouched.
