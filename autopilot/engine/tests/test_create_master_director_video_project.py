import json,tempfile,unittest
from pathlib import Path
from create_master_director_video_project import DirectorVideoProjectError,create_master_director_video_project

def make_plan(duration=24):
    shots=[]
    for i in range(8):
        shot_duration=duration/8
        start=i*shot_duration
        shots.append({
          "id":f"shot-{i+1:02d}","start_seconds":start,"end_seconds":start+shot_duration,
          "purpose":"hook" if i==0 else "ending" if i==7 else "reveal",
          "visual_subject":f"Violin performance beat {i+1}",
          "setting":"A concert hall with moving stage lights",
          "visual_description":f"Distinct visual and camera beat {i+1}.",
          "composition":"Full-body performer centred with separate stage depth.",
          "camera":{"shot_size":["wide","medium","close_up"][i%3],"angle":"front three-quarter",
                    "movement":["dolly_in","truck_left","orbit","tilt"][i%4],"focus":"Violin player and bow"},
          "animation":{"subject_action":"The violin performer bows and fingers in time.",
                       "environment_motion":"Stage lighting and particles move separately.",
                       "graphic_action":"","depth_motion":"Foreground and background move at different rates.",
                       "motion_rationale":"Movement follows the phrase."},
          "procedural_scene":{"environment":"concert_stage","objects":[
            {"id":f"violin-{i}" if i in {0, 7} else f"orb-{i}","kind":"violin" if i in {0, 7} else "orb","x":.25,"y":.35,"size":48 if i in {0, 7} else 22,"color":"#DDAA55","motion":"sway" if i in {0, 7} else "pulse","period_seconds":1.8,"depth_plane":"midground"},
            {"id":f"spark-{i}","kind":"spark","x":.75,"y":.62,"size":16,"color":"#AABBCC","motion":"float","period_seconds":2.2,"depth_plane":"foreground"}]},
          "character_action":{"visible":i in {0, 1, 4, 7},"gesture":"violin_performance","expression":"happy" if i == 4 else "focused","loop":True,"cycle_duration_seconds":2.4},
          "transition_to_next":"match_cut" if i==0 else "whip_pan" if i==1 else "cut" if i<7 else "none",
          "narration_cue":f"Approved narration beat {i+1}","music_cue":f"Measured violin phrase {i+1}","graphic_data":({"type":"comparison","title":"STRING LENGTH","items":["Longer span","Shorter span"]} if i==2 else {"type":"signal_path","title":"VIBRATION PATH","items":["Bridge","Top plate","Body"]} if i==4 else None),
        })
    return {
      "schema_version":2,"render_mode":"procedural_2d",
      "story_understanding":{"central_truth":"A full-body violin performance follows the measured phrase.",
       "viewer_question":"How does the player shape the phrase?","emotional_arc":["anticipation","expression","resolution"],
       "key_revelations":["Bow travel","Finger articulation"]},
      "visual_concept":{"concept_name":"Resonant Hall","visual_metaphor":"Light moves with the phrase.",
       "creative_rationale":"The hall responds to the music.","art_direction":"Original cinematic concert stage.",
       "palette":{"dominant":"#12182A","secondary":"#CED8E2","accent":"#DDAA55","harmony":"temperature_contrast",
                  "reasoning":"Cool hall with warm accents.","contrast_strategy":"High contrast and readable space."},
       "lighting_plan":"Warm key with cool rim.","composition_language":"Full-body, instrument and depth."},
      "storyboard":{"duration_seconds":duration,"shots":shots},
      "edit_direction":{"pacing":"Measured phrases.","transition_language":"Directed match cuts and whip pans.",
       "typography":"Minimal readable type.","sound_design":"Restrained stage ambience.","music_mood":"Expressive solo violin.",
       "music_sync_cues":[{"time_seconds":6,"event":"Phrase reveal","reason":"Measured downbeat."},
                          {"time_seconds":12,"event":"Middle phrase","reason":"Measured downbeat."},
                          {"time_seconds":21,"event":"Final resolution","reason":"Measured downbeat."}],
       "final_payoff":"Resolve on the performer and final note."},
    }

