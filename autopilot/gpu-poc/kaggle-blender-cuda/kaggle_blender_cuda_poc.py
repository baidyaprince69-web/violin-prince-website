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
BLENDER_SCENE_SOURCE = "\"\"\"Build and render a small stylised violin scene for the Kaggle GPU benchmark.\"\"\"\nfrom __future__ import annotations\n\nimport argparse\nimport hashlib\nimport json\nimport math\nimport sys\nimport time\nfrom pathlib import Path\n\nimport bpy\nfrom mathutils import Vector\n\nRESOLUTION = (480, 854)\nSAMPLES = 48\n\n\ndef arguments():\n    if \"--\" not in sys.argv:\n        raise RuntimeError(\"Expected Blender arguments after --.\")\n    parser = argparse.ArgumentParser()\n    parser.add_argument(\"--mode\", choices=(\"build\", \"render\"), required=True)\n    parser.add_argument(\"--blend-out\")\n    parser.add_argument(\"--device\", choices=(\"CPU\", \"CUDA\"))\n    parser.add_argument(\"--output-dir\")\n    parser.add_argument(\"--frames\", default=\"1,12,24\")\n    return parser.parse_args(sys.argv[sys.argv.index(\"--\") + 1:])\n\n\ndef material(name, color, metallic=0.0, roughness=0.4, emission=0.0):\n    item = bpy.data.materials.new(name)\n    item.diffuse_color = (*color, 1.0)\n    item.use_nodes = True\n    shader = item.node_tree.nodes.get(\"Principled BSDF\")\n    shader.inputs[\"Base Color\"].default_value = (*color, 1.0)\n    shader.inputs[\"Metallic\"].default_value = metallic\n    shader.inputs[\"Roughness\"].default_value = roughness\n    if emission > 0:\n        if \"Emission Color\" in shader.inputs:\n            shader.inputs[\"Emission Color\"].default_value = (*color, 1.0)\n            shader.inputs[\"Emission Strength\"].default_value = emission\n    return item\n\n\ndef sphere(name, location, scale, surface):\n    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, location=location)\n    item = bpy.context.object\n    item.name = name\n    item.scale = scale\n    item.data.materials.append(surface)\n    for face in item.data.polygons:\n        face.use_smooth = True\n    return item\n\n\ndef bevelled_cube(name, location, dimensions, surface, bevel=0.04):\n    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)\n    item = bpy.context.object\n    item.name = name\n    item.dimensions = dimensions\n    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)\n    edge = item.modifiers.new(\"Soft crafted edges\", \"BEVEL\")\n    edge.width = bevel\n    edge.segments = 3\n    item.modifiers.new(\"Weighted corner normals\", \"WEIGHTED_NORMAL\")\n    item.data.materials.append(surface)\n    return item\n\n\ndef curve(name, points, surface, thickness=0.012):\n    data = bpy.data.curves.new(name, \"CURVE\")\n    data.dimensions = \"3D\"\n    data.resolution_u = 12\n    data.bevel_depth = thickness\n    data.bevel_resolution = 3\n    spline = data.splines.new(\"POLY\")\n    spline.points.add(len(points) - 1)\n    for point, coordinate in zip(spline.points, points):\n        point.co = (*coordinate, 1.0)\n    item = bpy.data.objects.new(name, data)\n    bpy.context.collection.objects.link(item)\n    item.data.materials.append(surface)\n    return item\n\n\ndef cylinder_between(name, start, end, radius, surface):\n    first, last = Vector(start), Vector(end)\n    direction = last - first\n    bpy.ops.mesh.primitive_cylinder_add(\n        vertices=24, radius=radius, depth=direction.length, location=(first + last) * 0.5\n    )\n    item = bpy.context.object\n    item.name = name\n    item.rotation_euler = direction.to_track_quat(\"Z\", \"Y\").to_euler()\n    item.data.materials.append(surface)\n    return item\n\n\ndef area_light(name, location, target, power, color, size):\n    bpy.ops.object.light_add(type=\"AREA\", location=location)\n    light = bpy.context.object\n    light.name = name\n    light.data.energy = power\n    light.data.color = color\n    light.data.shape = \"DISK\"\n    light.data.size = size\n    light.rotation_euler = (Vector(target) - light.location).to_track_quat(\"-Z\", \"Y\").to_euler()\n\n\ndef build_scene(output_path: Path):\n    bpy.ops.object.select_all(action=\"SELECT\")\n    bpy.ops.object.delete(use_global=False)\n\n    maple = material(\"Amber maple\", (0.48, 0.16, 0.035), metallic=0.12, roughness=0.28)\n    ebony = material(\"Ebony fingerboard\", (0.025, 0.016, 0.012), roughness=0.24)\n    brass = material(\"Champagne brass\", (0.62, 0.34, 0.09), metallic=0.82, roughness=0.24)\n    silver = material(\"Silver strings\", (0.63, 0.72, 0.78), metallic=0.9, roughness=0.2)\n    shadow = material(\"F-hole darkness\", (0.006, 0.004, 0.003), roughness=0.8)\n    midnight = material(\"Midnight stage\", (0.015, 0.023, 0.043), metallic=0.35, roughness=0.3)\n    accent = material(\"Amber stage accent\", (0.85, 0.37, 0.09), metallic=0.2, roughness=0.25, emission=1.2)\n\n    root = bpy.data.objects.new(\"Turntable animation root\", None)\n    bpy.context.collection.objects.link(root)\n    instrument = [\n        sphere(\"Violin lower bout\", (0, 0, 1.18), (0.78, 0.19, 0.90), maple),\n        sphere(\"Violin upper bout\", (0, 0, 2.18), (0.66, 0.18, 0.67), maple),\n        sphere(\"Violin waist\", (0, -0.006, 1.66), (0.455, 0.185, 0.64), maple),\n        bevelled_cube(\"Violin neck\", (0, 0.02, 3.13), (0.19, 0.16, 1.5), ebony),\n        bevelled_cube(\"Ebony fingerboard\", (0, -0.105, 3.10), (0.235, 0.075, 1.55), ebony),\n        sphere(\"Violin scroll\", (0, 0.02, 4.02), (0.19, 0.16, 0.25), maple),\n        cylinder_between(\"Pegbox cap\", (0, -0.06, 4.0), (0, -0.06, 4.17), 0.105, ebony),\n    ]\n\n    for side in (-1, 1):\n        for z in (3.58, 3.78):\n            instrument.append(cylinder_between(\n                \"Tuning peg\", (side * 0.08, 0.0, z), (side * 0.34, 0.0, z), 0.045, brass\n            ))\n\n    instrument.extend([\n        bevelled_cube(\"Tailpiece\", (0, -0.205, 0.53), (0.22, 0.08, 0.62), ebony),\n        bevelled_cube(\"Bridge\", (0, -0.235, 1.55), (0.48, 0.07, 0.19), brass, 0.025),\n        sphere(\"Fine tuner\", (0, -0.27, 0.31), (0.08, 0.035, 0.11), brass),\n        curve(\"Bow stick\", [(0.98, -0.38, 0.55), (1.12, -0.39, 2.0), (1.34, -0.38, 3.75)], brass, 0.028),\n        curve(\"Bow hair\", [(0.91, -0.40, 0.52), (1.05, -0.405, 2.0), (1.27, -0.40, 3.78)], silver, 0.009),\n    ])\n\n    for index, x in enumerate((-0.075, -0.025, 0.025, 0.075), start=1):\n        instrument.append(curve(\n            f\"Violin string {index}\",\n            [(x * 0.82, -0.26, 0.33), (x, -0.285, 1.55), (x * 0.94, -0.17, 3.77)],\n            silver, 0.006,\n        ))\n\n    for side in (-1, 1):\n        x = side * 0.36\n        instrument.append(curve(\n            \"Carved f-hole\",\n            [(x, -0.185, 1.35), (x + side * 0.035, -0.195, 1.47),\n             (x - side * 0.025, -0.205, 1.63), (x + side * 0.035, -0.195, 1.78),\n             (x, -0.185, 1.93)],\n            shadow, 0.026,\n        ))\n\n    for item in instrument:\n        item.parent = root\n    root.rotation_euler.z = math.radians(-5)\n    root.keyframe_insert(data_path=\"rotation_euler\", frame=1)\n    root.rotation_euler.z = math.radians(5)\n    root.keyframe_insert(data_path=\"rotation_euler\", frame=24)\n    bpy.ops.mesh.primitive_cylinder_add(\n        vertices=96, radius=1.28, depth=0.18, location=(0, 0, 0.16)\n    )\n    pedestal = bpy.context.object\n    pedestal.name = \"Circular studio pedestal\"\n    pedestal.data.materials.append(midnight)\n    bevel = pedestal.modifiers.new(\"Machined pedestal rim\", \"BEVEL\")\n    bevel.width = 0.055\n    bevel.segments = 4\n    pedestal.modifiers.new(\"Pedestal normals\", \"WEIGHTED_NORMAL\")\n\n    bpy.ops.mesh.primitive_torus_add(\n        major_radius=1.19, minor_radius=0.025, major_segments=96, minor_segments=12,\n        location=(0, 0, 0.255),\n    )\n    bpy.context.object.name = \"Illuminated pedestal ring\"\n    bpy.context.object.data.materials.append(accent)\n\n    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, 0.055))\n    bpy.context.object.name = \"Studio floor\"\n    bpy.context.object.data.materials.append(midnight)\n\n    bpy.ops.object.camera_add(location=(2.5, -10.8, 4.45))\n    camera = bpy.context.object\n    camera.name = \"Portrait studio camera\"\n    camera.rotation_euler = (Vector((0, 0, 2.12)) - camera.location).to_track_quat(\"-Z\", \"Y\").to_euler()\n    camera.data.lens = 58\n    bpy.context.scene.camera = camera\n\n    area_light(\"Warm key\", (4.5, -5.5, 6.4), (0, 0, 2.0), 1050, (1.0, 0.68, 0.39), 5.0)\n    area_light(\"Cool fill\", (-4.5, -3.0, 3.6), (0, 0, 2.0), 750, (0.35, 0.58, 1.0), 4.0)\n    area_light(\"Golden rim\", (1.0, 3.4, 5.0), (0, 0, 2.2), 1200, (1.0, 0.36, 0.12), 3.0)\n\n    world = bpy.data.worlds.new(\"Midnight studio world\")\n    bpy.context.scene.world = world\n    world.use_nodes = True\n    world.node_tree.nodes[\"Background\"].inputs[\"Color\"].default_value = (0.012, 0.018, 0.035, 1.0)\n    world.node_tree.nodes[\"Background\"].inputs[\"Strength\"].default_value = 0.28\n\n    scene = bpy.context.scene\n    scene.render.engine = \"CYCLES\"\n    scene.cycles.samples = SAMPLES\n    scene.cycles.use_denoising = False\n    scene.cycles.use_adaptive_sampling = False\n    scene.cycles.seed = 42\n    scene.cycles.max_bounces = 4\n    scene.cycles.diffuse_bounces = 2\n    scene.cycles.glossy_bounces = 2\n    scene.cycles.transmission_bounces = 2\n    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION\n    scene.render.resolution_percentage = 100\n    scene.render.image_settings.file_format = \"PNG\"\n    scene.render.image_settings.color_mode = \"RGBA\"\n    scene.render.fps = 24\n    scene.frame_start = 1\n    scene.frame_end = 24\n    scene.view_settings.view_transform = \"AgX\"\n    scene.render.filepath = \"//benchmark-frame-\"\n    scene.render.threads_mode = \"FIXED\"\n    scene.render.threads = 4\n    output_path.parent.mkdir(parents=True, exist_ok=True)\n    bpy.ops.wm.save_as_mainfile(filepath=str(output_path))\n\n\ndef configure_device(mode):\n    scene = bpy.context.scene\n    preferences = bpy.context.preferences.addons[\"cycles\"].preferences\n    if mode == \"CPU\":\n        scene.cycles.device = \"CPU\"\n        return {\"requested\": \"CPU\", \"backend\": \"CPU\", \"active_cuda_devices\": []}\n\n    preferences.compute_device_type = \"CUDA\"\n    preferences.get_devices()\n    active = []\n    for device in preferences.devices:\n        device.use = device.type == \"CUDA\"\n        if device.use:\n            active.append({\"name\": device.name, \"type\": device.type})\n    if not active:\n        raise RuntimeError(\n            \"No CUDA device was detected by Blender. CPU fallback is deliberately disabled.\"\n        )\n    scene.cycles.device = \"GPU\"\n    return {\"requested\": \"CUDA\", \"backend\": \"CUDA\", \"active_cuda_devices\": active}\n\n\ndef render(mode, output_dir, frames):\n    scene = bpy.context.scene\n    scene.render.engine = \"CYCLES\"\n    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION\n    scene.render.resolution_percentage = 100\n    scene.cycles.samples = SAMPLES\n    scene.cycles.seed = 42\n    scene.cycles.use_animated_seed = False\n    scene.cycles.use_denoising = False\n    scene.cycles.use_adaptive_sampling = False\n    scene.render.threads_mode = \"FIXED\"\n    scene.render.threads = 4\n    scene.render.image_settings.file_format = \"PNG\"\n    scene.render.image_settings.color_mode = \"RGBA\"\n    scene.render.image_settings.color_depth = \"8\"\n    scene.render.image_settings.compression = 15\n    device_info = configure_device(mode)\n    output_dir.mkdir(parents=True, exist_ok=True)\n\n    warmup_seconds = 0.0\n    if mode == \"CUDA\":\n        old_size, old_samples = scene.render.resolution_percentage, scene.cycles.samples\n        scene.render.resolution_percentage, scene.cycles.samples = 10, 4\n        scene.frame_set(frames[0])\n        started = time.perf_counter()\n        bpy.ops.render.render(write_still=False)\n        warmup_seconds = time.perf_counter() - started\n        scene.render.resolution_percentage, scene.cycles.samples = old_size, old_samples\n\n    results = []\n    total_started = time.perf_counter()\n    for frame in frames:\n        scene.frame_set(frame)\n        destination = output_dir / f\"frame_{frame:04d}.png\"\n        scene.render.filepath = str(destination.with_suffix(\"\"))\n        started = time.perf_counter()\n        bpy.ops.render.render(write_still=True)\n        elapsed = time.perf_counter() - started\n        if not destination.is_file() or destination.stat().st_size < 4096:\n            raise RuntimeError(f\"Render output missing or too small: {destination}\")\n        digest = hashlib.sha256(destination.read_bytes()).hexdigest()\n        results.append({\n            \"frame\": frame,\n            \"seconds\": round(elapsed, 4),\n            \"file\": destination.name,\n            \"size_bytes\": destination.stat().st_size,\n            \"sha256\": digest,\n        })\n    total = time.perf_counter() - total_started\n    report = {\n        \"status\": \"passed\",\n        \"blender_version\": bpy.app.version_string,\n        \"resolution\": list(RESOLUTION),\n        \"samples\": SAMPLES,\n        \"frame_numbers\": frames,\n        \"render_seconds\": round(total, 4),\n        \"gpu_warmup_seconds_not_included\": round(warmup_seconds, 4),\n        \"device\": device_info,\n        \"frame_results\": results,\n    }\n    (output_dir / \"render-metrics.json\").write_text(json.dumps(report, indent=2) + \"\\n\", encoding=\"utf-8\")\n\n\ndef main():\n    options = arguments()\n    if options.mode == \"build\":\n        if not options.blend_out:\n            raise RuntimeError(\"build mode requires --blend-out.\")\n        build_scene(Path(options.blend_out))\n        print(f\"SCENE_CREATED {options.blend_out}\")\n        return\n    if not options.device or not options.output_dir:\n        raise RuntimeError(\"render mode requires --device and --output-dir.\")\n    frames = [int(value) for value in options.frames.split(\",\") if value.strip()]\n    if not frames or any(frame < 1 or frame > 24 for frame in frames):\n        raise RuntimeError(\"Frames must be between 1 and 24.\")\n    render(options.device, Path(options.output_dir), frames)\n\n\nif __name__ == \"__main__\":\n    main()\n"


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
        mse = float((diff.astype(np.float64) ** 2).mean())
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
    work = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()
    output = work / "violin-prince-blender-cuda-poc"
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "benchmark-report.json"
    scene_script = output / "blender_scene.py"
    scene_script.write_text(BLENDER_SCENE_SOURCE, encoding="utf-8")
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
        cache_root = Path("/kaggle/temp") if Path("/kaggle/temp").is_dir() else Path("/tmp")
        blender, blender_info = ensure_blender(cache_root / "violin-prince-blender-runtime")
        report["blender"] = blender_info
        blend_file = output / "violin-studio-poc.blend"
        build_seconds = run_logged(
            [str(blender), "--background", "--factory-startup", "--threads", "4",
             "--python", str(scene_script), "--", "--mode", "build", "--blend-out", str(blend_file)],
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
            "--python", str(scene_script), "--", "--mode", "render",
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
