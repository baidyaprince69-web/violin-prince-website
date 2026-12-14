"""Fail-closed gate for genuine animation-only video production.

A successful still-image render is not sufficient evidence for animation
production. This approval is created only after the real video-generation
route, shot-level video assets, motion verification and creator review pass.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class AnimationProductionGateError(RuntimeError):
    """Raised when the genuine-animation production path is not approved."""


def _presenter_rig_blockers(
    rig_bundle_dir: str | Path,
    *,
    slot_id: str | None = None,
) -> list[str]:
    """Check the exact creator-approved presenter bundle for the selected slot."""
    try:
        from procedural_daily_renderer import require_approved_presenter_rig
    except Exception as exc:
        return [
            "Could not load the presenter-rig production gate: " + str(exc)[:240]
        ]

    failures: list[str] = []
    selected_slots = (
        (slot_id,) if slot_id else
        ("music-secrets", "production-tech", "melody-stories")
    )
    for selected_slot in selected_slots:
        try:
            require_approved_presenter_rig(rig_bundle_dir, slot_id=selected_slot)
        except Exception as exc:
            failures.append(f"{selected_slot}: {str(exc)[:240]}")
    if failures:
        return [
            "The creator-approved Violin Prince presenter rig is not production-ready for all daily educational slots: "
            + " | ".join(failures)
        ]
    return []



def _public_illustration_approval_blockers(approval_file: str | Path | None) -> list[str]:
    """Require the already creator-approved public vector illustration style."""
    if approval_file is None:
        return ["Motion-graphics production requires the creator-approved illustration approval file."]
    path = Path(approval_file)
    try:
        approval = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ["The creator-approved public illustration approval file is missing or invalid."]
    if not isinstance(approval, dict):
        return ["The illustration approval record must be a JSON object."]

    evidence = approval.get("test_evidence")
    review = approval.get("visual_review")
    public = approval.get("creator_publication_approval")
    required_modes = [
        "comparison", "cover_performance", "macro_illustration",
        "mechanism_illustration", "melody_map", "waveform",
    ]
    valid = (
        approval.get("schema_version") == 1
        and approval.get("status") == "approved_for_publication"
        and approval.get("provider") == "local_vector"
        and approval.get("scope") == "public_youtube"
        and approval.get("renderer_version") == "violin-prince-vector-illustrator-v1"
        and approval.get("publishing_enabled") is True
        and isinstance(evidence, dict)
        and isinstance(evidence.get("workflow_run_id"), int)
        and evidence.get("workflow_run_id", 0) > 0
        and evidence.get("workflow_status") == "success"
        and evidence.get("all_six_modes_passed") is True
        and evidence.get("story_profile_scenes_passed") is True
        and evidence.get("network_calls") is False
        and evidence.get("output_width") == 1024
        and evidence.get("output_height") == 1792
        and evidence.get("output_format") == "JPEG"
        and evidence.get("modes") == required_modes
        and isinstance(review, dict)
        and review.get("status") == "tested_style_approved_for_public_use_by_creator"
        and isinstance(public, dict)
        and public.get("approved") is True
        and public.get("platform") == "youtube"
        and public.get("privacy_status") == "public"
        and public.get("no_private_preview_required") is True
        and bool(str(public.get("approval_statement") or "").strip())
    )
    if not valid:
        return [
            "Motion-graphics production requires the existing creator-approved public vector style, "
            "successful six-mode evidence, and explicit no-private-preview YouTube authorization."
        ]
    return []

def animation_production_blockers(
    approval_file: str | Path | None = None,
    *,
    presenter_rig_dir: str | Path | None = None,
    presenter_slot_id: str | None = None,
    presentation_mode: str = "presenter",
    illustration_approval_file: str | Path | None = None,
) -> list[str]:
    """Return specific blockers until real moving footage is verified."""
    path = Path(approval_file) if approval_file is not None else (
        Path(__file__).resolve().parent / "animation-production-approval.json"
    )
    try:
        approval = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [
            "Animation-only production is locked: animation-production-approval.json "
            "is missing or invalid. Still-illustration videos cannot be used as a fallback."
        ]

    if not isinstance(approval, dict):
        return ["Animation production approval must be a JSON object."]

    blockers: list[str] = []
    if presentation_mode not in {"presenter", "motion_graphics_only"}:
        blockers.append(
            "presentation_mode must be presenter or motion_graphics_only."
        )
    graphics_only = presentation_mode == "motion_graphics_only"
    if approval.get("schema_version") != 1:
        blockers.append("Animation production approval schema_version must be 1.")
    if approval.get("status") != "approved":
        blockers.append("A creator-approved genuine-animation production provider is required.")
    if approval.get("mode") != "animation_only":
        blockers.append("Animation production mode must be animation_only.")
    if not str(approval.get("provider") or "").strip():
        blockers.append("An actual video-generation provider must be named.")
    if approval.get("renderer") != "master_director_video":
        blockers.append("The approved renderer must be the shot-led Master Director video renderer.")
    if approval.get("static_image_fallback_allowed") is not False:
        blockers.append("Static-image fallback must be explicitly disabled.")

    evidence = approval.get("test_evidence")
    if not isinstance(evidence, dict):
        blockers.append("A successful genuine-animation test-evidence record is required.")
        evidence = {}
    if not isinstance(evidence.get("workflow_run_id"), int) or evidence.get("workflow_run_id", 0) <= 0:
        blockers.append("Animation test evidence must include a successful workflow_run_id.")
    if evidence.get("workflow_status") != "success":
        blockers.append("The animation-generation workflow test must have succeeded.")

    # Presenter-led production still requires a complete production sample.
    # The graphics-only route instead uses this record strictly as renderer
    # capability evidence; approved Qwen narration, measured soundtrack timing,
    # final MP4 QA and public visual approval are checked on every actual run.
    if graphics_only:
        if evidence.get("preview_only") is not True:
            blockers.append("Graphics-only capability evidence must remain explicitly scoped as a renderer preview.")
        if evidence.get("test_only_audio") is not True:
            blockers.append("Graphics-only capability evidence must identify its isolated test audio.")
        if evidence.get("evidence_scope") != "animation_renderer_and_motion_verification_only":
            blockers.append("Graphics-only mode requires renderer-only capability evidence.")
    else:
        if evidence.get("preview_only") is not False:
            blockers.append("Preview-only animation evidence cannot authorize presenter production; preview_only must be explicitly false.")
        if evidence.get("test_only_audio") is not False:
            blockers.append("Presenter production evidence must not use test-only audio; test_only_audio must be explicitly false.")
        if evidence.get("approved_narration_present") is not True:
            blockers.append("The presenter production sample must contain separately approved narration.")
        if evidence.get("production_ready") is not True:
            blockers.append("Animation evidence must explicitly confirm production_ready=true.")
        if evidence.get("evidence_scope") != "complete_production_sample":
            blockers.append("Presenter animation evidence scope must be complete_production_sample.")

    pipeline = str(approval.get("production_pipeline") or "generated_video_assets").strip().casefold()
    shot_count = evidence.get("director_shot_count")
    if not isinstance(shot_count, int) or not 8 <= shot_count <= 18:
        blockers.append("Animation evidence must cover the Master Director's 8–18 shot storyboard.")
        shot_count = 0

    if pipeline == "procedural_2d":
        if evidence.get("render_mode") != "procedural_2d":
            blockers.append("Procedural animation evidence must identify render_mode=procedural_2d.")
        for field in ("rendered_shot_count", "animated_stagecraft_scene_count"):
            value = evidence.get(field)
            if not isinstance(value, int) or value != shot_count:
                blockers.append(f"Procedural animation evidence {field} must match every storyboard shot.")
        object_count = evidence.get("animated_stagecraft_object_count")
        if not isinstance(object_count, int) or object_count < shot_count * 2:
            blockers.append("Every procedural shot must contain at least two independently moving authored objects.")
        presenter_count = evidence.get("animated_presenter_count")
        if not graphics_only and (
            not isinstance(presenter_count, int) or presenter_count < 3
        ):
            blockers.append("Presenter animation evidence must include an articulated presenter in at least three shots.")
        if evidence.get("rendered_layer_count") != 0:
            blockers.append("Procedural animation evidence must contain zero generated still-image layers.")
        cue_count = evidence.get("music_sync_cue_count")
        rendered_cue_count = evidence.get("music_sync_event_count")
        if (
            not isinstance(cue_count, int) or cue_count < 2
            or not isinstance(rendered_cue_count, int) or rendered_cue_count != cue_count
            or evidence.get("measured_audio_sync_verified") is not True
        ):
            blockers.append("Procedural animation evidence must verify at least two measured audio-sync cues and matching Motion event tracks.")
    elif pipeline == "generated_video_assets":
        for field in ("generated_video_asset_count", "downloaded_video_asset_count"):
            value = evidence.get(field)
            if not isinstance(value, int) or value != shot_count:
                blockers.append(f"Animation evidence {field} must match every storyboard shot.")
        if evidence.get("all_shots_have_video_assets") is not True:
            blockers.append("Every storyboard shot must have a downloaded video asset.")
    else:
        blockers.append("Animation production_pipeline must be procedural_2d or generated_video_assets.")

    if evidence.get("actual_motion_verified") is not True:
        blockers.append("Frame analysis must verify actual subject/scene motion, not only camera zooms.")
    if evidence.get("static_image_only_shot_count") != 0:
        blockers.append("Static-image-only shots are not permitted in animation-only production.")
    coverage = evidence.get("motion_coverage")
    if not isinstance(coverage, (int, float)) or isinstance(coverage, bool) or coverage < 0.75:
        blockers.append("Verified moving-footage coverage must be at least 75 percent.")
    if evidence.get("final_video_verified") is not True:
        blockers.append("The final assembled animated MP4 must pass media verification.")
    if graphics_only:
        blockers.extend(_public_illustration_approval_blockers(illustration_approval_file))
    else:
        review = approval.get("creator_review")
        if not isinstance(review, dict) or review.get("approved") is not True:
            blockers.append("The presenter-led animation sample must receive creator visual approval.")

        # Presenter routes remain bound to the exact creator-approved rig.
        default_approval_path = Path(__file__).resolve().parent / "animation-production-approval.json"
        should_check_presenter = (
            presenter_rig_dir is not None or path.resolve() == default_approval_path.resolve()
        )
        if should_check_presenter:
            rig_dir = Path(presenter_rig_dir) if presenter_rig_dir is not None else (
                Path(__file__).resolve().parent / "assets" / "characters" / "violin-prince-rig"
            )
            blockers.extend(_presenter_rig_blockers(rig_dir, slot_id=presenter_slot_id))

    return blockers


def require_approved_animation_production(
    approval_file: str | Path | None = None,
    *,
    presenter_rig_dir: str | Path | None = None,
    presenter_slot_id: str | None = None,
    presentation_mode: str = "presenter",
    illustration_approval_file: str | Path | None = None,
) -> dict[str, Any]:
    """Raise before production or publication if the animation gate is closed."""
    path = Path(approval_file) if approval_file is not None else (
        Path(__file__).resolve().parent / "animation-production-approval.json"
    )
    blockers = animation_production_blockers(
        path,
        presenter_rig_dir=presenter_rig_dir,
        presenter_slot_id=presenter_slot_id,
        presentation_mode=presentation_mode,
        illustration_approval_file=illustration_approval_file,
    )
    if blockers:
        raise AnimationProductionGateError("Genuine-animation production blocked: " + " ".join(blockers))
    return json.loads(path.read_text(encoding="utf-8"))
