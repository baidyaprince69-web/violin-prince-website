"""Deterministic, fail-closed visual asset selection for Violin Prince Autopilot.

The picker selects only assets and behaviours declared in the local catalogue.
It does not invent files, import network assets, or silently replace a missing
semantic asset with decorative geometry.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = ENGINE_DIR / "visual_assets" / "catalog.v1.json"
MAX_STAGECRAFT_OBJECTS = 4
ASSET_TYPES = frozenset({"character", "object", "visual_plate"})
BEHAVIOR_TYPES = frozenset({"object_motion", "character_gesture"})
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "how", "in", "into", "is", "it", "of", "on", "or", "that", "the",
    "their", "this", "to", "what", "when", "why", "with", "your",
}


class VisualAssetCatalogError(ValueError):
    """Raised when the visual asset catalogue is incomplete or inconsistent."""


def _slug(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")


def _behavior_id(value: object, behavior_by_id: dict[str, dict[str, Any]]) -> str:
    raw = str(value or "").strip().casefold()
    if raw in behavior_by_id:
        return raw
    wanted = _slug(raw.split(".", 1)[-1])
    matches = [
        behavior_id for behavior_id, behavior in behavior_by_id.items()
        if _slug(behavior.get("value")) == wanted
        or _slug(behavior_id.split(".", 1)[-1]) == wanted
    ]
    return matches[0] if len(matches) == 1 else ""


def _as_string_list(value: object, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise VisualAssetCatalogError(f"{field} must be an array of strings.")
    result = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise VisualAssetCatalogError(f"{field} must contain only non-empty strings.")
        normalised = _slug(item)
        if normalised and normalised not in result:
            result.append(normalised)
    return result


def _text_tokens(value: object) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").casefold())
        if len(token) > 2 and token not in _STOP_WORDS
    }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise VisualAssetCatalogError(f"Visual asset catalogue is missing: {path}") from exc
    except json.JSONDecodeError as exc:
        raise VisualAssetCatalogError(f"Visual asset catalogue is invalid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise VisualAssetCatalogError("Visual asset catalogue root must be an object.")
    return value


def validate_catalog(catalog: dict[str, Any]) -> None:
    """Validate IDs, source declarations, licences and cross-references."""
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise VisualAssetCatalogError("Unsupported visual asset catalogue schema.")
    if not str(catalog.get("catalog_version") or "").strip():
        raise VisualAssetCatalogError("catalog_version is required.")

    assets = catalog.get("assets")
    behaviors = catalog.get("behaviors")
    if not isinstance(assets, list) or not assets:
        raise VisualAssetCatalogError("The catalogue must contain an assets array.")
    if not isinstance(behaviors, list) or not behaviors:
        raise VisualAssetCatalogError("The catalogue must contain a behaviors array.")

    libraries = catalog.get("libraries")
    if not isinstance(libraries, list) or not libraries:
        raise VisualAssetCatalogError("The catalogue must declare at least one purpose-based library.")
    library_by_id: dict[str, dict[str, Any]] = {}
    for library in libraries:
        if not isinstance(library, dict):
            raise VisualAssetCatalogError("Each library must be an object.")
        library_id = str(library.get("id") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}", library_id):
            raise VisualAssetCatalogError(f"Invalid visual library ID: {library_id!r}")
        if library_id in library_by_id:
            raise VisualAssetCatalogError(f"Duplicate visual library ID: {library_id}")
        if not str(library.get("name") or "").strip():
            raise VisualAssetCatalogError(f"Visual library {library_id} has no name.")
        asset_ids = library.get("asset_ids")
        if not isinstance(asset_ids, list) or any(not isinstance(value, str) or not value.strip() for value in asset_ids):
            raise VisualAssetCatalogError(f"Visual library {library_id} must declare asset_ids.")
        if len(set(asset_ids)) != len(asset_ids):
            raise VisualAssetCatalogError(f"Visual library {library_id} contains duplicate asset IDs.")
        library_by_id[library_id] = library

    behavior_by_id: dict[str, dict[str, Any]] = {}
    for behavior in behaviors:
        if not isinstance(behavior, dict):
            raise VisualAssetCatalogError("Each behavior must be an object.")
        behavior_id = str(behavior.get("id") or "")
        if not re.fullmatch(r"(motion|gesture)\.[a-z0-9_-]+", behavior_id):
            raise VisualAssetCatalogError(f"Invalid behavior ID: {behavior_id!r}")
        if behavior_id in behavior_by_id:
            raise VisualAssetCatalogError(f"Duplicate behavior ID: {behavior_id}")
        if behavior.get("type") not in BEHAVIOR_TYPES:
            raise VisualAssetCatalogError(f"Unsupported behavior type for {behavior_id}.")
        if not str(behavior.get("value") or "").strip():
            raise VisualAssetCatalogError(f"Behavior {behavior_id} has no engine value.")
        if not str(behavior.get("engine_ref") or "").strip():
            raise VisualAssetCatalogError(f"Behavior {behavior_id} has no engine reference.")
        compatible = behavior.get("compatible_asset_types")
        if not isinstance(compatible, list) or not compatible:
            raise VisualAssetCatalogError(f"Behavior {behavior_id} has no compatible asset types.")
        if any(value not in ASSET_TYPES for value in compatible):
            raise VisualAssetCatalogError(f"Behavior {behavior_id} has an unknown compatible asset type.")
        behavior_by_id[behavior_id] = behavior

    asset_by_id: dict[str, dict[str, Any]] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            raise VisualAssetCatalogError("Each asset must be an object.")
        asset_id = str(asset.get("id") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,95}", asset_id):
            raise VisualAssetCatalogError(f"Invalid asset ID: {asset_id!r}")
        if asset_id in asset_by_id:
            raise VisualAssetCatalogError(f"Duplicate asset ID: {asset_id}")
        if asset.get("type") not in ASSET_TYPES:
            raise VisualAssetCatalogError(f"Unsupported asset type for {asset_id}.")
        if not str(asset.get("name") or "").strip():
            raise VisualAssetCatalogError(f"Asset {asset_id} has no name.")
        tags = asset.get("tags")
        if not isinstance(tags, list) or not tags or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
            raise VisualAssetCatalogError(f"Asset {asset_id} must have non-empty semantic tags.")
        source = asset.get("source")
        if not isinstance(source, dict) or not str(source.get("path") or "").strip():
            raise VisualAssetCatalogError(f"Asset {asset_id} has no local source path.")
        source_kind = source.get("kind")
        if source_kind not in {"repo_directory", "stagecraft_object", "stagecraft_character", "local_vector_mode", "external", "mint_cc0_image"}:
            raise VisualAssetCatalogError(f"Asset {asset_id} has an unsupported source kind.")
        license_record = asset.get("license")
        if not isinstance(license_record, dict) or license_record.get("status") != "verified":
            raise VisualAssetCatalogError(f"Asset {asset_id} has no verified licence record.")
        if source_kind in {"external", "mint_cc0_image"}:
            if not license_record.get("license_name") or not license_record.get("license_url"):
                raise VisualAssetCatalogError(
                    f"External asset {asset_id} needs the exact licence name and licence URL."
                )
        supported = asset.get("supported_behaviors", [])
        if not isinstance(supported, list):
            raise VisualAssetCatalogError(f"Asset {asset_id} supported_behaviors must be an array.")
        for behavior_id in supported:
            behavior = behavior_by_id.get(str(behavior_id))
            if behavior is None:
                raise VisualAssetCatalogError(f"Asset {asset_id} references unknown behavior {behavior_id}.")
            if asset["type"] not in behavior["compatible_asset_types"]:
                raise VisualAssetCatalogError(
                    f"Asset {asset_id} is incompatible with behavior {behavior_id}."
                )
        if asset["type"] == "character":
            character_role = str(asset.get("character_role") or "")
            if character_role not in {"presenter", "supporting"}:
                raise VisualAssetCatalogError(f"Character {asset_id} needs a presenter or supporting role.")
            if character_role == "presenter" and asset_id != "character.violin-prince":
                raise VisualAssetCatalogError("Only the registered Violin Prince may use the presenter role.")
            if character_role == "supporting" and source_kind != "stagecraft_character":
                raise VisualAssetCatalogError(f"Supporting character {asset_id} needs a stagecraft_character adapter.")
        elif asset.get("character_role") is not None:
            raise VisualAssetCatalogError(f"Non-character asset {asset_id} cannot declare character_role.")
        default_behavior = asset.get("default_behavior")
        if default_behavior and default_behavior not in supported:
            raise VisualAssetCatalogError(
                f"Asset {asset_id} default behavior is not in supported_behaviors."
            )
        if asset.get("decorative_only") is True and asset.get("auto_select") is True:
            raise VisualAssetCatalogError(
                f"Decorative asset {asset_id} cannot be auto-selected."
            )
        asset_by_id[asset_id] = asset

    for library_id, library in library_by_id.items():
        for asset_id in library["asset_ids"]:
            if asset_id not in asset_by_id:
                raise VisualAssetCatalogError(f"Library {library_id} references unknown asset {asset_id}.")
            if library_id not in asset_by_id[asset_id].get("library_ids", []):
                raise VisualAssetCatalogError(f"Library membership mismatch for {asset_id} in {library_id}.")
    for asset_id, asset in asset_by_id.items():
        memberships = asset.get("library_ids")
        if not isinstance(memberships, list) or not memberships:
            raise VisualAssetCatalogError(f"Asset {asset_id} must belong to at least one visual library.")
        if any(value not in library_by_id for value in memberships):
            raise VisualAssetCatalogError(f"Asset {asset_id} references an unknown visual library.")
        for library_id in memberships:
            if asset_id not in library_by_id[library_id]["asset_ids"]:
                raise VisualAssetCatalogError(f"Library membership mismatch for {asset_id} in {library_id}.")

    contracts = catalog.get("engine_contracts")
    if not isinstance(contracts, dict):
        raise VisualAssetCatalogError("engine_contracts must be declared.")
    for key in ("stagecraft", "character_gestures", "local_vector_illustrator"):
        if not str(contracts.get(key) or "").strip():
            raise VisualAssetCatalogError(f"Missing engine contract reference: {key}.")


def load_catalog(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the default or supplied catalogue."""
    catalog = _read_json(Path(path) if path else CATALOG_PATH)
    validate_catalog(catalog)
    return catalog


