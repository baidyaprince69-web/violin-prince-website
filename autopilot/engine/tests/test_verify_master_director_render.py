import unittest
from verify_master_director_render import scene_for_interval, presenter_visible_in_scene, bow_slide_motion_verified, production_review_metadata, RenderVerificationError

class MasterDirectorRenderVerifierTests(unittest.TestCase):
    def test_intervals_never_cross_shot_boundaries(self):
        scenes=[{"id":"a","start":0,"duration":3},{"id":"b","start":3,"duration":3}]
        self.assertEqual(scene_for_interval(scenes,.5,.75)["id"],"a")
        self.assertIsNone(scene_for_interval(scenes,2.75,3.0))
        self.assertEqual(scene_for_interval(scenes,3.0,3.25)["id"],"b")

    def test_performer_visibility_is_taken_from_each_director_shot(self):
        visible={"id":"opening","character_actions":{"violin-prince":{"visible":True}}}
        hidden={"id":"mechanism","character_actions":{"violin-prince":{"visible":False}}}
        self.assertTrue(presenter_visible_in_scene(visible,"violin-prince"))
        self.assertFalse(presenter_visible_in_scene(hidden,"violin-prince"))

    def test_missing_visibility_is_rejected_instead_of_defaulting_to_visible(self):
        with self.assertRaisesRegex(Exception,"explicit character visibility"):
            presenter_visible_in_scene({"id":"missing","character_actions":{}},"violin-prince")

    def test_measured_bow_slide_requires_travel_attachment_grip_and_no_free_translation(self):
        valid = {
            "bow_attached_tip_travel_range_px": 31.5,
            "presenter_bow_attached_transform_track_count": 1,
            "bow_grip_attachment_error_max_px": 0.25,
            "presenter_bow_translation_track_count": 0,
        }
        self.assertTrue(bow_slide_motion_verified(valid))

        for key, value in (
            ("bow_attached_tip_travel_range_px", 25.99),
            ("presenter_bow_attached_transform_track_count", 0),
            ("bow_grip_attachment_error_max_px", 0.51),
            ("bow_grip_attachment_error_max_px", None),
            ("presenter_bow_translation_track_count", 1),
        ):
            candidate = {**valid, key: value}
            with self.subTest(key=key, value=value):
                self.assertFalse(bow_slide_motion_verified(candidate))

    def test_music_video_qa_treats_narration_as_not_applicable(self):
        project = {
            "diagnostics": {"production_format": "music_video"},
            "scenes": [
                {"id": "opening", "narration_cue": ""},
                {"id": "resolution", "narration_cue": None},
            ],
        }
        result = production_review_metadata(project, "creator_recorded_violin")
        self.assertEqual(result["production_format"], "music_video")
        self.assertTrue(result["non_narrated_music_video_verified"])
        self.assertTrue(result["creator_recorded_violin_verified"])
        self.assertIsNone(result["approved_narration_present"])
        self.assertFalse(result["production_ready"])
        self.assertIn("human visual review", result["production_blocker"])

    def test_music_video_qa_rejects_unintended_narration(self):
        project = {
            "diagnostics": {"production_format": "music_video"},
            "scenes": [{"id": "opening", "narration_cue": "This is a narrated sentence."}],
        }
        with self.assertRaisesRegex(RenderVerificationError, "non-narrated"):
            production_review_metadata(project, "creator_recorded_violin")


if __name__=="__main__": unittest.main()
