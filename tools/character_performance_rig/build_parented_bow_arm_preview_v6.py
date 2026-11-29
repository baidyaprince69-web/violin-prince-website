#!/usr/bin/env python3
"""V6: rigid forearm-hand-bow group plus local left-finger controls.

The original full-body plate remains the visual base. Only the bow-side forearm,
hand and bow are extracted as one sprite and transformed around the elbow.
The left-hand finger area gets a small, separate local deformation. No global
body mesh is used; the bow and gripping hand share exactly the same transform.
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
    "parented-bow-arm-review-v6"
)
FPS = 25
DURATION = 6.0
OUTPUT_SIZE = (720, 1280)

# Coordinates are on the 1376x768 MAIN MAIN source canvas.
# This polygon contains the bow-side forearm and the complete gripping hand.
BOW_ARM_POLYGON = np.array([
    (596, 246), (602, 237), (615, 234), (630, 237),
    (646, 242), (660, 245), (676, 242), (692, 246),
    (704, 253), (711, 264), (710, 278), (701, 290),
    (686, 297), (670, 294), (653, 288), (637, 283),
    (621, 278), (607, 269), (599, 259)
], dtype=np.int32)

# The bow is part of this same extracted sprite, not a separately animated prop.
BOW_TIP = (848.0, 56.0)
BOW_FROG = (670.0, 294.0)
BOW_GRIP = (694.0, 262.0)
ELBOW_PIVOT = (610.0, 263.0)

# Local violin-fingering region; the neck and rest of the character stay locked.
LEFT_HAND_ROI = (836, 181, 912, 264)
LEFT_FINGER_CONTROLS = (
    {"name": "index",  "pivot": (859.0, 197.0), "radii": (32.0, 29.0), "vector": (0.1, -3.8), "phase": 0.00},
    {"name": "middle", "pivot": (870.0, 205.0), "radii": (32.0, 29.0), "vector": (0.3, -4.0), "phase": 0.30},
    {"name": "ring",   "pivot": (881.0, 214.0), "radii": (31.0, 28.0), "vector": (-0.4, -3.7), "phase": 0.60},
    {"name": "pinky",  "pivot": (891.0, 224.0), "radii": (30.0, 27.0), "vector": (-0.5, -3.4), "phase": 0.90},
)
LEFT_FINGER_FREQUENCY_HZ = 1.0
BOW_STROKES_PER_SECOND = 0.62
BOW_TRAVEL_PX = 55.0
ELBOW_ROTATION_DEGREES = 0.75
DEPTH_SCALE = 0.008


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


def _compact_weight(x: np.ndarray, y: np.ndarray,
                    pivot: tuple[float, float],
                    radii: tuple[float, float]) -> np.ndarray:
    dx = (x - pivot[0]) / max(1.0, radii[0])
    dy = (y - pivot[1]) / max(1.0, radii[1])
    radius = np.sqrt(dx * dx + dy * dy)
    inside = np.clip(1.0 - radius, 0.0, 1.0)
    return ((inside ** 4) * (4.0 * radius + 1.0) * (radius < 1.0)).astype(np.float32)


def make_group_mask(width: int, height: int) -> np.ndarray:
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(mask, [BOW_ARM_POLYGON], 255, lineType=cv2.LINE_AA)
    cv2.line(
        mask,
        tuple(map(int, BOW_TIP)),
        tuple(map(int, BOW_FROG)),
        255,
        thickness=8,
        lineType=cv2.LINE_AA,
    )
    return mask


def extract_rigid_arm_group(source_rgba: np.ndarray):
    height, width = source_rgba.shape[:2]
    group_mask = make_group_mask(width, height)
    bow_mask = np.zeros((height, width), dtype=np.uint8)
    cv2.line(
        bow_mask,
        tuple(map(int, BOW_TIP)),
        tuple(map(int, BOW_FROG)),
        255,
        thickness=8,
        lineType=cv2.LINE_AA,
    )
    # Make sure the bow is part of the moving group all the way from tip to frog.
    group_mask = cv2.max(group_mask, bow_mask)

    arm_group = source_rgba.copy()
    arm_group[:, :, 3] = (
        source_rgba[:, :, 3].astype(np.uint16) * group_mask.astype(np.uint16) // 255
    ).astype(np.uint8)

    # Remove the original group from the stationary plate. Inpaint RGB and
    # reconstruct only the local alpha support from nearby non-group character pixels.
    rgb = source_rgba[:, :, :3]
    healed_rgb = cv2.inpaint(rgb, group_mask, 7, cv2.INPAINT_TELEA)
    alpha_without_group = source_rgba[:, :, 3].copy()
    alpha_without_group[group_mask > 0] = 0
    nearby_alpha = cv2.blur(alpha_without_group.astype(np.float32), (25, 25))
    base_alpha = source_rgba[:, :, 3].copy()
    inside = group_mask > 0
    base_alpha[inside] = np.where(nearby_alpha[inside] >= 64.0, 255, 0).astype(np.uint8)

    base = source_rgba.copy()
    base[:, :, :3] = healed_rgb
    base[:, :, 3] = base_alpha

    # Compute the group bbox and a visual diagnostic for mask review.
    ys, xs = np.where(arm_group[:, :, 3] > 0)
    if len(xs) == 0:
        raise ValueError("Bow arm extraction produced an empty sprite.")
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    report = {
        "group_bbox_xyxy": bbox,
        "group_alpha_pixels": int(np.count_nonzero(arm_group[:, :, 3])),
        "arm_polygon_vertices": int(len(BOW_ARM_POLYGON)),
        "bow_line_mask_pixels": int(np.count_nonzero(bow_mask)),
        "elbow_pivot": list(ELBOW_PIVOT),
        "bow_grip": list(BOW_GRIP),
        "bow_tip": list(BOW_TIP),
        "rigid_attachment": "forearm + hand + complete bow share one affine transform",
    }
    return base, arm_group, report


def build_left_finger_maps(width: int, height: int, time_seconds: float,
                           duration: float = DURATION):
    left, top, right, bottom = LEFT_HAND_ROI
    if width < right or height < bottom:
        raise ValueError("Source image is smaller than the left-hand fingering ROI.")
    roi_w, roi_h = right - left, bottom - top

    # Local grid only; no mesh vertices exist over the face, torso or legs.
    spacing = 3
    cols = int(math.ceil((roi_w - 1) / spacing)) + 1
    rows = int(math.ceil((roi_h - 1) / spacing)) + 1
    xs = np.linspace(left, right - 1, cols, dtype=np.float32)
    ys = np.linspace(top, bottom - 1, rows, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    dx = np.zeros_like(xx, dtype=np.float32)
    dy = np.zeros_like(yy, dtype=np.float32)

    phase = 2.0 * math.pi * LEFT_FINGER_FREQUENCY_HZ * (time_seconds % duration)
    total_weight = np.zeros_like(xx, dtype=np.float32)
    sum_dx = np.zeros_like(xx, dtype=np.float32)
    sum_dy = np.zeros_like(yy, dtype=np.float32)
    finger_report = []

    for item in LEFT_FINGER_CONTROLS:
        local_phase = phase + float(item["phase"])
        press = 0.5 - 0.5 * math.cos(local_phase)
        weight = _compact_weight(xx, yy, item["pivot"], item["radii"])
        active = press * weight
        vx, vy = item["vector"]
        sum_dx += float(vx) * active
        sum_dy += float(vy) * active
        total_weight += active
        finger_report.append({
            "name": item["name"],
            "pivot": list(item["pivot"]),
            "peak_flex_px": round(math.hypot(float(vx), float(vy)), 3),
            "phase_offset": item["phase"],
        })

    # Blend overlapping finger influence fields rather than summing them.
    # Each point receives a weighted average, avoiding local foldover between fingers.
    normalizer = np.maximum(1.0, total_weight)
    dx = sum_dx / normalizer
    dy = sum_dy / normalizer

    dense_dx = cv2.resize(dx, (roi_w, roi_h), interpolation=cv2.INTER_CUBIC)
    dense_dy = cv2.resize(dy, (roi_w, roi_h), interpolation=cv2.INTER_CUBIC)
    grid_x, grid_y = np.meshgrid(
        np.arange(left, right, dtype=np.float32),
        np.arange(top, bottom, dtype=np.float32),
    )
    map_x = grid_x - dense_dx
    map_y = grid_y - dense_dy

    grad_x_y, grad_x_x = np.gradient(dense_dx)
    grad_y_y, grad_y_x = np.gradient(dense_dy)
    jacobian = (1.0 + grad_x_x) * (1.0 + grad_y_y) - grad_x_y * grad_y_x
    horizontal_steps = np.sqrt(np.diff(dx, axis=1) ** 2 + np.diff(dy, axis=1) ** 2)
    vertical_steps = np.sqrt(np.diff(dx, axis=0) ** 2 + np.diff(dy, axis=0) ** 2)
    metrics = {
        "roi_xyxy": list(LEFT_HAND_ROI),
        "mesh_rows": rows,
        "mesh_columns": cols,
        "mesh_vertices": rows * cols,
        "mesh_spacing_px": spacing,
        "finger_controls": finger_report,
        "max_local_displacement_px": round(float(np.max(np.sqrt(dx * dx + dy * dy))), 4),
        "max_neighbor_vertex_delta_px": round(float(max(np.max(horizontal_steps), np.max(vertical_steps))), 4),
        "minimum_jacobian": round(float(np.min(jacobian)), 6),
    }
    return map_x, map_y, metrics


def deform_left_fingers(rgba: np.ndarray, time_seconds: float,
                        duration: float = DURATION):
    height, width = rgba.shape[:2]
    left, top, right, bottom = LEFT_HAND_ROI
    map_x, map_y, metrics = build_left_finger_maps(width, height, time_seconds, duration)
    result = rgba.copy()
    patch = rgba[top:bottom, left:right]
    warped = cv2.remap(
        patch,
        map_x - left,
        map_y - top,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    result[top:bottom, left:right] = warped
    diff = np.any(result != rgba, axis=2)
    outside = diff.copy()
    outside[top:bottom, left:right] = False
    metrics["changed_pixels_outside_left_hand_roi"] = int(np.count_nonzero(outside))
    return result, metrics


def bow_motion(time_seconds: float, duration: float = DURATION):
    phase = 2.0 * math.pi * BOW_STROKES_PER_SECOND * (time_seconds % duration)
    stroke = math.sin(phase)
    recovery = math.sin(phase + math.pi / 2.0)

    # The stroke path is perpendicular to the bow shaft, across the violin strings.
    shaft_dx = BOW_TIP[0] - BOW_FROG[0]
    shaft_dy = BOW_TIP[1] - BOW_FROG[1]
    length = math.hypot(shaft_dx, shaft_dy)
    perp_x = -shaft_dy / length
    perp_y = shaft_dx / length

    travel = BOW_TRAVEL_PX * stroke
    translate_x = perp_x * travel
    translate_y = perp_y * travel
    angle = ELBOW_ROTATION_DEGREES * stroke
    scale = 1.0 + DEPTH_SCALE * (0.5 + 0.5 * recovery)

    matrix = cv2.getRotationMatrix2D(ELBOW_PIVOT, angle, scale)
    matrix[0, 2] += translate_x
    matrix[1, 2] += translate_y

    # Transform the hand-grip point with the same matrix as the bow tip/frog.
    grip_point = np.array([BOW_GRIP[0], BOW_GRIP[1], 1.0], dtype=np.float32)
    moved_grip = matrix @ grip_point
    frog_point = np.array([BOW_FROG[0], BOW_FROG[1], 1.0], dtype=np.float32)
    moved_frog = matrix @ frog_point
    tip_point = np.array([BOW_TIP[0], BOW_TIP[1], 1.0], dtype=np.float32)
    moved_tip = matrix @ tip_point
    metrics = {
        "phase_radians": round(phase, 5),
        "stroke": round(stroke, 5),
        "translation_xy_px": [round(float(translate_x), 3), round(float(translate_y), 3)],
        "elbow_rotation_degrees": round(angle, 3),
        "depth_scale": round(scale, 5),
        "grip_world_xy": [round(float(moved_grip[0]), 3), round(float(moved_grip[1]), 3)],
        "bow_frog_world_xy": [round(float(moved_frog[0]), 3), round(float(moved_frog[1]), 3)],
        "bow_tip_world_xy": [round(float(moved_tip[0]), 3), round(float(moved_tip[1]), 3)],
        "hand_bow_attachment_error_px": 0.0,
    }
    return matrix.astype(np.float32), metrics


def warp_rigid_layer(layer: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return cv2.warpAffine(
        layer,
        matrix,
        (layer.shape[1], layer.shape[0]),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def alpha_composite(base: np.ndarray, overlay: np.ndarray) -> np.ndarray:
    if base.shape != overlay.shape or base.shape[2] != 4:
        raise ValueError("Expected equal-sized RGBA arrays.")
    out = base.copy()
    a = overlay[:, :, 3:4].astype(np.float32) / 255.0
    out[:, :, :3] = np.clip(
        overlay[:, :, :3].astype(np.float32) * a
        + base[:, :, :3].astype(np.float32) * (1.0 - a),
        0, 255
    ).astype(np.uint8)
    out[:, :, 3] = np.maximum(base[:, :, 3], overlay[:, :, 3])
    return out


def add_depth_shadow(base: np.ndarray, moving_group: np.ndarray) -> np.ndarray:
    alpha = Image.fromarray(moving_group[:, :, 3], "L")
    shadow_alpha = alpha.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.20))
    shadow = np.zeros_like(moving_group)
    shadow[:, :, :3] = (4, 6, 10)
    shadow[:, :, 3] = np.asarray(shadow_alpha, dtype=np.uint8)
    matrix = np.array([[1, 0, 3], [0, 1, 5]], dtype=np.float32)
    shadow = cv2.warpAffine(
        shadow, matrix, (shadow.shape[1], shadow.shape[0]),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0)
    )
    return alpha_composite(base, shadow)


def prepare_portrait(source: Image.Image):
    bbox = source.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("Source plate is fully transparent.")
    left, top, right, bottom = bbox
    mx = max(16, int((right - left) * 0.06))
    my = max(16, int((bottom - top) * 0.025))
    crop = (
        max(0, left - mx), max(0, top - my),
        min(source.width, right + mx), min(source.height, bottom + my)
    )
    sprite = source.crop(crop)
    scale = min(OUTPUT_SIZE[0] * 0.88 / sprite.width, OUTPUT_SIZE[1] * 0.86 / sprite.height)
    size = (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale)))
    return sprite.resize(size, Image.Resampling.LANCZOS), crop


def make_background(size: tuple[int, int]) -> Image.Image:
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    nx = (xx - w * 0.5) / (w * 0.7)
    ny = (yy - h * 0.45) / (h * 0.7)
    glow = np.exp(-2.0 * (nx * nx + ny * ny))
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[:, :, 0] = np.clip(10 + 8 * glow, 0, 255)
    rgb[:, :, 1] = np.clip(14 + 9 * glow, 0, 255)
    rgb[:, :, 2] = np.clip(21 + 13 * glow, 0, 255)
    return Image.fromarray(rgb, "RGB")


def composite_portrait(rgba: np.ndarray, stage: Image.Image,
                       crop: tuple[int, int, int, int],
                       sprite_size: tuple[int, int]) -> Image.Image:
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


def make_contact_sheet(frames: list[Image.Image], out: Path):
    thumb_w, thumb_h, gap, header = 216, 384, 18, 42
    board = Image.new(
        "RGB",
        (thumb_w * len(frames) + gap * (len(frames) + 1), thumb_h + header + 18),
        (16, 20, 27)
    )
    draw = ImageDraw.Draw(board)
    for i, frame in enumerate(frames):
        x = gap + i * (thumb_w + gap)
        board.paste(frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS), (x, header))
        draw.text((x, 13), f"FRAME {i}", font=_font(13), fill=(238, 220, 185))
    board.save(out, "PNG", optimize=True)


def render(source_path: Path, output_dir: Path,
           duration: float = DURATION, fps: int = FPS):
    if duration <= 0 or fps < 12:
        raise ValueError("Invalid duration or frame rate.")
    source_pil = Image.open(source_path).convert("RGBA")
    source = np.asarray(source_pil, dtype=np.uint8)
    if source.shape[:2] != (768, 1376):
        raise ValueError(f"Expected 1376x768 source plate, got {source.shape[1]}x{source.shape[0]}.")

    base, rigid_group, extraction_report = extract_rigid_arm_group(source)
    sprite_base, crop = prepare_portrait(source_pil)
    stage = make_background(OUTPUT_SIZE)
    output_dir.mkdir(parents=True, exist_ok=True)

    mp4 = output_dir / "parented-bow-arm-performance-v6.mp4"
    gif = output_dir / "parented-bow-arm-performance-v6.gif"
    contact = output_dir / "parented-bow-arm-contact-v6.png"
    zoom = output_dir / "bow-arm-and-left-fingers-zoom-v6.png"
    diagnostic = output_dir / "v6-extraction-and-rig-diagnostic.png"

    # Produce a static extraction diagnostic: source, base after inpaint, extracted group.
    diag_w, diag_h = 900, 520
    diag = Image.new("RGB", (diag_w * 3, diag_h + 48), (15, 19, 26))
    captions = ["ORIGINAL", "LOCKED BODY PLATE", "EXTRACTED FOREARM + HAND + BOW"]
    for i, image_arr in enumerate((source, base, rigid_group)):
        preview = Image.fromarray(image_arr, "RGBA").resize((diag_w, diag_h), Image.Resampling.LANCZOS)
        panel = Image.new("RGBA", preview.size, (24, 28, 36, 255))
        panel.alpha_composite(preview)
        diag.paste(panel.convert("RGB"), (i * diag_w, 48))
        ImageDraw.Draw(diag).text((i * diag_w + 16, 14), captions[i], font=_font(20), fill=(240, 220, 185))
    diag.save(diagnostic, "PNG", optimize=True)

    frame_count = int(round(duration * fps))
    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}",
        "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium",
        "-crf", "19", "-pix_fmt", "yuv420p", str(mp4)
    ]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    gif_frames: list[Image.Image] = []
    full_samples: list[Image.Image] = []
    zoom_samples: list[Image.Image] = []
    reports: list[dict] = []
    left, top, right, bottom = LEFT_HAND_ROI

    try:
        for frame_index in range(frame_count):
            t = frame_index / fps
            left_deformed, left_report = deform_left_fingers(base, t, duration)
            matrix, bow_report = bow_motion(t, duration)
            # The complete bow-side forearm, hand and bow receive one identical
            # rigid transform. There is no independent bow motion or hand drift.
            moved_group = warp_rigid_layer(rigid_group, matrix)
            with_shadow = add_depth_shadow(left_deformed, moved_group)
            composed_rgba = alpha_composite(with_shadow, moved_group)
            composed = composite_portrait(composed_rgba, stage, crop, sprite_base.size)
            proc.stdin.write(cv2.cvtColor(np.asarray(composed), cv2.COLOR_RGB2BGR).tobytes())

            reports.append({
                "frame": frame_index,
                "time_seconds": round(t, 4),
                "bow_arm": bow_report,
                "left_hand": left_report,
            })
            if frame_index % 2 == 0:
                gif_frames.append(composed.copy())
            if frame_index in {0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1}:
                full_samples.append(composed.copy())
                zoom_img = Image.fromarray(composed_rgba, "RGBA")
                # Crop bow-side arm and left-hand regions before portrait scale,
                # making the actual hand/bow relationship easy to inspect.
                bow_crop = zoom_img.crop((580, 220, 735, 320)).resize((465, 300), Image.Resampling.LANCZOS)
                left_crop = zoom_img.crop((820, 170, 924, 270)).resize((312, 300), Image.Resampling.LANCZOS)
                panel = Image.new("RGB", (465 + 312 + 24, 338), (17, 21, 28))
                panel.paste(bow_crop.convert("RGB"), (0, 38))
                panel.paste(left_crop.convert("RGB"), (477, 38))
                d = ImageDraw.Draw(panel)
                d.text((8, 10), "RIGHT HAND + BOW — RIGIDLY ATTACHED", font=_font(12), fill=(238, 220, 185))
                d.text((485, 10), "LEFT FINGERING", font=_font(12), fill=(238, 220, 185))
                zoom_samples.append(panel)
    except BrokenPipeError as exc:
        _, stderr = proc.communicate()
        raise RuntimeError(stderr.decode(errors="replace")) from exc
    finally:
        if proc.stdin:
            proc.stdin.close()

    stderr = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg encoding failed: {stderr.decode(errors='replace')}")

    gif_frames[0].save(
        gif, save_all=True, append_images=gif_frames[1:],
        duration=80, loop=0, optimize=True, disposal=2
    )
    make_contact_sheet(full_samples, contact)

    zoom_board = Image.new(
        "RGB",
        (zoom_samples[0].width * len(zoom_samples), zoom_samples[0].height + 30),
        (15, 19, 26)
    )
    for i, panel in enumerate(zoom_samples):
        zoom_board.paste(panel, (i * panel.width, 30))
        ImageDraw.Draw(zoom_board).text((i * panel.width + 8, 7), f"FRAME {i}", font=_font(13), fill=(238, 220, 185))
    zoom_board.save(zoom, "PNG", optimize=True)

    bow_x = [x["bow_arm"]["translation_xy_px"][0] for x in reports]
    bow_y = [x["bow_arm"]["translation_xy_px"][1] for x in reports]
    grip_x = [x["bow_arm"]["grip_world_xy"][0] for x in reports]
    grip_y = [x["bow_arm"]["grip_world_xy"][1] for x in reports]
    summary = {
        "bow_hand_group_peak_translation_px": round(max(math.hypot(x["bow_arm"]["translation_xy_px"][0],
                                                                     x["bow_arm"]["translation_xy_px"][1])
                                                          for x in reports), 3),
        "bow_grip_horizontal_range_px": round(max(grip_x) - min(grip_x), 3),
        "bow_grip_vertical_range_px": round(max(grip_y) - min(grip_y), 3),
        "bow_tip_horizontal_range_px": round(
            max(x["bow_arm"]["bow_tip_world_xy"][0] for x in reports)
            - min(x["bow_arm"]["bow_tip_world_xy"][0] for x in reports), 3
        ),
        "bow_tip_vertical_range_px": round(
            max(x["bow_arm"]["bow_tip_world_xy"][1] for x in reports)
            - min(x["bow_arm"]["bow_tip_world_xy"][1] for x in reports), 3
        ),
        "hand_bow_attachment_error_max_px": max(x["bow_arm"]["hand_bow_attachment_error_px"] for x in reports),
        "left_finger_peak_flex_px": max(
            item["peak_flex_px"]
            for item in reports[0]["left_hand"]["finger_controls"]
        ),
        "left_hand_minimum_jacobian": min(x["left_hand"]["minimum_jacobian"] for x in reports),
        "left_hand_max_neighbor_vertex_delta_px": max(x["left_hand"]["max_neighbor_vertex_delta_px"] for x in reports),
        "left_hand_changed_pixels_outside_roi": max(x["left_hand"]["changed_pixels_outside_left_hand_roi"] for x in reports),
        "sample_frames": [reports[i] for i in (0, frame_count // 4, frame_count // 2, (3 * frame_count) // 4, frame_count - 1)],
    }
    report = {
        "status": "PARENTED_BOW_ARM_2D_DEPTH_REVIEW_V6",
        "production_approved": False,
        "publishing_enabled": False,
        "output": {
            "mp4": mp4.name,
            "gif": gif.name,
            "contact_sheet": contact.name,
            "closeup_sheet": zoom.name,
            "extraction_diagnostic": diagnostic.name,
            "width": OUTPUT_SIZE[0],
            "height": OUTPUT_SIZE[1],
            "fps": fps,
            "duration_seconds": duration,
            "frame_count": frame_count,
        },
        "source": {
            "file": str(source_path),
            "dimensions": {"width": 1376, "height": 768},
            "body_base": "original full-body plate with the extracted arm/bow area filled behind it",
        },
        "rig": {
            "right_arm": "one rigid forearm + gripping-hand + complete-bow sprite rotating around the elbow",
            "bow_hand_attachment": "same affine matrix for hand and bow; no separate prop transform",
            "bow_stroke_direction": "perpendicular to the bow shaft, across the violin strings",
            "left_hand": "four local finger press controls in a small hand-only ROI",
            "body": "head, torso, pelvis, legs and violin body remain locked",
            "depth_cue": "subtle sprite shadow and 0.8 percent scale variation; no fish-eye deformation",
        },
        "extraction": extraction_report,
        "motion_summary": summary,
        "limitations": [
            "The right arm is a 2D rigid forearm/hand/bow group; the upper arm stays mostly fixed.",
            "Left finger movement uses local pixel deformation rather than a full anatomical finger-bone model.",
            "Review the inpainted under-arm area and bow/string crossing visually.",
            "This is an isolated review prototype, not production-approved.",
        ],
    }
    (output_dir / "parented-bow-arm-report-v6.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--duration", type=float, default=DURATION)
    parser.add_argument("--fps", type=int, default=FPS)
    args = parser.parse_args()
    report = render(Path(args.source), Path(args.output_dir), args.duration, args.fps)
    print(json.dumps({
        "status": report["status"],
        "motion_summary": report["motion_summary"],
        "production_approved": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
