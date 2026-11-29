#!/usr/bin/env python3
"""V5: paired hand articulation with locked torso, local bow-arm chain and a rigid moving bow."""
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
    "hand-articulation-review-v5"
)
FPS = 25
DURATION = 6.0
OUTPUT_SIZE = (720, 1280)

# The two animation zones are independent. No full-body mesh is used.
LEFT_HAND_ROI = (826, 164, 918, 264)      # violin-neck hand and visible fingertips
RIGHT_ARM_ROI = (514, 154, 748, 338)     # bow arm from upper sleeve through grip
BOW_HAND_ROOT = (681.0, 266.0)

# Approximate contact-side finger pads in the original MAIN MAIN.png source coordinates.
# Each finger has its own phase and compact influence, rather than moving the entire hand.
LEFT_FINGER_CONTROLS = (
    {"name": "index", "pivot": (861.0, 190.0), "radii": (28.0, 26.0), "vector": (0.4, -7.0), "phase": 0.00},
    {"name": "middle", "pivot": (871.0, 197.0), "radii": (28.0, 26.0), "vector": (0.6, -7.4), "phase": 0.32},
    {"name": "ring", "pivot": (881.0, 205.0), "radii": (27.0, 25.0), "vector": (-0.6, -7.1), "phase": 0.64},
    {"name": "pinky", "pivot": (889.0, 215.0), "radii": (26.0, 24.0), "vector": (-1.0, -6.5), "phase": 0.96},
    {"name": "thumb", "pivot": (848.0, 218.0), "radii": (25.0, 24.0), "vector": (3.0, 4.5), "phase": 0.48},
)

# Bow is a rigid object. Its shaft remains straight while the complete bow follows the grip.
BOW_LINE_START = (847, 56)
BOW_LINE_END = (666, 305)
BOW_GRIP_PROTECT_ELLIPSE = (681, 266, 37, 31)

# All articulated regions use compact-support C2 weights. The influence is exactly
# zero outside each radius, avoiding the global/fisheye movement from V1-V3.
MESH_SPACING = 4


def compact_weight(x: np.ndarray, y: np.ndarray, pivot: tuple[float, float],
                    radii: tuple[float, float]) -> np.ndarray:
    dx = (x - pivot[0]) / max(1.0, radii[0])
    dy = (y - pivot[1]) / max(1.0, radii[1])
    radius = np.sqrt(dx * dx + dy * dy)
    inside = np.clip(1.0 - radius, 0.0, 1.0)
    return (inside ** 4) * (4.0 * radius + 1.0) * (radius < 1.0)


def mesh_grid(roi: tuple[int, int, int, int], spacing: int = MESH_SPACING):
    left, top, right, bottom = roi
    width, height = right - left, bottom - top
    cols = int(math.ceil((width - 1) / spacing)) + 1
    rows = int(math.ceil((height - 1) / spacing)) + 1
    xs = np.linspace(left, right - 1, cols, dtype=np.float32)
    ys = np.linspace(top, bottom - 1, rows, dtype=np.float32)
    return np.meshgrid(xs, ys), rows, cols


def interpolate_roi_maps(roi: tuple[int, int, int, int], dx: np.ndarray, dy: np.ndarray):
    left, top, right, bottom = roi
    width, height = right - left, bottom - top
    dense_dx = cv2.resize(dx, (width, height), interpolation=cv2.INTER_CUBIC)
    dense_dy = cv2.resize(dy, (width, height), interpolation=cv2.INTER_CUBIC)
    xx, yy = np.meshgrid(
        np.arange(left, right, dtype=np.float32),
        np.arange(top, bottom, dtype=np.float32)
    )
    # Inverse maps: destination samples the source at (x - displacement).
    return xx - dense_dx, yy - dense_dy, dense_dx, dense_dy


