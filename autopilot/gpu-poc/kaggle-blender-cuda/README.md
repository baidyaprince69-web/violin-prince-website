# Kaggle Blender CUDA proof of concept

This is an isolated GPU benchmark, not a production renderer or a publishing workflow.

## What it tests

- Downloads the official Blender 5.2.5 LTS Linux build and verifies its SHA-256 against the Blender Foundation's published checksum file.
- Builds one small stylised violin-studio scene and saves the Blender project.
- Renders the same three animated frames (1, 12 and 24) using Cycles on the Kaggle CPU and then on CUDA.
- Records per-frame timing, total render time, active CUDA device names, output hashes and image-difference metrics.
- Produces a side-by-side CPU/CUDA contact sheet and a machine-readable JSON report.

The CUDA path fails rather than silently falling back to CPU. GPU warm-up time is reported separately and excluded from the render-time comparison. Both measurements are taken on the same Kaggle session.

## Important boundaries

- This implements only the proof-of-concept stage.
- It does not modify or replace Motion + HyperFrames.
- It does not call the production renderer, FFmpeg, GitHub APIs, Upload-Post or YouTube.
- It does not create a persistent worker or a GitHub Actions dispatch route.
- It does not approve a character, rig, animation or production asset.
- A successful benchmark means CUDA rendering worked on that Kaggle session. It does not mean CUDA is faster for every scene or suitable for production. Inspect the contact sheet and report before moving to the worker stage.

## Kaggle setup

Kaggle's current general GPU accelerator identifier is NvidiaTeslaT4 (GPU T4 x2). P100 has been retired. GPU availability and remaining accelerator quota are controlled by Kaggle.

1. Install the Kaggle CLI with Python 3.11 or newer:

   powershell command:
   py -m pip install --upgrade kaggle

2. Configure your Kaggle API credentials locally. Keep the API token private; do not paste it into this repository or a chat.
3. Edit kernel-metadata.json and replace YOUR_KAGGLE_USERNAME with the username shown on your Kaggle profile.
4. From the repository root, push the kernel:

   powershell command:
   kaggle kernels push -p .\autopilot\gpu-poc\kaggle-blender-cuda --accelerator NvidiaTeslaT4 --timeout 7200

5. Check the run and download its output:

   powershell commands:
   kaggle kernels status YOUR_KAGGLE_USERNAME/violin-prince-blender-cuda-poc
   kaggle kernels output YOUR_KAGGLE_USERNAME/violin-prince-blender-cuda-poc -p .\blender-cuda-poc-output

Kaggle's CLI also provides the command kaggle kernels logs OWNER/KERNEL for execution logs.

## Expected output

The run writes to /kaggle/working/violin-prince-blender-cuda-poc/:

- benchmark-report.json — detected devices, render timings, speedup and image comparison.
- cpu-vs-cuda-contact-sheet.jpg — CPU and CUDA frames side by side for visual inspection.
- violin-studio-poc.blend — the exact Blender project that was benchmarked.
- cpu/ and cuda/ — the three rendered PNG frames and per-mode metrics.
- blender-build.log, blender-cpu-render.log and blender-cuda-render.log — diagnostic logs.

The first run downloads an approximately 384 MB official Blender archive. The archive and extracted Blender runtime are cached under Kaggle's temporary directory during the current live session, outside the collected output folder; a fresh session downloads it again.

## Pass criteria before step 3

Do not build or connect a worker until all of these conditions are true:

1. The report says status: passed.
2. Blender records at least one active CUDA device and CUDA render metrics say status: passed.
3. All three CPU and CUDA frame pairs exist at the expected dimensions.
4. The contact sheet is visually inspected and the CPU/CUDA outputs are acceptably similar.
5. CPU and CUDA timings are recorded honestly. If CUDA is not faster, investigate before proceeding.

A run that fails GPU discovery or CUDA rendering is a failed proof of concept, not permission to fall back to CPU and call it GPU success.

## Comparison scope

The fair benchmark in this step is the same Blender project rendered on Kaggle CPU and CUDA. The production route currently uses Motion + HyperFrames, not Blender, so these timings must not be presented as an apples-to-apples speed comparison against an entire existing production video render. Any future integration must preserve that route until a separate end-to-end comparison proves the Blender worker is beneficial.
