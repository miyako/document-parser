#!/usr/bin/env python3
"""Fetch and verify the exact upstream executables used by this component."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TAG = "v0.1.2"
ASSETS = {
    "extract-macos-universal": (
        "3f346f769a2096b98a7498101a5ec4f41dadc19bdb5f99cd8cfaa3202d7dae4d",
        "macOS/extract",
    ),
    "extract-windows-x64.exe": (
        "7b6da4a3a1f788b8ba25616ef5f77f5bb2f432ff03bbf0ef61f2001317a2ca1b",
        "Windows/extract.exe",
    ),
}


def verify_installed(root=None):
    base = Path(ROOT if root is None else root) / "component/document-parser/Resources/bin"
    for name, (expected, destination) in ASSETS.items():
        path = base / destination
        if not path.is_file() or any(item.is_symlink() for item in (path, *path.parents)):
            raise ValueError(f"missing regular executable for {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            continue
        # The released Windows binary is the Authenticode-signed form of the
        # pinned upstream asset; accept it only with central evidence binding
        # the signed bytes back to that exact pin.
        if name == "extract-windows-x64.exe":
            from verify_signed_windows_artifact import component_evidence_digest
            component_evidence_digest(path)
            continue
        raise ValueError(f"SHA-256 mismatch for {name}")


def main():
    with tempfile.TemporaryDirectory() as temporary:
        subprocess.run(
            ["gh", "release", "download", TAG, "--repo", "miyako/extract-cli",
             "--dir", temporary, *sum((["--pattern", name] for name in ASSETS), [])],
            check=True,
        )
        for name, (digest, _) in ASSETS.items():
            path = Path(temporary) / name
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != digest:
                raise ValueError(f"SHA-256 mismatch for {name}: {actual}")
        root = ROOT / "component/document-parser/Resources/bin"
        for name, (_, destination) in ASSETS.items():
            target = root / destination
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(temporary) / name, target)
            target.chmod(0o755)
            print(f"Verified {name} -> {target.relative_to(ROOT)}")
        verify_installed()


if __name__ == "__main__":
    main()