def quality_metrics(dx: np.ndarray, dy: np.ndarray) -> dict:
    gx_y, gx_x = np.gradient(dx)
    gy_y, gy_x = np.gradient(dy)
    jac = (1.0 + gx_x) * (1.0 + gy_y) - gx_y * gy_x
    hx = np.sqrt(np.diff(dx, axis=1) ** 2 + np.diff(dy, axis=1) ** 2)
    vy = np.sqrt(np.diff(dx, axis=0) ** 2 + np.diff(dy, axis=0) ** 2)
    return {
        "max_neighbor_vertex_delta_px": round(float(max(np.max(hx), np.max(vy))), 4),
        "minimum_jacobian": round(float(np.min(jac)), 6),
        "max_displacement_px": round(float(np.max(np.sqrt(dx * dx + dy * dy))), 4),
    }


def build_left_finger_maps(width: int, height: int, time_seconds: float,
                           duration: float = DURATION):
    (left, top, right, bottom) = LEFT_HAND_ROI
    if width <= right or height <= bottom:
        raise ValueError("Source is smaller than the calibrated left-hand region.")
    (xx, yy), rows, cols = mesh_grid(LEFT_HAND_ROI)
    weighted_dx = np.zeros_like(xx, dtype=np.float32)
    weighted_dy = np.zeros_like(yy, dtype=np.float32)
    weight_sum = np.zeros_like(xx, dtype=np.float32)
    phase = 2.0 * math.pi * 1.35 * (time_seconds % duration) / duration
    finger_records = []

    for item in LEFT_FINGER_CONTROLS:
        local_phase = phase + float(item["phase"])
        # Smooth press-release cycle. The amplitude is deliberately visible at 720x1280.
        press = 0.5 - 0.5 * math.cos(local_phase)
        weight = compact_weight(xx, yy, item["pivot"], item["radii"])
        active_weight = (press * weight).astype(np.float32)
        vx, vy = item["vector"]
        weighted_dx += (float(vx) * active_weight).astype(np.float32)
        weighted_dy += (float(vy) * active_weight).astype(np.float32)
        weight_sum += active_weight
        finger_records.append({
            "name": item["name"],
            "pivot_source_xy": list(item["pivot"]),
            "peak_flex_px": round(math.hypot(float(vx), float(vy)), 3),
            "phase_offset": item["phase"],
        })

    # When finger influence fields overlap, use a bounded weighted blend instead
    # of adding the full movement repeatedly. This avoids local foldover while
    # preserving distinct phase timing and separate fingertip controls.
    normalizer = np.maximum(1.0, weight_sum)
    dx = weighted_dx / normalizer
    dy = weighted_dy / normalizer

    map_x, map_y, dense_dx, dense_dy = interpolate_roi_maps(LEFT_HAND_ROI, dx, dy)
    quality = quality_metrics(dense_dx, dense_dy)
    report = {
        "roi_source_xyxy": list(LEFT_HAND_ROI),
        "mesh_rows": rows,
        "mesh_columns": cols,
        "mesh_vertices": rows * cols,
        "mesh_spacing_px": MESH_SPACING,
        "phase_radians": round(phase, 5),
        "finger_controls": finger_records,
        **quality,
    }
    return map_x, map_y, report


