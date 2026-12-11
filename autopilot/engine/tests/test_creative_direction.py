from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from creative_direction import repair_cover_payoff_scene, validate_creative_plan


def valid_plan_with_wrong_final_visual_mode() -> dict:
    return {
        "story_type": "violin_physics",
        "topic": "How a violin bridge transfers string vibration",
        "title": "The Bridge That Carries the Sound",
        "hook": "Why does this small bridge matter?",
        "cover_payoff": (
            "A short original violin phrase demonstrates how changing bow pressure "
            "can make the same note speak with a different character."
        ),
        "narration_script": "The supplied narration remains unchanged.",
        "sources": ["https://example.edu/violin-acoustics"],
        "scenes": [
            {
                "visual_mode": "macro_illustration",
                "caption": "A small part carries a big role",
                "image_prompt": "A close view of a violin bridge.",
            },
            {
                "visual_mode": "mechanism_illustration",
                "caption": "Vibration moves through the instrument",
                "image_prompt": "A source-grounded bridge mechanism illustration.",
            },
            {
                "visual_mode": "waveform",
                "caption": "Hear the difference in the phrase",
                "image_prompt": "An acoustic waveform expanding across the frame.",
            },
        ],
    }


class CreativeDirectionRepairTests(unittest.TestCase):
    def test_repairs_only_the_final_cover_performance_scene(self):
        plan = valid_plan_with_wrong_final_visual_mode()
        before = copy.deepcopy(plan)

        self.assertEqual(
            validate_creative_plan(plan),
            ["Scene 3 must deliver the musical payoff through a cover_performance insert."],
        )
        self.assertTrue(repair_cover_payoff_scene(plan))
        self.assertEqual(validate_creative_plan(plan), [])

        self.assertEqual(plan["topic"], before["topic"])
        self.assertEqual(plan["title"], before["title"])
        self.assertEqual(plan["narration_script"], before["narration_script"])
        self.assertEqual(plan["sources"], before["sources"])
        self.assertEqual(plan["scenes"][0], before["scenes"][0])
        self.assertEqual(plan["scenes"][1], before["scenes"][1])
        self.assertEqual(plan["scenes"][2]["caption"], before["scenes"][2]["caption"])
        self.assertEqual(plan["scenes"][2]["visual_mode"], "cover_performance")
        self.assertIn(plan["cover_payoff"][:80], plan["scenes"][2]["image_prompt"])
        self.assertIn("do not imply footage", plan["scenes"][2]["image_prompt"])

    def test_does_not_repair_a_plan_with_any_other_editorial_issue(self):
        plan = valid_plan_with_wrong_final_visual_mode()
        plan["scenes"][1]["caption"] = ""
        before = copy.deepcopy(plan)

        self.assertFalse(repair_cover_payoff_scene(plan))
        self.assertEqual(plan, before)

    def test_does_not_repair_when_cover_payoff_is_missing(self):
        plan = valid_plan_with_wrong_final_visual_mode()
        plan["cover_payoff"] = ""
        before = copy.deepcopy(plan)

        self.assertFalse(repair_cover_payoff_scene(plan))
        self.assertEqual(plan, before)

    def test_does_not_collapse_visual_mode_diversity(self):
        plan = valid_plan_with_wrong_final_visual_mode()
        plan["scenes"][0]["visual_mode"] = "cover_performance"
        plan["scenes"][1]["visual_mode"] = "cover_performance"
        before = copy.deepcopy(plan)

        self.assertFalse(repair_cover_payoff_scene(plan))
        self.assertEqual(plan, before)


if __name__ == "__main__":
    unittest.main()
