#!/usr/bin/env python3
"""Extract review-only component crops from the Gemini character-parts sheet."""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SOURCE_URL = (
    "https://raw.githubusercontent.com/baidyaprince69-web/violin-prince-website/"
    "main/autopilot/engine/assets/characters/violin-prince-reference/"
    "Gemini_Generated_Image_7a01ds7a01ds7a01.png"
)
REFERENCE_SIZE = (1360, 768)
OUT = Path("autopilot/engine/assets/characters/violin-prince-cutout-review")
PARTS_DIR = OUT / "parts"

# Each row: filename, label, approximate source crop, normalized pivot, seed point.
# The seed selects the connected foreground component belonging to that item.
PARTS = [
    ("head_neck.png", "Head and neck", (620, 16, 760, 202), (0.50, 0.95), (688, 112)),
    ("torso_jacket.png", "Torso and jacket", (548, 157, 794, 454), (0.50, 0.10), (685, 302)),
    ("pelvis.png", "Pelvis", (601, 425, 795, 522), (0.50, 0.12), (685, 471)),
    ("left_upper_sleeve.png", "Upper sleeve - left side of sheet", (254, 158, 356, 289), (0.82, 0.12), (302, 220)),
    ("left_forearm_sleeve.png", "Forearm sleeve - left side of sheet", (246, 284, 313, 402), (0.82, 0.10), (278, 350)),
    ("hand_open_left.png", "Open hand - far left", (254, 390, 323, 480), (0.50, 0.05), (285, 435)),
    ("hand_grip_violin_neck.png", "Hand gripping violin neck", (333, 280, 448, 382), (0.72, 0.50), (365, 315)),
    ("hand_open_midleft.png", "Open hand - middle left", (333, 383, 405, 477), (0.50, 0.05), (367, 430)),
    ("violin_scroll.png", "Violin scroll - left", (367, 188, 449, 260), (0.82, 0.52), (409, 229)),
    ("violin_neck.png", "Violin neck - left", (390, 282, 451, 383), (0.82, 0.54), (419, 338)),
    ("left_leg.png", "Leg - left side of sheet", (383, 399, 549, 764), (0.51, 0.05), (449, 590)),
    ("right_upper_sleeve.png", "Upper sleeve - right side of sheet", (863, 157, 946, 285), (0.16, 0.12), (905, 222)),
    ("right_forearm_sleeve.png", "Forearm sleeve - right side of sheet", (906, 281, 1000, 382), (0.15, 0.15), (955, 331)),
    ("hand_grip_bow.png", "Hand gripping bow with wrist overlap", (970, 322, 1082, 416), (0.22, 0.50), (1030, 366)),
    ("hand_open_right.png", "Open hand - right", (912, 383, 1007, 474), (0.45, 0.04), (963, 425)),
    ("right_leg.png", "Leg - right side of sheet", (806, 399, 968, 757), (0.48, 0.05), (881, 583)),
    ("violin_body_horizontal.png", "Horizontal violin body piece", (963, 136, 1095, 263), (0.48, 0.50), (1020, 199)),
    ("bow_diagonal.png", "Diagonal bow", (1036, 130, 1167, 354), (0.50, 0.08), (1118, 236)),
    ("violin_body_vertical.png", "Vertical violin body", (1024, 426, 1159, 662), (0.50, 0.50), (1090, 548)),
    ("bow_vertical.png", "Vertical bow", (1181, 282, 1224, 642), (0.50, 0.08), (1202, 462)),
]

