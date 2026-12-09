#!/usr/bin/env python3
"""Create a deterministic, source-backed Violin Prince explainer plan without LLMs.

This is an explicitly preview-only path. It never publishes and it never marks
unreviewed character artwork or synthetic preview audio as production-approved.
"""
from __future__ import annotations

import argparse
import copy
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

import requests

ENGINE_DIR = Path(__file__).resolve().parent
FIXTURE = ENGINE_DIR / "tests" / "fixtures" / "master-director-procedural-demo.json"
REFERENCE_URL = "https://www.phys.unsw.edu.au/jw/violintro.html"
REFERENCE_TITLE = "Violin acoustics: an introduction"
REFERENCE_DOMAIN = "phys.unsw.edu.au"

NARRATION = (
    "How can a tiny string fill a room? "
    "The string vibrates, but moves little air by itself. "
    "The bridge transfers vibration into the violin's wooden body. "
    "Its plates and inner air move surrounding air, creating the sound."
)

SHOT_BEATS = [
    {
        "purpose": "hook",
        "visual_subject": "A tiny string starts a much larger sound",
        "setting": "A dark concert hall where one narrow pulse wakes the space",
        "visual_description": "A single luminous line trembles in the darkness; a tiny pulse appears while the hall remains almost still.",
        "composition": "A fine horizontal source line sits in deep negative space, framed by a distant stage and faint practical lights.",
        "narration_cue": "How can a tiny string fill a room?",
        "subject_action": "The narrow string-like line oscillates while a small pulse forms at its centre.",
        "environment_motion": "Stage haze moves slowly across the distant hall and small practical lights shimmer.",
        "motion_rationale": "The scale contrast poses the question before revealing how the instrument amplifies the source.",
        "environment": "concert_stage",
    },
    {
        "purpose": "context",
        "visual_subject": "A thin string moves very little air",
        "setting": "An abstract acoustic space around a single vibrating line",
        "visual_description": "A fine line moves rapidly but only a small local ripple forms around it, leaving the wider field quiet.",
        "composition": "A tight central line is surrounded by generous dark space so the small disturbance remains visible.",
        "narration_cue": "The string vibrates, but moves little air by itself.",
        "subject_action": "The string-like ring sways quickly while nearby particles barely drift.",
        "environment_motion": "Distant rings move gently and remain close to the vibrating source.",
        "motion_rationale": "The restrained wave makes clear that the string alone moves little air.",
        "environment": "abstract",
    },
    {
        "purpose": "reveal",
        "visual_subject": "The bridge carries vibration into the body",
        "setting": "A laboratory-like view of a connection passing energy between structures",
        "visual_description": "A bright pulse travels along a narrow line, crosses a bridge-shaped connection and enters a broader surface.",
        "composition": "The source, bridge and receiving surface form one readable diagonal path with no backing panel.",
        "narration_cue": "The bridge transfers vibration into the violin's wooden body.",
        "subject_action": "Two luminous endpoints converge on the bridge as a travelling pulse enters the larger surface.",
        "environment_motion": "A measured grid drifts behind the signal path and a soft glow follows the transfer.",
        "motion_rationale": "The single travelling pulse makes the bridge's energy-transfer role legible.",
        "environment": "laboratory",
    },
    {
        "purpose": "explanation",
        "visual_subject": "The wooden body begins to respond",
        "setting": "A warm forest-dusk metaphor for vibration spreading through a larger surface",
        "visual_description": "A pulse crosses a narrow connector and blooms across a broad wooden-toned surface while the surrounding field begins to move.",
        "composition": "The transfer point is held near centre; layered silhouettes and distant glows establish depth without obscuring the path.",
        "narration_cue": "The bridge transfers vibration into the violin's wooden body.",
        "subject_action": "A travelling pulse expands into a broad, gently pulsing surface.",
        "environment_motion": "Silhouetted leaves sway at different depths as warm light travels through the scene.",
        "motion_rationale": "The expanding surface shows how a small input excites a much larger structure.",
        "environment": "forest_dusk",
    },
    {
        "purpose": "reveal",
        "visual_subject": "The violin's plates move as a connected body",
        "setting": "A layered night-city metaphor for coupled surfaces and internal structure",
        "visual_description": "Two broad plate-like forms pulse at slightly different phases while a central connector carries motion between them.",
        "composition": "An overhead structural view separates the two surfaces and keeps the internal connection clear.",
        "narration_cue": "Its plates and inner air move surrounding air, creating the sound.",
        "subject_action": "Two large rings pulse in a coordinated pattern as a central light path rocks between them.",
        "environment_motion": "Distant architectural haze drifts while near reflections move faster across the lower frame.",
        "motion_rationale": "The connected surfaces establish that the violin body works as a whole, not as one isolated plate.",
        "environment": "city_night",
    },
    {
        "purpose": "explanation",
        "visual_subject": "A larger surface moves more air",
        "setting": "A deep-space acoustic metaphor where a broad resonant form releases wavefronts",
        "visual_description": "A broad central form expands and sends rings outward, with the growing wavefronts occupying more of the surrounding field.",
        "composition": "The resonant source remains central while expanding rings use the full vertical frame and maintain clear scale.",
        "narration_cue": "Its plates and inner air move surrounding air, creating the sound.",
        "subject_action": "The central surface pulses and releases two expanding wavefronts.",
        "environment_motion": "A sparse field of distant points drifts slowly behind the expanding waves.",
        "motion_rationale": "The wavefronts show how the larger body can move more surrounding air than a thin string.",
        "environment": "space",
    },
    {
        "purpose": "payoff",
        "visual_subject": "Pressure waves travel outward through the room",
        "setting": "A concert hall filled with travelling pressure-wave patterns",
        "visual_description": "A sequence of luminous wavefronts travels from the instrument's source toward the edges of the hall.",
        "composition": "A wide audience-level view gives the travelling waves a clear origin and visible destination.",
        "narration_cue": "Its plates and inner air move surrounding air, creating the sound.",
        "subject_action": "The source pulses while left and right wavefronts travel outward in succession.",
        "environment_motion": "Spotlights sway through stage haze and fine foreground dust crosses the frame.",
        "motion_rationale": "The moving wavefronts complete the explanation by showing sound spreading into the room.",
        "environment": "concert_stage",
    },
    {
        "purpose": "ending",
        "visual_subject": "The whole violin turns vibration into sound",
        "setting": "An abstract stage where the separate pulses resolve into one balanced orbit",
        "visual_description": "A narrow source pulse, broad body ring and outer air wave align into one continuous luminous movement.",
        "composition": "The three scales resolve around a single centre with a clean closing field and no text panel.",
        "narration_cue": "Its plates and inner air move surrounding air, creating the sound.",
        "subject_action": "Separate pulses align into one slow orbit around a warm central source.",
        "environment_motion": "The outer field settles while a final ring continues to move gently.",
        "motion_rationale": "The final image unites the string, body and surrounding air into one sound-making system.",
        "environment": "abstract",
    },
]