def build_right_arm_maps(width: int, height: int, time_seconds: float,
                         duration: float = DURATION):
    if width <= RIGHT_ARM_ROI[2] or height <= RIGHT_ARM_ROI[3]:
        raise ValueError("Source is smaller than the calibrated bow-arm region.")
    (xx, yy), rows, cols = mesh_grid(RIGHT_ARM_ROI)
    dx = np.zeros_like(xx, dtype=np.float32)
    dy = np.zeros_like(yy, dtype=np.float32)
    phase = 2.0 * math.pi * 1.15 * (time_seconds % duration) / duration
    stroke = math.sin(phase)
    recovery = math.cos(phase)

    # Shoulder, elbow and wrist move as one connected arm chain.
    # The torso is outside the ROI and has no deforming vertices.
    controls = [
        {"name": "shoulder", "pivot": (565.0, 184.0), "radii": (100.0, 90.0),
         "offset": (2.0 * stroke, 0.8 * recovery)},
        {"name": "elbow", "pivot": (586.0, 225.0), "radii": (112.0, 94.0),
         "offset": (6.0 * stroke, 2.0 * recovery)},
        {"name": "wrist", "pivot": BOW_HAND_ROOT, "radii": (116.0, 104.0),
         "offset": (30.0 * stroke, 4.5 * recovery)},
    ]
    for item in controls:
        weight = compact_weight(xx, yy, item["pivot"], item["radii"])
        dx += (item["offset"][0] * weight).astype(np.float32)
        dy += (item["offset"][1] * weight).astype(np.float32)

    # Small wrist rotation adds visible articulation while the bow remains rigid.
    wx, wy = BOW_HAND_ROOT
    angle = math.radians(1.7 * stroke)
    cosine, sine = math.cos(angle), math.sin(angle)
    rx, ry = xx - wx, yy - wy
    rotated_x = cosine * rx - sine * ry
    rotated_y = sine * rx + cosine * ry
    wrist_weight = compact_weight(xx, yy, BOW_HAND_ROOT, (48.0, 42.0))
    dx += ((rotated_x - rx) * wrist_weight).astype(np.float32)
    dy += ((rotated_y - ry) * wrist_weight).astype(np.float32)

    map_x, map_y, dense_dx, dense_dy = interpolate_roi_maps(RIGHT_ARM_ROI, dx, dy)
    quality = quality_metrics(dense_dx, dense_dy)

    # The bow translation is sampled at the hand's grip point so the bow follows
    # the exact same local displacement as the centre of the gripping hand.
    local_x = int(round(BOW_HAND_ROOT[0] - RIGHT_ARM_ROI[0]))
    local_y = int(round(BOW_HAND_ROOT[1] - RIGHT_ARM_ROI[1]))
    bow_dx = float(dense_dx[local_y, local_x])
    bow_dy = float(dense_dy[local_y, local_x])
    report = {
        "roi_source_xyxy": list(RIGHT_ARM_ROI),
        "mesh_rows": rows,
        "mesh_columns": cols,
        "mesh_vertices": rows * cols,
        "mesh_spacing_px": MESH_SPACING,
        "phase_radians": round(phase, 5),
        "shoulder_elbow_wrist_chain": controls,
        "wrist_rotation_degrees": round(1.7 * stroke, 3),
        "grip_translation_px": [round(bow_dx, 3), round(bow_dy, 3)],
        **quality,
    }
    return map_x, map_y, report, (bow_dx, bow_dy)


def extract_bow_and_clean_plate(source_rgba: np.ndarray):
    height, width = source_rgba.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.line(mask, BOW_LINE_START, BOW_LINE_END, color=255, thickness=17, lineType=cv2.LINE_AA)
    # Keep the hand itself on the deforming arm layer; the moving shaft passes behind it.
    protect = np.zeros_like(mask)
    cx, cy, rx, ry = BOW_GRIP_PROTECT_ELLIPSE
    cv2.ellipse(protect, (cx, cy), (rx, ry), 0, 0, 360, 255, -1, cv2.LINE_AA)
    mask[protect > 0] = 0
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=1)

    alpha = source_rgba[:, :, 3]
    bow_alpha = cv2.bitwise_and(mask, alpha)
    bow_layer = source_rgba.copy()
    bow_layer[:, :, 3] = bow_alpha

    rgb = source_rgba[:, :, :3]
    # Heal only the narrow old bow path so it does not appear as a ghost.
    inpaint_mask = mask.copy()
    clean_rgb = cv2.inpaint(rgb, inpaint_mask, 6, cv2.INPAINT_TELEA)
    clean_plate = source_rgba.copy()
    clean_plate[:, :, :3] = clean_rgb
    return clean_plate, bow_layer, {
        "bow_line_start": list(BOW_LINE_START),
        "bow_line_end": list(BOW_LINE_END),
        "bow_mask_pixels": int(np.count_nonzero(bow_alpha)),
        "bow_grip_hole_ellipse": list(BOW_GRIP_PROTECT_ELLIPSE),
        "old_bow_path_inpainted": True,
    }


