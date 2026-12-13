#!/usr/bin/env python3
"""Create a hash-bound, non-authorizing creator review package for the educational presenter rig."""
from __future__ import annotations
import argparse
import json
import shutil
from pathlib import Path
from typing import Any
from character_rig import validate_character_spec
from procedural_daily_renderer import rig_bundle_sha256

EDUCATIONAL_SLOTS = ("music-secrets", "production-tech", "melody-stories")
REQUIRED_REVIEW_FIELDS = (
    "source_artwork_preserved", "face_and_head_alignment_reviewed",
    "arm_joint_alignment_reviewed", "hand_articulation_reviewed",
    "occlusion_reviewed", "motion_preview_reviewed",
)
REVIEW_DESCRIPTIONS = {
    "source_artwork_preserved": "The separated layers preserve the supplied Violin Prince source artwork and identity.",
    "face_and_head_alignment_reviewed": "The head, neck, face placement and all included expressions remain aligned.",
    "arm_joint_alignment_reviewed": "Both shoulder, elbow and wrist joints remain connected through the complete motion range.",
    "hand_articulation_reviewed": "Both hands and their silhouettes remain complete and visually consistent during movement.",
    "occlusion_reviewed": "Layer order, overlap and foreground/background occlusion remain correct across poses.",
    "motion_preview_reviewed": "The rendered preview shows genuine articulated layer motion rather than a static-image sequence.",
}

class PresenterRigReviewError(RuntimeError):
    """Raised when the repository rig cannot safely enter creator review."""

def _asset_source(value: Any, label: str) -> str:
    if isinstance(value, dict):
        value = value.get("src")
    raw = str(value or "").strip()
    if not raw:
        raise PresenterRigReviewError(f"The presenter {label} asset has no source path.")
    return raw

def _verify_asset(bundle: Path, value: Any, label: str) -> None:
    raw = Path(_asset_source(value, label))
    if raw.is_absolute() or ".." in raw.parts:
        raise PresenterRigReviewError(f"The presenter {label} asset path is unsafe: {raw}.")
    unresolved = bundle / raw
    if unresolved.is_symlink():
        raise PresenterRigReviewError(f"The presenter {label} asset must not be a symlink: {raw}.")
    target = unresolved.resolve()
    if bundle not in target.parents or not target.is_file():
        raise PresenterRigReviewError(f"The presenter {label} asset is missing or unsafe: {raw}.")

