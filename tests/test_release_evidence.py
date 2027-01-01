import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish_release
import release_evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        (self.root / "dist").mkdir()
        (self.root / "tests/host").mkdir(parents=True)
        (self.root / "tests/host/contract.json").write_text("{}")
        self.name = "document-parser"
        self.sha = "a" * 40
        self.config = {"repository": self.name, "cli": "extract"}
        self.input_hash = "b" * 64
        self.zip = self.write_asset(self.name + ".zip", b"signed zip")
        self.dmg = self.write_asset(self.name + ".dmg", b"stapled dmg")
        proof = {
            "schema": 1, "sourceSHA": self.sha, "version": "0.1.0", "releaseTag": "0.1.0",
            "hostValidation": "required-after-signing", "unsignedCompileInputSHA256": self.input_hash,
            "unsignedZIPHashSHA256": "c" * 64,
            "notarization": {"status": "Accepted", "submissionUUID": "12345678-1234-4321-8765-123456789abc"},
            "dmg": {"stapled": True, "validated": True, "sha256": self.dmg},
            "zip": {"sha256": self.zip, "stapled": False, "notarizedViaDMG": True,
                    "origin": "final-mounted-accepted-DMG"},
            "signedFiles": [{"path": "Contents/Resources/bin/macOS/extract", "verified": True},
                            {"path": "Contents/Libraries/lib4d-arm64.dylib", "verified": True}],
        }
        proof_hash = self.write_asset(self.name + "-signing.json", json.dumps(proof).encode())
        self.report = {"schema": 1, "sourceSHA": self.sha, "version": "0.1.0",
                       "compileInputSHA256": self.input_hash, "sourceHost": {}, "compiledHost": {},
                       "assets": {self.name + ".zip": self.zip, self.name + ".dmg": self.dmg,
                                  self.name + "-signing.json": proof_hash}}
        self.evidence = self.root / "dist" / (self.name + ".acceptance.json")
        self.evidence.write_text(json.dumps(self.report))
        self.config_patch = mock.patch.object(release_evidence, "load_config", return_value=self.config)
        self.git_patch = mock.patch.object(release_evidence.subprocess, "run",
                                           return_value=subprocess.CompletedProcess([], 0, self.sha + "\n"))
        self.host_patch = mock.patch.object(release_evidence, "validate_status")
        for patch in (self.config_patch, self.git_patch, self.host_patch):
            started = patch.start()
            if patch is self.host_patch:
                self.host_mock = started
            self.addCleanup(patch.stop)

    def write_asset(self, name, data):
        (self.root / "dist" / name).write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def verify(self):
        return release_evidence.verify(self.root, "miyako/document-parser", "0.1.0", self.sha)

    def test_accepts_only_matching_signed_artifacts_and_host_reports(self):
        self.assertEqual(len(self.verify()), 4)
        self.assertEqual([call.args[2] for call in self.host_mock.mock_calls], [False, True])
        (self.root / "dist" / (self.name + ".zip")).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "asset hash mismatch"):
            self.verify()

    def test_rejects_replaced_proof_even_if_its_asset_hash_is_updated(self):
        path = self.root / "dist" / (self.name + "-signing.json")
        proof = json.loads(path.read_text())
        proof["notarization"]["status"] = "Invalid"
        self.report["assets"][path.name] = self.write_asset(path.name, json.dumps(proof).encode())
        self.evidence.write_text(json.dumps(self.report))
        with self.assertRaisesRegex(ValueError, "accepted notarization"):
            self.verify()

    def test_publication_never_creates_tag_before_acceptance(self):
        with mock.patch.object(publish_release, "require_main"), \
             mock.patch.object(publish_release, "verify", side_effect=ValueError("not accepted")), \
             mock.patch.object(publish_release, "create_tag") as create_tag:
            with self.assertRaisesRegex(ValueError, "not accepted"):
                publish_release.publish(self.root, "miyako/document-parser", "0.1.0", self.sha)
            create_tag.assert_not_called()


if __name__ == "__main__":
    unittest.main()
