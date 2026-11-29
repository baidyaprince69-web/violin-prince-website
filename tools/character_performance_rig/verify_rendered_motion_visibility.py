#!/usr/bin/env python3
"""Verify that each full-body animation scene visibly moves in its rendered MP4."""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops


SCENE_SAMPLES = [
    {
        "scene_id": "scene-idle",
        "sample_times": [0.8, 1.5],
        "roi_xyxy": [40, 75, 680, 1240],
        "description": "whole-body idle and balance",
    },
    {
        "scene_id": "scene-bow-cycle",
        "sample_times": [2.85, 3.45],
        "roi_xyxy": [150, 180, 700, 760],
        "description": "bow arm and instrument movement",
    },
    {
        "scene_id": "scene-head-turn",
        "sample_times": [5.7, 6.7],
        "roi_xyxy": [220, 70, 520, 430],
        "description": "head and neck rotation",
    },
    {
        "scene_id": "scene-hip-sway",
        "sample_times": [7.3, 8.45],
        "roi_xyxy": [130, 430, 600, 1030],
        "description": "pelvis and leg parent propagation",
    },
    {
        "scene_id": "scene-knee-bend",
        "sample_times": [9.7, 11.25],
        "roi_xyxy": [120, 650, 600, 1240],
        "description": "independent left and right knee flexion",
    },
]

DEFAULT_MIN_CHANGED_FRACTION = 0.0003
DEFAULT_PIXEL_DIFFERENCE_THRESHOLD = 18


def compare_roi_frames(
    first: Image.Image,
    second: Image.Image,
    roi_xyxy: list[int],
    *,
    pixel_difference_threshold: int = DEFAULT_PIXEL_DIFFERENCE_THRESHOLD,
) -> dict[str, Any]:
    """Compare two frames inside one body-part ROI."""
    if first.size != second.size:
        raise ValueError(f"Frame dimensions differ: {first.size} vs {second.size}")
    left, top, right, bottom = map(int, roi_xyxy)
    width, height = first.size
    if left < 0 or top < 0 or right <= left or bottom <= top or right > width or bottom > height:
        raise ValueError(f"ROI {roi_xyxy} is outside frame dimensions {first.size}")

    first_roi = first.crop((left, top, right, bottom)).convert("L")
    second_roi = second.crop((left, top, right, bottom)).convert("L")
    difference = ImageChops.difference(first_roi, second_roi)
    values = list(difference.getdata())
    total = max(1, len(values))
    changed = sum(1 for value in values if value >= int(pixel_difference_threshold))
    mean_difference = sum(values) / total
    return {
        "roi_xyxy": [left, top, right, bottom],
        "roi_pixels": total,
        "changed_pixels": changed,
        "changed_pixel_fraction": changed / total,
        "mean_absolute_difference": mean_difference,
        "pixel_difference_threshold": int(pixel_difference_threshold),
    }


def extract_frame(video_path: Path, timestamp: float, output_path: Path) -> None:
    """Extract one full-size MP4 frame using FFmpeg."""
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{float(timestamp):.4f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        str(output_path),
    ]
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0 or not output_path.is_file():
        raise RuntimeError(
            "FFmpeg could not extract frame at "
            f"{timestamp:.3f}s: {completed.stderr[-1200:]}"
        )


def verify_video(
    video_path: Path,
    *,
    min_changed_fraction: float = DEFAULT_MIN_CHANGED_FRACTION,
    pixel_difference_threshold: int = DEFAULT_PIXEL_DIFFERENCE_THRESHOLD,
) -> dict[str, Any]:
    video_path = video_path.resolve(strict=True)
    if not 0 < float(min_changed_fraction) < 1:
        raise ValueError("min_changed_fraction must be between 0 and 1.")

    scenes = []
    with tempfile.TemporaryDirectory(prefix="vp-motion-visibility-") as folder:
        temp = Path(folder)
        for index, scene in enumerate(SCENE_SAMPLES):
            first_time, second_time = scene["sample_times"]
            first_path = temp / f"{index}-first.png"
            second_path = temp / f"{index}-second.png"
            extract_frame(video_path, first_time, first_path)
            extract_frame(video_path, second_time, second_path)
            with Image.open(first_path) as first_opened, Image.open(second_path) as second_opened:
                first = first_opened.convert("RGB")
                second = second_opened.convert("RGB")
                metrics = compare_roi_frames(
                    first,
                    second,
                    scene["roi_xyxy"],
                    pixel_difference_threshold=pixel_difference_threshold,
                )
            passed = metrics["changed_pixel_fraction"] >= float(min_changed_fraction)
            scenes.append({
                "scene_id": scene["scene_id"],
                "description": scene["description"],
                "sample_times_seconds": [first_time, second_time],
                "min_changed_pixel_fraction": float(min_changed_fraction),
                "passed": passed,
                **metrics,
            })

    failed = [item["scene_id"] for item in scenes if not item["passed"]]
    return {
        "status": "PASSED_VISIBLE_MOTION_CHECK" if not failed else "FAILED_VISIBLE_MOTION_CHECK",
        "source_video": video_path.name,
        "frame_size": [720, 1280],
        "method": (
            "Compare grayscale pixel changes in a scene-specific character ROI "
            "between two interior frames, avoiding scene-transition/title regions."
        ),
        "min_changed_pixel_fraction": float(min_changed_fraction),
        "pixel_difference_threshold": int(pixel_difference_threshold),
        "scene_count": len(scenes),
        "passed_scene_count": len(scenes) - len(failed),
        "failed_scenes": failed,
        "production_approved": False,
        "scenes": scenes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--min-changed-fraction",
        type=float,
        default=DEFAULT_MIN_CHANGED_FRACTION,
    )
    parser.add_argument(
        "--pixel-difference-threshold",
        type=int,
        default=DEFAULT_PIXEL_DIFFERENCE_THRESHOLD,
    )
    args = parser.parse_args()

    report = verify_video(
        args.video,
        min_changed_fraction=args.min_changed_fraction,
        pixel_difference_threshold=args.pixel_difference_threshold,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "passed_scene_count": report["passed_scene_count"],
        "scene_count": report["scene_count"],
        "failed_scenes": report["failed_scenes"],
        "output": str(args.output),
    }, indent=2))
    if report["status"] != "PASSED_VISIBLE_MOTION_CHECK":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
