#!/usr/bin/env python3
"""Exercise the verified prebuilt CLI on the current native platform."""
from pathlib import Path
import platform
import subprocess

from fetch_extract import verify_installed

ROOT = Path(__file__).resolve().parents[1]


def main():
    verify_installed()
    system = platform.system()
    if system == "Darwin":
        executable = ROOT / "component/document-parser/Resources/bin/macOS/extract"
    elif system == "Windows":
        executable = ROOT / "component/document-parser/Resources/bin/Windows/extract.exe"
    else:
        raise ValueError(f"unsupported test platform: {system}")
    version = subprocess.run([str(executable), "--version"], check=True,
                             capture_output=True, text=True, encoding="utf-8")
    if version.stdout.strip() != "extract 0.1.2":
        raise ValueError("unexpected extract version")
    output = subprocess.run(
        [str(executable), "--to", "md", str(ROOT / "tests/host/fixtures/report.pdf")],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    if "Quarterly Report" not in output.stdout:
        raise ValueError("PDF conversion did not produce the expected text")
    print(f"Native CLI smoke passed on {system} {platform.machine()}")


if __name__ == "__main__":
    main()
