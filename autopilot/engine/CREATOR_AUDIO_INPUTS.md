# Creator audio inputs for the full-body cinematic preview

## Accepted inputs

The cinematic timeline builder accepts a private creator-recorded narration WAV through
`--voice-wav`. It accepts a creator-recorded violin WAV through
`--music-wav ... --music-source creator_recording`.

The voice input is clipped to the eight-second review timeline. Use
`--voice-source-in-seconds` to select the beginning of a longer recording. The creator
violin take is not looped and must cover the complete eight-second preview.

Example, run only in a private workspace:

```bash
python autopilot/engine/create_cinematic_composition_preview.py \
  --character-video /private/render/full-body-violin-performance.mp4 \
  --voice-wav /private/audio/creator-narration.wav \
  --voice-source-in-seconds 0 \
  --music-wav /private/audio/creator-violin-take.wav \
  --music-source creator_recording \
  --output-dir /private/render/cinematic-composition

python autopilot/engine/cinematic_video_pipeline.py \
  --manifest /private/render/cinematic-composition/cinematic-timeline.json \
  --output /private/render/full-body-cinematic.mp4 \
  --report /private/render/full-body-cinematic-report.json
```

The `character-video` must already have been rendered from the same creator violin take
for the performance movement and soundtrack to stay synchronized. The compositor does
not retarget the body motion when an audio file is swapped.

For a creator recording, the full-body project builder decodes the WAV, checks beat-map
confidence, and runs monophonic violin note-event analysis. It refuses the build when the
beat map is low-confidence, fewer than two beats are found, note analysis does not pass,
or fewer than four in-range note events remain. It does not invent replacement pitches.
The resulting note events are mapped only against the current first-position G/D/A/E
fingering model; higher positions are explicitly reported for manual review.

Creator recordings are referenced in place, marked `private_source=true`, and are never
copied into the generated timeline folder. The render report then states
`private_media=true` and `public_artifact_allowed=false`. Do not upload that render,
its timeline, logs, or source WAV files to public repository artifacts.

## Full-body performance test with a creator-approved violin WAV

Run this stage on your own machine or another private workspace. Use an isolated
eight-second excerpt first; the analysis and motion project are built from the same WAV.

```bash
python autopilot/engine/character_autorig.py \
  --source autopilot/engine/assets/characters/violin-prince-performance/master-character-performance.webp \
  --reference-dir autopilot/engine/assets/characters/violin-prince-reference \
  --output /private/rig/full-body-rig-bundle \
  --id violin-prince \
  --allow-expression-fallback

python autopilot/engine/create_full_body_performance_preview.py \
  --bundle /private/rig/full-body-rig-bundle \
  --output /private/render/creator-performance \
  --audio /private/audio/creator-violin-take.wav \
  --duration-seconds 8

PROJECT_ROOT="$(pwd)"
cd "$PROJECT_ROOT/autopilot/engine/animation2d"
npm install --no-audit --no-fund
node build.mjs \
  --project /private/render/creator-performance/project.json \
  --out-dir /private/render/creator-performance/composition
./node_modules/.bin/hyperframes render \
  --project /private/render/creator-performance/composition/index.html \
  --output /private/render/creator-performance/video-only.mp4 \
  --fps 25 --quality standard

ffmpeg -hide_banner -loglevel error -y \
  -i /private/render/creator-performance/video-only.mp4 \
  -i /private/audio/creator-violin-take.wav \
  -map 0:v:0 -map 1:a:0 -t 8 -c:v copy -c:a aac -b:a 192k -shortest \
  /private/render/creator-performance/creator-performance-review.mp4
```

The bow remains attached to the bowing hand. The animated shoulder, elbow and wrist
chain moves the hand and bow together; the prop is never translated independently of
its grip. A source-derived bow-shaft axis is used for QA, which measures bow-tip travel
and verifies grip alignment against the hand at every sampled frame.

Measured MIDI notes map to G/D/A/E strings and first-position fingers. Open strings do
not activate a finger. Notes outside the modeled range are reported as
`manual_review_required`; they are not forced onto a guessed finger. This is not
score-aware bow distribution or a complete multi-position fingering engine.

