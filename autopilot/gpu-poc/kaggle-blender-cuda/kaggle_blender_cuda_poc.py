#!/usr/bin/env python3
"""Isolated Kaggle Blender Cycles CPU-vs-CUDA proof of concept."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import Any

BLENDER_VERSION = "5.2.5"
ARCHIVE = f"blender-{BLENDER_VERSION}-linux-x64.tar.xz"
BASE_URL = "https://download.blender.org/release/Blender5.2"
ARCHIVE_URL = f"{BASE_URL}/{ARCHIVE}"
CHECKSUM_URL = f"{BASE_URL}/blender-{BLENDER_VERSION}.sha256"
FRAMES = [1, 12, 24]
SCENE_SCRIPT = Path(__file__).resolve().parent / "blender_scene.py"


class PocError(RuntimeError):
    """A benchmark stage failed or produced unverifiable output."""


def download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ViolinPrince-Blender-POC/1.0"})
    temporary = target.with_suffix(target.suffix + ".part")
    try:
        with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output, length=4 * 1024 * 1024)
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def get_official_checksum(text: str) -> str:
    for line in text.splitlines():
        if ARCHIVE in line:
            matches = re.findall(r"(?i)\b[0-9a-f]{64}\b", line)
            if matches:
                return matches[0].lower()
    raise PocError(f"Official checksum file does not list {ARCHIVE}.")


def safe_extract(archive: Path, destination: Path) -> None:
    root = destination.resolve()
    with tarfile.open(archive, "r:xz") as tar:
        for member in tar.getmembers():
            target = (root / member.name).resolve()
            if target != root and root not in target.parents:
                raise PocError(f"Unsafe path in Blender archive: {member.name}")
        tar.extractall(destination)


def ensure_blender(work: Path) -> tuple[Path, dict[str, Any]]:
    install = work / "blender-install"
    archive_path = work / ARCHIVE
    checksum_path = work / f"blender-{BLENDER_VERSION}.sha256"
    install.mkdir(parents=True, exist_ok=True)
    if not checksum_path.exists():
        download(CHECKSUM_URL, checksum_path)
    expected = get_official_checksum(checksum_path.read_text(encoding="utf-8", errors="replace"))
    downloaded = False
    if not archive_path.exists() or sha256(archive_path) != expected:
        archive_path.unlink(missing_ok=True)
        download(ARCHIVE_URL, archive_path)
        downloaded = True
    actual = sha256(archive_path)
    if actual != expected:
        raise PocError("Blender archive SHA-256 verification failed; extraction stopped.")
    binary = install / f"blender-{BLENDER_VERSION}-linux-x64" / "blender"
    extracted = False
    if not binary.is_file():
        safe_extract(archive_path, install)
        extracted = True
    if not binary.is_file():
        raise PocError("Blender executable was not found after extracting the official archive.")
    binary.chmod(binary.stat().st_mode | 0o111)
    version = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=60)
    if version.returncode or f"Blender {BLENDER_VERSION}" not in version.stdout:
        raise PocError("Downloaded Blender binary did not report the pinned version.")
    return binary, {
        "version": BLENDER_VERSION,
        "archive": ARCHIVE,
        "archive_sha256": actual,
        "checksum_verified": True,
        "downloaded_this_run": downloaded,
        "extracted_this_run": extracted,
    }


def run_logged(command: list[str], log_path: Path, timeout: int) -> float:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run(
            command, stdout=log, stderr=subprocess.STDOUT, text=True,
            timeout=timeout, check=False,
        )
    elapsed = time.perf_counter() - started
    if result.returncode:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-4500:]
        raise PocError(f"Command failed ({result.returncode}): {Path(command[0]).name}\n{tail}")
    return elapsed


def gpu_inventory() -> str:
    result = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=30)
    if result.returncode or not result.stdout.strip():
        raise PocError("nvidia-smi did not report an NVIDIA GPU; this is not a GPU benchmark session.")
    return result.stdout.strip()


def load_metrics(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PocError(f"Missing or invalid Blender metrics file: {path}") from exc
    if data.get("status") != "passed" or not data.get("frame_results"):
        raise PocError(f"Blender render metrics did not pass: {path}")
    return data


def compare_images(cpu_dir: Path, cuda_dir: Path, output_dir: Path) -> list[dict[str, Any]]:
    try:
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise PocError("The Kaggle runtime must provide Pillow and NumPy for image comparison.") from exc

    rows = []
    contact = Image.new("RGB", (840, 3 * (747 + 34)), (10, 16, 27))
    draw = ImageDraw.Draw(contact)
    font = ImageFont.load_default()
    for row, frame in enumerate(FRAMES):
        name = f"frame_{frame:04d}.png"
        cpu_path, cuda_path = cpu_dir / name, cuda_dir / name
        if not cpu_path.is_file() or not cuda_path.is_file():
            raise PocError(f"Missing CPU/CUDA image pair for frame {frame}.")
        cpu = Image.open(cpu_path).convert("RGB")
        cuda = Image.open(cuda_path).convert("RGB")
        if cpu.size != cuda.size:
            raise PocError(f"CPU/CUDA image dimensions differ for frame {frame}.")
        diff = np.abs(np.asarray(cpu, dtype=np.int16) - np.asarray(cuda, dtype=np.int16))
        mae = float(diff.mean())
        mse = float(np.square(diff, dtype=np.float64).mean())
        psnr = 99.0 if mse == 0 else float(20 * np.log10(255.0 / np.sqrt(mse)))
        rows.append({
            "frame": frame,
            "width": cpu.width,
            "height": cpu.height,
            "mean_absolute_channel_difference": round(mae, 5),
            "max_absolute_channel_difference": int(diff.max()),
            "psnr_db": round(psnr, 3),
            "cpu_sha256": sha256(cpu_path),
            "cuda_sha256": sha256(cuda_path),
        })
        y = row * (747 + 34)
        draw.text((10, y + 10), f"CPU render | frame {frame}", fill=(245, 245, 245), font=font)
        draw.text((430, y + 10), f"CUDA render | frame {frame}", fill=(245, 205, 130), font=font)
        cpu.thumbnail((420, 747), Image.Resampling.LANCZOS)
        cuda.thumbnail((420, 747), Image.Resampling.LANCZOS)
        contact.paste(cpu, (0, y + 34))
        contact.paste(cuda, (420, y + 34))
    contact.save(output_dir / "cpu-vs-cuda-contact-sheet.jpg", quality=88)
    return rows


def main() -> int:
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise PocError("This POC requires Kaggle's Linux x86_64 runtime.")
    if not SCENE_SCRIPT.is_file():
        raise PocError(f"Blender scene script is missing: {SCENE_SCRIPT}")

    work = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()
    output = work / "violin-prince-blender-cuda-poc"
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "benchmark-report.json"
    report: dict[str, Any] = {
        "schema_version": 1,
        "project": "Violin Prince Blender CUDA proof of concept",
        "status": "running",
        "production_integration": False,
        "publishing_enabled": False,
        "visual_review_required": True,
        "runtime": {"platform": platform.platform(), "python": platform.python_version(), "cpu_count": os.cpu_count()},
        "frames": FRAMES,
    }
    try:
        report["runtime"]["nvidia_smi"] = gpu_inventory()
        blender, blender_info = ensure_blender(work)
        report["blender"] = blender_info
        blend_file = output / "violin-studio-poc.blend"
        build_seconds = run_logged(
            [str(blender), "--background", "--factory-startup", "--threads", "4",
             "--python", str(SCENE_SCRIPT), "--", "--mode", "build", "--blend-out", str(blend_file)],
            output / "blender-build.log", 600,
        )
        if not blend_file.is_file() or blend_file.stat().st_size < 100_000:
            raise PocError("Blender did not create a valid .blend scene.")
        report["scene"] = {
            "blend_file": blend_file.name,
            "blend_size_bytes": blend_file.stat().st_size,
            "resolution": [480, 854],
            "engine": "Cycles",
            "samples": 48,
            "frames": FRAMES,
            "build_seconds": round(build_seconds, 3),
        }

        shared = [
            str(blender), "--background", str(blend_file), "--threads", "4",
            "--python", str(SCENE_SCRIPT), "--", "--mode", "render",
        ]
        cpu_dir, cuda_dir = output / "cpu", output / "cuda"
        cpu_seconds = run_logged(
            shared + ["--device", "CPU", "--output-dir", str(cpu_dir), "--frames", ",".join(map(str, FRAMES))],
            output / "blender-cpu-render.log", 5400,
        )
        cpu_metrics = load_metrics(cpu_dir / "render-metrics.json")
        cuda_seconds = run_logged(
            shared + ["--device", "CUDA", "--output-dir", str(cuda_dir), "--frames", ",".join(map(str, FRAMES))],
            output / "blender-cuda-render.log", 5400,
        )
        cuda_metrics = load_metrics(cuda_dir / "render-metrics.json")
        if not cuda_metrics.get("device", {}).get("active_cuda_devices"):
            raise PocError("CUDA render completed without Blender reporting an active CUDA device.")

        image_comparison = compare_images(cpu_dir, cuda_dir, output)
        cpu_render = float(cpu_metrics["render_seconds"])
        cuda_render = float(cuda_metrics["render_seconds"])
        speedup = cpu_render / cuda_render if cuda_render > 0 else None
        report["cpu"] = {"wall_seconds_including_startup": round(cpu_seconds, 3), **cpu_metrics}
        report["cuda"] = {"wall_seconds_including_startup": round(cuda_seconds, 3), **cuda_metrics}
        report["image_comparison"] = image_comparison
        report["performance"] = {
            "cpu_render_seconds_excluding_startup": round(cpu_render, 3),
            "cuda_render_seconds_excluding_startup": round(cuda_render, 3),
            "cpu_wall_seconds_including_startup": round(cpu_seconds, 3),
            "cuda_wall_seconds_including_startup": round(cuda_seconds, 3),
            "cuda_speedup_vs_kaggle_cpu": round(speedup, 3) if speedup is not None else None,
            "cuda_faster": bool(speedup is not None and speedup > 1.0),
            "interpretation": (
                "CUDA was faster for this scene on this session."
                if speedup is not None and speedup > 1.0
                else "CUDA was not faster for this small scene; no GPU speedup should be assumed."
            ),
        }
        report["status"] = "passed"
        report["outputs"] = [
            "benchmark-report.json", "cpu-vs-cuda-contact-sheet.jpg", "violin-studio-poc.blend",
            "cpu/frame_0001.png", "cpu/frame_0012.png", "cpu/frame_0024.png",
            "cuda/frame_0001.png", "cuda/frame_0012.png", "cuda/frame_0024.png",
        ]
        report["visual_review_required"] = True
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"BLENDER CUDA POC FAILED: {exc}", file=sys.stderr)
        raise