# Trim regions are defined in the 1360x768 preview coordinate system.
# They only remove pixels; they never add or redraw image content.
MASK_POLYGONS = {
    "head_neck.png": [
        (631, 104), (628, 79), (640, 48), (660, 26), (686, 16),
        (716, 20), (740, 45), (751, 77), (748, 110), (735, 139),
        (729, 160), (727, 174), (716, 188), (671, 188),
        (659, 175), (658, 158), (645, 144), (635, 124)
    ],
    "torso_jacket.png": [
        (552, 222), (555, 185), (578, 163), (600, 157), (624, 173),
        (640, 190), (652, 204), (720, 204), (741, 173), (765, 159),
        (785, 173), (800, 198), (803, 224), (791, 414), (778, 442),
        (753, 456), (596, 455), (573, 442), (557, 420)
    ],
    "hand_grip_violin_neck.png": [
        (337, 315), (337, 299), (344, 286), (354, 280), (365, 286),
        (376, 295), (385, 301), (392, 307), (392, 316),
        (384, 323), (380, 335), (368, 347), (355, 341), (344, 330)
    ],
    "hand_grip_bow.png": [
        (1007, 378), (1008, 359), (1017, 344), (1028, 337),
        (1040, 341), (1050, 349), (1062, 356), (1068, 367),
        (1066, 379), (1058, 385), (1053, 398), (1043, 407),
        (1029, 405), (1018, 394)
    ],
    "right_forearm_sleeve.png": [
        (917, 315), (927, 297), (944, 284), (964, 289),
        (982, 305), (999, 326), (1008, 346), (1005, 362),
        (992, 369), (977, 362), (957, 355), (938, 346),
        (925, 334)
    ],
    "violin_body_horizontal.png": [
        (968, 151), (980, 140), (1004, 145), (1022, 157),
        (1048, 168), (1070, 178), (1083, 190), (1084, 213),
        (1070, 234), (1055, 249), (1034, 257), (1011, 250),
        (990, 238), (975, 224), (968, 204), (964, 181)
    ]
}

# Tight, manually traced foreground shapes for the two instrument grips.
# The violin-neck crop keeps the hand plus the visible peg/neck segment held
# between the fingers. The bow crop is the union of the hand silhouette and
# the short bow segment crossing the palm. Source pixels only; no skin filter.
GRIP_OBJECT_POLYGONS = {
    "hand_grip_violin_neck.png": [
        # Hand silhouette
        [
            (337, 315), (339, 302), (346, 292), (355, 287),
            (365, 291), (373, 300), (380, 307), (391, 310),
            (401, 316), (405, 326), (401, 337), (392, 346),
            (381, 351), (370, 348), (360, 343), (350, 337),
            (342, 329)
        ],
        # Neck/peg section physically held by the hand
        [
            (378, 307), (386, 306), (397, 316), (409, 328),
            (421, 341), (433, 352), (443, 363), (447, 372),
            (442, 380), (433, 381), (423, 374), (411, 363),
            (399, 350), (388, 337), (377, 322)
        ],
    ],
    "hand_grip_bow.png": [
        # Include a small section of the original black sleeve/wrist so the
        # hand can overlap the forearm layer without a visible gap.
        [
            (970, 324), (980, 327), (991, 332), (1001, 338),
            (1008, 343), (1015, 342), (1022, 336), (1032, 331),
            (1042, 333), (1052, 340), (1060, 347), (1070, 351),
            (1078, 359), (1081, 368), (1076, 379), (1068, 390),
            (1058, 399), (1047, 404), (1036, 401), (1025, 395),
            (1015, 389), (1005, 385), (995, 381), (986, 374),
            (979, 365), (974, 353)
        ],
        # Preserve the full narrow bow/horsehair bundle through the palm.
        [
            (1051, 328), (1064, 334), (1021, 411), (1009, 405)
        ],
    ],
}
def fetch_source() -> Image.Image:
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "ViolinPrince-Cutout-Review/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        data = response.read()
    image = Image.open(BytesIO(data))
    image.load()
    if image.format != "PNG":
        raise RuntimeError(f"Expected PNG source, received {image.format}")
    return image