Only after the character performance is reviewed should the same take be used as the
music layer in the cinematic composition step above. Keep the WAV, the render, the
timeline, and QA logs in the private workspace. The public GitHub Actions preview
continues to use CC0 fixtures only.

## Automated test mode

The public GitHub Actions rig workflow intentionally uses the CC0 violin sample and a
synthetic eSpeak narration **only** as non-publishing test fixtures. The synthetic voice
requires the explicit `--synthetic-voice-for-tests` switch; it is not an implicit fallback
when a creator recording is missing. The workflow must not receive private creator audio.

## Production voice identity

The separate daily production route uses the approved private Qwen3 own-voice bridge.
Its raw reference package and private transfer remain in the private voice repository;
the public render workspace receives only the validated narration output required by that
run. This eight-second rig smoke fixture does not invoke that 35-word production narration
bridge, and passing its workflow does not certify the creator's narration or violin take.

## Full-length creator-recorded music-video workflow

This is the private production route for a complete song. It uses the existing Master
Creative Director, full-body Violin Prince rig, three-plane environment compositor,
Motion and HyperFrames. It does not use the daily Shorts renderer and does not publish,
schedule or enable Autopilot.

### Inputs and privacy

- Use the approved full-body rig bundle built from the existing Violin Prince source
  artwork and reviewed rig assets. Do not regenerate, redesign or edit the rig for this
  stage.
- Keep the creator WAV, brief, extracted music map, Director plan, composition, render
  and QA report in a private workspace outside the repository.
- The first timing pass must use the actual creator-recorded violin WAV without a
  sampled-violin music map. It performs the measured beat and note analysis once.
- The Director receives the song brief and compact beat/downbeat timing metadata only.
  It does not receive the WAV, note waveform, source path or private media.
- Use the extracted event map for project preparation so source, beat and note provenance
  are preserved. The project builder verifies the exact character manifest and SHA-256.
- The result is a private review render. Do not upload creator media or the render to
  public GitHub Actions artifacts.

### 1. Build measured timing from the actual recording

Run from the repository root. Substitute the private paths and approved rig bundle:

```powershell
$Repository = (Get-Location).Path
$Engine = Join-Path $Repository "autopilot\engine"
$Private = "D:\ViolinPrincePrivate\YOUR-SONG"
$Audio = Join-Path $Private "creator-violin.wav"
$Rig = Join-Path $Private "approved-full-body-rig"
$TimingBase = Join-Path $Private "timing-base"

python "$Engine\create_full_body_performance_preview.py" `
  --bundle $Rig `
  --output $TimingBase `
  --audio $Audio
if ($LASTEXITCODE -ne 0) { throw "Creator-audio timing analysis failed." }
```

Do not pass `--duration-seconds`: the complete WAV duration is measured and used. The
builder stops if the beat map is unreliable or the creator recording does not yield at
least four usable monophonic note events. Unsupported notes are not assigned invented
fingerings.

### 2. Supply the song-specific creative brief and generate the Director plan

Create `$Private\music-video-brief.json`. The following is a structure example; replace
the placeholder content with the actual song's meaning and emotional arc:

```json
{
  "title": "YOUR SONG TITLE",
  "theme": "The central emotional meaning of the song",
  "creative_brief": "An original cinematic visual interpretation of the song's emotional journey. Build a clear beginning, development, turning point and musical resolution. Do not illustrate lyrics literally.",
  "mood": "Intimate, reflective and finally expansive",
  "emotional_direction": [
    "opening emotion",
    "development",
    "turning point",
    "resolution"
  ],
  "section_markers": [],
  "visual_preferences": {
    "direction": "Story-specific environments, motivated light, composed camera movement and meaningful transitions"
  },
  "creator_preferences": {
    "typography": "Minimal direct-over-footage typography; no cards, panels, glass boxes or opaque backing",
    "performer": "Use the existing Violin Prince full-body rig unchanged",
    "environment_depth": "Background, midground and foreground follow each shot's camera direction; performer stays outside those depth transforms"
  }
}
```

Generate the plan from the timing project. This also writes the full private music map for
the next stage:

```powershell
$Brief = Join-Path $Private "music-video-brief.json"
$DirectorPlan = Join-Path $Private "director-plan.json"
$MusicMap = Join-Path $Private "creator.music-map.json"

