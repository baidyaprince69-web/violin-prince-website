#!/usr/bin/env python3
"""Validate the separate violin/bow review props and their documented hand attachments."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
MANIFEST_PATH = ROOT / "PERFORMANCE-PROPS.json"
LIBRARY_PATH = ROOT / "character-library.json"
REPORT_JSON = ROOT / "PROP-RIG-ASSESSMENT.json"
REPORT_MD = ROOT / "PROP-RIG-ASSESSMENT.md"


def read_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"{path.name}: invalid GLB magic or truncated file.")
    magic, version, declared_length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or declared_length != len(data):
        raise ValueError(f"{path.name}: GLB header/version/size validation failed.")
    offset = 12
    document = None
    binary = None
    while offset + 8 <= len(data):
        length, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset:offset + length]
        if len(chunk) != length:
            raise ValueError(f"{path.name}: truncated GLB chunk.")
        offset += length
        if chunk_type == 0x4E4F534A:
            document = json.loads(chunk.decode("utf-8").rstrip(" \t\r\n\0"))
        elif chunk_type == 0x004E4942:
            binary = chunk
    if document is None or binary is None:
        raise ValueError(f"{path.name}: JSON and BIN chunks are required.")
    return document, binary


def validate() -> dict:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    library = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
    if manifest.get("review_only") is not True:
        raise ValueError("Performance props must remain review-only.")
    if manifest.get("role_character_id") != "ara.studio-violinist":
        raise ValueError("Performance props must target ara.studio-violinist.")

    musician = next((item for item in library["characters"] if item["id"] == "ara.studio-violinist"), None)
    if not musician or musician.get("status") != "candidate" or musician.get("production_selectable") is not False:
        raise ValueError("The Ara violinist must remain a non-production review candidate.")

    props = {item.get("id"): item for item in manifest.get("props", [])}
    expected = {
        "review.violin": ("Spine2", "assets/review-props/violin.glb"),
        "review.violin-bow": ("RightHand", "assets/review-props/bow.glb"),
    }
    report_props = {}
    for prop_id, (bone, expected_path) in expected.items():
        prop = props.get(prop_id)
        if not prop:
            raise ValueError(f"Missing separate prop {prop_id}.")
        attachment = prop.get("attachment", {})
        if attachment.get("bone") != bone:
            raise ValueError(f"{prop_id} must attach to {bone}.")
        if prop.get("file") != expected_path:
            raise ValueError(f"{prop_id} must resolve to {expected_path}.")
        asset_path = (ROOT / expected_path).resolve()
        if not asset_path.is_relative_to(ASSETS.resolve()) or not asset_path.is_file():
            raise ValueError(f"{prop_id} asset is missing or escapes the assets directory.")
        gltf, _ = read_glb(asset_path)
        if not gltf.get("meshes"):
            raise ValueError(f"{prop_id} GLB contains no meshes.")
        data = asset_path.read_bytes()
        report_props[prop_id] = {
            "file": expected_path,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mesh_count": len(gltf.get("meshes", [])),
            "skin_count": len(gltf.get("skins", [])),
            "animation_count": len(gltf.get("animations", [])),
            "attachment_bone": bone,
        }

    musician_path = (ROOT / musician["file"]).resolve()
    musician_gltf, _ = read_glb(musician_path)
    joint_names = {
        str(nodes.get("name", ""))
        for skin in musician_gltf.get("skins", [])
        for nodes in (musician_gltf.get("nodes", [])[index] for index in skin.get("joints", []))
    }
    required = {"Spine2", "LeftHand", "RightHand"}
    missing = sorted(required - joint_names)
    if missing:
        raise ValueError("Ara violinist is missing required attachment bones: " + ", ".join(missing))

    event_fixture = ASSETS / "performance-events" / "first-position-demo.json"
    events = json.loads(event_fixture.read_text(encoding="utf-8"))
    if events.get("schema_version") != 1 or len(events.get("note_events", [])) < 4:
        raise ValueError("The six-note MIDI event fixture is missing or malformed.")

    builtin_midi_path = ASSETS / "performance-events" / "builtin-sampled-violin-arrangement.mid"
    builtin_sidecar_path = ASSETS / "performance-events" / "builtin-sampled-violin-arrangement.json"
    builtin_midi = builtin_midi_path.read_bytes()
    builtin_sidecar = json.loads(builtin_sidecar_path.read_text(encoding="utf-8"))
    if len(builtin_midi) < 14 or builtin_midi[:4] != b"MThd":
        raise ValueError("The built-in violin arrangement is missing a valid Standard MIDI header.")
    midi_format, midi_tracks, midi_ppq = struct.unpack_from(">HHH", builtin_midi, 8)
    metadata = builtin_sidecar.get("midi_metadata", {})
    if (midi_format != 0 or midi_tracks != 1 or midi_ppq != 480 or
            builtin_sidecar.get("schema_version") != 1 or
            builtin_sidecar.get("bpm") != 80 or
            builtin_sidecar.get("duration_seconds") != 24 or
            len(builtin_sidecar.get("note_events", [])) != 24 or
            metadata.get("track_name") != "Violin" or
            metadata.get("channel") != 1 or
            metadata.get("discarded_simultaneous_notes") != 0):
        raise ValueError("The built-in 24-second violin MIDI/sidecar does not match the expected system arrangement.")

    return {
        "schema_version": 2,
        "status": "review_props_and_attachment_manifest_valid",
        "character_id": musician["id"],
        "character_sha256": hashlib.sha256(musician_path.read_bytes()).hexdigest(),
        "joint_count": sum(len(skin.get("joints", [])) for skin in musician_gltf.get("skins", [])),
        "required_attachment_bones": sorted(required),
        "props": report_props,
        "midi_event_fixture": {
            "file": "assets/performance-events/first-position-demo.json",
            "note_event_count": len(events["note_events"]),
            "source": events.get("source"),
        },
        "built_in_midi_arrangement": {
            "midi_file": "assets/performance-events/builtin-sampled-violin-arrangement.mid",
            "sidecar": "assets/performance-events/builtin-sampled-violin-arrangement.json",
            "bytes": len(builtin_midi),
            "format": midi_format,
            "tracks": midi_tracks,
            "ppq": midi_ppq,
            "bpm": builtin_sidecar["bpm"],
            "duration_seconds": builtin_sidecar["duration_seconds"],
            "note_event_count": len(builtin_sidecar["note_events"]),
            "mapped_first_position_notes": metadata.get("mapped_first_position_notes"),
            "open_string_notes": metadata.get("open_string_notes"),
        },
        "production_selectable": False,
        "limitations": [
            "This check verifies files, named bone references and review attachment metadata.",
            "It does not certify physical fingertip-to-string contact or synchronisation against a real recording.",
        ],
    }


def main() -> None:
    report = validate()
    REPORT_JSON.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# Violinist prop-rig assessment",
        "",
        "**Status: REVIEW ATTACHMENTS VALID — production remains disabled.**",
        "",
        f"- Character: `{report['character_id']}`",
        f"- Character joints: {report['joint_count']}",
        f"- Required bones: {', '.join(report['required_attachment_bones'])}",
        "",
        "| Prop | Bytes | Meshes | Attachment |",
        "|---|---:|---:|---|",
    ]
    for prop_id, item in report["props"].items():
        lines.append(f"| {prop_id} | {item['bytes']} | {item['mesh_count']} | {item['attachment_bone']} |")
    lines.extend([
        "",
        f"- MIDI fixture note events: {report['midi_event_fixture']['note_event_count']}",
        f"- Built-in system MIDI phrase: {report['built_in_midi_arrangement']['note_event_count']} notes / {report['built_in_midi_arrangement']['duration_seconds']}s at {report['built_in_midi_arrangement']['bpm']} BPM",
        "- Production selectable: false",
        "",
        "This structural check verifies separate GLB assets, attachment metadata and the complete built-in system MIDI arrangement. It does not certify exact physical fingertip-to-string contact.",
        "",
    ])
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("Prop-rig assessment: separate violin/bow files and built-in 24-second MIDI arrangement validated; status=review-only.")


if __name__ == "__main__":
    main()