def make_rgba_and_remove_checkerboard(source: Image.Image) -> tuple[Image.Image, dict]:
    rgba = source.convert("RGBA")
    arr = np.asarray(rgba).copy()
    alpha = arr[:, :, 3]
    details = {
        "source_mode": source.mode,
        "source_has_alpha_channel": "A" in source.getbands(),
        "source_alpha_min": int(alpha.min()),
        "source_alpha_max": int(alpha.max()),
        "background_method": "preserved existing alpha",
        "checkerboard_palette": [],
        "removed_background_pixels": 0,
    }
    if alpha.min() < 250:
        return Image.fromarray(arr, "RGBA"), details

    rgb = arr[:, :, :3].astype(np.int16)
    spread = rgb.max(axis=2) - rgb.min(axis=2)
    luminance = np.rint(rgb.mean(axis=2)).astype(np.uint8)
    neutral = (spread <= 18) & (luminance >= 125)
    hist = np.bincount(
        (np.rint(luminance[neutral] / 4.0) * 4).astype(np.uint8),
        minlength=256,
    )
    candidates = []
    for idx in np.argsort(hist)[::-1]:
        value = int(idx)
        count = int(hist[idx])
        if value < 125 or count < max(40, int(hist.max() * 0.06)):
            continue
        if all(abs(value - old) >= 10 for old in candidates):
            candidates.append(value)
        if len(candidates) == 2:
            break
    if not candidates:
        raise RuntimeError("Checkerboard palette could not be identified safely.")

    bg_candidate = np.zeros(luminance.shape, dtype=bool)
    for value in candidates:
        bg_candidate |= (
            (np.abs(rgb[:, :, 0] - value) <= 18)
            & (np.abs(rgb[:, :, 1] - value) <= 18)
            & (np.abs(rgb[:, :, 2] - value) <= 18)
            & (spread <= 22)
            & (luminance >= 118)
        )

    _, labels = cv2.connectedComponents(bg_candidate.astype(np.uint8), connectivity=8)
    border_labels = set(np.unique(np.concatenate([
        labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
    ])))
    border_labels.discard(0)
    background = np.isin(labels, list(border_labels))
    fraction = float(background.mean())
    if fraction < 0.18:
        raise RuntimeError(
            f"Checkerboard detection uncertain ({fraction:.1%} border-connected); refusing unsafe export."
        )
    arr[:, :, 3] = np.where(background, 0, 255).astype(np.uint8)
    details.update({
        "background_method": "neutral checkerboard colors connected to image border",
        "checkerboard_palette": candidates,
        "removed_background_pixels": int(background.sum()),
    })
    return Image.fromarray(arr, "RGBA"), details

def scale_point(point, width, height):
    return (round(point[0] * width / REFERENCE_SIZE[0]),
            round(point[1] * height / REFERENCE_SIZE[1]))

def scale_box(box, width, height):
    sx = width / REFERENCE_SIZE[0]
    sy = height / REFERENCE_SIZE[1]
    x0, y0, x1, y1 = box
    return (
        max(0, min(width, round(x0 * sx))),
        max(0, min(height, round(y0 * sy))),
        max(0, min(width, round(x1 * sx))),
        max(0, min(height, round(y1 * sy))),
    )

