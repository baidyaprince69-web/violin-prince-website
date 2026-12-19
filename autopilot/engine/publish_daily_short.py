#!/usr/bin/env python3
"""Publish one verified Violin Prince Short directly to public YouTube.

The publisher consumes the rendered MP4 in the current runner. It never creates
a private-video copy or a public GitHub Release. A durable attempt marker is
pushed to main before the YouTube upload request; uncertain outcomes are never
retried automatically.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from publisher import youtube_upload
from youtube_channel_audit import (
    ChannelAuditError,
    DuplicateVideoFound,
    assert_title_absent,
)

ROOT = Path(__file__).resolve().parents[2]
TIMEZONE = "Asia/Kolkata"


class PublishBlocked(RuntimeError):
    """A daily Short failed a pre-upload publication gate."""


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PublishBlocked(f"{label} is missing or invalid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise PublishBlocked(f"{label} must be a JSON object.")
    return value


def _sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def _word_count(value: str) -> int:
    return len(re.findall(r"\b[\w’'-]+\b", str(value or "")))


def probe_video(path: Path) -> dict[str, Any]:
    """Independently inspect the actual MP4 using the runner's FFprobe binary."""
    command = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,codec_name,width,height,sample_rate",
        "-of", "json", str(path),
    ]
    try:
        result = subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=45
        )
        payload = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise PublishBlocked("FFprobe could not independently inspect the finished MP4.") from exc

    streams = payload.get("streams") or []
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    duration = float((payload.get("format") or {}).get("duration") or 0)
    if not video or not audio:
        raise PublishBlocked("The finished MP4 must contain both video and audio streams.")
    if (
        video.get("codec_name") != "h264"
        or int(video.get("width") or 0) != 720
        or int(video.get("height") or 0) != 1280
    ):
        raise PublishBlocked("The finished MP4 is not the expected 720x1280 H.264 vertical format.")
    if int(audio.get("sample_rate") or 0) < 22050:
        raise PublishBlocked("The finished MP4 audio sample rate is below the production contract.")
    if not 20 <= duration <= 25:
        raise PublishBlocked("The finished MP4 duration is outside the 20–25 second Shorts contract.")
    return {
        "status": "passed",
        "duration_seconds": round(duration, 3),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "video_codec": video["codec_name"],
        "audio_codec": audio.get("codec_name"),
        "audio_sample_rate": int(audio["sample_rate"]),
    }


