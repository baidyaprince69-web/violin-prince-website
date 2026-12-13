from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from finalize_full_body_rig_quality import (
    COMMON_REVIEW_FIELDS,
    FULL_BODY_REVIEW_FIELDS,
    creator_review_guide,
    finalize_full_body_rig_quality,
)
from procedural_daily_renderer import full_body_evidence_sha256, rig_bundle_sha256


def _build_review_candidate(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "torso.png").write_bytes(b"source-aligned-torso")
    (root / "violin-prop.webp").write_bytes(b"source-aligned-violin")
    (root / "bow-prop.webp").write_bytes(b"source-aligned-bow")
    (root / "character.json").write_text(json.dumps({
        "id": "violin-prince",
        "props": {
            "violin": {"src": "violin-prop.webp"},
            "bow": {"src": "bow-prop.webp"},
        },
        "performance": {
            "schema": "violin-prince-fullbody-performance-v3",
            "instrument_performance": True,
            "review_required": True,
            "fingering_segment_roles": [
                f"finger_{finger}{suffix}"
                for finger in ("index", "middle", "ring", "little")
                for suffix in ("", "_middle", "_tip")
            ],
        },
    }), encoding="utf-8")
    (root / "separation-report.json").write_text(json.dumps({
        "character_id": "violin-prince",
        "status": "candidate_ready_for_visual_review",
        "needs_visual_review": True,
        "mean_confidence": {"body_mean": 0.97},
    }), encoding="utf-8")
    (root / "full-body-performance-report.json").write_text(json.dumps({
        "status": "candidate_source_aligned_performance_rig_ready_for_review",
        "preview_only": True,
        "publishing": "disabled",
        "joint_artwork_approval": {
            "status": "six_user_approved_source_polygons_activated",
            "approved_joint_count": 6,
            "source_sha256_verified": True,
            "joint_region_hashes_verified": True,
        },
        "arm_source_alpha_intersection_bridges": {
            "status": "created",
            "joint_surface_layer_count": 4,
            "source_pixels_created_outside_intersection": 0,
        },
        "finger_segment_quality": {"chain_count": 4},
        "instrument_occlusion": {
            "status": "passed",
            "checks": {
                "violin_attached_to_torso": True,
                "bow_attached_to_left_hand": True,
                "bowing_hand_contacts_bow_source_pixels": True,
            },
        },
        "premium_character_quality_gate": {
            "status": "blocked_pending_visual_character_qa",
            "release_blockers": [
                "lower body requires review",
                "upper body requires review",
            ],
        },
    }), encoding="utf-8")
    return root


def _approved_record(root: Path) -> dict:
    record = {
        "schema_version": 1,
        "status": "approved",
        "creator_approved": True,
        "approved_by": "creator",
        "approved_at": "2026-12-13",
        "approval_statement": "I reviewed this exact full-body rig and approve it for the real-performance slot.",
        "bundle_sha256": rig_bundle_sha256(root),
        "quality_report_sha256": full_body_evidence_sha256(root / "full-body-performance-report.json"),
        "approved_slots": ["real-performance"],
        "review": {
            **{field: True for field in COMMON_REVIEW_FIELDS},
            **{field: True for field in FULL_BODY_REVIEW_FIELDS},
        },
    }
    return record


