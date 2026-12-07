#!/usr/bin/env python3
"""Set a greater release version in template.json and package.json.

Run from a manual dispatch on main so the checked-out tree carries the new
version; the caller commits and pushes it. Refuses a version that is not an
increase or that would collide with an existing tag or GitHub release.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from ci_config import ROOT, SEMVER, load_config
from release_ref import available, require_main, validate_tag


CORE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", re.ASCII)
MANIFESTS = ("template.json", "package.json")


def precedence(version):
    """Order versions by SemVer 2.0.0 precedence, ignoring build metadata."""
    if not isinstance(version, str) or not re.fullmatch(SEMVER, version, flags=re.ASCII):
        raise ValueError("version must be prefix-free SemVer")
    core, _, prerelease = version.split("+", 1)[0].partition("-")
    match = CORE.fullmatch(core)
    if not match:
        raise ValueError("version must be prefix-free SemVer")
    numbers = tuple(int(part) for part in match.groups())
    if not prerelease:
        return (numbers, True, ())
    identifiers = tuple((0, int(part), "") if part.isdigit() else (1, 0, part)
                        for part in prerelease.split("."))
    return (numbers, False, identifiers)


def write_version(path, version):
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    config["version"] = version
    Path(path).write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def bump(root, repository, version, env=None):
    require_main(env)
    version = validate_tag(version)
    config = load_config(root, initialized=True, repository=repository)
    if precedence(version) <= precedence(config["version"]):
        raise ValueError("new version must be greater than " + config["version"])
    for name in MANIFESTS:
        write_version(Path(root) / name, version)
    # Re-validate the rewritten tree, then fail closed on an existing release.
    load_config(root, initialized=True, repository=repository, tag=version)
    available(root, repository, version)
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repository", help="actual owner/name; defaults to GITHUB_REPOSITORY")
    parser.add_argument("--version", required=True, help="prefix-free SemVer greater than the current version")
    args = parser.parse_args()
    repository = args.repository or os.environ.get("GITHUB_REPOSITORY")
    if not repository:
        parser.exit(2, "bump_version: GITHUB_REPOSITORY or --repository is required\n")
    try:
        version = bump(args.root, repository, args.version)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"version bump failed: {error}\n")
    print("Version set to", version)


if __name__ == "__main__":
    main()
