"""Build procedural Motion scenes directly from a Master Creative Director v3 plan.

No generated scene plates or transparent cutouts are accepted in procedural mode.
The renderer translates each authored shot into an animated environment, authored
moving vector objects, a whole-scene camera track, kinetic graphics and (where
requested) the existing articulated Violin Prince presenter rig.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from character_presenter import attach_violin_prince_presenter
from illustration_asset_factory import prepare_character_assets
from mint_asset_library import VisualAssetDownloadError, stage_mint_cc0_image
from visual_asset_picker import load_catalog, pick_visual_assets
from master_creative_director import (
    DirectorPlanError,
    require_valid_director_plan,
)


class ProceduralDirectorError(RuntimeError):
    """Raised when a procedural Director plan cannot become a Motion project."""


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


def build_procedural_director_project(
    director_plan: dict[str, Any],
    project_dir: str | Path,
    *,
    rig_bundle_dir: str | Path | None = None,
    width: int = 720,
    height: int = 1280,
    fps: int = 25,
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
    dominant = str(palette["dominant"]).upper()
    presenter_mode = str(director_plan.get("presenter_mode") or "violin_prince").strip().casefold()
    graphics_only = presenter_mode == "motion_graphics_only"
    scenes: list[dict[str, Any]] = []
    transition_summary: list[dict[str, Any]] = []
    shot_asset_manifest: list[dict[str, Any]] = []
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
        if graphic is not None:
            scene["graphic_data"] = dict(graphic)
            if not graphics_only:
                # Keep information graphics in the left column and the
                # articulated presenter in the right safe area.
                scene["visual_composition"] = {"layout": "graphic_left_presenter_right"}
                action["x"] = 315
                action["scale"] = 0.56
                scene["character_actions"] = {"violin-prince": action}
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
            "required_concepts": (
                shot.get("required_visual_concepts")
                if isinstance(shot.get("required_visual_concepts"), list) else []
            ),
            "previous_asset_ids": previous_asset_ids[-4:],
            "max_objects": 1,
        }
        try:
            asset_selection = pick_visual_assets(picker_request, visual_catalog)
        except Exception as exc:
            raise ProceduralDirectorError(
                f"Visual asset selection failed for shot {shot.get('id')}: {exc}"
            ) from exc

        image_objects: list[dict[str, Any]] = []
        selected_image = next((
            item for item in asset_selection.get("selected_assets", [])
            if item.get("render_binding", {}).get("source", {}).get("kind") == "mint_cc0_image"
        ), None)
        selection_record: dict[str, Any] = {
            "shot_id": str(shot["id"]),
            "status": str(asset_selection.get("status") or "no_match"),
            "selected_asset_ids": [
                str(item.get("asset_id") or "")
                for item in asset_selection.get("selected_assets", [])
            ],
            "asset_gaps": list(asset_selection.get("asset_gaps") or []),
            "staged_asset_id": None,
        }
        if selected_image:
            asset_id = str(selected_image["asset_id"])
            image_source = dict(selected_image["render_binding"]["image_asset_source"])
            filename = str(image_source["filename"])
            has_existing_violin_prop = (
                filename == "violin.png"
                and any(str(item.get("kind") or "") == "violin" for item in procedural.get("objects", []))
            )
            if has_existing_violin_prop:
                selection_record["status"] = "existing_violin_prop_retained"
            else:
                try:
                    staged = stage_mint_cc0_image(image_source, root)
                    wide_asset = filename in {
                        "grand-piano.png", "drum-kit.png",
                        "synthesizer-keyboard.png", "turntable-record-player.png",
                    }
                    image_x = 0.50 if graphics_only else (0.31 if wide_asset else 0.27)
                    image_y = 0.60 if not wide_asset else 0.64
                    image_size = 210 if wide_asset else 180
                    image_objects.append({
                        "id": "mint-" + filename[:-4],
                        "image_src": staged["relative_path"],
                        "x": image_x,
                        "y": image_y,
                        "size": image_size,
                        "motion": str((selected_image.get("selected_behavior") or {}).get("value") or "float"),
                        "period_seconds": 4.8,
                        "amplitude": 10,
                        "depth_plane": "midground",
                    })
                    previous_asset_ids.append(asset_id)
                    selection_record["staged_asset_id"] = asset_id
                    selection_record["status"] = "staged"
                    shot_asset_manifest.append({
                        "shot_id": str(shot["id"]),
                        "asset_id": asset_id,
                        "name": str(selected_image.get("name") or ""),
                        "filename": filename,
                        "relative_path": staged["relative_path"],
                        "sha256": staged["sha256"],
                        "width": staged["width"],
                        "height": staged["height"],
                        "source_url": str(image_source["url"]),
                        "license": "CC0 1.0 Universal",
                        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                    })
                except VisualAssetDownloadError as exc:
                    # The remote catalogue image is optional. Keep the authored
                    # procedural shot intact rather than blocking scheduled publishing.
                    selection_record["status"] = "download_unavailable"
                    selection_record["warning"] = str(exc)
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

    presenter_plan = {
        "use_violin_prince_presenter": not graphics_only,
        "scenes": scenes,
        "characters": [],
    }
    try:
        attach_violin_prince_presenter(
            presenter_plan,
            package_dir=package,
            rig_bundle_dir=rig_bundle_dir,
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
        "visual_asset_selections": asset_selection_reports,
        "visual_asset_policy": {
            "mode": (
                "procedural_vectors_and_catalog_images_only" if graphics_only and shot_asset_manifest
                else "procedural_vectors_only" if graphics_only
                else "procedural_vectors_catalog_images_and_articulated_rig" if shot_asset_manifest
                else "procedural_vectors_and_articulated_rig"
            ),
            "catalog_image_layers": len(shot_asset_manifest),
            "catalog_image_source": "Mint CC0 1.0 Universal",
            "generated_scene_images": 0,
            "generated_cutout_images": 0,
            "static_image_fallback_allowed": False,
        },
        "diagnostics": {
            "publishing": "disabled",
            "preview_only": bool(director_plan.get("preview_only", True)),
            "rig_scope": (
                "none_motion_graphics_only" if graphics_only else
                "full_body_violin_performance" if has_full_body_performance else
                "upper_body_presenter"
            ),
            "attached_instrument_props": sorted(((character or {}).get("props") or {}).keys()),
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
        "live SVG Motion elements; any selected Mint CC0 instrument cutouts are checksum-verified, "
        "staged as separate seekable image layers and recorded in shot_asset_manifest. No generated "
        "scene plates are used; publication remains controlled by the external verified production "
        "and uploader gates. " + rig_description + "\n",
        encoding="utf-8",
    )
    return project