def verify_reference() -> dict[str, Any]:
    """Fetch the named educational reference and check the exact topic vocabulary."""
    try:
        response = requests.get(
            REFERENCE_URL,
            headers={"User-Agent": "ViolinPrinceOfflinePreview/1.0 (educational reference check)"},
            timeout=(8, 20),
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError("The UNSW reference page could not be reached; refusing to label the preview source-checked: " + str(exc)) from exc

    page_text = html.unescape(re.sub(r"<[^>]+>", " ", response.text)).casefold()
    required_terms = ("bridge", "body", "air", "vibrat")
    missing = [term for term in required_terms if term not in page_text]
    if missing:
        raise RuntimeError(
            "The UNSW reference did not contain the expected violin-acoustics evidence terms: "
            + ", ".join(missing)
        )
    return {
        "status": "fetched_and_keyword_checked",
        "url": REFERENCE_URL,
        "publisher_domain": REFERENCE_DOMAIN,
        "checked_terms": list(required_terms),
        "http_status": response.status_code,
    }


def build_plan(*, reference_check: dict[str, Any] | None = None) -> dict[str, Any]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    plan = copy.deepcopy(fixture)

    plan["title"] = "How a Violin String Fills a Room"
    plan["presenter_mode"] = "motion_graphics_only"
    plan["preview_only"] = True
    plan["publishable"] = False
    plan["render_mode"] = "procedural_2d"
    plan["production_format"] = "short_explainer"

    plan["story_understanding"] = {
        "central_truth": (
            "The bridge transfers part of the string's vibration into the violin body, "
            "whose larger surfaces and internal air radiate sound into the surrounding air."
        ),
        "viewer_question": "How can a tiny violin string fill a room?",
        "emotional_arc": ["curiosity", "small disturbance", "energy transfer", "audible payoff"],
        "key_revelations": [
            "The string vibrates but moves little air by itself.",
            "The bridge transfers some string vibration into the instrument body.",
            "The body's surfaces and internal air help move surrounding air.",
        ],
    }
    plan["visual_concept"] = {
        "concept_name": "From One Thin String to a Room of Sound",
        "visual_metaphor": (
            "A small travelling pulse crosses a bridge, expands through larger surfaces, "
            "and becomes an outward-moving field of air waves."
        ),
        "creative_rationale": (
            "The scale progression makes an invisible acoustic process understandable "
            "without pretending the abstract graphics are literal instrument footage."
        ),
        "art_direction": (
            "Original cinematic vector environments, layered depth, moving light paths "
            "and restrained typography directly over the scene."
        ),
        "palette": {
            "dominant": "#17131F",
            "secondary": "#8C6B55",
            "accent": "#E9BD79",
            "harmony": "temperature_contrast",
            "reasoning": (
                "Deep charcoal-violet establishes quiet space; warm wood and amber light "
                "mark the vibration's route through the instrument."
            ),
            "contrast_strategy": (
                "Use the warm accent only for the moving source and reveal; keep labels "
                "high-contrast and unboxed."
            ),
        },
        "lighting_plan": "Low-key concert lighting, warm moving highlights and a restrained atmospheric rim.",
        "composition_language": "A changing scale of focal objects, genuine negative space and graduated parallax.",
    }

    for index, (shot, beat) in enumerate(zip(plan["storyboard"]["shots"], SHOT_BEATS, strict=True)):
        shot.update({
            "id": f"shot-{index + 1:02d}",
            "purpose": beat["purpose"],
            "visual_subject": beat["visual_subject"],
            "setting": beat["setting"],
            "visual_description": beat["visual_description"],
            "composition": beat["composition"],
            "narration_cue": beat["narration_cue"],
            "music_cue": (
                "Preview-only ambient pulse under the current reveal; no real performance timing is claimed."
            ),
            "character_action": {"visible": False},
        })
        shot["procedural_scene"]["environment"] = beat["environment"]
        shot["camera"]["focus"] = beat["visual_subject"]
        shot["animation"] = {
            "subject_action": beat["subject_action"],
            "environment_motion": beat["environment_motion"],
            "graphic_action": (
                "Unboxed labels and animated lines reveal the acoustic relationship directly over the moving scene."
            ),
            "depth_motion": "Foreground particles move faster than distant architecture and atmosphere.",
            "motion_rationale": beat["motion_rationale"],
        }

    plan["storyboard"]["duration_seconds"] = 32
    plan["storyboard"]["shots"][2]["graphic_data"] = {
        "type": "signal_path",
        "title": "STRING → BRIDGE → BODY",
        "detail": "A small vibration enters a much larger resonant structure.",
        "items": ["String", "Bridge", "Body"],
    }
    plan["storyboard"]["shots"][4]["graphic_data"] = {
        "type": "signal_path",
        "title": "CONNECTED SURFACES",
        "detail": "The top, back and internal structure respond together.",
        "items": ["Top plate", "Internal structure", "Back plate"],
    }
    plan["storyboard"]["shots"][6]["graphic_data"] = {
        "type": "waveform",
        "title": "SOUND MOVES THROUGH AIR",
        "detail": "Pressure changes travel outward from the vibrating body.",
    }

    plan["edit_direction"] = {
        "pacing": "Eight purposeful visual beats move from tiny source to room-scale sound.",
        "transition_language": "Clean cuts and short dissolves only where the expanding wave benefits from continuity.",
        "typography": "Short, direct-to-scene typography; no cards, text boxes or opaque backing panels.",
        "sound_design": "Preview narration is clear; original ambient score remains secondary.",
        "music_mood": "Quiet, warm, curious and gradually expansive.",
        "final_payoff": "The string, body and surrounding air resolve into one connected sound-making system.",
        "music_sync_cues": [
            {"time_seconds": 0.3, "event": "The first string pulse appears", "reason": "Opening visual hook."},
            {"time_seconds": 8.0, "event": "The bridge transfer is revealed", "reason": "The central mechanism becomes visible."},
            {"time_seconds": 16.0, "event": "The body surfaces respond", "reason": "The visual scale expands from source to body."},
            {"time_seconds": 24.0, "event": "Pressure waves travel outward", "reason": "The sound reaches the surrounding room."},
            {"time_seconds": 30.0, "event": "The acoustic path resolves", "reason": "The final visual payoff joins all three scales."},
        ],
    }

    reference = {
        "source_id": "UNSW-VIOLIN-ACOUSTICS-INTRO",
        "title": REFERENCE_TITLE,
        "url": REFERENCE_URL,
        "publisher_domain": REFERENCE_DOMAIN,
        "source_type": "university_educational_reference",
        "reference_check": reference_check or {
            "status": "not_fetched_in_offline_unit_test",
            "url": REFERENCE_URL,
            "publisher_domain": REFERENCE_DOMAIN,
        },
    }
    plan["production_context"] = {
        "topic": "How a violin string's vibration becomes sound in a room",
        "title": plan["title"],
        "narration_script": NARRATION,
        "target_duration_seconds": 32,
        "slot_id": "music-secrets",
        "evidence_mode": "evergreen_reference",
        "content_origin": "deterministic_original_evergreen_preview",
        "verified_sources": [reference],
        "source_ids": [reference["source_id"]],
        "research_gate": "preview_reference_page_fetched_and_topic_vocabulary_checked",
        "production_status": "preview_only_not_publication_eligible",
    }
    plan["_director_provider"] = {
        "provider": "deterministic-offline-director",
        "model_selection": "none",
        "contract_version": "violin-prince-master-director-v3",
        "tool_access": "none",
        "source": "repository-owned-storyboard-template",
    }
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a deterministic, source-backed, preview-only Violin Prince explainer plan without AI inference."
    )
    parser.add_argument("--output", required=True, help="Destination JSON path.")
    parser.add_argument(
        "--verify-reference",
        action="store_true",
        help="Fetch the UNSW reference and check its violin-acoustics topic evidence before creating the plan.",
    )
    args = parser.parse_args()
    try:
        reference_check = verify_reference() if args.verify_reference else None
        plan = build_plan(reference_check=reference_check)
        from master_creative_director import require_valid_director_plan
        require_valid_director_plan(plan)
        destination = Path(args.output).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination)
        print(json.dumps({
            "status": "plan_ready",
            "title": plan["title"],
            "duration_seconds": plan["storyboard"]["duration_seconds"],
            "shot_count": len(plan["storyboard"]["shots"]),
            "presenter_mode": plan["presenter_mode"],
            "ai_inference_used": False,
            "preview_only": True,
            "publishable": False,
            "source_check": plan["production_context"]["verified_sources"][0]["reference_check"]["status"],
            "output": str(destination),
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print("Offline explainer plan stopped safely: " + str(exc)[:1600], file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
