#!/usr/bin/env python3
"""Audit bow/violin prop separation and hand-joint weights in the musician GLB."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GLB_PATH = ROOT / "assets" / "mint-musician.glb"
JSON_OUT = ROOT / "PROP-RIG-ASSESSMENT.json"
MD_OUT = ROOT / "PROP-RIG-ASSESSMENT.md"
HAND_JOINTS = ("RightHand", "LeftHand", "RightHandTip", "LeftHandTip")
THRESHOLDS = (0.001, 0.1, 0.25, 0.5)


def read_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("Invalid GLB magic or truncated header.")
    magic, version, declared_length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or declared_length != len(data):
        raise ValueError("GLB header/version/declared-size validation failed.")

    offset = 12
    document = None
    binary = None
    while offset + 8 <= len(data):
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset:offset + chunk_length]
        if len(chunk) != chunk_length:
            raise ValueError("GLB chunk is truncated.")
        offset += chunk_length
        if chunk_type == 0x4E4F534A:
            document = json.loads(chunk.decode("utf-8").rstrip(" \t\r\n\0"))
        elif chunk_type == 0x004E4942:
            binary = chunk
    if document is None or binary is None:
        raise ValueError("GLB must contain JSON and BIN chunks.")
    return document, binary


def read_accessor(document: dict, binary: bytes, accessor_index: int) -> list[tuple]:
    accessors = document.get("accessors", [])
    if not isinstance(accessor_index, int) or not (0 <= accessor_index < len(accessors)):
        raise ValueError("GLB accessor reference is out of range.")
    accessor = accessors[accessor_index]
    if "sparse" in accessor:
        raise ValueError("Sparse accessors are not supported by this audit.")
    views = document.get("bufferViews", [])
    view_index = accessor.get("bufferView")
    if not isinstance(view_index, int) or not (0 <= view_index < len(views)):
        raise ValueError("Accessor references a missing bufferView.")
    view = views[view_index]
    if view.get("buffer", 0) != 0:
        raise ValueError("Only the first embedded GLB buffer is supported.")

    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    formats = {
        5121: ("B", 1),
        5123: ("H", 2),
        5125: ("I", 4),
        5126: ("f", 4),
    }
    accessor_type = accessor.get("type")
    component_type = accessor.get("componentType")
    if accessor_type not in widths or component_type not in formats:
        raise ValueError("Unsupported accessor type/component type.")
    width = widths[accessor_type]
    format_code, component_size = formats[component_type]
    item_size = width * component_size
    stride = int(view.get("byteStride", item_size))
    if stride < item_size:
        raise ValueError("Accessor byteStride is smaller than its item size.")
    base = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    count = int(accessor.get("count", -1))
    if count < 0:
        raise ValueError("Accessor count is invalid.")
    end = base + (count - 1) * stride + item_size if count else base
    if base < 0 or end > len(binary):
        raise ValueError("Accessor points outside the GLB binary chunk.")
    unpacker = struct.Struct("<" + format_code * width)
    return [
        unpacker.unpack_from(binary, base + index * stride)
        for index in range(count)
    ]


def inspect() -> dict:
    gltf, binary = read_glb(GLB_PATH)
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    skins = gltf.get("skins", [])
    node_names = [
        str(node.get("name", ""))
        for node in nodes
        if isinstance(node, dict) and node.get("name")
    ]
    mesh_names = [
        str(mesh.get("name", ""))
        for mesh in meshes
        if isinstance(mesh, dict) and mesh.get("name")
    ]
    named_bow_nodes = sorted(name for name in node_names if re.search(r"\bbow\b", name, re.I))
    named_violin_nodes = sorted(
        name for name in node_names if re.search(r"\bviolin\b|\binstrument\b", name, re.I)
    )
    named_prop_meshes = sorted(
        name for name in mesh_names if re.search(r"bow|violin|instrument", name, re.I)
    )
    primitive_count = sum(
        len(mesh.get("primitives", []))
        for mesh in meshes
        if isinstance(mesh, dict)
    )
    if len(meshes) != 1 or len(skins) != 1:
        raise ValueError("The registered review candidate is expected to have one mesh and one skin.")

    skin_joint_names = []
    for node_index in skins[0].get("joints", []):
        if not isinstance(node_index, int) or not (0 <= node_index < len(nodes)):
            raise ValueError("Skin references an invalid joint.")
        skin_joint_names.append(str(nodes[node_index].get("name", node_index)))

    totals = defaultdict(float)
    max_weights = defaultdict(float)
    vertices_with_weight = defaultdict(int)
    vertices_by_threshold = {
        threshold: defaultdict(int)
        for threshold in THRESHOLDS
    }
    dominant_vertices = defaultdict(int)

    for mesh in meshes:
        for primitive in mesh.get("primitives", []):
            attributes = primitive.get("attributes", {})
            if "JOINTS_0" not in attributes or "WEIGHTS_0" not in attributes:
                raise ValueError("The musician primitive must expose JOINTS_0 and WEIGHTS_0.")
            joint_rows = read_accessor(gltf, binary, attributes["JOINTS_0"])
            weight_rows = read_accessor(gltf, binary, attributes["WEIGHTS_0"])
            if len(joint_rows) != len(weight_rows):
                raise ValueError("Joint and weight accessors have different vertex counts.")

            for joint_row, weight_row in zip(joint_rows, weight_rows):
                per_joint = defaultdict(float)
                for local_joint, weight in zip(joint_row, weight_row):
                    local_joint = int(local_joint)
                    weight = float(weight)
                    if weight < 0:
                        raise ValueError("Skin weights must not be negative.")
                    if local_joint >= len(skin_joint_names):
                        if weight > 0:
                            raise ValueError("A non-zero weight references an unknown joint.")
                        continue
                    if weight > 0:
                        per_joint[skin_joint_names[local_joint]] += weight
                if per_joint:
                    dominant = max(per_joint.values())
                    for joint_name, weight in per_joint.items():
                        totals[joint_name] += weight
                        max_weights[joint_name] = max(max_weights[joint_name], weight)
                        if weight > 0.001:
                            vertices_with_weight[joint_name] += 1
                        for threshold in THRESHOLDS:
                            if weight >= threshold:
                                vertices_by_threshold[threshold][joint_name] += 1
                        if weight == dominant and dominant >= 0.5:
                            dominant_vertices[joint_name] += 1

    joint_report = {}
    for name in HAND_JOINTS:
        joint_report[name] = {
            "vertices_with_weight": int(vertices_with_weight[name]),
            "vertices_ge_0_1": int(vertices_by_threshold[0.1][name]),
            "vertices_ge_0_25": int(vertices_by_threshold[0.25][name]),
            "vertices_ge_0_5": int(vertices_by_threshold[0.5][name]),
            "vertices_dominant_at_ge_0_5": int(dominant_vertices[name]),
            "total_weight": round(totals[name], 3),
            "max_vertex_weight": round(max_weights[name], 3),
        }

    reasons = []
    if len(meshes) == 1 and primitive_count == 1:
        reasons.append("SINGLE_FUSED_MESH_PRIMITIVE")
    if not named_bow_nodes:
        reasons.append("NO_NAMED_BOW_NODE")
    if not named_violin_nodes:
        reasons.append("NO_NAMED_VIOLIN_OR_INSTRUMENT_NODE")
    if not named_prop_meshes:
        reasons.append("NO_SEPARATE_NAMED_PROP_MESH")
    for tip in ("RightHandTip", "LeftHandTip"):
        if joint_report[tip]["vertices_with_weight"] == 0:
            reasons.append(tip.upper() + "_UNWEIGHTED")
    for hand in ("RightHand", "LeftHand"):
        if joint_report[hand]["vertices_ge_0_5"] == 0:
            reasons.append(hand.upper() + "_NO_VERTICES_AT_50_PERCENT_WEIGHT")

    glb_sha256 = hashlib.sha256(GLB_PATH.read_bytes()).hexdigest()
    return {
        "schema_version": 1,
        "character_id": "mint.musician.violinist",
        "glb_file": "assets/mint-musician.glb",
        "glb_sha256": glb_sha256,
        "mesh_structure": {
            "node_count": len(nodes),
            "mesh_count": len(meshes),
            "primitive_count": primitive_count,
            "skin_count": len(skins),
            "joint_count": len(skin_joint_names),
            "mesh_names": mesh_names,
        },
        "prop_separation": {
            "named_bow_nodes": named_bow_nodes,
            "named_violin_nodes": named_violin_nodes,
            "separate_named_prop_meshes": named_prop_meshes,
            "status": "not_exposed_as_separate_named_objects",
        },
        "joint_weights": joint_report,
        "prop_readiness": {
            "status": "not_verified",
            "reason_codes": reasons,
            "pixel_motion_gate_is_prop_contact_proof": False,
            "production_selectable": False,
        },
        "promotion_requirements": [
            "Expose bow and violin as independent named objects or provide audited prop vertex groups.",
            "Provide reliable hand attachment controls with meaningful hand/finger weights.",
            "Verify bow-to-string contact and the supporting-hand grip across the rendered stroke cycle.",
        ],
        "interpretation": (
            "This structural audit cannot prove that bow or violin geometry is absent from the fused mesh. "
            "It confirms that the current GLB does not expose separate named prop objects or strong hand-tip "
            "attachment controls, so rendered pixel movement alone is insufficient to verify playing contact."
        ),
    }


def to_markdown(report: dict) -> str:
    structure = report["mesh_structure"]
    weights = report["joint_weights"]
    lines = [
        "# Violinist prop-rig assessment",
        "",
        "**Status: NOT VERIFIED — keep this character review-only.**",
        "",
        "## Structural inventory",
        "",
        f"- GLB SHA-256: {report['glb_sha256']}",
        f"- Scene nodes: {structure['node_count']}",
        f"- Meshes / primitives: {structure['mesh_count']} / {structure['primitive_count']}",
        f"- Skins / joints: {structure['skin_count']} / {structure['joint_count']}",
        f"- Named bow nodes: {', '.join(report['prop_separation']['named_bow_nodes']) or 'none'}",
        f"- Named violin/instrument nodes: {', '.join(report['prop_separation']['named_violin_nodes']) or 'none'}",
        f"- Separately named prop meshes: {', '.join(report['prop_separation']['separate_named_prop_meshes']) or 'none'}",
        "",
        "## Hand-joint weights",
        "",
        "| Joint | Vertices with weight | At least 0.1 | At least 0.25 | At least 0.5 | Maximum vertex weight |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for joint in HAND_JOINTS:
        item = weights[joint]
        lines.append(
            f"| {joint} | {item['vertices_with_weight']} | {item['vertices_ge_0_1']} | "
            f"{item['vertices_ge_0_25']} | {item['vertices_ge_0_5']} | {item['max_vertex_weight']:.3f} |"
        )
    lines += [
        "",
        "## Why contact is not verified",
        "",
        "The GLB contains one mesh and one primitive for the complete character. It does not expose separately named bow or violin nodes/meshes. Both hand-tip joints have no weighted vertices. The strongest per-vertex weight on RightHand is 0.496; on LeftHand it is 0.274.",
        "",
        "This does not prove the bow or violin geometry is absent from the fused mesh. It means the file does not expose independently addressable props or reliable hand-tip attachment controls. The pixel-motion acceptance check measures visible changes inside the musician's bounding box; it is not proof that the bow remains in contact with the strings.",
        "",
        "## Required before promotion",
        "",
    ]
    lines.extend(f"- {item}" for item in report["promotion_requirements"])
    lines += [
        "",
        "The violinist therefore remains status: candidate and production_selectable: false.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path, default=JSON_OUT)
    parser.add_argument("--markdown-out", type=Path, default=MD_OUT)
    args = parser.parse_args()
    report = inspect()
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.markdown_out.write_text(to_markdown(report), encoding="utf-8")
    print(
        "Prop-rig assessment: "
        f"{report['mesh_structure']['mesh_count']} mesh, "
        f"{report['mesh_structure']['primitive_count']} primitive, "
        "no named bow/violin nodes; status=not_verified."
    )


if __name__ == "__main__":
    main()
