#!/usr/bin/env python3
"""Build an isolated static assembly candidate from approved transparent cutouts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LAYOUT = ROOT / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/assembly-layout.json"
DEFAULT_OUT = ROOT / "autopilot/engine/assets/characters/violin-prince-performance-rig-review/assembly-preview"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fit_layer(source: Image.Image, box: list[int], rotation: float, stretch: bool = False, crop_box: list[int] | None = None) -> Image.Image:
    x, y, target_w, target_h = map(int, box)
    crop = source.convert("RGBA")
    if crop_box is not None:
        left, top, right, bottom = map(int, crop_box)
        if left < 0 or top < 0 or right <= left or bottom <= top or right > crop.width or bottom > crop.height:
            raise ValueError(f"Invalid source crop box {crop_box} for image size {crop.size}")
        crop = crop.crop((left, top, right, bottom))
    alpha_box = crop.getchannel("A").getbbox()
    if alpha_box:
        crop = crop.crop(alpha_box)
    if rotation:
        crop = crop.rotate(float(rotation), resample=Image.Resampling.BICUBIC, expand=True)
    if stretch:
        return crop.resize((target_w, target_h), Image.Resampling.LANCZOS)
    scale = min(target_w / max(1, crop.width), target_h / max(1, crop.height))
    width = max(1, round(crop.width * scale))
    height = max(1, round(crop.height * scale))
    return crop.resize((width, height), Image.Resampling.LANCZOS)


def checkerboard(size: tuple[int,int], tile: int = 24) -> Image.Image:
    width, height = size
    canvas = Image.new("RGB", size, (226, 226, 226))
    draw = ImageDraw.Draw(canvas)
    for y in range(0, height, tile):
        for x in range(0, width, tile):
            if ((x // tile) + (y // tile)) % 2:
                draw.rectangle((x, y, x + tile - 1, y + tile - 1), fill=(194,194,194))
    return canvas


def font(size: int):
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def build(layout_path: Path, out_dir: Path) -> dict:
    layout = read_json(layout_path)
    width = int(layout["canvas"]["width"])
    height = int(layout["canvas"]["height"])
    repo_root = ROOT
    cutout_root = repo_root / layout["cutout_root"]
    reference_path = repo_root / layout["reference"]
    reference = Image.open(reference_path).convert("RGBA")
    if reference.size != (width, height):
        reference = reference.resize((width, height), Image.Resampling.LANCZOS)

    assembly = Image.new("RGBA", (width, height), (0,0,0,0))
    records = []
    for placement in sorted(layout["placements"], key=lambda item: int(item["z"])):
        path = (cutout_root / placement["file"]).resolve()
        if cutout_root.resolve() not in path.parents or not path.is_file():
            raise FileNotFoundError(f"Missing or unsafe cutout: {placement['file']}")
        source = Image.open(path).convert("RGBA")
        if source.getchannel("A").getbbox() is None:
            raise ValueError(f"Cutout is fully transparent: {placement['file']}")
        fitted = fit_layer(
            source,
            placement["box"],
            placement.get("rotation", 0),
            placement.get("stretch", False),
            placement.get("crop_box"),
        )
        x, y, target_w, target_h = map(int, placement["box"])
        px = x + (target_w - fitted.width) // 2
        py = y + (target_h - fitted.height) // 2
        assembly.alpha_composite(fitted, (px, py))
        records.append({
            "id": placement["id"],
            "file": placement["file"],
            "target_box": [x,y,target_w,target_h],
            "actual_composited_box": [px,py,fitted.width,fitted.height],
            "rotation_degrees": float(placement.get("rotation",0)),
            "stretched_to_target_box": bool(placement.get("stretch", False)),
            "z": int(placement["z"]),
            "note": placement.get("note",""),
            "source_dimensions": list(source.size),
            "source_crop_box": placement.get("crop_box"),
        })

    out_dir.mkdir(parents=True, exist_ok=True)
    assembled_path = out_dir / "assembled_full_body_candidate.png"
    assembly.save(assembled_path, "PNG", optimize=True)

    # Candidate on checkerboard, with no reference pixels mixed into the artwork.
    transparent_view = checkerboard((width,height)).convert("RGBA")
    transparent_view.alpha_composite(assembly)
    transparent_view.convert("RGB").save(out_dir / "assembled_full_body_checkerboard.png", "PNG", optimize=True)

    # Reference alignment overlay: reference remains visibly identifiable under
    # the new cutout assembly. This is diagnostic, never a final character plate.
    reference_overlay = reference.copy()
    faded = Image.new("RGBA", reference.size, (25, 30, 38, 0))
    faded.putalpha(Image.new("L", reference.size, 105))
    reference_overlay.alpha_composite(faded)
    reference_overlay.alpha_composite(assembly)
    reference_overlay.save(out_dir / "reference_alignment_overlay.png", "PNG", optimize=True)

    # Side-by-side inspection board.
    board = Image.new("RGB", (width * 2, height + 76), (18, 22, 30))
    left = reference.convert("RGB")
    right = checkerboard((width,height)).convert("RGBA")
    right.alpha_composite(assembly)
    board.paste(left, (0, 48))
    board.paste(right.convert("RGB"), (width, 48))
    draw = ImageDraw.Draw(board)
    draw.text((24, 14), "REFERENCE POSE — POSITION GUIDE ONLY", font=font(20), fill=(245,245,245))
    draw.text((width + 24, 14), "CUTOUT ASSEMBLY — MANUAL CANDIDATE", font=font(20), fill=(245,245,245))
    board.save(out_dir / "assembly_comparison_board.png", "PNG", optimize=True)

    report = {
        "status": "ASSEMBLED_CANDIDATE_NEEDS_HUMAN_VISUAL_REVIEW",
        "production_approved": False,
        "publishing": "disabled",
        "layout_source": str(layout_path.relative_to(repo_root)),
        "pixel_source_policy": "Only approved Gemini cutout PNGs contribute new artwork; MAIN MAIN is a positional reference/diagnostic overlay only.",
        "canvas": {"width":width,"height":height},
        "placed_layer_count": len(records),
        "layers": records,
        "known_risks": layout.get("known_risks",[]),
        "review_questions": [
            "Does the overall silhouette and proportion match the reference?",
            "Are the arms on the correct sides and attached naturally at shoulders/elbows/wrists?",
            "Is the violin assembled in the right orientation without duplicated neck/scroll?",
            "Does the bow pass through the approved grip naturally?",
            "Are there visible gaps, doubled limbs or stray background pixels?"
        ],
        "limitations": [
            "This is a static placement proof only.",
            "No pivot coordinates or animation constraints are inferred from these placements.",
            "The current Motion renderer still lacks leg/hip chains and prop attachment constraints."
        ],
    }
    (out_dir / "assembly-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return report


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout",default=str(DEFAULT_LAYOUT))
    parser.add_argument("--output",default=str(DEFAULT_OUT))
    args=parser.parse_args()
    report=build(Path(args.layout).resolve(),Path(args.output).resolve())
    print(json.dumps({
        "status":report["status"],
        "placed_layer_count":report["placed_layer_count"],
        "output":str(Path(args.output)),
        "production_approved":False
    },indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
