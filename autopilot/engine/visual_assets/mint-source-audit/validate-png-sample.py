from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root = Path(sys.argv[1] if len(sys.argv) > 1 else "audit-output/assets").resolve()
manifest_path = root / "asset-manifest.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
assets = manifest["assets"]
if not assets:
    raise SystemExit("No Mint assets were downloaded.")

cell_w, cell_h = 360, 390
columns = 3
rows = (len(assets) + columns - 1) // columns
sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), (24, 23, 22))
draw = ImageDraw.Draw(sheet)
font = ImageFont.load_default()
results = []

for index, asset in enumerate(assets):
    path = root / asset["file"]
    actual_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_sha256 != asset.get("sha256"):
        raise SystemExit(f"{asset['slug']}: SHA-256 does not match the downloaded manifest")
    with Image.open(path) as source:
        source.verify()
    with Image.open(path) as source:
        if source.format != "PNG":
            raise SystemExit(f"{asset['slug']}: not a PNG ({source.format})")
        if source.size != (1200, 1200):
            raise SystemExit(f"{asset['slug']}: wrong dimensions {source.size}")
        rgba = source.convert("RGBA")
        alpha = rgba.getchannel("A")
        alpha_min, alpha_max = alpha.getextrema()
        alpha_bbox = alpha.getbbox()
        if alpha_min != 0 or alpha_max != 255:
            raise SystemExit(f"{asset['slug']}: alpha extrema are {alpha.getextrema()}, expected (0, 255)")
        if alpha_bbox is None:
            raise SystemExit(f"{asset['slug']}: alpha channel contains no visible pixels")
        transparent_pixels = sum(1 for value in alpha.getdata() if value == 0)
        if transparent_pixels == 0:
            raise SystemExit(f"{asset['slug']}: no fully transparent pixels found")

        x = (index % columns) * cell_w
        y = (index // columns) * cell_h
        draw.rectangle((x, y, x + cell_w - 1, y + cell_h - 1), fill=(35, 33, 31))
        preview_box = Image.new("RGBA", (320, 320), (0, 0, 0, 0))
        rgba.thumbnail((300, 300), Image.Resampling.LANCZOS)
        preview_box.alpha_composite(rgba, ((320 - rgba.width) // 2, (320 - rgba.height) // 2))

        checker = Image.new("RGB", (320, 320), (56, 53, 50))
        checker_draw = ImageDraw.Draw(checker)
        step = 20
        for cy in range(0, 320, step):
            for cx in range(0, 320, step):
                if (cx // step + cy // step) % 2:
                    checker_draw.rectangle((cx, cy, cx + step - 1, cy + step - 1), fill=(78, 74, 70))
        composite = Image.alpha_composite(checker.convert("RGBA"), preview_box).convert("RGB")
        sheet.paste(composite, (x + 20, y + 12))
        draw.text((x + 20, y + 340), asset["slug"].replace("-", " ").title(), font=font, fill=(240, 235, 226))
        draw.text((x + 20, y + 358), f"alpha: {transparent_pixels:,} transparent px", font=font, fill=(190, 185, 176))

        results.append({
            "slug": asset["slug"],
            "sha256": actual_sha256,
            "mode": source.mode,
            "size": list(source.size),
            "alpha_min": alpha_min,
            "alpha_max": alpha_max,
            "transparent_pixels": transparent_pixels,
            "visible_bbox": list(alpha_bbox),
            "validation": "passed",
        })

contact_sheet = root / "mint-instrument-contact-sheet.png"
sheet.save(contact_sheet, format="PNG")
report = {
    "status": "passed",
    "assets_checked": len(results),
    "checks": ["PNG format", "1200x1200 dimensions", "RGBA/alpha channel", "fully transparent pixels", "visible foreground bounds"],
    "assets": results,
    "contact_sheet": contact_sheet.name,
}
(root / "binary-validation-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2))
