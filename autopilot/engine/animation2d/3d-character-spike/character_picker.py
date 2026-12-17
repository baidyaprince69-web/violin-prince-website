"""Deterministic role/tag selection for the isolated 3D Character Library."""
from __future__ import annotations

import re
from typing import Any

ROLE_ALIASES = {
    "teacher": "educator", "professor": "educator", "lecturer": "educator",
    "violinist": "musician", "performer": "musician", "researcher": "scientist",
}
SUPPORTED_ROLES = frozenset({"scientist", "educator", "musician", "generic_supporting"})
PURPOSES = frozenset({"production", "review"})


class CharacterPickerError(ValueError):
    """Raised when a character-selection request is malformed."""


def _slug(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")


def _normalise_tags(values: object, field: str) -> set[str]:
    if values is None:
        return set()
    if isinstance(values, (str, bytes)) or not isinstance(values, (list, tuple, set)):
        raise CharacterPickerError(f"{field} must be an array of strings.")
    result: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise CharacterPickerError(f"{field} must contain only non-empty strings.")
        result.add(_slug(value))
    return result


def select_character(
    manifest: dict[str, Any], *, role: str, purpose: str = "production",
    required_tags: list[str] | tuple[str, ...] | set[str] | None = None,
) -> dict[str, Any]:
    """Select one role-matched character, failing closed when none is eligible.

    Review mode can see only explicitly inventoried preview candidates.
    Production mode can see only reviewed entries with approved visual-review
    evidence, approved hand-anatomy evidence and an explicit production flag.
    Fixtures and the presenter are
    never selected by this supporting-character picker.
    """
    if not isinstance(manifest, dict):
        raise CharacterPickerError("Character Library manifest must be an object.")
    requested_role = _slug(role)
    if not requested_role:
        raise CharacterPickerError("A character role is required.")
    resolved_role = ROLE_ALIASES.get(requested_role, requested_role)
    if resolved_role not in SUPPORTED_ROLES:
        raise CharacterPickerError(f"Unsupported character role: {role!r}.")
    if purpose not in PURPOSES:
        raise CharacterPickerError("purpose must be 'review' or 'production'.")

    wanted_tags = _normalise_tags(required_tags, "required_tags")
    characters = manifest.get("characters")
    if not isinstance(characters, list):
        raise CharacterPickerError("Character Library manifest has no characters array.")
    review_ids = manifest.get("review_candidate_ids")
    if not isinstance(review_ids, list):
        raise CharacterPickerError("Character Library manifest has no review_candidate_ids array.")
    review_inventory = set(review_ids)
    eligible: list[dict[str, Any]] = []

    for character in characters:
        if not isinstance(character, dict) or character.get("role") == "fixture":
            continue
        if character.get("role") not in {resolved_role, "generic_supporting"}:
            continue
        if purpose == "review":
            if (character.get("id") not in review_inventory
                or character.get("status") != "candidate"
                or character.get("previewable") is not True
                or character.get("production_selectable") is not False):
                continue
        else:
            review = character.get("visual_review")
            hand_review = character.get("hand_review")
            if (character.get("status") != "reviewed"
                or character.get("production_selectable") is not True
                or not isinstance(review, dict)
                or review.get("approved") is not True
                or not isinstance(review.get("reference"), str)
                or not review.get("reference", "").strip()
                or not isinstance(hand_review, dict)
                or hand_review.get("status") != "approved"
                or not isinstance(hand_review.get("reference"), str)
                or not hand_review.get("reference", "").strip()):
                continue

        tags = _normalise_tags(character.get("tags", []), f"tags for {character.get('id', 'unknown')}")
        if not wanted_tags.issubset(tags):
            continue
        score = (100 if character.get("role") == resolved_role else 50) + len(wanted_tags & tags) * 10
        eligible.append({"character": character, "score": score, "tags": tags})

    if not eligible:
        return {
            "character": None,
            "reason": "no_review_candidate_matches" if purpose == "review" else "no_production_approved_character",
            "purpose": purpose, "requested_role": role, "resolved_role": resolved_role,
            "required_tags": sorted(wanted_tags),
        }
    eligible.sort(key=lambda item: (-item["score"], str(item["character"].get("id", ""))))
    winner = eligible[0]
    return {
        "character": winner["character"], "reason": None, "purpose": purpose,
        "requested_role": role, "resolved_role": resolved_role,
        "required_tags": sorted(wanted_tags), "matched_tags": sorted(wanted_tags & winner["tags"]),
        "score": winner["score"], "eligible_count": len(eligible),
    }
