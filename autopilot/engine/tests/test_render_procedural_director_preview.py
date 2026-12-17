"""Tests that the manual Director preview is the only renderer allowed to use 3D review candidates."""
from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

# The preview module imports the full local runner for branding and paths.
# Replace that boundary only while loading this module; the rendering call is mocked.
with patch.dict(sys.modules, {"run": ModuleType("run")}):
    preview = importlib.import_module("render_procedural_director_preview")


class ProceduralDirectorPreviewReviewCharacterTests(unittest.TestCase):
    def test_manual_preview_explicitly_enables_review_candidates_and_stays_unpublishable(self):
        fixture = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        plan = json.loads(fixture.read_text(encoding="utf-8"))
        plan["storyboard"]["shots"][2]["supporting_character_scene"] = {
            "left_role": "educator",
            "right_role": "musician",
            "musician_action": "listening",
            "reason": "The educator and musician provide a second viewpoint during the explanation.",
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_path = root / "plan.json"
            output = root / "preview"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            captured = {}

            def fake_render(*args, **kwargs):
                captured.update(kwargs)
                shots = plan["storyboard"]["shots"]
                return {
                    "status": "passed",
                    "render_mode": "procedural_2d",
                    "shot_count": len(shots),
                    "duration_seconds": plan["storyboard"]["duration_seconds"],
                    "motion_report": {
                        "status": "passed",
                        "animated_stagecraft_scene_count": len(shots),
                        "animated_stagecraft_object_count": len(shots) * 3,
                        "animated_presenter_count": 4,
                        "rendered_layer_count": 0,
                        "music_sync_event_count": len(plan["edit_direction"]["music_sync_cues"]),
                    },
                    "final_video_qa": {"status": "passed"},
                }

            def fake_contact_sheet(_video, _shots, destination):
                Path(destination).write_bytes(b"preview-only-contact-sheet")

            with (
                patch.object(preview, "_make_synthetic_narration", return_value=2.0),
                patch.object(preview, "_make_original_ambient_score"),
                patch.object(preview, "_make_word_timing", return_value=([], [])),
                patch.object(preview, "_make_contact_sheet", side_effect=fake_contact_sheet),
                patch.object(preview, "render_master_director_video", side_effect=fake_render),
            ):
                report = preview.render_preview(plan_path, output)

            self.assertTrue(captured["allow_review_candidates"])
            self.assertFalse(captured.get("production_mode", False))
            self.assertTrue(report["preview_only"])
            self.assertFalse(report["publishable"])
            saved = json.loads((output / "procedural-preview-report.json").read_text(encoding="utf-8"))
            self.assertTrue(saved["preview_only"])
            self.assertFalse(saved["publishable"])


if __name__ == "__main__":
    unittest.main()