def extract_grip_cutout(clean: Image.Image, box, polygons, source_size):
    """Make a crisp transparent grip from hand-traced source-pixel contours.

    This deliberately bypasses the old skin-colour threshold, which removed
    the dark ink outlines. Neutral checkerboard squares are keyed only inside
    the traced silhouette, including enclosed gaps between fingers.
    """
    arr = np.asarray(clean.crop(box).convert("RGBA")).copy()
    h, w = arr.shape[:2]
    shape_mask = np.zeros((h, w), dtype=np.uint8)

    for polygon in polygons:
        local = np.array([
            [round(x * source_size[0] / REFERENCE_SIZE[0]) - box[0],
             round(y * source_size[1] / REFERENCE_SIZE[1]) - box[1]]
            for x, y in polygon
        ], dtype=np.int32)
        cv2.fillPoly(shape_mask, [local], 1, lineType=cv2.LINE_8)

    rgb = arr[:, :, :3].astype(np.int16)
    spread = rgb.max(axis=2) - rgb.min(axis=2)
    # The source has an opaque checkerboard (not genuine alpha). Remove both
    # checker tones inside the selection, even where fingers enclose them.
    checkerboard = np.zeros((h, w), dtype=bool)
    for tone in (248, 200):
        checkerboard |= (
            (np.abs(rgb[:, :, 0] - tone) <= 16)
            & (np.abs(rgb[:, :, 1] - tone) <= 16)
            & (np.abs(rgb[:, :, 2] - tone) <= 16)
            & (spread <= 20)
        )

    keep = (shape_mask > 0) & (~checkerboard)
    if int(keep.sum()) < 400:
        raise RuntimeError(
            f"Grip mask selected too little source content for {box}: {int(keep.sum())} pixels."
        )

    # Hard binary alpha keeps the dark contour crisp; no colour-thresholded
    # erosion of fingers, nails, shading, or the original ink outlines.
    arr[:, :, 3] = np.where(keep, 255, 0).astype(np.uint8)
    output = Image.fromarray(arr, "RGBA")
    return output, int(keep.sum()), int(shape_mask.sum()), int(checkerboard.sum())


def keep_seed_component(crop: Image.Image, box, seed_source, source_size, mask_polygon=None, part_filename=None):
    """Keep the connected alpha component nearest the specified source seed."""
    arr = np.asarray(crop.convert("RGBA")).copy()
    mask = (arr[:, :, 3] > 0).astype(np.uint8)
    if mask.sum() == 0:
        raise RuntimeError(f"Empty crop at {box}")

    sx, sy = scale_point(seed_source, *source_size)
    lx, ly = sx - box[0], sy - box[1]
    h, w = mask.shape
    if not (0 <= lx < w and 0 <= ly < h):
        raise RuntimeError(f"Seed {seed_source} falls outside crop {box}")

    n, labels = cv2.connectedComponents(mask, connectivity=8)
    target = int(labels[ly, lx])
    if target == 0:
        coords = np.argwhere(mask > 0)
        distances = (coords[:, 1] - lx) ** 2 + (coords[:, 0] - ly) ** 2
        nearest = int(np.argmin(distances))
        if int(distances[nearest]) > 24 ** 2:
            raise RuntimeError(f"No foreground near seed {seed_source} for crop {box}")
        ny, nx = coords[nearest]
        target = int(labels[ny, nx])
    keep = labels == target
    # A seed may land on a disconnected antialias fragment. Since each box is
    # tightly scoped to one source object, fall back to the largest component.
    seed_fallback = False
    if int(keep.sum()) < max(24, int(mask.sum() * 0.04)):
        component_sizes = np.bincount(labels.reshape(-1))
        component_sizes[0] = 0
        target = int(np.argmax(component_sizes))
        keep = labels == target
        seed_fallback = True
        if int(keep.sum()) < 24:
            raise RuntimeError(
                f"No usable foreground component found in crop {box}."
            )
    polygon_pixels_removed = 0
    if mask_polygon:
        local_polygon = np.array([
            [round(x * source_size[0] / REFERENCE_SIZE[0]) - box[0],
             round(y * source_size[1] / REFERENCE_SIZE[1]) - box[1]]
            for x, y in mask_polygon
        ], dtype=np.int32)
        polygon_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(polygon_mask, [local_polygon], 1)
        before_polygon = int(keep.sum())
        keep = keep & (polygon_mask > 0)
        polygon_pixels_removed = before_polygon - int(keep.sum())
        if int(keep.sum()) < max(24, before_polygon * 0.35):
            raise RuntimeError(
                f"Manual trim polygon removed too much of {box}; refusing the crop."
            )
    arr[:, :, 3] = np.where(keep, arr[:, :, 3], 0).astype(np.uint8)
    return Image.fromarray(arr, "RGBA"), int(keep.sum()), int(mask.sum()), seed_fallback, polygon_pixels_removed