class FinalizeFullBodyRigQualityTests(unittest.TestCase):
    def test_creator_review_guide_maps_every_visual_field_to_evidence(self):
        guide = creator_review_guide(
            "rig-hash-exact",
            "qa-hash-exact",
        )
        for field in (*COMMON_REVIEW_FIELDS, *FULL_BODY_REVIEW_FIELDS):
            self.assertIn("| " + field + " |", guide)
        self.assertIn("hand-detail-qa/hands-review-contact-sheet.jpg", guide)
        self.assertIn("joint-artwork-review/joint-artwork-contact-sheet.jpg", guide)
        self.assertIn("pose-range-qa/full-body-pose-range-contact-sheet.jpg", guide)
        self.assertIn("Rig asset SHA-256: rig-hash-exact", guide)
        self.assertIn("Technical QA report SHA-256: qa-hash-exact", guide)
        self.assertIn("CC0 sampled violin phrase", guide)
        self.assertIn("creator's actual uploaded PCM WAV", guide)
        self.assertNotIn("| note_synchronisation_reviewed |", guide)

    def test_missing_approval_keeps_gate_closed_and_writes_exact_hash_template(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _build_review_candidate(root / "bundle")
            template_path = root / "production-approval-template.json"
            result = finalize_full_body_rig_quality(
                bundle, template_output=template_path
            )

            template = json.loads(template_path.read_text(encoding="utf-8"))
            report = json.loads(
                (bundle / "full-body-performance-report.json").read_text(encoding="utf-8")
            )
            separation = json.loads(
                (bundle / "separation-report.json").read_text(encoding="utf-8")
            )
            approval = json.loads(
                (bundle / "production-approval.json").read_text(encoding="utf-8")
            )
            current_quality_hash = full_body_evidence_sha256(
                bundle / "full-body-performance-report.json"
            )

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(template["status"], "pending_creator_review")
        self.assertFalse(template["creator_approved"])
        self.assertEqual(template["bundle_sha256"], result["bundle_sha256"])
        self.assertEqual(template["quality_report_sha256"], current_quality_hash)
        self.assertEqual(approval["status"], "pending_creator_review")
        self.assertFalse(approval["creator_approved"])
        self.assertTrue(all(value is False for value in approval["review"].values()))
        self.assertTrue(all(value is False for value in template["review"].values()))
        self.assertNotIn("note_synchronisation_reviewed", approval["review"])
        self.assertNotIn("note_synchronisation_reviewed", template["review"])
        recording_check = template["recording_specific_validation"]
        self.assertTrue(recording_check["required_at_each_real_performance_production"])
        self.assertEqual(recording_check["required_audio_source"], "creator_recorded_violin_pcm")
        self.assertIn("CC0 sampled preview audio", recording_check["not_satisfied_by"])
        self.assertEqual(report["premium_character_quality_gate"]["status"], "blocked_pending_visual_character_qa")
        self.assertTrue(report["premium_character_quality_gate"]["release_blockers"])
        self.assertTrue(report["visual_review_required"])
        self.assertEqual(separation["status"], "candidate_ready_for_visual_review")
        self.assertTrue(separation["needs_visual_review"])

    def test_complete_creator_review_passes_only_for_matching_bundle_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _build_review_candidate(root / "bundle")
            approval_source = root / "approval-source.json"
            approval_source.write_text(
                json.dumps(_approved_record(bundle)), encoding="utf-8"
            )

            result = finalize_full_body_rig_quality(
                bundle,
                approval_source=approval_source,
                template_output=root / "template.json",
            )
            report = json.loads(
                (bundle / "full-body-performance-report.json").read_text(encoding="utf-8")
            )
            separation = json.loads(
                (bundle / "separation-report.json").read_text(encoding="utf-8")
            )
            bundle_hash_after_finalize = rig_bundle_sha256(bundle)

        self.assertEqual(result["status"], "approved")
        self.assertEqual(report["premium_character_quality_gate"]["status"], "passed")
        self.assertEqual(report["premium_character_quality_gate"]["release_blockers"], [])
        self.assertFalse(report["visual_review_required"])
        self.assertEqual(report["creator_visual_review"]["status"], "approved")
        self.assertEqual(separation["status"], "approved_for_production")
        self.assertFalse(separation["needs_visual_review"])
        self.assertEqual(bundle_hash_after_finalize, result["bundle_sha256"])

    def test_stale_asset_hash_cannot_unlock_full_body_quality_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _build_review_candidate(root / "bundle")
            approval = _approved_record(bundle)
            approval_source = root / "approval-source.json"
            approval_source.write_text(json.dumps(approval), encoding="utf-8")
            (bundle / "torso.png").write_bytes(b"changed-after-review")

            result = finalize_full_body_rig_quality(
                bundle, approval_source=approval_source
            )
            report = json.loads(
                (bundle / "full-body-performance-report.json").read_text(encoding="utf-8")
            )

        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("does not match the generated full-body rig assets" in x for x in result["blockers"]))
        self.assertEqual(report["premium_character_quality_gate"]["status"], "blocked_pending_visual_character_qa")

    def test_missing_visual_review_field_keeps_gate_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _build_review_candidate(root / "bundle")
            approval = _approved_record(bundle)
            approval["review"]["bow_hand_contact_reviewed"] = False
            approval_source = root / "approval-source.json"
            approval_source.write_text(json.dumps(approval), encoding="utf-8")

            result = finalize_full_body_rig_quality(
                bundle, approval_source=approval_source
            )
            report = json.loads(
                (bundle / "full-body-performance-report.json").read_text(encoding="utf-8")
            )

        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("bow-grip palm" in x for x in result["blockers"]))
        self.assertEqual(report["premium_character_quality_gate"]["status"], "blocked_pending_visual_character_qa")

    def test_stale_technical_report_hash_cannot_unlock_full_body_quality_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = _build_review_candidate(root / "bundle")
            approval_source = root / "approval-source.json"
            approval_source.write_text(
                json.dumps(_approved_record(bundle)), encoding="utf-8"
            )
            report_path = bundle / "full-body-performance-report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["arm_source_alpha_intersection_bridges"]["joint_surface_layer_count"] = 3
            report_path.write_text(json.dumps(report), encoding="utf-8")

            result = finalize_full_body_rig_quality(
                bundle, approval_source=approval_source
            )

        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("does not match the technical full-body QA report" in x for x in result["blockers"]))
        self.assertTrue(any("All four exact source-alpha arm joint bridges" in x for x in result["blockers"]))


if __name__ == "__main__":
    unittest.main()
