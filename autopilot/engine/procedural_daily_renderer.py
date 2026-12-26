"""Scheduled daily orchestration for the procedural Master Director renderer.

The scheduled path renders native Motion/HyperFrames scenes. It deliberately
refuses still-image fallbacks and requires a hash-pinned, creator-approved
presenter rig before production. Real Performance accepts either a validated
MIDI arrangement or a creator-recorded violin take, with distinct provenance.
"""
from __future__ import annotations

import hashlib
import copy
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any, Callable

from master_creative_director import (
    DIRECTOR_CONTRACT_VERSION,
    DirectorPlanError,
    normalize_director_plan,
    require_valid_director_plan,
)
from hyperframes_pipeline import render_master_director_video


class ProceduralDailyRenderError(RuntimeError):
    """Raised when a daily story cannot be safely rendered procedurally."""


def performance_event_provenance(beat_analysis: dict[str, Any]) -> dict[str, str]:
    """Describe where a violin note timeline came from without conflating MIDI and audio."""
    mode = str(beat_analysis.get("performance_mode") or "creator_recorded_performance")
    if mode == "midi_arrangement":
        source = str(beat_analysis.get("performance_source") or "").strip()
        if not source.startswith("midi:"):
            raise ProceduralDailyRenderError(
                "MIDI-led performance is missing its original MIDI source identity."
            )
        return {
            "performance_mode": "midi_arrangement",
            "source": source,
            "event_map_source": "validated_midi_arrangement_sidecar",
        }
    if mode != "creator_recorded_performance":
        raise ProceduralDailyRenderError("Unknown violin performance mode.")
    note_analysis = beat_analysis.get("note_analysis")
    source = str((note_analysis or {}).get("source") or "creator_uploaded_pcm_autocorrelation")
    return {
        "performance_mode": "creator_recorded_performance",
        "source": source,
        "event_map_source": "creator_recording_pitch_analysis",
    }


SLOT_CREATIVE_DIRECTION: dict[str, dict[str, str]] = {
    "music-secrets": {
        "category": "music science and listening",
        "direction": "Explain one verified musical or auditory-science idea through clear animated mechanisms and visual reveals.",
        "presenter_role": "curious science host who speaks, explains, listens and demonstrates",
    },
    "production-tech": {
        "category": "music production technology",
        "direction": "Demonstrate the verified studio tool or production technique with animated signal paths, controls and cause/effect.",
        "presenter_role": "studio presenter who explains and demonstrates the technical process",
    },
    "melody-stories": {
        "category": "cinematic music storytelling",
        "direction": "Tell the verified musical story with emotional pacing, cinematic environments and original visual metaphors.",
        "presenter_role": "storytelling host who listens, reacts and guides the viewer through the musical story",
    },
    "real-performance": {
        "category": "violin performance",
        "direction": "Use the explicitly selected, validated performance source and the approved full-body violin/bow performance rig.",
        "presenter_role": "full-body violin performer synchronized to the selected MIDI arrangement or creator recording",
    },
}


