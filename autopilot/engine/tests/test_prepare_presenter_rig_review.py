from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from prepare_presenter_rig_review import PresenterRigReviewError, REQUIRED_REVIEW_FIELDS, prepare_review_package
from procedural_daily_renderer import rig_bundle_sha256

def _candidate_bundle(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    roles = ["torso", "head", "face", "left_upper_arm", "left_forearm", "left_hand",
             "right_upper_arm", "right_forearm", "right_hand"]
    layers = []
    for index, role in enumerate(roles):
        name = role + ".png"
        Image.new("RGBA", (32, 32), (120, 80, 60, 255)).save(root / name)
        layers.append({"id": role, "role": role, "src": name, "x": (index % 5) * 40,
                       "y": (index // 5) * 40, "width": 32, "height": 32,
                       "pivot_x": 0.5, "pivot_y": 0.5})
    Image.new("RGBA", (32, 32), (120, 80, 60, 255)).save(root / "neutral.png")
    Image.new("RGBA", (32, 32), (100, 100, 140, 255)).save(root / "smile.png")
    character = {
        "id": "violin-prince", "canvas": {"width": 240, "height": 160}, "layers": layers,
        "joints": {"neck": {"x": 0.5, "y": 0.3}, "left_shoulder": {"x": 0.3, "y": 0.5},
                   "left_elbow": {"x": 0.2, "y": 0.6}, "left_wrist": {"x": 0.1, "y": 0.7},
                   "right_shoulder": {"x": 0.7, "y": 0.5}, "right_elbow": {"x": 0.8, "y": 0.6},
                   "right_wrist": {"x": 0.9, "y": 0.7}},
        "expressions": {"neutral": {"src": "neutral.png"}, "smile": {"src": "smile.png"}}, "pose_assets": {},
    }
    report = {"character_id": "violin-prince", "status": "candidate_ready_for_visual_review",
              "needs_visual_review": True, "review_reasons": ["Creator must review the rendered character."]}
    (root / "character.json").write_text(json.dumps(character), encoding="utf-8")
    (root / "separation-report.json").write_text(json.dumps(report), encoding="utf-8")
    Image.new("RGB", (240, 160), (245, 245, 245)).save(root / "separation-preview.png")
    return root

class PreparePresenterRigReviewTests(unittest.TestCase):
    def test_creates_non_authorizing_template_bound_to_exact_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _candidate_bundle(root / "bundle")
            output = root / "review"
            result = prepare_review_package(bundle, output)
            template = json.loads((output / "bundle" / "production-approval.json").read_text())
            self.assertEqual(result["status"], "pending_creator_review")
            self.assertEqual(template["status"], "pending_creator_review")
            self.assertIs(template["creator_approved"], False)
            self.assertEqual(template["approved_slots"], [])
            self.assertEqual(template["bundle_sha256"], rig_bundle_sha256(bundle))
            self.assertEqual(set(template["review"]), set(REQUIRED_REVIEW_FIELDS))
            self.assertTrue(all(value is False for value in template["review"].values()))
            self.assertTrue((output / "CREATOR-REVIEW-GUIDE.md").is_file())
            self.assertTrue((output / "bundle" / "separation-preview.png").is_file())

    def test_source_asset_change_produces_a_different_review_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _candidate_bundle(root / "bundle")
            first = prepare_review_package(bundle, root / "review-one")
            (bundle / "torso.png").write_bytes(b"changed source art")
            second = prepare_review_package(bundle, root / "review-two")
            self.assertNotEqual(first["bundle_sha256"], second["bundle_sha256"])

    def test_separation_review_state_does_not_invalidate_rig_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = _candidate_bundle(Path(temporary) / "bundle")
            initial = rig_bundle_sha256(bundle)
            report_path = bundle / "separation-report.json"
            report = json.loads(report_path.read_text())
            report["status"] = "approved_for_production"
            report["needs_visual_review"] = False
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(initial, rig_bundle_sha256(bundle))
            report["mean_confidence"] = {"body_mean": 0.50}
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertNotEqual(initial, rig_bundle_sha256(bundle))

    def test_rejects_a_candidate_whose_visual_review_flag_was_cleared(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _candidate_bundle(root / "bundle")
            report_path = bundle / "separation-report.json"
            report = json.loads(report_path.read_text())
            report["needs_visual_review"] = False
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(PresenterRigReviewError, "awaits visual review"):
                prepare_review_package(bundle, root / "review")

    def test_approved_review_requires_all_checks_and_educational_slots(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _candidate_bundle(root / "bundle")
            approval = {"schema_version": 1, "status": "approved", "creator_approved": True,
                        "approved_by": "creator", "approved_at": "2026-12-13",
                        "approval_statement": "I reviewed the exact educational presenter rig and approve it.",
                        "bundle_sha256": rig_bundle_sha256(bundle), "approved_slots": ["music-secrets"],
                        "review": {field: True for field in REQUIRED_REVIEW_FIELDS}}
            (bundle / "production-approval.json").write_text(json.dumps(approval), encoding="utf-8")
            report_path = bundle / "separation-report.json"
            report = json.loads(report_path.read_text())
            report["status"] = "approved_for_production"
            report["needs_visual_review"] = False
            report_path.write_text(json.dumps(report), encoding="utf-8")
            result = prepare_review_package(bundle, root / "review")
            self.assertEqual(result["status"], "already_approved")
            self.assertEqual(result["approved_slots"], ["music-secrets"])
            approval["review"]["motion_preview_reviewed"] = False
            (bundle / "production-approval.json").write_text(json.dumps(approval), encoding="utf-8")
            with self.assertRaisesRegex(PresenterRigReviewError, "all six required"):
                prepare_review_package(bundle, root / "review-invalid")

    def test_does_not_overwrite_an_existing_review_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _candidate_bundle(root / "bundle")
            output = root / "review"
            output.mkdir()
            with self.assertRaises(FileExistsError):
                prepare_review_package(bundle, output)

if __name__ == "__main__":
    unittest.main()
