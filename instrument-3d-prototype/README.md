# Violin 3D Prototype

An isolated Three.js prototype for the Violin Prince Instrument section.

## Open locally

Serve the repository root with any static HTTP server, then visit:

instrument-3d-prototype/

For example, from the repository root:

    python -m http.server 8000

Then open:

    http://localhost:8000/instrument-3d-prototype/

The prototype uses browser ES modules, an import map, Three.js 0.170.0, and the corresponding Three.js addons from jsDelivr. It does not require a build step.

## Model source and attribution

Model: “Violin and Bow” by vinish.dev  
Source and download page: https://vinish.dev/free-3d-models/musical-instruments  
Licence: Creative Commons Attribution 4.0 International (CC BY 4.0)  
Licence text: https://creativecommons.org/licenses/by/4.0/

The publisher confirms that the model is 26,565 triangles, about 1.2 MB, and that model-part tags correspond to separate node names. The publisher also identifies models.vinish.dev as its file host, but the public page does not document a stable per-model GLB URL. This prototype therefore does not guess one.

Open the publisher's page, choose the “Violin and Bow” model, and download its GLB. Use “Load downloaded GLB” or drag the original .glb file into the viewer. The file is parsed locally in the browser; it is not uploaded to this repository or sent to a server.

The required attribution is visible in the page footer. Do not silently replace the original asset with a different model.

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

The browser viewer requires the original downloaded GLB to be selected locally. The code reports node names and mesh count only after that real file has parsed successfully. No internal component names or counts are hard-coded as verified facts.

The visual grouping, label placement, and exploded offsets still require a browser review against the loaded model, especially on a narrow mobile viewport. If the file contains a single mesh or merged geometry, the inspector will report that honestly rather than inventing separate violin parts.

## Isolation

This directory is standalone. It is not imported by index.html, does not replace the live Instrument section, and does not modify any of the site's video or playlist data. The 55-video spiral remains untouched.