def _extract_js_set(source: str, name: str) -> set[str]:
    match = re.search(
        rf"const\s+{re.escape(name)}\s*=\s*new Set\(\s*\[([^\]]*)\]\s*\)",
        source,
        re.DOTALL,
    )
    if not match:
        raise VisualAssetCatalogError(f"Could not find the {name} contract in stagecraft.mjs.")
    return set(re.findall(r"""["']([^"']+)["']""", match.group(1)))


def validate_engine_contract(
    catalog: dict[str, Any],
    engine_dir: str | Path | None = None,
) -> dict[str, int]:
    """Verify that catalogue entries still exist in the actual renderer contracts."""
    validate_catalog(catalog)
    engine_root = Path(engine_dir) if engine_dir else ENGINE_DIR
    repo_root = engine_root.resolve().parents[1]
    contracts = catalog["engine_contracts"]

    def read_contract(key: str) -> tuple[Path, str]:
        relative = Path(contracts[key])
        path = (repo_root / relative).resolve()
        if repo_root not in path.parents or not path.is_file():
            raise VisualAssetCatalogError(f"Engine contract file is missing or outside the repository: {relative}")
        return path, path.read_text(encoding="utf-8")

    stagecraft_path, stagecraft_source = read_contract("stagecraft")
    gesture_path, gesture_source = read_contract("character_gestures")
    illustrator_path, illustrator_source = read_contract("local_vector_illustrator")
    kinds = _extract_js_set(stagecraft_source, "KINDS")
    motions = _extract_js_set(stagecraft_source, "MOTIONS")

    mode_match = re.search(r"^MODES\s*=\s*\{([^}]*)\}", illustrator_source, re.MULTILINE | re.DOTALL)
    if not mode_match:
        raise VisualAssetCatalogError("Could not find local_vector_illustrator MODES.")
    visual_modes = set(re.findall(r"""["']([^"']+)["']""", mode_match.group(1)))

    gesture_match = re.search(r"const\s+gestures\s*=\s*\{(.*?)\n\s{2}\};", gesture_source, re.DOTALL)
    if not gesture_match:
        raise VisualAssetCatalogError("Could not find the character gesture contract.")
    gestures = set(re.findall(
        r"^\s{4}([a-z][a-z0-9_]*)\s*:\s*\{",
        gesture_match.group(1),
        re.MULTILINE,
    ))

    repo_paths = 0
    remote_sources = 0
    for asset in catalog["assets"]:
        source = asset["source"]
        license_record = asset.get("license") or {}
        relative = Path(source["path"])
        resolved = (repo_root / relative).resolve()
        if repo_root not in resolved.parents:
            raise VisualAssetCatalogError(f"Asset source escapes the repository: {relative}")
        if source["kind"] == "repo_directory":
            if not resolved.is_dir():
                raise VisualAssetCatalogError(f"Character asset directory is missing: {relative}")
            manifest_path = source.get("manifest_path")
            if manifest_path:
                manifest = (repo_root / Path(str(manifest_path))).resolve()
                if repo_root not in manifest.parents or not manifest.is_file():
                    raise VisualAssetCatalogError(f"Character manifest is missing or outside the repository: {manifest_path}")
                try:
                    character_spec = json.loads(manifest.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise VisualAssetCatalogError(f"Character manifest is invalid: {manifest_path}") from exc
                expected_character_id = str(source.get("character_id") or "")
                if not expected_character_id or str(character_spec.get("id") or "") != expected_character_id:
                    raise VisualAssetCatalogError(f"Character manifest identity does not match {asset['id']}.")
            repo_paths += 1
        elif source["kind"] == "stagecraft_object":
            if not resolved.is_file() or source.get("renderer_kind") not in kinds:
                raise VisualAssetCatalogError(
                    f"Stagecraft object {asset['id']} is not supported by the renderer."
                )
            repo_paths += 1
        elif source["kind"] == "stagecraft_character":
            if (
                resolved != stagecraft_path
                or not resolved.is_file()
                or asset["type"] != "character"
                or source.get("renderer_kind") not in kinds
            ):
                raise VisualAssetCatalogError(
                    f"Stagecraft character {asset['id']} is not supported by the renderer."
                )
            repo_paths += 1
        elif source["kind"] == "local_vector_mode":
            if not resolved.is_file() or source.get("visual_mode") not in visual_modes:
                raise VisualAssetCatalogError(
                    f"Visual plate {asset['id']} is not supported by local_vector_illustrator."
                )
            repo_paths += 1
        elif source["kind"] == "mint_cc0_image":
            filename = str(source.get("filename") or "")
            url = str(source.get("url") or "")
            digest = str(source.get("sha256") or "").lower()
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*[.]png", filename):
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " has an unsafe filename.")
            if not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " has no pinned SHA-256.")
            if not url.startswith("https://mint.gg/free-3d-models/png/" + filename + "?"):
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " has an unapproved source URL.")
            if relative.name != filename:
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " path and filename disagree.")
            if source.get("width") != 1200 or source.get("height") != 1200:
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " must declare 1200x1200 dimensions.")
            if license_record.get("license_name") != "CC0 1.0 Universal":
                raise VisualAssetCatalogError("Mint image " + asset["id"] + " must declare the exact CC0 1.0 licence.")
            remote_sources += 1
        elif source["kind"] == "external":
            raise VisualAssetCatalogError(
                "Unverified external assets are not enabled in this catalogue."
            )

    for behavior in catalog["behaviors"]:
        engine_ref = Path(behavior["engine_ref"])
        resolved = (repo_root / engine_ref).resolve()
        if repo_root not in resolved.parents or not resolved.is_file():
            raise VisualAssetCatalogError(f"Behavior engine reference is missing: {engine_ref}")
        if behavior["type"] == "object_motion" and (
            engine_ref != stagecraft_path.relative_to(repo_root) or behavior["value"] not in motions
        ):
            raise VisualAssetCatalogError(f"Unsupported stagecraft motion: {behavior['id']}")
        if behavior["type"] == "character_gesture" and (
            engine_ref != gesture_path.relative_to(repo_root) or behavior["value"] not in gestures
        ):
            raise VisualAssetCatalogError(f"Unsupported character gesture: {behavior['id']}")

    return {
        "assets_checked": len(catalog["assets"]),
        "libraries_checked": len(catalog["libraries"]),
        "behaviors_checked": len(catalog["behaviors"]),
        "stagecraft_kinds": len(kinds),
        "stagecraft_motions": len(motions),
        "visual_modes": len(visual_modes),
        "character_gestures": len(gestures),
        "local_sources_checked": repo_paths,
        "pinned_mint_images_checked": remote_sources,
    }


