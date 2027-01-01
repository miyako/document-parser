"""Unit tests for the release version bump helper."""
import json
import plistlib
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bump_version


class PrecedenceTests(unittest.TestCase):
    def test_release_exceeds_prerelease(self):
        self.assertLess(bump_version.precedence("1.0.0-rc.1"), bump_version.precedence("1.0.0"))

    def test_numeric_identifier_is_lower_than_alphanumeric(self):
        self.assertLess(bump_version.precedence("1.0.0-1"), bump_version.precedence("1.0.0-alpha"))

    def test_longer_prerelease_wins_when_prefix_matches(self):
        self.assertLess(bump_version.precedence("1.0.0-alpha"), bump_version.precedence("1.0.0-alpha.1"))

    def test_core_is_compared_numerically(self):
        self.assertLess(bump_version.precedence("0.9.0"), bump_version.precedence("0.10.0"))

    def test_build_metadata_is_ignored(self):
        self.assertEqual(bump_version.precedence("1.2.3+a"), bump_version.precedence("1.2.3+b"))

    def test_invalid_versions_are_rejected(self):
        for value in ("v1.0.0", "1.0", "01.0.0", ""):
            with self.assertRaises(ValueError, msg=value):
                bump_version.precedence(value)


class ModeAndPlistTests(unittest.TestCase):
    def test_mode_increments_stable_numeric_versions(self):
        self.assertEqual(bump_version.next_version("21.0.0", "patch"), "21.0.1")
        self.assertEqual(bump_version.next_version("21.0.0", "minor"), "21.1.0")
        self.assertEqual(bump_version.next_version("21.0.0", "major"), "22.0.0")
        with self.assertRaises(ValueError):
            bump_version.next_version("21.0.0-rc.1", "patch")

    def test_plist_version_round_trip_preserves_identity(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "Info.plist"
            path.write_bytes(plistlib.dumps({
                "CFBundleName": "document-parser", "CFBundleDisplayName": "document-parser",
                "CFBundleShortVersionString": "21.0.0", "CFBundleVersion": "21.0.0",
            }, sort_keys=False))
            self.assertEqual(bump_version.read_plist_version(path), "21.0.0")
            bump_version.write_plist_version(path, "21.0.1", "document-parser")
            info = plistlib.loads(path.read_bytes())
            self.assertEqual(info["CFBundleShortVersionString"], "21.0.1")
            self.assertEqual(info["CFBundleVersion"], "21.0.1")
            self.assertEqual(info["CFBundleName"], "document-parser")


class WriteVersionTests(unittest.TestCase):
    def test_rewrites_only_the_version_field(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "package.json"
            path.write_text(json.dumps(
                {"name": "x", "version": "0.1.0", "tool": {"build": "1"}}), encoding="utf-8")
            bump_version.write_version(path, "0.2.0")
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                json.dumps({"name": "x", "version": "0.2.0", "tool": {"build": "1"}},
                           indent=2, ensure_ascii=False) + "\n")

    def test_repository_manifests_round_trip_unchanged(self):
        # Bumping must not reformat the committed manifests.
        for name in bump_version.MANIFESTS:
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(text, json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    unittest.main()