def warp_roi(image: np.ndarray, roi: tuple[int, int, int, int],
             map_x: np.ndarray, map_y: np.ndarray) -> np.ndarray:
    left, top, right, bottom = roi
    result = image.copy()
    patch = image[top:bottom, left:right]
    warped = cv2.remap(
        patch, map_x - left, map_y - top,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    result[top:bottom, left:right] = warped
    return result


def shift_bow(bow_layer: np.ndarray, translation: tuple[float, float]) -> np.ndarray:
    dx, dy = translation
    matrix = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float32)
    return cv2.warpAffine(
        bow_layer, matrix, (bow_layer.shape[1], bow_layer.shape[0]),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def alpha_composite_rgba(base: np.ndarray, overlay: np.ndarray) -> np.ndarray:
    if base.shape != overlay.shape or base.ndim != 3 or base.shape[2] != 4:
        raise ValueError("RGBA base and overlay must have identical dimensions.")
    result = base.copy()
    alpha = overlay[:, :, 3:4].astype(np.float32) / 255.0
    base_rgb = base[:, :, :3].astype(np.float32)
    over_rgb = overlay[:, :, :3].astype(np.float32)
    result[:, :, :3] = np.clip(over_rgb * alpha + base_rgb * (1.0 - alpha), 0, 255).astype(np.uint8)
    result[:, :, 3] = np.maximum(base[:, :, 3], overlay[:, :, 3])
    return result


def make_background(size: tuple[int, int]) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = (xx - width / 2) / (width * 0.7)
    ny = (yy - height / 2) / (height * 0.7)
    glow = np.exp(-2.0 * (nx * nx + ny * ny))
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = np.clip(11 + 8 * glow, 0, 255)
    arr[:, :, 1] = np.clip(14 + 8 * glow, 0, 255)
    arr[:, :, 2] = np.clip(21 + 11 * glow, 0, 255)
    return Image.fromarray(arr, "RGB")


def prepare_portrait(source: Image.Image):
    bbox = source.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("Character plate has no visible alpha.")
    l, t, r, b = bbox
    mx, my = max(16, int((r-l)*0.06)), max(16, int((b-t)*0.025))
    crop = (max(0,l-mx), max(0,t-my), min(source.width,r+mx), min(source.height,b+my))
    sprite = source.crop(crop)
    scale = min(OUTPUT_SIZE[0]*0.88/sprite.width, OUTPUT_SIZE[1]*0.86/sprite.height)
    size = (round(sprite.width*scale), round(sprite.height*scale))
    return sprite.resize(size, Image.Resampling.LANCZOS), crop


def composite_frame(rgba: np.ndarray, stage: Image.Image, sprite_size, crop) -> Image.Image:
    src = Image.fromarray(rgba, "RGBA")
    sprite = src.crop(crop).resize(sprite_size, Image.Resampling.LANCZOS)
    x, y = (OUTPUT_SIZE[0]-sprite.width)//2, (OUTPUT_SIZE[1]-sprite.height)//2
    canvas = stage.copy().convert("RGBA")
    shadow_alpha = sprite.getchannel("A").filter(ImageFilter.GaussianBlur(12)).point(lambda v:int(v*0.3))
    shadow = Image.new("RGBA", sprite.size, (0,0,0,0))
    shadow.putalpha(shadow_alpha)
    canvas.alpha_composite(shadow,(x+2,y+8))
    canvas.alpha_composite(sprite,(x,y))
    return canvas.convert("RGB")


def font(size: int):
    for name in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name,size)
        except OSError:
            pass
    return ImageFont.load_default()