def make_base_project(duration=24):
    roles=["torso","head","left_upper_arm","left_forearm","left_hand","right_upper_arm","right_forearm","right_hand",
      "left_thigh","left_calf","left_foot","right_thigh","right_calf","right_foot",
      "finger_index","finger_index_middle","finger_index_tip","finger_middle","finger_middle_middle","finger_middle_tip",
      "finger_ring","finger_ring_middle","finger_ring_tip","finger_little","finger_little_middle","finger_little_tip"]
    beats=[round(i*.75,5) for i in range(int(duration/.75))]
    notes=[{"time":round(i*.75+.1,5),"note":60+i%12,"velocity":84,"duration_seconds":.42} for i in range(int(duration/.75))]
    sync={"status":"passed","source":"sampled_violin_cc0","audio_attached":True,"bpm":80.0,"confidence":.95,
      "duration_seconds":duration,"beat_times":beats,"downbeats":beats[::4],
      "onsets":[n["time"] for n in notes],"note_events":notes,"event_map_source":"sampled_violin_arrangement_note_events"}
    character={"id":"violin-prince","performance":{"instrument_performance":True},
      "layers":[{"id":r,"role":r,"src":"assets/"+r+".png"} for r in roles],
      "props":{"violin":{"id":"violin","src":"violin.png"},"bow":{"id":"bow","src":"bow.png"}}}
    return {"schema_version":4,"render_mode":"preview_only","duration_seconds":duration,
      "publishing":{"enabled":False,"preview_only":True,"schedule_enabled":False},
      "characters":[character],"scenes":[{"id":"base","start":0,"duration":duration,
        "character_actions":{"violin-prince":{"visible":True,"instrument_performance":True,
          "gesture":"violin_performance","expression":"focused","x":46,"y":58,"scale":.84,"music_sync":sync}}}]}

