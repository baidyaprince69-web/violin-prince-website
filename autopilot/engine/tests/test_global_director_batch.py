"""Offline contract tests for unattended Global Director batch preparation."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import run as engine  # noqa: E402
import global_director_batch as generator  # noqa: E402
from master_creative_director import DIRECTOR_CONTRACT_VERSION  # noqa: E402
from slot_registry import SLOT_CATALOG, load_daily_batch  # noqa: E402


class GlobalDirectorBatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.now = datetime(2026, 12, 4, 4, 5, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.saved_work, self.saved_out, self.saved_images = engine.WORK, engine.OUT, engine.IMAGES
        self.env = patch.dict(os.environ, {
            "AUTOPILOT_TEXT_PROVIDER": "freellmapi",
            "MASTER_DIRECTOR_PROVIDER": "freellmapi",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        engine.WORK, engine.OUT, engine.IMAGES = self.saved_work, self.saved_out, self.saved_images
        self.temporary.cleanup()

    def _batch_path(self, date="2026-12-04"):
        return self.root / ".autopilot" / "daily-batches" / f"{date}.json"

    def test_generator_refuses_retired_copilot_or_unspecified_provider(self):
        os.environ["AUTOPILOT_TEXT_PROVIDER"] = "copilot"
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "AUTOPILOT_TEXT_PROVIDER"):
            generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertFalse(self._batch_path().exists())

    def test_existing_date_batch_is_never_overwritten(self):
        path = self._batch_path()
        path.parent.mkdir(parents=True)
        original = {
            "schema_version": 1,
            "production_date": "2026-12-04",
            "plans": [
                {
                    "production_date": "2026-12-04",
                    "slot_id": slot,
                    "slot_status": "blocked",
                    "blocked_reason": "Existing reviewed batch; preserve it.",
                }
                for slot in SLOT_CATALOG
            ],
        }
        path.write_text(json.dumps(original), encoding="utf-8")
        before = path.read_bytes()
        result = generator.build_global_director_batch(
            self.root, production_date="2026-12-04", now=self.now, dry_run=True
        )
        self.assertEqual(result["status"], "existing_batch_preserved")
        self.assertEqual(path.read_bytes(), before)

    def test_existing_run_claim_requires_reconciliation_not_repeat_research(self):
        path = self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"status": "researching"}), encoding="utf-8")
        with patch.object(engine, "research") as research:
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertEqual(result["status"], "reconciliation_required")
        research.assert_not_called()

    def test_generates_exact_four_distinct_slot_plans_with_master_director_contract(self):
        groups = [
            {"group_id": f"G{i}", "topic_hint": f"distinct music topic {i}", "sources": []}
            for i in range(4)
        ]

        def build_plan(slot_id, production_date, research_items, story_groups, recent_topics, now):
            group = story_groups[0]
            return {
                "production_date": production_date,
                "slot_id": slot_id,
                "slot_status": "ready",
                "title": f"Story for {slot_id}",
                "topic": f"Independent verified topic {slot_id}",
                "narration_script": "A validated four sentence narration for this story.",
                "source_group": {"group_id": group["group_id"]},
                "sources": [],
            }

        def director_plan(plan, *, production_date, slot_id, batch_sha256):
            return {
                "schema_version": 2,
                "render_mode": "procedural_2d",
                "_director_provider": {
                    "provider": "freellmapi",
                    "contract_version": DIRECTOR_CONTRACT_VERSION,
                    "routed_via": "kilo",
                },
                "storyboard": {"duration_seconds": 32, "shots": [{"id": f"shot-{i}"} for i in range(8)]},
            }

        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[{"title": "fresh research lead"}]),
            patch.object(engine, "discover_source_first_story_groups", return_value=groups),
            patch.object(generator, "_build_ready_plan", side_effect=build_plan),
            patch.object(generator, "_director_for_plan", side_effect=director_plan),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["ready_slots"], 4)
        payload = json.loads(self._batch_path().read_text(encoding="utf-8"))
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        self.assertEqual(len(plans), 4)
        self.assertEqual({item["slot_id"] for item in plans}, set(SLOT_CATALOG))
        self.assertEqual(len({item["source_group"]["group_id"] for item in plans}), 4)
        self.assertTrue(all(item["master_director_plan"]["render_mode"] == "procedural_2d" for item in plans))
        self.assertEqual(payload["generation_mode"], "unattended_global_director")
        record = json.loads(
            (self.root / ".autopilot" / "global-director-runs" / "2026-12-04.json").read_text(encoding="utf-8")
        )
        self.assertFalse(record["copilot_dependency"])
        self.assertFalse(record["publishing_enabled"])

    def test_insufficient_verified_story_groups_yields_four_honestly_blocked_slots(self):
        with (
            patch.object(engine, "all_researched_topics", return_value=[]),
            patch.object(engine, "research", return_value=[]),
            patch.object(engine, "discover_source_first_story_groups", return_value=[]),
        ):
            result = generator.build_global_director_batch(
                self.root, production_date="2026-12-04", now=self.now, dry_run=True
            )
        self.assertEqual(result["ready_slots"], 0)
        self.assertEqual(len(result["blocked_slots"]), 4)
        plans = load_daily_batch(self._batch_path(), expected_date="2026-12-04")
        self.assertTrue(all(item["slot_status"] == "blocked" for item in plans))
        self.assertTrue(all(item.get("blocked_reason") for item in plans))

    def test_date_must_be_canonical(self):
        with self.assertRaisesRegex(generator.GlobalDirectorBatchError, "YYYY-MM-DD"):
            generator.build_global_director_batch(
                self.root, production_date="04-12-2026", now=self.now, dry_run=True
            )


if __name__ == "__main__":
    unittest.main()
