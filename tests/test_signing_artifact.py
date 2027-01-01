import hashlib
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_extract  # noqa: E402
import verify_signed_windows_artifact as signing  # noqa: E402

CENTRAL_SHA = "64b109de5473650452815bffe045dc2006abfaf4"


def make_pe(marker):
    data = bytearray(128)
    data[:2] = b"MZ"
    data[60:64] = (64).to_bytes(4, "little")
    data[64:68] = b"PE\0\0"
    data[68:70] = (0x8664).to_bytes(2, "little")
    data[88:90] = (0x20B).to_bytes(2, "little")
    data[90:90 + len(marker)] = marker
    return bytes(data)


class ReleaseWorkflowWiringTests(unittest.TestCase):
    def test_single_plist_driven_bump_and_release_dispatch(self):
        contents = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("mode:", contents)
        self.assertIn("default: patch", contents)
        self.assertNotIn("inputs.publish", contents)
        self.assertIn("scripts/bump_version.py --mode", contents)
        self.assertIn("git push origin HEAD:main", contents)
        self.assertNotIn("needs.native.outputs", contents)
        self.assertFalse((ROOT / ".github/workflows/bump-version.yml").exists())

    def test_signed_artifact_is_downloaded_by_artifact_id(self):
        contents = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        step = re.search(
            r"(?m)^      - name: Download the central signed Windows artifact\n"
            r"((?:        .*\n|\n)*)",
            contents,
        )
        self.assertIsNotNone(step, "Missing signed artifact download step in release.yml")
        self.assertIn(
            "artifact-ids: ${{ needs.sign-windows.outputs.signed-artifact-id }}",
            step.group(1),
        )
        self.assertIn("path: .windows-signed\n", step.group(1))
        self.assertIn("merge-multiple: true\n", step.group(1))

    def test_central_signing_call_is_pinned_and_oidc_enabled(self):
        contents = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        job = re.search(
            r"(?m)^  sign-windows:\n((?:    .*\n|\n)*)^  build:\n", contents)
        self.assertIsNotNone(job, "Missing sign-windows job in release.yml")
        self.assertIn(
            "uses: miyako/4d-windows-signing/.github/workflows/sign-windows.yml@"
            + CENTRAL_SHA,
            job.group(1),
        )
        self.assertIn("id-token: write\n", job.group(1))
        self.assertIn("unsigned-artifact-id: ${{ needs.windows-unsigned.outputs.artifact-id }}",
                      job.group(1))

    def test_upstream_pin_matches_fetch_extract(self):
        self.assertEqual(
            signing.UPSTREAM_PIN,
            fetch_extract.ASSETS["extract-windows-x64.exe"][0],
        )


class VerifySignedWindowsArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "artifact"
        (self.root / "original").mkdir(parents=True)
        (self.root / "signed").mkdir()
        self.original = make_pe(b"unsigned")
        self.signed = make_pe(b"signed")
        (self.root / "original/extract.exe").write_bytes(self.original)
        (self.root / "signed/extract.exe").write_bytes(self.signed)
        self.run_id = "12345"
        self.attempt = "2"
        self.commit = "a" * 40
        self.unsigned_artifact_id = "67890"
        self.unsigned_digest = "1" * 64
        self.signed_artifact_id = "98765"
        self.signed_digest = "2" * 64
        self.expected = {
            "run_id": self.run_id,
            "run_attempt": self.attempt,
            "head_sha": self.commit,
            "artifact_id": self.signed_artifact_id,
            "artifact_digest": f"sha256:{self.signed_digest}",
            "unsigned_artifact_id": self.unsigned_artifact_id,
            "unsigned_artifact_digest": f"sha256:{self.unsigned_digest}",
        }
        # The artifact-level checks are generic; bind the fixture's unsigned
        # bytes to the pin exactly as the central service does for the real
        # pinned upstream asset.
        patcher = patch.object(signing, "UPSTREAM_PIN",
                               hashlib.sha256(self.original).hexdigest())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.evidence = {
            "schema_version": 1,
            "source": {
                "repository": signing.REPOSITORY,
                "repository_id": signing.REPOSITORY_ID,
                "owner_id": signing.OWNER_ID,
                "workflow_ref": signing.CALLER_WORKFLOW,
                "service_workflow_ref": signing.CENTRAL_WORKFLOW,
                "ref": "refs/heads/main",
                "event": "workflow_dispatch",
                "commit": self.commit,
                "run_id": self.run_id,
                "run_attempt": self.attempt,
                "artifact_id": self.unsigned_artifact_id,
                "artifact_sha256": f"sha256:{self.unsigned_digest}",
                "policy_ref": signing.CENTRAL_POLICY,
                "policy_sha": "b" * 40,
            },
            "files": [
                {
                    "path": "extract.exe",
                    "original_sha256": hashlib.sha256(self.original).hexdigest(),
                    "signed_sha256": hashlib.sha256(self.signed).hexdigest(),
                    "signature": {
                        "valid": True,
                        "timestamped": True,
                        "subject": signing.PUBLISHER_SUBJECT,
                        "profile_eku": signing.PROFILE_EKU,
                        "signer_root_sha256": signing.SIGNER_ROOT_SHA256,
                        "timestamp_root_sha256": signing.TIMESTAMP_ROOT_SHA256,
                    },
                }
            ],
        }
        (self.root / "evidence.json").write_text(json.dumps(self.evidence), encoding="utf-8")

    def write_evidence(self):
        (self.root / "evidence.json").write_text(json.dumps(self.evidence), encoding="utf-8")

    def test_accepts_exact_central_evidence_and_file_layout(self):
        result = signing._verify_artifact_files(self.root, self.expected)
        self.assertEqual(result["files"][0]["signed_sha256"],
                         hashlib.sha256(self.signed).hexdigest())

    def test_rejects_unexpected_artifact_files(self):
        (self.root / "unexpected.txt").write_text("unexpected", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unexpected file layout"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_malformed_evidence_structure(self):
        malformed = {"schema_version": 1, "source": [], "files": []}
        (self.root / "evidence.json").write_text(json.dumps(malformed), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "source metadata is malformed"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_original_bytes_not_matching_the_upstream_pin(self):
        self.evidence["files"][0]["original_sha256"] = "3" * 64
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "failed verification"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_unsigned_bytes_disguised_as_signed(self):
        (self.root / "signed/extract.exe").write_bytes(self.original)
        self.evidence["files"][0]["signed_sha256"] = hashlib.sha256(self.original).hexdigest()
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "failed verification"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_non_x64_pe(self):
        non_x64 = bytearray(self.signed)
        non_x64[68:70] = (0x14C).to_bytes(2, "little")
        (self.root / "signed/extract.exe").write_bytes(non_x64)
        self.evidence["files"][0]["signed_sha256"] = hashlib.sha256(non_x64).hexdigest()
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "failed verification"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_wrong_publisher_evidence(self):
        self.evidence["files"][0]["signature"]["subject"] = "CN=Unexpected Publisher"
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "failed verification"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_wrong_unsigned_artifact_digest(self):
        self.evidence["source"]["artifact_sha256"] = "f" * 64
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "caller, run, policy or unsigned artifact"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_wrong_reusable_workflow_sha(self):
        self.evidence["source"]["service_workflow_ref"] = (
            "miyako/4d-windows-signing/.github/workflows/sign-windows.yml@"
            + "845f6be0e752fafe56e6e869b361bfc028e52ace"
        )
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "caller, run, policy or unsigned artifact"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_wrong_caller_workflow(self):
        self.evidence["source"]["workflow_ref"] = (
            "miyako/document-parser/.github/workflows/other.yml@refs/heads/main"
        )
        self.write_evidence()
        with self.assertRaisesRegex(ValueError, "caller, run, policy or unsigned artifact"):
            signing._verify_artifact_files(self.root, self.expected)

    def test_rejects_wrong_run_metadata(self):
        run = {
            "id": int(self.run_id),
            "run_attempt": int(self.attempt),
            "event": "workflow_dispatch",
            "path": ".github/workflows/release.yml",
            "head_branch": "main",
            "head_sha": self.commit,
            "repository": {"id": int(signing.REPOSITORY_ID)},
        }
        signing._verify_run(run, self.expected)
        run["path"] = ".github/workflows/windows-signing.yml"
        with self.assertRaisesRegex(ValueError, "expected manual main"):
            signing._verify_run(run, self.expected)

    def test_rejects_wrong_signed_artifact_digest(self):
        artifact = {
            "id": int(self.signed_artifact_id),
            "expired": False,
            "name": f"windows-signed-{self.run_id}-{self.attempt}",
            "digest": f"sha256:{self.signed_digest}",
            "workflow_run": {
                "id": int(self.run_id),
                "head_sha": self.commit,
                "repository_id": int(signing.REPOSITORY_ID),
            },
        }
        signing._verify_artifact_metadata(artifact, self.expected)
        artifact["digest"] = "sha256:" + "f" * 64
        with self.assertRaisesRegex(ValueError, "metadata"):
            signing._verify_artifact_metadata(artifact, self.expected)

    def environment(self):
        return {
            "GITHUB_RUN_ID": self.run_id,
            "GITHUB_RUN_ATTEMPT": self.attempt,
            "GITHUB_SHA": self.commit,
            "SIGNED_ARTIFACT_ID": self.signed_artifact_id,
            "SIGNED_ARTIFACT_DIGEST": f"sha256:{self.signed_digest}",
            "UNSIGNED_ARTIFACT_ID": self.unsigned_artifact_id,
            "UNSIGNED_ARTIFACT_DIGEST": f"sha256:{self.unsigned_digest}",
            "GITHUB_REPOSITORY": signing.REPOSITORY,
            "GITHUB_WORKFLOW_REF": signing.CALLER_WORKFLOW,
            "GH_TOKEN": "test-token",
            "GITHUB_API_URL": "https://api.github.com",
        }

    def test_main_fails_closed_when_github_api_lookup_fails(self):
        with patch.dict(os.environ, self.environment(), clear=False), patch.object(
            signing, "_get_json", side_effect=OSError("API unavailable")
        ), patch.object(sys, "argv", ["verify_signed_windows_artifact.py", str(self.root)]):
            self.assertEqual(signing.main(), 1)

    def test_main_verifies_run_artifact_and_signed_files(self):
        run = {
            "id": int(self.run_id),
            "run_attempt": int(self.attempt),
            "event": "workflow_dispatch",
            "path": ".github/workflows/release.yml",
            "head_branch": "main",
            "head_sha": self.commit,
            "repository": {"id": int(signing.REPOSITORY_ID)},
        }
        artifact = {
            "id": int(self.signed_artifact_id),
            "expired": False,
            "name": f"windows-signed-{self.run_id}-{self.attempt}",
            "digest": f"sha256:{self.signed_digest}",
            "workflow_run": {
                "id": int(self.run_id),
                "head_sha": self.commit,
                "repository_id": int(signing.REPOSITORY_ID),
            },
        }
        with patch.dict(os.environ, self.environment(), clear=False), patch.object(
            signing, "_get_json", side_effect=[run, artifact]
        ), patch.object(sys, "argv", ["verify_signed_windows_artifact.py", str(self.root)]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(signing.main(), 0)


class StagedSignedExecutableTests(unittest.TestCase):
    """fetch_extract.verify_installed accepts only the pinned or evidence-bound exe."""

    def setUp(self):
        # verify_installed rejects symlinked parent directories, and macOS
        # temp roots resolve through the /var -> /private/var symlink; keep
        # the fixture inside the gitignored build/ tree of a real workspace.
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="signing-test-", dir=scratch))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.unsigned = make_pe(b"unsigned")
        self.signed = make_pe(b"signed")
        self.unsigned_hash = hashlib.sha256(self.unsigned).hexdigest()
        self.signed_hash = hashlib.sha256(self.signed).hexdigest()
        self.assets = {
            "extract-macos-universal": (hashlib.sha256(b"mac").hexdigest(), "macOS/extract"),
            "extract-windows-x64.exe": (self.unsigned_hash, "Windows/extract.exe"),
        }
        patchers = [
            patch.object(fetch_extract, "ROOT", self.root),
            patch.object(fetch_extract, "ASSETS", self.assets),
            patch.object(signing, "UPSTREAM_PIN", self.unsigned_hash),
        ]
        for item in patchers:
            item.start()
            self.addCleanup(item.stop)
        self.windows = (self.root / "component/document-parser/Resources/bin/Windows/extract.exe")
        self.windows.parent.mkdir(parents=True)
        (self.root / "component/document-parser/Resources/bin/macOS").mkdir()
        (self.root / "component/document-parser/Resources/bin/macOS/extract").write_bytes(b"mac")

    def evidence(self):
        return {
            "schema_version": 1,
            "source": {
                "repository": signing.REPOSITORY,
                "repository_id": signing.REPOSITORY_ID,
                "owner_id": signing.OWNER_ID,
                "workflow_ref": signing.CALLER_WORKFLOW,
                "service_workflow_ref": signing.CENTRAL_WORKFLOW,
                "ref": "refs/heads/main",
                "event": "workflow_dispatch",
                "policy_ref": signing.CENTRAL_POLICY,
                "policy_sha": "b" * 40,
            },
            "files": [
                {
                    "path": "extract.exe",
                    "original_sha256": self.unsigned_hash,
                    "signed_sha256": self.signed_hash,
                    "signature": {
                        "valid": True,
                        "timestamped": True,
                        "subject": signing.PUBLISHER_SUBJECT,
                        "profile_eku": signing.PROFILE_EKU,
                        "signer_root_sha256": signing.SIGNER_ROOT_SHA256,
                        "timestamp_root_sha256": signing.TIMESTAMP_ROOT_SHA256,
                    },
                }
            ],
        }

    def test_pinned_unsigned_binaries_are_accepted(self):
        self.windows.write_bytes(self.unsigned)
        fetch_extract.verify_installed()

    def test_signed_executable_is_accepted_with_binding_evidence(self):
        self.windows.write_bytes(self.signed)
        Path(str(self.windows) + ".signing-evidence.json").write_text(
            json.dumps(self.evidence()), encoding="utf-8")
        self.assertEqual(
            signing.component_evidence_digest(self.windows),
            self.signed_hash,
        )
        fetch_extract.verify_installed()

    def test_signed_executable_without_evidence_is_rejected(self):
        self.windows.write_bytes(self.signed)
        with self.assertRaisesRegex(ValueError, "signing evidence"):
            fetch_extract.verify_installed()
        self.assertTrue(self.windows.is_file())

    def test_tampered_signed_executable_is_rejected(self):
        self.windows.write_bytes(make_pe(b"tampered"))
        Path(str(self.windows) + ".signing-evidence.json").write_text(
            json.dumps(self.evidence()), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "failed verification"):
            fetch_extract.verify_installed()

    def test_evidence_with_wrong_subject_is_rejected(self):
        self.windows.write_bytes(self.signed)
        evidence = self.evidence()
        evidence["files"][0]["signature"]["subject"] = "CN=Unexpected Publisher"
        Path(str(self.windows) + ".signing-evidence.json").write_text(
            json.dumps(evidence), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "failed verification"):
            fetch_extract.verify_installed()

    def test_evidence_not_binding_the_upstream_pin_is_rejected(self):
        self.windows.write_bytes(self.signed)
        evidence = self.evidence()
        evidence["files"][0]["original_sha256"] = "3" * 64
        Path(str(self.windows) + ".signing-evidence.json").write_text(
            json.dumps(evidence), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "failed verification"):
            fetch_extract.verify_installed()

    def test_evidence_with_wrong_service_identity_is_rejected(self):
        self.windows.write_bytes(self.signed)
        evidence = self.evidence()
        evidence["source"]["repository"] = "miyako/other"
        Path(str(self.windows) + ".signing-evidence.json").write_text(
            json.dumps(evidence), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "approved central service"):
            fetch_extract.verify_installed()

    def test_unexpected_macOS_mismatch_still_fails_closed(self):
        self.windows.write_bytes(self.unsigned)
        (self.root / "component/document-parser/Resources/bin/macOS/extract").write_bytes(b"evil")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch for extract-macos-universal"):
            fetch_extract.verify_installed()


if __name__ == "__main__":
    unittest.main()