class MasterDirectorVideoProjectTests(unittest.TestCase):
    def test_compiles_eight_full_body_scenes_and_local_audio_maps(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=root/"base.json"; plan=root/"plan.json"; out=root/"project.json"
            base_project=make_base_project()
            base.write_text(json.dumps(base_project),encoding="utf-8")
            plan.write_text(json.dumps(make_plan()),encoding="utf-8")
            result=create_master_director_video_project(base,plan,out)
            project=json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["shot_count"],8); self.assertFalse(result["rendered"])
        self.assertFalse(result["published"]); self.assertFalse(result["production_approved"])
        self.assertEqual(len(project["scenes"]),8)
        self.assertTrue(all(s["visual_mode"]=="full_body_performance" for s in project["scenes"]))
        self.assertEqual(project["characters"],base_project["characters"])
        self.assertTrue(project["diagnostics"]["character_rig_manifest_preserved"])
        self.assertTrue(project["diagnostics"]["camera_linked_environment_depth"])
        self.assertEqual(project["diagnostics"]["story_depth_plane_object_count"],16)
        self.assertGreaterEqual(sum(any(item.get("kind")=="violin" for item in scene["stagecraft"]["objects"]) for scene in project["scenes"]),2)
        self.assertTrue(project["diagnostics"]["story_depth_plane_assignments_complete"])
        self.assertEqual(project["scenes"][0]["stagecraft"]["objects"][0]["depth_plane"],"midground")
        self.assertEqual(project["scenes"][0]["stagecraft"]["objects"][1]["depth_plane"],"foreground")
        self.assertEqual(project["scenes"][-1]["start"]+project["scenes"][-1]["duration"],24)
        self.assertEqual(project["scenes"][3]["character_actions"]["violin-prince"]["gesture"],"violin_performance")
        self.assertEqual(project["scenes"][3]["character_actions"]["violin-prince"]["music_sync"]["beat_times"][0],0)
        hidden=project["scenes"][2]["character_actions"]["violin-prince"]
        self.assertFalse(hidden["visible"])
        self.assertEqual(project["scenes"][2]["visual_composition"]["layout"],"graphic_full_overlay")
        self.assertTrue(project["scenes"][4]["character_actions"]["violin-prince"]["visible"])
        self.assertEqual(project["scenes"][4]["character_actions"]["violin-prince"]["expression"],"happy")
        self.assertEqual(project["scenes"][4]["visual_composition"]["layout"],"graphic_left_presenter_right")
        self.assertEqual(project["scenes"][4]["character_actions"]["violin-prince"]["x"],315)
        self.assertEqual(project["scenes"][4]["character_actions"]["violin-prince"]["scale"],0.56)
        self.assertEqual(project["scenes"][0]["stagecraft"]["music_sync_cues"],[])
        cue=project["scenes"][2]["stagecraft"]["music_sync_cues"][0]
        self.assertEqual(cue["time_seconds"],6)
        self.assertEqual(cue["requested_time_seconds"],6)
        self.assertEqual(cue["source_time_seconds"],6)
        self.assertEqual(cue["alignment_error_seconds"],0)
        self.assertEqual(cue["timing_source"],"decoded_audio_beat_grid")
        self.assertEqual(project["diagnostics"]["music_sync_cue_count"],3)
        self.assertTrue(project["diagnostics"]["measured_audio_sync_verified"])
        self.assertTrue(project["diagnostics"]["test_only_audio"])
        self.assertFalse(project["publishing"]["enabled"])

    def test_eight_shot_fixture_routes_supporting_cast_through_shot_local_builtin_midi(self):
        fixture_path=Path(__file__).parent/"fixtures"/"master-director-fullbody-integration-demo.json"
        plan=json.loads(fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(len(plan["storyboard"]["shots"]),8)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project()
            bp=root/"base.json"; pp=root/"plan.json"; out=root/"project.json"
            bp.write_text(json.dumps(base),encoding="utf-8")
            pp.write_text(json.dumps(plan),encoding="utf-8")
            result=create_master_director_video_project(bp,pp,out)
            project=json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["shot_count"],8)
        self.assertFalse(result["rendered"])
        self.assertFalse(result["published"])
        self.assertFalse(result["production_approved"])
        scenes={scene["id"]:scene for scene in project["scenes"]}
        expected={
            "director-shot-01":[0,1.5,2.25],
            "director-shot-02":[0,1.5,2.25],
            "director-shot-08":[0,0.75,2.25],
        }
        actual={shot_id for shot_id,scene in scenes.items() if "three_d_characters" in scene}
        self.assertEqual(actual,set(expected))
        for shot_id,note_times in expected.items():
            request=scenes[shot_id]["three_d_characters"]
            self.assertEqual(request["purpose"],"review")
            self.assertEqual(request["left_role"],"educator")
            self.assertEqual(request["right_role"],"musician")
            self.assertTrue(request["performance_demo"])
            timeline=request["performance_timeline"]
            self.assertEqual(timeline["event_map_source"],"builtin_midi_arrangement")
            self.assertEqual(timeline["source"],"midi:builtin-sampled-violin-arrangement.mid")
            self.assertEqual(timeline["duration_seconds"],3.0)
            self.assertEqual(timeline["bpm"],80.0)
            self.assertEqual(len(timeline["beat_times"]),4)
            self.assertEqual([event["time"] for event in timeline["note_events"]],note_times)
        diagnostics=project["diagnostics"]
        self.assertEqual(diagnostics["three_d_character_review_scene_count"],3)
        self.assertEqual(diagnostics["three_d_character_performance_scene_count"],3)
        self.assertTrue(project["publishing"]["preview_only"])
        self.assertFalse(project["publishing"]["enabled"])
        self.assertFalse(project["publishing"]["schedule_enabled"])

    def test_optional_3d_supporting_scene_receives_creator_recording_pitch_events(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(); plan=make_plan()
            sync=base["scenes"][0]["character_actions"]["violin-prince"]["music_sync"]
            sync["source"]="creator_uploaded_pcm_autocorrelation"
            sync["event_map_source"]="creator_recording_pitch_analysis"
            sync["note_analysis_status"]="passed"
            sync["note_analysis_source"]="creator_uploaded_pcm_autocorrelation"
            plan["storyboard"]["shots"][0]["supporting_character_scene"]={
                "left_role":"educator","right_role":"musician",
                "musician_action":"violin_performance",
                "reason":"Show a supporting violinist during the demonstrated fingering phrase."
            }
            plan["storyboard"]["shots"][2]["supporting_character_scene"]={
                "left_role":"educator","right_role":"musician",
                "musician_action":"explaining",
                "reason":"Use an educator and listening musician to compare the two string lengths."
            }
            bp=root/"base.json"; pp=root/"plan.json"; out=root/"project.json"
            bp.write_text(json.dumps(base),encoding="utf-8")
            pp.write_text(json.dumps(plan),encoding="utf-8")
            result=create_master_director_video_project(bp,pp,out)
            project=json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["shot_count"],8)
        self.assertEqual(project["diagnostics"]["three_d_character_review_scene_count"],2)
        self.assertEqual(project["diagnostics"]["three_d_character_performance_scene_count"],1)
        performance_scene=project["scenes"][0]
        request=performance_scene["three_d_characters"]
        self.assertEqual(request["purpose"],"review")
        self.assertEqual(request["left_role"],"educator")
        self.assertEqual(request["right_role"],"musician")
        self.assertTrue(request["performance_demo"])
        timeline=request["performance_timeline"]
        self.assertEqual(timeline["event_map_source"],"creator_recording_pitch_analysis")
        self.assertEqual(timeline["source"],"creator_uploaded_pcm_autocorrelation")
        self.assertEqual(timeline["duration_seconds"],3.0)
        self.assertEqual(len(timeline["note_events"]),4)
        self.assertGreaterEqual(len(timeline["beat_times"]),2)
        explanation=project["scenes"][2]["three_d_characters"]
        self.assertFalse(explanation["performance_demo"])
        self.assertNotIn("performance_timeline",explanation)
        self.assertFalse(project["publishing"]["enabled"])
        self.assertFalse(project["publishing"]["schedule_enabled"])

    def test_3d_violin_performance_uses_shot_local_builtin_midi_without_a_recording(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(); plan=make_plan()
            for shot_index in (0, 1):
                plan["storyboard"]["shots"][shot_index]["supporting_character_scene"]={
                    "left_role":"educator","right_role":"musician",
                    "musician_action":"violin_performance",
                    "reason":"Use the system's registered built-in violin MIDI phrase."
                }
            bp=root/"base.json"; pp=root/"plan.json"; out=root/"project.json"
            bp.write_text(json.dumps(base),encoding="utf-8")
            pp.write_text(json.dumps(plan),encoding="utf-8")
            create_master_director_video_project(bp,pp,out)
            project=json.loads(out.read_text(encoding="utf-8"))
        first=project["scenes"][0]["three_d_characters"]["performance_timeline"]
        second=project["scenes"][1]["three_d_characters"]["performance_timeline"]
        self.assertEqual(first["event_map_source"],"builtin_midi_arrangement")
        self.assertEqual(first["source"],"midi:builtin-sampled-violin-arrangement.mid")
        self.assertEqual(first["duration_seconds"],3.0)
        self.assertEqual(first["bpm"],80.0)
        self.assertEqual(first["confidence"],1.0)
        self.assertEqual(len(first["beat_times"]),4)
        self.assertEqual(len(first["note_events"]),3)
        self.assertEqual([item["time"] for item in first["note_events"]],[0,1.5,2.25])
        self.assertEqual(second["event_map_source"],"builtin_midi_arrangement")
        self.assertEqual(second["duration_seconds"],3.0)
        self.assertEqual([item["time"] for item in second["note_events"]],[0,1.5,2.25])
        self.assertNotEqual(first["source"],"creator_uploaded_pcm_autocorrelation")
        self.assertFalse(project["publishing"]["enabled"])
        self.assertFalse(project["publishing"]["schedule_enabled"])

    def test_3d_violin_performance_rejects_unrelated_audio_maps_without_source_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(); plan=make_plan()
            sync=base["scenes"][0]["character_actions"]["violin-prince"]["music_sync"]
            sync["source"]="uploaded_audio_pitch_analysis"
            sync["event_map_source"]="other_pitch_analysis"
            plan["storyboard"]["shots"][0]["supporting_character_scene"]={
                "left_role":"educator","right_role":"musician",
                "musician_action":"violin_performance",
                "reason":"A test request with an unrelated audio event map."
            }
            bp=root/"base.json"; pp=root/"plan.json"
            bp.write_text(json.dumps(base),encoding="utf-8")
            pp.write_text(json.dumps(plan),encoding="utf-8")
            with self.assertRaisesRegex(DirectorVideoProjectError,"creator-recording pitch analysis or the exact built-in"):
                create_master_director_video_project(bp,pp,root/"out.json")

    def test_full_length_music_video_compiles_over_sixty_seconds_with_frozen_rig(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(90); plan=make_plan(90)
            plan["production_format"]="music_video"
            plan["music_video_director_version"]="violin-prince-music-video-director-v1"
            for shot in plan["storyboard"]["shots"]:
                shot["narration_cue"]=""
            bp=root/"base.json"; pp=root/"plan.json"; out=root/"project.json"
            bp.write_text(json.dumps(base),encoding="utf-8")
            pp.write_text(json.dumps(plan),encoding="utf-8")
            result=create_master_director_video_project(bp,pp,out)
            project=json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["duration_seconds"],90)
        self.assertEqual(result["shot_count"],8)
        self.assertEqual(project["diagnostics"]["production_format"],"music_video")
        self.assertEqual(project["scenes"][-1]["start"]+project["scenes"][-1]["duration"],90)
        self.assertEqual(project["characters"],base["characters"])
        self.assertTrue(project["diagnostics"]["character_rig_manifest_preserved"])
        self.assertEqual(project["diagnostics"]["story_depth_plane_object_count"],16)
        self.assertTrue(project["diagnostics"]["camera_linked_environment_depth"])
        self.assertFalse(project["publishing"]["enabled"])
        self.assertFalse(project["publishing"]["schedule_enabled"])

    def test_duration_mismatch_is_rejected_without_stretching(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(); plan=make_plan()
            plan["storyboard"]["duration_seconds"]=32
            # Keep the mismatch fixture internally valid: eight contiguous four-second
            # shots cover the 32-second storyboard while the decoded base audio stays 24s.
            for index, shot in enumerate(plan["storyboard"]["shots"]):
                shot["start_seconds"]=index*4
                shot["end_seconds"]=(index+1)*4
            bp=root/"base.json"; pp=root/"plan.json"
            bp.write_text(json.dumps(base)); pp.write_text(json.dumps(plan))
            with self.assertRaisesRegex(DirectorVideoProjectError,"must match decoded audio"):
                create_master_director_video_project(bp,pp,root/"out.json")

    def test_missing_bow_prop_blocks_the_handoff(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project(); base["characters"][0]["props"].pop("bow")
            bp=root/"base.json"; pp=root/"plan.json"
            bp.write_text(json.dumps(base)); pp.write_text(json.dumps(make_plan()))
            with self.assertRaisesRegex(DirectorVideoProjectError,"both violin and bow"):
                create_master_director_video_project(bp,pp,root/"out.json")

    def test_low_confidence_audio_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); base=make_base_project()
            base["scenes"][0]["character_actions"]["violin-prince"]["music_sync"]["confidence"]=.1
            bp=root/"base.json"; pp=root/"plan.json"
            bp.write_text(json.dumps(base)); pp.write_text(json.dumps(make_plan()))
            with self.assertRaisesRegex(DirectorVideoProjectError,"confidence"):
                create_master_director_video_project(bp,pp,root/"out.json")

if __name__=="__main__": unittest.main()
