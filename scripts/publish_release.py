#!/usr/bin/env python3
"""Publish only the exact signed and accepted assets from this workflow run."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from ci_config import ROOT
from release_evidence import digest, verify
from release_ref import create_tag, require_main, verify as verify_tag


def publish(root, repository, tag, revision):
    root = Path(root).resolve()
    require_main()
    assets = verify(root, repository, tag, revision)
    create_tag(root, repository, tag, revision)
    subprocess.run(
        ["gh", "release", "create", tag, *(str(path) for path in assets),
         "--repo", repository, "--verify-tag", "--title", tag, "--notes",
         "Compiled 4D component with pinned extract-cli. The macOS executables "
         "and libraries are Developer ID signed; the DMG is notarized and "
         "stapled and the ZIP is repacked from it. Windows and Intel macOS "
         "4D host execution have not been verified."],
        cwd=root, check=True,
    )
    verify_tag(root, tag, revision)
    remote = subprocess.run(
        ["git", "ls-remote", "--exit-code", "origin", "refs/tags/" + tag],
        cwd=root, check=True, capture_output=True, text=True,
    )
    if remote.stdout.strip() != revision + "\trefs/tags/" + tag:
        raise ValueError("published release tag no longer points to the accepted commit")
    with tempfile.TemporaryDirectory() as temporary:
        subprocess.run(["gh", "release", "download", tag, "--repo", repository,
                        "--dir", temporary], cwd=root, check=True)
        downloaded = Path(temporary)
        if {path.name for path in downloaded.iterdir()} != {path.name for path in assets}:
            raise ValueError("published release has unexpected or missing assets")
        for asset in assets:
            if digest(downloaded / asset.name) != digest(asset):
                raise ValueError(f"published download differs from accepted asset: {asset.name}")
    print("Published release assets match the accepted downloads.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    publish(args.root, args.repository, args.tag, args.sha)


if __name__ == "__main__":
    main()