def build_contact_sheet(parts, path):
    cols = 4
    cell_w, cell_h = 300, 250
    rows = (len(parts) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (35, 35, 40))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    except OSError:
        font = ImageFont.load_default()
        small = font
    for i, (filename, label, img, box) in enumerate(parts):
        col, row = i % cols, i // cols
        x, y = col * cell_w, row * cell_h
        for yy in range(y + 4, y + 205, 16):
            for xx in range(x + 4, x + cell_w - 4, 16):
                tone = 205 if ((xx // 16) + (yy // 16)) % 2 == 0 else 235
                draw.rectangle((xx, yy, xx + 15, yy + 15), fill=(tone, tone, tone))
        thumb = img.copy()
        thumb.thumbnail((cell_w - 28, 182), Image.Resampling.LANCZOS)
        px = x + (cell_w - thumb.width) // 2
        py = y + 10 + (182 - thumb.height) // 2
        sheet.paste(thumb, (px, py), thumb)
        draw.rectangle((x + 4, y + 207, x + cell_w - 4, y + cell_h - 4), fill=(24, 24, 28))
        draw.text((x + 12, y + 212), label, font=font, fill=(245, 245, 245))
        draw.text((x + 12, y + 235), filename, font=small, fill=(190, 190, 195))
    sheet.save(path, "PNG", optimize=True)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    source = fetch_source()
    width, height = source.size
    clean, bg_info = make_rgba_and_remove_checkerboard(source)
    clean.save(OUT / "transparent_source_sheet.png", "PNG", optimize=True)

    # Temporary inspection image: 4x nearest-neighbour zoom of the exact
    # hand-and-bow area from the Gemini source, with original pixels preserved.
    bow_source_box = scale_box((980, 300, 1155, 435), width, height)
    clean.crop(bow_source_box).resize(
        ((bow_source_box[2] - bow_source_box[0]) * 4,
         (bow_source_box[3] - bow_source_box[1]) * 4),
        Image.Resampling.NEAREST,
    ).save(OUT / "bow_grip_source_zoom.png", "PNG", optimize=True)

    # Inspect the other grip from the same Gemini source without resampling
    # its original art; nearest-neighbour enlargement is diagnostic only.
    neck_source_box = scale_box((315, 260, 470, 395), width, height)
    clean.crop(neck_source_box).resize(
        ((neck_source_box[2] - neck_source_box[0]) * 4,
         (neck_source_box[3] - neck_source_box[1]) * 4),
        Image.Resampling.NEAREST,
    ).save(OUT / "violin_neck_grip_source_zoom.png", "PNG", optimize=True)

    manifest = {
        "title": "Violin Prince - Gemini source cutout review",
        "status": "REVIEW ONLY - NOT APPROVED FOR PRODUCTION RIGGING",
        "source_url": SOURCE_URL,
        "source_dimensions": {"width": width, "height": height},
        "reference_dimensions_for_boxes": {"width": REFERENCE_SIZE[0], "height": REFERENCE_SIZE[1]},
        "source_processing": bg_info,
        "extraction_method": (
            "Approximate source-coordinate crops and connected-component isolation for "
            "parts; the two instrument grips use dedicated hard-edged, hand-traced "
            "pixel masks to preserve original outlines. No redraw, generative fill, "
            "or invented hidden anatomy."
        ),
        "warnings": [
            "The source is a parts layout, not an assembled rig pose.",
            "Crop boxes, seed points and trim polygons are approximate and require visual review.",
            "Pivot coordinates are estimates for review only, not approved rig controls.",
            "No missing or hidden anatomy was reconstructed.",
        ],
        "parts": [],
    }

    contact_items = []
    for filename, label, ref_box, pivot, seed in PARTS:
        box = scale_box(ref_box, width, height)
        mask_polygon = MASK_POLYGONS.get(filename)
        if filename in GRIP_OBJECT_POLYGONS:
            crop, kept_pixels, before_pixels, checker_pixels = extract_grip_cutout(
                clean, box, GRIP_OBJECT_POLYGONS[filename], (width, height)
            )
            seed_fallback = False
            polygon_removed = 0
            grip_checker_pixels = checker_pixels
        else:
            crop, kept_pixels, before_pixels, seed_fallback, polygon_removed = keep_seed_component(
                clean.crop(box), box, seed, (width, height), mask_polygon, filename
            )
            grip_checker_pixels = 0
        crop.save(PARTS_DIR / filename, "PNG", optimize=True)
        w, h = crop.size
        manifest["parts"].append({
            "file": f"parts/{filename}",
            "label": label,
            "source_bbox_xyxy": list(box),
            "seed_source_xy": list(scale_point(seed, width, height)),
            "crop_dimensions": {"width": w, "height": h},
            "retained_foreground_pixels": kept_pixels,
            "foreground_pixels_before_component_isolation": before_pixels,
            "largest_component_fallback_used": seed_fallback,
            "manual_trim_polygon_source_xy": mask_polygon or [],
            "skin_pixel_isolation_used": False,
            "grip_manual_pixel_mask_used": filename in GRIP_OBJECT_POLYGONS,
            "grip_checkerboard_pixels_removed_inside_selection": grip_checker_pixels,
            "grip_mask_polygons_source_xy": GRIP_OBJECT_POLYGONS.get(filename, []),
            "grip_instrument_overlap_preserved": filename in GRIP_OBJECT_POLYGONS,
            
            "pixels_removed_by_manual_trim": polygon_removed,
            "estimated_pivot_in_crop": {
                "x": round(pivot[0] * w, 1),
                "y": round(pivot[1] * h, 1),
                "normalized": list(pivot),
            },
            "review_note": ("Full grip silhouette and instrument overlap retained using a crisp source-pixel mask; inspect before rig use."
             if filename in GRIP_OBJECT_POLYGONS else
             "Check crop boundaries, selected component, and overlap before rig use."),
        })
        contact_items.append((filename, label, crop, box))

    (OUT / "parts_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    bow_part = Image.open(PARTS_DIR / "hand_grip_bow.png").convert("RGBA")
    bow_part.resize(
        (bow_part.width * 5, bow_part.height * 5),
        Image.Resampling.NEAREST,
    ).save(OUT / "bow_grip_export_zoom.png", "PNG", optimize=True)
    neck_part = Image.open(PARTS_DIR / "hand_grip_violin_neck.png").convert("RGBA")
    neck_part.resize(
        (neck_part.width * 5, neck_part.height * 5),
        Image.Resampling.NEAREST,
    ).save(OUT / "violin_neck_grip_export_zoom.png", "PNG", optimize=True)
    build_contact_sheet(contact_items, OUT / "parts_contact_sheet.png")
    readme = """# Violin Prince - Gemini Source Cutout Review

These assets were cropped from the exact Gemini-generated source image linked in
parts_manifest.json. This is an isolated review set on a non-production branch.

- parts/ contains individual transparent PNG crops.
- transparent_source_sheet.png preserves the source layout with the detected
  checkerboard background removed or its original alpha retained.
- parts_contact_sheet.png is a labelled inspection sheet.
- parts_manifest.json records source boxes, selection seeds and estimated pivots.

Only existing source pixels were used. No character pixels were redrawn or
generatively reconstructed. Crop boundaries and component isolation need human
review. This folder is NOT approved for production rigging and does not replace
any existing character assets.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    print(f"Created {len(PARTS)} connected-component PNG crops from {width}x{height} source.")
    print(f"Background method: {bg_info['background_method']}")

if __name__ == "__main__":
    main()

# Rebuild trigger: crisp hand-grip pixel-mask revision.

# Rebuild trigger for clean two-grip pixel masks.

# Rebuild trigger: inspect the exact bow-grip source contour at enlarged scale.

# Rebuild trigger: larger wrist-connected bow grip contour.

# Rebuild trigger: inspect the violin-neck grip against the exact source pixels.