def rig_bundle_sha256(rig_bundle_dir: str | Path) -> str:
    """Hash production rig assets while excluding mutable creator-review state.

    Both educational and full-body rigs update only status and
    needs_visual_review in the separation report after creator sign-off.
    Those two state fields are excluded so the approval remains reproducible;
    every other separation-report field and every asset byte remains bound
    to the signature. The full-body technical QA report is derived separately.
    """
    root = Path(rig_bundle_dir).expanduser().resolve(strict=True)
    is_full_body = (root / "full-body-performance-report.json").is_file()
    digest = hashlib.sha256()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    included = [
        path for path in files
        if path.relative_to(root).as_posix() != "production-approval.json"
        and not (is_full_body and path.relative_to(root).as_posix() == "full-body-performance-report.json")
    ]
    if not included:
        raise ProceduralDailyRenderError("The presenter rig bundle contains no source assets.")
    for path in included:
        if path.is_symlink():
            raise ProceduralDailyRenderError("Symlinks are not permitted inside the production presenter bundle.")
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        if relative == "separation-report.json":
            try:
                separation = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ProceduralDailyRenderError(
                    "The presenter separation report cannot be fingerprinted."
                ) from exc
            if not isinstance(separation, dict):
                raise ProceduralDailyRenderError(
                    "The presenter separation report must be a JSON object."
                )
            canonical = dict(separation)
            canonical.pop("status", None)
            canonical.pop("needs_visual_review", None)
            payload = json.dumps(
                canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            digest.update(payload)
        else:
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()

def full_body_evidence_sha256(report_path: str | Path) -> str:
    """Hash the technical full-body QA report, excluding only finalizer-owned state."""
    path = Path(report_path).expanduser().resolve(strict=True)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProceduralDailyRenderError("The full-body QA report could not be fingerprinted.") from exc
    if not isinstance(report, dict):
        raise ProceduralDailyRenderError("The full-body QA report must be a JSON object.")

    canonical = dict(report)
    canonical.pop("status", None)
    canonical.pop("visual_review_required", None)
    canonical.pop("creator_visual_review", None)
    quality = canonical.get("premium_character_quality_gate")
    if isinstance(quality, dict):
        quality = dict(quality)
        quality.pop("status", None)
        quality.pop("release_blockers", None)
        quality.pop("creator_review_evidence", None)
        canonical["premium_character_quality_gate"] = quality
    payload = json.dumps(
        canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def require_approved_presenter_rig(
    rig_bundle_dir: str | Path,
    *,
    slot_id: str,
) -> dict[str, Any]:
    """Require creator review and an approval pinned to the exact rig bytes."""
    is_real_performance = slot_id == "real-performance"
    if slot_id not in {"music-secrets", "production-tech", "melody-stories", "real-performance"}:
        raise ProceduralDailyRenderError(f"Unsupported daily content slot: {slot_id!r}.")

    root = Path(rig_bundle_dir).expanduser().resolve()
    spec_path = root / "character.json"
    separation_path = root / "separation-report.json"
    approval_path = root / "production-approval.json"
    for path, label in (
        (spec_path, "character specification"),
        (separation_path, "character separation report"),
        (approval_path, "creator production approval"),
    ):
        if not path.is_file():
            raise ProceduralDailyRenderError(
                f"Production {'full-body ' if is_real_performance else ''}presenter gate is closed: missing {label} ({path.name})."
            )

    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        separation = json.loads(separation_path.read_text(encoding="utf-8"))
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProceduralDailyRenderError("The presenter rig or its approval record is unreadable JSON.") from exc

    if not isinstance(spec, dict) or spec.get("id") != "violin-prince":
        raise ProceduralDailyRenderError("The approved presenter bundle must preserve the canonical Violin Prince character.")
    if not isinstance(separation, dict) or separation.get("character_id") != "violin-prince":
        raise ProceduralDailyRenderError("The presenter separation report does not match the canonical character.")
    if (
        separation.get("status") != "approved_for_production"
        or separation.get("needs_visual_review") is not False
    ):
        raise ProceduralDailyRenderError(
            "The presenter rig is still a visual-review candidate; production requires "
            "a separation report with status=approved_for_production and needs_visual_review=false."
        )
    if not isinstance(approval, dict) or approval.get("schema_version") != 1:
        raise ProceduralDailyRenderError("Presenter production approval must use schema_version 1.")
    if approval.get("status") != "approved" or approval.get("creator_approved") is not True:
        raise ProceduralDailyRenderError("The presenter has not received creator production approval.")

    if is_real_performance:
        performance = spec.get("performance")
        props = spec.get("props")
        report_path = root / "full-body-performance-report.json"
        if not isinstance(performance, dict) or not report_path.is_file():
            raise ProceduralDailyRenderError(
                "Real Performance requires the generated full-body performance spec and QA report."
            )
        try:
            performance_report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProceduralDailyRenderError("Full-body performance QA report is unreadable JSON.") from exc
        try:
            actual_evidence_sha256 = full_body_evidence_sha256(report_path)
        except ProceduralDailyRenderError as exc:
            raise ProceduralDailyRenderError(
                "Full-body production gate is closed: QA evidence could not be fingerprinted."
            ) from exc
        if approval.get("quality_report_sha256") != actual_evidence_sha256:
            raise ProceduralDailyRenderError(
                "Full-body creator approval does not match the current technical QA report; review must be renewed."
            )
        if approval.get("approved_by") != "creator":
            raise ProceduralDailyRenderError(
                "Full-body creator approval must identify the creator as reviewer."
            )
        if not str(approval.get("approved_at") or "").strip():
            raise ProceduralDailyRenderError(
                "Full-body creator approval must include its actual approval date."
            )
        if not str(approval.get("approval_statement") or "").strip():
            raise ProceduralDailyRenderError(
                "Full-body creator approval must include an explicit approval statement."
            )
        required_joints = {
            "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"
        }
        joint_art = performance_report.get("source_aligned_joint_surface_art") if isinstance(performance_report, dict) else None
        joint_regions = joint_art.get("regions") if isinstance(joint_art, dict) else None
        performance_slots = performance.get("joint_surface_roles")
        quality_gate = performance_report.get("premium_character_quality_gate") if isinstance(performance_report, dict) else None
        finger_quality = performance_report.get("finger_segment_quality") if isinstance(performance_report, dict) else None
        finger_segments = performance.get("fingering_segment_roles")
        if (
            performance.get("schema") != "violin-prince-fullbody-performance-v3"
            or performance.get("instrument_performance") is not True
            or not isinstance(performance_slots, list)
            or not required_joints.issubset({str(value) for value in performance_slots})
            or not isinstance(joint_art, dict)
            or joint_art.get("joint_surface_articulated_layer_count") != 6
            or not isinstance(joint_regions, dict)
            or not required_joints.issubset(set(joint_regions))
            or any(
                not isinstance(joint_regions[name], dict)
                or joint_regions[name].get("status") != "created"
                for name in required_joints
            )
            or not isinstance(quality_gate, dict)
            or quality_gate.get("status") != "passed"
            or quality_gate.get("release_blockers") not in ([], None)
            or not isinstance(finger_quality, dict)
            or finger_quality.get("chain_count") != 4
            or not isinstance(finger_segments, list)
            or len(finger_segments) != 12
            or not isinstance(props, dict)
            or not {"violin", "bow"}.issubset(set(props))
        ):
            raise ProceduralDailyRenderError(
                "Full-body production gate is closed: six approved source-aligned hip/knee/ankle "
                "surfaces, the premium character-quality pass, 12 validated finger segments, "
                "and both violin/bow props are required."
            )
        for role in ("violin", "bow"):
            prop = props.get(role)
            prop_src = str(prop.get("src") or "") if isinstance(prop, dict) else ""
            if not prop_src or not (root / Path(prop_src).name).is_file():
                raise ProceduralDailyRenderError(
                    f"Full-body production gate is closed: the {role} prop asset is missing."
                )
        required_full_body_review = (
            "lower_body_joint_artwork_reviewed",
            "upper_body_arm_bridge_reviewed",
            "head_neck_expression_continuity_reviewed",
            "fingerboard_fingering_artwork_reviewed",
            "bow_hand_contact_reviewed",
            "violin_bow_prop_alignment_reviewed",
            "full_frame_occlusion_reviewed",
        )
        review = approval.get("review")
        if not isinstance(review, dict) or any(review.get(field) is not True for field in required_full_body_review):
            raise ProceduralDailyRenderError(
                "Full-body creator approval is incomplete: lower-body joints, fingers, bow contact, "
                "instrument alignment, note sync and full-frame occlusion must all be reviewed."
            )

    try:
        actual_digest = rig_bundle_sha256(root)
    except (OSError, RuntimeError) as exc:
        raise ProceduralDailyRenderError("The presenter bundle could not be securely fingerprinted.") from exc
    if approval.get("bundle_sha256") != actual_digest:
        raise ProceduralDailyRenderError(
            "Presenter approval does not match the current source assets; visual approval must be renewed."
        )

    slots = approval.get("approved_slots")
    if not isinstance(slots, list) or slot_id not in slots:
        raise ProceduralDailyRenderError(f"The presenter approval does not include the {slot_id!r} content slot.")

    review = approval.get("review")
    required_review = (
        "source_artwork_preserved",
        "face_and_head_alignment_reviewed",
        "arm_joint_alignment_reviewed",
        "hand_articulation_reviewed",
        "occlusion_reviewed",
        "motion_preview_reviewed",
    )
    if not isinstance(review, dict) or any(review.get(field) is not True for field in required_review):
        raise ProceduralDailyRenderError(
            "Presenter visual approval is incomplete: source alignment, joints, hands, occlusion "
            "and the moving preview must all be reviewed."
        )

    return {
        "status": "approved",
        "character_id": "violin-prince",
        "bundle_sha256": actual_digest,
        "approval_sha256": hashlib.sha256(approval_path.read_bytes()).hexdigest(),
        "approved_slots": list(slots),
    }


def creator_preferences_for_slot(slot_id: str) -> dict[str, Any]:
    """Keep the same presenter identity while changing the direction by category."""
    direction = SLOT_CREATIVE_DIRECTION.get(slot_id)
    if direction is None:
        raise ProceduralDailyRenderError(f"Unsupported daily content slot: {slot_id!r}.")
    return {
        "canonical_character": "Violin Prince",
        "character_identity_must_remain_consistent": True,
        "visual_medium": "real-time procedural 2D animation with independently moving scene objects and an articulated presenter",
        "static_image_slideshows_allowed": False,
        "category": direction["category"],
        "category_direction": direction["direction"],
        "presenter_role": direction["presenter_role"],
        "style": "cinematic, story-specific, layered depth, deliberate camera movement, polished kinetic typography",
        "format": "vertical 720x1280 YouTube Short",
    }


def _director_story_context(
    plan: dict[str, Any],
    verified_sources: list[dict[str, Any]],
    beat_analysis: dict[str, Any] | None,
) -> dict[str, Any]:
    slot_id = str(plan.get("slot_id") or "")
    direction = SLOT_CREATIVE_DIRECTION.get(slot_id)
    if direction is None:
        raise ProceduralDailyRenderError(f"Unknown canonical content slot: {slot_id!r}.")
    return {
        "topic": str(plan.get("topic") or plan.get("core_claim") or ""),
        "title": str(plan.get("title") or ""),
        "hook": str(plan.get("hook") or ""),
        "core_claim": str(plan.get("core_claim") or ""),
        "narration_script": str(plan.get("narration_script") or ""),
        "verified_sources": verified_sources,
        "target_duration_seconds": plan.get("target_duration_seconds") or 32,
        "slot_id": slot_id,
        "content_category": direction["category"],
        "audio_timing": beat_analysis or {},
    }



def align_director_music_sync_cues(
    director_plan: dict[str, Any],
    audio_timing: dict[str, Any] | None,
    *,
    maximum_alignment_error_seconds: float = 0.45,
) -> dict[str, Any]:
    """Snap Director edit cues to measured events in the exact audio used by the render.

    The finished audio bed is looped from its first sample if the Short is longer
    than the source track. Candidate events are therefore repeated at the source
    duration, exactly matching the renderer's audio-loop behaviour.
    """
    if not isinstance(director_plan, dict):
        raise ProceduralDailyRenderError("Music synchronisation requires a valid Master Director plan.")
    storyboard = director_plan.get("storyboard")
    duration = storyboard.get("duration_seconds") if isinstance(storyboard, dict) else None
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
        raise ProceduralDailyRenderError("Music synchronisation requires a positive storyboard duration.")
    edit = director_plan.get("edit_direction")
    cues = edit.get("music_sync_cues") if isinstance(edit, dict) else None
    if not isinstance(cues, list) or len(cues) < 2:
        raise ProceduralDailyRenderError("The Director must provide at least two timed music-sync events.")
    if not isinstance(audio_timing, dict):
        raise ProceduralDailyRenderError("Decoded audio timing analysis is missing; refusing to invent beat positions.")

    audio_duration = audio_timing.get("duration_seconds")
    if (
        not isinstance(audio_duration, (int, float))
        or isinstance(audio_duration, bool)
        or not math.isfinite(float(audio_duration))
        or float(audio_duration) <= 0
    ):
        raise ProceduralDailyRenderError("Decoded audio timing has no valid source duration.")
    audio_duration = float(audio_duration)

    def valid_times(values: object) -> list[float]:
        if not isinstance(values, list):
            return []
        result: list[float] = []
        for value in values:
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                and 0 <= float(value) < audio_duration
            ):
                result.append(round(float(value), 4))
        return sorted(set(result))

    beat_times = valid_times(audio_timing.get("beat_times"))
    onsets = valid_times(audio_timing.get("onsets"))
    analysis_status = str(audio_timing.get("status") or "")
    analysis_source = str(audio_timing.get("source") or "")
    beat_source = ""
    onset_source = ""
    if analysis_status == "analysed" and analysis_source == "decoded_audio_spectral_flux_autocorrelation":
        beat_source = "decoded_audio_beat_grid"
        onset_source = "decoded_audio_onset"
    elif analysis_status == "metadata_guided" and analysis_source == "declared_tempo_with_decoded_audio_phase":
        beat_source = "decoded_audio_phase_grid"
    elif analysis_status == "metadata_verified" and analysis_source == "declared_bpm_and_arrangement_event_map":
        beat_source = "verified_audio_arrangement_event_map"
        onset_source = "verified_audio_arrangement_event_map"
    elif analysis_status == "low_confidence" and analysis_source == "decoded_audio":
        onset_source = "decoded_audio_onset"

    if beat_times and beat_source:
        source_events = [(time, beat_source) for time in beat_times]
    elif onsets and onset_source:
        source_events = [(time, onset_source) for time in onsets]
    else:
        raise ProceduralDailyRenderError(
            "Audio analysis did not provide a supported waveform-derived or verified arrangement timing source; "
            "music-sync rendering is blocked."
        )

    intervals = [
        right - left for left, right in zip(beat_times, beat_times[1:])
        if right - left > 0.08
    ]
    bpm = audio_timing.get("bpm")
    beat_period = statistics.median(intervals) if intervals else (
        60.0 / float(bpm)
        if isinstance(bpm, (int, float)) and not isinstance(bpm, bool) and math.isfinite(float(bpm)) and float(bpm) > 0
        else None
    )
    tolerance = min(
        maximum_alignment_error_seconds,
        max(0.12, beat_period * 0.48) if beat_period else maximum_alignment_error_seconds,
    )

    candidates: list[dict[str, Any]] = []
    loop_count = int(math.ceil(float(duration) / audio_duration))
    for loop_index in range(loop_count):
        for source_time, source in source_events:
            absolute_time = round(source_time + loop_index * audio_duration, 4)
            if 0 <= absolute_time < float(duration) - 0.08:
                candidates.append({
                    "time_seconds": absolute_time,
                    "source_time_seconds": source_time,
                    "source": source,
                    "audio_loop_index": loop_index,
                })
    candidates.sort(key=lambda item: (item["time_seconds"], item["source"]))

    aligned: list[dict[str, Any]] = []
    used_times: set[float] = set()
    last_aligned = -1.0
    for index, raw_cue in enumerate(cues):
        if not isinstance(raw_cue, dict):
            raise ProceduralDailyRenderError(f"Music-sync cue {index + 1} is not an object.")
        requested = raw_cue.get("time_seconds")
        event = str(raw_cue.get("event") or "").strip()
        reason = str(raw_cue.get("reason") or "").strip()
        if (
            not isinstance(requested, (int, float))
            or isinstance(requested, bool)
            or not math.isfinite(float(requested))
            or not 0 <= float(requested) < float(duration) - 0.08
            or not event
            or not reason
        ):
            raise ProceduralDailyRenderError(f"Music-sync cue {index + 1} has invalid timing or editorial detail.")

        available = [
            candidate for candidate in candidates
            if candidate["time_seconds"] not in used_times
            and candidate["time_seconds"] > last_aligned + 0.02
            and abs(candidate["time_seconds"] - float(requested)) <= tolerance
        ]
        if not available:
            raise ProceduralDailyRenderError(
                f"Music-sync cue {index + 1} has no distinct measured audio event within "
                f"{tolerance:.3f}s of its requested time; refusing unsynchronised animation."
            )
        selected = min(
            available,
            key=lambda item: (
                abs(item["time_seconds"] - float(requested)),
                0 if item["source"] == "decoded_audio_beat_grid" else 1,
                item["time_seconds"],
            ),
        )
        cue = {
            **raw_cue,
            "requested_time_seconds": round(float(requested), 4),
            "time_seconds": selected["time_seconds"],
            "timing_source": selected["source"],
            "source_time_seconds": selected["source_time_seconds"],
            "audio_loop_index": selected["audio_loop_index"],
            "alignment_error_seconds": round(abs(selected["time_seconds"] - float(requested)), 4),
        }
        aligned.append(cue)
        used_times.add(selected["time_seconds"])
        last_aligned = selected["time_seconds"]

    # Keep the plan's cue order and cue timing identical; the renderer and QA
    # consume this same list, not separately reconstructed approximations.
    edit["music_sync_cues"] = aligned
    return {
        "status": "passed",
        "method": {
            "decoded_audio_beat_grid": "decoded_audio_spectral_flux",
            "decoded_audio_onset": "decoded_audio_transients",
            "decoded_audio_phase_grid": "decoded_audio_phase_with_declared_tempo",
            "verified_audio_arrangement_event_map": "verified_audio_arrangement_event_map",
        }.get(source_events[0][1], "unknown"),
        "audio_analysis_status": analysis_status,
        "audio_analysis_source": analysis_source,
        "audio_duration_seconds": round(audio_duration, 4),
        "storyboard_duration_seconds": round(float(duration), 4),
        "alignment_tolerance_seconds": round(tolerance, 4),
        "cue_count": len(aligned),
        "rendered_motion_track_count": 0,
        "cues": aligned,
    }

def _validated_batch_director_plan(
    plan: dict[str, Any],
    *,
    verified_sources: list[dict[str, Any]] | None = None,
    beat_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and refresh deterministic fallback plans from the daily batch.

    The plan is bound to its exact production date, slot, title, topic and
    narration script. The provider marker is assigned here, never trusted from
    batch JSON.
    """
    supplied = plan.get("master_director_plan")
    if not isinstance(supplied, dict):
        raise ProceduralDailyRenderError(
            "The daily batch has no pre-authored master_director_plan. "
            "Scheduled rendering does not call an external Copilot provider."
        )

    binding = supplied.get("production_binding")
    if not isinstance(binding, dict):
        raise ProceduralDailyRenderError(
            "The pre-authored Master Director plan is missing its production_binding."
        )
    expected = {
        "production_date": str(plan.get("production_date") or ""),
        "slot_id": str(plan.get("slot_id") or ""),
        "title": str(plan.get("title") or ""),
        "topic": str(plan.get("topic") or ""),
        "narration_script": str(plan.get("narration_script") or ""),
    }
    for field, value in expected.items():
        if not value or binding.get(field) != value:
            raise ProceduralDailyRenderError(
                f"Master Director production_binding.{field} does not match the selected daily batch."
            )

    director_plan = copy.deepcopy(supplied)

    slot_id = str(plan.get("slot_id") or "")
    source_provider = supplied.get("_director_provider")
    if (
        slot_id in {"music-secrets", "production-tech", "melody-stories"}
        and isinstance(source_provider, dict)
        and source_provider.get("provider") == "deterministic_procedural_fallback"
        and source_provider.get("model_selection") == "local_storyboard_template_v1"
    ):
        # Prepared batch plans can outlive the visual-contract code version
        # that created them. Refresh only the deterministic local fallback
        # using the current slot contract and the already-approved editorial
        # plan. This makes no inference request and preserves the bound facts,
        # narration, sources and three approved scene beats.
        try:
            from global_director_batch import build_deterministic_director_fallback

            source_context = _director_story_context(
                plan,
                verified_sources if isinstance(verified_sources, list) else [],
                beat_analysis,
            )
            director_plan = build_deterministic_director_fallback(
                plan,
                source_context=source_context,
                fallback_reason=str(
                    source_provider.get("fallback_reason")
                    or "Legacy deterministic fallback refreshed to the current slot visual contract."
                ),
            )
        except Exception as exc:
            raise ProceduralDailyRenderError(
                "The legacy deterministic educational Director plan could not be refreshed "
                "against the current local visual contracts: " + str(exc)
            ) from exc
        director_plan["production_binding"] = dict(binding)
        director_plan["batch_visual_contract_refresh"] = {
            "status": "refreshed",
            "source_provider": "deterministic_procedural_fallback",
            "model_selection": "local_storyboard_template_v1",
            "target_contract": DIRECTOR_CONTRACT_VERSION,
            "method": "local_deterministic_rebuild_from_approved_batch_scenes",
            "external_inference_used": False,
        }

    # Never accept a model-returned provider identity from the editable batch.
    # The renderer assigns an auditable label from the batch-generation mode.
    unattended = plan.get("director_origin") == "unattended_global_director"
    director_plan["_director_provider"] = {
        "provider": "unattended-global-director" if unattended else "chatgpt-global-director",
        "model_selection": (
            "ephemeral-keyless-FreeLLMAPI-batch" if unattended else "pre-authored-daily-batch"
        ),
        "contract_version": DIRECTOR_CONTRACT_VERSION,
        "tool_access": "not-applicable",
        "source": "validated-main-branch-daily-batch",
    }

    if slot_id in {"music-secrets", "production-tech", "melody-stories"}:
        authorization = plan.get("production_authorization")
        if not (
            isinstance(authorization, dict)
            and authorization.get("mode") == "approved_public_motion_graphics"
            and authorization.get("visual_provider") == "local_vector"
            and re.fullmatch(
                r"[0-9a-f]{64}",
                str(authorization.get("illustration_approval_sha256") or ""),
            )
        ):
            raise ProceduralDailyRenderError(
                "Educational graphics-only production is missing the runtime-verified, "
                "hash-bound public illustration authorization."
            )
        director_plan["presenter_mode"] = "motion_graphics_only"
        director_plan["preview_only"] = False
        director_plan["production_authorization"] = dict(authorization)
        director_plan = normalize_director_plan(director_plan)
        duration = float(director_plan["storyboard"]["duration_seconds"])
        director_plan["edit_direction"]["music_sync_cues"] = [
            {
                "time_seconds": round(duration * fraction, 3),
                "event": event,
                "reason": "Align the visual reveal to a measured event in the actual soundtrack used by this production.",
            }
            for fraction, event in (
                (0.16, "Opening mechanism reveal"),
                (0.50, "Central explanation reveal"),
                (0.84, "Final concept payoff"),
            )
        ]
    return director_plan


def verify_real_performance_motion_tracks(
    motion_report: dict[str, Any],
    *,
    shot_count: int,
    timing_source: str,
) -> dict[str, Any]:
    """Require the complete beat-synchronised performer rig in every Director shot."""
    if not isinstance(motion_report, dict) or shot_count < 1:
        raise ProceduralDailyRenderError("Real Performance has no valid presenter Motion report.")
    if not str(timing_source or "").strip():
        raise ProceduralDailyRenderError("Real Performance has no verified audio timing source.")

    per_shot = {
        "presenter_music_sync_track_count": 23,
        "presenter_bow_stroke_track_count": 3,
        "presenter_finger_note_track_count": 12,
        "presenter_body_balance_track_count": 2,
        "presenter_weight_shift_track_count": 6,
    }
    verified: dict[str, int] = {}
    for field, required_per_shot in per_shot.items():
        expected = shot_count * required_per_shot
        actual = motion_report.get(field)
        if isinstance(actual, bool) or not isinstance(actual, int) or actual != expected:
            raise ProceduralDailyRenderError(
                f"Real Performance Motion report expected {expected} {field} "
                f"across {shot_count} shots, found {actual!r}."
            )
        verified[field] = actual

    sources = motion_report.get("presenter_sync_timing_sources")
    if not isinstance(sources, list) or timing_source not in sources:
        raise ProceduralDailyRenderError(
            "Real Performance presenter motion tracks are not tagged with the exact "
            f"audio timing source {timing_source!r}."
        )
    verified["shot_count"] = shot_count
    verified["timing_source_verified"] = timing_source
    verified["status"] = "passed"
    return verified


def _minimum_verified_publisher_count(plan: dict[str, Any]) -> int:
    """Match production source minimums to the daily plan's accepted evergreen origins."""
    supported_evergreen_origins = {
        "ai_original_evergreen_explainer",
        "curated_deterministic_evergreen_explainer",
    }
    content_origin = str(plan.get("content_origin") or "")
    declares_evergreen = (
        plan.get("evidence_mode") == "evergreen_reference"
        or content_origin in supported_evergreen_origins
    )
    is_evergreen = (
        plan.get("evidence_mode") == "evergreen_reference"
        and content_origin in supported_evergreen_origins
    )
    if declares_evergreen and not is_evergreen:
        raise ProceduralDailyRenderError(
            "Evergreen rendering requires both its evidence mode and a supported verified content origin."
        )
    return 1 if is_evergreen else 2


def render_procedural_daily_video(
    engine: Any,
    plan: dict[str, Any],
    verified_sources: list[dict[str, Any]],
    audio_path: str | Path,
    narration_path: str | Path,
    narration_info: dict[str, Any],
    *,
    beat_analysis: dict[str, Any] | None = None,
    rig_bundle_dir: str | Path | None = None,
    director_output_dir: str | Path | None = None,
    director_generator: Callable[..., dict[str, Any]] | None = None,
    render_function: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Direct and render a daily Short with no generated scene-image fallback."""
    slot_id = str(plan.get("slot_id") or "")
    preferences = creator_preferences_for_slot(slot_id)
    educational_slot = slot_id in {"music-secrets", "production-tech", "melody-stories"}
    graphics_only = educational_slot
    bundle: Path | None = None
    rig_approval: dict[str, Any]

    if not str(plan.get("narration_script") or "").strip():
        raise ProceduralDailyRenderError("Procedural production requires the validated narration script.")
    minimum_publishers = _minimum_verified_publisher_count(plan)
    if not isinstance(verified_sources, list) or len(verified_sources) < minimum_publishers:
        requirement = (
            "one verified authoritative evergreen reference"
            if minimum_publishers == 1
            else "at least two verified publisher sources"
        )
        raise ProceduralDailyRenderError("Procedural production requires " + requirement + ".")

    renderer = render_function or render_master_director_video
    if "master_director_plan" in plan:
        director_plan = _validated_batch_director_plan(
            plan,
            verified_sources=verified_sources,
            beat_analysis=beat_analysis,
        )
    elif director_generator is not None:
        # Explicit injection is retained for isolated tests and controlled
        # development tools. The scheduled production path never uses it.
        story_context = _director_story_context(plan, verified_sources, beat_analysis)
        try:
            director_plan = director_generator(story_context, creator_preferences=preferences)
        except (ValueError, RuntimeError) as exc:
            raise ProceduralDailyRenderError(
                "Injected Master Creative Director did not produce a plan: " + str(exc)
            ) from exc
    else:
        raise ProceduralDailyRenderError(
            "The daily batch must provide master_director_plan. "
            "Scheduled production no longer requires a Copilot token."
        )

    try:
        require_valid_director_plan(director_plan)
    except (DirectorPlanError, ValueError, RuntimeError) as exc:
        raise ProceduralDailyRenderError("Master Creative Director contract failed: " + str(exc)) from exc

    if any(
        isinstance(shot, dict) and shot.get("supporting_character_scene") is not None
        for shot in (director_plan.get("storyboard") or {}).get("shots", [])
    ):
        raise ProceduralDailyRenderError(
            "Scheduled daily production does not enable review-only 3D supporting characters. "
            "Use the unpublished Director preview route for these candidates."
        )

    if director_plan.get("render_mode") != "procedural_2d":
        raise ProceduralDailyRenderError("Daily production accepts procedural_2d plans only; image/slideshow plans are rejected.")
    if graphics_only:
        authorization = plan.get("production_authorization")
        if (
            director_plan.get("presenter_mode") != "motion_graphics_only"
            or director_plan.get("preview_only") is not False
            or not isinstance(authorization, dict)
            or director_plan.get("production_authorization") != authorization
        ):
            raise ProceduralDailyRenderError(
                "Educational production must use the approved presenter-free motion-graphics route."
            )
        rig_approval = {
            "status": "not_required",
            "mode": "motion_graphics_only",
            "visual_provider": "local_vector",
            "illustration_approval_sha256": str(
                authorization.get("illustration_approval_sha256") or ""
            ),
        }
    else:
        default_bundle_name = (
            "violin-prince-performance-rig" if slot_id == "real-performance"
            else "violin-prince-rig"
        )
        bundle = Path(rig_bundle_dir or (
            Path(__file__).resolve().parent / "assets" / "characters" / default_bundle_name
        )).expanduser().resolve()
        rig_approval = require_approved_presenter_rig(bundle, slot_id=slot_id)

    provider = director_plan.get("_director_provider")
    if not isinstance(provider, dict) or provider.get("contract_version") != DIRECTOR_CONTRACT_VERSION:
        raise ProceduralDailyRenderError("Master Creative Director provider metadata does not match the active contract.")

    music_sync_report = align_director_music_sync_cues(director_plan, beat_analysis)
    director_plan["music_sync_report"] = music_sync_report

    if slot_id == "real-performance":
        if not isinstance(beat_analysis, dict):
            raise ProceduralDailyRenderError("Real Performance requires verified timing from its selected performance source.")
        note_events = beat_analysis.get("note_events")
        if not isinstance(note_events, list) or len(note_events) < 4:
            raise ProceduralDailyRenderError(
                "Real Performance requires at least four validated note events from its selected MIDI arrangement or creator recording."
            )
        audio_duration = float(beat_analysis.get("duration_seconds") or 0.0)
        storyboard_duration = float(director_plan["storyboard"]["duration_seconds"])
        if not math.isfinite(audio_duration) or audio_duration <= 0:
            raise ProceduralDailyRenderError("Real Performance has no valid source-audio duration.")
        loop_count = int(math.ceil(storyboard_duration / audio_duration))
        def repeated_times(field: str) -> list[float]:
            source_times = beat_analysis.get(field) or []
            if not isinstance(source_times, list):
                return []
            return sorted(
                round(float(value) + loop_index * audio_duration, 4)
                for loop_index in range(loop_count)
                for value in source_times
                if isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(float(value)) and 0 <= float(value) < audio_duration
                and float(value) + loop_index * audio_duration < storyboard_duration
            )
        repeated_notes = []
        for loop_index in range(loop_count):
            for event in note_events:
                if not isinstance(event, dict):
                    continue
                try:
                    event_time = float(event["time"])
                    note = int(event["note"])
                    velocity = int(event.get("velocity", 76))
                    note_duration = float(event["duration_seconds"])
                except (KeyError, TypeError, ValueError):
                    continue
                absolute_time = event_time + loop_index * audio_duration
                if (
                    not math.isfinite(absolute_time) or not math.isfinite(note_duration)
                    or not 0 <= event_time < audio_duration
                    or not 24 <= note <= 108 or not 1 <= velocity <= 127
                    or not 0.04 <= note_duration <= 4.0
                    or absolute_time >= storyboard_duration
                ):
                    continue
                repeated_notes.append({
                    **event,
                    "time": round(absolute_time, 4),
                    "duration_seconds": round(min(note_duration, storyboard_duration - absolute_time), 4),
                })
        if len(repeated_notes) < 4:
            raise ProceduralDailyRenderError("Real Performance note events failed validation after audio-loop alignment.")
        provenance = performance_event_provenance(beat_analysis)
        midi_metadata = beat_analysis.get("midi_metadata") or {}
        performance_sync = {
            "bpm": beat_analysis.get("bpm"),
            **provenance,
            "duration_seconds": storyboard_duration,
            "analysis_status": str(beat_analysis.get("status") or ""),
            "beat_times": repeated_times("beat_times"),
            "downbeats": repeated_times("downbeats"),
            "onsets": repeated_times("onsets"),
            "note_events": repeated_notes,
            "confidence": (
                midi_metadata.get("confidence", beat_analysis.get("confidence", 0.0))
                if provenance["performance_mode"] == "midi_arrangement"
                else (beat_analysis.get("note_analysis") or {}).get(
                    "confidence", beat_analysis.get("confidence", 0.0)
                )
            ),
        }
        if len(performance_sync["beat_times"]) < 2:
            raise ProceduralDailyRenderError("Real Performance requires at least two verified beats from its selected performance source.")
        for shot in director_plan["storyboard"]["shots"]:
            action = shot.get("character_action")
            if not isinstance(action, dict):
                action = {}
            action["visible"] = True
            action["gesture"] = "violin_performance"
            action["instrument_performance"] = True
            action["music_sync"] = performance_sync
            shot["character_action"] = action
        music_sync_report["finger_note_event_count"] = len(repeated_notes)
        music_sync_report["finger_note_event_source"] = provenance["event_map_source"]
        music_sync_report["finger_note_sync_status"] = "passed"
        director_plan["music_sync_report"] = music_sync_report

    production_date = str(plan.get("production_date") or "")
    director_plan["production_context"] = {
        "production_date": production_date,
        "slot_id": slot_id,
        "production_identity": production_date + ":" + slot_id,
        "original_title": str(plan.get("title") or ""),
        "topic": str(plan.get("topic") or ""),
        "narration_script": str(plan.get("narration_script") or ""),
        "source_ids": [str(item.get("source_id") or "") for item in verified_sources if isinstance(item, dict)],
        "source_publishers": sorted({
            str(item.get("publisher_domain") or "")
            for item in verified_sources
            if isinstance(item, dict) and item.get("publisher_domain")
        }),
        "audio_timing": beat_analysis or {},
        "music_sync": music_sync_report,
        "presentation_mode": "motion_graphics_only" if graphics_only else "approved_presenter",
        "presenter_rig": rig_approval,
        "research_gate": "passed_existing_publisher_quote_narration_and_story_coherence_checks",
    }

    artifact_dir = Path(director_output_dir or (Path(engine.PACKAGE) / "master-director")).expanduser().resolve()
    artifact_dir.mkdir(parents=True, exist_ok=True)
    director_path = artifact_dir / "master-director-plan.json"
    temporary = director_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(director_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(director_path)

    output_video = Path(engine.OUT).resolve() / "violin-prince-short.mp4"
    project_dir = Path(engine.WORK).resolve() / "master-director-composition"
    try:
        report = renderer(
            engine,
            director_plan,
            [],
            Path(audio_path),
            Path(narration_path),
            narration_info,
            project_dir=project_dir,
            output_video=output_video,
            rig_bundle_dir=bundle,
            production_mode=True,
        )
    except Exception as exc:
        raise ProceduralDailyRenderError("Procedural Master Director rendering failed: " + str(exc)) from exc

    if not isinstance(report, dict) or report.get("status") != "passed":
        raise ProceduralDailyRenderError("The procedural Master Director render did not pass its final QA report.")
    if report.get("render_mode") != "procedural_2d":
        raise ProceduralDailyRenderError("The final render did not use the required procedural_2d renderer.")
    motion = report.get("motion_report")
    shots = director_plan["storyboard"]["shots"]
    shot_count = len(shots)
    if not isinstance(motion, dict) or motion.get("status") != "passed":
        raise ProceduralDailyRenderError("The final render has no successful Motion animation report.")
    if int(report.get("shot_count") or 0) != shot_count:
        raise ProceduralDailyRenderError("The rendered shot count does not match the approved Director storyboard.")
    if int(motion.get("animated_stagecraft_scene_count") or 0) != shot_count:
        raise ProceduralDailyRenderError("Every Director shot must contain its own independently animated environment.")
    if int(motion.get("animated_stagecraft_object_count") or 0) < shot_count * 2:
        raise ProceduralDailyRenderError("Every Director shot must contain at least two moving authored objects.")
    presenter_count = int(motion.get("animated_presenter_count") or 0)
    if graphics_only and presenter_count != 0:
        raise ProceduralDailyRenderError(
            "Educational motion-graphics production must contain zero presenter assets."
        )
    if not graphics_only and presenter_count < 3:
        raise ProceduralDailyRenderError("At least three shots must contain an articulated Violin Prince presenter.")
    if int(motion.get("rendered_layer_count") or 0) != 0:
        raise ProceduralDailyRenderError("Procedural daily production must not contain generated still-image layers.")

    rendered_music_sync_count = int(motion.get("music_sync_event_count") or 0)
    if rendered_music_sync_count != int(music_sync_report["cue_count"]):
        raise ProceduralDailyRenderError(
            "The Motion composition did not create one timed animation track for every measured music-sync cue."
        )
    music_sync_report["rendered_motion_track_count"] = rendered_music_sync_count
    music_sync_report["motion_report_status"] = "passed"
    music_sync_report["measured_audio_sync_verified"] = True
    if slot_id == "real-performance":
        music_sync_report["presenter_motion_track_report"] = verify_real_performance_motion_tracks(
            motion,
            shot_count=shot_count,
            timing_source=str(beat_analysis.get("source") or "decoded_audio"),
        )
    director_plan["music_sync_report"] = music_sync_report

    temporary.write_text(json.dumps(director_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(director_path)

    final_qa = report.get("final_video_qa")
    if not isinstance(final_qa, dict) or final_qa.get("status") != "passed":
        raise ProceduralDailyRenderError("The final assembled MP4 did not pass independent media verification.")
    if not output_video.is_file() or output_video.stat().st_size < 150000:
        raise ProceduralDailyRenderError("The final procedural MP4 is missing or unexpectedly small.")

    project_payload_path = project_dir / "project.json"
    try:
        project_payload = json.loads(project_payload_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        # Older presenter-led callers and isolated renderer tests may not create
        # a project manifest. Keep those legacy routes compatible, but never
        # permit a strict educational shot to lose its exact visual-asset proof.
        strict_visual_shots = [
            str(shot.get("id") or "")
            for shot in shots
            if isinstance(shot, dict) and shot.get("strict_visual_requirements") is True
        ]
        if strict_visual_shots:
            raise ProceduralDailyRenderError(
                "Strict educational shots require the procedural project's visual-asset selection manifest: "
                + ", ".join(strict_visual_shots[:8])
            ) from exc
        project_payload = {}
    visual_selections = {
        str(item.get("shot_id") or ""): item
        for item in (project_payload.get("visual_asset_selections") or [])
        if isinstance(item, dict)
    }

    manifest_shots = []
    for shot in shots:
        environment = shot.get("procedural_scene") or {}
        selection = visual_selections.get(str(shot.get("id") or ""), {})
        manifest_shots.append({
            "shot_id": str(shot.get("id") or ""),
            "start_seconds": shot.get("start_seconds"),
            "end_seconds": shot.get("end_seconds"),
            "environment": str(environment.get("environment") or ""),
            "animated_object_count": len(environment.get("objects") or []),
            "instrument_object_count": sum(
                1 for item in (environment.get("objects") or [])
                if isinstance(item, dict) and str(item.get("kind") or "").casefold() == "violin"
            ),
            "character_visible": bool((shot.get("character_action") or {}).get("visible")),
            "strict_visual_requirements": bool(selection.get("strict_visual_requirements")),
            "required_visual_concepts": list(selection.get("required_visual_concepts") or []),
            "required_vector_mode": str(shot.get("required_vector_mode") or ""),
            "selected_visual_asset_ids": list(selection.get("selected_asset_ids") or []),
            "selected_vector_plate_id": str(selection.get("staged_vector_plate_id") or ""),
            "selected_vector_plate_mode": str(selection.get("staged_vector_plate_mode") or ""),
            "asset_gap_count": len(selection.get("asset_gaps") or []),
        })
    plan["procedural_director_manifest"] = {
        "render_mode": "procedural_2d",
        "shot_count": shot_count,
        "rendered_layer_count": 0,
        "shots": manifest_shots,
        "motion_report": motion,
        "music_sync": music_sync_report,
        "presentation_mode": "motion_graphics_only" if graphics_only else "approved_presenter",
        "presenter_rig": rig_approval,
        "master_director_plan": str(director_path),
    }

    enriched_report = {
        **report,
        "render_mode": "procedural_2d",
        "status": "passed",
        "width": final_qa["width"],
        "height": final_qa["height"],
        "video_codec": final_qa["video_codec"],
        "audio_sample_rate": final_qa["audio_sample_rate"],
        "fps": final_qa["fps"],
        "duration_seconds": final_qa["duration_seconds"],
        "character_count": 0 if graphics_only else 1,
        "character_rigging": (
            "none; creator-approved public motion-graphics route"
            if graphics_only else
            "creator-approved, hash-pinned Violin Prince articulated presenter rig"
        ),
        "presenter_rig_approval": rig_approval,
        "music_sync_report": music_sync_report,
        "music_sync_event_count": rendered_music_sync_count,
        "publish_ready": True,
        "output": str(output_video),
    }
    report_path = output_video.parent / "master-director-render-report.json"
    report_path.write_text(json.dumps(enriched_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (artifact_dir / "procedural-stagecraft-brief.json").write_text(
        json.dumps(plan["procedural_director_manifest"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return enriched_report
