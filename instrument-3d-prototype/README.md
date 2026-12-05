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

Selected replacement candidate: **Violin (Interwar period)** by Virtual Museums of Małopolska.

Model page: https://sketchfab.com/3d-models/violin-a784af0713a643b19ffcf65194bc0fbf  
Collection: Virtual Museums of Małopolska / Sketchfab  
Licence: CC0 1.0 Universal (public domain)  
Source preview: a traditional wooden acoustic violin with a bow laid across the strings.

This replaces the rejected Vinish.Dev asset. The museum scan is a real, conventional violin rather than a stylised or newly designed interpretation. The model source is credited in the page footer even though CC0 does not require attribution.

Open the Sketchfab page and download the original model. Load the GLB or the complete Sketchfab glTF ZIP with the file button, or drop it into the viewer. The archive and its textures are unpacked and parsed locally in the browser; nothing is uploaded to this repository or sent to a server.

**Important:** A photogrammetric museum scan can be one continuous mesh. The actual GLB hierarchy must be inspected before promising individual component separation. If the bow or violin parts are merged into one mesh, the next step is to assess whether the original source provides separated objects or whether careful manual segmentation is needed. Do not invent mesh names or imply that a scanned surface already has mechanical assembly parts.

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
