#!/usr/bin/env python3
"""Build one unattended, evidence-first four-slot Global Director batch.

This job prepares plans only. It never renders, publishes, or changes approval
records. Research is collected once, each slot uses a distinct verified source
group, and each ready story receives a validated procedural Master Director plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import run as engine  # noqa: E402
from freellmapi_director_provider import FreeLLMAPIError, generate_director_plan  # noqa: E402
from master_creative_director import (
    DIRECTOR_CONTRACT_VERSION,
    normalize_director_plan,
    require_valid_director_plan,
)  # noqa: E402
from run_daily_plan import validate_and_enrich_plan  # noqa: E402
from scheduled_story_builder import SLOT_STORY_TYPES, _build_ready_plan, _performance_recording_path  # noqa: E402
from slot_registry import SLOT_CATALOG, SlotContractError, load_daily_batch  # noqa: E402

TIMEZONE = "Asia/Kolkata"

SLOT_GROUP_ANCHORS = {
    "music-secrets": (
        "violin", "viola", "cello", "fiddle", "soundpost", "acoustic",
        "acoustics", "instrument", "resonance", "vibration", "string",
        "timbre", "luthier", "bridge", "bow",
    ),
    "production-tech": (
        "audio", "djay", "tracksense", "sampling", "sample rate",
        "digital audio", "plugin", "daw", "recording", "production",
        "mixing", "mastering", "sound design", "music technology",
    ),
    "melody-stories": (
        "melody", "melodic", "contour", "composition", "composer",
        "harmony", "harmonic", "chord", "phrase", "motif", "songwriting",
        "arrangement", "pitch", "interval", "cadence", "counterpoint",
        "music theory", "musical theme",
    ),
}


def story_group_matches_slot(slot_id: str, group: dict[str, Any]) -> bool:
    """Keep verified story groups aligned with the editorial purpose of each slot."""
    anchors = SLOT_GROUP_ANCHORS.get(str(slot_id))
    if not anchors:
        return True
    text_parts = [str(group.get("topic_hint") or "")]
    for source in group.get("sources", []):
        if isinstance(source, dict):
            text_parts.append(str(source.get("title") or ""))
    searchable = " ".join(text_parts).casefold()
    return any(anchor in searchable for anchor in anchors)


class GlobalDirectorBatchError(RuntimeError):
    """Raised when the batch cannot be created without risking a duplicate."""

def load_prior_daily_batch_topics(root: str | Path, production_date: str) -> list[str]:
    """Return recent topics from earlier dated batches, newest batch first.

    The global research index intentionally stores unique topics in first-seen
    order. Taking its final N entries therefore loses a topic that was repeated
    across several consecutive days. Recent batch files preserve the actual
    latest-use order and include blocked plans that were already researched.
    """
    batch_root = Path(root) / ".autopilot" / "daily-batches"
    if not batch_root.is_dir():
        return []

    topics: list[str] = []
    recent_batch_count = 8
    prior_paths = [
        path for path in sorted(batch_root.glob("????-??-??.json"), reverse=True)
        if path.stem < production_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem)
    ][:recent_batch_count]
    for batch_path in prior_paths:
        try:
            payload = json.loads(batch_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GlobalDirectorBatchError(
                "Prior daily batch history is unreadable; refusing to plan a possibly repeated topic: "
                + str(batch_path.relative_to(Path(root)))
            ) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("plans"), list):
            raise GlobalDirectorBatchError(
                "Prior daily batch history has an invalid plans array: "
                + str(batch_path.relative_to(Path(root)))
            )
        if str(payload.get("production_date") or "") != batch_path.stem:
            raise GlobalDirectorBatchError(
                "Prior daily batch history has a mismatched production date: "
                + str(batch_path.relative_to(Path(root)))
            )
        for plan in payload["plans"]:
            if not isinstance(plan, dict):
                continue
            for field in ("topic", "core_claim"):
                value = re.sub(r"\s+", " ", str(plan.get(field) or "")).strip()
                if value:
                    topics.append(value[:240])
    return topics


def invalidate_prior_batch_duplicates(
    existing_plans: list[dict[str, Any]],
    historical_topics: list[str],
) -> tuple[set[str], set[str]]:
    """Block retained ready plans whose topic already appeared in an earlier batch."""
    from select_public_queue import _same_story_topic

    invalidated_slots: set[str] = set()
    invalidated_groups: set[str] = set()
    for plan in existing_plans:
        if not isinstance(plan, dict) or str(plan.get("slot_status", "ready")).casefold() != "ready":
            continue
        repeated_topic = ""
        for field in ("topic", "core_claim"):
            candidate = str(plan.get(field) or "").strip()
            if not candidate:
                continue
            repeated_topic = next(
                (old for old in historical_topics if _same_story_topic(candidate, old)),
                "",
            )
            if repeated_topic:
                break
        if not repeated_topic:
            continue
        slot_id = str(plan.get("slot_id") or "")
        group_id = str((plan.get("source_group") or {}).get("group_id") or "")
        plan["slot_status"] = "blocked"
        plan["blocked_reason"] = (
            "Previously ready plan repeats a topic researched in an earlier production batch: "
            + repeated_topic[:320]
            + ". Regenerate this slot with a distinct topic before production."
        )
        invalidated_slots.add(slot_id)
        if group_id:
            invalidated_groups.add(group_id)
    return invalidated_slots, invalidated_groups


def _blocked_plan(production_date: str, slot_id: str, reason: str) -> dict[str, Any]:
    return {
        "production_date": production_date,
        "slot_id": slot_id,
        "slot_status": "blocked",
        "blocked_reason": str(reason).strip()[:1200]
        or "Global Director could not complete this slot safely.",
    }


def _empty_batch(production_date: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "production_date": production_date,
        "generation_mode": "unattended_global_director",
        "plans": [
            _blocked_plan(
                production_date,
                slot_id,
                "Global Director batch generation has not completed; this slot is not eligible to publish.",
            )
            for slot_id in SLOT_CATALOG
        ],
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _commit_paths(root: Path, paths: list[Path], message: str, *, dry_run: bool) -> None:
    """Persist a durable claim before network research, then persist the final batch."""
    if dry_run:
        return
    relative_paths = [str(path.relative_to(root)) for path in paths]
    subprocess.run(["git", "add", "--", *relative_paths], cwd=root, check=True)
    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=root,
        check=False,
    )
    if staged.returncode == 0:
        return
    if staged.returncode != 1:
        raise GlobalDirectorBatchError("Could not inspect staged Global Director records.")
    subprocess.run(
        [
            "git", "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", message,
        ],
        cwd=root,
        check=True,
    )
    last_error = ""
    for _attempt in range(3):
        subprocess.run(["git", "fetch", "origin", "main"], cwd=root, check=True)
        rebased = subprocess.run(
            [
                "git",
                "-c", "user.name=github-actions[bot]",
                "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "rebase", "origin/main",
            ],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        )
        if rebased.returncode != 0:
            subprocess.run(["git", "rebase", "--abort"], cwd=root, check=False)
            raise GlobalDirectorBatchError(
                "Could not rebase Global Director records: " + (rebased.stderr or "")[-1000:]
            )
        pushed = subprocess.run(
            ["git", "push", "origin", "HEAD:main"],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        )
        if pushed.returncode == 0:
            return
        last_error = pushed.stderr or pushed.stdout
    raise GlobalDirectorBatchError(
        "Could not push Global Director records after three attempts: " + str(last_error)[-1000:]
    )


def _is_transient_director_provider_failure(error: BaseException) -> bool:
    """Allow a local storyboard fallback only for provider availability failures."""
    message = str(error).casefold()
    return any(marker in message for marker in (
        "http 429",
        "http 502",
        "http 503",
        "http 504",
        "timed out",
        "request time budget expired",
        "overall director time budget expired",
        "local freellmapi request failed",
        "provider free limits",
    ))


def build_deterministic_director_fallback(
    plan: dict[str, Any],
    *,
    source_context: dict[str, Any],
    fallback_reason: str,
) -> dict[str, Any]:
    """Build a story-bound procedural storyboard when anonymous inference is unavailable.

    The verified editorial plan remains the factual authority. This fallback only
    directs its already approved three scene beats into a small moving storyboard;
    it does not write facts, narration, research, quotes, measurements or dates.
    """
    if not isinstance(plan, dict) or not isinstance(source_context, dict):
        raise GlobalDirectorBatchError("Deterministic Director fallback requires a verified story plan.")
    sentences = engine.narration_sentences(plan.get("narration_script", ""))
    scenes = plan.get("scenes")
    if len(sentences) != 4 or not isinstance(scenes, list) or len(scenes) != 3:
        raise GlobalDirectorBatchError(
            "Deterministic Director fallback requires four validated narration sentences and three approved scene beats."
        )
    if not str(plan.get("core_claim") or "").strip():
        raise GlobalDirectorBatchError(
            "Deterministic Director fallback requires the editorial plan's verified core_claim."
        )

    title = str(plan.get("title") or plan.get("topic") or "Violin Prince music explainer").strip()
    topic = str(plan.get("topic") or title).strip()
    hook = str(plan.get("hook") or sentences[0]).strip()
    core_claim = str(plan.get("core_claim") or "").strip()
    duration_value = source_context.get("target_duration_seconds") or plan.get("target_duration_seconds") or 24
    try:
        duration = float(duration_value)
    except (TypeError, ValueError):
        duration = 24.0
    duration = min(36.0, max(20.0, duration))
    segment = duration / 6.0

    scene_captions = [
        str(scene.get("caption") or f"Story beat {index + 1}").strip()
        for index, scene in enumerate(scenes)
    ]
    if any(not value for value in scene_captions):
        raise GlobalDirectorBatchError("Deterministic Director fallback found an empty approved scene caption.")

    # The deterministic fallback must preserve the approved three-scene visual
    # concepts when the free Director provider is rate-limited. Educational slots
    # receive exact catalogue concepts so a generic word match cannot substitute
    # guitar/cello/keyboard artwork for a violin mechanism or unrelated science prop.
    slot_id = str(plan.get("slot_id") or "").strip()
    slot_visual_contracts = {
        "music-secrets": [
            {
                "required_visual_concepts": ["vibrato-fingerboard"],
                "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                "visual_subject": "Violin stopping finger rocking along the fingerboard",
                "setting": "A close technical violin-neck study with restrained studio lighting.",
                "environment": "abstract",
                "required_vector_mode": "vibrato_fingerboard",
            },
            {
                "required_visual_concepts": ["vibrato-spectrum"],
                "preferred_visual_libraries": ["musical-instruments", "technical-visuals", "audio-production"],
                "visual_subject": "Two vibrato phases changing pitch and harmonic balance",
                "setting": "A precise spectrum-study environment without numerical interface elements.",
                "environment": "laboratory",
                "required_vector_mode": "vibrato_spectrum",
            },
            {
                "required_visual_concepts": ["violin-performance"],
                "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                "visual_subject": "A complete violin and bow as the musical payoff",
                "setting": "A warm concert-stage illustration centered on a complete violin and bow.",
                "environment": "concert_stage",
                "required_vector_mode": "cover_performance",
            },
        ],
        "production-tech": [
            {
                "required_visual_concepts": ["quantization-steps"],
                "preferred_visual_libraries": ["audio-production", "technical-visuals"],
                "visual_subject": "A smooth audio signal represented by discrete amplitude steps",
                "setting": "A clean digital-audio signal study with dark negative space.",
                "environment": "abstract",
                "required_vector_mode": "quantization_steps",
            },
            {
                "required_visual_concepts": ["quantization-steps"],
                "preferred_visual_libraries": ["audio-production", "technical-visuals"],
                "visual_subject": "Coarse and fine amplitude-level resolution of one signal",
                "setting": "A precise comparison of digital amplitude levels, without fake software controls.",
                "environment": "laboratory",
                "required_vector_mode": "quantization_steps",
            },
            {
                "required_visual_concepts": ["violin-performance"],
                "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                "visual_subject": "A complete violin and bow beside a digital-signal motif",
                "setting": "A warm concert-stage illustration with one restrained digital signal accent.",
                "environment": "concert_stage",
                "required_vector_mode": "cover_performance",
            },
        ],
        "melody-stories": [
            {
                "required_visual_concepts": ["melody-triad"],
                "preferred_visual_libraries": ["music-theory", "technical-visuals"],
                "visual_subject": "Three distinct chord tones forming a minor-triad motive",
                "setting": "A sparse music-theory stage with three clear pitch points.",
                "environment": "abstract",
                "required_vector_mode": "melody_triad",
            },
            {
                "required_visual_concepts": ["melody-neighbor"],
                "preferred_visual_libraries": ["music-theory", "technical-visuals"],
                "visual_subject": "One neighboring ornamental pitch resolving back to a triad tone",
                "setting": "A focused music-theory study showing the neighboring note and return.",
                "environment": "laboratory",
                "required_vector_mode": "melody_neighbor",
            },
            {
                "required_visual_concepts": ["violin-performance"],
                "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                "visual_subject": "A complete violin and bow beside a three-tone melodic motif",
                "setting": "A warm concert-stage illustration with a small three-tone motif.",
                "environment": "concert_stage",
                "required_vector_mode": "cover_performance",
            },
        ],
    }
    scene_specific_contracts = [
        scene.get("director_visual_contract") if isinstance(scene, dict) else None
        for scene in scenes
    ]
    required_contract_fields = {
        "required_visual_concepts",
        "preferred_visual_libraries",
        "visual_subject",
        "setting",
        "environment",
        "required_vector_mode",
    }
    if (
        len(scene_specific_contracts) == len(scenes)
        and all(
            isinstance(contract, dict)
            and required_contract_fields.issubset(contract)
            and isinstance(contract.get("required_visual_concepts"), list)
            and contract.get("required_visual_concepts")
            and isinstance(contract.get("preferred_visual_libraries"), list)
            and contract.get("preferred_visual_libraries")
            for contract in scene_specific_contracts
        )
    ):
        strict_scene_contracts = scene_specific_contracts
    else:
        strict_scene_contracts = slot_visual_contracts.get(slot_id)
    if strict_scene_contracts and len(scenes) != len(strict_scene_contracts):
        raise GlobalDirectorBatchError(
            f"Strict visual fallback for {slot_id} requires exactly {len(strict_scene_contracts)} approved scene beats."
        )

    palette = {
        "dominant": "#211A18",
        "secondary": "#B86F45",
        "accent": "#E7D6B5",
        "harmony": "temperature_contrast",
        "reasoning": (
            "Near-black walnut provides a quiet stage, copper marks the moving musical idea, "
            "and warm ivory keeps essential details legible."
        ),
        "contrast_strategy": (
            "Reserve copper for moving focal elements; keep typography in warm ivory over "
            "dark negative space without cards or backing panels."
        ),
    }
    environments = ("concert_stage", "abstract", "laboratory", "city_night", "concert_stage", "abstract")
    sizes = ("wide", "macro", "medium", "overhead", "medium", "wide")
    camera_moves = ("dolly_in", "truck_left", "orbit", "pan", "tracking", "dolly_out")
    transitions = ("match_cut", "whip_pan", "dissolve", "light_transition", "cut", "none")
    purposes = ("hook", "context", "reveal", "explanation", "payoff", "ending")
    visual_subjects = (
        "The opening question in one moving musical line",
        scene_captions[0] + " — a close visual reading",
        scene_captions[1] + " — the central mechanism",
        scene_captions[1] + " — the wider relationship",
        scene_captions[2] + " — an illustrated violin payoff",
        "The complete idea resolves into one final musical image",
    )
    visual_descriptions = (
        "A single copper line enters a dark stage and begins a measured, clearly visible movement.",
        "A close macro composition isolates the first approved story beat as a small moving signal.",
        "A central signal travels through a layered abstract environment to reveal the second approved story beat.",
        "A wider overhead view connects the moving elements without adding measurements or unsupported labels.",
        "The complete Violin Prince performer appears in an original illustrative violin-performance insert; it is not presented as recorded live footage.",
        "The final wide composition brings the three approved story beats together and lets the movement settle.",
    )
    settings = (
        "A dark concert stage with deep negative space and one warm focal light.",
        "An abstract close-up environment built around a single amber motion path.",
        "A precise laboratory-like space used only as a conceptual visual metaphor.",
        "A layered night-city environment with separated foreground and background movement.",
        "A warm concert-stage environment reserved for the illustrated violin payoff.",
        "An abstract final stage where the approved story beats resolve into one composition.",
    )
    narration_map = (0, 1, 1, 2, 3, 3)
    object_sets = (
        [
            {"id": "opening-line", "kind": "light_streak", "x": 0.18, "y": 0.54, "size": 34, "color": "#B86F45", "motion": "travel_right", "depth_plane": "midground", "period_seconds": 2.0},
            {"id": "opening-pulse", "kind": "orb", "x": 0.52, "y": 0.5, "size": 42, "color": "#E7D6B5", "motion": "pulse", "depth_plane": "foreground", "period_seconds": 1.6},
        ],
        [
            {"id": "macro-ring", "kind": "ring", "x": 0.5, "y": 0.44, "size": 56, "color": "#B86F45", "motion": "sway", "depth_plane": "midground", "period_seconds": 1.3},
            {"id": "macro-spark", "kind": "spark", "x": 0.73, "y": 0.32, "size": 18, "color": "#E7D6B5", "motion": "flicker", "depth_plane": "background", "period_seconds": 1.8},
        ],
        [
            {"id": "mechanism-path", "kind": "comet", "x": 0.18, "y": 0.54, "size": 30, "color": "#B86F45", "motion": "travel_right", "depth_plane": "midground", "period_seconds": 1.7},
            {"id": "mechanism-node", "kind": "orb", "x": 0.68, "y": 0.48, "size": 24, "color": "#E7D6B5", "motion": "pulse", "depth_plane": "foreground", "period_seconds": 2.2},
        ],
        [
            {"id": "wide-orbit", "kind": "ring", "x": 0.5, "y": 0.5, "size": 72, "color": "#B86F45", "motion": "orbit", "depth_plane": "midground", "period_seconds": 2.8},
            {"id": "wide-particle", "kind": "particle", "x": 0.82, "y": 0.26, "size": 12, "color": "#E7D6B5", "motion": "drift", "depth_plane": "background", "period_seconds": 3.2},
        ],
        [
            {"id": "payoff-glow", "kind": "orb", "x": 0.52, "y": 0.46, "size": 52, "color": "#E7D6B5", "motion": "pulse", "depth_plane": "midground", "period_seconds": 1.9},
            {"id": "payoff-trail", "kind": "light_streak", "x": 0.2, "y": 0.66, "size": 28, "color": "#B86F45", "motion": "travel_right", "depth_plane": "foreground", "period_seconds": 2.4},
        ],
        [
            {"id": "ending-ring", "kind": "ring", "x": 0.5, "y": 0.5, "size": 66, "color": "#B86F45", "motion": "pulse", "depth_plane": "midground", "period_seconds": 2.6},
            {"id": "ending-spark", "kind": "spark", "x": 0.78, "y": 0.3, "size": 16, "color": "#E7D6B5", "motion": "flicker", "depth_plane": "background", "period_seconds": 1.5},
        ],
    )

    shots: list[dict[str, Any]] = []
    for index in range(6):
        start = round(index * segment, 3)
        end = round((index + 1) * segment, 3)
        visible = index in {0, 4, 5}
        shot_scene_index = 0 if index < 2 else 1 if index < 4 else 2
        source_scene = scenes[shot_scene_index]
        strict_visual = strict_scene_contracts[shot_scene_index] if strict_scene_contracts else None
        if strict_visual:
            visual_subject = str(strict_visual["visual_subject"])
            setting = str(strict_visual["setting"])
            approved_prompt = str(source_scene.get("image_prompt") or "").strip()
            if not approved_prompt:
                raise GlobalDirectorBatchError(
                    f"Strict visual fallback for {slot_id} is missing the approved scene image_prompt."
                )
            visual_variation = (
                "Opening beat: establish the focal mechanism clearly, then guide the camera toward its most important contact point."
                if index % 2 == 0 else
                "Follow-up beat: use a tighter alternate angle and reveal the next explanatory detail through controlled focal movement."
            )
            visual_description = (
                approved_prompt
                + " " + visual_variation
                + " Preserve this approved story-specific subject; do not substitute unrelated instruments, "
                "generic science props or decorative imagery for the required visual plate."
            )
            environment = str(strict_visual["environment"])
        else:
            visual_subject = visual_subjects[index]
            setting = settings[index]
            visual_description = visual_descriptions[index] + " Approved beat: " + scene_captions[shot_scene_index] + "."
            environment = environments[index]
        shot = {
            "id": f"fallback-shot-{index + 1:02d}",
            "start_seconds": start,
            "end_seconds": end,
            "purpose": purposes[index],
            "visual_subject": visual_subject,
            "setting": setting,
            "visual_description": visual_description,
            "composition": (
                "Keep one focal movement in the central safe area, the whole frame readable on a phone, "
                "and genuine negative space around the subject; no subtitle cards or opaque backing panels."
            ),
            "camera": {
                "shot_size": sizes[index],
                "angle": (
                    "audience-level three-quarter view" if index in {0, 4, 5}
                    else "precise close technical view" if index in {1, 2}
                    else "overhead editorial view"
                ),
                "movement": camera_moves[index],
                "focus": visual_subject,
            },
            "animation": {
                "subject_action": (
                    "The full-body Violin Prince performer sustains a restrained, looping violin phrase."
                    if visible else
                    "The story's focal signal travels and responds in a measured sequence."
                ),
                "environment_motion": "Layered haze and distant particles move at a slower parallax rate than the focal objects.",
                "graphic_action": "A concise unboxed line or marker follows the approved scene beat; no unsourced figures or labels appear.",
                "depth_motion": "Background atmosphere drifts slowly while the midground signal and foreground accent move independently.",
                "motion_rationale": (
                    "The movement directs attention to the approved story beat without adding new factual claims."
                ),
            },
            "procedural_scene": {
                "environment": environment,
                "objects": [dict(item) for item in object_sets[index]],
            },
            "character_action": {
                "visible": visible,
                "gesture": "violin_performance",
                "expression": "focused" if index != 5 else "happy",
                "loop": True,
                "cycle_duration_seconds": 2.0,
                "root_motion": {"type": "sway", "intensity": 0.12},
            },
            "transition_to_next": transitions[index],
            "narration_cue": sentences[narration_map[index]],
            "music_cue": (
                "Editorial synchronization target: align the approved narration beat and scene reveal; "
                "no unmeasured beat time is claimed."
            ),
            "sound_effects": [],
        }
        if strict_visual:
            shot.update({
                "strict_visual_requirements": True,
                "required_visual_concepts": list(strict_visual["required_visual_concepts"]),
                "preferred_visual_libraries": list(strict_visual["preferred_visual_libraries"]),
                "required_vector_mode": str(strict_visual["required_vector_mode"]),
            })
        shots.append(shot)

    director = {
        "schema_version": 2,
        "render_mode": "procedural_2d",
        "story_understanding": {
            "central_truth": core_claim,
            "viewer_question": hook,
            "emotional_arc": ["curiosity", "recognition", "discovery", "musical payoff"],
            "key_revelations": sentences[1:],
        },
        "visual_concept": {
            "concept_name": title,
            "visual_metaphor": (
                "Three approved story beats become a single moving signal path, "
                "then resolve in an original illustrated Violin Prince performance."
            ),
            "creative_rationale": (
                "The editorial plan supplies the verified facts and scene concepts; this deterministic "
                "direction adds only camera, depth and motion language for the approved beats."
            ),
            "art_direction": (
                "Premium 2D editorial motion design, warm walnut shadows, restrained copper light, "
                "warm ivory highlights and an unchanged approved Violin Prince performance rig."
            ),
            "palette": palette,
            "lighting_plan": "Low-key walnut stage lighting, warm focal illumination and restrained atmospheric depth.",
            "composition_language": "One focal subject, varied scale, layered parallax and generous negative space.",
        },
        "storyboard": {
            "duration_seconds": round(duration, 3),
            "shots": shots,
        },
        "edit_direction": {
            "pacing": "Six purposeful beats: hook, two explanatory angles, a reveal, the violin payoff and a final resolution.",
            "transition_language": "Use restrained match cuts, one motivated whip pan and short dissolves only where the visual path continues.",
            "typography": "Short, readable on-video typography placed directly over negative space; no cards, panels or text boxes.",
            "sound_design": "Keep the approved narration clear; keep any original or cleared violin illustration bed secondary.",
            "music_mood": "Curious and warm, gradually opening into a musical payoff.",
            "music_sync_cues": [
                {
                    "time_seconds": round(duration * 0.28, 3),
                    "event": "Reveal the second approved scene beat.",
                    "reason": "Editorial target aligned to the narration; not a measured beat claim.",
                },
                {
                    "time_seconds": round(duration * 0.72, 3),
                    "event": "Resolve the illustrated violin payoff.",
                    "reason": "Editorial target aligned to the final narration phrase; not a measured beat claim.",
                },
            ],
            "final_payoff": (
                "Resolve the verified core claim into the final approved cover-performance beat, "
                "then let the full-body Violin Prince silhouette hold the final frame."
            ),
        },
    }
    director = normalize_director_plan(director, story_context=source_context)
    require_valid_director_plan(director)
    director["_director_provider"] = {
        "provider": "deterministic_procedural_fallback",
        "model_selection": "local_storyboard_template_v1",
        "fallback_reason": str(fallback_reason).strip()[:700],
        "contract_version": DIRECTOR_CONTRACT_VERSION,
        "tool_access": "none",
        "cost_policy": "no_inference_request",
    }
    return director


def _can_use_curated_deterministic_seed_fallback(seed: dict[str, Any], error: BaseException) -> bool:
    """Permit the reviewed local melody story only for an explicit skip or provider outage."""
    if not isinstance(seed, dict) or not isinstance(seed.get("deterministic_fallback"), dict):
        return False
    message = str(error).casefold()
    if "editorial agent skipped" in message:
        return True
    return _is_transient_director_provider_failure(error) or (
        "text-planning model candidates failed safely" in message
        and any(marker in message for marker in ("http 429", "timed out", "time budget expired"))
    )


def build_curated_reference_leads(seed: dict[str, Any]) -> list[dict[str, Any]]:
    """Create stable, URL-derived source identities for reviewed reference URLs."""
    references = seed.get("reference_urls", []) if isinstance(seed, dict) else []
    leads: list[dict[str, Any]] = []
    for reference in references:
        if not isinstance(reference, dict):
            continue
        url = str(reference.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            continue
        title = str(reference.get("title") or "").strip()
        stable_url = engine.source_key(url)
        stable_identity = stable_url or (
            engine._normalized_publisher_domain(url)
            + "|"
            + re.sub(r"\s+", " ", title.casefold()).strip()
        )
        digest = hashlib.sha256(stable_identity.encode("utf-8")).hexdigest()[:16].upper()
        leads.append({
            "title": title,
            "url": url,
            "source_id": str(reference.get("source_id") or ("SRC_" + digest)),
            "publisher_domain": engine._normalized_publisher_domain(url),
            "source_feed": "curated evergreen reference",
            "link_type": "discovery_lead",
        })
    return leads


def build_curated_deterministic_source_group(
    slot_id: str,
    seed: dict[str, Any],
    research_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Bind a curated plan directly to its approved, verified publisher page.

    The reviewed seed already fixes the topic, claim, narration and quotation
    evidence. Avoid the generic AI relevance/grouping stage, then let the
    normal plan validator re-fetch the selected article and verify every quote.
    """
    specification = seed.get("deterministic_fallback") if isinstance(seed, dict) else None
    allowed_story_types = set(SLOT_STORY_TYPES.get(slot_id, ()))
    allowed_domains = {
        engine._normalized_publisher_domain(value)
        for value in (
            specification.get("allowed_publisher_domains", [])
            if isinstance(specification, dict) else []
        )
        if engine._normalized_publisher_domain(value)
    }
    if (
        not isinstance(specification, dict)
        or specification.get("content_origin") != "curated_deterministic_evergreen_explainer"
        or str(seed.get("story_type") or "") not in allowed_story_types
        or not allowed_domains
    ):
        raise GlobalDirectorBatchError(
            "No approved curated deterministic source contract exists for this slot."
        )

    approved_sources: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    for candidate in research_items:
        if not isinstance(candidate, dict):
            continue
        domain = engine._normalized_publisher_domain(
            candidate.get("publisher_domain") or candidate.get("url", "")
        )
        approved_host = any(
            domain == value or domain.endswith("." + value)
            for value in allowed_domains
        )
        direct = engine.is_direct_publisher_article(candidate)
        verified = candidate.get("article_page_verified") is True
        readable = len(str(candidate.get("evidence_text") or "").strip()) >= 120
        authoritative = engine._is_authoritative_evergreen_reference(
            candidate.get("publisher_domain") or candidate.get("url", "")
        )
        if approved_host and direct and verified and readable and authoritative:
            approved_sources.append(dict(candidate))
        else:
            diagnostics.append(
                str(candidate.get("source_id") or candidate.get("title") or "source")[:48]
                + ": host=" + domain
                + ", approved=" + str(approved_host)
                + ", direct=" + str(direct)
                + ", verified=" + str(verified)
                + ", readable=" + str(readable)
                + ", authoritative=" + str(authoritative)
                + ", resolution=" + str(candidate.get("publisher_resolution_status") or "not_attempted")
                + ", error=" + str(candidate.get("publisher_resolution_error") or "")[:160]
            )

    # Each reviewed deterministic slot names one exact authoritative article.
    # Do not combine multiple pages or silently substitute an unapproved host.
    if len(approved_sources) != 1:
        raise GlobalDirectorBatchError(
            "Curated deterministic plan requires exactly one direct, readable article "
            "from its approved authoritative publisher. Source diagnostics: "
            + " | ".join(diagnostics[:5])[:900]
        )

    source = approved_sources[0]
    source_id = str(source.get("source_id") or "").strip()
    url = str(source.get("url") or "").strip()
    if not source_id or not url:
        raise GlobalDirectorBatchError(
            "The curated authoritative article is missing a stable source ID or URL."
        )
    family = engine.publisher_family_domain(
        source.get("publisher_domain") or url
    )
    if not family:
        raise GlobalDirectorBatchError(
            "The curated authoritative article has no publisher-family identity."
        )
    identity = hashlib.sha256(
        (str(slot_id) + "|" + url).encode("utf-8")
    ).hexdigest()[:12].upper()
    return {
        "group_id": "CURATED_" + identity,
        "topic_hint": str(seed.get("topic") or seed.get("title") or ""),
        "evidence_mode": "evergreen_reference",
        "source_ids": [source_id],
        "publisher_families": [family],
        "independent_publisher_count": 1,
        "sources": [source],
        "evidence_characters": len(str(source.get("evidence_text") or "")),
        "selection_mode": "curated_exact_host_source",
    }


