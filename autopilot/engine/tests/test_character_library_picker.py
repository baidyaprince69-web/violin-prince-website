"""Tests for deterministic, status-gated 3D Character Library selection."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

SPIKE = Path(__file__).resolve().parents[1] / "animation2d" / "3d-character-spike"
sys.path.insert(0, str(SPIKE))

from character_picker import CharacterPickerError, select_character  # noqa: E402


class CharacterLibraryPickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((SPIKE / "character-library.json").read_text(encoding="utf-8"))

    def test_review_picker_selects_role_specific_characters(self):
        expected = {"educator": "ara.adult-educator", "musician": "ara.studio-violinist"}
        for role, character_id in expected.items():
            with self.subTest(role=role):
                result = select_character(self.manifest, role=role, purpose="review")
                self.assertEqual(result["character"]["id"], character_id)
                self.assertEqual(result["purpose"], "review")

    def test_common_role_synonyms_resolve_without_guessing_other_roles(self):
        self.assertEqual(select_character(self.manifest, role="teacher", purpose="review")["character"]["id"], "ara.adult-educator")
        self.assertEqual(select_character(self.manifest, role="violinist", purpose="review")["character"]["id"], "ara.studio-violinist")

    def test_candidates_are_never_selected_for_production(self):
        for role in ("scientist", "educator", "musician"):
            with self.subTest(role=role):
                result = select_character(self.manifest, role=role, purpose="production")
                self.assertIsNone(result["character"])
                self.assertEqual(result["reason"], "no_production_approved_character")

    def test_production_selection_uses_existing_complete_scene_review_only(self):
        manifest = copy.deepcopy(self.manifest)
        candidate = next(item for item in manifest["characters"] if item.get("role") == "scientist")
        candidate["status"] = "reviewed"
        candidate["production_selectable"] = True
        candidate["visual_review"] = {"approved": True, "reference": "review/complete-scene.png"}

        # A separate hand-review approval is not an additional gate.
        candidate.pop("hand_review", None)
        result = select_character(manifest, role="scientist", purpose="production")
        self.assertEqual(result["character"]["id"], candidate["id"])

        # Existing complete-scene review and production status still govern selection.
        candidate["visual_review"] = {"approved": False, "reference": "review/complete-scene.png"}
        self.assertIsNone(select_character(manifest, role="scientist", purpose="production")["character"])
        candidate["visual_review"] = {"approved": True, "reference": ""}
        self.assertIsNone(select_character(manifest, role="scientist", purpose="production")["character"])

    def test_explicit_performance_demo_only_changes_the_selected_musician(self):
        command = [sys.executable, str(SPIKE / "prepare_layout.py"), "--left-role", "educator", "--right-role", "musician", "--performance-demo"]
        subprocess.run(command, cwd=SPIKE, check=True, capture_output=True, text=True)
        layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual([actor["character_id"] for actor in layout["actors"]], ["ara.adult-educator", "ara.studio-violinist"])
        self.assertEqual([actor["gesture"] for actor in layout["actors"]], ["listening", "bowing"])
        self.assertTrue(layout["review_candidate"])

        missing_musician = [sys.executable, str(SPIKE / "prepare_layout.py"), "--candidate-role", "educator", "--performance-demo"]
        result = subprocess.run(missing_musician, cwd=SPIKE, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("needs the Ara studio violinist", result.stderr)

    def test_explicit_performance_demo_consumes_validated_pitch_and_beat_events(self):
        command = [
            sys.executable, str(SPIKE / "prepare_layout.py"),
            "--left-role", "educator", "--right-role", "musician",
            "--performance-demo", "--performance-events",
            "assets/performance-events/first-position-demo.json",
        ]
        subprocess.run(command, cwd=SPIKE, check=True, capture_output=True, text=True)
        layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        educator, musician = layout["actors"]
        self.assertNotIn("performance_timeline", educator)
        timeline = musician["performance_timeline"]
        self.assertEqual(musician["gesture"], "bowing")
        self.assertEqual(timeline["bpm"], 120)
        self.assertEqual(timeline["beat_times"], [0, 0.5, 1, 1.5, 2, 2.5, 3])
        self.assertEqual([event["note"] for event in timeline["note_events"]], [64, 67, 72, 83, 69, 84])

        no_demo = [sys.executable, str(SPIKE / "prepare_layout.py"), "--candidate-role", "musician", "--performance-events", "assets/performance-events/first-position-demo.json"]
        result = subprocess.run(no_demo, cwd=SPIKE, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires the explicit --performance-demo", result.stderr)

        traversal = [sys.executable, str(SPIKE / "prepare_layout.py"), "--candidate-role", "musician", "--performance-demo", "--performance-events", "assets/performance-events/../../../../secret.json"]
        result = subprocess.run(traversal, cwd=SPIKE, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("safe local path", result.stderr)

    def test_technical_fixture_is_never_role_selected(self):
        malformed_role = copy.deepcopy(self.manifest)
        fixture = malformed_role["characters"][0]
        fixture["role"] = "scientist"
        fixture["tags"] = ["scientist", "laboratory"]
        malformed_role["review_candidate_ids"].append("mint.scientist.lab-coat")
        result = select_character(malformed_role, role="scientist", purpose="review")
        self.assertIsNone(result["character"], "technical fixtures and retired comparisons must not be selected")

    def test_every_required_tag_must_match(self):
        result = select_character(self.manifest, role="scientist", purpose="review", required_tags=["lab-coat", "microscope"])
        self.assertIsNone(result["character"])
        self.assertEqual(result["reason"], "no_review_candidate_matches")

    def test_matching_is_deterministic_for_equal_role_candidates(self):
        manifest = copy.deepcopy(self.manifest)
        duplicate = copy.deepcopy(next(item for item in manifest["characters"] if item["id"] == "ara.adult-educator"))
        duplicate["id"] = "ara.adult-educator-alternate"
        duplicate["label"] = "Alternate educator fixture for deterministic picker test"
        manifest["characters"].append(duplicate)
        manifest["review_candidate_ids"].append(duplicate["id"])
        result = select_character(manifest, role="educator", purpose="review")
        self.assertEqual(result["character"]["id"], "ara.adult-educator")

    def test_picker_rejects_unknown_role_and_purpose(self):
        with self.assertRaises(CharacterPickerError):
            select_character(self.manifest, role="astronaut", purpose="review")
        with self.assertRaises(CharacterPickerError):
            select_character(self.manifest, role="scientist", purpose="experimental")

    def test_role_based_layout_cli_uses_registered_candidate_ids(self):
        import subprocess
        import sys

        command = [sys.executable, str(SPIKE / "prepare_layout.py"), "--left-role", "educator", "--right-role", "musician"]
        subprocess.run(command, cwd=SPIKE, check=True, capture_output=True, text=True)
        layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual([actor["character_id"] for actor in layout["actors"]], ["ara.adult-educator", "ara.studio-violinist"])
        self.assertTrue(layout["review_candidate"])
        subprocess.run([sys.executable, str(SPIKE / "prepare_layout.py"), "--candidate-role", "musician"], cwd=SPIKE, check=True, capture_output=True, text=True)
        musician_layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual([actor["character_id"] for actor in musician_layout["actors"]], ["ara.studio-violinist", "ara.studio-violinist"])
        self.assertEqual([actor["gesture"] for actor in musician_layout["actors"]], ["listening", "explaining"])
        subprocess.run([sys.executable, str(SPIKE / "prepare_layout.py")], cwd=SPIKE, check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
