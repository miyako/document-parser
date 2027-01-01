"""Static delivery tests: synthetic binary headers never execute or use toolchains."""
import json
import plistlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import package_component
from compile_component import input_digest, output_digest


def synthetic_universal():
    result = bytearray(112)
    struct.pack_into(">II", result, 0, 0xCAFEBABE, 2)
    for index, cpu in enumerate((0x01000007, 0x0100000C)):
        offset = 48 + index * 32
        struct.pack_into(">IIIII", result, 8 + index * 20, cpu, 0, offset, 32, 0)
        struct.pack_into("<II", result, offset, 0xFEEDFACF, cpu)
    return bytes(result)


def synthetic_pe():
    result = bytearray(128)
    result[:2] = b"MZ"
    struct.pack_into("<I", result, 0x3C, 64)
    result[64:68] = b"PE\0\0"
    struct.pack_into("<H", result, 68, 0x8664)
    struct.pack_into("<H", result, 88, 0x20B)
    return bytes(result)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        # Disposable fixtures keep their scratch outside any git worktree so
        # build_provenance.commit() deterministically returns None, matching the
        # tests that patch commit to None for no-.git fixtures. System temp may
        # itself live under a symlink (macOS /var), so resolve it first.
        self.scratch = tempfile.TemporaryDirectory(prefix=".delivery-test-")
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name).resolve()
        self.config = {
            "schema": 1, "initialized": True, "repository": "example-component",
            "namespace": "Example", "cli": "example-cli", "language": "go",
            "feature": "greeting", "version": "0.1.0",
        }
        self.write_config()
        self.component = self.root / "component" / self.config["repository"]
        self.project = self.component / "Project" / "example-component.4DProject"
        self.project.parent.mkdir(parents=True)
        self.project.write_text("{}", encoding="utf-8")
        sources = self.project.parent / "Sources"
        sources.mkdir()
        (sources / "source.4dm").write_text("// excluded interpreted source\n", encoding="utf-8")
        for directory in ("Classes", "Methods"):
            (sources / directory).mkdir()
            (sources / directory / "excluded.4dm").write_text("// excluded\n", encoding="utf-8")
            (sources / directory / "metadata.json").write_text("{}", encoding="utf-8")
        (sources / "Classes/Greeting.4dm").write_text("// synthetic feature class\n")
        (self.root / "cli").mkdir()
        (self.root / "cli/main.go").write_text("// synthetic CLI source\n")
        for name in ("settings.4DSettings", "catalog.4DCatalog", "dependencies.json", "folders.json"):
            (sources / name).write_text("{}", encoding="utf-8")
        (sources / "settings.4DSettings").write_text('<preferences><com.4d><general component_classStore_name="Example"/></com.4d></preferences>')
        (sources / "catalog.4DCatalog").write_text('<base name="example-component"/>')
        compiled = self.project.parent / "DerivedData" / "CompiledCode"
        compiled.mkdir(parents=True)
        for name in ("classes.json", "map.json"):
            (compiled / name).write_text("{}", encoding="utf-8")
        for architecture in ("MX64", "IX64"):
            (compiled / (architecture + " 123")).write_bytes(b"synthetic compiled code")
        for name in ("methodAttributes.json", "formAttributes.json", "webservices.json", "excluded-cache.json"):
            (compiled.parent / name).write_text("{}", encoding="utf-8")
        libraries = self.component / "Libraries"
        libraries.mkdir()
        (libraries / "lib4d-arm64.dylib").write_bytes(b"static test compiled placeholder")
        (libraries / "lib4d-arm64.dylib").chmod(0o755)
        documentation = self.component / "Documentation" / "Classes"
        documentation.mkdir(parents=True)
        (documentation / "Example.md").write_text("Documentation\n", encoding="utf-8")
        self.mac = self.component / "Resources" / "bin" / "macOS" / "example-cli"
        self.windows = self.component / "Resources" / "bin" / "Windows" / "example-cli.exe"
        for path, content in ((self.mac, synthetic_universal()), (self.windows, synthetic_pe())):
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
        resources = self.component / "Resources"
        (resources / "licenses").mkdir()
        for language, name in package_component.RUNTIME_NOTICES.items():
            source = ROOT / ("cli" if json.loads((ROOT / "template.json").read_text())["initialized"] else "cli-starters/" + language) / "licenses" / name
            # Synthetic delivery tests may select an unrelated language after initialization.
            (resources / "licenses" / name).write_bytes(source.read_bytes() if source.is_file() else b"synthetic runtime notice")
        (resources / "logo.png").write_bytes(b"synthetic PNG fixture")
        (resources / "logo.svg").write_text("<svg/>", encoding="utf-8")
        (resources / "en.lproj").mkdir()
        (resources / "en.lproj" / "syntaxEN.json").write_text("{}", encoding="utf-8")
        (self.root / "LICENSE").write_text("test license\n", encoding="utf-8")
        self.marker = self.root / "build" / "compile-status.json"
        self.marker.parent.mkdir()
        self.status = {
            "success": True, "targets": ["x86_64_generic", "arm64_macOS_lib"],
            "project": self.project.relative_to(self.root).as_posix(),
        }
        self.write_status()

    def write_config(self):
        (self.root / "template.json").write_text(json.dumps(self.config), encoding="utf-8")
        (self.root / "package.json").write_text(
            json.dumps({"name": self.config["repository"], "version": self.config["version"]}), encoding="utf-8")
        (self.root / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleDisplayName": self.config["repository"],
            "CFBundleName": self.config["repository"],
            "CFBundleShortVersionString": self.config["version"],
            "CFBundleVersion": self.config["version"],
        }, sort_keys=False))

    def write_status(self):
        self.status["input_sha256"] = input_digest(self.root)
        self.status["output_sha256"] = output_digest(self.component)
        self.marker.write_text(json.dumps(self.status), encoding="utf-8")

    def package(self, **options):
        return package_component.package(
            self.root, repository="owner/example-component", tag="0.1.0", **options)