def build_curated_deterministic_plan_from_references(
    slot_id: str,
    production_date: str,
    seed: dict[str, Any],
    research_items: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a curated plan without AI topic grouping or story planning."""
    group = build_curated_deterministic_source_group(
        slot_id, seed, research_items
    )
    plan = build_curated_deterministic_evergreen_plan(
        slot_id, production_date, seed, group
    )
    return plan, group


def build_curated_deterministic_evergreen_plan(
    slot_id: str,
    production_date: str,
    seed: dict[str, Any],
    source_group: dict[str, Any],
) -> dict[str, Any]:
    """Build a reviewed curated story from one verified authoritative reference."""
    specification = seed.get("deterministic_fallback") if isinstance(seed, dict) else None
    allowed_slots = {
        slot: set(story_types) for slot, story_types in SLOT_STORY_TYPES.items()
    }
    allowed_domains = {
        engine._normalized_publisher_domain(value)
        for value in (specification.get("allowed_publisher_domains", []) if isinstance(specification, dict) else [])
        if engine._normalized_publisher_domain(value)
    }
    if (
        slot_id not in allowed_slots
        or not isinstance(specification, dict)
        or specification.get("content_origin") != "curated_deterministic_evergreen_explainer"
        or str(seed.get("story_type") or "") not in allowed_slots.get(slot_id, set())
        or not allowed_domains
    ):
        raise GlobalDirectorBatchError("No approved deterministic editorial fallback exists for this seed.")

    def approved_publisher(item: dict[str, Any]) -> bool:
        host = engine._normalized_publisher_domain(
            item.get("publisher_domain") or item.get("url", "")
        )
        return any(host == domain or host.endswith("." + domain) for domain in allowed_domains)

    sources: list[dict[str, Any]] = []
    source_diagnostics: list[str] = []
    for candidate in source_group.get("sources", []):
        if not isinstance(candidate, dict):
            source_diagnostics.append("non_object_source")
            continue
        domain_value = candidate.get("publisher_domain") or candidate.get("url", "")
        normalized_domain = engine._normalized_publisher_domain(domain_value)
        approved = approved_publisher(candidate)
        direct = engine.is_direct_publisher_article(candidate)
        verified = candidate.get("article_page_verified") is True
        readable = len(str(candidate.get("evidence_text") or "").strip()) >= 120
        authoritative = engine._is_authoritative_evergreen_reference(domain_value)
        if approved and direct and verified and readable and authoritative:
            sources.append(dict(candidate))
        else:
            source_diagnostics.append(
                str(candidate.get("source_id") or candidate.get("title") or "source")[:60]
                + ": domain=" + normalized_domain
                + ", allowlist=" + ",".join(sorted(allowed_domains))
                + ", approved=" + str(approved)
                + ", direct=" + str(direct)
                + ", verified=" + str(verified)
                + ", readable=" + str(readable)
                + ", authoritative=" + str(authoritative)
                + ", resolution=" + str(candidate.get("publisher_resolution_status") or "not_attempted")
                + ", error=" + str(candidate.get("publisher_resolution_error") or "")[:160]
            )
    if len(sources) != 1:
        raise GlobalDirectorBatchError(
            "The curated deterministic fallback requires exactly one directly verified authoritative source "
            "from its approved publisher domain; source diagnostics: "
            + " | ".join(source_diagnostics[:4])[:900]
        )
    source = sources[0]
    source_id = str(source.get("source_id") or "").strip()
    evidence_text = re.sub(r"\s+", " ", str(source.get("evidence_text") or "")).strip()
    if not source_id or len(evidence_text) < 120:
        raise GlobalDirectorBatchError("The curated reference has no stable source ID or readable article body for the selected slot.")

    evidence = []
    quoted_words = 0
    for record in specification.get("narration_evidence", []):
        if not isinstance(record, dict):
            raise GlobalDirectorBatchError("The curated melody fallback contains an invalid evidence record.")
        try:
            sentence_number = int(record.get("sentence_number"))
        except (TypeError, ValueError) as exc:
            raise GlobalDirectorBatchError("The curated melody evidence has an invalid sentence number.") from exc
        quote = re.sub(r"\s+", " ", str(record.get("quote") or "")).strip()
        if sentence_number not in (2, 3, 4):
            raise GlobalDirectorBatchError("A curated narration quotation has an invalid sentence number.")
        if len(quote) < 28:
            raise GlobalDirectorBatchError(
                f"A curated narration quotation for sentence={sentence_number} is shorter than the 28-character evidence minimum."
            )
        if quote.casefold() not in evidence_text.casefold():
            evidence_preview = evidence_text[:420]
            raise GlobalDirectorBatchError(
                "A curated narration quotation is not an exact substring of the verified article body: "
                f"sentence={sentence_number}; source_id={source_id}; quote={quote[:140]!r}; "
                f"evidence_chars={len(evidence_text)}; evidence_excerpt={evidence_preview!r}."
            )
        quoted_words += engine.narration_word_count(quote)
        evidence.append({"sentence_number": sentence_number, "source_id": source_id, "quote": quote})
    if [item["sentence_number"] for item in evidence] != [2, 3, 4] or quoted_words > 25:
        raise GlobalDirectorBatchError(
            "The curated fallback must cite each factual sentence and stay within 25 quoted words."
        )

    sentences = [
        re.sub(r"\s+", " ", str(value or "")).strip()
        for value in specification.get("narration_sentences", [])
    ]
    if len(sentences) != 4:
        raise GlobalDirectorBatchError("The curated melody fallback requires exactly four narration sentences.")
    narration = " ".join(sentences)
    narration_issue = engine.narration_validation_error(narration)
    if narration_issue:
        raise GlobalDirectorBatchError("The curated narration failed delivery validation: " + narration_issue)

    title = str(seed.get("title") or "").strip()
    topic = str(seed.get("topic") or "").strip()
    plan = {
        "production_date": production_date,
        "slot_id": slot_id,
        "slot_status": "ready",
        "story_type": str(seed.get("story_type") or ""),
        "topic": topic,
        "title": title,
        "core_claim": str(specification.get("core_claim") or "").strip(),
        "hook": str(specification.get("hook") or sentences[0]),
        "description": (
            "An original Violin Prince educational music explainer based on "
            + str(specification.get("reference_attribution") or source.get("title") or "the selected authoritative reference")
            + " "
            + str(source.get("url") or "")
        ),
        "hashtags": ["#Violin", "#Melody", "#MusicTheory", "#ViolinPrince"],
        "narrative_style": "documentary",
        "cover_payoff": str(specification.get("cover_payoff") or ""),
        "narration_sentences": sentences,
        "narration_script": narration,
        "narration_evidence": evidence,
        "sources": [source],
        "evidence_mode": "evergreen_reference",
        "content_origin": "curated_deterministic_evergreen_explainer",
        "story_plan_provider": "curated_deterministic_reference_fallback",
        "target_duration_seconds": 24,
        "timeline": [],
        "scenes": [dict(item) for item in specification.get("scenes", []) if isinstance(item, dict)],
        "publish_metadata": {
            "title": title,
            "description": (
                str(specification.get("reference_attribution") or source.get("title") or "")
                + " "
                + str(source.get("url") or "")
            ),
            "tags": ["melodic contour", "melody", "music theory", "violin", "Violin Prince"],
            "category_id": "10",
            "default_language": "en",
            "privacy_status": "public",
            "made_for_kids": False,
        },
    }
    verified_plan, verified_sources = validate_and_enrich_plan(plan)
    verified_plan["source_group"] = {
        "group_id": str(source_group.get("group_id") or ""),
        "topic_hint": str(source_group.get("topic_hint") or topic),
        "publisher_families": list(source_group.get("publisher_families") or []),
        "independent_publisher_count": int(source_group.get("independent_publisher_count") or 1),
        "source_ids": [str(item.get("source_id") or "") for item in verified_sources],
        "verified_source_ids": [str(item.get("source_id") or "") for item in verified_sources],
    }
    verified_plan["sources"] = verified_sources
    verified_plan["production_date"] = production_date
    verified_plan["slot_id"] = slot_id
    verified_plan["slot_status"] = "ready"
    verified_plan["content_origin"] = "curated_deterministic_evergreen_explainer"
    verified_plan["story_plan_provider"] = "curated_deterministic_reference_fallback"
    creative_issues = engine.validate_creative_plan(verified_plan)
    if creative_issues:
        raise GlobalDirectorBatchError(
            "Curated deterministic melody plan failed the approved Violin Prince creative checks: "
            + " ".join(creative_issues)
        )
    return verified_plan


def _build_curated_seed_plan_from_verified_sources(
    slot_id: str,
    production_date: str,
    seed: dict[str, Any],
    candidate_sources: list[dict[str, Any]],
    *,
    now: datetime,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Use reviewed narration as soon as its allowlisted publisher article is verified.

    This avoids asking an unreliable free model to rewrite facts that already
    have an approved, quote-checked narration. The normal AI planner remains
    available when the curated publisher article cannot be verified.
    """
    specification = seed.get("deterministic_fallback") if isinstance(seed, dict) else None
    if not isinstance(specification, dict):
        return None

    allowed_domains = {
        engine._normalized_publisher_domain(value)
        for value in specification.get("allowed_publisher_domains", [])
        if engine._normalized_publisher_domain(value)
    }
    if not allowed_domains:
        return None

    fallback_sources: list[dict[str, Any]] = []
    for item in candidate_sources:
        if not isinstance(item, dict) or item.get("article_page_verified") is not True:
            continue
        host = engine._normalized_publisher_domain(
            item.get("publisher_domain") or item.get("url", "")
        )
        if any(host == domain or host.endswith("." + domain) for domain in allowed_domains):
            fallback_sources.append(dict(item))

    if not fallback_sources:
        return None

    fallback_group = engine.build_evergreen_reference_story_group(
        str(seed.get("topic") or ""),
        fallback_sources,
        as_of=now,
    )
    plan = build_curated_deterministic_evergreen_plan(
        slot_id,
        production_date,
        seed,
        fallback_group,
    )
    return plan, fallback_group


def _director_for_plan(
    plan: dict[str, Any],
    *,
    production_date: str,
    slot_id: str,
) -> dict[str, Any]:
    verified_plan, verified_sources = validate_and_enrich_plan(plan)
    source_context = {
        "topic": str(verified_plan.get("topic") or verified_plan.get("core_claim") or ""),
        "title": str(verified_plan.get("title") or ""),
        "hook": str(verified_plan.get("hook") or ""),
        "core_claim": str(verified_plan.get("core_claim") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
        "verified_sources": verified_sources,
        "evidence_mode": str(verified_plan.get("evidence_mode") or "news"),
        "content_origin": str(verified_plan.get("content_origin") or "source_verified_current_story"),
        "target_duration_seconds": verified_plan.get("target_duration_seconds"),
        "slot_id": slot_id,
        "content_category": SLOT_CATALOG[slot_id],
        "rendering_intent": "scheduled_public_production",
        "performance_mode": str(verified_plan.get("performance_mode") or ""),
        "performance_input": dict(verified_plan.get("performance_input") or {}),
        "performance_provenance_rule": (
            "For MIDI mode, use the exact supplied note/beat map and label audio as CC0 sampled MIDI rendering, "
            "never as a creator-recorded take. For recorded mode, use only the creator's analysed recording."
        ) if slot_id == "real-performance" else "",
    }
    try:
        director = generate_director_plan(source_context)
    except FreeLLMAPIError as exc:
        if not _is_transient_director_provider_failure(exc):
            raise
        director = build_deterministic_director_fallback(
            verified_plan,
            source_context=source_context,
            fallback_reason=str(exc),
        )
        engine.log(
            "Master Director inference was unavailable; using the local story-bound procedural fallback "
            "after the editorial, source, narration, quote and creative checks passed: "
            + str(exc)[:220]
        )
    if director.get("render_mode") != "procedural_2d":
        raise GlobalDirectorBatchError(
            "Master Director must return render_mode='procedural_2d'; static-image plans are not accepted."
        )
    provider = director.get("_director_provider")
    if not isinstance(provider, dict) or provider.get("provider") not in {
        "freellmapi",
        "deterministic_procedural_fallback",
    }:
        raise GlobalDirectorBatchError("Master Director provider provenance is missing or unexpected.")
    if (
        provider.get("provider") == "deterministic_procedural_fallback"
        and (
            provider.get("model_selection") != "local_storyboard_template_v1"
            or not str(provider.get("fallback_reason") or "").strip()
        )
    ):
        raise GlobalDirectorBatchError("Deterministic Master Director fallback provenance is incomplete.")
    if str(provider.get("contract_version") or "") != DIRECTOR_CONTRACT_VERSION:
        raise GlobalDirectorBatchError("Master Director contract version does not match the renderer.")

    director["production_binding"] = {
        "production_date": production_date,
        "slot_id": slot_id,
        "title": str(verified_plan.get("title") or ""),
        "topic": str(verified_plan.get("topic") or ""),
        "narration_script": str(verified_plan.get("narration_script") or ""),
    }
    # The caller marks the daily slot as Global Director-authored; the renderer
    # assigns its own trusted provider marker rather than trusting model output.
    return director


def mark_interrupted_batch(
    root: str | Path,
    *,
    production_date: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Make an unfinished run safely resumable without discarding ready slots."""
    root = Path(root).resolve()
    try:
        if datetime.strptime(production_date, "%Y-%m-%d").date().isoformat() != production_date:
            raise ValueError("not canonical")
    except ValueError as exc:
        raise GlobalDirectorBatchError("production_date must use canonical YYYY-MM-DD.") from exc

    batch_path = root / ".autopilot" / "daily-batches" / f"{production_date}.json"
    run_path = root / ".autopilot" / "global-director-runs" / f"{production_date}.json"
    if not run_path.is_file():
        return {"status": "no_active_run", "production_date": production_date}
    try:
        run_record = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GlobalDirectorBatchError("Could not read the Global Director run ledger safely: " + str(exc)) from exc
    if not isinstance(run_record, dict):
        raise GlobalDirectorBatchError("The Global Director run ledger must contain one JSON object.")
    if str(run_record.get("status") or "") != "researching":
        return {
            "status": "unchanged",
            "production_date": production_date,
            "reason": "The run ledger is no longer marked researching.",
        }

    plans = load_daily_batch(batch_path, expected_date=production_date)
    completed_slots = {
        str(value) for value in run_record.get("completed_slot_ids", [])
        if str(value) in SLOT_CATALOG
    }
    ready_slots = [
        str(plan["slot_id"]) for plan in plans
        if plan.get("slot_status") == "ready"
    ]
    blocked_slots = [
        str(plan["slot_id"]) for plan in plans
        if plan.get("slot_status") != "ready"
    ]
    for plan in plans:
        slot_id = str(plan.get("slot_id") or "")
        if slot_id in blocked_slots and slot_id not in completed_slots:
            plan["blocked_reason"] = (
                "This slot had not completed before the previous generation attempt ended; "
                "it is eligible for the next recovery attempt."
            )

    batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
    batch_payload["plans"] = plans
    _write_json(batch_path, batch_payload)

    run_record.update({
        "status": "interrupted",
        "interrupted_at": datetime.now(ZoneInfo("UTC")).isoformat(),
        "interruption_reason": (
            "The generation step ended before all four slots completed. "
            "Ready slot plans are preserved; unfinished slots may be retried."
        ),
        "ready_slots": ready_slots,
        "blocked_slots": blocked_slots,
        "completed_slot_ids": sorted(completed_slots),
        "uncompleted_slot_ids": [slot for slot in SLOT_CATALOG if slot not in completed_slots],
        "batch_sha256": hashlib.sha256(batch_path.read_bytes()).hexdigest(),
        "rendered": False,
        "published": False,
    })
    _write_json(run_path, run_record)
    _commit_paths(
        root,
        [batch_path, run_path],
        f"Mark Global Director batch {production_date} interrupted and resumable",
        dry_run=dry_run,
    )
    return {
        "status": "interrupted",
        "production_date": production_date,
        "ready_slots": len(ready_slots),
        "blocked_slots": blocked_slots,
        "resumable": True,
    }


def build_global_director_batch(
    root: str | Path,
    *,
    production_date: str,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    root = Path(root).resolve()
    try:
        if datetime.strptime(production_date, "%Y-%m-%d").date().isoformat() != production_date:
            raise ValueError("not canonical")
    except ValueError as exc:
        raise GlobalDirectorBatchError("production_date must use canonical YYYY-MM-DD.") from exc

    if os.environ.get("AUTOPILOT_TEXT_PROVIDER", "").strip().casefold() != "freellmapi":
        raise GlobalDirectorBatchError(
            "Global Director batch requires AUTOPILOT_TEXT_PROVIDER=freellmapi; Copilot is not used."
        )
    if os.environ.get("MASTER_DIRECTOR_PROVIDER", "").strip().casefold() not in {"", "freellmapi"}:
        raise GlobalDirectorBatchError("Global Director batch does not permit a non-FreeLLMAPI Director provider.")

    batch_path = root / ".autopilot" / "daily-batches" / f"{production_date}.json"
    run_path = root / ".autopilot" / "global-director-runs" / f"{production_date}.json"
    previous_run_record: dict[str, Any] = {}
    existing_plans: list[dict[str, Any]] = []
    recovery_reason = ""

    invalidated_slot_ids: set[str] = set()
    invalidated_group_ids: set[str] = set()
    historical_topics = load_prior_daily_batch_topics(root, production_date)
    if batch_path.exists():
        try:
            existing_batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
            if not isinstance(existing_batch_payload, dict):
                raise SlotContractError("Existing daily batch must be one JSON object.")
            existing_plans = load_daily_batch(batch_path, expected_date=production_date)
        except (SlotContractError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {
                "status": "invalid_batch_preserved",
                "production_date": production_date,
                "ready_slots": 0,
                "reason": "The existing batch failed its contract and was preserved for manual reconciliation: " + str(exc)[:500],
            }

        # A ready marker is not permanent approval. Revalidate retained scripts
        # whenever the voice contract changes, so old plans cannot bypass the
        # current private Qwen3 constraints during blocked-slot recovery.
        for existing_plan in existing_plans:
            if existing_plan.get("slot_status", "ready") != "ready":
                continue
            narration_issue = engine.narration_validation_error(
                str(existing_plan.get("narration_script") or "")
            )
            if not narration_issue:
                continue
            slot_id = str(existing_plan.get("slot_id") or "")
            group_id = str(
                (existing_plan.get("source_group") or {}).get("group_id") or ""
            )
            existing_plan["slot_status"] = "blocked"
            existing_plan["blocked_reason"] = (
                "Previously ready narration is incompatible with the current private Qwen3 voice contract; "
                "the slot must be regenerated. " + narration_issue
            )
            invalidated_slot_ids.add(slot_id)
            if group_id:
                invalidated_group_ids.add(group_id)
        duplicate_slots, duplicate_groups = invalidate_prior_batch_duplicates(
            existing_plans, historical_topics
        )
        invalidated_slot_ids.update(duplicate_slots)
        invalidated_group_ids.update(duplicate_groups)
        if invalidated_slot_ids:
            existing_batch_payload["plans"] = existing_plans

        ready_count = sum(1 for item in existing_plans if item.get("slot_status", "ready") == "ready")
        blocked_count = len(SLOT_CATALOG) - ready_count
        if ready_count == len(SLOT_CATALOG):
            return {
                "status": "existing_batch_preserved",
                "production_date": production_date,
                "ready_slots": ready_count,
                "reason": "All four slots already contain valid ready plans; the generator will not replace them.",
            }

        if run_path.exists():
            try:
                previous_run_record = json.loads(run_path.read_text(encoding="utf-8"))
                if not isinstance(previous_run_record, dict):
                    raise ValueError("run record must be one JSON object")
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "The existing run ledger could not be read safely; refusing to repeat research: " + str(exc)[:500],
                }

            previous_status = str(previous_run_record.get("status") or "")
            if previous_status == "researching":
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "A previous durable run claim is still marked researching; inspect its ledger before retrying.",
                }
            if previous_status not in {"completed_with_blocked_slots", "interrupted"}:
                return {
                    "status": "reconciliation_required",
                    "production_date": production_date,
                    "reason": "The existing run ledger is not a completed or safely interrupted attempt; refusing to replace its batch.",
                }
            if invalidated_slot_ids:
                invalidated_names = ", ".join(sorted(invalidated_slot_ids))
                recovery_reason = (
                    "Revalidate existing ready plans against the current private Qwen3 narration contract; "
                    "preserve compatible ready slots and regenerate invalidated/blocked slots: "
                    + invalidated_names + "."
                )
            else:
                recovery_reason = (
                    "Retry only unfinished slots from an interrupted Global Director attempt; existing compatible ready slots are retained."
                    if previous_status == "interrupted"
                    else "Retry only blocked slots from a completed Global Director attempt; existing compatible ready slots are retained."
                )
        elif ready_count and not invalidated_slot_ids:
            return {
                "status": "existing_batch_preserved",
                "production_date": production_date,
                "ready_slots": ready_count,
                "reason": "The batch contains ready plans but has no matching run ledger; it is preserved rather than partially replaced.",
            }
        elif invalidated_slot_ids:
            recovery_reason = (
                "Duplicate topics were found in earlier production batches; regenerate only those "
                "invalidated slots while preserving compatible ready plans: "
                + ", ".join(sorted(invalidated_slot_ids)) + "."
            )
        else:
            recovery_reason = "The existing batch contains no ready slots and has no run ledger; retrying its blocked slots with fresh research."

        batch = existing_batch_payload
        if invalidated_slot_ids:
            batch["plans"] = existing_plans
    else:
        if run_path.exists():
            return {
                "status": "reconciliation_required",
                "production_date": production_date,
                "reason": "A durable Global Director run claim exists without its daily batch; refusing to repeat research or generation.",
            }
        batch = _empty_batch(production_date)

    now = now or datetime.now(ZoneInfo(TIMEZONE))
    attempt_history = previous_run_record.get("attempt_history", [])
    if not isinstance(attempt_history, list):
        attempt_history = []
    if previous_run_record:
        attempt_history.append({
            "attempt_number": previous_run_record.get("attempt_number", 1),
            "status": previous_run_record.get("status"),
            "started_at": previous_run_record.get("started_at"),
            "completed_at": previous_run_record.get("completed_at"),
            "blocked_slots": previous_run_record.get("blocked_slots", []),
            "batch_sha256": previous_run_record.get("batch_sha256", ""),
        })
    attempt_number = int(previous_run_record.get("attempt_number", 0) or 0) + 1
    run_record: dict[str, Any] = {
        "schema_version": 1,
        "production_date": production_date,
        "status": "researching",
        "attempt_number": attempt_number,
        "started_at": now.isoformat(),
        "generation_mode": "unattended_global_director",
        "text_provider": "freellmapi",
        "master_director_provider": "freellmapi",
        "cost_policy": "anonymous_keyless_providers_only_live_zero_price_catalog",
        "copilot_dependency": False,
        "publishing_enabled": False,
    }
    if attempt_history:
        run_record["attempt_history"] = attempt_history[-10:]
    if recovery_reason:
        run_record["recovery_reason"] = recovery_reason

    _write_json(batch_path, batch)
    _write_json(run_path, run_record)
    _commit_paths(
        root, [batch_path, run_path],
        f"Claim Global Director batch {production_date} attempt {attempt_number}",
        dry_run=dry_run,
    )

    workspace = root / "work" / "global-director" / production_date
    engine.WORK = workspace / "work"
    engine.OUT = workspace / "output"
    engine.IMAGES = workspace / "images"
    engine.WORK.mkdir(parents=True, exist_ok=True)

    all_topics = engine.all_researched_topics()
    # Keep the complete unique index plus repeated topics from the latest dated
    # batches. The unique index is first-seen ordered, so its tail alone is not
    # a reliable measure of what the channel has published or prepared recently.
    recent_topics = list(dict.fromkeys(historical_topics + all_topics))
    if previous_run_record:
        # A discovered or source-verified group is not a used story until its
        # slot reaches ready. Director failures must not permanently consume
        # evergreen topics that can be retried on the next batch attempt.
        ready_group_ids = {
            str(slot.get("source_group_id") or "").strip()
            for slot in previous_run_record.get("slots", [])
            if isinstance(slot, dict)
            and str(slot.get("status") or "").casefold() in {"ready", "published"}
            and str(slot.get("source_group_id") or "").strip()
            and str(slot.get("source_group_id") or "").strip() not in invalidated_group_ids
        }
        for group in previous_run_record.get("story_groups", []):
            if not isinstance(group, dict):
                continue
            group_id = str(group.get("group_id") or "").strip()
            prior_hint = str(group.get("topic_hint") or "").strip()
            if group_id in ready_group_ids and prior_hint:
                recent_topics.append(prior_hint)
    for existing_plan in existing_plans:
        if existing_plan.get("slot_status", "ready") == "ready":
            for field in ("topic", "core_claim", "title"):
                value = str(existing_plan.get(field) or "").strip()
                if value:
                    recent_topics.append(value)
    recent_topics = list(dict.fromkeys(recent_topics))
    run_record["existing_topic_count"] = len(all_topics)
    run_record["excluded_recent_topic_count"] = len(recent_topics)
    raw_research: list[dict[str, Any]] = []
    research_items: list[dict[str, Any]] = []
    story_groups: list[dict[str, Any]] = []
    discovery_error = ""

    try:
        engine.reset_gdelt_rate_limit_state()
        engine.log(f"Global Director research started for {production_date}.")
        raw_research = engine.research()
        from select_public_queue import _same_story_topic

        for item in raw_research:
            if not isinstance(item, dict):
                continue
            headline = str(item.get("title") or item.get("headline") or "").strip()
            if headline and any(_same_story_topic(headline, old) for old in recent_topics):
                continue
            research_items.append(item)

        discovered = engine.discover_source_first_story_groups(
            research_items,
            max_seed_queries=5,
            max_phrases=5,
            as_of=now,
        )
        for group in discovered:
            topic_hint = str(group.get("topic_hint") or "").strip()
            if topic_hint and any(_same_story_topic(topic_hint, old) for old in all_topics):
                continue
            story_groups.append(group)
        if not story_groups:
            discovery_error = (
                "Current-news research found no eligible story groups; the original evergreen AI explainer "
                "fallback will be considered separately for each non-performance slot."
            )
            engine.log(discovery_error)
    except Exception as exc:
        discovery_error = str(exc).strip()[:1000] or exc.__class__.__name__
        engine.log("Current-news discovery failed; trying the evergreen AI explainer path where permitted: " + discovery_error)

    def history_group_record(group: dict[str, Any]) -> dict[str, Any]:
        return {
            "group_id": group.get("group_id"),
            "topic_hint": group.get("topic_hint"),
            "evidence_mode": group.get("evidence_mode", "news"),
            "source_ids": group.get("source_ids", []),
            "publisher_families": group.get("publisher_families", []),
            "sources": [
                {
                    "title": source.get("title"),
                    "url": source.get("url"),
                    "publisher_domain": source.get("publisher_domain"),
                    "published_at": source.get("published_at") or source.get("date"),
                }
                for source in group.get("sources", [])
            ],
        }

    history_groups = [history_group_record(group) for group in story_groups]
    used_group_ids: set[str] = {
        str((item.get("source_group") or {}).get("group_id"))
        for item in existing_plans
        if item.get("slot_status", "ready") == "ready"
        and isinstance(item.get("source_group"), dict)
        and (item.get("source_group") or {}).get("group_id")
    }
    slot_results: list[dict[str, Any]] = []
    checkpoint_commit_errors: list[str] = []

    def persist_slot_progress() -> None:
        """Publish each completed slot immediately so later work cannot hide it."""
        completed_slot_ids = [item["slot_id"] for item in slot_results]
        ready_slot_ids = [item["slot_id"] for item in slot_results if item["status"] == "ready"]
        blocked_slot_ids = [item["slot_id"] for item in slot_results if item["status"] != "ready"]
        run_record.update({
            "status": "researching",
            "progress_updated_at": datetime.now(ZoneInfo("UTC")).isoformat(),
            "research_item_count": len(raw_research),
            "eligible_research_item_count": len(research_items),
            "evergreen_ai_story_count": sum(
                1 for item in slot_results
                if item.get("evidence_mode") == "evergreen_reference"
                and item.get("content_origin") == "ai_original_evergreen_explainer"
            ),
            "curated_deterministic_story_count": sum(
                1 for item in slot_results
                if item.get("content_origin") == "curated_deterministic_evergreen_explainer"
            ),
            "current_news_discovery_note": discovery_error,
            "verified_story_group_count": len(story_groups),
            "selected_story_group_ids": sorted(used_group_ids),
            "completed_slot_ids": completed_slot_ids,
            "ready_slots": ready_slot_ids,
            "blocked_slots": blocked_slot_ids,
            "research_items": [
                {
                    "title": item.get("title") or item.get("headline") or "",
                    "url": item.get("url") or item.get("link") or "",
                    "publisher_domain": item.get("publisher_domain") or item.get("domain") or "",
                    "published_at": item.get("published_at") or item.get("published") or item.get("date") or "",
                }
                for item in research_items if isinstance(item, dict)
            ],
            "story_groups": history_groups,
            "slots": slot_results,
            "rendered": False,
            "published": False,
        })
        _write_json(batch_path, batch)
        run_record["batch_sha256"] = hashlib.sha256(batch_path.read_bytes()).hexdigest()
        if checkpoint_commit_errors:
            run_record["checkpoint_commit_errors"] = list(checkpoint_commit_errors[-4:])
        else:
            run_record.pop("checkpoint_commit_errors", None)
        _write_json(run_path, run_record)
        try:
            _commit_paths(
                root,
                [batch_path, run_path],
                f"Checkpoint Global Director batch {production_date} after {slot_results[-1]['slot_id']}",
                dry_run=dry_run,
            )
        except Exception as exc:
            error = str(exc).strip() or exc.__class__.__name__
            checkpoint_commit_errors.append(error[:700])
            run_record["checkpoint_commit_errors"] = list(checkpoint_commit_errors[-4:])
            _write_json(run_path, run_record)
            engine.log(
                "Slot checkpoint was written locally but could not yet be pushed; "
                "remaining slots will continue: " + error[:220]
            )


    for slot_id in SLOT_CATALOG:
        existing_plan = next(
            (item for item in batch.get("plans", []) if item.get("slot_id") == slot_id),
            None,
        )
        if existing_plan and existing_plan.get("slot_status", "ready") == "ready":
            slot_results.append({
                "slot_id": slot_id,
                "status": "ready",
                "title": str(existing_plan.get("title") or ""),
                "source_group_id": str((existing_plan.get("source_group") or {}).get("group_id") or ""),
                "source_count": len(existing_plan.get("sources", [])),
                "preserved_existing_plan": True,
            })
            persist_slot_progress()
            continue

        slot_workspace = workspace / slot_id
        engine.WORK = slot_workspace / "work"
        engine.OUT = slot_workspace / "output"
        engine.IMAGES = slot_workspace / "images"
        engine.WORK.mkdir(parents=True, exist_ok=True)
        available_groups = [
            group for group in story_groups
            if str(group.get("group_id") or "") not in used_group_ids
            and story_group_matches_slot(slot_id, group)
        ]
        evidence_mode = "news"
        slot_research_items = research_items
        allowed_story_types = SLOT_STORY_TYPES[slot_id]
        news_plan_error = ""

        def build_evergreen_fallback_plan() -> dict[str, Any]:
            nonlocal slot_research_items, evidence_mode, allowed_story_types, available_groups

            # Try repository-prepared source-backed topics before spending a
            # model request inventing a topic with no references attached.
            seed_candidates: list[dict[str, Any]] = engine.curated_evergreen_story_seeds(
                slot_id,
                recent_topics=recent_topics,
            )
            if not seed_candidates:
                try:
                    generated_seed = engine.generate_evergreen_story_seed(
                        slot_id,
                        allowed_story_types,
                        recent_topics=recent_topics,
                    )
                    seed_candidates.append(generated_seed)
                except Exception as seed_error:
                    engine.log(
                        f"AI evergreen seed unavailable for {slot_id}; no curated topic remained: "
                        + str(seed_error)[:220]
                    )

            # These are topic leads only: every article page and every factual
            # narration sentence still has to pass the local evidence checks.
            if not seed_candidates:
                raise GlobalDirectorBatchError(
                    f"No distinct curated evergreen reference topic remains for {slot_id}."
                )

            candidate_failures: list[str] = []
            for seed in seed_candidates:
                try:
                    reference_leads = build_curated_reference_leads(seed)
                    if reference_leads:
                        expanded_references = engine.enrich_source_evidence(reference_leads)
                    else:
                        expanded_references = engine.research_story_sources(
                            seed,
                            [],
                            max_phrases=4,
                        )

                    if isinstance(seed.get("deterministic_fallback"), dict):
                        # These educational concepts already have reviewed
                        # narration and exact source quotations. Select their
                        # single allowlisted publisher article directly rather
                        # than asking an AI relevance grouper to rediscover it.
                        plan, evergreen_group = build_curated_deterministic_plan_from_references(
                            slot_id,
                            production_date,
                            seed,
                            expanded_references,
                        )
                        engine.log(
                            f"Built curated {slot_id} explainer from its exact approved publisher page; "
                            "normal article re-fetch, exact-quote, narration, date, story-coherence "
                            "and creative gates passed."
                        )
                    else:
                        try:
                            evergreen_group = engine.build_evergreen_reference_story_group(
                                seed["topic"],
                                expanded_references,
                                as_of=now,
                            )
                        except Exception as first_group_error:
                            # A failed direct-page verification gets one bounded search
                            # expansion. Already verified pages are retained and deduped.
                            expanded = engine.research_story_sources(
                                seed,
                                expanded_references,
                                max_phrases=2,
                            )
                            seen_urls = {
                                str(item.get("url") or "").strip()
                                for item in expanded_references
                                if isinstance(item, dict)
                            }
                            expanded_references.extend(
                                item for item in expanded
                                if isinstance(item, dict)
                                and str(item.get("url") or "").strip()
                                and str(item.get("url") or "").strip() not in seen_urls
                            )
                            evergreen_group = engine.build_evergreen_reference_story_group(
                                seed["topic"],
                                expanded_references,
                                as_of=now,
                            )
                        plan = _build_ready_plan(
                            slot_id,
                            production_date,
                            expanded_references,
                            [evergreen_group],
                            recent_topics,
                            now,
                            evidence_mode="evergreen_reference",
                            allowed_story_types_override=(str(seed["story_type"]),),
                        )

                    available_groups = [evergreen_group]
                    story_groups.append(evergreen_group)
                    history_groups.append(history_group_record(evergreen_group))
                    slot_research_items = expanded_references
                    evidence_mode = "evergreen_reference"
                    allowed_story_types = (str(seed["story_type"]),)
                    research_items.extend(
                        item for item in expanded_references
                        if isinstance(item, dict)
                        and not any(
                            str(existing.get("url") or "") == str(item.get("url") or "")
                            for existing in research_items
                        )
                    )
                    origin_label = (
                        "curated deterministic evergreen explainer"
                        if plan.get("content_origin") == "curated_deterministic_evergreen_explainer"
                        else "source-verified AI-original evergreen explainer"
                    )
                    engine.log(
                        f"Using {origin_label} for {slot_id}: "
                        f"{seed['topic']} ({len(evergreen_group.get('sources', []))} verified reference page(s))"
                    )
                    return plan
                except Exception as candidate_error:
                    message = str(candidate_error).strip() or candidate_error.__class__.__name__
                    candidate_failures.append(message[:420])
                    engine.log(
                        f"Evergreen reference candidate rejected for {slot_id}: {message[:220]}"
                    )

            raise GlobalDirectorBatchError(
                "No evergreen reference candidate passed for " + slot_id + ": "
                + " | ".join(candidate_failures[-3:])
            )

        performance_plan_metadata = None
        try:
            if slot_id == "real-performance":
                performance_mode = str(
                    os.environ.get("VIOLIN_PERFORMANCE_MODE", "midi_arrangement")
                ).strip().casefold().replace("-", "_")
                if performance_mode == "creator_recorded_performance":
                    recording = _performance_recording_path()
                    if not recording.is_file():
                        raise GlobalDirectorBatchError(
                            "Creator-recorded Real Performance was selected, but no private PCM violin WAV "
                            "is present at VIOLIN_RECORDING_PATH. The recording must remain outside the public repository."
                        )
                    recording_info = engine._validate_creator_violin_recording(recording)
                    performance_plan_metadata = {
                        "performance_mode": "creator_recorded_performance",
                        "performance_input": {
                            "mode": "creator_recorded_performance",
                            "audio_source": "creator_recorded_violin",
                            "duration_seconds": recording_info.get("duration_seconds"),
                        },
                    }
                elif performance_mode == "midi_arrangement":
                    from performance_input import load_midi_performance_sidecar

                    sidecar = load_midi_performance_sidecar(
                        os.environ.get("VIOLIN_PERFORMANCE_MIDI_SIDECAR") or None
                    )
                    performance_plan_metadata = {
                        "performance_mode": "midi_arrangement",
                        "performance_input": {
                            "mode": "midi_arrangement",
                            "sidecar_path": sidecar["sidecar_path"],
                            "source": sidecar["source"],
                            "bpm": sidecar["bpm"],
                            "duration_seconds": sidecar["duration_seconds"],
                            "note_count": len(sidecar["note_events"]),
                            "audio_rendering": sidecar["audio_rendering"],
                            "performance_claim": sidecar["performance_claim"],
                            "midi_metadata": sidecar["midi_metadata"],
                        },
                    }
                    engine.log(
                        "Real Performance is using the validated built-in MIDI event map; "
                        "the sampled audio and animation will share the same 24-note timeline."
                    )
                else:
                    raise GlobalDirectorBatchError(
                        "VIOLIN_PERFORMANCE_MODE must be midi_arrangement or creator_recorded_performance."
                    )

            if not available_groups:
                plan = build_evergreen_fallback_plan()
            else:
                try:
                    plan = _build_ready_plan(
                        slot_id,
                        production_date,
                        slot_research_items,
                        available_groups,
                        recent_topics,
                        now,
                    )
                except Exception as current_news_exc:
                    news_plan_error = (
                        str(current_news_exc).strip()
                        or current_news_exc.__class__.__name__
                    )
                    engine.log(
                        f"Current-news plan was not accepted for {slot_id}; "
                        "trying an AI-original evergreen explainer: " + news_plan_error[:220]
                    )
                    plan = build_evergreen_fallback_plan()
            group_id = str((plan.get("source_group") or {}).get("group_id") or "")
            if not group_id or group_id not in {str(item.get("group_id") or "") for item in available_groups}:
                raise GlobalDirectorBatchError("Story planner did not bind the story to a remaining verified source group.")
            used_group_ids.add(group_id)
            topic = str(plan.get("topic") or plan.get("core_claim") or "").strip()
            title = str(plan.get("title") or "").strip()
            if not topic or not title:
                raise GlobalDirectorBatchError("Story planner returned an empty topic or title.")
            if any(
                _same_story_topic(topic, previous)
                for previous in recent_topics
            ):
                raise GlobalDirectorBatchError("Story topic duplicates a prior batch or another slot.")
            if performance_plan_metadata is not None:
                plan.update(performance_plan_metadata)
            director = _director_for_plan(
                plan,
                production_date=production_date,
                slot_id=slot_id,
            )
            plan["director_origin"] = "unattended_global_director"
            plan["master_director_plan"] = director
            plan["slot_status"] = "ready"
            plan.pop("blocked_reason", None)
            batch["plans"] = [
                plan if item["slot_id"] == slot_id else item
                for item in batch["plans"]
            ]
            recent_topics.extend([topic, title])
            slot_results.append({
                "slot_id": slot_id,
                "status": "ready",
                "title": title,
                "source_group_id": group_id,
                "source_count": len(plan.get("sources", [])),
                "evidence_mode": evidence_mode,
                "content_origin": plan.get("content_origin", "source_verified_current_story"),
                "director_shot_count": len(director.get("storyboard", {}).get("shots") or []),
                "director_provider": (director.get("_director_provider") or {}).get("provider"),
                "director_model": (director.get("_director_provider") or {}).get("model"),
                "director_route": (director.get("_director_provider") or {}).get("routed_via"),
                "director_fallback": (director.get("_director_provider") or {}).get("provider") == "deterministic_procedural_fallback",
                "performance_mode": str(plan.get("performance_mode") or ""),
                "performance_note_count": int((plan.get("performance_input") or {}).get("note_count") or 0),
            })
        except Exception as exc:
            reason = str(exc).strip() or exc.__class__.__name__
            if news_plan_error:
                reason = (
                    "Current-news planning failed: " + news_plan_error[:420]
                    + ". Evergreen fallback failed: " + reason[:540]
                )
            batch["plans"] = [
                _blocked_plan(production_date, slot_id, reason)
                if item["slot_id"] == slot_id else item
                for item in batch["plans"]
            ]
            slot_results.append({
                "slot_id": slot_id,
                "status": "blocked",
                "reason": reason[:1000],
            })

        persist_slot_progress()

    # Validate the complete date/slot contract before it is made visible to cron.
    _write_json(batch_path, batch)
    try:
        load_daily_batch(batch_path, expected_date=production_date)
    except SlotContractError as exc:
        raise GlobalDirectorBatchError("Generated four-slot batch failed the shared contract: " + str(exc)) from exc

    ready_count = sum(1 for item in batch["plans"] if item.get("slot_status") == "ready")
    run_record.update({
        "status": "completed" if ready_count == 4 else "completed_with_blocked_slots",
        "completed_at": datetime.now(ZoneInfo("UTC")).isoformat(),
        "research_item_count": len(raw_research),
        "eligible_research_item_count": len(research_items),
        "evergreen_ai_story_count": sum(
            1 for item in slot_results
            if item.get("evidence_mode") == "evergreen_reference"
            and item.get("content_origin") == "ai_original_evergreen_explainer"
        ),
        "curated_deterministic_story_count": sum(
            1 for item in slot_results
            if item.get("content_origin") == "curated_deterministic_evergreen_explainer"
        ),
        "current_news_discovery_note": discovery_error,
        "verified_story_group_count": len(story_groups),
        "selected_story_group_ids": sorted(used_group_ids),
        "research_items": [
            {
                "title": item.get("title") or item.get("headline") or "",
                "url": item.get("url") or item.get("link") or "",
                "publisher_domain": item.get("publisher_domain") or item.get("domain") or "",
                "published_at": item.get("published_at") or item.get("published") or item.get("date") or "",
            }
            for item in research_items if isinstance(item, dict)
        ],
        "story_groups": history_groups,
        "slots": slot_results,
        "completed_slot_ids": [item["slot_id"] for item in slot_results],
        "ready_slots": [item["slot_id"] for item in slot_results if item["status"] == "ready"],
        "blocked_slots": [item["slot_id"] for item in slot_results if item["status"] != "ready"],
        "checkpoint_commit_errors": checkpoint_commit_errors[-4:],
        "batch_sha256": hashlib.sha256(batch_path.read_bytes()).hexdigest(),
        "rendered": False,
        "published": False,
    })
    _write_json(run_path, run_record)
    _commit_paths(
        root, [batch_path, run_path],
        f"Complete Global Director batch {production_date}",
        dry_run=dry_run,
    )
    return {
        "status": run_record["status"],
        "production_date": production_date,
        "ready_slots": ready_count,
        "blocked_slots": run_record["blocked_slots"],
        "batch_path": str(batch_path.relative_to(root)),
        "run_record_path": str(run_path.relative_to(root)),
        "publishing_enabled": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--production-date", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--mark-interrupted", action="store_true",
                        help="Mark an unfinished run as resumable after the generation step ends.")
    args = parser.parse_args(argv)
    production_date = args.production_date.strip() or datetime.now(ZoneInfo(TIMEZONE)).date().isoformat()
    try:
        if args.mark_interrupted:
            result = mark_interrupted_batch(
                args.root,
                production_date=production_date,
                dry_run=args.dry_run,
            )
        else:
            result = build_global_director_batch(
                args.root,
                production_date=production_date,
                dry_run=args.dry_run,
            )
    except Exception as exc:
        print("GLOBAL_DIRECTOR_BATCH_ERROR=" + str(exc)[:1400], file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
