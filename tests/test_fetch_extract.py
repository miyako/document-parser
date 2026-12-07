import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_extract


class FetchTests(unittest.TestCase):
    def test_hashes_checked_before_installing_either_binary(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            destination = root / "component/document-parser/Resources/bin/macOS/extract"
            destination.parent.mkdir(parents=True)
            destination.write_bytes(b"previous")
            assets = {
                "mac": (hashlib.sha256(b"valid").hexdigest(), "macOS/extract"),
                "windows": (hashlib.sha256(b"expected").hexdigest(), "Windows/extract.exe"),
            }

            def download(args, check):
                directory = Path(args[args.index("--dir") + 1])
                (directory / "mac").write_bytes(b"valid")
                (directory / "windows").write_bytes(b"tampered")

            with mock.patch.object(fetch_extract, "ROOT", root), \
                 mock.patch.object(fetch_extract, "ASSETS", assets), \
                 mock.patch.object(fetch_extract.subprocess, "run", side_effect=download):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    fetch_extract.main()
            self.assertEqual(destination.read_bytes(), b"previous")
            self.assertFalse((destination.parent.parent / "Windows/extract.exe").exists())


if __name__ == "__main__":
    unittest.main()
