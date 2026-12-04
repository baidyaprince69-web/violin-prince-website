"""Build and render a small stylised violin scene for the Kaggle GPU benchmark."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

RESOLUTION = (480, 854)
SAMPLES = 48


def arguments():
    if "--" not in sys.argv:
        raise RuntimeError("Expected Blender arguments after --.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("build", "render"), required=True)
    parser.add_argument("--blend-out")
    parser.add_argument("--device", choices=("CPU", "CUDA"))
    parser.add_argument("--output-dir")
    parser.add_argument("--frames", default="1,12,24")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:])


def material(name, color, metallic=0.0, roughness=0.4, emission=0.0):
    item = bpy.data.materials.new(name)
    item.diffuse_color = (*color, 1.0)
    item.use_nodes = True
    shader = item.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    if emission > 0:
        if "Emission Color" in shader.inputs:
            shader.inputs["Emission Color"].default_value = (*color, 1.0)
            shader.inputs["Emission Strength"].default_value = emission
    return item


def sphere(name, location, scale, surface):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, location=location)
    item = bpy.context.object
    item.name = name
    item.scale = scale
    item.data.materials.append(surface)
    for face in item.data.polygons:
        face.use_smooth = True
    return item


def bevelled_cube(name, location, dimensions, surface, bevel=0.04):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    item = bpy.context.object
    item.name = name
    item.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    edge = item.modifiers.new("Soft crafted edges", "BEVEL")
    edge.width = bevel
    edge.segments = 3
    item.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    item.data.materials.append(surface)
    return item


def curve(name, points, surface, thickness=0.012):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.resolution_u = 12
    data.bevel_depth = thickness
    data.bevel_resolution = 3
    spline = data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, coordinate in zip(spline.points, points):
        point.co = (*coordinate, 1.0)
    item = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(item)
    item.data.materials.append(surface)
    return item


def cylinder_between(name, start, end, radius, surface):
    first, last = Vector(start), Vector(end)
    direction = last - first
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=24, radius=radius, depth=direction.length, location=(first + last) * 0.5
    )
    item = bpy.context.object
    item.name = name
    item.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    item.data.materials.append(surface)
    return item


def area_light(name, location, target, power, color, size):
    bpy.ops.object.light_add(type="AREA", location=location)
    light = bpy.context.object
    light.name = name
    light.data.energy = power
    light.data.color = color
    light.data.shape = "DISK"
    light.data.size = size
    light.rotation_euler = (Vector(target) - light.location).to_track_quat("-Z", "Y").to_euler()


def build_scene(output_path: Path):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    maple = material("Amber maple", (0.48, 0.16, 0.035), metallic=0.12, roughness=0.28)
    ebony = material("Ebony fingerboard", (0.025, 0.016, 0.012), roughness=0.24)
    brass = material("Champagne brass", (0.62, 0.34, 0.09), metallic=0.82, roughness=0.24)
    silver = material("Silver strings", (0.63, 0.72, 0.78), metallic=0.9, roughness=0.2)
    shadow = material("F-hole darkness", (0.006, 0.004, 0.003), roughness=0.8)
    midnight = material("Midnight stage", (0.015, 0.023, 0.043), metallic=0.35, roughness=0.3)
    accent = material("Amber stage accent", (0.85, 0.37, 0.09), metallic=0.2, roughness=0.25, emission=1.2)

    root = bpy.data.objects.new("Turntable animation root", None)
    bpy.context.collection.objects.link(root)
    instrument = [
        sphere("Violin lower bout", (0, 0, 1.05), (0.78, 0.19, 0.93), maple),
        sphere("Violin upper bout", (0, 0, 2.18), (0.66, 0.18, 0.67), maple),
        sphere("Violin waist", (0, -0.006, 1.66), (0.455, 0.185, 0.64), maple),
        bevelled_cube("Violin neck", (0, 0.02, 3.13), (0.19, 0.16, 1.5), ebony),
        bevelled_cube("Ebony fingerboard", (0, -0.105, 3.10), (0.235, 0.075, 1.55), ebony),
        sphere("Violin scroll", (0, 0.02, 4.02), (0.19, 0.16, 0.25), maple),
        cylinder_between("Pegbox cap", (0, -0.06, 4.0), (0, -0.06, 4.17), 0.105, ebony),
    ]

    for side in (-1, 1):
        for z in (3.58, 3.78):
            instrument.append(cylinder_between(
                "Tuning peg", (side * 0.08, 0.0, z), (side * 0.34, 0.0, z), 0.045, brass
            ))

    instrument.extend([
        bevelled_cube("Tailpiece", (0, -0.205, 0.53), (0.22, 0.08, 0.62), ebony),
        bevelled_cube("Bridge", (0, -0.235, 1.55), (0.48, 0.07, 0.19), brass, 0.025),
        sphere("Fine tuner", (0, -0.27, 0.31), (0.08, 0.035, 0.11), brass),
        curve("Bow stick", [(0.98, -0.38, 0.55), (1.12, -0.39, 2.0), (1.34, -0.38, 3.75)], brass, 0.028),
        curve("Bow hair", [(0.91, -0.40, 0.52), (1.05, -0.405, 2.0), (1.27, -0.40, 3.78)], silver, 0.009),
    ])

    for index, x in enumerate((-0.075, -0.025, 0.025, 0.075), start=1):
        instrument.append(curve(
            f"Violin string {index}",
            [(x * 0.82, -0.26, 0.33), (x, -0.285, 1.55), (x * 0.94, -0.17, 3.77)],
            silver, 0.006,
        ))

    for side in (-1, 1):
        x = side * 0.36
        instrument.append(curve(
            "Carved f-hole",
            [(x, -0.185, 1.35), (x + side * 0.035, -0.195, 1.47),
             (x - side * 0.025, -0.205, 1.63), (x + side * 0.035, -0.195, 1.78),
             (x, -0.185, 1.93)],
            shadow, 0.026,
        ))

    for item in instrument:
        item.parent = root
    root.rotation_euler.z = math.radians(-5)
    root.keyframe_insert(data_path="rotation_euler", frame=1)
    root.rotation_euler.z = math.radians(5)
    root.keyframe_insert(data_path="rotation_euler", frame=24)
    if root.animation_data and root.animation_data.action:
        for action_curve in root.animation_data.action.fcurves:
            for key in action_curve.keyframe_points:
                key.interpolation = "LINEAR"

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=1.28, depth=0.18, location=(0, 0, 0.16)
    )
    pedestal = bpy.context.object
    pedestal.name = "Circular studio pedestal"
    pedestal.data.materials.append(midnight)
    bevel = pedestal.modifiers.new("Machined pedestal rim", "BEVEL")
    bevel.width = 0.055
    bevel.segments = 4
    pedestal.modifiers.new("Pedestal normals", "WEIGHTED_NORMAL")

    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.19, minor_radius=0.025, major_segments=96, minor_segments=12,
        location=(0, 0, 0.255),
    )
    bpy.context.object.name = "Illuminated pedestal ring"
    bpy.context.object.data.materials.append(accent)

    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, 0.055))
    bpy.context.object.name = "Studio floor"
    bpy.context.object.data.materials.append(midnight)

    bpy.ops.object.camera_add(location=(2.5, -10.8, 4.45))
    camera = bpy.context.object
    camera.name = "Portrait studio camera"
    camera.rotation_euler = (Vector((0, 0, 2.12)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 58
    bpy.context.scene.camera = camera

    area_light("Warm key", (4.5, -5.5, 6.4), (0, 0, 2.0), 1050, (1.0, 0.68, 0.39), 5.0)
    area_light("Cool fill", (-4.5, -3.0, 3.6), (0, 0, 2.0), 750, (0.35, 0.58, 1.0), 4.0)
    area_light("Golden rim", (1.0, 3.4, 5.0), (0, 0, 2.2), 1200, (1.0, 0.36, 0.12), 3.0)

    world = bpy.data.worlds.new("Midnight studio world")
    bpy.context.scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.012, 0.018, 0.035, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.28

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 42
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 2
    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 24
    scene.view_settings.view_transform = "AgX"
    scene.render.filepath = "//benchmark-frame-"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output_path))


def configure_device(mode):
    scene = bpy.context.scene
    preferences = bpy.context.preferences.addons["cycles"].preferences
    if mode == "CPU":
        scene.cycles.device = "CPU"
        return {"requested": "CPU", "backend": "CPU", "active_cuda_devices": []}

    preferences.compute_device_type = "CUDA"
    preferences.get_devices()
    active = []
    for device in preferences.devices:
        device.use = device.type == "CUDA"
        if device.use:
            active.append({"name": device.name, "type": device.type})
    if not active:
        raise RuntimeError(
            "No CUDA device was detected by Blender. CPU fallback is deliberately disabled."
        )
    scene.cycles.device = "GPU"
    return {"requested": "CUDA", "backend": "CUDA", "active_cuda_devices": active}


def render(mode, output_dir, frames):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.cycles.samples = SAMPLES
    scene.cycles.seed = 42
    scene.cycles.use_animated_seed = False
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    device_info = configure_device(mode)
    output_dir.mkdir(parents=True, exist_ok=True)

    warmup_seconds = 0.0
    if mode == "CUDA":
        old_size, old_samples = scene.render.resolution_percentage, scene.cycles.samples
        scene.render.resolution_percentage, scene.cycles.samples = 10, 4
        scene.frame_set(frames[0])
        started = time.perf_counter()
        bpy.ops.render.render(write_still=False)
        warmup_seconds = time.perf_counter() - started
        scene.render.resolution_percentage, scene.cycles.samples = old_size, old_samples

    results = []
    total_started = time.perf_counter()
    for frame in frames:
        scene.frame_set(frame)
        destination = output_dir / f"frame_{frame:04d}.png"
        scene.render.filepath = str(destination.with_suffix(""))
        started = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        elapsed = time.perf_counter() - started
        if not destination.is_file() or destination.stat().st_size < 4096:
            raise RuntimeError(f"Render output missing or too small: {destination}")
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        results.append({
            "frame": frame,
            "seconds": round(elapsed, 4),
            "file": destination.name,
            "size_bytes": destination.stat().st_size,
            "sha256": digest,
        })
    total = time.perf_counter() - total_started
    report = {
        "status": "passed",
        "blender_version": bpy.app.version_string,
        "resolution": list(RESOLUTION),
        "samples": SAMPLES,
        "frame_numbers": frames,
        "render_seconds": round(total, 4),
        "gpu_warmup_seconds_not_included": round(warmup_seconds, 4),
        "device": device_info,
        "frame_results": results,
    }
    (output_dir / "render-metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def main():
    options = arguments()
    if options.mode == "build":
        if not options.blend_out:
            raise RuntimeError("build mode requires --blend-out.")
        build_scene(Path(options.blend_out))
        print(f"SCENE_CREATED {options.blend_out}")
        return
    if not options.device or not options.output_dir:
        raise RuntimeError("render mode requires --device and --output-dir.")
    frames = [int(value) for value in options.frames.split(",") if value.strip()]
    if not frames or any(frame < 1 or frame > 24 for frame in frames):
        raise RuntimeError("Frames must be between 1 and 24.")
    render(options.device, Path(options.output_dir), frames)


if __name__ == "__main__":
    main()