python "$Engine\create_music_video_director_plan.py" `
  --brief $Brief `
  --base-project (Join-Path $TimingBase "project.json") `
  --output $DirectorPlan `
  --music-map-output $MusicMap
if ($LASTEXITCODE -ne 0) { throw "Music-video Director planning failed." }
```

The base-project route accepts only creator-recording pitch-analysis provenance. It
rejects preview tempo grids and sampled arrangement maps instead of mislabelling them as
creator audio. The storyboard is full-length, non-narrated, beat-aligned and contains
8–80 story-directed shots for recordings from 20 to 600 seconds.

### 3. Prepare the real music-video project

```powershell
$Project = Join-Path $Private "music-video-project"

python "$Engine\prepare_music_video_project.py" `
  --rig-bundle $Rig `
  --audio $Audio `
  --music-map $MusicMap `
  --director-plan $DirectorPlan `
  --output-dir $Project
if ($LASTEXITCODE -ne 0) { throw "Music-video project preparation failed." }
```

The project report must show `camera_linked_environment_depth=true` and
`character_rig_manifest_preserved=true`. Stop if either check fails.

### 4. Build and render through the existing multi-layer compositor

```powershell
$Animation = Join-Path $Engine "animation2d"
$Composition = Join-Path $Project "master-director\composition"
$CharacterAssets = Join-Path $Project "master-director\assets\characters\violin-prince"
$Review = Join-Path $Project "review"
New-Item -ItemType Directory -Force -Path $Review | Out-Null

Push-Location $Animation
npm install --no-audit --no-fund
node build.mjs --project (Join-Path $Project "master-director\project.json") --out-dir $Composition
if ($LASTEXITCODE -ne 0) { throw "Motion composition build failed." }

New-Item -ItemType Directory -Force -Path (Join-Path $Composition "assets\characters"), (Join-Path $Composition "assets\fonts") | Out-Null
Copy-Item $CharacterAssets (Join-Path $Composition "assets\characters") -Recurse -Force
Copy-Item (Join-Path $Animation "..\assets\fonts\DMSans.woff2") (Join-Path $Composition "assets\fonts") -Force
Copy-Item (Join-Path $Animation "..\assets\fonts\DMSerifDisplay-Regular.woff2") (Join-Path $Composition "assets\fonts") -Force
Copy-Item (Join-Path $Animation "..\assets\fonts\DM-Sans-OFL.txt") (Join-Path $Composition "assets\fonts") -Force
Copy-Item (Join-Path $Animation "..\assets\fonts\DM-Serif-Display-OFL.txt") (Join-Path $Composition "assets\fonts") -Force

$Hyperframes = Join-Path $Animation "node_modules\.bin\hyperframes.cmd"
Push-Location $Composition
& $Hyperframes lint
if ($LASTEXITCODE -ne 0) { throw "HyperFrames lint failed." }
& $Hyperframes render --output (Join-Path $Review "video-only.mp4") --fps 25 --quality standard
if ($LASTEXITCODE -ne 0) { throw "HyperFrames render failed." }
Pop-Location
Pop-Location
```

### 5. Mix the original recording and run final media QA

```powershell
$VideoOnly = Join-Path $Review "video-only.mp4"
$FinalVideo = Join-Path $Review "creator-music-video-review.mp4"
$MotionReport = Join-Path $Composition "motion-report.json"
$QAReport = Join-Path $Review "master-director-render-qa.json"

ffmpeg -hide_banner -loglevel error -y `
  -i $VideoOnly -i $Audio `
  -map 0:v:0 -map 1:a:0 `
  -c:v copy -c:a aac -b:a 192k -shortest -movflags +faststart `
  $FinalVideo
if ($LASTEXITCODE -ne 0) { throw "Creator-audio mux failed." }

python "$Engine\verify_master_director_render.py" `
  --video $FinalVideo `
  --project (Join-Path $Project "master-director\project.json") `
  --motion-report $MotionReport `
  --report-output $QAReport
if ($LASTEXITCODE -ne 0) { throw "Final music-video media QA failed." }
```

For a music-video project, final QA confirms that narration remains absent; narration is
not a missing requirement. The report still keeps `production_ready=false` until the
creator has visually reviewed the actual song render and explicitly approves production.
Publishing and scheduling remain disabled.

