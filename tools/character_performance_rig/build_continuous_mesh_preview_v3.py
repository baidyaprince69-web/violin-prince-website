#!/usr/bin/env python3
"""Render a continuous, smooth-mesh violin performance proof from one intact RGBA plate.

This deliberately avoids independent body-part cutouts. A coarse control mesh is
deformed with overlapping Gaussian joint influences, then sampled as one image.
The mesh cannot expose cut edges because no body pieces are separated.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "source-base-review/primary_full_body_plate.png"
)
DEFAULT_OUTPUT = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "continuous-mesh-review-v3"
)
FPS = 25
DURATION = 6.0
OUTPUT_SIZE = (720, 1280)
MESH_SPACING = 16


def _gaussian_weight(x: np.ndarray, y: np.ndarray, cx: float, cy: float,
                     sx: float, sy: float) -> np.ndarray:
    dx = (x - cx) / max(1.0, sx)
    dy = (y - cy) / max(1.0, sy)
    return np.exp(-0.5 * (dx * dx + dy * dy)).astype(np.float32)


def _add_translation(dx: np.ndarray, dy: np.ndarray, x: np.ndarray, y: np.ndarray,
                     pivot: tuple[float, float], offset: tuple[float, float],
                     sigma: tuple[float, float]) -> None:
    weight = _gaussian_weight(x, y, pivot[0], pivot[1], sigma[0], sigma[1])
    dx += np.float32(offset[0]) * weight
    dy += np.float32(offset[1]) * weight


def _add_rotation(dx: np.ndarray, dy: np.ndarray, x: np.ndarray, y: np.ndarray,
                  pivot: tuple[float, float], angle: float,
                  sigma: tuple[float, float]) -> None:
    cx, cy = pivot
    rx = x - cx
    ry = y - cy
    cosine = math.cos(angle)
    sine = math.sin(angle)
    moved_x = cosine * rx - sine * ry
    moved_y = sine * rx + cosine * ry
    weight = _gaussian_weight(x, y, cx, cy, sigma[0], sigma[1])
    dx += (moved_x - rx).astype(np.float32) * weight
    dy += (moved_y - ry).astype(np.float32) * weight


def build_mesh_maps(width: int, height: int, time_seconds: float,
                    duration: float = DURATION,
                    spacing: int = MESH_SPACING) -> tuple[np.ndarray, np.ndarray, dict]:
    """Build an inverse sampling map from a deformed coarse control mesh."""
    if width < 2 or height < 2 or spacing < 4:
        raise ValueError("Mesh dimensions and spacing are too small.")

    columns = max(2, int(math.ceil((width - 1) / spacing)) + 1)
    rows = max(2, int(math.ceil((height - 1) / spacing)) + 1)
    mesh_x_values = np.linspace(0, width - 1, columns, dtype=np.float32)
    mesh_y_values = np.linspace(0, height - 1, rows, dtype=np.float32)
    mesh_x, mesh_y = np.meshgrid(mesh_x_values, mesh_y_values)
    displacement_x = np.zeros_like(mesh_x, dtype=np.float32)
    displacement_y = np.zeros_like(mesh_y, dtype=np.float32)

    phase = (2.0 * math.pi * 3.0 * (time_seconds % duration) / duration)
    # A shaped stroke adds a small second harmonic so the bow changes direction
    # with a more deliberate musical accent instead of a perfectly mechanical sine.
    stroke = math.sin(phase) + 0.20 * math.sin(2.0 * phase - 0.25)
    recovery = math.cos(phase) + 0.15 * math.cos(2.0 * phase - 0.25)
    phrase = math.sin(phase * 0.5 - 0.60)
    breath = math.cos(phase * 0.5 - 0.20)

    # Whole-performer phrasing: small, connected weight shift from the pelvis.
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (690, 430), (6.5 * phrase, 2.6 * breath), (330, 440)
    )
    _add_rotation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (690, 365), math.radians(0.95 * phrase), (360, 520)
    )

    # Upper-body follow-through, subtle enough to retain the recognisable pose.
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (690, 325), (0.0, -5.5 * breath), (235, 255)
    )
    _add_rotation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (690, 174), math.radians(2.2 * math.sin(phase - 0.35)),
        (118, 132)
    )

    # Bow arm: shoulder -> elbow -> wrist. Overlapping influences form a smooth
    # continuous deformation rather than three independent hinge rotations.
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (585, 205), (7.0 * stroke, -3.5 * recovery), (190, 190)
    )
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (555, 252), (19.0 * stroke, -6.0 * recovery), (142, 142)
    )
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (681, 266), (44.0 * stroke, -14.0 * recovery), (122, 108)
    )

    # Violin-support arm and instrument contact remain comparatively steady.
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (790, 204), (2.0 * stroke, -1.1 * recovery), (155, 140)
    )
    _add_translation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (870, 218), (2.8 * stroke, 1.4 * recovery), (92, 84)
    )

    # A very small bow-hand follow-through around the wrist keeps the bowing
    # gesture alive without swinging the prop independently.
    _add_rotation(
        displacement_x, displacement_y, mesh_x, mesh_y,
        (681, 266), math.radians(2.4 * stroke), (210, 245)
    )

    # Interpolate the coarse mesh displacement to the raster sampling grid.
    dense_dx = cv2.resize(displacement_x, (width, height), interpolation=cv2.INTER_CUBIC)
    dense_dy = cv2.resize(displacement_y, (width, height), interpolation=cv2.INTER_CUBIC)
    grid_x, grid_y = np.meshgrid(
        np.arange(width, dtype=np.float32),
        np.arange(height, dtype=np.float32)
    )
    # Inverse map: for each destination pixel, sample its source coordinate.
    map_x = np.ascontiguousarray(grid_x - dense_dx, dtype=np.float32)
    map_y = np.ascontiguousarray(grid_y - dense_dy, dtype=np.float32)

    horizontal_steps = np.sqrt(
        np.diff(displacement_x, axis=1) ** 2 + np.diff(displacement_y, axis=1) ** 2
    )
    vertical_steps = np.sqrt(
        np.diff(displacement_x, axis=0) ** 2 + np.diff(displacement_y, axis=0) ** 2
    )
    grad_x_y, grad_x_x = np.gradient(dense_dx)
    grad_y_y, grad_y_x = np.gradient(dense_dy)
    jacobian = (1.0 + grad_x_x) * (1.0 + grad_y_y) - grad_x_y * grad_y_x

    diagnostics = {
        "mesh_rows": rows,
        "mesh_columns": columns,
        "mesh_vertices": rows * columns,
        "mesh_spacing_px": spacing,
        "stroke_phase_radians": round(phase, 6),
        "bow_wrist_horizontal_influence_px": round(44.0 * stroke, 3),
        "bow_elbow_horizontal_influence_px": round(19.0 * stroke, 3),
        "bow_wrist_vertical_influence_px": round(-14.0 * recovery, 3),
        "bow_grip_rotation_degrees": round(2.4 * stroke, 3),
        "whole_body_phrase_influence_px": round(6.5 * phrase, 3),
        "max_mesh_displacement_px": round(
            float(np.max(np.sqrt(displacement_x ** 2 + displacement_y ** 2))), 3
        ),
        "max_neighbor_mesh_vertex_delta_px": round(
            float(max(np.max(horizontal_steps), np.max(vertical_steps))), 3
        ),
        "minimum_mesh_jacobian": round(float(np.min(jacobian)), 6),
    }
    return map_x, map_y, diagnostics


def deform_frame(source_rgba: np.ndarray, time_seconds: float,
                 duration: float = DURATION) -> tuple[np.ndarray, dict]:
    if source_rgba.ndim != 3 or source_rgba.shape[2] != 4:
        raise ValueError("Source plate must be an RGBA image.")
    height, width = source_rgba.shape[:2]
    map_x, map_y, diagnostics = build_mesh_maps(width, height, time_seconds, duration)
    frame = cv2.remap(
        source_rgba,
        map_x,
        map_y,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    frame[:, :, 3] = np.clip(frame[:, :, 3], 0, 255).astype(np.uint8)
    diagnostics["alpha_pixels"] = int(np.count_nonzero(frame[:, :, 3]))
    return frame, diagnostics


def make_stage_background(size: tuple[int, int]) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = (xx - width * 0.5) / (width * 0.7)
    ny = (yy - height * 0.43) / (height * 0.65)
    spotlight = np.exp(-2.2 * (nx * nx + ny * ny))
    floor_glow = np.exp(-((yy - height * 0.9) / (height * 0.16)) ** 2)
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:, :, 0] = np.clip(12 + 9 * spotlight + 3 * floor_glow, 0, 255)
    image[:, :, 1] = np.clip(15 + 9 * spotlight + 5 * floor_glow, 0, 255)
    image[:, :, 2] = np.clip(21 + 12 * spotlight + 8 * floor_glow, 0, 255)
    return Image.fromarray(image, mode="RGB")


def prepare_sprite(source_rgba: np.ndarray) -> tuple[Image.Image, dict]:
    source = Image.fromarray(source_rgba, mode="RGBA")
    alpha_bbox = source.getchannel("A").getbbox()
    if alpha_bbox is None:
        raise ValueError("Source plate is fully transparent.")
    left, top, right, bottom = alpha_bbox
    margin_x = max(16, int((right - left) * 0.06))
    margin_y = max(16, int((bottom - top) * 0.025))
    crop_box = (
        max(0, left - margin_x),
        max(0, top - margin_y),
        min(source.width, right + margin_x),
        min(source.height, bottom + margin_y),
    )
    sprite = source.crop(crop_box)
    max_w = int(OUTPUT_SIZE[0] * 0.88)
    max_h = int(OUTPUT_SIZE[1] * 0.86)
    scale = min(max_w / sprite.width, max_h / sprite.height)
    final_size = (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale)))
    sprite = sprite.resize(final_size, Image.Resampling.LANCZOS)
    report = {
        "source_alpha_bbox_xyxy": list(alpha_bbox),
        "source_crop_box_xyxy": list(crop_box),
        "sprite_size": list(final_size),
        "scale": round(scale, 6),
    }
    return sprite, report


def composite_stage(source_rgba: np.ndarray, stage: Image.Image,
                    placement: dict) -> Image.Image:
    warped = Image.fromarray(source_rgba, mode="RGBA")
    left, top, right, bottom = placement["crop_box"]
    sprite = warped.crop((left, top, right, bottom))
    sprite = sprite.resize(tuple(placement["sprite_size"]), Image.Resampling.LANCZOS)

    x = (OUTPUT_SIZE[0] - sprite.width) // 2
    y = (OUTPUT_SIZE[1] - sprite.height) // 2 + placement["vertical_offset"]
    canvas = stage.copy().convert("RGBA")

    # Soft stage shadow is derived from the same alpha silhouette, not a second
    # character layer. It provides separation without moving or redrawing anatomy.
    shadow_alpha = sprite.getchannel("A").filter(ImageFilter.GaussianBlur(13))
    shadow_alpha = shadow_alpha.point(lambda value: int(value * 0.33))
    shadow = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    shadow.putalpha(shadow_alpha)
    canvas.alpha_composite(shadow, (x + 3, y + 9))
    canvas.alpha_composite(sprite, (x, y))
    return canvas.convert("RGB")


def _make_contact_sheet(frames: list[Image.Image], output_path: Path) -> None:
    picks = [0, len(frames) // 4, len(frames) // 2, (3 * len(frames)) // 4, len(frames) - 1]
    thumb_w = 216
    thumb_h = 384
    gap = 18
    header = 46
    sheet = Image.new("RGB", (thumb_w * len(picks) + gap * (len(picks) + 1),
                              thumb_h + header + 28), (17, 21, 28))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
    draw = ImageDraw.Draw(sheet)
    for index, pick in enumerate(picks):
        thumb = frames[pick].resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        x = gap + index * (thumb_w + gap)
        sheet.paste(thumb, (x, header))
        draw.text((x, 16), f"FRAME {pick:03d}", font=font, fill=(238, 220, 185))
    sheet.save(output_path, "PNG", optimize=True)


def render(source_path: Path, output_dir: Path,
           duration: float = DURATION, fps: int = FPS) -> dict:
    if duration <= 0 or fps < 12:
        raise ValueError("Duration must be positive and FPS must be at least 12.")
    rgba = np.asarray(Image.open(source_path).convert("RGBA"), dtype=np.uint8)
    if not np.any(rgba[:, :, 3] > 0):
        raise ValueError("Source plate contains no visible character pixels.")

    sprite, sprite_report = prepare_sprite(rgba)
    left, top, right, bottom = (0, 0, rgba.shape[1], rgba.shape[0])
    placement = {
        "crop_box": sprite_report["source_crop_box_xyxy"],
        "sprite_size": list(sprite.size),
        "vertical_offset": 0
    }
    stage = make_stage_background(OUTPUT_SIZE)
    output_dir.mkdir(parents=True, exist_ok=True)

    frame_count = int(round(duration * fps))
    video_path = output_dir / "continuous-mesh-violin-performance.mp4"
    gif_path = output_dir / "continuous-mesh-violin-performance.gif"
    sheet_path = output_dir / "continuous-mesh-contact-sheet.png"

    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}",
        "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium",
        "-crf", "19", "-pix_fmt", "yuv420p",
        str(video_path)
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    gif_frames: list[Image.Image] = []
    contact_frames: list[Image.Image] = []
    diagnostics: list[dict] = []
    background_frame = np.asarray(stage.convert("RGB"), dtype=np.uint8)

    try:
        for frame_index in range(frame_count):
            time_seconds = frame_index / fps
            warped, frame_report = deform_frame(rgba, time_seconds, duration)
            # Render the warped full-canvas plate into the same portrait crop and scale.
            composed = composite_stage(warped, stage, placement)
            rgb = np.asarray(composed, dtype=np.uint8)
            process.stdin.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).tobytes())
            diagnostics.append({"frame": frame_index, "time_seconds": round(time_seconds, 4), **frame_report})
            if frame_index % 2 == 0:
                gif_frames.append(composed.copy())
            if frame_index in {0, frame_count // 4, frame_count // 2,
                               (3 * frame_count) // 4, frame_count - 1}:
                contact_frames.append(composed.copy())
    except BrokenPipeError as exc:
        _, stderr = process.communicate()
        raise RuntimeError(f"FFmpeg stopped while receiving frames: {stderr.decode(errors='replace')}") from exc
    finally:
        if process.stdin:
            process.stdin.close()

    stderr = process.stderr.read() if process.stderr else b""
    return_code = process.wait()
    if return_code != 0:
        raise RuntimeError(f"FFmpeg encoding failed: {stderr.decode(errors='replace')}")

    if not gif_frames:
        raise RuntimeError("No GIF frames were rendered.")
    gif_frames[0].save(
        gif_path, save_all=True, append_images=gif_frames[1:],
        duration=80, loop=0, optimize=True, disposal=2
    )
    _make_contact_sheet(contact_frames, sheet_path)

    # Motion diagnostics compare selected output frames. This verifies that the
    # animation visibly changes, but human review is still required for quality.
    sample_indices = [0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1]
    report = {
        "status": "RENDERED_REVIEW_PREVIEW",
        "production_approved": False,
        "publishing_enabled": False,
        "source": str(source_path),
        "source_dimensions": {"width": rgba.shape[1], "height": rgba.shape[0]},
        "output": {
            "mp4": video_path.name,
            "gif": gif_path.name,
            "contact_sheet": sheet_path.name,
            "width": OUTPUT_SIZE[0],
            "height": OUTPUT_SIZE[1],
            "fps": fps,
            "duration_seconds": duration,
            "frame_count": frame_count
        },
        "method": {
            "type": "continuous_coarse_mesh_inverse_warp",
            "mesh_spacing_px": MESH_SPACING,
            "separate_body_cutouts_used": False,
            "interpolation": "OpenCV cubic remap",
            "joint_influences": [
                "pelvis-led full-body weight shift",
                "torso lean and breathing follow-through",
                "head/neck phrase tilt",
                "bow-arm shoulder/elbow/wrist continuous influence",
                "violin-support shoulder/wrist stabilization",
                "bow-hand rotational follow-through"
            ]
        },
        "sprite_placement": sprite_report,
        "motion_summary": {
            "max_mesh_displacement_px": max(item["max_mesh_displacement_px"] for item in diagnostics),
            "min_mesh_displacement_px": min(item["max_mesh_displacement_px"] for item in diagnostics),
            "bow_wrist_peak_influence_px": max(abs(item["bow_wrist_horizontal_influence_px"]) for item in diagnostics),
            "bow_wrist_vertical_peak_influence_px": max(abs(item["bow_wrist_vertical_influence_px"]) for item in diagnostics),
            "bow_elbow_peak_influence_px": max(abs(item["bow_elbow_horizontal_influence_px"]) for item in diagnostics),
            "bow_grip_rotation_peak_degrees": max(abs(item["bow_grip_rotation_degrees"]) for item in diagnostics),
            "max_neighbor_mesh_vertex_delta_px": max(item["max_neighbor_mesh_vertex_delta_px"] for item in diagnostics),
            "minimum_mesh_jacobian": min(item["minimum_mesh_jacobian"] for item in diagnostics),
            "sample_frames": [diagnostics[index] for index in sample_indices]
        },
        "limitations": [
            "This is a continuous 2D mesh deformation of the supplied drawing, not a newly drawn 3D character.",
            "Large perspective changes and independent finger articulation are not attempted.",
            "Review violin strings, bow straightness, hands and jacket edges at full resolution.",
            "The original source plate and previous motion preview are not modified."
        ]
    }
    (output_dir / "continuous-mesh-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--duration", type=float, default=DURATION)
    parser.add_argument("--fps", type=int, default=FPS)
    args = parser.parse_args()
    report = render(Path(args.source).resolve(), Path(args.output_dir).resolve(),
                    duration=args.duration, fps=args.fps)
    print(json.dumps({
        "status": report["status"],
        "production_approved": report["production_approved"],
        "output": report["output"],
        "motion_summary": report["motion_summary"]
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
