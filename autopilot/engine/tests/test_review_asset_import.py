from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "animation2d" / "3d-character-spike" / "import_review_assets.py"
SPEC = importlib.util.spec_from_file_location("import_review_assets", SCRIPT)
IMPORTER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(IMPORTER)


class FakeResponse:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit: int = -1) -> bytes:
        return self.data


class ReviewAssetImportTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        entry = {
            "path": "../outside.glb",
            "url": "https://d2ol7oe51mr4n9.cloudfront.net/item.glb",
            "bytes": 1,
            "sha256": hashlib.sha256(b"x").hexdigest(),
        }
        with self.assertRaisesRegex(ValueError, "escapes"):
            IMPORTER.validate_asset_entry(entry)

    def test_rejects_unpinned_host(self):
        entry = {
            "path": "safe.glb",
            "url": "https://example.com/safe.glb",
            "bytes": 1,
            "sha256": hashlib.sha256(b"x").hexdigest(),
        }
        with self.assertRaisesRegex(ValueError, "pinned HTTPS"):
            IMPORTER.validate_asset_entry(entry)

    def test_download_writes_only_after_exact_size_and_hash_validation(self):
        payload = b"verified-review-model"
        digest = hashlib.sha256(payload).hexdigest()
        entry = {
            "path": "test-assets/model.glb",
            "url": "https://d2ol7oe51mr4n9.cloudfront.net/model.glb",
            "bytes": len(payload),
            "sha256": digest,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "assets"
            assets.mkdir()
            manifest = assets / "manifest.json"
            import json
            manifest.write_text(json.dumps({"schema_version": 1, "assets": [entry]}), encoding="utf-8")
            with patch.object(IMPORTER, "ASSETS_ROOT", assets):
                result = IMPORTER.import_assets(manifest, opener=lambda *_args, **_kwargs: FakeResponse(payload))
                self.assertEqual(result[0].read_bytes(), payload)

    def test_bad_hash_fails_without_leaving_partial_asset(self):
        payload = b"unverified"
        entry = {
            "path": "bad.glb",
            "url": "https://d2ol7oe51mr4n9.cloudfront.net/bad.glb",
            "bytes": len(payload),
            "sha256": "0" * 64,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"schema_version": 1, "assets": [entry]}), encoding="utf-8")
            with patch.object(IMPORTER, "ASSETS_ROOT", root):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    IMPORTER.import_assets(manifest, opener=lambda *_args, **_kwargs: FakeResponse(payload))
                self.assertFalse((root / "bad.glb").exists())


if __name__ == "__main__":
    unittest.main()
