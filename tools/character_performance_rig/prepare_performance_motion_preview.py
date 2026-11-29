#!/usr/bin/env python3
"""Stage the isolated Violin Prince full-body Motion preview project."""
from __future__ import annotations

import argparse
from collections import deque
import copy
import json
import shutil
from pathlib import Path
from typing import Any

from PIL import Image
from assemble_performance_preview import fit_layer




def remove_checkerboard_edge_pixels(
    image: Image.Image,
    palette: tuple[int, int] = (248, 200),
    tolerance: int = 12,
) -> tuple[Image.Image, int]:
    """Remove only edge-adjacent neutral pixels matching the source checkerboard."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    values = list(rgba.getdata())
    original_alpha = [pixel[3] for pixel in values]
    remove = bytearray(width * height)

    def is_palette_pixel(pixel: tuple[int, int, int, int]) -> bool:
        red, green, blue, alpha = pixel
        if alpha == 0 or max(red, green, blue) - min(red, green, blue) > 9:
            return False
        level = (red + green + blue) / 3
        return any(abs(level - shade) <= tolerance for shade in palette)

    for index, pixel in enumerate(values):
        if not is_palette_pixel(pixel):
            continue
        x = index % width
        y = index // width
        adjacent_to_transparent = False
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if nx < 0 or nx >= width or ny < 0 or ny >= height:
                    adjacent_to_transparent = True
                    break
                if original_alpha[ny * width + nx] == 0:
                    adjacent_to_transparent = True
                    break
            if adjacent_to_transparent:
                break
        if adjacent_to_transparent:
            remove[index] = 1

    pixel_data = []
    removed = 0
    for index, pixel in enumerate(values):
        if remove[index]:
            pixel_data.append((pixel[0], pixel[1], pixel[2], 0))
            removed += 1
        else:
            pixel_data.append(pixel)
    rgba.putdata(pixel_data)
    return rgba, removed



def remove_exact_checkerboard_gray_pixels(
    image: Image.Image,
    palette: tuple[int, int] = (248, 200),
    tolerance: int = 3,
    preserve_bottom_pixels: int = 0,
) -> tuple[Image.Image, int]:
    """Remove near-exact neutral checkerboard shades from selected preview layers."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = list(rgba.getdata())
    keep_until_y = max(0, height - int(preserve_bottom_pixels))
    out = []
    removed = 0
    for index, (red, green, blue, alpha) in enumerate(pixels):
        x = index % width
        y = index // width
        neutral = max(red, green, blue) - min(red, green, blue) <= 4
        level = (red + green + blue) / 3
        matches_palette = any(abs(level - shade) <= tolerance for shade in palette)
        should_remove = (
            alpha > 0
            and y < keep_until_y
            and neutral
            and matches_palette
        )
        if should_remove:
            out.append((red, green, blue, 0))
            removed += 1
        else:
            out.append((red, green, blue, alpha))
    rgba.putdata(out)
    return rgba, removed



