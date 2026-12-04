"""Offline tests for unattended four-slot Global Director batch orchestration."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import global_director_batch_builder as builder  # noqa: E402
from slot_registry import SLOT_CATALOG  # noqa: E402


class GlobalDirectorBatchBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.production_date = "2026-12-04"
        self.now = datetime(2026, 12, 4, 1, 0, tzinfo=timezone.utc)
        self.final_path = (
            self.root / ".autopilot" / "daily-batches" / f"{self.production_date}.json"
        )

    def tearDown(self):
        self.temporary.cleanup()

    def _fake_builder(self, root, *, production_date, slot_id, now, dry_run,
                      batch_work_path, defer_batch_publish):
        self.assertTrue(defer_batch_publish)
        self.assertEqual(production_date, self.production_date)
        path = Path(batch_work_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        selected = next(item for item in payload["plans"] if item["slot_id"] == slot_id)
        if slot_id == "real-performance":
            selected.update({
                "slot_status": "blocked",
                "blocked_reason": "Real Performance requires an actual creator-recorded violin WAV.",
            })
        else:
            selected.update({
                "production_date": production_date,
                "slot_status": "ready",
                "title": f"Verified story: {slot_id}",
                "topic": f"Verified music mechanism: {slot_id}",
                "narration_script": "A short four-sentence narration that has been source checked.",
                "sources": [
                    {"source_id": "S001", "url": "https://publisher-one.example/article"},
                    {"source_id": "S002", "url": "https://publisher-two.example/article"},
                ],
            })
            selected.pop("blocked_reason", None)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return {"status": "story_plan_created", "slot_id": slot_id}

    def _fake_director(self, plan, production_date, slot_id, **kwargs):
        result = dict(plan)
        fixture_path = ENGINE / "tests" / "fixtures" / "master-director-procedural-demo.json"
        director_plan = json.loads(fixture_path.read_text(encoding="utf-8"))
        director_plan["production_binding"] = builder._director_binding(plan)
        result["master_director_plan"] = director_plan
        result["slot_status"] = "ready"
        result.pop("blocked_reason", None)
        return result

    def test_prepares_exactly_four_slots_and_publishes_one_complete_batch(self):
        publishes = []
        with patch.object(builder, "_make_director_plan", side_effect=self._fake_director):
            result = builder.prepare_daily_batch(
                self.root,
                self.production_date,
                now=self.now,
                slot_builder=self._fake_builder,
                batch_publisher=lambda root, path, prod_date: publishes.append((root, path, prod_date)) or True,
            )

        self.assertEqual(result["status"], "published_batch")
        self.assertEqual(result["slot_count"], 4)
        self.assertEqual(result["director_plans_ready"], 3)
        self.assertEqual(result["blocked_slots"], 1)
        self.assertEqual(len(publishes), 1)
        payload = json.loads(self.final_path.read_text(encoding="utf-8"))
        self.assertEqual([item["slot_id"] for item in payload["plans"]], list(SLOT_CATALOG))
        self.assertTrue(all(
            item["master_director_plan"]["production_binding"]["production_date"] == self.production_date
            for item in payload["plans"] if item["slot_status"] == "ready"
        ))
        self.assertEqual(payload["plans"][-1]["slot_status"], "blocked")
        self.assertFalse(payload["global_director"]["publishing_enabled"])
        self.assertFalse(payload["global_director"]["copilot_dependency"])

    def test_recovers_completed_story_from_durable_history_without_researching(self):
        self.final_path.parent.mkdir(parents=True, exist_ok=True)
        self.final_path.write_text(
            json.dumps(builder._empty_batch(self.production_date)), encoding="utf-8"
        )
        slot_id = "music-secrets"
        selected = {
            "production_date": self.production_date,
            "slot_id": slot_id,
            "slot_status": "ready",
            "title": "Recovered source-verified story",
            "topic": "An instrument mechanism",
            "narration_script": "A short narration.",
            "sources": [
                {"source_id": "S001", "url": "https://publisher-one.example/article"},
                {"source_id": "S002", "url": "https://publisher-two.example/article"},
            ],
        }
        history = self.root / ".autopilot" / "research-history" / f"{self.production_date}-{slot_id}.json"
        history.parent.mkdir(parents=True)
        history.write_text(json.dumps({
            "status": "story_plan_created",
            "production_date": self.production_date,
            "slot_id": slot_id,
            "selected_plan": selected,
        }), encoding="utf-8")
        calls = []

        def track_other_slots(*args, **kwargs):
            calls.append(kwargs.get("slot_id"))
            return self._fake_builder(*args, **kwargs)

        with patch.object(builder, "_make_director_plan", side_effect=self._fake_director), patch.object(
            builder, "_existing_director_is_valid", side_effect=lambda plan: isinstance(plan.get("master_director_plan"), dict)
        ):
            builder.prepare_daily_batch(
                self.root,
                self.production_date,
                now=self.now,
                slot_builder=track_other_slots,
                batch_publisher=lambda root, path, prod_date: True,
            )

        self.assertNotIn(slot_id, calls)
        self.assertEqual(len(calls), 3)
        payload = json.loads(self.final_path.read_text(encoding="utf-8"))
        recovered = next(item for item in payload["plans"] if item["slot_id"] == slot_id)
        self.assertEqual(recovered["title"], "Recovered source-verified story")
        self.assertIn("master_director_plan", recovered)

    def test_does_not_repeat_a_research_identity_with_only_an_incomplete_claim(self):
        self.final_path.parent.mkdir(parents=True, exist_ok=True)
        self.final_path.write_text(
            json.dumps(builder._empty_batch(self.production_date)), encoding="utf-8"
        )
        slot_id = "music-secrets"
        history = self.root / ".autopilot" / "research-history" / f"{self.production_date}-{slot_id}.json"
        history.parent.mkdir(parents=True)
        history.write_text(json.dumps({
            "status": "researching",
            "reason": "Claim committed before internet discovery.",
            "production_date": self.production_date,
            "slot_id": slot_id,
        }), encoding="utf-8")

        calls = []

        def track_other_slots(*args, **kwargs):
            calls.append(kwargs.get("slot_id"))
            return self._fake_builder(*args, **kwargs)

        with patch.object(builder, "_make_director_plan", side_effect=self._fake_director):
            result = builder.prepare_daily_batch(
                self.root,
                self.production_date,
                now=self.now,
                slot_builder=track_other_slots,
                batch_publisher=lambda root, path, prod_date: True,
            )
        payload = json.loads(self.final_path.read_text(encoding="utf-8"))
        selected = next(item for item in payload["plans"] if item["slot_id"] == slot_id)
        self.assertEqual(selected["slot_status"], "blocked")
        self.assertIn("not repeated", selected["blocked_reason"])
        self.assertEqual(result["slot_count"], 4)
        self.assertNotIn(slot_id, calls)
        self.assertEqual(len(calls), 3)

    def test_idempotent_rerun_does_not_call_provider_or_publish_again(self):
        payload = builder._empty_batch(self.production_date)
        for slot_id, plan in zip(SLOT_CATALOG, payload["plans"]):
            plan["slot_status"] = "blocked"
            plan["blocked_reason"] = "No eligible story passed the verified evidence gate."
        self.final_path.parent.mkdir(parents=True, exist_ok=True)
        self.final_path.write_text(json.dumps(payload), encoding="utf-8")
        publishes = []
        result = builder.prepare_daily_batch(
            self.root,
            self.production_date,
            now=self.now,
            slot_builder=lambda *args, **kwargs: self.fail("completed blocked day must not research again"),
            batch_publisher=lambda *args: publishes.append(True) or True,
        )
        # A completed, terminal four-slot batch is preserved rather than researched again.
        self.assertEqual(result["slot_count"], 4)
        self.assertEqual(publishes, [])


if __name__ == "__main__":
    unittest.main()
