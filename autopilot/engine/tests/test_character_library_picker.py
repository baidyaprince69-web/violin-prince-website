"""Tests for deterministic, status-gated 3D Character Library selection."""
from __future__ import annotations

import copy
import json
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
        expected = {"scientist": "mint.scientist.lab-coat", "educator": "mint.educator.school-teacher", "musician": "mint.musician.violinist"}
        for role, character_id in expected.items():
            with self.subTest(role=role):
                result = select_character(self.manifest, role=role, purpose="review")
                self.assertEqual(result["character"]["id"], character_id)
                self.assertEqual(result["purpose"], "review")

    def test_common_role_synonyms_resolve_without_guessing_other_roles(self):
        self.assertEqual(select_character(self.manifest, role="teacher", purpose="review")["character"]["id"], "mint.educator.school-teacher")
        self.assertEqual(select_character(self.manifest, role="violinist", purpose="review")["character"]["id"], "mint.musician.violinist")

    def test_candidates_are_never_selected_for_production(self):
        for role in ("scientist", "educator", "musician"):
            with self.subTest(role=role):
                result = select_character(self.manifest, role=role, purpose="production")
                self.assertIsNone(result["character"])
                self.assertEqual(result["reason"], "no_production_approved_character")

    def test_production_selection_requires_separately_approved_hand_review(self):
        manifest = copy.deepcopy(self.manifest)
        candidate = next(item for item in manifest["characters"] if item.get("role") == "scientist")
        candidate["status"] = "reviewed"
        candidate["production_selectable"] = True
        candidate["visual_review"] = {"approved": True, "reference": "review/scene.png"}
        manifest["review_candidate_ids"].remove(candidate["id"])

        result = select_character(manifest, role="scientist", purpose="production")
        self.assertIsNone(result["character"], "visual review alone must not authorize production")

        for hand_review in (
            {"status": "pending", "reference": "review/hands.png"},
            {"status": "rejected", "reference": "review/hands.png"},
            {"status": "approved", "reference": ""},
        ):
            with self.subTest(hand_review=hand_review):
                candidate["hand_review"] = hand_review
                result = select_character(manifest, role="scientist", purpose="production")
                self.assertIsNone(result["character"])

        candidate["hand_review"] = {"status": "approved", "reference": "review/hand-anatomy.png"}
        result = select_character(manifest, role="scientist", purpose="production")
        self.assertEqual(result["character"]["id"], candidate["id"])

    def test_technical_fixture_is_never_role_selected(self):
        malformed_role = copy.deepcopy(self.manifest)
        fixture = malformed_role["characters"][0]
        fixture["role"] = "scientist"
        fixture["tags"] = ["scientist", "laboratory"]
        result = select_character(malformed_role, role="scientist", purpose="review")
        self.assertEqual(result["character"]["id"], "mint.scientist.lab-coat")

    def test_every_required_tag_must_match(self):
        result = select_character(self.manifest, role="scientist", purpose="review", required_tags=["lab-coat", "microscope"])
        self.assertIsNone(result["character"])
        self.assertEqual(result["reason"], "no_review_candidate_matches")

    def test_matching_is_deterministic_for_equal_role_candidates(self):
        manifest = copy.deepcopy(self.manifest)
        duplicate = copy.deepcopy(manifest["characters"][2])
        duplicate["id"] = "mint.educator.alternate"
        duplicate["label"] = "Alternate educator fixture for deterministic picker test"
        manifest["characters"].append(duplicate)
        manifest["review_candidate_ids"].append(duplicate["id"])
        result = select_character(manifest, role="educator", purpose="review")
        self.assertEqual(result["character"]["id"], "mint.educator.alternate")

    def test_picker_rejects_unknown_role_and_purpose(self):
        with self.assertRaises(CharacterPickerError):
            select_character(self.manifest, role="astronaut", purpose="review")
        with self.assertRaises(CharacterPickerError):
            select_character(self.manifest, role="scientist", purpose="experimental")

    def test_role_based_layout_cli_uses_registered_candidate_ids(self):
        import subprocess
        import sys

        command = [sys.executable, str(SPIKE / "prepare_layout.py"), "--left-role", "scientist", "--right-role", "educator"]
        subprocess.run(command, cwd=SPIKE, check=True, capture_output=True, text=True)
        layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual([actor["character_id"] for actor in layout["actors"]], ["mint.scientist.lab-coat", "mint.educator.school-teacher"])
        self.assertTrue(layout["review_candidate"])
        subprocess.run([sys.executable, str(SPIKE / "prepare_layout.py"), "--candidate-role", "musician"], cwd=SPIKE, check=True, capture_output=True, text=True)
        musician_layout = json.loads((SPIKE / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual([actor["gesture"] for actor in musician_layout["actors"]], ["listening", "explaining"])
        subprocess.run([sys.executable, str(SPIKE / "prepare_layout.py")], cwd=SPIKE, check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