def render(source_path: Path, output_dir: Path, duration: float = DURATION, fps: int = FPS):
    if duration <= 0 or fps < 12:
        raise ValueError("Invalid duration or frame rate.")
    source = np.asarray(Image.open(source_path).convert("RGBA"), dtype=np.uint8)
    h,w = source.shape[:2]
    clean_plate, bow_layer, bow_extract = extract_bow_and_clean_plate(source)
    source_pil = Image.fromarray(source,"RGBA")
    sprite, crop = prepare_portrait(source_pil)
    stage = make_background(OUTPUT_SIZE)
    output_dir.mkdir(parents=True,exist_ok=True)

    mp4=output_dir/"two-hand-articulation-v5.mp4"
    gif=output_dir/"two-hand-articulation-v5.gif"
    contact=output_dir/"two-hand-contact-sheet-v5.png"
    zoom=output_dir/"both-hands-zoom-v5.png"

    cmd=["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","bgr24",
         "-s",f"{OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}","-r",str(fps),"-i","-",
         "-an","-c:v","libx264","-preset","medium","-crf","19","-pix_fmt","yuv420p",str(mp4)]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    frame_count=round(duration*fps)
    gif_frames=[]; selected=[]; zoom_panels=[]; frame_reports=[]
    for i in range(frame_count):
        t=i/fps
        lmx,lmy,left_report=build_left_finger_maps(w,h,t,duration)
        rmx,rmy,right_report,bow_translation=build_right_arm_maps(w,h,t,duration)
        frame=warp_roi(clean_plate,LEFT_HAND_ROI,lmx,lmy)
        frame=warp_roi(frame,RIGHT_ARM_ROI,rmx,rmy)
        moved_bow=shift_bow(bow_layer,bow_translation)
        # Bow is composited after the body but its mask excludes the grip, keeping
        # the hand on top and visibly attached to the shaft.
        frame=alpha_composite_rgba(frame,moved_bow)
        composed=composite_frame(frame,stage,sprite.size,crop)
        proc.stdin.write(cv2.cvtColor(np.asarray(composed),cv2.COLOR_RGB2BGR).tobytes())

        frame_reports.append({
            "frame":i,"time_seconds":round(t,4),
            "left_hand":left_report,"right_arm":right_report,
            "bow_translation_px":list(bow_translation)
        })
        if i%2==0: gif_frames.append(composed.copy())
        if i in {0,frame_count//4,frame_count//2,(3*frame_count)//4,frame_count-1}:
            selected.append(composed.copy())
            left_crop=Image.fromarray(frame,"RGBA").crop(LEFT_HAND_ROI).convert("RGB")
            right_crop=Image.fromarray(frame,"RGBA").crop(RIGHT_ARM_ROI).convert("RGB")
            # Scale both independent controls so finger changes and bow-arm stroke can be inspected.
            left_crop=left_crop.resize((left_crop.width*4,left_crop.height*4),Image.Resampling.LANCZOS)
            right_crop=right_crop.resize((right_crop.width*3,right_crop.height*3),Image.Resampling.LANCZOS)
            zoom_panels.append((left_crop,right_crop))
    if proc.stdin: proc.stdin.close()
    stderr=proc.stderr.read() if proc.stderr else b""
    if proc.wait()!=0: raise RuntimeError(stderr.decode(errors="replace"))

    gif_frames[0].save(gif,save_all=True,append_images=gif_frames[1:],duration=80,loop=0,optimize=True)
    tw,th,gap,header=216,384,18,42
    board=Image.new("RGB",(tw*len(selected)+gap*(len(selected)+1),th+header+20),(16,20,27))
    d=ImageDraw.Draw(board)
    for n,frame in enumerate(selected):
        thumb=frame.resize((tw,th),Image.Resampling.LANCZOS)
        x=gap+n*(tw+gap); board.paste(thumb,(x,header))
        d.text((x,13),f"FRAME {n}",font=font(13),fill=(238,220,185))
    board.save(contact,"PNG",optimize=True)

    panel_w,panel_h,zgap,zheader=368,300,14,38
    zoom_board=Image.new("RGB",(panel_w*len(zoom_panels)*2+zgap*(len(zoom_panels)*2+1),
                               panel_h+zheader+15),(16,20,27))
    zd=ImageDraw.Draw(zoom_board)
    for n,(left_crop,right_crop) in enumerate(zoom_panels):
        for sub,(label,panel) in enumerate((("LEFT FINGERING",left_crop),("RIGHT BOW ARM",right_crop))):
            panel=panel.resize((panel_w,panel_h),Image.Resampling.LANCZOS)
            x=zgap+(n*2+sub)*(panel_w+zgap)
            zoom_board.paste(panel,(x,zheader))
            zd.text((x,10),f"{label} / FRAME {n}",font=font(12),fill=(238,220,185))
    zoom_board.save(zoom,"PNG",optimize=True)

    bow_dx=[abs(v["bow_translation_px"][0]) for v in frame_reports]
    bow_dy=[abs(v["bow_translation_px"][1]) for v in frame_reports]
    left_flex={item["name"]:round(math.hypot(*item["vector"]),3) for item in LEFT_FINGER_CONTROLS}
    report={
        "status":"TWO_HAND_ARTICULATION_REVIEW_V5",
        "production_approved":False,
        "publishing_enabled":False,
        "output":{"mp4":mp4.name,"gif":gif.name,"contact_sheet":contact.name,"both_hands_zoom":zoom.name,
                  "width":OUTPUT_SIZE[0],"height":OUTPUT_SIZE[1],"fps":fps,
                  "duration_seconds":duration,"frame_count":frame_count},
        "motion_scope":{
            "left_hand":"five independently phased violin-neck finger controls",
            "right_hand":"shoulder-elbow-wrist chain with local forearm and hand articulation",
            "bow":"rigid bow sprite follows the right-hand grip translation",
            "head_torso_pelvis_legs_moved":False,
            "violin_body_moved":False,
            "only_local_hand_arm_regions_move":True,
            "regions":{"left_hand":list(LEFT_HAND_ROI),"right_arm":list(RIGHT_ARM_ROI)}
        },
        "bow_extraction":bow_extract,
        "motion_summary":{
            "left_finger_peak_flex_px":left_flex,
            "right_bow_peak_horizontal_travel_px":round(max(bow_dx),3),
            "right_bow_peak_vertical_travel_px":round(max(bow_dy),3),
            "left_hand_minimum_jacobian":min(x["left_hand"]["minimum_jacobian"] for x in frame_reports),
            "right_arm_minimum_jacobian":min(x["right_arm"]["minimum_jacobian"] for x in frame_reports),
            "right_arm_max_neighbor_vertex_delta_px":max(x["right_arm"]["max_neighbor_vertex_delta_px"] for x in frame_reports),
            "sample_frames":[frame_reports[k] for k in (0,frame_count//4,frame_count//2,(3*frame_count)//4,frame_count-1)]
        },
        "limitations":[
            "Finger pivot positions are initial estimates and the zoom sheet must be inspected.",
            "This is a 2D localized rig proof, not a final production skeleton.",
            "The bow is a rigid moving layer and remains straight; bow/string contact must be visually reviewed.",
            "Do not merge into production before user approval."
        ]
    }
    (output_dir/"two-hand-articulation-report-v5.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",default=str(DEFAULT_SOURCE))
    p.add_argument("--output-dir",default=str(DEFAULT_OUTPUT))
    p.add_argument("--duration",type=float,default=DURATION)
    p.add_argument("--fps",type=int,default=FPS)
    a=p.parse_args()
    r=render(Path(a.source),Path(a.output_dir),a.duration,a.fps)
    print(json.dumps({"status":r["status"],"motion_scope":r["motion_scope"],"motion_summary":r["motion_summary"]},indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
