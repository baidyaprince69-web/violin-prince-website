#!/usr/bin/env python3
"""Validate the isolated full-body Violin Prince performance-rig blueprint.

This checks file integrity and hierarchy metadata only. It does not claim that
the parts have been assembled, that the pivots are correct, or that the rig is
ready for production animation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image


class BlueprintError(RuntimeError):
    pass


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BlueprintError(f"Could not read JSON: {path}") from exc
    if not isinstance(value, dict):
        raise BlueprintError(f"Expected a JSON object: {path}")
    return value


def _assert_acyclic(parts: list[dict[str, Any]]) -> None:
    by_id = {str(item["id"]): item for item in parts}
    for item in parts:
        parent = item.get("parent")
        if parent is not None and parent not in by_id:
            raise BlueprintError(f"{item['id']} references missing parent {parent!r}.")

    state: dict[str, int] = {}

    def visit(part_id: str) -> None:
        marker = state.get(part_id, 0)
        if marker == 1:
            raise BlueprintError(f"Hierarchy cycle detected at {part_id}.")
        if marker == 2:
            return
        state[part_id] = 1
        parent = by_id[part_id].get("parent")
        if parent is not None:
            visit(str(parent))
        state[part_id] = 2

    for part_id in by_id:
        visit(part_id)


def validate_blueprint(repo_root: Path, spec_path: Path) -> dict[str, Any]:
    spec = _load_json(spec_path)
    if spec.get("status") != "BLUEPRINT_VALIDATION_ONLY":
        raise BlueprintError("Blueprint status must remain BLUEPRINT_VALIDATION_ONLY.")
    if spec.get("production_approved") is not False:
        raise BlueprintError("Production approval must remain false.")
    if spec.get("human_review_required") is not True:
        raise BlueprintError("Human visual review must remain required.")
    if spec.get("safety_gates", {}).get("publish_enabled") is not False:
        raise BlueprintError("Publishing must remain disabled.")
    if spec.get("safety_gates", {}).get("production_bundle_write_enabled") is not False:
        raise BlueprintError("Production-bundle writes must remain disabled.")
    if spec.get("safety_gates", {}).get("main_branch_changes_allowed") is not False:
        raise BlueprintError("Main-branch changes must remain disabled.")

    parts = spec.get("parts")
    if not isinstance(parts, list) or len(parts) != 20:
        raise BlueprintError("Expected exactly 20 approved cutout assets.")
    ids = [str(item.get("id") or "") for item in parts]
    paths = [str(item.get("file") or "") for item in parts]
    if len(set(ids)) != len(ids):
        raise BlueprintError("Part IDs must be unique.")
    if len(set(paths)) != len(paths):
        raise BlueprintError("Part file paths must be unique.")

    manifest_path = repo_root / spec["source"]["cutout_manifest"]
    manifest = _load_json(manifest_path)
    manifest_parts = {
        str(item.get("file")): item for item in manifest.get("parts", [])
        if isinstance(item, dict)
    }
    asset_root = repo_root / str(spec["asset_root"])
    validated = []
    for item in parts:
        relative = str(item["file"])
        if relative not in manifest_parts:
            raise BlueprintError(f"{relative} is missing from the approved cutout manifest.")
        path = (asset_root / relative).resolve()
        if asset_root.resolve() not in path.parents:
            raise BlueprintError(f"Unsafe asset path: {relative}")
        if not path.is_file():
            raise BlueprintError(f"Missing cutout: {path}")
        with Image.open(path) as image:
            if image.format != "PNG":
                raise BlueprintError(f"{relative} is not a PNG.")
            if image.mode != "RGBA":
                raise BlueprintError(f"{relative} must be RGBA, got {image.mode}.")
            actual_size = {"width": image.width, "height": image.height}
            alpha_extrema = image.getchannel("A").getextrema()
            if alpha_extrema[0] != 0:
                raise BlueprintError(f"{relative} has no transparent pixels.")
            if alpha_extrema[1] == 0:
                raise BlueprintError(f"{relative} is fully transparent.")
        declared_size = manifest_parts[relative].get("crop_dimensions")
        if actual_size != declared_size:
            raise BlueprintError(
                f"{relative} dimensions {actual_size} do not match manifest {declared_size}."
            )
        validated.append({
            "id": item["id"],
            "file": relative,
            "size": actual_size,
            "transparent": True,
            "use": item.get("use"),
        })

    _assert_acyclic(parts)
    selected = {item["id"] for item in parts if item.get("use") in {"primary", "performance_pose"}}
    required = {
        "head_neck", "torso_jacket", "pelvis", "left_leg", "right_leg",
        "left_upper_sleeve", "left_forearm_sleeve", "hand_grip_violin_neck",
        "right_upper_sleeve", "right_forearm_sleeve", "hand_grip_bow",
        "violin_body_horizontal", "violin_neck", "violin_scroll", "bow_diagonal",
    }
    missing = sorted(required - selected)
    if missing:
        raise BlueprintError("Performance pose is missing required parts: " + ", ".join(missing))

    constraints = spec.get("constraints", [])
    if len(constraints) != 2:
        raise BlueprintError("Expected both violin-hand and bow-hand attachment constraints.")
    if {item.get("id") for item in constraints} != {"violin_hand_to_neck", "bow_hand_to_bow"}:
        raise BlueprintError("Grip attachment constraint IDs are incorrect.")

    if spec.get("canvas", {}).get("assembled_layer_positions") != "NOT YET ASSIGNED":
        raise BlueprintError(
            "Source-sheet boxes must not be misrepresented as assembled character positions."
        )

    return {
        "status": "passed",
        "blueprint_id": spec["id"],
        "production_approved": False,
        "validated_part_count": len(validated),
        "performance_pose_part_count": len(selected),
        "alternate_part_count": len(parts) - len(selected),
        "validated_parts": validated,
        "joint_count": len(spec.get("joint_plan", [])),
        "constraint_count": len(constraints),
        "assembly_status": "pending_layout_calibration",
        "renderer_gaps": spec["renderer_gap_audit"]["missing_for_this_performance_rig"],
        "publishing": "disabled",
        "note": (
            "File integrity and hierarchy metadata passed. No assembled positions, "
            "joint pivots, artistic edges, or animation have been approved."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", default=".")
    parser.add_argument(
        "--spec",
        default="autopilot/engine/assets/characters/violin-prince-performance-rig-review/performance-rig-spec.json",
    )
    parser.add_argument("--report", default="")
    args = parser.parse_args()
    repo_root = Path(args.repo_root).resolve()
    spec_path = repo_root / args.spec
    try:
        report = validate_blueprint(repo_root, spec_path)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        report_path = repo_root / args.report
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
