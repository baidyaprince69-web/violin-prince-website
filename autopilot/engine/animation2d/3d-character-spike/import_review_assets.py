#!/usr/bin/env python3
"""Import hash-pinned review assets from the verified public object store."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
ASSETS_ROOT = ROOT / "assets"
MANIFEST = ASSETS_ROOT / "REMOTE-ASSET-IMPORT.json"
ALLOWED_HOST = "d2ol7oe51mr4n9.cloudfront.net"
MAX_ASSET_BYTES = 12 * 1024 * 1024


def validate_asset_entry(entry: Any) -> tuple[Path, str, int, str]:
    if not isinstance(entry, dict):
        raise ValueError("Each asset import entry must be an object.")
    relative = entry.get("path")
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("Asset path must be a non-empty relative POSIX path.")
    asset_root = ASSETS_ROOT.resolve()
    destination = (ASSETS_ROOT / relative).resolve()
    if Path(relative).is_absolute() or not destination.is_relative_to(asset_root):
        raise ValueError("Asset path escapes the review assets directory.")

    url = entry.get("url")
    if not isinstance(url, str):
        raise ValueError("Asset URL is required.")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST or parsed.username or parsed.password or parsed.port:
        raise ValueError("Asset URL must use the pinned HTTPS review object host.")

    size = entry.get("bytes")
    digest = entry.get("sha256")
    if not isinstance(size, int) or not 0 < size <= MAX_ASSET_BYTES:
        raise ValueError("Asset byte size is outside the 1..12 MiB import limit.")
    if not isinstance(digest, str) or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("Asset SHA-256 must be 64 lowercase hexadecimal characters.")
    return destination, url, size, digest


def import_assets(manifest_path: Path = MANIFEST, opener=urllib.request.urlopen) -> list[Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("assets"), list):
        raise ValueError("Asset import manifest schema_version 1 and an assets list are required.")
    if not 1 <= len(manifest["assets"]) <= 100:
        raise ValueError("Asset import manifest must contain 1..100 entries.")

    imported: list[Path] = []
    seen: set[Path] = set()
    for entry in manifest["assets"]:
        destination, url, expected_size, expected_sha = validate_asset_entry(entry)
        if destination in seen:
            raise ValueError(f"Duplicate asset destination: {destination}")
        seen.add(destination)
        if destination.is_file():
            current = destination.read_bytes()
            if len(current) == expected_size and hashlib.sha256(current).hexdigest() == expected_sha:
                imported.append(destination)
                continue

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "ViolinPrince-Review-Asset-Importer/1.0"},
        )
        with opener(request, timeout=90) as response:
            data = response.read(MAX_ASSET_BYTES + 1)
        if len(data) != expected_size:
            raise ValueError(f"{destination.name}: downloaded {len(data)} bytes; expected {expected_size}.")
        actual_sha = hashlib.sha256(data).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f"{destination.name}: SHA-256 mismatch.")

        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp", dir=destination.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        imported.append(destination)
        print(f"Imported {destination.relative_to(ASSETS_ROOT.resolve())} ({expected_size} bytes, SHA-256 verified).")
    return imported


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Print every manifest destination relative to the repository root.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args()
    if args.list:
        document = json.loads(args.manifest.read_text(encoding="utf-8"))
        for entry in document.get("assets", []):
            validate_asset_entry(entry)
            print((Path("autopilot/engine/animation2d/3d-character-spike/assets") / entry["path"]).as_posix())
        return
    imported = import_assets(args.manifest)
    print(f"Verified {len(imported)} of {len(imported)} review assets.")


if __name__ == "__main__":
    main()
