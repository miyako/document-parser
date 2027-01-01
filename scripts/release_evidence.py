#!/usr/bin/env python3
"""Bind the signed artifacts and both 4D host checks to the source commit."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from ci_config import ROOT, load_config
from sign_release import submission_uuid
from test_4d import _read_json, validate_status


def digest(path):
    if not path.is_file() or any(item.is_symlink() for item in (path, *path.parents)):
        raise ValueError(f"release asset is not a regular file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root, repository, tag, revision, report):
    root = Path(root).resolve()
    config = load_config(root, initialized=True, repository=repository, tag=tag)
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("a full source commit SHA is required")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()
    if head != revision:
        raise ValueError("checkout does not match the release source")
    contract = _read_json(root / "tests/host/contract.json")
    if (report.get("schema") != 1 or report.get("sourceSHA") != revision
            or report.get("version") != tag):
        raise ValueError("acceptance evidence does not match the source")
    validate_status(report.get("sourceHost"), contract, False)
    validate_status(report.get("compiledHost"), contract, True)
    name = config["repository"]
    expected = [name + ".zip", name + ".dmg", name + "-signing.json"]
    assets = report.get("assets")
    if not isinstance(assets, dict) or set(assets) != set(expected):
        raise ValueError("acceptance evidence must list exactly the signed assets")
    for asset in expected:
        if assets[asset] != digest(root / "dist" / asset):
            raise ValueError(f"release asset hash mismatch: {asset}")
    proof = _read_json(root / "dist" / (name + "-signing.json"))
    if (proof.get("schema") != 1 or proof.get("sourceSHA") != revision
            or proof.get("version") != tag or proof.get("releaseTag") != tag
            or proof.get("hostValidation") != "required-after-signing"
            or proof.get("unsignedCompileInputSHA256") != report.get("compileInputSHA256")
            or not re.fullmatch(r"[0-9a-f]{64}", report.get("compileInputSHA256", ""))
            or not re.fullmatch(r"[0-9a-f]{64}", proof.get("unsignedZIPHashSHA256", ""))):
        raise ValueError("signing proof does not match the accepted source and compile inputs")
    notary = proof.get("notarization")
    dmg = proof.get("dmg")
    archive = proof.get("zip")
    if (not isinstance(notary, dict) or notary.get("status") != "Accepted"
            or not isinstance(dmg, dict) or dmg.get("stapled") is not True
            or dmg.get("validated") is not True or dmg.get("sha256") != assets[name + ".dmg"]
            or not isinstance(archive, dict) or archive.get("sha256") != assets[name + ".zip"]
            or archive.get("stapled") is not False or archive.get("notarizedViaDMG") is not True
            or archive.get("origin") != "final-mounted-accepted-DMG"):
        raise ValueError("accepted notarization and final mounted DMG assets are required")
    submission_uuid(notary.get("submissionUUID"))
    signed = proof.get("signedFiles")
    required = {f"Contents/Resources/bin/macOS/{config['cli']}",
                "Contents/Libraries/lib4d-arm64.dylib"}
    if (not isinstance(signed, list) or not all(isinstance(item, dict)
            and item.get("verified") is True and isinstance(item.get("path"), str) for item in signed)):
        raise ValueError("verified signatures for the macOS CLI and 4D library are required")
    paths = [item["path"] for item in signed]
    if (len(paths) != len(set(paths)) or not required <= set(paths)
            or any(path != f"Contents/Resources/bin/macOS/{config['cli']}"
                   and (not path.startswith("Contents/Libraries/") or "\\" in path or ":" in path
                        or any(part in ("", ".", "..") for part in path.split("/")))
                   for path in paths)):
        raise ValueError("signing proof contains unexpected native file paths")
    return expected


def prepare(root, repository, tag, revision):
    root = Path(root).resolve()
    config = load_config(root, initialized=True, repository=repository, tag=tag)
    name = config["repository"]
    compile_status = _read_json(root / "build/compile-status.json")
    if compile_status.get("success") is not True or set(compile_status.get("targets", [])) != {
            "x86_64_generic", "arm64_macOS_lib"}:
        raise ValueError("both compiled component targets are required")
    assets = [name + ".zip", name + ".dmg", name + "-signing.json"]
    report = {
        "schema": 1, "sourceSHA": revision, "version": tag,
        "compileInputSHA256": compile_status.get("input_sha256"),
        "sourceHost": _read_json(root / "build/source-host-status.json"),
        "compiledHost": _read_json(root / "build/host-status.json"),
        "assets": {asset: digest(root / "dist" / asset) for asset in assets},
        "limitations": ["Intel macOS 4D host not tested", "Windows 4D host not tested"],
    }
    check(root, repository, tag, revision, report)
    path = root / "dist" / (name + ".acceptance.json")
    if any(item.is_symlink() for item in (path, *path.parents)):
        raise ValueError("acceptance evidence path must not traverse symlinks")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def verify(root, repository, tag, revision):
    root = Path(root).resolve()
    config = load_config(root, initialized=True, repository=repository, tag=tag)
    evidence = root / "dist" / (config["repository"] + ".acceptance.json")
    digest(evidence)
    expected = check(root, repository, tag, revision, _read_json(evidence))
    expected.append(evidence.name)
    if {path.name for path in evidence.parent.iterdir()} != set(expected):
        raise ValueError("release directory must contain exactly the accepted assets")
    return [evidence.parent / name for name in expected]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        print(prepare(args.root, args.repository, args.tag, args.sha))
    else:
        for path in verify(args.root, args.repository, args.tag, args.sha):
            print(path)


if __name__ == "__main__":
    main()
