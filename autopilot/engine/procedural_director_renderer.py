"""Build procedural Motion scenes directly from a Master Creative Director v3 plan.

No remotely generated or AI-generated scene images are accepted. Approved local vector
illustrations may be rendered deterministically as transparent PNG overlays. The renderer
translates each authored shot into an animated environment, authored moving vector objects,
a whole-scene camera track, kinetic graphics and (where requested) the existing articulated
Violin Prince presenter rig.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

from PIL import Image

from character_presenter import attach_violin_prince_presenter
from illustration_asset_factory import prepare_character_assets
from mint_asset_library import VisualAssetDownloadError, stage_mint_cc0_image
from local_vector_illustrator import (
    MODES as LOCAL_VECTOR_MODES,
    RENDERER_VERSION as LOCAL_VECTOR_RENDERER_VERSION,
    render_scene as render_local_vector_scene,
)
from visual_asset_picker import load_catalog, pick_visual_assets
from visual_asset_placer import smart_place_visual_assets
from master_creative_director import (
    DirectorPlanError,
    require_valid_director_plan,
)


class ProceduralDirectorError(RuntimeError):
    """Raised when a procedural Director plan cannot become a Motion project."""


class VisualPlateRenderError(RuntimeError):
    """Raised when a catalogued local visual plate cannot be staged safely."""


ENGINE_DIR = Path(__file__).resolve().parent
LOCAL_VECTOR_SOURCE_PATH = "autopilot/engine/local_vector_illustrator.py"


def stage_local_vector_plate(
    asset_id: str,
    source: dict[str, Any],
    director_plan: dict[str, Any],
    project_dir: str | Path,
) -> dict[str, Any]:
    """Render one catalogued original vector plate as a transparent, local PNG."""
    if not re.fullmatch(r"plate\.[a-z0-9]+(?:[.-][a-z0-9]+)*", str(asset_id or "")):
        raise VisualPlateRenderError("Local vector plate asset ID is not a catalogued plate ID.")
    if not isinstance(source, dict) or source.get("kind") != "local_vector_mode":
        raise VisualPlateRenderError("Selected visual plate does not declare a local vector source.")
    if source.get("path") != LOCAL_VECTOR_SOURCE_PATH:
        raise VisualPlateRenderError("Selected visual plate source path is not allow-listed.")
    visual_mode = str(source.get("visual_mode") or "").strip().casefold()
    if visual_mode not in LOCAL_VECTOR_MODES:
        raise VisualPlateRenderError("Selected visual plate mode is not supported by the local illustrator.")

    filename = asset_id.replace(".", "-") + ".png"
    relative_path = Path("assets") / "visual-plates" / "local-vector" / filename
    root = Path(project_dir).expanduser().resolve()
    target = (root / relative_path).resolve()
    if root not in target.parents:
        raise VisualPlateRenderError("Local vector plate path escapes the render project.")
    target.parent.mkdir(parents=True, exist_ok=True)

    if not target.is_file():
        try:
            render_local_vector_scene(
                {"visual_mode": visual_mode},
                0,
                director_plan,
                target,
                transparent_background=True,
            )
        except Exception as exc:
            raise VisualPlateRenderError(
                f"Local vector plate {asset_id} could not be rendered: {exc}"
            ) from exc

    try:
        with Image.open(target) as image:
            image.load()
            if image.format != "PNG" or image.mode != "RGBA" or image.size != (1024, 1792):
                raise VisualPlateRenderError(
                    f"Local vector plate {asset_id} must be a 1024x1792 RGBA PNG."
                )
            alpha = image.getchannel("A")
            alpha_min, alpha_max = alpha.getextrema()
            if alpha_min != 0 or alpha_max <= 0 or alpha.getbbox() is None:
                raise VisualPlateRenderError(
                    f"Local vector plate {asset_id} must contain visible artwork on a transparent background."
                )
    except VisualPlateRenderError:
        raise
    except Exception as exc:
        raise VisualPlateRenderError(
            f"Local vector plate {asset_id} is not a readable PNG."
        ) from exc

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return {
        "relative_path": relative_path.as_posix(),
        "absolute_path": target,
        "sha256": digest,
        "width": 1024,
        "height": 1792,
        "visual_mode": visual_mode,
        "renderer_version": LOCAL_VECTOR_RENDERER_VERSION,
        "license": "original_repository",
    }


TRANSITION_SECONDS = 0.36


def _transition_seconds(name: str, duration: float) -> float:
    value = str(name or "cut").strip().casefold()
    if value in {"none", "cut", "match_cut"}:
        return 0.0
    if value not in {
        "whip_pan", "dissolve", "luma_wipe", "shape_match",
        "speed_ramp", "light_transition", "foreground_wipe",
    }:
        raise ProceduralDirectorError(f"Unsupported transition: {value!r}.")
    return min(TRANSITION_SECONDS, max(0.0, float(duration)) * 0.22)


def _creator_recording_3d_timeline(
    sync: dict[str, Any],
    *,
    scene_start: float,
    scene_duration: float,
) -> dict[str, Any]:
    """Slice actual creator-recording beat/pitch events into this 3D shot's local clock."""
    if not isinstance(sync, dict):
        raise ProceduralDirectorError("A 3D violin-performance scene needs the creator recording's measured music_sync map.")
    if sync.get("event_map_source") != "creator_recording_pitch_analysis":
        raise ProceduralDirectorError(
            "3D violin performance requires a creator-recording pitch event map; sampled/demo MIDI is not accepted."
        )
    source = str(sync.get("source") or "").strip()
    try:
        confidence = float(sync.get("confidence", 0))
        bpm = float(sync.get("bpm", 0))
        source_duration = float(sync.get("duration_seconds", 0))
    except (TypeError, ValueError) as exc:
        raise ProceduralDirectorError("Creator-recording 3D performance timing fields must be numeric.") from exc
    if not source or not math.isfinite(confidence) or not 0.28 <= confidence <= 1:
        raise ProceduralDirectorError("Creator-recording pitch confidence is below the 3D review threshold.")
    if not math.isfinite(bpm) or not 40 <= bpm <= 240:
        raise ProceduralDirectorError("Creator-recording BPM is outside the supported 40-240 range.")
    if not math.isfinite(source_duration) or source_duration <= 0:
        raise ProceduralDirectorError("Creator-recording event map has no valid source duration.")
    if scene_start < 0 or scene_duration <= 0 or scene_start + scene_duration > source_duration + 0.08:
        raise ProceduralDirectorError("Creator-recording note map does not cover this 3D shot.")

    def local_times(field: str) -> list[float]:
        raw = sync.get(field) or []
        if not isinstance(raw, list):
            raise ProceduralDirectorError("Creator-recording " + field + " must be a list.")
        values = []
        for item in raw:
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(float(item)):
                raise ProceduralDirectorError("Creator-recording " + field + " contains an invalid time.")
            value = float(item)
            if scene_start - 1e-5 <= value < scene_start + scene_duration - 1e-5:
                values.append(round(value - scene_start, 5))
        return sorted(set(values))

    beats = local_times("beat_times")
    downbeats = local_times("downbeats")
    if len(beats) < 2:
        raise ProceduralDirectorError("This 3D violin shot needs at least two measured creator-recording beats.")
    raw_notes = sync.get("note_events")
    if not isinstance(raw_notes, list):
        raise ProceduralDirectorError("Creator-recording pitch events must be a list.")
    notes = []
    for event in raw_notes:
        if not isinstance(event, dict):
            continue
        try:
            event_time = float(event.get("time"))
            note = float(event.get("note"))
            velocity = float(event.get("velocity", 76))
            note_duration = float(event.get("duration_seconds", 0.2))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(value) for value in (event_time, note, velocity, note_duration)):
            continue
        if not note.is_integer() or not velocity.is_integer():
            continue
        if not 24 <= note <= 108 or not 1 <= velocity <= 127 or not 0.04 <= note_duration <= 4:
            continue
        if scene_start - 1e-5 <= event_time < scene_start + scene_duration - 1e-5:
            clipped_duration = min(note_duration, scene_start + scene_duration - event_time)
            if clipped_duration < 0.04:
                continue
            notes.append({
                "time": round(event_time - scene_start, 5),
                "note": int(note),
                "velocity": int(velocity),
                "duration_seconds": round(clipped_duration, 5),
            })
    notes.sort(key=lambda item: item["time"])
    if len(notes) < 4:
        raise ProceduralDirectorError("This 3D violin shot needs at least four reliable creator-recording note events.")
    return {
        "schema_version": 1,
        "source": source,
        "event_map_source": "creator_recording_pitch_analysis",
        "confidence": confidence,
        "bpm": bpm,
        "duration_seconds": round(scene_duration, 5),
        "beat_times": beats,
        "downbeats": downbeats,
        "note_events": notes,
    }


