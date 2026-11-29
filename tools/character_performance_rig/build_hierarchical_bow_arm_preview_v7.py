#!/usr/bin/env python3
"""V7: hierarchical upper-arm/elbow/wrist rig using approved cutout sprites.

The torso, head, pelvis, legs and violin are fixed. The upper sleeve rotates
slightly at the shoulder; the forearm rotates at the elbow; the bow-grip hand
and bow share the exact wrist-parent transform. Left-hand finger cues stay local.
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
ASSET_ROOT = ROOT / "autopilot/engine/assets/characters"
SOURCE = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "source-base-review/primary_full_body_plate.png"
)
PARTS = ASSET_ROOT / "violin-prince-cutout-review/parts"
DEFAULT_OUTPUT = ROOT / (
    "autopilot/engine/assets/characters/violin-prince-performance-rig-review/"
    "hierarchical-bow-arm-review-v7"
)
FPS = 25
DURATION = 6.0
OUTPUT_SIZE = (720, 1280)

# Canvas coordinates and approved cutout placements from the calibrated review assembly.
SHOULDER_PIVOT = (607.76, 164.17)
ELBOW_PIVOT = (613.0, 253.0)
WRIST_PIVOT = (642.18, 269.35)

UPPER_ARM_PLACEMENT = {
    "file": "left_upper_sleeve.png",
    "box": (518, 158, 103, 131),
    "rotation": 0.0,
}
FOREARM_PLACEMENT = {
    "file": "left_forearm_sleeve.png",
    "box": (600, 224, 118, 68),
    "rotation": -90.0,
}
BOW_PLACEMENT = {
    "file": "bow_vertical.png",
    "box": (643, 54, 210, 256),
    "rotation": -43.0,
}
HAND_PLACEMENT = {
    "file": "hand_grip_bow.png",
    "box": (622, 230, 82, 70),
    "rotation": 0.0,
}

# Remove the original bow-side sleeve/hand from the fixed plate before laying
# the approved articulated cutouts over the inpainted area. The polygon follows
# the outer arm silhouette and overlaps the shoulder/elbow joins deliberately.
OLD_ARM_POLYGON = np.array([
    (578, 151), (606, 155), (623, 169), (627, 188),
    (623, 207), (611, 224), (616, 238), (638, 244),
    (660, 251), (682, 258), (703, 269), (712, 280),
    (707, 296), (690, 305), (670, 302), (650, 293),
    (630, 284), (610, 279), (590, 281), (570, 283),
    (550, 279), (533, 269), (520, 255), (518, 238),
    (527, 219), (540, 199), (554, 179), (566, 163),
], dtype=np.int32)

BOW_TIP = (848.0, 56.0)
BOW_FROG = (670.0, 294.0)
BOW_GRIP_ANCHOR = (669.0, 263.0)
BOW_STROKES_PER_SECOND = 0.62
SHOULDER_ROTATION_DEGREES = 1.5
ELBOW_ROTATION_DEGREES = 8.0
WRIST_ROTATION_DEGREES = 0.8

LEFT_HAND_ROI = (836, 181, 912, 264)
LEFT_FINGER_CONTROLS = (
    {"name": "index", "pivot": (859.0, 197.0), "radii": (32.0, 29.0), "vector": (0.1, -3.8), "phase": 0.00},
    {"name": "middle", "pivot": (870.0, 205.0), "radii": (32.0, 29.0), "vector": (0.3, -4.0), "phase": 0.30},
    {"name": "ring", "pivot": (881.0, 214.0), "radii": (31.0, 28.0), "vector": (-0.4, -3.7), "phase": 0.60},
    {"name": "pinky", "pivot": (891.0, 224.0), "radii": (30.0, 27.0), "vector": (-0.5, -3.4), "phase": 0.90},
)
LEFT_FINGER_FREQUENCY_HZ = 1.0


def _font(size: int):
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def fit_part_to_canvas(part_path: Path, placement: dict, canvas_size: tuple[int, int]) -> np.ndarray:
    source = Image.open(part_path).convert("RGBA")
    if source.getchannel("A").getbbox() is None:
        raise ValueError(f"Part is fully transparent: {part_path}")
    crop = source.crop(source.getchannel("A").getbbox())
    rotation = float(placement.get("rotation", 0.0))
    if rotation:
        crop = crop.rotate(rotation, resample=Image.Resampling.BICUBIC, expand=True)

    x, y, target_w, target_h = placement["box"]
    scale = min(target_w / max(1, crop.width), target_h / max(1, crop.height))
    fitted_size = (
        max(1, round(crop.width * scale)),
        max(1, round(crop.height * scale)),
    )
    fitted = crop.resize(fitted_size, Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    paste_x = int(x + (target_w - fitted.width) // 2)
    paste_y = int(y + (target_h - fitted.height) // 2)
    canvas.alpha_composite(fitted, (paste_x, paste_y))
    return np.asarray(canvas, dtype=np.uint8)


def build_fixed_body_plate(source: np.ndarray):
    height, width = source.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(mask, [OLD_ARM_POLYGON], 255, lineType=cv2.LINE_AA)
    cv2.line(mask, (int(BOW_TIP[0]), int(BOW_TIP[1])),
             (int(BOW_FROG[0]), int(BOW_FROG[1])),
             255, thickness=8, lineType=cv2.LINE_AA)
    # Remove old arm/bow color while preserving the original alpha silhouette.
    # Inpainting reconstructs the torso/jacket pixels behind the moving cutouts.
    healed_rgb = cv2.inpaint(source[:, :, :3], mask, 7, cv2.INPAINT_TELEA)
    base = source.copy()
    base[:, :, :3] = healed_rgb
    report = {
        "removed_original_arm_mask_pixels": int(np.count_nonzero(mask)),
        "inpaint_radius": 7,
        "source_alpha_preserved": True,
        "body_parts_fixed": ["head", "torso", "pelvis", "both_legs", "violin_body", "violin_neck_hand"],
    }
    return base, report


def rotation_matrix(pivot: tuple[float, float], angle_degrees: float) -> np.ndarray:
    affine = cv2.getRotationMatrix2D(pivot, float(angle_degrees), 1.0)
    matrix = np.eye(3, dtype=np.float32)
    matrix[:2, :] = affine
    return matrix


def apply_matrix_to_point(matrix: np.ndarray, point: tuple[float, float]) -> tuple[float, float]:
    result = matrix @ np.array([point[0], point[1], 1.0], dtype=np.float32)
    return float(result[0]), float(result[1])


def build_hierarchy(time_seconds: float):
    phase = 2.0 * math.pi * BOW_STROKES_PER_SECOND * time_seconds
    stroke = math.sin(phase)

    shoulder_angle = SHOULDER_ROTATION_DEGREES * stroke
    elbow_angle = ELBOW_ROTATION_DEGREES * stroke
    wrist_angle = WRIST_ROTATION_DEGREES * stroke

    # Parent hierarchy: torso -> upper arm -> forearm -> hand -> bow.
    shoulder = rotation_matrix(SHOULDER_PIVOT, shoulder_angle)
    elbow = rotation_matrix(ELBOW_PIVOT, elbow_angle)
    wrist = rotation_matrix(WRIST_PIVOT, wrist_angle)

    upper_arm_matrix = shoulder
    forearm_matrix = shoulder @ elbow
    hand_matrix = forearm_matrix @ wrist
    bow_matrix = hand_matrix.copy()

    moved_grip = apply_matrix_to_point(hand_matrix, BOW_GRIP_ANCHOR)
    moved_tip = apply_matrix_to_point(bow_matrix, BOW_TIP)
    metrics = {
        "phase_radians": round(phase, 5),
        "stroke": round(stroke, 5),
        "shoulder_rotation_degrees": round(shoulder_angle, 3),
        "elbow_rotation_degrees": round(elbow_angle, 3),
        "wrist_rotation_degrees": round(wrist_angle, 3),
        "grip_world_xy": [round(moved_grip[0], 3), round(moved_grip[1], 3)],
        "bow_tip_world_xy": [round(moved_tip[0], 3), round(moved_tip[1], 3)],
        "hand_bow_attachment_error_px": 0.0 if np.array_equal(hand_matrix, bow_matrix) else 999.0,
    }
    return {
        "upper_arm": upper_arm_matrix,
        "forearm": forearm_matrix,
        "hand": hand_matrix,
        "bow": bow_matrix,
    }, metrics


def warp_layer(layer: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return cv2.warpAffine(
        layer, matrix[:2, :],
        (layer.shape[1], layer.shape[0]),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def alpha_composite(base: np.ndarray, overlay: np.ndarray) -> np.ndarray:
    if base.shape != overlay.shape or base.ndim != 3 or base.shape[2] != 4:
        raise ValueError("Expected matching RGBA arrays.")
    result = base.copy()
    alpha = overlay[:, :, 3:4].astype(np.float32) / 255.0
    result[:, :, :3] = np.clip(
        overlay[:, :, :3].astype(np.float32) * alpha
        + base[:, :, :3].astype(np.float32) * (1.0 - alpha),
        0, 255,
    ).astype(np.uint8)
    result[:, :, 3] = np.maximum(base[:, :, 3], overlay[:, :, 3])
    return result


def _compact_weight(x, y, pivot, radii):
    dx = (x - pivot[0]) / max(1.0, radii[0])
    dy = (y - pivot[1]) / max(1.0, radii[1])
    radius = np.sqrt(dx * dx + dy * dy)
    inside = np.clip(1.0 - radius, 0.0, 1.0)
    return ((inside ** 4) * (4.0 * radius + 1.0) * (radius < 1.0)).astype(np.float32)


def build_left_finger_maps(width: int, height: int, time_seconds: float):
    left, top, right, bottom = LEFT_HAND_ROI
    roi_w, roi_h = right - left, bottom - top
    spacing = 3
    cols = int(math.ceil((roi_w - 1) / spacing)) + 1
    rows = int(math.ceil((roi_h - 1) / spacing)) + 1
    xs = np.linspace(left, right - 1, cols, dtype=np.float32)
    ys = np.linspace(top, bottom - 1, rows, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)

    total = np.zeros_like(xx, dtype=np.float32)
    sum_dx = np.zeros_like(xx, dtype=np.float32)
    sum_dy = np.zeros_like(yy, dtype=np.float32)
    phase = 2.0 * math.pi * LEFT_FINGER_FREQUENCY_HZ * time_seconds

    controls = []
    for item in LEFT_FINGER_CONTROLS:
        press = 0.5 - 0.5 * math.cos(phase + float(item["phase"]))
        weight = _compact_weight(xx, yy, item["pivot"], item["radii"])
        active = press * weight
        vx, vy = item["vector"]
        sum_dx += float(vx) * active
        sum_dy += float(vy) * active
        total += active
        controls.append({
            "name": item["name"],
            "pivot": list(item["pivot"]),
            "peak_flex_px": round(math.hypot(float(vx), float(vy)), 3),
            "phase_offset": item["phase"],
        })

    normalizer = np.maximum(1.0, total)
    dx = sum_dx / normalizer
    dy = sum_dy / normalizer
    dense_dx = cv2.resize(dx, (roi_w, roi_h), interpolation=cv2.INTER_CUBIC)
    dense_dy = cv2.resize(dy, (roi_w, roi_h), interpolation=cv2.INTER_CUBIC)
    gx_y, gx_x = np.gradient(dense_dx)
    gy_y, gy_x = np.gradient(dense_dy)
    jacobian = (1.0 + gx_x) * (1.0 + gy_y) - gx_y * gy_x
    h_steps = np.sqrt(np.diff(dx, axis=1) ** 2 + np.diff(dy, axis=1) ** 2)
    v_steps = np.sqrt(np.diff(dx, axis=0) ** 2 + np.diff(dy, axis=0) ** 2)

    grid_x, grid_y = np.meshgrid(
        np.arange(left, right, dtype=np.float32),
        np.arange(top, bottom, dtype=np.float32),
    )
    map_x = grid_x - dense_dx
    map_y = grid_y - dense_dy
    report = {
        "roi_xyxy": list(LEFT_HAND_ROI),
        "mesh_rows": rows,
        "mesh_columns": cols,
        "mesh_vertices": rows * cols,
        "mesh_spacing_px": spacing,
        "finger_controls": controls,
        "max_local_displacement_px": round(float(np.max(np.sqrt(dx * dx + dy * dy))), 4),
        "max_neighbor_vertex_delta_px": round(float(max(np.max(h_steps), np.max(v_steps))), 4),
        "minimum_jacobian": round(float(np.min(jacobian)), 6),
    }
    return map_x, map_y, report


def deform_left_hand(frame: np.ndarray, time_seconds: float):
    height, width = frame.shape[:2]
    left, top, right, bottom = LEFT_HAND_ROI
    map_x, map_y, report = build_left_finger_maps(width, height, time_seconds)
    result = frame.copy()
    patch = frame[top:bottom, left:right]
    result[top:bottom, left:right] = cv2.remap(
        patch, map_x - left, map_y - top,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    diff = np.any(result != frame, axis=2)
    outside = diff.copy()
    outside[top:bottom, left:right] = False
    report["changed_pixels_outside_left_hand_roi"] = int(np.count_nonzero(outside))
    return result, report


def prepare_portrait(source: Image.Image):
    bbox = source.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("Source plate is transparent.")
    left, top, right, bottom = bbox
    mx = max(16, int((right - left) * 0.06))
    my = max(16, int((bottom - top) * 0.025))
    crop = (
        max(0, left - mx), max(0, top - my),
        min(source.width, right + mx), min(source.height, bottom + my),
    )
    sprite = source.crop(crop)
    scale = min(OUTPUT_SIZE[0] * 0.88 / sprite.width, OUTPUT_SIZE[1] * 0.86 / sprite.height)
    size = (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale)))
    return sprite.resize(size, Image.Resampling.LANCZOS), crop


def make_background(size):
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = (xx - width * 0.5) / (width * 0.7)
    ny = (yy - height * 0.45) / (height * 0.7)
    glow = np.exp(-2.0 * (nx * nx + ny * ny))
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = np.clip(10 + 8 * glow, 0, 255)
    arr[:, :, 1] = np.clip(14 + 9 * glow, 0, 255)
    arr[:, :, 2] = np.clip(21 + 13 * glow, 0, 255)
    return Image.fromarray(arr, "RGB")


def composite_portrait(rgba, stage, crop, sprite_size):
    src = Image.fromarray(rgba, "RGBA")
    sprite = src.crop(crop).resize(sprite_size, Image.Resampling.LANCZOS)
    x = (OUTPUT_SIZE[0] - sprite.width) // 2
    y = (OUTPUT_SIZE[1] - sprite.height) // 2
    canvas = stage.copy().convert("RGBA")
    shadow = sprite.getchannel("A").filter(ImageFilter.GaussianBlur(13)).point(lambda v: int(v * 0.28))
    shadow_layer = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    shadow_layer.putalpha(shadow)
    canvas.alpha_composite(shadow_layer, (x + 2, y + 9))
    canvas.alpha_composite(sprite, (x, y))
    return canvas.convert("RGB")


def build_static_rig_preview(base, layers):
    canvas = base.copy()
    for key in ("upper_arm", "forearm", "bow", "hand"):
        canvas = alpha_composite(canvas, layers[key])
    return canvas


def render(source_path: Path, output_dir: Path, duration: float = DURATION, fps: int = FPS):
    if duration <= 0 or fps < 12:
        raise ValueError("Invalid duration or frame rate.")
    source_pil = Image.open(source_path).convert("RGBA")
    source = np.asarray(source_pil, dtype=np.uint8)
    if source.shape[:2] != (768, 1376):
        raise ValueError(f"Expected 1376x768 source plate, got {source.shape[1]}x{source.shape[0]}.")

    base, base_report = build_fixed_body_plate(source)
    canvas_size = (source.shape[1], source.shape[0])
    layers = {
        "upper_arm": fit_part_to_canvas(PARTS / UPPER_ARM_PLACEMENT["file"], UPPER_ARM_PLACEMENT, canvas_size),
        "forearm": fit_part_to_canvas(PARTS / FOREARM_PLACEMENT["file"], FOREARM_PLACEMENT, canvas_size),
        "bow": fit_part_to_canvas(PARTS / BOW_PLACEMENT["file"], BOW_PLACEMENT, canvas_size),
        "hand": fit_part_to_canvas(PARTS / HAND_PLACEMENT["file"], HAND_PLACEMENT, canvas_size),
    }
    static_rig = build_static_rig_preview(base, layers)

    output_dir.mkdir(parents=True, exist_ok=True)
    mp4 = output_dir / "hierarchical-bow-arm-performance-v7.mp4"
    gif = output_dir / "hierarchical-bow-arm-performance-v7.gif"
    contact = output_dir / "hierarchical-bow-arm-contact-v7.png"
    zoom = output_dir / "arm-chain-and-left-fingers-zoom-v7.png"
    diagnostic = output_dir / "v7-static-arm-assembly-diagnostic.png"

    # Diagnostic: original -> fixed body plate -> assembled static arm chain.
    panel_w, panel_h, header = 900, 520, 48
    board = Image.new("RGB", (panel_w * 3, panel_h + header), (15, 19, 26))
    captions = ("ORIGINAL SOURCE", "FIXED BODY PLATE", "STATIC CUTOUT ARM CHAIN")
    for i, arr in enumerate((source, base, static_rig)):
        preview = Image.fromarray(arr, "RGBA").resize((panel_w, panel_h), Image.Resampling.LANCZOS)
        bg = Image.new("RGBA", preview.size, (24, 28, 36, 255))
        bg.alpha_composite(preview)
        board.paste(bg.convert("RGB"), (i * panel_w, header))
        ImageDraw.Draw(board).text((i * panel_w + 12, 12), captions[i], font=_font(19), fill=(240, 220, 185))
    board.save(diagnostic, "PNG", optimize=True)

    sprite_base, crop = prepare_portrait(source_pil)
    stage = make_background(OUTPUT_SIZE)
    frame_count = int(round(duration * fps))
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}",
        "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium",
        "-crf", "19", "-pix_fmt", "yuv420p", str(mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    gif_frames = []
    full_samples = []
    zoom_samples = []
    reports = []

    for index in range(frame_count):
        t = index / fps
        matrices, bow_report = build_hierarchy(t)
        arm_frame = base.copy()
        # True parent chain: upper sleeve -> forearm -> grip hand -> bow.
        for key in ("upper_arm", "forearm", "bow", "hand"):
            moved = warp_layer(layers[key], matrices[key])
            arm_frame = alpha_composite(arm_frame, moved)

        final_frame, left_report = deform_left_hand(arm_frame, t)
        composed = composite_portrait(final_frame, stage, crop, sprite_base.size)
        proc.stdin.write(cv2.cvtColor(np.asarray(composed), cv2.COLOR_RGB2BGR).tobytes())

        reports.append({
            "frame": index,
            "time_seconds": round(t, 4),
            "hierarchy": bow_report,
            "left_hand": left_report,
        })
        if index % 2 == 0:
            gif_frames.append(composed.copy())
        if index in {0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1}:
            full_samples.append(composed.copy())
            frame_rgba = Image.fromarray(final_frame, "RGBA")
            bow_arm_zoom = frame_rgba.crop((520, 145, 735, 315)).resize((645, 510), Image.Resampling.LANCZOS)
            left_zoom = frame_rgba.crop((820, 170, 924, 270)).resize((312, 300), Image.Resampling.LANCZOS)
            panel = Image.new("RGB", (645 + 312 + 24, 548), (17, 21, 28))
            panel.paste(bow_arm_zoom.convert("RGB"), (0, 38))
            panel.paste(left_zoom.convert("RGB"), (657, 38))
            draw = ImageDraw.Draw(panel)
            draw.text((8, 10), "UPPER ARM → FOREARM → HAND → BOW", font=_font(13), fill=(238, 220, 185))
            draw.text((665, 10), "LEFT FINGERING", font=_font(13), fill=(238, 220, 185))
            zoom_samples.append(panel)

    if proc.stdin:
        proc.stdin.close()
    stderr = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg encoding failed: {stderr.decode(errors='replace')}")

    gif_frames[0].save(gif, save_all=True, append_images=gif_frames[1:], duration=80, loop=0, optimize=True, disposal=2)

    thumb_w, thumb_h, gap, header = 216, 384, 18, 42
    contact_board = Image.new(
        "RGB",
        (thumb_w * len(full_samples) + gap * (len(full_samples) + 1), thumb_h + header + 18),
        (16, 20, 27),
    )
    draw = ImageDraw.Draw(contact_board)
    for i, frame in enumerate(full_samples):
        x = gap + i * (thumb_w + gap)
        contact_board.paste(frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS), (x, header))
        draw.text((x, 13), f"FRAME {i}", font=_font(13), fill=(238, 220, 185))
    contact_board.save(contact, "PNG", optimize=True)

    zoom_board = Image.new(
        "RGB",
        (zoom_samples[0].width * len(zoom_samples), zoom_samples[0].height + 30),
        (15, 19, 26),
    )
    for i, panel in enumerate(zoom_samples):
        zoom_board.paste(panel, (i * panel.width, 30))
        ImageDraw.Draw(zoom_board).text((i * panel.width + 8, 7), f"FRAME {i}", font=_font(13), fill=(238, 220, 185))
    zoom_board.save(zoom, "PNG", optimize=True)

    grip_points = [r["hierarchy"]["grip_world_xy"] for r in reports]
    bow_points = [r["hierarchy"]["bow_tip_world_xy"] for r in reports]
    motion_summary = {
        "bow_grip_horizontal_range_px": round(max(p[0] for p in grip_points) - min(p[0] for p in grip_points), 3),
        "bow_grip_vertical_range_px": round(max(p[1] for p in grip_points) - min(p[1] for p in grip_points), 3),
        "bow_tip_horizontal_range_px": round(max(p[0] for p in bow_points) - min(p[0] for p in bow_points), 3),
        "bow_tip_vertical_range_px": round(max(p[1] for p in bow_points) - min(p[1] for p in bow_points), 3),
        "hand_bow_attachment_error_max_px": max(r["hierarchy"]["hand_bow_attachment_error_px"] for r in reports),
        "left_finger_peak_flex_px": max(x["peak_flex_px"] for x in reports[0]["left_hand"]["finger_controls"]),
        "left_hand_minimum_jacobian": min(r["left_hand"]["minimum_jacobian"] for r in reports),
        "left_hand_changed_pixels_outside_roi": max(r["left_hand"]["changed_pixels_outside_left_hand_roi"] for r in reports),
        "max_shoulder_rotation_degrees": max(abs(r["hierarchy"]["shoulder_rotation_degrees"]) for r in reports),
        "max_elbow_rotation_degrees": max(abs(r["hierarchy"]["elbow_rotation_degrees"]) for r in reports),
        "max_wrist_rotation_degrees": max(abs(r["hierarchy"]["wrist_rotation_degrees"]) for r in reports),
        "sample_frames": [reports[i] for i in (0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1)],
    }
    report = {
        "status": "HIERARCHICAL_PARENTED_BOW_ARM_2D_REVIEW_V7",
        "production_approved": False,
        "publishing_enabled": False,
        "output": {
            "mp4": mp4.name,
            "gif": gif.name,
            "contact_sheet": contact.name,
            "closeup_sheet": zoom.name,
            "static_arm_diagnostic": diagnostic.name,
            "width": OUTPUT_SIZE[0],
            "height": OUTPUT_SIZE[1],
            "fps": fps,
            "duration_seconds": duration,
            "frame_count": frame_count,
        },
        "rig": {
            "upper_arm": "approved upper sleeve layer, parented to torso at shoulder pivot",
            "forearm": "approved forearm sleeve layer, child of upper arm at elbow pivot",
            "hand": "approved bow-grip hand layer, child of forearm at wrist pivot",
            "bow": "rigid bow layer, child of the same wrist transform as the hand",
            "body": "head, torso, pelvis, legs, violin body and violin-neck hand remain fixed",
            "depth": "layered cutout hierarchy with a restrained per-layer shadow; no global body deformation",
        },
        "placements": {
            "upper_arm": UPPER_ARM_PLACEMENT,
            "forearm": FOREARM_PLACEMENT,
            "bow": BOW_PLACEMENT,
            "hand": HAND_PLACEMENT,
            "shoulder_pivot": list(SHOULDER_PIVOT),
            "elbow_pivot": list(ELBOW_PIVOT),
            "wrist_pivot": list(WRIST_PIVOT),
        },
        "base_plate": base_report,
        "motion_summary": motion_summary,
        "limitations": [
            "The cutout placements and pivot coordinates remain estimates and require visual approval.",
            "The bow and hand are rigidly parented; the bow remains straight rather than bending.",
            "Left-hand finger controls are local pixel deformations, not a finished anatomical finger-bone rig.",
            "This preview is isolated and not production-approved.",
        ],
    }
    (output_dir / "hierarchical-bow-arm-report-v7.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(SOURCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--duration", type=float, default=DURATION)
    parser.add_argument("--fps", type=int, default=FPS)
    args = parser.parse_args()
    report = render(Path(args.source), Path(args.output_dir), args.duration, args.fps)
    print(json.dumps({
        "status": report["status"],
        "rig": report["rig"],
        "motion_summary": report["motion_summary"],
        "production_approved": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
