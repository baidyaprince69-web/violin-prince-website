import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from prepare_music_video_project import prepare_music_video_project


class MusicVideoProjectPreparationTests(unittest.TestCase):
    def test_saved_base_manifest_is_the_rig_source_of_truth(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "bundle"
            bundle.mkdir()
            audio = root / "creator-track.wav"
            audio.write_bytes(b"audio-placeholder")
            plan = root / "director-plan.json"
            plan.write_text("{}", encoding="utf-8")
            output = root / "out"
            characters = [{
                "id": "violin-prince",
                "layers": [{"id": "torso", "role": "torso", "src": "assets/torso.png"}],
                "props": {"violin": {"id": "violin"}, "bow": {"id": "bow"}},
            }]
            diagnostics = {
                "source_audio_timing_source": "decoded_audio",
                "music_sync_cue_count": 8,
                "story_depth_plane_object_count": 24,
                "story_depth_plane_counts": {"background": 5, "midground": 10, "foreground": 9},
                "camera_linked_environment_depth": True,
                "character_rig_manifest_preserved": True,
            }

            def fake_build_preview_project(_bundle, base_dir, **_kwargs):
                base_dir = Path(base_dir)
                assets = base_dir / "assets" / "characters" / "violin-prince"
                assets.mkdir(parents=True)
                (assets / "torso.png").write_bytes(b"source-layer")
                base_project = {
                    "duration_seconds": 42.0,
                    "characters": characters,
                    "scenes": [{"id": "base", "duration": 42.0}],
                }
                (base_dir / "project.json").write_text(json.dumps(base_project), encoding="utf-8")
                return {"status": "preview_project_ready", "duration_seconds": 42.0}

            def fake_compile(_base_path, _plan_path, output_path):
                compiled = {
                    "duration_seconds": 42.0,
                    "characters": characters,
                    "scenes": [{"id": "director-shot-01"}],
                    "diagnostics": diagnostics,
                    "publishing": {"enabled": False, "preview_only": True, "schedule_enabled": False},
                }
                Path(output_path).write_text(json.dumps(compiled), encoding="utf-8")
                return {"status": "full_body_director_project_created"}

            with patch("prepare_music_video_project.build_preview_project", side_effect=fake_build_preview_project), \
                 patch("prepare_music_video_project.create_master_director_video_project", side_effect=fake_compile):
                report = prepare_music_video_project(bundle, audio, plan, output)

            compiled = json.loads((output / "master-director" / "project.json").read_text(encoding="utf-8"))
            saved_report = json.loads((output / "music-video-project-report.json").read_text(encoding="utf-8"))
            self.assertEqual(compiled["characters"], characters)
            self.assertEqual(saved_report["duration_seconds"], 42.0)
            self.assertEqual(report["duration_seconds"], 42.0)
            self.assertTrue(report["character_rig_manifest_preserved"])
            self.assertTrue(report["camera_linked_environment_depth"])
            self.assertFalse(report["published"])
            self.assertTrue((output / "master-director" / "assets" / "characters" / "violin-prince" / "torso.png").is_file())


if __name__ == "__main__":
    unittest.main()