def build_procedural_director_project(
    director_plan: dict[str, Any],
    project_dir: str | Path,
    *,
    rig_bundle_dir: str | Path | None = None,
    width: int = 720,
    height: int = 1280,
    fps: int = 25,
    narration_info: dict[str, Any] | None = None,
    allow_review_candidates: bool = False,
) -> dict[str, Any]:
    """Translate a procedural v3 storyboard into a complete Motion project."""
    try:
        require_valid_director_plan(director_plan)
    except DirectorPlanError as exc:
        raise ProceduralDirectorError("Master Director plan failed validation: " + str(exc)) from exc

    if str(director_plan.get("render_mode") or "").casefold() != "procedural_2d":
        raise ProceduralDirectorError("The procedural renderer requires render_mode='procedural_2d'.")
    if not isinstance(width, int) or width != 720 or not isinstance(height, int) or height != 1280:
        raise ProceduralDirectorError("The Violin Prince Shorts renderer requires a 720x1280 portrait canvas.")
    if not isinstance(fps, int) or not 1 <= fps <= 60:
        raise ProceduralDirectorError("The procedural renderer frame rate must be 1–60 fps.")

    root = Path(project_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    package = root / "package"
    staged_root = root / "staged-character-assets"
    character_root = root / "assets" / "characters" / "violin-prince"
    package.mkdir(parents=True, exist_ok=True)
    character_root.mkdir(parents=True, exist_ok=True)

    storyboard = director_plan["storyboard"]
    shots = storyboard["shots"]
    palette = director_plan["visual_concept"]["palette"]
    speech_word_cues: list[dict[str, Any]] = []
    speech_timing_source = ""
    if narration_info is not None:
        raw_word_cues = narration_info.get("word_cues")
        if raw_word_cues is not None and not isinstance(raw_word_cues, list):
            raise ProceduralDirectorError("Narration word timings must be supplied as a list.")
        previous_start = -1.0
        for cue_index, cue in enumerate(raw_word_cues or []):
            if not isinstance(cue, dict):
                raise ProceduralDirectorError(f"Narration word timing {cue_index + 1} must be an object.")
            try:
                cue_start = float(cue["start"])
                cue_end = float(cue["end"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ProceduralDirectorError(
                    f"Narration word timing {cue_index + 1} needs numeric start and end values."
                ) from exc
            word = str(cue.get("text") or "").strip()
            if (
                not word or not math.isfinite(cue_start) or not math.isfinite(cue_end)
                or cue_start < 0 or cue_end <= cue_start or cue_start < previous_start
            ):
                raise ProceduralDirectorError(
                    f"Narration word timing {cue_index + 1} is invalid or out of order."
                )
            speech_word_cues.append({
                "text": word,
                "start": round(cue_start, 4),
                "end": round(cue_end, 4),
            })
            previous_start = cue_start
        if speech_word_cues:
            speech_timing_source = str(
                narration_info.get("timing_source")
                or narration_info.get("word_timing_method")
                or "verified_word_level_alignment"
            ).strip()[:128] or "verified_word_level_alignment"
    dominant = str(palette["dominant"]).upper()
    presenter_mode = str(director_plan.get("presenter_mode") or "violin_prince").strip().casefold()
    graphics_only = presenter_mode == "motion_graphics_only"
    scenes: list[dict[str, Any]] = []
    transition_summary: list[dict[str, Any]] = []
    shot_asset_manifest: list[dict[str, Any]] = []
    vector_plate_manifest: list[dict[str, Any]] = []
    object_manifest: list[dict[str, Any]] = []
    character_cast_manifest: list[dict[str, Any]] = []
    asset_selection_reports: list[dict[str, Any]] = []
    try:
        visual_catalog = load_catalog()
    except Exception as exc:
        raise ProceduralDirectorError("The curated visual asset catalogue is invalid: " + str(exc)) from exc
    previous_asset_ids: list[str] = []

    for index, shot in enumerate(shots):
        start = float(shot["start_seconds"])
        end = float(shot["end_seconds"])
        duration = end - start
        incoming_name = "cut" if index == 0 else str(shots[index - 1]["transition_to_next"]).casefold()
        incoming_seconds = 0.0 if index == 0 else _transition_seconds(incoming_name, duration)
        render_start = max(0.0, start - incoming_seconds)
        scene_duration = end - render_start
        action = dict(shot["character_action"])
        if graphics_only:
            action["visible"] = False
        graphic = shot.get("graphic_data")
        procedural = shot["procedural_scene"]
        camera = dict(shot["camera"])
        transition_out = str(shot["transition_to_next"]).casefold()
        catalog_image_depth = str(
            shot.get("catalog_image_depth_plane") or ""
        ).strip().casefold()
        if catalog_image_depth and catalog_image_depth not in {"background", "midground", "foreground"}:
            raise ProceduralDirectorError(
                f"Shot {shot.get('id')} has an unsupported catalogue image depth plane."
            )

        scene = {
            "id": str(shot["id"]),
            "start": round(render_start, 4),
            "duration": round(scene_duration, 4),
            "title": str(shot["visual_subject"]),
            "caption": str(shot["purpose"]).replace("_", " ").upper(),
            "graphic_label": str(shot["purpose"]).replace("_", " ").upper(),
            "graphic_detail": str(shot.get("setting") or ""),
            "background_color": dominant,
            "visual_mode": "procedural_2d",
            "stagecraft": {
                "environment": str(procedural["environment"]),
                "objects": [dict(item) for item in procedural["objects"]],
                "music_sync_cues": [
                    dict(cue)
                    for cue in director_plan["edit_direction"]["music_sync_cues"]
                    if start <= float(cue["time_seconds"]) < end
                ],
            },
            "director_camera": camera,
            "camera_motion_start_offset": round(incoming_seconds, 4),
            "camera_motion_duration": round(duration, 4),
            "camera_easing": "ease-in" if transition_out == "speed_ramp" else "ease-in-out",
            "transition_in": incoming_name,
            "transition_in_duration": round(incoming_seconds, 4),
            "transition_out": transition_out,
            "transition_out_duration": round(_transition_seconds(transition_out, duration), 4),
            "editorial_index": index + 1,
            "editorial_total": len(shots),
            "character_actions": {} if graphics_only else {"violin-prince": action},
            "animation_execution_status": (
                "procedural_environment_objects_camera_and_graphics"
                if graphics_only else
                "procedural_environment_objects_articulated_character_and_camera"
            ),
            "director_purpose": str(shot["purpose"]),
            "director_setting": str(shot["setting"]),
            "director_description": str(shot["visual_description"]),
            "director_composition": str(shot["composition"]),
            "director_animation": dict(shot["animation"]),
            "director_narration_cue": str(shot["narration_cue"]),
            "director_music_cue": str(shot["music_cue"]),
            "director_sound_effects": list(shot.get("sound_effects") or []),
        }
        supporting_scene = shot.get("supporting_character_scene")
        if supporting_scene is not None:
            if not allow_review_candidates:
                raise ProceduralDirectorError(
                    "This shot requests review-only 3D supporting characters. "
                    "Use the explicit unpublished Director preview route; scheduled production cannot use review candidates."
                )
            if graphics_only:
                raise ProceduralDirectorError(
                    "The presenter-free educational graphics route cannot include 3D supporting characters."
                )
            musician_action = str(supporting_scene.get("musician_action") or "").strip().casefold()
            if musician_action not in {"listening", "explaining", "violin_performance"}:
                raise ProceduralDirectorError("The requested 3D musician action is unsupported.")
            three_d_request = {
                "purpose": "review",
                "left_role": "educator",
                "right_role": "musician",
                "performance_demo": musician_action == "violin_performance",
            }
            if musician_action == "violin_performance":
                three_d_request["performance_timeline"] = _creator_recording_3d_timeline(
                    action.get("music_sync") or {},
                    scene_start=render_start,
                    scene_duration=scene_duration,
                )
            scene["three_d_characters"] = three_d_request
        if graphic is not None:
            scene["graphic_data"] = dict(graphic)
            if not graphics_only:
                # Keep information graphics in the left column and the
                # articulated presenter in the right safe area.
                scene["visual_composition"] = {"layout": "graphic_left_presenter_right"}
                action["x"] = 315
                action["scale"] = 0.56
                scene["character_actions"] = {"violin-prince": action}
        if speech_word_cues and action.get("visible") is True and not graphics_only:
            action["speech_word_cues"] = speech_word_cues
            action["speech_timing_source"] = speech_timing_source
            scene["character_actions"] = {"violin-prince": action}
        existing_object_kinds = [
            str(item.get("kind") or "")
            for item in procedural.get("objects", [])
            if isinstance(item, dict) and item.get("kind")
        ]
        strict_visual_requirements = shot.get("strict_visual_requirements") is True
        required_visual_concepts = (
            shot.get("required_visual_concepts")
            if isinstance(shot.get("required_visual_concepts"), list) else []
        )
        required_vector_mode = str(shot.get("required_vector_mode") or "").strip()
        if strict_visual_requirements and not required_vector_mode:
            raise ProceduralDirectorError(
                f"Strict visual shot {shot.get('id')} has no required_vector_mode; refusing generic substitutions."
            )
        if strict_visual_requirements and not required_visual_concepts:
            raise ProceduralDirectorError(
                f"Strict visual shot {shot.get('id')} has no required_visual_concepts; refusing generic substitutions."
            )
        picker_request = {
            "topic": str(shot.get("visual_subject") or ""),
            "narration": str(shot.get("narration_cue") or ""),
            "description": " ".join(str(shot.get(key) or "") for key in ("visual_description", "setting", "composition")),
            "shot_purpose": str(shot.get("purpose") or ""),
            "concept_tags": [
                str(item.get("kind") or "")
                for item in procedural.get("objects", [])
                if isinstance(item, dict) and item.get("kind")
            ],
            "required_concepts": required_visual_concepts,
            "strict_required_match": strict_visual_requirements,
            "previous_asset_ids": previous_asset_ids[-4:],
            "existing_object_kinds": existing_object_kinds,
            "preferred_libraries": list(shot.get("preferred_visual_libraries") or []),
            "include_character": action.get("visible") is True and not graphics_only,
            "include_supporting_characters": True,
            "max_supporting_characters": shot.get("max_supporting_characters", 2),
            "max_objects": 3,
        }
        try:
            asset_selection = pick_visual_assets(picker_request, visual_catalog)
        except Exception as exc:
            raise ProceduralDirectorError(
                f"Visual asset selection failed for shot {shot.get('id')}: {exc}"
            ) from exc

        image_objects: list[dict[str, Any]] = []
        placement_requests: list[dict[str, Any]] = []
        staged_image_by_asset: dict[str, dict[str, Any]] = {}
        selected_plate = next((
            item for item in asset_selection.get("selected_assets", [])
            if item.get("type") == "visual_plate"
            and item.get("render_binding", {}).get("source", {}).get("kind") == "local_vector_mode"
        ), None)
        if strict_visual_requirements and (
            asset_selection.get("asset_gaps")
            or not any(
                item.get("type") == "visual_plate"
                and item.get("render_binding", {}).get("source", {}).get("kind") == "local_vector_mode"
                for item in asset_selection.get("selected_assets", [])
            )
        ):
            raise ProceduralDirectorError(
                f"Strict visual shot {shot.get('id')} has no exact, approved local visual plate for "
                + ", ".join(str(value) for value in required_visual_concepts)
                + ". Asset gaps: " + json.dumps(asset_selection.get("asset_gaps") or [], ensure_ascii=False)[:500]
            )
        if strict_visual_requirements:
            selected_mode = str((selected_plate or {}).get("render_binding", {}).get("source", {}).get("visual_mode") or "")
            if selected_mode != required_vector_mode:
                raise ProceduralDirectorError(
                    f"Strict visual shot {shot.get('id')} requires vector mode {required_vector_mode!r}, "
                    f"but the selected plate resolved to {selected_mode or '[missing]'!r}."
                )
        selected_character = next((
            item for item in asset_selection.get("selected_assets", [])
            if item.get("asset_id") == "character.violin-prince"
        ), None)
        selected_supporting_characters = [
            item for item in asset_selection.get("selected_assets", [])
            if item.get("type") == "character" and item.get("character_role") == "supporting"
        ]
        selection_record: dict[str, Any] = {
            "shot_id": str(shot["id"]),
            "status": str(asset_selection.get("status") or "no_match"),
            "strict_visual_requirements": strict_visual_requirements,
            "required_visual_concepts": list(required_visual_concepts),
            "selected_asset_ids": [
                str(item.get("asset_id") or "")
                for item in asset_selection.get("selected_assets", [])
            ],
            "selected_library_ids": sorted({
                str(library_id)
                for item in asset_selection.get("selected_assets", [])
                for library_id in (item.get("library_ids") or [])
            }),
            "asset_gaps": list(asset_selection.get("asset_gaps") or []),
            "staged_asset_id": None,
            "staged_vector_plate_id": None,
            "staged_object_ids": [],
            "supporting_character_ids": [str(item.get("asset_id") or "") for item in selected_supporting_characters],
        }
        if action.get("visible") is True and not graphics_only:
            if not selected_character or selected_character.get("asset_id") != "character.violin-prince":
                raise ProceduralDirectorError(
                    f"Visible presenter in {shot.get('id')} was not resolved from the character library."
                )
            selection_record["character_library_status"] = "selected"
            selection_record["character_asset_id"] = selected_character["asset_id"]
            selection_record["character_profile"] = (
                (selected_character.get("character_profiles") or {}).get("active_profile")
            )
        elif selected_supporting_characters:
            selection_record["character_library_status"] = "supporting_characters_selected"
        else:
            selection_record["character_library_status"] = "not_requested_for_shot"

        if selected_plate:
            asset_id = str(selected_plate["asset_id"])
            plate_source = dict(selected_plate["render_binding"]["source"])
            try:
                staged_plate = stage_local_vector_plate(
                    asset_id,
                    plate_source,
                    director_plan,
                    root,
                )
                plate_size = 68 if action.get("visible") is True and not graphics_only else 92
                placement_requests.append({
                    "asset_id": asset_id,
                    "render_type": "image",
                    "size": plate_size,
                    "source_type": "local_vector_mode",
                    "staged": staged_plate,
                    "selected": selected_plate,
                    "depth_plane": catalog_image_depth or "midground",
                })
                previous_asset_ids.append(asset_id)
                selection_record["staged_vector_plate_id"] = asset_id
                selection_record["staged_vector_plate_mode"] = str(staged_plate.get("visual_mode") or "")
                selection_record["vector_plate_status"] = "staged_pending_placement"
                vector_plate_manifest.append({
                    "shot_id": str(shot["id"]),
                    "asset_id": asset_id,
                    "name": str(selected_plate.get("name") or ""),
                    "relative_path": staged_plate["relative_path"],
                    "sha256": staged_plate["sha256"],
                    "width": staged_plate["width"],
                    "height": staged_plate["height"],
                    "visual_mode": staged_plate["visual_mode"],
                    "renderer_version": staged_plate["renderer_version"],
                    "license": "original_repository",
                })
            except VisualPlateRenderError as exc:
                if strict_visual_requirements:
                    raise ProceduralDirectorError(
                        f"Required local visual plate for {shot.get('id')} could not be rendered: {exc}"
                    ) from exc
                selection_record["vector_plate_status"] = "render_unavailable"
                selection_record["vector_plate_warning"] = str(exc)

        for selected_object in (
            item for item in asset_selection.get("selected_assets", [])
            if item.get("type") == "object"
            or (item.get("type") == "character" and item.get("character_role") == "supporting")
        ):
            asset_id = str(selected_object["asset_id"])
            binding = selected_object.get("render_binding") or {}
            source = binding.get("source") or {}
            source_kind = source.get("kind")
            selected_behavior = selected_object.get("selected_behavior") or {}
            if source_kind in {"stagecraft_object", "stagecraft_character"}:
                renderer_kind = str(binding.get("stagecraft_kind") or source.get("renderer_kind") or "")
                if renderer_kind in existing_object_kinds:
                    selection_record["staged_object_ids"].append({
                        "asset_id": asset_id,
                        "status": "existing_story_object_retained",
                    })
                    continue
                preferred_size = (selected_object.get("placement") or {}).get("preferred_size", 32)
                placement_requests.append({
                    "asset_id": asset_id,
                    "render_type": "vector",
                    "size": preferred_size,
                    "source_type": source_kind,
                    "asset_type": str(selected_object.get("type") or "object"),
                    "renderer_kind": renderer_kind,
                    "motion": str(selected_behavior.get("value") or "float"),
                    "selected": selected_object,
                    "depth_plane": "midground",
                })
            elif source_kind == "mint_cc0_image":
                image_source = dict(binding.get("image_asset_source") or {})
                filename = str(image_source.get("filename") or "")
                has_existing_violin_prop = (
                    filename == "violin.png" and "violin" in existing_object_kinds
                )
                if has_existing_violin_prop:
                    selection_record["staged_object_ids"].append({
                        "asset_id": asset_id,
                        "status": "existing_story_object_retained",
                    })
                    continue
                try:
                    staged = stage_mint_cc0_image(image_source, root)
                    preferred_size = (
                        (selected_object.get("placement") or {}).get("preferred_size")
                        or (66 if action.get("visible") is True and not graphics_only else 88)
                    )
                    placement_requests.append({
                        "asset_id": asset_id,
                        "render_type": "image",
                        "size": preferred_size,
                        "source_type": "mint_cc0_image",
                        "staged": staged,
                        "selected": selected_object,
                        "image_source": image_source,
                        "depth_plane": catalog_image_depth or "midground",
                    })
                    staged_image_by_asset[asset_id] = staged
                except VisualAssetDownloadError as exc:
                    selection_record.setdefault("download_warnings", []).append({
                        "asset_id": asset_id,
                        "warning": str(exc),
                    })
            else:
                selection_record["staged_object_ids"].append({
                    "asset_id": asset_id,
                    "status": "unsupported_source_kind",
                })

        try:
            placement = smart_place_visual_assets(
                placement_requests,
                presenter_visible=action.get("visible") is True and not graphics_only,
                graphic_layout=bool(graphic is not None and not graphics_only),
                existing_objects=[
                    dict(item) for item in procedural.get("objects", [])
                    if isinstance(item, dict)
                ],
            )
        except Exception as exc:
            raise ProceduralDirectorError(
                f"Smart visual placement failed for shot {shot.get('id')}: {exc}"
            ) from exc

        placements_by_id = {
            item["asset_id"]: item for item in placement.get("placements", [])
        }
        for request in placement_requests:
            asset_id = request["asset_id"]
            placed = placements_by_id.get(asset_id)
            if not placed:
                if strict_visual_requirements and request.get("source_type") == "local_vector_mode":
                    raise ProceduralDirectorError(
                        f"Required story-specific visual plate for {shot.get('id')} has no safe placement."
                    )
                selection_record["staged_object_ids"].append({
                    "asset_id": asset_id,
                    "status": "blocked_no_safe_placement",
                })
                continue
            if request["render_type"] == "vector":
                scene["stagecraft"]["objects"].append({
                    "id": "catalog-" + asset_id.replace(".", "-"),
                    "kind": request["renderer_kind"],
                    "x": placed["x"],
                    "y": placed["y"],
                    "size": placed["size"],
                    "color": str(palette.get("accent") or dominant),
                    "motion": request["motion"],
                    "period_seconds": 5.2,
                    "amplitude": 5,
                    "depth_plane": placed["depth_plane"],
                })
                object_manifest.append({
                    "shot_id": str(shot["id"]),
                    "asset_id": asset_id,
                    "asset_type": str(request.get("asset_type") or "object"),
                    "name": str(request["selected"].get("name") or ""),
                    "library_ids": list(request["selected"].get("library_ids") or []),
                    "renderer_kind": request["renderer_kind"],
                    "motion": request["motion"],
                    "placement": {key: placed[key] for key in ("x", "y", "size", "depth_plane")},
                    "source": "original_repository_vector",
                })
                if request.get("asset_type") == "character":
                    character_cast_manifest.append({
                        "shot_id": str(shot["id"]),
                        "asset_id": asset_id,
                        "name": str(request["selected"].get("name") or ""),
                        "library_ids": list(request["selected"].get("library_ids") or []),
                        "renderer_kind": request["renderer_kind"],
                        "motion": request["motion"],
                        "placement": {key: placed[key] for key in ("x", "y", "size", "depth_plane")},
                        "source": "original_repository_vector_character",
                    })
                selection_record["staged_object_ids"].append({
                    "asset_id": asset_id,
                    "status": "placed",
                    "placement": {key: placed[key] for key in ("x", "y", "size", "depth_plane")},
                })
            else:
                staged = request["staged"]
                image_objects.append({
                    "id": "catalog-" + asset_id.replace(".", "-"),
                    "image_src": staged["relative_path"],
                    "x": placed["x"],
                    "y": placed["y"],
                    "size": placed["size"],
                    "motion": str((request["selected"].get("selected_behavior") or {}).get("value") or "float"),
                    "period_seconds": 6.2,
                    "amplitude": 4,
                    "depth_plane": placed["depth_plane"],
                })
                selection_record["staged_object_ids"].append({
                    "asset_id": asset_id,
                    "status": "placed",
                    "placement": {key: placed[key] for key in ("x", "y", "size", "depth_plane")},
                })
                if request["source_type"] == "local_vector_mode":
                    selection_record["staged_vector_plate_id"] = asset_id
                    selection_record["vector_plate_status"] = "staged"
                elif request["source_type"] == "mint_cc0_image":
                    image_source = request["image_source"]
                    shot_asset_manifest.append({
                        "shot_id": str(shot["id"]),
                        "asset_id": asset_id,
                        "name": str(request["selected"].get("name") or ""),
                        "library_ids": list(request["selected"].get("library_ids") or []),
                        "filename": str(image_source["filename"]),
                        "relative_path": staged["relative_path"],
                        "sha256": staged["sha256"],
                        "width": staged["width"],
                        "height": staged["height"],
                        "source_url": str(image_source["url"]),
                        "license": "CC0 1.0 Universal",
                        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                    })
        if strict_visual_requirements and not selection_record.get("staged_vector_plate_id"):
            raise ProceduralDirectorError(
                f"Strict visual shot {shot.get('id')} did not stage its required local vector plate."
            )
        selection_record["smart_placement"] = {
            **placement["diagnostics"],
            "placer_version": placement["placer_version"],
            "unplaced": placement["unplaced"],
        }
        if selection_record["status"] not in {"asset_gap", "no_match"} and placement_requests:
            selection_record["status"] = (
                "staged" if not placement["unplaced"] else "partially_placed"
            )
        scene["stagecraft"]["image_assets"] = image_objects
        scene["visual_asset_selection"] = selection_record
        asset_selection_reports.append(selection_record)

        scenes.append(scene)
        if index < len(shots) - 1:
            transition_summary.append({
                "from_shot": str(shot["id"]),
                "transition": transition_out,
                "duration_seconds": _transition_seconds(transition_out, duration),
            })

    selected_character_ids = {
        str(report.get("character_asset_id"))
        for report in asset_selection_reports
        if report.get("character_asset_id")
    }
    selected_character_bundle: Path | None = None
    if selected_character_ids:
        if selected_character_ids != {"character.violin-prince"}:
            raise ProceduralDirectorError(
                "The selected character library entry has no registered runtime adapter."
            )
        selected_character_asset = next(
            item for item in visual_catalog["assets"]
            if item["id"] == "character.violin-prince"
        )
        selected_character_bundle = (
            ENGINE_DIR.resolve().parents[1] / Path(selected_character_asset["source"]["path"])
        ).resolve()
        if not selected_character_bundle.is_dir():
            raise ProceduralDirectorError("The selected character library bundle is missing.")

    presenter_plan = {
        "use_violin_prince_presenter": not graphics_only,
        "scenes": scenes,
        "characters": [],
    }
    try:
        attach_violin_prince_presenter(
            presenter_plan,
            package_dir=package,
            rig_bundle_dir=rig_bundle_dir or selected_character_bundle,
        )
        characters = prepare_character_assets(
            presenter_plan,
            source_root=package,
            destination_root=staged_root,
        )
    except Exception as exc:
        raise ProceduralDirectorError("The tested Violin Prince presenter rig could not be staged: " + str(exc)) from exc

    if graphics_only:
        if characters:
            raise ProceduralDirectorError("motion_graphics_only preview unexpectedly staged a character rig.")
        character = None
    else:
        if len(characters) != 1 or str(characters[0].get("id")) != "violin-prince":
            raise ProceduralDirectorError("Procedural preview must stage exactly one Violin Prince presenter.")
        character = characters[0]
        for section in ("layers",):
            for item in character.get(section, []):
                source = Path(item["src"]).resolve(strict=True)
                target = character_root / source.name
                shutil.copy2(source, target)
                item["src"] = (Path("assets") / "characters" / "violin-prince" / target.name).as_posix()

        def persist_asset(item: dict[str, Any]) -> None:
            source = Path(item["src"]).resolve(strict=True)
            target = character_root / source.name
            shutil.copy2(source, target)
            item["src"] = (
                Path("assets") / "characters" / "violin-prince" / target.name
            ).as_posix()

        for section in (
            "expressions", "pose_assets", "props", "head_variants", "head_angles",
        ):
            for item in (character.get(section) or {}).values():
                persist_asset(item)
        if isinstance(character.get("base_art"), dict):
            persist_asset(character["base_art"])

    leg_roles = {
        "left_thigh", "left_calf", "left_foot",
        "right_thigh", "right_calf", "right_foot",
    }
    staged_roles = {str(item.get("role") or "") for item in (character or {}).get("layers", [])}
    character_data = character if isinstance(character, dict) else {}
    has_full_body_performance = (
        leg_roles.issubset(staged_roles)
        and isinstance(character_data.get("performance"), dict)
        and {"violin", "bow"}.issubset(set((character_data.get("props") or {}).keys()))
    )

    for scene in scenes:
        action = (scene.get("character_actions") or {}).get("violin-prince") or {}
        if action.get("visible") is True and not action.get("gesture"):
            raise ProceduralDirectorError(
                f"Scene {scene['id']} shows the presenter but has no articulated gesture."
            )

    concept = dict(director_plan["visual_concept"])
    catalog_image_layer_count = len(shot_asset_manifest) + len(vector_plate_manifest)
    project = {
        "schema_version": 4,
        "title": str(director_plan.get("title") or "Violin Prince — Procedural Master Director"),
        "width": width,
        "height": height,
        "fps": fps,
        "duration_seconds": float(storyboard["duration_seconds"]),
        "brand_system": "violin-prince-master-director-procedural-v3",
        "director_contract": "violin-prince-master-director-v3",
        "render_mode": "procedural_2d",
        "director_palette": dict(palette),
        "director_visual_concept": concept,
        "director_story_understanding": dict(director_plan["story_understanding"]),
        "director_edit_direction": dict(director_plan["edit_direction"]),
        "director_music_sync_cues": list(director_plan["edit_direction"]["music_sync_cues"]),
        "music_sync_report": dict(director_plan.get("music_sync_report") or {}),
        "director_transition_summary": transition_summary,
        "scenes": scenes,
        "characters": characters,
        "shot_asset_manifest": shot_asset_manifest,
        "vector_plate_manifest": vector_plate_manifest,
        "catalog_object_manifest": object_manifest,
        "catalog_character_manifest": character_cast_manifest,
        "visual_asset_selections": asset_selection_reports,
        "visual_asset_policy": {
            "mode": (
                "procedural_vectors_and_catalog_images_only" if graphics_only and catalog_image_layer_count
                else "procedural_vectors_only" if graphics_only
                else "procedural_vectors_catalog_images_and_articulated_rig" if catalog_image_layer_count
                else "procedural_vectors_and_articulated_rig"
            ),
            "catalog_image_layers": catalog_image_layer_count,
            "mint_cc0_image_layers": len(shot_asset_manifest),
            "local_vector_plate_layers": len(vector_plate_manifest),
            "catalog_object_instances": sum(1 for item in object_manifest if item.get("asset_type") == "object"),
            "catalog_character_instances": len(character_cast_manifest),
            "purpose_based_library_count": len(visual_catalog.get("libraries") or []),
            "catalog_image_source": "Mint CC0 1.0 Universal and original local vector plates",
            "generated_scene_images": 0,
            "generated_cutout_images": 0,
            "static_image_fallback_allowed": False,
        },
        "diagnostics": {
            "publishing": "disabled",
            "preview_only": bool(director_plan.get("preview_only", True)),
            "three_d_character_review_scene_count": sum(
                1 for item in scenes if isinstance(item.get("three_d_characters"), dict)
            ),
            "three_d_character_performance_scene_count": sum(
                1 for item in scenes
                if isinstance(item.get("three_d_characters"), dict)
                and item["three_d_characters"].get("performance_demo") is True
            ),
            "rig_scope": (
                "none_motion_graphics_only" if graphics_only else
                "full_body_violin_performance" if has_full_body_performance else
                "upper_body_presenter"
            ),
            "attached_instrument_props": sorted(((character or {}).get("props") or {}).keys()),
            "speech_sync": {
                "status": "word_timing_attached" if speech_word_cues else "not_available",
                "word_timing_count": len(speech_word_cues),
                "timing_source": speech_timing_source or None,
            },
        },
    }
    destination = root / "project.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(destination)
    rig_description = (
        "No character rig is staged in this preview; the visuals are procedural environments, "
        "animated objects, camera moves and direct scene graphics."
        if graphics_only else
        "The Violin Prince full-body performance rig includes its leg joints, articulated "
        "fingers, and attached violin/bow props."
        if has_full_body_performance else
        "The Violin Prince upper-body presenter rig is used; this bundle does not include "
        "the full-body performance rig or attached violin/bow props."
    )
    project_scope = (
        "production" if director_plan.get("preview_only") is False else "preview"
    )
    (root / "README.txt").write_text(
        "Procedural Master Director " + project_scope + " project. Environments and authored props are "
        "live SVG Motion elements; selected original local vector plates are rendered as transparent PNG "
        "layers and selected Mint CC0 instrument cutouts are checksum-verified. Both are staged as "
        "separate seekable image layers with provenance manifests; publication remains controlled by the external verified production "
        "and uploader gates. " + rig_description + "\n",
        encoding="utf-8",
    )
    return project
