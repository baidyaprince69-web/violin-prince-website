import unittest

from create_music_video_director_plan import build_music_video_context, extract_creator_music_map


class MusicVideoDirectorPlanTests(unittest.TestCase):
    def test_context_uses_the_complete_measured_track_and_only_timing_metadata(self):
        context, preferences = build_music_video_context(
            {
                "title": "Midnight Resonance",
                "theme": "A journey from longing to release",
                "creative_brief": "Use an original cinematic visual narrative.",
                "mood": "Intimate, then expansive",
                "emotional_direction": ["longing", "discovery", "release"],
                "creator_preferences": {"typography": "minimal direct-to-image"},
            },
            {
                "duration_seconds": 184.5,
                "bpm": 96.0,
                "confidence": 0.94,
                "beat_times": [0.0, 0.625, 1.25, 183.875],
                "downbeats": [0.0, 2.5, 5.0, 182.5],
            },
        )
        self.assertEqual(context["audio_timing"]["duration_seconds"], 184.5)
        self.assertEqual(context["audio_timing"]["bpm"], 96.0)
        self.assertEqual(context["audio_timing"]["beat_times"][-1], 183.875)
        self.assertEqual(context["title"], "Midnight Resonance")
        self.assertEqual(context["mood"], "Intimate, then expansive")
        self.assertEqual(preferences["typography"], "minimal direct-to-image")
        self.assertNotIn("audio_path", context)
        self.assertNotIn("waveform", context)

    def test_invalid_or_short_timing_data_fails_closed(self):
        brief = {"title": "A song", "theme": "A musical journey"}
        with self.assertRaisesRegex(ValueError, "duration"):
            build_music_video_context(brief, {
                "duration_seconds": 12.0, "bpm": 96.0, "confidence": 0.9,
                "beat_times": [0.0, 0.6],
            })
        with self.assertRaisesRegex(ValueError, "beat confidence"):
            build_music_video_context(brief, {
                "duration_seconds": 120.0, "bpm": 96.0, "confidence": 0.1,
                "beat_times": [0.0, 0.6],
            })


class CreatorAudioMapExtractionTests(unittest.TestCase):
    def make_sync(self):
        return {
            "audio_attached": True,
            "source": "decoded_audio",
            "event_map_source": "creator_recording_pitch_analysis",
            "note_analysis_status": "passed",
            "duration_seconds": 184.5,
            "bpm": 96.0,
            "confidence": 0.94,
            "beat_times": [0.0, 0.625, 1.25, 183.875],
            "downbeats": [0.0, 2.5, 5.0, 182.5],
            "onsets": [0.2, 1.1, 2.0, 3.0],
            "note_events": [
                {"time": 0.2, "note": 64, "velocity": 80, "duration_seconds": 0.5},
                {"time": 1.1, "note": 67, "velocity": 76, "duration_seconds": 0.5},
                {"time": 2.0, "note": 69, "velocity": 84, "duration_seconds": 0.5},
                {"time": 3.0, "note": 71, "velocity": 82, "duration_seconds": 0.5},
            ],
        }

    def test_extracts_full_creator_event_map_without_dropping_note_data(self):
        sync = self.make_sync()
        project = {
            "duration_seconds": 184.5,
            "scenes": [
                {"character_actions": {"violin-prince": {"visible": True, "music_sync": sync}}},
                {"character_actions": {"violin-prince": {"visible": False}}},
            ],
        }
        result = extract_creator_music_map(project)
        self.assertEqual(result["event_map_source"], "creator_recording_pitch_analysis")
        self.assertEqual(result["audio_source"], "creator_recorded_violin")
        self.assertEqual(result["note_events"], sync["note_events"])
        self.assertEqual(len(result["note_events"]), 4)
        context, _preferences = build_music_video_context(
            {"title": "Midnight Resonance", "theme": "A journey from longing to release"},
            result,
        )
        self.assertEqual(context["audio_timing"]["duration_seconds"], 184.5)
        self.assertNotIn("audio_path", context)
        self.assertNotIn("note_events", context["audio_timing"])

    def test_rejects_preview_grid_and_missing_note_analysis(self):
        sync = self.make_sync()
        sync["audio_attached"] = False
        with self.assertRaisesRegex(ValueError, "no attached creator-audio"):
            extract_creator_music_map({
                "scenes": [{"character_actions": {"violin-prince": {"music_sync": sync}}}]
            })

        sync = self.make_sync()
        sync["note_events"] = sync["note_events"][:3]
        with self.assertRaisesRegex(ValueError, "at least four"):
            extract_creator_music_map({
                "scenes": [{"character_actions": {"violin-prince": {"music_sync": sync}}}]
            })

    def test_rejects_sampled_arrangement_maps_as_creator_recordings(self):
        sync = self.make_sync()
        sync["event_map_source"] = "sampled_violin_arrangement_note_events"
        with self.assertRaisesRegex(ValueError, "creator-recording pitch analysis"):
            extract_creator_music_map({
                "scenes": [{"character_actions": {"violin-prince": {"music_sync": sync}}}]
            })

    def test_rejects_inconsistent_performer_maps(self):
        first = self.make_sync()
        second = self.make_sync()
        second["beat_times"] = [0.0, 0.7, 1.4, 183.875]
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            extract_creator_music_map({
                "scenes": [
                    {"character_actions": {"violin-prince": {"music_sync": first}}},
                    {"character_actions": {"violin-prince": {"music_sync": second}}},
                ]
            })


if __name__ == "__main__":
    unittest.main()
