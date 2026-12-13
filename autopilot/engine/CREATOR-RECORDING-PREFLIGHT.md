# Local Violin Recording Preflight

This is an offline check for the Real Performance WAV input. It reads the supplied file in place, computes a SHA-256 fingerprint and runs the same monophonic note-event analyzer used by the production preflight.

It does **not** copy, modify, upload or transmit the recording. The JSON report contains recording metadata and a checksum, not audio samples.

## Windows 10 / Python 3.11

From the repository root, install only the two local analysis dependencies if they are not already available:

    py -3.11 -m pip install "numpy>=1.26,<3" "soundfile>=0.12,<1"

Run the check against the original recording:

    py -3.11 autopilot\engine\creator_recording_preflight.py --input "D:\Recordings\my-violin-take.wav"

To save a metadata-only report outside the repository:

    py -3.11 autopilot\engine\creator_recording_preflight.py --input "D:\Recordings\my-violin-take.wav" --json-output "%TEMP%\violin-recording-preflight.json"

The utility expects uncompressed PCM WAV, mono or stereo, 16/24/32-bit, at least 22,050 Hz, at least 24 seconds and no more than 25 MB. It also requires at least four reliable note events. A low-confidence result is a stop, not a guessed fingering sequence.

## What a pass means

A pass confirms only that the local file matches the current technical input contract and that the note analyzer found enough candidate events. It does not approve the character rig, the artistic fingering, narration, a production render or public publishing.

Keep the original WAV and metadata report on the local computer. Do not put the WAV or report in the public repository, an issue, a public artifact or a chat. Any later cloud-processing decision is separate from this local check and must be reviewed with a parent or guardian first.
