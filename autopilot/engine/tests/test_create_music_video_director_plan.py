import unittest

from create_music_video_director_plan import build_music_video_context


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


if __name__ == "__main__":
    unittest.main()
