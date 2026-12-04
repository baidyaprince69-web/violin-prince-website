"""Static contract tests for the isolated Kaggle Blender CUDA proof of concept."""
from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
POC = ROOT / "autopilot" / "gpu-poc" / "kaggle-blender-cuda"
HOST = POC / "kaggle_blender_cuda_poc.py"
SCENE = POC / "blender_scene.py"
METADATA = POC / "kernel-metadata.json"
README = POC / "README.md"


class KaggleBlenderCudaPocTests(unittest.TestCase):
    def test_python_sources_parse_without_syntax_errors(self):
        host_tree = ast.parse(HOST.read_text(encoding="utf-8"), filename=str(HOST))
        ast.parse(SCENE.read_text(encoding="utf-8"), filename=str(SCENE))
        embedded = next(
            node.value for node in host_tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "BLENDER_SCENE_SOURCE" for target in node.targets)
        )
        self.assertEqual(ast.literal_eval(embedded), SCENE.read_text(encoding="utf-8"))

    def test_kernel_requests_private_t4_gpu_and_internet(self):
        metadata = json.loads(METADATA.read_text(encoding="utf-8"))
        self.assertEqual(metadata["kernel_type"], "script")
        self.assertEqual(metadata["language"], "python")
        self.assertEqual(metadata["is_private"], "true")
        self.assertEqual(metadata["enable_gpu"], "true")
        self.assertEqual(metadata["enable_internet"], "true")
        self.assertEqual(metadata["machine_shape"], "NvidiaTeslaT4")
        self.assertEqual(metadata["code_file"], HOST.name)
        self.assertIn("YOUR_KAGGLE_USERNAME/", metadata["id"])

    def test_same_saved_blend_is_rendered_on_cpu_and_cuda(self):
        host = HOST.read_text(encoding="utf-8")
        scene = SCENE.read_text(encoding="utf-8")
        self.assertIn('"--device", "CPU"', host)
        self.assertIn('"--device", "CUDA"', host)
        self.assertIn('str(blend_file)', host)
        self.assertIn('scene.cycles.device = "GPU"', scene)
        self.assertIn('scene.cycles.device = "CPU"', scene)
        self.assertIn("active_cuda_devices", scene)

    def test_cuda_path_fails_closed_without_cpu_fallback(self):
        scene = SCENE.read_text(encoding="utf-8")
        self.assertIn('preferences.compute_device_type = "CUDA"', scene)
        self.assertIn("if not active:", scene)
        self.assertIn("CPU fallback is deliberately disabled", scene)

    def test_benchmark_records_timing_and_image_quality_metrics(self):
        host = HOST.read_text(encoding="utf-8")
        scene = SCENE.read_text(encoding="utf-8")
        self.assertIn("cuda_speedup_vs_kaggle_cpu", host)
        self.assertIn("mean_absolute_channel_difference", host)
        self.assertIn("cpu-vs-cuda-contact-sheet.jpg", host)
        self.assertIn("render_seconds", scene)
        self.assertIn("gpu_warmup_seconds_not_included", scene)

    def test_poc_isolated_from_live_production_and_publishing(self):
        host = HOST.read_text(encoding="utf-8").casefold()
        readme = README.read_text(encoding="utf-8").casefold()
        self.assertNotIn("upload_public_short_uploadpost.py", host)
        self.assertNotIn("youtube.googleapis.com", host)
        self.assertNotIn("publish_enabled", host)
        self.assertIn("does not modify or replace motion + hyperframes", readme)
        self.assertIn("does not create a persistent worker", readme)
        self.assertIn("does not call the production renderer", readme)

    def test_blender_archive_is_pinned_and_checksum_verified(self):
        host = HOST.read_text(encoding="utf-8")
        self.assertIn('BLENDER_VERSION = "5.2.5"', host)
        self.assertIn("blender-{BLENDER_VERSION}.sha256", host)
        self.assertIn("SHA-256 verification failed", host)
        self.assertIn("download.blender.org/release/Blender5.2", host)
        self.assertIn('Path("/kaggle/temp")', host)
        self.assertIn('cache_root / "violin-prince-blender-runtime"', host)


if __name__ == "__main__":
    unittest.main()