def _preferred_behavior_ids(values: object, behavior_by_id: dict[str, dict[str, Any]]) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise VisualAssetCatalogError("preferred_behaviors must be an array.")
    result = []
    for value in values:
        requested = _behavior_id(value, behavior_by_id)
        if requested in behavior_by_id and requested not in result:
            result.append(requested)
    return result


def _asset_score(
    asset: dict[str, Any],
    *,
    required: set[str],
    context: set[str],
    text_tokens: set[str],
    shot_purpose: str,
    previous_ids: set[str],
) -> tuple[int, set[str]]:
    tags = {_slug(tag) for tag in asset.get("tags", [])}
    required_hits = tags & required
    context_hits = tags & context
    text_hits = set()
    for tag in tags:
        parts = set(tag.split("-"))
        if tag in text_tokens or parts & text_tokens:
            text_hits.add(tag)
    semantic_match = bool(required_hits or context_hits or text_hits)
    score = len(required_hits) * 1000 + len(context_hits) * 150 + len(text_hits) * 20
    # A generic purpose such as "explain" must never make an unrelated object
    # eligible on its own. Purpose only ranks an object after semantic matching.
    if semantic_match and shot_purpose and shot_purpose in {
        _slug(value) for value in asset.get("shot_purposes", [])
    }:
        score += 35
    if semantic_match and asset.get("source", {}).get("kind") == "mint_cc0_image":
        score += 80
    if asset.get("id") in previous_ids and not required_hits:
        score -= 18
    return score, required_hits | context_hits | text_hits