def _verify_bundle(bundle: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    spec_path, report_path = bundle / "character.json", bundle / "separation-report.json"
    if not spec_path.is_file() or not report_path.is_file():
        raise PresenterRigReviewError("The bundle must contain character.json and separation-report.json.")
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PresenterRigReviewError("The presenter rig JSON files are unreadable.") from exc
    if not isinstance(spec, dict) or spec.get("id") != "violin-prince":
        raise PresenterRigReviewError("The review package must use the canonical Violin Prince character.")
    if not isinstance(report, dict) or report.get("character_id") != "violin-prince":
        raise PresenterRigReviewError("The separation report does not match the canonical character.")
    try:
        spec = validate_character_spec(spec)
    except Exception as exc:
        raise PresenterRigReviewError(f"The character specification failed rig validation: {exc}") from exc
    for layer in spec.get("layers", []):
        _verify_asset(bundle, layer.get("src"), f"layer {layer.get('role') or layer.get('id')}")
    for name, expression in (spec.get("expressions") or {}).items():
        _verify_asset(bundle, expression, f"expression {name}")
    for name, pose in (spec.get("pose_assets") or {}).items():
        _verify_asset(bundle, pose, f"pose {name}")
    return spec, report

def approval_template(bundle_sha256: str) -> dict[str, Any]:
    """Return a template that cannot authorize production until the creator completes it."""
    return {
        "schema_version": 1, "status": "pending_creator_review", "creator_approved": False,
        "approved_by": "", "approved_at": "", "approval_statement": "",
        "bundle_sha256": bundle_sha256, "approved_slots": [],
        "review": {field: False for field in REQUIRED_REVIEW_FIELDS},
        "instructions": (
            "This template is non-authorizing. Do not set creator_approved=true until you have "
            "personally reviewed the exact preview and every review item. Then set status=approved, "
            "identify yourself as the creator, enter the actual approval date and statement, set "
            "only the inspected review fields to true, and explicitly list only approved educational "
            "slot IDs. Keep bundle_sha256 unchanged. Do not include real-performance; it uses a "
            "separate full-body violin-performance rig and its separate approval process."
        ),
    }

def _validate_existing_approval(approval: dict[str, Any], report: dict[str, Any], digest: str) -> bool:
    candidate = report.get("status") == "candidate_ready_for_visual_review" and report.get("needs_visual_review") is True
    production = report.get("status") == "approved_for_production" and report.get("needs_visual_review") is False
    if candidate:
        if approval.get("status") != "pending_creator_review" or approval.get("creator_approved") is not False:
            raise PresenterRigReviewError("The separation report is still a review candidate but its approval file is not a pending template.")
        if approval.get("bundle_sha256") != digest:
            raise PresenterRigReviewError("The pending creator template does not match the current rig assets.")
        return False
    if not production:
        raise PresenterRigReviewError("The separation report is neither a visual-review candidate nor approved.")
    if approval.get("schema_version") != 1 or approval.get("status") != "approved":
        raise PresenterRigReviewError("The approved separation report lacks a schema-version-1 approval record.")
    if approval.get("creator_approved") is not True or approval.get("bundle_sha256") != digest:
        raise PresenterRigReviewError("Creator approval is missing or does not match the current rig bytes.")
    if approval.get("approved_by") != "creator" or not str(approval.get("approved_at") or "").strip():
        raise PresenterRigReviewError("Creator approval must identify the creator and actual approval date.")
    if not str(approval.get("approval_statement") or "").strip():
        raise PresenterRigReviewError("Creator approval must include an explicit approval statement.")
    slots = approval.get("approved_slots")
    if not isinstance(slots, list) or not slots or not set(slots).issubset(set(EDUCATIONAL_SLOTS)):
        raise PresenterRigReviewError("Approved slots must explicitly contain one or more educational slot IDs only.")
    review = approval.get("review")
    if not isinstance(review, dict) or any(review.get(field) is not True for field in REQUIRED_REVIEW_FIELDS):
        raise PresenterRigReviewError("Creator approval is incomplete: all six required review fields must be true.")
    return True

def prepare_review_package(bundle_dir: str | Path, output_dir: str | Path) -> dict[str, Any]:
    bundle = Path(bundle_dir).expanduser().resolve(strict=True)
    output = Path(output_dir).expanduser().resolve()
    if output == bundle or bundle in output.parents or output in bundle.parents:
        raise PresenterRigReviewError("The review output must be separate from the source rig directory.")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite an existing review package: {output}")
    spec, report = _verify_bundle(bundle)
    digest = rig_bundle_sha256(bundle)
    approval_path = bundle / "production-approval.json"
    if approval_path.exists():
        try:
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PresenterRigReviewError("The existing presenter approval file is unreadable.") from exc
        if not isinstance(approval, dict):
            raise PresenterRigReviewError("The existing presenter approval file must be a JSON object.")
        approved = _validate_existing_approval(approval, report, digest)
        template = approval
    else:
        if not (report.get("status") == "candidate_ready_for_visual_review" and report.get("needs_visual_review") is True):
            raise PresenterRigReviewError("A review template may only be created while the separation report explicitly awaits visual review.")
        approved = False
        template = approval_template(digest)

    output.mkdir(parents=True, exist_ok=False)
    copied_bundle = output / "bundle"
    shutil.copytree(bundle, copied_bundle)
    if not approval_path.exists():
        (copied_bundle / "production-approval.json").write_text(
            json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    (output / "production-approval-template.json").write_text(
        json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Violin Prince — Educational Presenter Rig Creator Review", "",
        f"- Review state: **{'already approved' if approved else 'pending creator review'}**",
        f"- Character: **{spec['id']}**",
        f"- Layer count: **{len(spec.get('layers', []))}**",
        f"- Expression count: **{len(spec.get('expressions', {}))}**",
        f"- Pose asset count: **{len(spec.get('pose_assets', {}))}**",
        f"- Bundle SHA-256: {digest}", "",
        "## Review the actual rendered preview", "",
        "Watch presenter-rig-preview.mp4 and inspect presenter-rig-contact-sheet.jpg. "
        "Use bundle/separation-preview.png to compare the separated artwork against the supplied character. "
        "The project exercises the head/neck, torso, both arm chains, expressions and pose range.", "",
        "## Required visual checks", "",
    ]
    for field in REQUIRED_REVIEW_FIELDS:
        lines.append(f"- [ ] {field} — {REVIEW_DESCRIPTIONS[field]}")
    lines.extend([
        "", "## How approval works", "",
        "The included bundle/production-approval.json is deliberately pending and grants no production permission. "
        "After personally completing all six checks, edit that JSON: set status to approved, "
        "creator_approved to true, approved_by to creator, enter the actual approved_at date "
        "and a clear approval_statement, set every inspected review field to true, and populate "
        "approved_slots with only the educational slot IDs you approve: music-secrets, "
        "production-tech, and/or melody-stories.", "",
        "In the same change, update bundle/separation-report.json to status: approved_for_production "
        "and needs_visual_review: false. Keep every other source measurement unchanged. The bundle hash "
        "excludes only the approval file and those two mutable review-state fields; any change to source "
        "artwork, character geometry, or diagnostic evidence invalidates the approval.", "",
        "Do not approve real-performance here. That slot uses the separate full-body performance rig, "
        "creator review package and recording-specific validation.", "",
        "## What this preview does not prove", "",
        "Automated raster diagnostics check file dimensions, alpha coverage, layer bounds and joint proximity. "
        "They do not certify artistic quality, natural anatomy, clean seams, expression quality or creator intent. "
        "The rendered preview is synthetic preview scaffolding, not approved narration or creator-recorded violin audio. "
        "This workflow never publishes or enables the YouTube uploader.", "",
    ])
    (output / "CREATOR-REVIEW-GUIDE.md").write_text("\n".join(lines), encoding="utf-8")
    return {"status": "already_approved" if approved else "pending_creator_review",
            "character_id": spec["id"], "bundle_sha256": digest, "bundle_dir": str(copied_bundle),
            "review_fields": list(REQUIRED_REVIEW_FIELDS), "approved_slots": list(template.get("approved_slots") or [])}

def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a non-publishing educational presenter review package.")
    parser.add_argument("--bundle-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        result = prepare_review_package(args.bundle_dir, args.output_dir)
    except (OSError, PresenterRigReviewError, ValueError) as exc:
        raise SystemExit(f"Presenter rig review package failed: {exc}") from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
