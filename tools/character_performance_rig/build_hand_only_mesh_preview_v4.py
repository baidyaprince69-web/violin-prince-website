#!/usr/bin/env python3
"""V4: local bow-hand and finger articulation; every non-hand region is pixel-locked."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "source-base-review/primary_full_body_plate.png"
)
DEFAULT_OUTPUT = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "hand-only-review-v4"
)
FPS = 25
DURATION = 6.0
OUTPUT_SIZE = (720, 1280)

# Local source-image ROI around the bow hand, fingers and a small part of the wrist.
# The rest of the performer is not included in this mesh and remains pixel-identical.
HAND_ROI = (620, 218, 744, 320)
HAND_ROOT = (681.0, 266.0)
WRIST = (648.0, 281.0)

# Approximate finger-pad controls in MAIN MAIN.png source coordinates.
# Keep the displacements small; these are finger flex cues, not independent hand redraws.
FINGER_CONTROLS = (
    {"name": "thumb", "pivot": (666.0, 264.0), "radius": (18.0, 17.0), "vector": (1.0, -0.9), "phase": 0.25},
    {"name": "index", "pivot": (690.0, 250.0), "radius": (16.0, 13.0), "vector": (-0.3, 1.1), "phase": 0.0},
    {"name": "middle", "pivot": (701.0, 253.0), "radius": (15.0, 13.0), "vector": (-0.55, 1.35), "phase": -0.20},
    {"name": "ring", "pivot": (710.0, 260.0), "radius": (14.0, 13.0), "vector": (-0.65, 1.0), "phase": -0.35},
)
MESH_SPACING = 4


def _compact_weight(x: np.ndarray, y: np.ndarray, pivot: tuple[float, float],
                    radii: tuple[float, float]) -> np.ndarray:
    """Wendland C2 compact support: exactly zero outside each local influence."""
    dx = (x - pivot[0]) / max(1.0, radii[0])
    dy = (y - pivot[1]) / max(1.0, radii[1])
    radius = np.sqrt(dx * dx + dy * dy)
    inside = np.clip(1.0 - radius, 0.0, 1.0)
    return (inside ** 4) * (4.0 * radius + 1.0) * (radius < 1.0)


def _bow_protection_mask(width: int, height: int) -> np.ndarray:
    """Protect the narrow visible bow shaft where it crosses the hand ROI.

    The bow is held still for this hand/finger-only proof. This keeps the shaft
    straight while the gripping pixels flex around it.
    """
    mask = np.zeros((height, width), dtype=np.uint8)
    # Centerline segment through the bow hand, measured from the supplied playing pose.
    cv2.line(mask, (674, 281), (711, 237), color=255, thickness=5, lineType=cv2.LINE_AA)
    # Exclude a few pixels of anti-alias halo from the hand warp.
    return cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=1) > 0


def build_hand_maps(width: int, height: int, time_seconds: float,
                    duration: float = DURATION) -> tuple[np.ndarray, np.ndarray, dict]:
    if width <= HAND_ROI[2] or height <= HAND_ROI[3]:
        raise ValueError("Source image is smaller than the calibrated hand region.")
    left, top, right, bottom = HAND_ROI
    local_w, local_h = right - left, bottom - top

    # Fine local control grid. No mesh vertices are allocated over the torso or legs.
    columns = int(math.ceil((local_w - 1) / MESH_SPACING)) + 1
    rows = int(math.ceil((local_h - 1) / MESH_SPACING)) + 1
    mesh_x_values = np.linspace(left, right - 1, columns, dtype=np.float32)
    mesh_y_values = np.linspace(top, bottom - 1, rows, dtype=np.float32)
    mesh_x, mesh_y = np.meshgrid(mesh_x_values, mesh_y_values)
    dx = np.zeros_like(mesh_x, dtype=np.float32)
    dy = np.zeros_like(mesh_y, dtype=np.float32)

    phase = 2.0 * math.pi * 2.0 * (time_seconds % duration) / duration
    flex = 0.5 - 0.5 * math.cos(phase)
    release = math.sin(phase)

    # Move only the palm/wrist as one locally-supported unit. Its influence fades
    # smoothly to exactly zero before leaving the hand ROI.
    root_weight = _compact_weight(mesh_x, mesh_y, HAND_ROOT, (59.0, 49.0))
    dx += (2.6 * release * root_weight).astype(np.float32)
    dy += (1.0 * math.sin(phase + 0.65) * root_weight).astype(np.float32)

    # A subtle wrist bend around the wrist pivot, confined to the forearm/hand junction.
    wx, wy = WRIST
    angle = math.radians(1.35 * release)
    cosine, sine = math.cos(angle), math.sin(angle)
    rx, ry = mesh_x - wx, mesh_y - wy
    rotated_x = cosine * rx - sine * ry
    rotated_y = sine * rx + cosine * ry
    wrist_weight = _compact_weight(mesh_x, mesh_y, WRIST, (62.0, 40.0))
    dx += ((rotated_x - rx) * wrist_weight).astype(np.float32)
    dy += ((rotated_y - ry) * wrist_weight).astype(np.float32)

    # Individually timed finger-pad flex cues, blended into the same continuous mesh.
    finger_report = []
    for item in FINGER_CONTROLS:
        local_phase = phase + float(item["phase"])
        amount = 0.5 - 0.5 * math.cos(local_phase)
        weight = _compact_weight(mesh_x, mesh_y, item["pivot"], item["radius"])
        fx, fy = item["vector"]
        dx += (float(fx) * amount * weight).astype(np.float32)
        dy += (float(fy) * amount * weight).astype(np.float32)
        finger_report.append({
            "name": item["name"],
            "pivot": list(item["pivot"]),
            "peak_translation_px": round(math.hypot(float(fx), float(fy)), 3),
        })

    dense_dx = cv2.resize(dx, (local_w, local_h), interpolation=cv2.INTER_CUBIC)
    dense_dy = cv2.resize(dy, (local_w, local_h), interpolation=cv2.INTER_CUBIC)
    grid_x, grid_y = np.meshgrid(
        np.arange(left, right, dtype=np.float32),
        np.arange(top, bottom, dtype=np.float32)
    )
    map_x = grid_x - dense_dx
    map_y = grid_y - dense_dy

    # Smoothness and foldover diagnostics apply only to the local hand mesh.
    grad_x_y, grad_x_x = np.gradient(dense_dx)
    grad_y_y, grad_y_x = np.gradient(dense_dy)
    jacobian = (1.0 + grad_x_x) * (1.0 + grad_y_y) - grad_x_y * grad_y_x
    h_steps = np.sqrt(np.diff(dx, axis=1) ** 2 + np.diff(dy, axis=1) ** 2)
    v_steps = np.sqrt(np.diff(dx, axis=0) ** 2 + np.diff(dy, axis=0) ** 2)

    diagnostics = {
        "roi_xyxy": list(HAND_ROI),
        "mesh_rows": rows,
        "mesh_columns": columns,
        "mesh_vertices": rows * columns,
        "mesh_spacing_px": MESH_SPACING,
        "phase_radians": round(phase, 6),
        "hand_root_peak_translation_px": 2.6,
        "wrist_peak_rotation_degrees": 1.35,
        "finger_controls": finger_report,
        "max_local_displacement_px": round(float(np.max(np.sqrt(dx * dx + dy * dy))), 3),
        "max_neighbor_vertex_delta_px": round(float(max(np.max(h_steps), np.max(v_steps))), 3),
        "minimum_jacobian": round(float(np.min(jacobian)), 6),
    }
    return np.ascontiguousarray(map_x), np.ascontiguousarray(map_y), diagnostics


def deform_hand_only(source_rgba: np.ndarray, time_seconds: float,
                     duration: float = DURATION) -> tuple[np.ndarray, dict]:
    if source_rgba.ndim != 3 or source_rgba.shape[2] != 4:
        raise ValueError("Source must be RGBA.")
    height, width = source_rgba.shape[:2]
    left, top, right, bottom = HAND_ROI
    map_x, map_y, report = build_hand_maps(width, height, time_seconds, duration)

    result = source_rgba.copy()
    roi = source_rgba[top:bottom, left:right]
    warped = cv2.remap(
        roi, map_x - left, map_y - top,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE
    )

    # Keep bow pixels fixed and straight. Only the hand around the shaft flexes.
    protection = _bow_protection_mask(width, height)[top:bottom, left:right]
    warped[protection] = roi[protection]
    result[top:bottom, left:right] = warped

    # Hard guarantee: pixels outside the hand ROI must remain unchanged.
    outside_changed = np.zeros((height, width), dtype=bool)
    outside_changed[top:bottom, left:right] = False
    diff = np.any(result != source_rgba, axis=2)
    outside_changed = diff.copy()
    outside_changed[top:bottom, left:right] = False
    report["changed_pixels_inside_hand_roi"] = int(np.count_nonzero(diff[top:bottom, left:right]))
    report["changed_pixels_outside_hand_roi"] = int(np.count_nonzero(outside_changed))
    report["outside_roi_pixel_identity"] = bool(not np.any(outside_changed))
    report["bow_shaft_protected"] = True
    return result, report


def _font(size: int):
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def make_background(size: tuple[int, int]) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = (xx - width / 2) / (width * 0.7)
    ny = (yy - height / 2) / (height * 0.7)
    glow = np.exp(-2.1 * (nx * nx + ny * ny))
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = np.clip(12 + 7 * glow, 0, 255)
    arr[:, :, 1] = np.clip(15 + 7 * glow, 0, 255)
    arr[:, :, 2] = np.clip(22 + 10 * glow, 0, 255)
    return Image.fromarray(arr, "RGB")


def prepare_portrait(source: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    bbox = source.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("Character plate is transparent.")
    left, top, right, bottom = bbox
    margin_x = max(16, int((right - left) * 0.06))
    margin_y = max(16, int((bottom - top) * 0.025))
    crop = (
        max(0, left - margin_x), max(0, top - margin_y),
        min(source.width, right + margin_x), min(source.height, bottom + margin_y)
    )
    sprite = source.crop(crop)
    scale = min(OUTPUT_SIZE[0] * 0.88 / sprite.width, OUTPUT_SIZE[1] * 0.86 / sprite.height)
    size = (round(sprite.width * scale), round(sprite.height * scale))
    return sprite.resize(size, Image.Resampling.LANCZOS), crop


def composite(source_rgba: np.ndarray, background: Image.Image,
              sprite_size: tuple[int, int], crop: tuple[int, int, int, int]) -> Image.Image:
    src = Image.fromarray(source_rgba, "RGBA")
    sprite = src.crop(crop).resize(sprite_size, Image.Resampling.LANCZOS)
    x = (OUTPUT_SIZE[0] - sprite.width) // 2
    y = (OUTPUT_SIZE[1] - sprite.height) // 2
    canvas = background.copy().convert("RGBA")
    shadow_alpha = sprite.getchannel("A").filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.3))
    shadow = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    shadow.putalpha(shadow_alpha)
    canvas.alpha_composite(shadow, (x + 2, y + 8))
    canvas.alpha_composite(sprite, (x, y))
    return canvas.convert("RGB")


def render(source_path: Path, output_dir: Path, duration: float = DURATION, fps: int = FPS) -> dict:
    source = Image.open(source_path).convert("RGBA")
    rgba = np.asarray(source, dtype=np.uint8)
    if duration <= 0 or fps < 12:
        raise ValueError("Invalid duration or frame rate.")
    sprite, crop = prepare_portrait(source)
    background = make_background(OUTPUT_SIZE)
    output_dir.mkdir(parents=True, exist_ok=True)

    mp4 = output_dir / "hand-only-violin-performance-v4.mp4"
    gif = output_dir / "hand-only-violin-performance-v4.gif"
    contact = output_dir / "hand-only-contact-sheet-v4.png"
    zoom_contact = output_dir / "bow-hand-zoom-contact-v4.png"

    command = [
        "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}", "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", str(mp4)
    ]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frame_count = round(duration * fps)
    gif_frames: list[Image.Image] = []
    selected: list[Image.Image] = []
    reports: list[dict] = []
    zoom_panels: list[Image.Image] = []

    left, top, right, bottom = HAND_ROI
    try:
        for index in range(frame_count):
            t = index / fps
            warped, metrics = deform_hand_only(rgba, t, duration)
            frame = composite(warped, background, sprite.size, crop)
            proc.stdin.write(cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2BGR).tobytes())
            reports.append({"frame": index, "time_seconds": round(t, 4), **metrics})
            if index % 2 == 0:
                gif_frames.append(frame.copy())
            if index in {0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1}:
                selected.append(frame.copy())
                detail = Image.fromarray(warped, "RGBA").crop((left, top, right, bottom)).convert("RGB")
                detail = detail.resize((detail.width * 3, detail.height * 3), Image.Resampling.LANCZOS)
                zoom_panels.append(detail)
    except BrokenPipeError as exc:
        _, stderr = proc.communicate()
        raise RuntimeError(stderr.decode(errors="replace")) from exc
    finally:
        if proc.stdin:
            proc.stdin.close()
    stderr = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(stderr.decode(errors="replace"))

    gif_frames[0].save(gif, save_all=True, append_images=gif_frames[1:], duration=80, loop=0, optimize=True)

    # Full-frame contact sheet.
    thumb_w, thumb_h, gap, header = 216, 384, 18, 42
    board = Image.new("RGB", (thumb_w * len(selected) + gap * (len(selected) + 1), thumb_h + header + 20), (17, 21, 28))
    draw = ImageDraw.Draw(board)
    for i, frame in enumerate(selected):
        thumb = frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        x = gap + i * (thumb_w + gap)
        board.paste(thumb, (x, header))
        draw.text((x, 14), f"FRAME {i}", font=_font(13), fill=(238, 220, 185))
    board.save(contact, "PNG", optimize=True)

    # Hand crop contact sheet makes subtle finger articulation inspectable.
    zoom_w, zoom_h, z_gap, z_header = 372, 306, 16, 38
    zoom_board = Image.new("RGB", (zoom_w * len(zoom_panels) + z_gap * (len(zoom_panels) + 1),
                                   zoom_h + z_header + 18), (17, 21, 28))
    zd = ImageDraw.Draw(zoom_board)
    for i, panel in enumerate(zoom_panels):
        panel = panel.resize((zoom_w, zoom_h), Image.Resampling.LANCZOS)
        x = z_gap + i * (zoom_w + z_gap)
        zoom_board.paste(panel, (x, z_header))
        zd.text((x, 11), f"HAND FRAME {i}", font=_font(13), fill=(238, 220, 185))
    zoom_board.save(zoom_contact, "PNG", optimize=True)

    sample = [reports[i] for i in (0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1)]
    report = {
        "status": "HAND_ONLY_REVIEW_PREVIEW",
        "production_approved": False,
        "publishing_enabled": False,
        "output": {
            "mp4": mp4.name, "gif": gif.name, "contact_sheet": contact.name,
            "hand_zoom_contact": zoom_contact.name,
            "width": OUTPUT_SIZE[0], "height": OUTPUT_SIZE[1],
            "fps": fps, "duration_seconds": duration, "frame_count": frame_count
        },
        "motion_scope": {
            "moving_region": "bow hand, fingers and a small wrist transition only",
            "roi_source_xyxy": list(HAND_ROI),
            "whole_body_movement": False,
            "head_torso_pelvis_legs_moved": False,
            "violin_support_hand_moved": False,
            "bow_shaft_moved": False,
            "bow_shaft_protected": True,
            "method": "compact-support local hand mesh with Wendland C2 influences",
            "mesh_spacing_px": MESH_SPACING
        },
        "motion_summary": {
            "max_local_displacement_px": max(item["max_local_displacement_px"] for item in reports),
            "max_neighbor_vertex_delta_px": max(item["max_neighbor_vertex_delta_px"] for item in reports),
            "minimum_jacobian": min(item["minimum_jacobian"] for item in reports),
            "max_changed_pixels_outside_hand_roi": max(item["changed_pixels_outside_hand_roi"] for item in reports),
            "all_frames_outside_roi_pixel_identical": all(item["outside_roi_pixel_identity"] for item in reports),
            "sample_frames": sample
        },
        "finger_controls": list(FINGER_CONTROLS),
        "limitations": [
            "Finger pivots are initial source-coordinate estimates and need visual review.",
            "This is a 2D local deformation, not a fully separated anatomical hand rig.",
            "The bow is intentionally held still in this first hand-only test to isolate hand/finger quality.",
            "Do not connect this proof to production before human approval."
        ]
    }
    (output_dir / "hand-only-report-v4.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--duration", type=float, default=DURATION)
    parser.add_argument("--fps", type=int, default=FPS)
    args = parser.parse_args()
    report = render(Path(args.source), Path(args.output_dir), args.duration, args.fps)
    print(json.dumps({
        "status": report["status"],
        "motion_scope": report["motion_scope"],
        "motion_summary": report["motion_summary"],
        "production_approved": False
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
