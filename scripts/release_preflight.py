#!/usr/bin/env python3
"""Validate the selected source and resolve the version before release work."""
import os
from pathlib import Path
import re
import subprocess

from ci_config import ROOT, load_config
from release_ref import available, require_main


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    revision = os.environ["GITHUB_SHA"]
    publish = os.environ["PUBLISH"]
    if publish not in {"true", "false"} or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid dispatch input or source commit")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                            cwd=ROOT, check=True, capture_output=True, text=True).stdout
    if head != revision or status:
        raise ValueError("release checkout must be clean and match the dispatch commit")
    tag = load_config(ROOT, initialized=True, repository=repository)["version"]
    if publish == "true":
        require_main()
        available(ROOT, repository, tag)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write("tag=" + tag + "\n")
    print("Validated source", revision, "and version", tag)


if __name__ == "__main__":
    main()
