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

The creator describes it as a fully rigged violin and says it includes a disassembled presentation. This is a much closer match to the component-exploration interaction than a single photogrammetry surface. Its actual GLB hierarchy, animation clips, mesh names, material assignments and visual appearance still need inspection before approval.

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

## Important validation boundary

The browser viewer accepts the original downloaded GLB or a Sketchfab glTF ZIP. The code reports node names and mesh count only after that real file has parsed successfully. No internal component names or counts are hard-coded as verified facts.

The visual grouping, label placement, and exploded offsets still require a browser review against the loaded model, especially on a narrow mobile viewport. If the file contains a single mesh or merged geometry, the inspector will report that honestly rather than inventing separate violin parts.

## Isolation

This directory is standalone. It is not imported by index.html, does not replace the live Instrument section, and does not modify any of the site's video or playlist data. The 55-video spiral remains untouched.
