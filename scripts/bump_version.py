#!/usr/bin/env python3
"""Set a synchronized release version in the root plist and JSON manifests.

The root Info.plist is the authoritative component version. A mode bump increments
its stable numeric version; an explicit --version remains available for local
review tooling. Both forms update Info.plist, template.json and package.json and
refuse an existing tag or GitHub release before the caller commits anything.
"""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re

from ci_config import ROOT, SEMVER, load_config
from release_ref import available, require_main, validate_tag


CORE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", re.ASCII)
MANIFESTS = ("template.json", "package.json")
PLIST = "Info.plist"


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


def next_version(version, mode):
    """Increment a stable numeric component version by patch/minor/major."""
    if mode not in {"patch", "minor", "major"}:
        raise ValueError("mode must be patch, minor or major")
    if not isinstance(version, str) or not CORE.fullmatch(version):
        raise ValueError("mode bump requires a stable numeric major.minor.patch version")
    major, minor, patch = map(int, version.split("."))
    if mode == "major":
        return f"{major + 1}.0.0"
    if mode == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def write_version(path, version):
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    config["version"] = version
    Path(path).write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_plist_version(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("root Info.plist must be a regular file")
    info = plistlib.loads(path.read_bytes())
    if not isinstance(info, dict):
        raise ValueError("Info.plist must contain a dictionary")
    version = info.get("CFBundleShortVersionString")
    if version != info.get("CFBundleVersion"):
        raise ValueError("Info.plist version keys must match")
    validate_tag(version)
    return version


def write_plist_version(path, version, name=None):
    path = Path(path)
    info = plistlib.loads(path.read_bytes())
    info["CFBundleShortVersionString"] = version
    info["CFBundleVersion"] = version
    if name is not None:
        info["CFBundleDisplayName"] = name
        info["CFBundleName"] = name
    path.write_bytes(plistlib.dumps(info, sort_keys=False))


def bump(root, repository, version=None, mode=None, env=None):
    require_main(env)
    if (version is None) == (mode is None):
        raise ValueError("select exactly one of version or mode")
    config = load_config(root, initialized=True, repository=repository)
    current = read_plist_version(Path(root) / PLIST)
    if config["version"] != current:
        raise ValueError("Info.plist and template.json versions must match")
    if mode is not None:
        version = next_version(current, mode)
    version = validate_tag(version)
    if precedence(version) <= precedence(current):
        raise ValueError("new version must be greater than " + current)
    for name in MANIFESTS:
        write_version(Path(root) / name, version)
    write_plist_version(Path(root) / PLIST, version, config["repository"])
    # Re-validate the rewritten tree, then fail closed on an existing release.
    load_config(root, initialized=True, repository=repository, tag=version)
    available(root, repository, version)
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repository", help="actual owner/name; defaults to GITHUB_REPOSITORY")
    parser.add_argument("--version", help="explicit prefix-free SemVer greater than the current version")
    parser.add_argument("--mode", choices=("patch", "minor", "major"),
                        help="increment the authoritative Info.plist version")
    args = parser.parse_args()
    repository = args.repository or os.environ.get("GITHUB_REPOSITORY")
    if not repository:
        parser.exit(2, "bump_version: GITHUB_REPOSITORY or --repository is required\n")
    try:
        version = bump(args.root, repository, version=args.version, mode=args.mode)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"version bump failed: {error}\n")
    print("Version set to", version)


if __name__ == "__main__":
    main()
