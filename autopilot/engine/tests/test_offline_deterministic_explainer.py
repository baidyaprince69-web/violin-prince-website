from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from master_creative_director import validate_director_plan
from offline_deterministic_explainer import NARRATION, build_plan
from procedural_director_renderer import build_procedural_director_project


class OfflineDeterministicExplainerTests(unittest.TestCase):
    def test_offline_plan_is_valid_source_backed_and_preview_only(self):
        source_check = {
            "status": "fetched_and_keyword_checked",
            "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
            "publisher_domain": "phys.unsw.edu.au",
            "checked_terms": ["bridge", "body", "air", "vibrat"],
            "http_status": 200,
        }
        plan = build_plan(reference_check=source_check)
        self.assertEqual(validate_director_plan(plan), [])
        self.assertEqual(plan["presenter_mode"], "motion_graphics_only")
        self.assertTrue(plan["preview_only"])
        self.assertFalse(plan["publishable"])
        self.assertEqual(len(plan["storyboard"]["shots"]), 8)
        self.assertEqual(len(plan["production_context"]["verified_sources"]), 1)
        self.assertEqual(plan["production_context"]["verified_sources"][0]["reference_check"], source_check)
        self.assertEqual(len(re.findall(r"[.!?](?:\s|$)", NARRATION)), 4)
        self.assertTrue(all(shot["character_action"]["visible"] is False for shot in plan["storyboard"]["shots"]))
        self.assertEqual(plan["_director_provider"]["model_selection"], "none")
        self.assertEqual(plan["edit_direction"]["music_sync_cues"], [])

    def test_motion_graphics_only_is_rejected_for_production_or_music_video(self):
        plan = build_plan()
        plan["preview_only"] = False
        self.assertTrue(any("preview_only" in issue for issue in validate_director_plan(plan)))
        plan = build_plan()
        plan["production_format"] = "music_video"
        plan["music_video_director_version"] = "violin-prince-music-video-director-v1"
        self.assertTrue(any("full music-video production" in issue for issue in validate_director_plan(plan)))

    def test_renderer_stages_no_unapproved_character_rig(self):
        plan = build_plan()
        with tempfile.TemporaryDirectory() as temporary:
            project = build_procedural_director_project(plan, temporary)
            self.assertEqual(project["characters"], [])
            self.assertEqual(project["diagnostics"]["rig_scope"], "none_motion_graphics_only")
            self.assertEqual(project["diagnostics"]["attached_instrument_props"], [])
            self.assertEqual(len(project["scenes"]), 8)
            self.assertEqual(project["visual_asset_policy"]["generated_scene_images"], 0)
            self.assertEqual(project["visual_asset_policy"]["static_image_fallback_allowed"], False)
            self.assertFalse((Path(temporary) / "assets" / "characters" / "violin-prince" / "character.json").exists())

    def test_invalid_presenter_mode_is_rejected(self):
        plan = build_plan()
        plan["presenter_mode"] = "invented_mode"
        self.assertTrue(any("presenter_mode" in issue for issue in validate_director_plan(plan)))


if __name__ == "__main__":
    unittest.main()
