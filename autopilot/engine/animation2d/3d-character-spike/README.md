# Isolated 3D supporting-character adapter spike

This route proves the first 3D integration boundary without changing the production renderer.

## What it contains

- A checksum-pinned Quaternius CC0 1.0 skinned GLB **technical fixture**.
- Three.js 0.180.0 and GLTFLoader, bundled locally by esbuild.
- Two independently posed skeleton clones, used to exercise multi-character rendering. The portrait camera and actor scale keep both full-body silhouettes inside frame with separate side-by-side space. Both clones intentionally use the same generic fixture model; they are not final library roles.
- Deterministic authored motions (calm breathing, listening/head movement and a small explanatory arm gesture). The source GLB has no embedded clips, so no third-party animation pack is needed.
- A transparent 720×1280 WebGL canvas layered in an ordinary HyperFrames composition.
- A seek handler that registers its promise with HyperFrames' `hf-seek` event. HyperFrames 0.9.58's Three.js adapter emits that event during exact-time frame seeks and includes the loading-manager readiness gate.

## Build and run

From this directory:

```sh
node build.mjs
../node_modules/.bin/hyperframes lint
../node_modules/.bin/hyperframes snapshot --at 0.2,0.8,1.6,0.8 --no-end
../node_modules/.bin/hyperframes render --output 3d-character-spike.mp4 --fps 25 --quality standard
```

The package dependencies are pinned in the parent `animation2d/package.json`. FFmpeg/FFprobe must be available on PATH for MP4 rendering. The workflow `3D Character Adapter Spike` runs the Node tests, bundles the page, lints it, renders out-of-order snapshots and produces an MP4 inspection artifact on a software-rendered GitHub runner.

## Determinism contract

A seek applies every joint rotation from a stored bind-pose quaternion plus a pure function of the requested absolute time. It does not accumulate `delta`, read a wall clock, start a render loop or generate random motion. A same-time seek is idempotent; forward, backward and out-of-order seeks reconstruct the pose from the same base transforms. Each `hf-seek` event waits for the GPU render/readback before HyperFrames captures the frame.

## Not yet complete

This does **not** complete external Character Library integration. It does not include finished role-appropriate character designs, facial/lip animation, an object-library change, production picker registration, production scene selection or a full visual sign-off. The two cloned fixture actors prove independent skeleton state and a basic 3D scene; they do not prove that the final scientist/educator roles have been designed.
