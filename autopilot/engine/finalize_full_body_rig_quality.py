"""Finalize the full-body visual quality gate from an explicit, hash-bound creator review."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from procedural_daily_renderer import full_body_evidence_sha256, rig_bundle_sha256


COMMON_REVIEW_FIELDS = (
    "source_artwork_preserved",
    "face_and_head_alignment_reviewed",
    "arm_joint_alignment_reviewed",
    "hand_articulation_reviewed",
    "occlusion_reviewed",
    "motion_preview_reviewed",
)

FULL_BODY_REVIEW_FIELDS = (
    "lower_body_joint_artwork_reviewed",
    "upper_body_arm_bridge_reviewed",
    "head_neck_expression_continuity_reviewed",
    "fingerboard_fingering_artwork_reviewed",
    "bow_hand_contact_reviewed",
    "violin_bow_prop_alignment_reviewed",
    "full_frame_occlusion_reviewed",
)

REVIEW_DESCRIPTIONS = {
    "source_artwork_preserved":
        "source artwork remains intact and visually faithful",
    "face_and_head_alignment_reviewed":
        "head/neck alignment and facial-feature continuity across supported poses and expressions",
    "arm_joint_alignment_reviewed":
        "arm joint alignment and source-pixel seams",
    "hand_articulation_reviewed":
        "palm and hand articulation, including finger continuity",
    "occlusion_reviewed":
        "foreground/background occlusion across the character",
    "motion_preview_reviewed":
        "the rendered moving preview and its complete motion range",
    "lower_body_joint_artwork_reviewed":
        "visual seam, silhouette and occlusion review of the six previously approved lower-body source-pixel surfaces",
    "upper_body_arm_bridge_reviewed":
        "visual review of all four source-alpha elbow and wrist bridge sprites throughout arm motion",
    "head_neck_expression_continuity_reviewed":
        "head/neck alignment and facial-feature continuity across supported poses and expressions",
    "fingerboard_fingering_artwork_reviewed":
        "fretting-hand and fingerboard contact across the pose range",
    "bow_hand_contact_reviewed":
        "bow-grip palm, finger phalanx articulation and bow-hand contact",
    "violin_bow_prop_alignment_reviewed":
        "violin/bow alignment, bow-hair/stick continuity and bow-to-string contact",
    "full_frame_occlusion_reviewed":
        "full-frame silhouette, limb, hand and instrument occlusion across the sampled pose range",
}


def approval_template(bundle_sha256: str, quality_report_sha256: str) -> dict[str, Any]:
    """Return a non-authorizing template bound to the exact rig and technical QA evidence."""
    return {
        "schema_version": 1,
        "status": "pending_creator_review",
        "creator_approved": False,
        "approved_by": "",
        "approved_at": "",
        "approval_statement": "",
        "bundle_sha256": bundle_sha256,
        "quality_report_sha256": quality_report_sha256,
        "approved_slots": ["real-performance"],
        "review": {
            **{field: False for field in COMMON_REVIEW_FIELDS},
            **{field: False for field in FULL_BODY_REVIEW_FIELDS},
        },
        "recording_specific_validation": {
            "required_at_each_real_performance_production": True,
            "required_audio_source": "creator_recorded_violin_pcm",
            "checks": [
                "actual creator PCM recording is present and verified",
                "note analysis passes and yields reliable note events",
                "finger motion tracks are derived from that recording's note events",
            ],
            "not_satisfied_by": [
                "CC0 sampled preview audio",
                "synthetic or test audio",
            ],
        },
        "instructions": (
            "This file does not approve anything while creator_approved is false. "
            "After reviewing the exact full-body preview and QA artifact, explicitly "
            "set status=approved, creator_approved=true, and only the visual review fields "
            "that have actually been inspected. Do not change either hash. "
            "Recording-specific note-to-finger synchronisation is validated separately "
            "for each production using the creator's actual uploaded PCM recording; "
            "a CC0 character-only preview cannot satisfy that production gate."
        ),
    }


def _structural_blockers(
    bundle: Path,
    character: dict[str, Any],
    report: dict[str, Any],
) -> list[str]:
    blockers: list[str] = []
    performance = character.get("performance")
    if not isinstance(performance, dict):
        return ["The character specification has no full-body performance section."]

    joint_approval = report.get("joint_artwork_approval")
    if not isinstance(joint_approval, dict) or not (
        joint_approval.get("status") == "six_user_approved_source_polygons_activated"
        and joint_approval.get("approved_joint_count") == 6
        and joint_approval.get("source_sha256_verified") is True
        and joint_approval.get("joint_region_hashes_verified") is True
    ):
        blockers.append(
            "The six previously user-approved lower-body joint polygons did not pass source and region hash verification."
        )

    arm_bridges = report.get("arm_source_alpha_intersection_bridges")
    if not isinstance(arm_bridges, dict) or not (
        arm_bridges.get("status") == "created"
        and arm_bridges.get("joint_surface_layer_count") == 4
        and arm_bridges.get("source_pixels_created_outside_intersection") == 0
    ):
        blockers.append(
            "All four exact source-alpha arm joint bridges must be present without generated outside pixels."
        )

    finger_quality = report.get("finger_segment_quality")
    finger_roles = performance.get("fingering_segment_roles")
    if not isinstance(finger_quality, dict) or finger_quality.get("chain_count") != 4:
        blockers.append("The four articulated finger chains have not passed structural QA.")
    if not isinstance(finger_roles, list) or len(finger_roles) != 12:
        blockers.append("All 12 source-pixel finger phalanx segments must be present.")

    instrument = report.get("instrument_occlusion")
    checks = instrument.get("checks") if isinstance(instrument, dict) else None
    if not isinstance(checks, dict) or (
        instrument.get("status") != "passed" or not checks or not all(value is True for value in checks.values())
    ):
        blockers.append("Violin/bow attachment and instrument occlusion structural checks must pass.")

    props = character.get("props")
    if not isinstance(props, dict):
        blockers.append("The full-body character has no separate violin and bow props.")
    else:
        for role in ("violin", "bow"):
            prop = props.get(role)
            src = str(prop.get("src") or "") if isinstance(prop, dict) else ""
            if not src or not (bundle / Path(src).name).is_file():
                blockers.append(f"The full-body {role} prop asset is missing.")

    if report.get("preview_only") is not True or report.get("publishing") != "disabled":
        blockers.append("The review artifact must remain preview-only and publishing-disabled.")
    return blockers


def finalize_full_body_rig_quality(
    bundle_dir: str | Path,
    *,
    approval_source: str | Path | None = None,
    template_output: str | Path | None = None,
) -> dict[str, Any]:
    """Pass the quality gate only when a complete creator sign-off matches rig bytes."""
    bundle = Path(bundle_dir).expanduser().resolve(strict=True)
    report_path = bundle / "full-body-performance-report.json"
    character_path = bundle / "character.json"
    separation_path = bundle / "separation-report.json"
    approval_path = bundle / "production-approval.json"

    for path, label in (
        (report_path, "full-body performance report"),
        (character_path, "character specification"),
        (separation_path, "separation report"),
    ):
        if not path.is_file():
            raise FileNotFoundError(f"Missing {label}: {path}")

    if approval_source is not None:
        source = Path(approval_source).expanduser().resolve()
        if source.is_file() and source != approval_path.resolve():
            shutil.copy2(source, approval_path)

    report = json.loads(report_path.read_text(encoding="utf-8"))
    character = json.loads(character_path.read_text(encoding="utf-8"))
    separation = json.loads(separation_path.read_text(encoding="utf-8"))
    if not all(isinstance(value, dict) for value in (report, character, separation)):
        raise ValueError("Full-body review inputs must be JSON objects.")

    digest = rig_bundle_sha256(bundle)
    quality_digest = full_body_evidence_sha256(report_path)
    template = approval_template(digest, quality_digest)
    blockers = _structural_blockers(bundle, character, report)
    approval: dict[str, Any] | None = None
    approval_present = approval_path.is_file()
    if not approval_present:
        # Keep the approval path present in the review artifact, but non-authorizing.
        # A later creator-reviewed record may replace this exact template.
        approval_path.write_text(
            json.dumps(template, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        approval_present = True
    if approval_present:
        try:
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            blockers.append("The creator production approval file is unreadable JSON.")
            approval = None
    else:
        blockers.append("The creator production approval file is missing; review the preview and complete the supplied template.")

    if approval is not None:
        if approval.get("schema_version") != 1:
            blockers.append("Creator production approval schema_version must be 1.")
        if approval.get("status") != "approved" or approval.get("creator_approved") is not True:
            blockers.append("The full-body rig has not received explicit creator production approval.")
        if approval.get("approved_by") != "creator":
            blockers.append("The full-body approval record must identify the creator as reviewer.")
        if not str(approval.get("approved_at") or "").strip():
            blockers.append("The full-body approval record must include its actual approval date.")
        if not str(approval.get("approval_statement") or "").strip():
            blockers.append("The full-body approval record must include an explicit approval statement.")
        if approval.get("bundle_sha256") != digest:
            blockers.append("Creator approval does not match the generated full-body rig assets.")
        if approval.get("quality_report_sha256") != quality_digest:
            blockers.append("Creator approval does not match the technical full-body QA report.")
        slots = approval.get("approved_slots")
        if not isinstance(slots, list) or "real-performance" not in slots:
            blockers.append("Creator approval must explicitly include the real-performance slot.")
        review = approval.get("review")
        if not isinstance(review, dict):
            blockers.append("Creator approval must contain a review object.")
            review = {}
        for field in (*COMMON_REVIEW_FIELDS, *FULL_BODY_REVIEW_FIELDS):
            if review.get(field) is not True:
                description = REVIEW_DESCRIPTIONS.get(field, field.replace("_", " "))
                blockers.append(f"Creator review is not complete: {description}.")

    quality = report.get("premium_character_quality_gate")
    if not isinstance(quality, dict):
        quality = {}
        report["premium_character_quality_gate"] = quality

    approved = not blockers
    quality["status"] = "passed" if approved else "blocked_pending_visual_character_qa"
    quality["release_blockers"] = [] if approved else list(blockers)
    quality["creator_review_evidence"] = {
        "status": "approved" if approved else "pending_or_invalid",
        "approval_file_present": approval_present,
        "approval_matches_bundle": bool(approval and approval.get("bundle_sha256") == digest),
        "approval_matches_quality_report": bool(
            approval and approval.get("quality_report_sha256") == quality_digest
        ),
        "bundle_sha256": digest,
        "quality_report_sha256": quality_digest,
    }

    report["creator_visual_review"] = {
        "status": "approved" if approved else "blocked",
        "bundle_sha256": digest,
        "approval_file_present": approval_present,
        "review_fields_verified": bool(approved),
        "blockers": blockers,
    }
    report["visual_review_required"] = not approved
    report["status"] = (
        "creator_approved_full_body_performance_rig_ready_for_production"
        if approved else "candidate_source_aligned_performance_rig_ready_for_review"
    )

    if approved:
        separation["status"] = "approved_for_production"
        separation["needs_visual_review"] = False
        separation_path.write_text(
            json.dumps(separation, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        # Never promote a candidate separation report on partial or stale approval.
        separation["status"] = "candidate_ready_for_visual_review"
        separation["needs_visual_review"] = True
        separation_path.write_text(
            json.dumps(separation, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if template_output is not None:
        target = Path(template_output).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(template, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    result = {
        "status": "approved" if approved else "blocked",
        "bundle_sha256": digest,
        "blockers": blockers,
        "approval_template": str(Path(template_output).resolve()) if template_output is not None else None,
        "publishing": "disabled",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--approval-source", default="")
    parser.add_argument("--template-output", default="")
    args = parser.parse_args()
    finalize_full_body_rig_quality(
        args.bundle,
        approval_source=args.approval_source or None,
        template_output=args.template_output or None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
