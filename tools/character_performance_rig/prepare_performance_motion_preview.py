#!/usr/bin/env python3
"""Stage the isolated Violin Prince full-body Motion preview project."""
from __future__ import annotations

import argparse
import copy
import json
import shutil
from pathlib import Path
from typing import Any

from PIL import Image
from assemble_performance_preview import fit_layer


def prepare(spec_path: Path, output: Path, *, crop_x: int = 480, canvas_width: int = 500) -> dict[str, Any]:
    spec_path = spec_path.resolve(strict=True)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("production_approved") is not False:
        raise ValueError("The preview profile must remain production_approved=false.")
    if spec.get("gates", {}).get("publishing") != "disabled":
        raise ValueError("Publishing must remain disabled.")
    character = copy.deepcopy(spec)
    character_id = str(character.get("id") or "")
    if not character_id:
        raise ValueError("Performance character profile has no id.")

    source_dir = spec_path.parent
    allowed_asset_root = source_dir.parent.resolve()
    output = output.resolve()
    asset_dir = output / "assets" / "characters" / character_id
    asset_dir.mkdir(parents=True, exist_ok=True)

    copied = []
    for layer in character.get("layers", []):
        source = (source_dir / str(layer["src"])).resolve(strict=True)
        if allowed_asset_root not in source.parents:
            raise ValueError(f"Character source asset escapes the characters asset root: {source}")
        output_name = str(layer["id"]) + ".png"
        target = asset_dir / output_name

        source_target_box = layer.get("source_target_box")
        transform_metadata = {
            "target_box": source_target_box,
            "rotation_degrees": float(layer.get("source_rotation_degrees", 0)),
            "stretch": bool(layer.get("source_stretch", False)),
            "crop_box": layer.get("source_crop_box"),
        }
        if source_target_box is not None:
            with Image.open(source) as opened:
                source_image = opened.convert("RGBA")
            fitted = fit_layer(
                source_image,
                source_target_box,
                transform_metadata["rotation_degrees"],
                transform_metadata["stretch"],
                transform_metadata["crop_box"],
            )
            expected_size = (int(layer["width"]), int(layer["height"]))
            if fitted.size != expected_size:
                raise ValueError(
                    f"Assembly/staging mismatch for {layer['id']}: "
                    f"fit produced {fitted.size}, profile expects {expected_size}"
                )
            fitted.save(target, "PNG", optimize=True)
            staging_method = "same_fit_as_static_assembly"
        else:
            shutil.copy2(source, target)
            staging_method = "prederived_cutout"

        layer["src"] = (Path("assets") / "characters" / character_id / output_name).as_posix()
        layer["x"] = int(layer["x"]) - crop_x
        for key in ("source_target_box", "source_rotation_degrees", "source_stretch", "source_crop_box"):
            layer.pop(key, None)
        copied.append({
            "id": layer["id"],
            "file": output_name,
            "source_file": source.name,
            "preview_src": layer["src"],
            "preview_xy": [layer["x"], int(layer["y"])],
            "size": [int(layer["width"]), int(layer["height"])],
            "staging_method": staging_method,
            "applied_source_transform": transform_metadata,
        })

    old_width = int(character["canvas"]["width"])
    if crop_x < 0 or crop_x + canvas_width > old_width:
        raise ValueError("Preview crop must lie inside the assembled character canvas.")
    character["canvas"] = {"width": canvas_width, "height": int(spec["canvas"]["height"])}
    for node in character["performance_hierarchy"]["nodes"]:
        node["pivot"]["x"] = float(node["pivot"]["x"]) - crop_x
    for attachment in character["performance_hierarchy"].get("attachments", []):
        attachment["anchor"]["x"] = float(attachment["anchor"]["x"]) - crop_x

    scenes = []
    labels = {
        "scene-idle": ("Performance idle", "Balance and subtle whole-body breathing"),
        "scene-bow-cycle": ("Violin bowing", "Bow arm, wrist and attached bow move together"),
        "scene-head-turn": ("Head turn", "Neck pivot with torso counterbalance"),
        "scene-hip-sway": ("Hip sway", "Pelvis motion propagates through both thigh and shin chains"),
        "scene-knee-bend": ("Knee bend", "Separate shin layers articulate at both knee pivots"),
    }
    for item in spec.get("preview_scenes", []):
        scene_id = str(item["id"])
        title, caption = labels.get(scene_id, (scene_id, item.get("purpose", "")))
        scenes.append({
            "id": scene_id,
            "start": float(item["start"]),
            "duration": float(item["duration"]),
            "title": title,
            "caption": caption,
            "background_color": "#090f19",
            "transition_in": "cut",
            "director_camera": {"movement": "locked_off", "shot_size": "medium"},
            "character_actions": {
                character_id: {"visible": True}
            },
        })

    duration = max(float(scene["start"]) + float(scene["duration"]) for scene in scenes)
    project = {
        "title": "Violin Prince — Full-body performance rig review",
        "width": 720,
        "height": 1280,
        "fps": 25,
        "duration_seconds": duration,
        "scenes": scenes,
        "characters": [character],
        "diagnostics": {
            "kind": "isolated_full_body_performance_rig_preview",
            "profile": spec_path.name,
            "preview_only": True,
            "production_approved": False,
            "publishing": "disabled",
            "main_branch_changes_allowed": False,
            "motion_system": "opt_in_performance_hierarchy",
            "validated_layer_count": len(copied),
            "validated_hierarchy_node_count": len(character["performance_hierarchy"]["nodes"]),
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    project_path = output / "project.json"
    project_path.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "status": "STAGED_FOR_PREVIEW_RENDER",
        "production_approved": False,
        "publishing": "disabled",
        "canvas": project["characters"][0]["canvas"],
        "composition": {"width": project["width"], "height": project["height"], "fps": project["fps"]},
        "crop_x_from_assembly_canvas": crop_x,
        "copied_asset_count": len(copied),
        "copied_assets": copied,
        "scene_count": len(scenes),
        "duration_seconds": duration,
        "notes": [
            "The original full-body assembly uses a wider landscape reference canvas.",
            "The preview applies a centered horizontal crop and shifts all layer coordinates and hierarchy pivots consistently.",
            "This is a render proof, not production approval or YouTube publication.",
        ],
    }
    (output / "staging-report.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--spec",
        default="autopilot/engine/assets/characters/violin-prince-performance-rig-review/performance-character-spec.json",
    )
    parser.add_argument("--output", default="work/performance-rig-preview/staged")
    parser.add_argument("--crop-x", type=int, default=480)
    parser.add_argument("--canvas-width", type=int, default=500)
    args = parser.parse_args()
    report = prepare(Path(args.spec), Path(args.output), crop_x=args.crop_x, canvas_width=args.canvas_width)
    print(json.dumps({
        "status": report["status"],
        "copied_asset_count": report["copied_asset_count"],
        "scene_count": report["scene_count"],
        "duration_seconds": report["duration_seconds"],
        "production_approved": False,
        "publishing": "disabled",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
