#!/usr/bin/env python3
"""Fail CI if the bowing violinist is not visibly moving across sampled frames."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots-dir", type=Path, required=True)
    parser.add_argument("--layout", type=Path, default=Path("layout.json"))
    args = parser.parse_args()
    frames = sorted(args.snapshots_dir.glob("frame-*.png"))
    if len(frames) < 6:
        raise SystemExit(f"Expected at least six bow-motion frames; found {len(frames)}.")
    layout = json.loads(args.layout.read_text(encoding="utf-8"))
    actor = next((item for item in layout.get("actors", []) if item.get("gesture") == "bowing"), None)
    if actor is None:
        raise SystemExit("The composition has no musician using the bowing gesture.")

    x0 = max(0, round((actor["x"] - actor["width_fraction"] / 2) * 720))
    x1 = min(720, round((actor["x"] + actor["width_fraction"] / 2) * 720))
    y0 = max(0, round((actor["y"] - actor["height_fraction"] / 2) * 1280))
    y1 = min(1280, round((actor["y"] + actor["height_fraction"] / 2) * 1280))
    if x1 <= x0 or y1 <= y0:
        raise SystemExit("The violinist review box has invalid dimensions.")

    arrays = [np.asarray(Image.open(path).convert("RGB"))[y0:y1, x0:x1] for path in frames]
    baseline = arrays[0].astype(np.int16)
    counts = []
    for path, frame in zip(frames[1:], arrays[1:]):
        delta = np.max(np.abs(frame.astype(np.int16) - baseline), axis=2)
        counts.append((path.name, int(np.count_nonzero(delta >= 10))))

    # A periodic sample can match the baseline once; three opposing samples must move.
    visible = [(name, count) for name, count in counts if count >= 900]
    if len(visible) < 3:
        detail = ", ".join(f"{name}={count}" for name, count in counts)
        raise SystemExit(
            "Bow motion was not visually strong enough "
            f"(need 3 samples with >=900 changed pixels; got {detail})."
        )
    print(
        f"Bow motion visual check passed in the {x1-x0}x{y1-y0} violinist region: "
        + ", ".join(f"{name}:{count}" for name, count in visible)
    )


if __name__ == "__main__":
    main()
