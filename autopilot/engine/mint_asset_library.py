"""Pinned Mint CC0 transparent PNG staging for procedural Autopilot renders.

Only explicitly catalogued Mint image URLs are accepted. Every download is
verified against a committed SHA-256, PNG dimensions and a real alpha channel
before it is copied into a HyperFrames project.
"""
from __future__ import annotations

import hashlib
import io
import re
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image

MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
EXPECTED_DIMENSIONS = (1200, 1200)
MINT_HOST = "mint.gg"
MINT_PNG_PREFIX = "/free-3d-models/png/"


class VisualAssetDownloadError(RuntimeError):
    """Raised when a remote visual asset fails provenance or binary validation."""


def _validate_source(source: dict[str, Any]) -> tuple[str, str, str]:
    if not isinstance(source, dict):
        raise VisualAssetDownloadError("Mint asset source must be an object.")
    filename = str(source.get("filename") or "").strip()
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*\.png", filename):
        raise VisualAssetDownloadError("Mint asset filename is not a safe PNG basename.")
    url = str(source.get("url") or "").strip()
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != MINT_HOST
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.path != MINT_PNG_PREFIX + filename
    ):
        raise VisualAssetDownloadError("Mint asset URL is outside the approved PNG origin and path.")
    expected = str(source.get("sha256") or "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise VisualAssetDownloadError("Mint asset source needs a pinned SHA-256 checksum.")
    return filename, url, expected


def _validate_png(data: bytes, *, expected_sha256: str, identity: str) -> dict[str, Any]:
    if not data or len(data) > MAX_DOWNLOAD_BYTES:
        raise VisualAssetDownloadError(f"Mint asset {identity} has an invalid byte size.")
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha256:
        raise VisualAssetDownloadError(f"Mint asset {identity} SHA-256 does not match the pinned source.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "PNG" or image.size != EXPECTED_DIMENSIONS:
                raise VisualAssetDownloadError(
                    f"Mint asset {identity} must be a 1200x1200 PNG."
                )
            if "A" not in image.getbands():
                raise VisualAssetDownloadError(f"Mint asset {identity} has no alpha channel.")
            alpha = image.getchannel("A")
            alpha_min, alpha_max = alpha.getextrema()
            if alpha_min >= 255 or alpha_max <= 0 or alpha.getbbox() is None:
                raise VisualAssetDownloadError(
                    f"Mint asset {identity} does not contain a visible transparent cutout."
                )
    except VisualAssetDownloadError:
        raise
    except Exception as exc:
        raise VisualAssetDownloadError(f"Mint asset {identity} is not a readable PNG.") from exc
    return {
        "sha256": digest,
        "bytes": len(data),
        "width": EXPECTED_DIMENSIONS[0],
        "height": EXPECTED_DIMENSIONS[1],
        "alpha": True,
    }


def stage_mint_cc0_image(
    source: dict[str, Any],
    project_dir: str | Path,
    *,
    opener=None,
) -> dict[str, Any]:
    """Download one pinned Mint PNG into project_dir and return its safe relative path.

    Existing cache files are reused only after the same checksum and PNG checks.
    No other domain or path is accepted, and no image is silently substituted.
    """
    filename, url, expected_sha256 = _validate_source(source)
    root = Path(project_dir).expanduser().resolve()
    relative = Path("assets") / "visual-instruments" / "mint-cc0" / filename
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)

    data: bytes | None = None
    if target.is_file():
        cached = target.read_bytes()
        try:
            metadata = _validate_png(cached, expected_sha256=expected_sha256, identity=filename)
            data = cached
        except VisualAssetDownloadError:
            data = None

    if data is None:
        open_url = opener or urllib.request.urlopen
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "ViolinPrinceAutopilotAssetSync/1.0"},
        )
        try:
            with open_url(request, timeout=25) as response:
                final_url = urlparse(str(response.geturl() or url))
                if final_url.scheme != "https" or final_url.hostname != MINT_HOST:
                    raise VisualAssetDownloadError("Mint asset redirected outside the approved host.")
                data = response.read(MAX_DOWNLOAD_BYTES + 1)
        except VisualAssetDownloadError:
            raise
        except Exception as exc:
            raise VisualAssetDownloadError(f"Could not download pinned Mint asset {filename}.") from exc
        metadata = _validate_png(data, expected_sha256=expected_sha256, identity=filename)
        temporary = target.with_suffix(".png.tmp")
        temporary.write_bytes(data)
        temporary.replace(target)

    return {
        "relative_path": relative.as_posix(),
        "absolute_path": target,
        **metadata,
    }