def _select_behavior(
    asset: dict[str, Any],
    preferred: list[str],
    behavior_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    supported = asset.get("supported_behaviors") or []
    selected = next((value for value in preferred if value in supported), None)
    selected = selected or asset.get("default_behavior")
    if not selected and supported:
        selected = supported[0]
    if not selected:
        return None
    behavior = behavior_by_id[selected]
    return {
        "id": behavior["id"],
        "type": behavior["type"],
        "value": behavior["value"],
        "description": behavior["description"],
        "engine_ref": behavior["engine_ref"],
    }


def pick_visual_assets(
    shot: dict[str, Any],
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select a visual plate, relevant objects and compatible behaviours for one shot.

    Input fields:
      topic, narration, description, shot_purpose
      required_concepts (must be represented or reported as asset gaps)
      concept_tags (contextual semantic tags)
      preferred_behaviors (optional compatible animation choices)
      max_objects (1-4), include_character, allow_decorative, previous_asset_ids
    """
    if not isinstance(shot, dict):
        raise VisualAssetCatalogError("A shot request must be an object.")
    data = catalog if catalog is not None else load_catalog()
    validate_catalog(data)

    required_list = _as_string_list(shot.get("required_concepts"), "required_concepts")
    context_list = _as_string_list(shot.get("concept_tags"), "concept_tags")
    required, context = set(required_list), set(context_list)
    strict_required_match = shot.get("strict_required_match") is True
    if strict_required_match and not required:
        raise VisualAssetCatalogError(
            "strict_required_match requires at least one required_concepts entry."
        )
    text = " ".join(str(shot.get(key) or "") for key in ("topic", "narration", "description"))
    text_tokens = _text_tokens(text)
    purpose = _slug(shot.get("shot_purpose"))
    preferred = _preferred_behavior_ids(
        shot.get("preferred_behaviors"),
        {value["id"]: value for value in data["behaviors"]},
    )
    behavior_by_id = {value["id"]: value for value in data["behaviors"]}
    raw_previous_ids = shot.get("previous_asset_ids") or []
    if not isinstance(raw_previous_ids, list) or any(
        not isinstance(value, str) or not value.strip() for value in raw_previous_ids
    ):
        raise VisualAssetCatalogError("previous_asset_ids must be an array of non-empty asset IDs.")
    previous_ids = {value.strip().casefold() for value in raw_previous_ids}

    try:
        max_objects = int(shot.get("max_objects", 3))
    except (TypeError, ValueError) as exc:
        raise VisualAssetCatalogError("max_objects must be an integer from 1 to 4.") from exc
    if not 1 <= max_objects <= MAX_STAGECRAFT_OBJECTS:
        raise VisualAssetCatalogError("max_objects must be an integer from 1 to 4.")

    include_character = shot.get("include_character") is True
    include_supporting_characters = shot.get("include_supporting_characters") is True
    try:
        max_supporting_characters = int(shot.get("max_supporting_characters", 1))
    except (TypeError, ValueError) as exc:
        raise VisualAssetCatalogError("max_supporting_characters must be an integer from 0 to 2.") from exc
    if not 0 <= max_supporting_characters <= 2:
        raise VisualAssetCatalogError("max_supporting_characters must be an integer from 0 to 2.")
    allow_decorative = shot.get("allow_decorative") is True
    preferred_library_ids = _as_string_list(shot.get("preferred_libraries"), "preferred_libraries")
    available_library_ids = {value["id"] for value in data["libraries"]}
    unknown_libraries = sorted(set(preferred_library_ids) - available_library_ids)
    if unknown_libraries:
        raise VisualAssetCatalogError("Unknown preferred visual libraries: " + ", ".join(unknown_libraries))
    existing_object_kinds = set(_as_string_list(shot.get("existing_object_kinds"), "existing_object_kinds"))
    scored = []
    excluded_decorative = 0

    for asset in data["assets"]:
        asset_required_hits = {_slug(tag) for tag in asset.get("tags", [])} & required
        if strict_required_match and not asset_required_hits:
            continue
        if asset["type"] == "character":
            role = str(asset.get("character_role") or "")
            if role == "presenter" and not include_character:
                continue
            if role == "supporting" and not include_supporting_characters:
                continue
        if (
            asset["type"] in {"object", "character"}
            and asset.get("source", {}).get("kind") in {"stagecraft_object", "stagecraft_character"}
            and _slug(asset.get("source", {}).get("renderer_kind")) in existing_object_kinds
        ):
            continue
        if asset.get("decorative_only") is True and not allow_decorative:
            excluded_decorative += 1
            continue
        if asset.get("auto_select") is not True and not (
            asset.get("decorative_only") is True and allow_decorative
        ) and not (
            asset["type"] == "character"
            and (
                asset.get("character_role") == "presenter" and include_character
                or asset.get("character_role") == "supporting" and include_supporting_characters
            )
        ):
            continue
        score, matched = _asset_score(
            asset,
            required=required,
            context=context,
            text_tokens=text_tokens,
            shot_purpose=purpose,
            previous_ids=previous_ids,
        )
        if asset["type"] == "character" and asset.get("character_role") == "supporting":
            role_text_hits = {
                _slug(tag) for tag in asset.get("tags", [])
                if _slug(tag) in text_tokens
                or set(_slug(tag).split("-")) & text_tokens
            }
            score += len(role_text_hits) * 180
        if asset["type"] == "character" and asset.get("character_role") == "presenter" and include_character:
            score += 100
            matched.add("violin-prince")
        if (
            matched
            and preferred_library_ids
            and set(asset.get("library_ids") or []) & set(preferred_library_ids)
        ):
            score += 45
        if score > 0:
            scored.append((score, asset, matched))

    # Score first, then use stable IDs for deterministic tie-breaking.
    scored.sort(key=lambda value: (-value[0], value[1]["id"]))
    plate_candidate = next((value for value in scored if value[1]["type"] == "visual_plate"), None)
    object_candidates = [value for value in scored if value[1]["type"] == "object"]
    character_candidates = [value for value in scored if value[1]["type"] == "character"]

    selected_candidates = []
    if plate_candidate:
        selected_candidates.append(plate_candidate)
    selected_candidates.extend(object_candidates[:max_objects])
    if include_character:
        presenter_candidate = next(
            (value for value in character_candidates if value[1].get("character_role") == "presenter"),
            None,
        )
        if presenter_candidate:
            selected_candidates.append(presenter_candidate)
    if include_supporting_characters and max_supporting_characters:
        supporting_candidates = [
            value for value in character_candidates
            if value[1].get("character_role") == "supporting"
        ]
        selected_candidates.extend(supporting_candidates[:max_supporting_characters])

    covered_required = set()
    for _score, asset, _matched in scored:
        covered_required.update({_slug(tag) for tag in asset.get("tags", [])} & required)
    gaps = [
        {
            "concept": concept,
            "reason": "No approved local asset in catalogue v1 represents this required concept."
        }
        for concept in sorted(required - covered_required)
    ]

    selected = []
    selected_behaviors = []
    for score, asset, matched in selected_candidates:
        behavior = _select_behavior(asset, preferred, behavior_by_id)
        if behavior and behavior["id"] not in {
            item["id"] for item in selected_behaviors
        }:
            selected_behaviors.append(behavior)
        source = dict(asset["source"])
        binding = {"type": asset["type"], "source": source}
        if source["kind"] == "stagecraft_object":
            binding["stagecraft_kind"] = source["renderer_kind"]
            binding["motion"] = behavior["value"] if behavior and behavior["type"] == "object_motion" else None
        elif source["kind"] == "stagecraft_character":
            binding["stagecraft_kind"] = source["renderer_kind"]
            binding["motion"] = behavior["value"] if behavior and behavior["type"] == "object_motion" else "sway"
        elif source["kind"] == "local_vector_mode":
            binding["visual_mode"] = source["visual_mode"]
        elif source["kind"] == "mint_cc0_image":
            binding["stagecraft_kind"] = "image_asset"
            binding["image_asset_source"] = {
                "filename": source["filename"],
                "url": source["url"],
                "sha256": source["sha256"],
                "width": source["width"],
                "height": source["height"],
                "path": source["path"],
            }
        selected.append({
            "asset_id": asset["id"],
            "name": asset["name"],
            "type": asset["type"],
            "character_role": asset.get("character_role"),
            "library_ids": list(asset.get("library_ids") or []),
            "character_profiles": asset.get("character_profiles"),
            "placement": dict(asset.get("placement") or {}),
            "matched_tags": sorted(matched),
            "score": score,
            "selection_reason": (
                "required_concept_match" if matched & required
                else "concept_or_narration_match"
            ),
            "render_binding": binding,
            "selected_behavior": behavior,
        })

    status = "asset_gap" if gaps else ("selected" if selected else "no_match")
    return {
        "schema_version": 1,
        "catalog_version": data["catalog_version"],
        "status": status,
        "shot_purpose": purpose,
        "strict_required_match": strict_required_match,
        "selected_assets": selected,
        "selected_behaviors": selected_behaviors,
        "asset_gaps": gaps,
        "provenance": {
            "picker_version": "1.1.0",
            "library_count": len(data["libraries"]),
            "libraries_searched": [value["id"] for value in data["libraries"]],
            "candidate_count": len(scored),
            "selected_asset_ids": [item["asset_id"] for item in selected],
            "excluded_decorative_count": excluded_decorative,
            "selection_order": "score_descending_then_asset_id",
        },
    }
