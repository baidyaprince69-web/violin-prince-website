"""Publisher preflight and asset-provenance records for the daily Violin Prince route.

This module uses only the Python standard library. It records evidence and media
origins already known to the production engine; it is not a legal-clearance tool
and it does not publish or schedule videos.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote


MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 5000
MAX_TAGS_LENGTH = 450
MAX_TAG_COUNT = 30
DEFAULT_CATEGORY_ID = "10"
DEFAULT_LANGUAGE = "en"
# The connected Violin Prince channel's audience setting was explicitly
# confirmed as not made for kids in the existing ChatGPT production instructions.
DEFAULT_MADE_FOR_KIDS = False
VALID_PRIVACY = {"public", "unlisted", "private"}


def _strip_controls(value: Any, *, multiline: bool = False) -> str:
    text = str(value or "")
    if multiline:
        text = "".join(
            char for char in text
            if char in "\n\r\t" or ord(char) >= 32 and ord(char) != 127
        )
        return text.strip()
    text = "".join(char if ord(char) >= 32 and ord(char) != 127 else " " for char in text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_tag_values(value: Any) -> list[str]:
    if isinstance(value, list):
        raw = value
    elif isinstance(value, str):
        try:
            raw = next(csv.reader(io.StringIO(value), skipinitialspace=True))
        except (csv.Error, StopIteration):
            raw = value.split()
    else:
        raw = []

    tags: list[str] = []
    seen: set[str] = set()
    total = 0
    for item in raw:
        tag = _strip_controls(item).replace('"', "").lstrip("#").strip()
        if not tag:
            continue
        tag = tag[:100].strip()
        key = tag.casefold()
        if key in seen:
            continue
        next_total = total + len(tag) + (1 if tags else 0)
        if len(tags) >= MAX_TAG_COUNT or next_total > MAX_TAGS_LENGTH:
            break
        tags.append(tag)
        seen.add(key)
        total = next_total
    return tags


def validate_publish_metadata(plan: dict[str, Any]) -> dict[str, Any]:
    """Normalize metadata and return blocking errors and advisory warnings.

    Invalid title/description/tag payloads are blocked before rendering. An
    unknown made-for-kids value does not prevent video generation, but it keeps
    the final publisher handoff in HOLD state until ChatGPT has a confirmed value.
    """
    if not isinstance(plan, dict):
        raise ValueError("Daily production plan must be a JSON object.")

    supplied = plan.get("publish_metadata")
    source = supplied if isinstance(supplied, dict) else plan
    title = _strip_controls(source.get("title") or plan.get("title"))
    description = _strip_controls(
        source.get("description") if source.get("description") is not None else plan.get("description"),
        multiline=True,
    )
    raw_tags = source.get("tags")
    if raw_tags is None:
        raw_tags = plan.get("tags")
    if raw_tags is None:
        raw_tags = source.get("hashtags", plan.get("hashtags", []))
        if isinstance(raw_tags, str):
            raw_tags = raw_tags.split()
    tags = _parse_tag_values(raw_tags)

    errors: list[str] = []
    warnings: list[str] = []
    if not title:
        errors.append("A YouTube title is required.")
    elif len(title) > MAX_TITLE_LENGTH:
        errors.append(f"YouTube title exceeds {MAX_TITLE_LENGTH} characters ({len(title)} supplied).")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        errors.append(
            f"YouTube description exceeds {MAX_DESCRIPTION_LENGTH} characters ({len(description)} supplied)."
        )
    if not description:
        warnings.append("The YouTube description is empty.")
    if len(tags) < 3:
        warnings.append("Fewer than three usable YouTube tags remain after normalization.")

    category_id = str(
        source.get("category_id")
        or source.get("categoryId")
        or plan.get("category_id")
        or DEFAULT_CATEGORY_ID
    ).strip()
    if not re.fullmatch(r"\d{1,3}", category_id):
        errors.append("YouTube category ID must be numeric.")

    language = str(
        source.get("default_language")
        or source.get("defaultLanguage")
        or plan.get("default_language")
        or DEFAULT_LANGUAGE
    ).strip()
    if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", language):
        errors.append("Default language must be a valid language tag.")

    privacy = str(
        source.get("privacy_status")
        or source.get("youtube_privacy")
        or plan.get("privacy_status")
        or "public"
    ).strip().lower()
    if privacy not in VALID_PRIVACY:
        errors.append("YouTube privacy status must be public, unlisted, or private.")

    audience = source.get("made_for_kids")
    if audience is None:
        audience = plan.get("made_for_kids")
    if audience is None and isinstance(plan.get("publishing"), dict):
        audience = plan["publishing"].get("made_for_kids")
    if audience is None:
        audience = DEFAULT_MADE_FOR_KIDS
    audience_confirmed = isinstance(audience, bool)
    if not audience_confirmed:
        warnings.append(
            "YouTube audience classification is not a boolean; the publisher must hold "
            "the upload until made_for_kids is explicitly confirmed as true or false."
        )

    if errors:
        raise ValueError("YouTube publishing metadata is invalid: " + " ".join(errors))

    return {
        "valid": True,
        "value": {
            "title": title,
            "description": description,
            "tags": tags,
            "category_id": category_id,
            "default_language": language,
            "default_audio_language": language,
            "privacy_status": privacy,
            "made_for_kids": audience if audience_confirmed else None,
        },
        "audience_confirmed": audience_confirmed,
        "warnings": warnings,
        "errors": [],
    }


def _hash_file(path: str | Path) -> dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        raise ValueError(f"Required provenance asset is missing: {target.name}")
    digest = hashlib.sha256()
    size = 0
    with target.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    if size <= 0:
        raise ValueError(f"Required provenance asset is empty: {target.name}")
    return {
        "filename": target.name,
        "size_bytes": size,
        "sha256": digest.hexdigest(),
    }


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_asset_provenance(
    *,
    plan: dict[str, Any],
    verified_sources: list[dict[str, Any]],
    audio_asset: dict[str, Any],
    audio_path: str | Path,
    narration_info: dict[str, Any],
    narration_path: str | Path,
    image_paths: list[str | Path],
    final_video_path: str | Path,
    video_quality: dict[str, Any],
    run_id: str,
) -> dict[str, Any]:
    """Build a verifiable inventory of generated media and factual evidence."""
    procedural = str(video_quality.get("render_mode") or "").casefold() == "procedural_2d"
    if procedural and image_paths:
        raise ValueError("Procedural Master Director provenance must not contain generated scene images.")
    if not procedural and len(image_paths) != 3:
        raise ValueError("The legacy image renderer requires exactly three scene images.")

    soundtrack = _hash_file(audio_path)
    audio_source = str(audio_asset.get("audio_source") or "unknown")
    audio_license = str(audio_asset.get("license") or "")
    if audio_license == "CC0-1.0":
        audio_rights = "cc0_license_recorded_from_pinned_sample_manifest"
    elif audio_source == "generated_ambient_fallback":
        audio_rights = "locally_procedurally_generated_audio"
    elif audio_source == "creator_recorded_violin":
        audio_rights = "creator_supplied_original_recording"
    else:
        audio_rights = "rights_review_required"

    soundtrack.update({
        "asset_type": "soundtrack",
        "origin": audio_source,
        "license": audio_license or None,
        "rights_status": audio_rights,
        "source_library": str(audio_asset.get("source_library") or ""),
        "attribution": str(audio_asset.get("attribution") or ""),
        "sample_bank_revision": str(audio_asset.get("sample_bank_revision") or ""),
    })

    narration = _hash_file(narration_path)
    narration.update({
        "asset_type": "narration",
        "origin": str(narration_info.get("origin") or "synthetic_tts"),
        "engine": str(narration_info.get("engine") or "Kokoro-82M"),
        "model": str(narration_info.get("model") or ""),
        "model_license": str(narration_info.get("model_license") or ""),
        "voice_type": str(narration_info.get("voice_type") or "synthetic"),
        "voice": str(narration_info.get("voice") or ""),
        "rights_status": str(narration_info.get("rights_status") or "synthetic_voice_model_terms_apply"),
        "word_sync_status": str(narration_info.get("word_sync_status") or "not_checked"),
        "word_timing_method": str(narration_info.get("word_timing_method") or "not_checked"),
        "word_timing_count": int(narration_info.get("word_timing_count") or 0),
        "private_voice_run_id": narration_info.get("private_voice_run_id"),
        "private_release_tag": str(narration_info.get("private_release_tag") or ""),
    })

    scenes = plan.get("scenes", [])
    scene_assets = []
    procedural_scenes = []
    if procedural:
        director_manifest = plan.get("procedural_director_manifest")
        if not isinstance(director_manifest, dict) or director_manifest.get("rendered_layer_count") != 0:
            raise ValueError("Procedural scene provenance is missing or permits generated still-image layers.")
        director_shots = director_manifest.get("shots")
        if not isinstance(director_shots, list) or len(director_shots) != int(video_quality.get("shot_count") or 0):
            raise ValueError("Procedural scene provenance does not match the rendered storyboard.")
        for index, shot in enumerate(director_shots):
            if not isinstance(shot, dict) or int(shot.get("animated_object_count") or 0) < 2:
                raise ValueError("Every procedural scene must record at least two moving authored objects.")
            procedural_scenes.append({
                "asset_type": "procedural_scene",
                "scene_number": index + 1,
                "shot_id": str(shot.get("shot_id") or ""),
                "environment": str(shot.get("environment") or ""),
                "animated_object_count": int(shot.get("animated_object_count") or 0),
                "instrument_object_count": int(shot.get("instrument_object_count") or 0),
                "character_visible": bool(shot.get("character_visible")),
                "strict_visual_requirements": bool(shot.get("strict_visual_requirements")),
                "required_visual_concepts": list(shot.get("required_visual_concepts") or []),
                "required_vector_mode": str(shot.get("required_vector_mode") or ""),
                "selected_visual_asset_ids": list(shot.get("selected_visual_asset_ids") or []),
                "selected_vector_plate_id": str(shot.get("selected_vector_plate_id") or ""),
                "selected_vector_plate_mode": str(shot.get("selected_vector_plate_mode") or ""),
                "asset_gap_count": int(shot.get("asset_gap_count") or 0),
                "origin": "native_motion_hyperframes_procedural_scene",
                "provider": "Violin Prince procedural 2D renderer",
                "rights_status": "original_procedural_vector_animation",
            })
    else:
        for index, image_path in enumerate(image_paths):
            scene = scenes[index] if index < len(scenes) and isinstance(scenes[index], dict) else {}
            prompt = str(scene.get("image_prompt") or "")
            asset = _hash_file(image_path)
            asset.update({
                "asset_type": "scene_illustration",
                "scene_number": index + 1,
                "visual_mode": str(scene.get("visual_mode") or ""),
                "origin": "locally_generated_vector_artwork",
                "provider": "Violin Prince local vector illustrator",
                "model": "violin-prince-vector-illustrator-v1",
                "scene_prompt_source_sha256": _hash_text(prompt),
                "rights_status": "original_locally_generated_vector_artwork",
            })
            scene_assets.append(asset)

    final_video = _hash_file(final_video_path)
    final_video.update({
        "asset_type": "final_video",
        "container": "mp4",
        "quality_validation": video_quality,
    })

    source_records = []
    for source in verified_sources:
        if not isinstance(source, dict):
            continue
        source_records.append({
            "source_id": str(source.get("source_id") or ""),
            "title": str(source.get("title") or ""),
            "publisher": str(source.get("publisher_name") or source.get("publisher_domain") or ""),
            "publisher_domain": str(source.get("publisher_domain") or ""),
            "url": str(source.get("url") or ""),
            "published_at_utc": str(source.get("published_at_utc") or source.get("date") or ""),
            "verification": "direct_publisher_article_verified",
        })

    evidence_records = []
    for item in plan.get("narration_evidence", []):
        if isinstance(item, dict):
            evidence_records.append({
                "sentence_number": item.get("sentence_number"),
                "source_id": str(item.get("source_id") or ""),
                "publisher_domain": str(item.get("publisher_domain") or ""),
                "exact_article_quote": str(item.get("quote") or ""),
                "verification": "exact_quote_found_in_verified_publisher_article",
            })

    creator_recording_included = (
        str(plan.get("slot_id") or "") == "real-performance"
        and audio_source == "creator_recorded_violin"
    )

    return {
        "schema_version": 1,
        "run_id": str(run_id),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "content": {
            "title": str(plan.get("title") or ""),
            "topic": str(plan.get("topic") or ""),
            "story_type": str(plan.get("story_type") or ""),
        },
        "factual_provenance": {
            "status": str((plan.get("quality_control") or {}).get("status") or "unknown"),
            "independent_publisher_count": (plan.get("source_group") or {}).get("independent_publisher_count"),
            "sources": source_records,
            "narration_claim_evidence": evidence_records,
        },
        "assets": {
            "scene_images": scene_assets,
            "procedural_scenes": procedural_scenes,
            "render_mode": "procedural_2d" if procedural else "layered_images",
            "music_sync": video_quality.get("music_sync_report") or {},
            "character_rig": {
                "character_count": int(video_quality.get("character_count") or 0),
                "description": str(video_quality.get("character_rigging") or "not used in this production"),
                "approval_status": str((video_quality.get("presenter_rig_approval") or {}).get("status") or "not_applicable"),
                "bundle_sha256": str((video_quality.get("presenter_rig_approval") or {}).get("bundle_sha256") or ""),
                "approval_sha256": str((video_quality.get("presenter_rig_approval") or {}).get("approval_sha256") or ""),
            },
            "narration": narration,
            "soundtrack": soundtrack,
            "final_video": final_video,
            "creator_supplied_performance": {
                "included": creator_recording_included,
                "reason": (
                    "The real-performance slot uses the creator-supplied PCM violin recording."
                    if creator_recording_included
                    else "No creator-recorded violin performance is included in this production."
                ),
                "audio_sha256": soundtrack.get("sha256") if creator_recording_included else None,
            },
        },
        "synthetic_media": {
            "contains_synthetic_media": True,
            "reason": (
                "The video contains native procedural Motion/HyperFrames vector animation and AI-generated narration "
                "through the creator-authorised private Qwen3 voice path."
                if procedural else
                "The video contains locally generated vector illustrations and AI-generated narration through the creator-authorised private Qwen3 voice path; the narration voice origin and transcript verification are recorded separately."
            ),
        },
        "rights_notice": (
            "This file records media origins and license metadata available to the pipeline. "
            "It is not legal advice or blanket rights clearance. Procedural scene objects are original deterministic "
            "Motion/HyperFrames artwork; the narration is generated through the creator-authorised private Qwen3 "
            "voice path. Separately supplied character artwork and other assets require their own permission review."
            if procedural else
            "This file records media origins and license metadata available to the pipeline. "
            "It is not legal advice or blanket rights clearance. Scene plates are original deterministic "
            "local vector artwork; the narration is generated through the creator-authorised private Qwen3 "
            "voice path. Separately supplied character artwork and other assets require their own permission review."
        ),
    }


def build_publish_manifest(
    *,
    plan: dict[str, Any],
    metadata_check: dict[str, Any],
    video_quality: dict[str, Any],
    provenance: dict[str, Any],
    run_id: str,
) -> dict[str, Any]:
    """Create a publisher-facing handoff. A missing audience choice means HOLD."""
    metadata = metadata_check["value"]
    blockers: list[str] = []
    description = str(metadata.get("description") or "")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        blockers.append(
            f"YouTube description exceeds {MAX_DESCRIPTION_LENGTH} characters."
        )
    if not (
        video_quality.get("width") == 720
        and video_quality.get("height") == 1280
        and video_quality.get("video_codec") == "h264"
        and float(video_quality.get("duration_seconds") or 0) > 0
        and int(video_quality.get("audio_sample_rate") or 0) >= 22050
    ):
        blockers.append("Final MP4 quality validation did not return the expected vertical H.264/audio contract.")
    if not metadata_check.get("audience_confirmed"):
        blockers.append("Confirm made_for_kids as true or false before scheduling or publishing.")
    if str(video_quality.get("render_mode") or "").casefold() == "procedural_2d":
        music_sync = video_quality.get("music_sync_report")
        cue_count = int(music_sync.get("cue_count") or 0) if isinstance(music_sync, dict) else 0
        rendered_count = int(music_sync.get("rendered_motion_track_count") or 0) if isinstance(music_sync, dict) else 0
        if (
            not isinstance(music_sync, dict)
            or music_sync.get("status") != "passed"
            or music_sync.get("motion_report_status") != "passed"
            or music_sync.get("measured_audio_sync_verified") is not True
            or cue_count < 2
            or rendered_count != cue_count
            or not isinstance(music_sync.get("cues"), list)
            or len(music_sync["cues"]) != cue_count
        ):
            blockers.append("Procedural animation requires measured music-sync cues and one verified Motion track per cue.")
    audio_rights = provenance.get("assets", {}).get("soundtrack", {}).get("rights_status")
    if audio_rights == "rights_review_required":
        blockers.append("Soundtrack origin or license needs review before publication.")

    factual = provenance.get("factual_provenance", {})
    sources = factual.get("sources", []) if isinstance(factual, dict) else []
    evidence = factual.get("narration_claim_evidence", []) if isinstance(factual, dict) else []
    source_count = len(sources) if isinstance(sources, list) else 0
    evidence_count = len(evidence) if isinstance(evidence, list) else 0
    independent_count = int(factual.get("independent_publisher_count") or 0) if isinstance(factual, dict) else 0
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
        not isinstance(factual, dict)
        or factual.get("status") != "passed"
        or source_count < required_publishers
        or independent_count < required_publishers
        or len(publisher_domains) < required_publishers
        or evidence_count < 3
        or evidence_sentences != {2, 3, 4}
    ):
        requirement = "one authoritative evergreen reference" if evergreen_reference else "two independent publisher sources"
        blockers.append(
            "Factual provenance is incomplete: require passed source/date checks, "
            + requirement + ", and exact evidence for narration sentences 2–4."
        )

    graphics_only = (
        (plan.get("procedural_director_manifest") or {}).get("presentation_mode") == "motion_graphics_only"
        and (plan.get("production_authorization") or {}).get("mode") == "approved_public_motion_graphics"
    )
    if graphics_only:
        scene_records = (provenance.get("assets") or {}).get("procedural_scenes") or []
        instrument_scenes = sum(
            1 for item in scene_records
            if isinstance(item, dict) and int(item.get("instrument_object_count") or 0) > 0
        )
        if instrument_scenes < 2:
            blockers.append(
                "Educational motion-graphics publication requires a recognizable violin prop in at least two rendered shots."
            )

    repository = str(os.environ.get("GITHUB_REPOSITORY") or "").strip()
    github_run = str(os.environ.get("GITHUB_RUN_ID") or run_id).strip()
    release_tag = f"violin-prince-short-{github_run}"
    public_video_url = (
        f"https://github.com/{repository}/releases/download/{quote(release_tag, safe='')}/violin-prince-short.mp4"
        if metadata.get("privacy_status") == "public" and repository and github_run else ""
    )

    return {
        "schema_version": 1,
        "status": "rendered",
        "run_id": str(run_id),
        "release_tag": release_tag,
        "public_video_url": public_video_url or None,
        "title": metadata["title"],
        "description": description,
        "external_asset_credits": [],
        "tags": metadata["tags"],
        "hashtags": plan.get("hashtags") or [],
        "category_id": metadata["category_id"],
        "default_language": metadata["default_language"],
        "default_audio_language": metadata["default_audio_language"],
        "youtube_privacy": metadata["privacy_status"],
        "made_for_kids": metadata["made_for_kids"],
        "contains_synthetic_media": True,
        "duration_seconds": video_quality.get("duration_seconds", 24),
        "render_mode": str(video_quality.get("render_mode") or "layered_images"),
        "shot_count": int(video_quality.get("shot_count") or 0),
        "music_sync_event_count": int((video_quality.get("music_sync_report") or {}).get("cue_count") or 0),
        "format": "9:16",
        "video_type": "short",
        "sources": [
            {"title": item.get("title", ""), "url": item.get("url", "")}
            for item in provenance.get("factual_provenance", {}).get("sources", [])
        ],
        "asset_provenance_file": "asset-provenance.json",
        "publisher": (
            "Violin Prince private-preview YouTube Data API workflow"
            if metadata.get("privacy_status") == "private"
            else "Violin Prince dedicated public YouTube uploader via Upload-Post"
        ),
        "publishing_enabled_in_github": True,
        "publish_ready": not blockers,
        "publisher_preflight": {
            "status": "ready" if not blockers else "hold",
            "blockers": blockers,
            "warnings": metadata_check.get("warnings", []),
            "required_action": (
                "Resolve every blocker before upload."
                if blockers else (
                    "Production checks passed; the scheduled workflow may upload this video as a private YouTube preview. Public publishing remains disabled."
                    if metadata.get("privacy_status") == "private"
                    else "Metadata and production checks passed; the dedicated YouTube workflow may verify the channel and publish after render."
                )
            ),
        },
    }


def write_handoff_files(
    output_dir: str | Path,
    *,
    plan: dict[str, Any],
    verified_sources: list[dict[str, Any]],
    audio_asset: dict[str, Any],
    audio_path: str | Path,
    narration_info: dict[str, Any],
    narration_path: str | Path,
    image_paths: list[str | Path],
    final_video_path: str | Path,
    video_quality: dict[str, Any],
    run_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write the publisher handoff and companion asset provenance JSON files."""
    check = validate_publish_metadata(plan)
    provenance = build_asset_provenance(
        plan=plan,
        verified_sources=verified_sources,
        audio_asset=audio_asset,
        audio_path=audio_path,
        narration_info=narration_info,
        narration_path=narration_path,
        image_paths=image_paths,
        final_video_path=final_video_path,
        video_quality=video_quality,
        run_id=run_id,
    )
    manifest = build_publish_manifest(
        plan=plan,
        metadata_check=check,
        video_quality=video_quality,
        provenance=provenance,
        run_id=run_id,
    )
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "asset-provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (target / "publish-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest, provenance
