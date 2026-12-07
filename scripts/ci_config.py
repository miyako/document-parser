"""Validate the component metadata used by the package builder."""
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def load_config(root=ROOT, *, initialized=False, repository=None, tag=None):
    root = Path(root)
    config = json.loads((root / "template.json").read_text(encoding="utf-8"))
    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    name = config.get("repository", "")
    namespace = config.get("namespace", "")
    cli = config.get("cli", "")
    version = config.get("version", "")
    if config.get("schema") != 1 or config.get("initialized") is not True:
        raise ValueError("component configuration is not initialized")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name):
        raise ValueError("invalid repository name")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", namespace):
        raise ValueError("invalid component namespace")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", cli):
        raise ValueError("invalid CLI name")
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        raise ValueError("version must be prefix-free stable SemVer")
    if package.get("name") != name or package.get("version") != version:
        raise ValueError("package and component metadata do not match")
    if config.get("language") != "cpp":
        raise ValueError("unexpected CLI language")
    if repository is not None and not re.fullmatch(r"[^/\s]+/" + re.escape(name), repository):
        raise ValueError("actual repository does not match component metadata")
    if tag is not None and tag != version:
        raise ValueError("release tag must match the component version")
    project = root / "component" / name / "Project"
    if not (project / (name + ".4DProject")).is_file():
        raise ValueError("component project is missing")
    settings = ET.parse(project / "Sources/settings.4DSettings")
    general = settings.find(".//general")
    catalog = ET.parse(project / "Sources/catalog.4DCatalog")
    if general is None or general.get("component_classStore_name") != namespace:
        raise ValueError("component namespace does not match configuration")
    if catalog.getroot().get("name") != name:
        raise ValueError("component catalog does not match configuration")
    if not (project / "Sources/Classes/DocumentParser.4dm").is_file():
        raise ValueError("public component class is missing")
    return config