def validate_daily_bundle(
    output_dir: str | Path,
    plan_path: str | Path,
    *,
    run_id: str,
    expected_slot_id: str,
    production_date: str | None = None,
    video_probe: dict[str, Any] | None = None,
    expected_privacy_status: str = "public",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], Path, dict[str, Any]]:
    """Validate the exact rendered asset, editorial provenance and requested YouTube visibility."""
    output = Path(output_dir)
    plan = _read_json(Path(plan_path), "Creative plan")
    manifest = _read_json(output / "publish-manifest.json", "Publisher manifest")
    provenance = _read_json(output / "asset-provenance.json", "Asset provenance")
    video = output / "violin-prince-short.mp4"

    today = production_date or datetime.now(ZoneInfo(TIMEZONE)).date().isoformat()
    if plan.get("production_date") != today:
        raise PublishBlocked(f"Production plan must be dated {today} ({TIMEZONE}).")
    if str(plan.get("slot_id") or "legacy-single") != expected_slot_id:
        raise PublishBlocked("The creative plan slot identity does not match the selected scheduled slot.")
    if str(manifest.get("run_id") or "") != str(run_id):
        raise PublishBlocked("Publisher manifest run ID does not match this GitHub Actions run.")
    if manifest.get("status") != "rendered" or manifest.get("publish_ready") is not True:
        raise PublishBlocked("The rendered manifest is not marked publish_ready.")
    preflight = manifest.get("publisher_preflight")
    if not isinstance(preflight, dict) or preflight.get("status") != "ready" or preflight.get("blockers"):
        blockers = (preflight or {}).get("blockers") or []
        raise PublishBlocked("Publisher preflight is not ready: " + json.dumps(blockers, ensure_ascii=False))
    expected_privacy = str(expected_privacy_status or "").strip().lower()
    if expected_privacy not in {"public", "private"}:
        raise PublishBlocked("The daily uploader supports only public or private YouTube visibility.")
    manifest_privacy = str(manifest.get("youtube_privacy") or "").strip().lower()
    if manifest_privacy != expected_privacy:
        raise PublishBlocked(
            f"The daily publication manifest does not explicitly request {expected_privacy} YouTube visibility."
        )
    plan_metadata = plan.get("publish_metadata")
    plan_metadata = plan_metadata if isinstance(plan_metadata, dict) else {}
    plan_privacy = str(plan_metadata.get("privacy_status") or plan.get("privacy_status") or "").strip().lower()
    if expected_privacy == "private" and plan_privacy != "private":
        raise PublishBlocked("The scheduled creative plan must explicitly request private YouTube visibility.")
    if plan_privacy and plan_privacy != expected_privacy:
        raise PublishBlocked("Creative-plan and publisher-manifest YouTube visibility do not match.")
    if manifest.get("made_for_kids") is not False:
        raise PublishBlocked("The plan does not match the channel's confirmed not-made-for-kids setting.")
    if manifest.get("format") != "9:16" or manifest.get("video_type") != "short":
        raise PublishBlocked("The publisher manifest does not describe a vertical YouTube Short.")
    if not isinstance(manifest.get("contains_synthetic_media"), bool):
        raise PublishBlocked("The manifest is missing a boolean synthetic-media declaration.")
    if not video.is_file() or video.stat().st_size < 4096:
        raise PublishBlocked("The rendered MP4 is missing or unexpectedly small.")

    factual = provenance.get("factual_provenance")
    if not isinstance(factual, dict) or factual.get("status") != "passed":
        raise PublishBlocked("Verified factual provenance is missing or did not pass.")
    sources = factual.get("sources")
    evidence = factual.get("narration_claim_evidence")
    evergreen_reference = (
        plan.get("evidence_mode") == "evergreen_reference"
        and plan.get("content_origin") == "curated_deterministic_evergreen_explainer"
    )
    required_publishers = 1 if evergreen_reference else 2
    evidence_sentences = {
        int(item.get("sentence_number") or 0)
        for item in evidence if isinstance(item, dict)
    } if isinstance(evidence, list) else set()
    publisher_domains = {
        str(item.get("publisher_domain") or "").casefold()
        for item in sources if isinstance(item, dict) and str(item.get("publisher_domain") or "").strip()
    } if isinstance(sources, list) else set()
    if (
        not isinstance(sources, list) or len(sources) < required_publishers
        or int(factual.get("independent_publisher_count") or 0) < required_publishers
        or len(publisher_domains) < required_publishers
        or not isinstance(evidence, list) or len(evidence) < 3
        or evidence_sentences != {2, 3, 4}
    ):
        requirement = "one authoritative evergreen reference" if evergreen_reference else "two independent publisher sources"
        raise PublishBlocked(
            "Publication requires " + requirement + " and exact evidence for narration sentences 2–4."
        )

    script = str(plan.get("narration_script") or "").strip()
    sentences = re.findall(r"[^.!?]+[.!?]+(?=\s|$)", script)
    if _word_count(script) != 35 or len(sentences) != 4:
        raise PublishBlocked("The publication plan does not meet the 35-word/four-sentence narration contract.")
    if str(plan.get("title") or "").strip() != str(manifest.get("title") or "").strip():
        raise PublishBlocked("Creative-plan title and publisher-manifest title do not match.")

    synthetic = provenance.get("synthetic_media")
    if not isinstance(synthetic, dict) or synthetic.get("contains_synthetic_media") is not True:
        raise PublishBlocked("Asset provenance does not declare the generated media accurately.")
    if manifest.get("contains_synthetic_media") is not synthetic.get("contains_synthetic_media"):
        raise PublishBlocked("Manifest and asset provenance synthetic-media declarations do not match.")
    assets = provenance.get("assets") or {}
    manifest_render_mode = str(manifest.get("render_mode") or "").casefold()
    asset_render_mode = str(assets.get("render_mode") or "").casefold()
    if manifest_render_mode and asset_render_mode and manifest_render_mode != asset_render_mode:
        raise PublishBlocked("Publisher manifest and asset provenance render modes do not match.")
    # Earlier public handoff manifests predate the explicit render_mode field.
    # Preserve their validated three-image contract as the legacy mode.
    render_mode = manifest_render_mode or asset_render_mode or "layered_images"
    if render_mode not in {"procedural_2d", "layered_images"}:
        raise PublishBlocked("Publisher manifest and asset provenance render modes are unsupported.")
    scene_images = assets.get("scene_images")
    if render_mode == "procedural_2d":
        if not isinstance(scene_images, list) or scene_images:
            raise PublishBlocked("Procedural animation must not contain generated scene-image assets.")
        procedural_scenes = assets.get("procedural_scenes")
        expected_shots = int(manifest.get("shot_count") or 0)
        authorization = plan.get("production_authorization") or {}
        graphics_only = (
            expected_slot_id in {"music-secrets", "production-tech", "melody-stories"}
            and authorization.get("mode") == "approved_public_motion_graphics"
            and authorization.get("visual_provider") == "local_vector"
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(authorization.get("illustration_approval_sha256") or "")))
        )
        minimum_shots, maximum_shots = (3, 8) if graphics_only else (8, 18)
        if not isinstance(procedural_scenes, list) or not minimum_shots <= expected_shots <= maximum_shots or len(procedural_scenes) != expected_shots:
            raise PublishBlocked(
                f"Procedural provenance must describe all {minimum_shots}–{maximum_shots} rendered animated scenes."
            )
        for scene_record in procedural_scenes:
            if (
                not isinstance(scene_record, dict)
                or scene_record.get("origin") != "native_motion_hyperframes_procedural_scene"
                or scene_record.get("provider") != "Violin Prince procedural 2D renderer"
                or scene_record.get("rights_status") != "original_procedural_vector_animation"
                or int(scene_record.get("animated_object_count") or 0) < 2
                or not str(scene_record.get("environment") or "")
            ):
                raise PublishBlocked("A procedural scene is missing its authored motion or environment provenance.")
        rig = assets.get("character_rig") or {}
        if graphics_only:
            if (
                int(rig.get("character_count") or 0) != 0
                or rig.get("approval_status") not in {"not_required", "not_applicable"}
                or str(rig.get("bundle_sha256") or "")
                or str(rig.get("approval_sha256") or "")
            ):
                raise PublishBlocked("Educational motion-graphics provenance must truthfully identify that no presenter rig was used.")
            instrument_scene_count = sum(
                1 for item in procedural_scenes
                if isinstance(item, dict) and int(item.get("instrument_object_count") or 0) > 0
            )
            if instrument_scene_count < 2:
                raise PublishBlocked("Educational motion-graphics production must show a violin prop in at least two rendered shots.")
            for scene_record in procedural_scenes:
                required_concepts = scene_record.get("required_visual_concepts")
                selected_ids = scene_record.get("selected_visual_asset_ids")
                required_mode = str(scene_record.get("required_vector_mode") or "")
                plate_id = str(scene_record.get("selected_vector_plate_id") or "")
                if (
                    scene_record.get("strict_visual_requirements") is not True
                    or not isinstance(required_concepts, list) or not required_concepts
                    or not isinstance(selected_ids, list) or plate_id not in selected_ids
                    or not plate_id.startswith("plate.")
                    or not required_mode
                    or str(scene_record.get("selected_vector_plate_mode") or "") != required_mode
                    or int(scene_record.get("asset_gap_count") or 0) != 0
                ):
                    raise PublishBlocked(
                        "Every educational procedural scene must carry a strictly matched local visual plate, "
                        "its required topic concepts, and zero visual asset gaps."
                    )
        elif (
            rig.get("approval_status") != "approved"
            or not re.fullmatch(r"[0-9a-f]{64}", str(rig.get("bundle_sha256") or ""))
            or not re.fullmatch(r"[0-9a-f]{64}", str(rig.get("approval_sha256") or ""))
        ):
            raise PublishBlocked("The procedural presenter rig does not have a valid creator-approved asset fingerprint.")
        music_sync = assets.get("music_sync")
        cue_count = int(music_sync.get("cue_count") or 0) if isinstance(music_sync, dict) else 0
        rendered_count = int(music_sync.get("rendered_motion_track_count") or 0) if isinstance(music_sync, dict) else 0
        sync_cues = music_sync.get("cues") if isinstance(music_sync, dict) else None
        if (
            not isinstance(music_sync, dict)
            or music_sync.get("status") != "passed"
            or music_sync.get("motion_report_status") != "passed"
            or music_sync.get("measured_audio_sync_verified") is not True
            or cue_count < 2
            or rendered_count != cue_count
            or manifest.get("music_sync_event_count") != cue_count
            or not isinstance(sync_cues, list)
            or len(sync_cues) != cue_count
        ):
            raise PublishBlocked("Procedural animation must prove measured music-sync timing and one rendered Motion track per cue.")
        last_sync_time = -1.0
        for cue in sync_cues:
            if not isinstance(cue, dict):
                raise PublishBlocked("Procedural music-sync provenance contains an invalid cue.")
            cue_time = cue.get("time_seconds")
            alignment_error = cue.get("alignment_error_seconds")
            if (
                not isinstance(cue_time, (int, float)) or isinstance(cue_time, bool)
                or not 0 <= float(cue_time) < float(manifest.get("duration_seconds") or 0) - 0.08
                or float(cue_time) <= last_sync_time
                or cue.get("timing_source") not in {
                    "decoded_audio_beat_grid",
                    "decoded_audio_phase_grid",
                    "decoded_audio_onset",
                    "verified_audio_arrangement_event_map",
                }
                or not isinstance(alignment_error, (int, float)) or isinstance(alignment_error, bool)
                or not 0 <= float(alignment_error) <= 0.45
                or not str(cue.get("event") or "").strip()
                or not str(cue.get("reason") or "").strip()
            ):
                raise PublishBlocked("Procedural music-sync cues are not ordered, measured, or within the allowed alignment error.")
            last_sync_time = float(cue_time)
    else:
        if not isinstance(scene_images, list) or len(scene_images) != 3:
            raise PublishBlocked("Legacy illustration provenance must describe the three rendered scene illustrations.")
        for image_record in scene_images:
            if (
                not isinstance(image_record, dict)
                or image_record.get("origin") != "locally_generated_vector_artwork"
                or image_record.get("provider") != "Violin Prince local vector illustrator"
                or image_record.get("model") != "violin-prince-vector-illustrator-v1"
                or image_record.get("rights_status") != "original_locally_generated_vector_artwork"
                or not re.fullmatch(r"[0-9a-f]{64}", str(image_record.get("sha256") or ""))
            ):
                raise PublishBlocked("Scene illustration provenance does not match the creator-approved local vector renderer.")
    soundtrack = assets.get("soundtrack") or {}
    if soundtrack.get("rights_status") not in {
        "cc0_license_recorded_from_pinned_sample_manifest",
        "locally_procedurally_generated_audio",
    }:
        raise PublishBlocked("Soundtrack provenance does not contain an accepted rights record.")

    final_record = assets.get("final_video") or {}
    digest, size = _sha256(video)
    if final_record.get("sha256") != digest:
        raise PublishBlocked("Final MP4 SHA-256 does not match asset provenance.")
    if final_record.get("size_bytes") is not None and int(final_record["size_bytes"]) != size:
        raise PublishBlocked("Final MP4 size does not match asset provenance.")

    quality = video_probe if video_probe is not None else probe_video(video)
    if quality.get("status") != "passed":
        raise PublishBlocked("Independent final-video inspection did not pass.")
    maximum_duration = 60 if render_mode == "procedural_2d" else 25
    if (
        quality.get("width") != 720 or quality.get("height") != 1280
        or quality.get("video_codec") != "h264"
        or not 20 <= float(quality.get("duration_seconds") or 0) <= maximum_duration
    ):
        raise PublishBlocked("Independent final-video inspection does not match the Shorts format contract.")

    metadata = {
        "title": str(manifest.get("title") or "").strip()[:100],
        "description": str(manifest.get("description") or "").strip()[:5000],
        "tags": manifest.get("tags") if isinstance(manifest.get("tags"), list) else [],
        "category_id": str(manifest.get("category_id") or "10"),
        "default_language": str(manifest.get("default_language") or "en"),
        "privacy_status": expected_privacy,
        "made_for_kids": False,
    }
    if not metadata["title"] or not metadata["description"]:
        raise PublishBlocked("A public YouTube title and description are required.")
    if len(metadata["tags"]) < 3:
        raise PublishBlocked("At least three validated YouTube tags are required.")
    plan["publish_metadata"] = metadata
    plan["made_for_kids"] = False
    plan["contains_synthetic_media"] = True
    return manifest, provenance, plan, video, {
        "sha256": digest, "size_bytes": size, "youtube_metadata": metadata,
        "video_quality": quality,
    }