def remove_small_checkerboard_color_regions(
    image: Image.Image,
    palette: tuple[int, int] = (248, 200),
    tolerance: int = 24,
    max_component_pixels: int = 768,
    preserve_bottom_pixels: int = 0,
) -> tuple[Image.Image, int]:
    """Remove small embedded neutral checkerboard-colored regions from selected layers."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = list(rgba.getdata())
    candidate = bytearray(width * height)
    keep_until_y = max(0, height - int(preserve_bottom_pixels))

    for index, (red, green, blue, alpha) in enumerate(pixels):
        y = index // width
        if alpha == 0 or y >= keep_until_y:
            continue
        if max(red, green, blue) - min(red, green, blue) > 8:
            continue
        level = (red + green + blue) / 3
        if any(abs(level - shade) <= tolerance for shade in palette):
            candidate[index] = 1

    visited = bytearray(width * height)
    remove = bytearray(width * height)
    offsets = (-1, 0, 1)
    for start, is_candidate in enumerate(candidate):
        if not is_candidate or visited[start]:
            continue
        queue = deque([start])
        visited[start] = 1
        component = []
        while queue:
            index = queue.popleft()
            component.append(index)
            x = index % width
            y = index // width
            for dy in offsets:
                for dx in offsets:
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if nx < 0 or nx >= width or ny < 0 or ny >= height:
                        continue
                    neighbor = ny * width + nx
                    if not candidate[neighbor] or visited[neighbor]:
                        continue
                    visited[neighbor] = 1
                    queue.append(neighbor)
        if len(component) <= int(max_component_pixels):
            for index in component:
                remove[index] = 1

    out = []
    removed = 0
    for index, pixel in enumerate(pixels):
        if remove[index]:
            out.append((pixel[0], pixel[1], pixel[2], 0))
            removed += 1
        else:
            out.append(pixel)
    rgba.putdata(out)
    return rgba, removed


def remove_small_alpha_components(image: Image.Image, minimum_pixels: int = 64) -> tuple[Image.Image, int]:
    """Remove small disconnected matte fragments without touching source pixels."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    alpha = rgba.getchannel("A")
    values = alpha.tobytes()
    visited = bytearray(width * height)
    keep = bytearray(width * height)
    offsets = (-1, 0, 1)

    for start, opacity in enumerate(values):
        if opacity == 0 or visited[start]:
            continue
        queue = deque([start])
        visited[start] = 1
        component = []
        while queue:
            index = queue.popleft()
            component.append(index)
            x = index % width
            y = index // width
            for dy in offsets:
                for dx in offsets:
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if nx < 0 or nx >= width or ny < 0 or ny >= height:
                        continue
                    neighbor = ny * width + nx
                    if values[neighbor] == 0 or visited[neighbor]:
                        continue
                    visited[neighbor] = 1
                    queue.append(neighbor)
        if len(component) >= int(minimum_pixels):
            for index in component:
                keep[index] = 1

    # Keep the largest visible component if the threshold was too aggressive.
    if not any(keep):
        visible = [index for index, value in enumerate(values) if value > 0]
        if visible:
            for index in visible:
                keep[index] = 1

    cleaned_alpha = Image.new("L", (width, height), 0)
    cleaned_pixels = cleaned_alpha.load()
    kept = 0
    for index, value in enumerate(values):
        if keep[index] and value:
            cleaned_pixels[index % width, index // width] = value
            kept += 1
    removed = sum(1 for value in values if value > 0) - kept
    rgba.putalpha(cleaned_alpha)
    return rgba, removed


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
    cleanup_layer_ids = {
        "pelvis", "bow_upper_arm", "violin_upper_arm",
        "left_thigh", "right_thigh", "left_shin", "right_shin",
        "torso_jacket", "head_neck", "bow_forearm", "violin_forearm",
    }
    palette_cleanup_layer_ids = {
        "pelvis", "bow_upper_arm", "violin_upper_arm",
        "left_thigh", "right_thigh", "left_shin", "right_shin",
        "bow_forearm", "violin_forearm",
    }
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
        removed_small_components = 0
        removed_checkerboard_edge_pixels = 0
        removed_exact_palette_pixels = 0
        removed_small_palette_regions = 0
        cleanup_applied = str(layer["id"]) in cleanup_layer_ids
        palette_cleanup_applied = str(layer["id"]) in palette_cleanup_layer_ids
        if cleanup_applied:
            with Image.open(target) as opened:
                edge_cleaned, removed_checkerboard_edge_pixels = remove_checkerboard_edge_pixels(
                    opened, palette=(248, 200), tolerance=12
                )
                if palette_cleanup_applied:
                    exact_cleaned, removed_exact_palette_pixels = remove_exact_checkerboard_gray_pixels(
                        edge_cleaned,
                        palette=(248, 200),
                        tolerance=3,
                        preserve_bottom_pixels=64 if str(layer["id"]) in {"left_shin", "right_shin"} else 0,
                    )
                    palette_cleaned, removed_small_palette_regions = remove_small_checkerboard_color_regions(
                        exact_cleaned,
                        palette=(248, 200),
                        tolerance=24,
                        max_component_pixels=768,
                        preserve_bottom_pixels=64 if str(layer["id"]) in {"left_shin", "right_shin"} else 0,
                    )
                else:
                    palette_cleaned = edge_cleaned
                cleaned, removed_small_components = remove_small_alpha_components(palette_cleaned, 64)
            cleaned.save(target, "PNG", optimize=True)

        copied.append({
            "id": layer["id"],
            "file": output_name,
            "source_file": source.name,
            "preview_src": layer["src"],
            "preview_xy": [layer["x"], int(layer["y"])],
            "size": [int(layer["width"]), int(layer["height"])],
            "staging_method": staging_method,
            "applied_source_transform": transform_metadata,
            "small_component_cleanup_applied": cleanup_applied,
            "palette_cleanup_applied": palette_cleanup_applied,
            "discarded_checkerboard_edge_pixels": removed_checkerboard_edge_pixels,
            "discarded_exact_palette_pixels": removed_exact_palette_pixels,
            "discarded_small_palette_regions": removed_small_palette_regions,
            "discarded_small_component_pixels": removed_small_components,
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
        "small_component_cleanup_threshold": 64,
        "checkerboard_palette_cleanup": {
            "edge_palette": [248, 200],
            "edge_tolerance": 12,
            "exact_neutral_palette": [248, 200],
            "exact_tolerance": 3,
            "edge_adjacent_only": True,
            "applied_layers": sorted(palette_cleanup_layer_ids),
            "preserved_lower_shoe_pixels": 64,
            "small_neutral_region_tolerance": 24,
            "small_neutral_region_max_pixels": 768,
        },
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
