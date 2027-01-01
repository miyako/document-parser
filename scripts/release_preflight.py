#!/usr/bin/env python3
"""Validate the prepared source and resolve its plist-driven release version."""
import os
from pathlib import Path
import re
import subprocess

from ci_config import ROOT, load_config
from release_ref import available, require_main


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    revision = os.environ.get("RELEASE_SHA") or os.environ["GITHUB_SHA"]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid prepared source commit")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                            cwd=ROOT, check=True, capture_output=True, text=True).stdout
    if head != revision or status:
        raise ValueError("release checkout must be clean and match the prepared commit")
    config = load_config(ROOT, initialized=True, repository=repository)
    tag = os.environ.get("RELEASE_TAG") or config["version"]
    if tag != config["version"]:
        raise ValueError("release tag does not match the synchronized Info.plist version")
    # This dispatch always publishes after acceptance; there is no candidate-only
    # or publish=false mode that could bypass the collision and ancestry gates.
    require_main()
    available(ROOT, repository, tag)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write("tag=" + tag + "\n")
    print("Validated prepared source", revision, "and version", tag)


if __name__ == "__main__":
    main()
