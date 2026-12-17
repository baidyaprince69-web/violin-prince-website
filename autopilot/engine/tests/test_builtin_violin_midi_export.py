from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "animation2d" / "tools" / "export_builtin_violin_midi.py"
SPEC = importlib.util.spec_from_file_location("export_builtin_violin_midi", SCRIPT)
EXPORTER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(EXPORTER)


class BuiltinViolinMidiExportTests(unittest.TestCase):
    def test_exports_the_systems_existing_24_second_phrase(self):
        data, info = EXPORTER.build_builtin_violin_midi()
        self.assertEqual(data[:4], b"MThd")
        self.assertEqual(info["source"], "violin_sampler._events")
        self.assertEqual(info["bpm"], 80)
        self.assertEqual(info["duration_seconds"], 24)
        self.assertEqual(info["total_beats"], 32)
        self.assertEqual(info["note_count"], 24)
        self.assertTrue(all(0 <= event["note"] <= 127 for event in info["notes"]))
        self.assertTrue(all(1 <= event["velocity"] <= 127 for event in info["notes"]))

    def test_seed_changes_arrangement_not_total_duration(self):
        _a, first = EXPORTER.build_builtin_violin_midi("seed-a")
        _b, second = EXPORTER.build_builtin_violin_midi("seed-b")
        self.assertEqual(first["total_beats"], second["total_beats"])
        self.assertEqual(first["duration_seconds"], second["duration_seconds"])
        self.assertNotEqual(first["notes"], second["notes"])


if __name__ == "__main__":
    unittest.main()
