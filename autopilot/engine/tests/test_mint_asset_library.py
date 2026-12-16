"""Tests for pinned Mint CC0 image staging."""
from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from PIL import Image

from mint_asset_library import VisualAssetDownloadError, stage_mint_cc0_image


def png_bytes(*, transparent: bool = True) -> bytes:
    image = Image.new("RGBA", (1200, 1200), (0, 0, 0, 0))
    image.putpixel((500, 500), (230, 180, 120, 255))
    if not transparent:
        image = Image.new("RGBA", (1200, 1200), (230, 180, 120, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, data: bytes, final_url: str = "https://mint.gg/free-3d-models/png/violin.png?v=2026-12-02"):
        self.data = data
        self.final_url = final_url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return self.final_url

    def read(self, _limit=-1):
        return self.data


class MintAssetLibraryTests(unittest.TestCase):
    def source(self, data: bytes) -> dict:
        return {
            "filename": "violin.png",
            "url": "https://mint.gg/free-3d-models/png/violin.png?v=2026-12-02",
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def test_downloads_and_stages_checksum_verified_transparent_png(self):
        data = png_bytes()
        calls = []
        def opener(request, timeout):
            calls.append((request.full_url, timeout))
            return FakeResponse(data)
        with tempfile.TemporaryDirectory() as temporary:
            result = stage_mint_cc0_image(self.source(data), temporary, opener=opener)
            self.assertEqual(result["relative_path"], "assets/visual-instruments/mint-cc0/violin.png")
            self.assertTrue(result["absolute_path"].is_file())
            self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(result["width"], 1200)
            self.assertEqual(len(calls), 1)

    def test_valid_cached_asset_does_not_make_a_network_request(self):
        data = png_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "assets/visual-instruments/mint-cc0/violin.png"
            target.parent.mkdir(parents=True)
            target.write_bytes(data)
            def forbidden(*_args, **_kwargs):
                raise AssertionError("a valid pinned cache should not be downloaded again")
            result = stage_mint_cc0_image(self.source(data), temporary, opener=forbidden)
            self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())

    def test_rejects_wrong_checksum(self):
        data = png_bytes()
        source = self.source(data)
        source["sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(VisualAssetDownloadError, "SHA-256"):
                stage_mint_cc0_image(source, temporary, opener=lambda *_a, **_k: FakeResponse(data))

    def test_rejects_opaque_cutout(self):
        data = png_bytes(transparent=False)
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(VisualAssetDownloadError, "transparent cutout"):
                stage_mint_cc0_image(self.source(data), temporary, opener=lambda *_a, **_k: FakeResponse(data))

    def test_rejects_unapproved_hosts_and_redirects(self):
        data = png_bytes()
        source = self.source(data)
        source["url"] = "https://example.com/violin.png"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(VisualAssetDownloadError, "approved PNG origin"):
                stage_mint_cc0_image(source, temporary, opener=lambda *_a, **_k: FakeResponse(data))
        source = self.source(data)
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(VisualAssetDownloadError, "redirected outside"):
                stage_mint_cc0_image(
                    source, temporary,
                    opener=lambda *_a, **_k: FakeResponse(data, "https://evil.example/violin.png"),
                )


if __name__ == "__main__":
    unittest.main()