def _git_commit(paths: list[str], message: str) -> None:
    """Persist a publication marker/receipt on main before/after the API call."""
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], cwd=ROOT, check=True)
    subprocess.run(
        ["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
        cwd=ROOT, check=True,
    )
    # Stage and commit only the named attempt/receipt files first. A newly
    # created receipt is untracked, and rebasing before staging/committing it
    # makes Git abort with "cannot rebase: You have unstaged changes".
    subprocess.run(["git", "add", "--", *paths], cwd=ROOT, check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
    if staged.returncode == 0:
        raise PublishBlocked("No durable publication record was staged; refusing to upload.")
    subprocess.run(["git", "commit", "-m", message], cwd=ROOT, check=True)
    # The commit leaves the named receipt paths clean. Only then synchronize
    # with main and push; the API request is not started until the attempt
    # marker commit has reached the remote branch.
    subprocess.run(["git", "fetch", "origin", "main"], cwd=ROOT, check=True)
    subprocess.run(["git", "rebase", "origin/main"], cwd=ROOT, check=True)

    last_error = ""
    for _attempt in range(3):
        pushed = subprocess.run(
            ["git", "push", "origin", "HEAD:main"],
            cwd=ROOT, capture_output=True, text=True,
        )
        if pushed.returncode == 0:
            return
        last_error = (pushed.stderr or pushed.stdout or "git push failed")[-1200:]
        subprocess.run(["git", "fetch", "origin", "main"], cwd=ROOT, check=True)
        subprocess.run(["git", "rebase", "origin/main"], cwd=ROOT, check=True)
    raise PublishBlocked("Could not persist the publication guard/receipt to main: " + last_error)


def _summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text.rstrip() + "\n")


def publish_daily_short(
    output_dir: str | Path,
    plan_path: str | Path,
    *,
    run_id: str,
    expected_slot_id: str,
    production_date: str | None = None,
) -> dict[str, Any]:
    if os.environ.get("GITHUB_REF_NAME") != "main":
        raise PublishBlocked("Scheduled public publication must execute from main.")
    if os.environ.get("YOUTUBE_PRIVACY_STATUS", "").strip().lower() != "public":
        raise PublishBlocked("YOUTUBE_PRIVACY_STATUS must be explicitly set to public.")
    expected_channel = os.environ.get("YOUTUBE_EXPECTED_CHANNEL_ID", "").strip()
    if not expected_channel:
        raise PublishBlocked("YOUTUBE_EXPECTED_CHANNEL_ID is not configured.")

    manifest, provenance, plan, video, audit = validate_daily_bundle(
        output_dir, plan_path,
        run_id=run_id,
        expected_slot_id=expected_slot_id,
        production_date=production_date,
    )
    title = str(plan["publish_metadata"]["title"])
    identity = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{run_id}-{expected_slot_id}").strip("-")
    attempt_dir = ROOT / ".autopilot/publication-attempts"
    receipt_dir = ROOT / ".autopilot/publication-receipts"
    attempt_path = attempt_dir / f"{identity}.json"
    receipt_path = receipt_dir / f"{identity}.json"

    if receipt_path.is_file():
        receipt = _read_json(receipt_path, "Existing publication receipt")
        if receipt.get("status") == "uploaded" and receipt.get("sha256") == audit["sha256"]:
            _summary("## Already published\n\nA durable receipt already exists for this exact production run and video.")
            return receipt
        raise PublishBlocked("An existing publication receipt conflicts with this production asset.")
    if attempt_path.is_file():
        raise PublishBlocked("A durable upload attempt exists without a final receipt. Check YouTube manually; automatic retries are blocked.")

    os.environ["YOUTUBE_EXPECTED_CHANNEL_ID"] = expected_channel
    try:
        duplicate_check = assert_title_absent(title)
    except DuplicateVideoFound as exc:
        matches = json.dumps(exc.matches[:5], ensure_ascii=False)
        raise PublishBlocked("A video with this exact title already exists on the channel; publication blocked: " + matches) from exc
    except ChannelAuditError as exc:
        raise PublishBlocked("YouTube channel/duplicate audit failed; publication blocked: " + str(exc)) from exc

    attempt = {
        "schema_version": 1,
        "status": "attempting",
        "run_id": str(run_id),
        "production_date": str(plan.get("production_date") or ""),
        "slot_id": expected_slot_id,
        "title": title,
        "youtube_channel_id": expected_channel,
        "privacy_status": "public",
        "sha256": audit["sha256"],
        "size_bytes": audit["size_bytes"],
        "duplicate_check": duplicate_check,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "note": "Committed before the YouTube API request. An uncertain outcome must be checked manually; no automatic retry is allowed.",
    }
    attempt_dir.mkdir(parents=True, exist_ok=True)
    attempt_path.write_text(json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _git_commit(
        [str(attempt_path.relative_to(ROOT))],
        f"Record YouTube publication attempt {identity}",
    )

    try:
        upload = youtube_upload(video, plan)
        video_id = str(upload.get("id") or "").strip()
        video_url = str(upload.get("url") or "").strip()
        if upload.get("ok") is False or not video_id or not video_url:
            raise PublishBlocked("YouTube did not confirm the uploaded video ID and URL.")
    except Exception as exc:
        receipt = {
            "schema_version": 1,
            "status": "outcome_unknown",
            "provider": "youtube_data_api",
            "run_id": str(run_id),
            "production_date": str(plan.get("production_date") or ""),
            "slot_id": expected_slot_id,
            "title": title,
            "youtube_channel_id": expected_channel,
            "privacy_status": "public",
            "sha256": audit["sha256"],
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "error": re.sub(r"\s+", " ", str(exc))[:500],
            "retry_allowed": False,
        }
        receipt_dir.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _git_commit(
            [str(receipt_path.relative_to(ROOT))],
            f"Record uncertain YouTube publication outcome {identity}",
        )
        raise PublishBlocked(
            "The YouTube upload outcome is uncertain. A durable no-retry receipt was saved; check the channel before any further action."
        ) from exc

    actual_privacy = str(upload.get("privacy_status") or "").strip().lower()
    if actual_privacy != "public":
        receipt = {
            "schema_version": 1,
            "status": "uploaded_visibility_mismatch",
            "provider": "youtube_data_api",
            "run_id": str(run_id),
            "production_date": str(plan.get("production_date") or ""),
            "slot_id": expected_slot_id,
            "youtube_video_id": video_id,
            "youtube_video_url": video_url,
            "youtube_channel_id": expected_channel,
            "title": title,
            "requested_privacy_status": "public",
            "returned_privacy_status": actual_privacy or "not returned",
            "sha256": audit["sha256"],
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "retry_allowed": False,
            "note": "YouTube returned an upload ID but did not confirm public visibility. Do not retry or publish another copy; inspect this exact video.",
        }
        receipt_dir.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        attempt.update({
            "status": "uploaded_visibility_mismatch",
            "youtube_video_id": video_id,
            "youtube_video_url": video_url,
            "returned_privacy_status": actual_privacy or "not returned",
        })
        attempt_path.write_text(json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _git_commit(
            [str(attempt_path.relative_to(ROOT)), str(receipt_path.relative_to(ROOT))],
            f"Record YouTube visibility mismatch {identity}",
        )
        raise PublishBlocked(
            "YouTube accepted the upload but did not confirm public visibility. A no-retry receipt was saved; inspect this exact video manually."
        )

    receipt = {
        "schema_version": 1,
        "status": "uploaded",
        "provider": "youtube_data_api",
        "run_id": str(run_id),
        "production_date": str(plan.get("production_date") or ""),
        "slot_id": expected_slot_id,
        "youtube_video_id": video_id,
        "youtube_video_url": video_url,
        "youtube_channel_id": expected_channel,
        "title": title,
        "privacy_status": actual_privacy,
        "sha256": audit["sha256"],
        "size_bytes": audit["size_bytes"],
        "duplicate_check": duplicate_check,
        "factual_provenance": {
            "independent_publisher_count": (provenance.get("factual_provenance") or {}).get("independent_publisher_count"),
            "source_count": len((provenance.get("factual_provenance") or {}).get("sources") or []),
        },
        "uploaded_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    receipt_dir.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    attempt["status"] = "uploaded"
    attempt["youtube_video_id"] = video_id
    attempt["youtube_video_url"] = video_url
    attempt["completed_at_utc"] = receipt["uploaded_at_utc"]
    attempt_path.write_text(json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _git_commit(
        [str(attempt_path.relative_to(ROOT)), str(receipt_path.relative_to(ROOT))],
        f"Save YouTube publication receipt {identity}",
    )
    _summary(
        "## Violin Prince Short published publicly on YouTube\n\n"
        f"- **Title:** {title}\n"
        f"- **YouTube:** {video_url}\n"
        f"- **Channel:** {expected_channel}\n"
        f"- **Slot:** {expected_slot_id}\n"
        f"- **SHA-256:** {audit['sha256']}\n"
        "- **Private video copy:** not created\n"
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--slot-id", required=True)
    parser.add_argument("--production-date", default="")
    args = parser.parse_args()

    try:
        if not re.fullmatch(r"\d{6,20}", str(args.run_id)):
            raise PublishBlocked("A numeric GitHub Actions run ID is required.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(args.slot_id)):
            raise PublishBlocked("A valid daily slot ID is required.")
        publish_daily_short(
            args.output_dir,
            args.plan,
            run_id=str(args.run_id),
            expected_slot_id=str(args.slot_id),
            production_date=args.production_date or None,
        )
        return 0
    except (PublishBlocked, OSError, ValueError, subprocess.CalledProcessError) as exc:
        message = "PUBLIC YOUTUBE PUBLICATION BLOCKED: " + str(exc)
        print(message, file=sys.stderr)
        _summary("## Public YouTube publication blocked\n\n" + message)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
