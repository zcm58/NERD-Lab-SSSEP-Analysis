"""Prepare a checkout-local PyCharm run configuration for SSSEP."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
from xml.etree import ElementTree as ET


RUN_NAME = "SSSEP"
MODULE_NAME = "NERD-Lab-SSSEP-Analysis"
PROFILE_PATTERN = re.compile(r"PyCharm(?:CE)?(\d{4})\.(\d+)(?:\.(\d+))?")


def find_profile() -> Path | None:
    override = os.environ.get("SSSEP_PYCHARM_CONFIG")
    if override:
        profile = Path(override)
        if not profile.is_absolute() or not profile.is_dir():
            raise ValueError("SSSEP_PYCHARM_CONFIG must name an existing absolute directory.")
        return profile

    if not (appdata := os.environ.get("APPDATA")):
        return None
    profiles = Path(appdata) / "JetBrains"
    names = {path.name for path in profiles.glob("PyCharm*") if path.is_dir()}
    install_dirs = []
    if program_files := os.environ.get("ProgramFiles"):
        install_dirs.append(Path(program_files) / "JetBrains")
    if local := os.environ.get("LOCALAPPDATA"):
        install_dirs.extend(Path(local) / folder for folder in (
            "Programs", "Programs/JetBrains", "JetBrains/Toolbox/apps",
        ))
    for directory in install_dirs:
        for info in directory.glob("PyCharm*/product-info.json"):
            try:
                product = json.loads(info.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(product, dict) and isinstance(product.get("dataDirectoryName"), str):
                names.add(product["dataDirectoryName"])
    versions = [
        (tuple(int(part or 0) for part in match.groups()), name)
        for name in names if (match := PROFILE_PATTERN.fullmatch(name))
    ]
    return profiles / max(versions)[1] if versions else None


class SettingsFile:
    """Edit one JetBrains XML file without discarding unrelated entries."""

    def __init__(self, root: Path, path: Path, tag: str, **attributes: str) -> None:
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Unexpected PyCharm settings path: {path}")
        self.path = path
        self.previous_bytes = path.read_bytes() if path.exists() else None
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        if self.previous_bytes is None:
            self.tree = ET.Element(tag, attributes)
        else:
            self.tree = ET.fromstring(self.previous_bytes, parser)
            if self.tree.tag != tag:
                raise ValueError(f"Unrecognized PyCharm settings in {path}")
        self.previous_tree = ET.tostring(self.tree)

    def save(self) -> None:
        if self.previous_bytes is not None and ET.tostring(self.tree) == self.previous_tree:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        current = self.path.read_bytes() if self.path.exists() else None
        if current != self.previous_bytes:
            raise ValueError(f"PyCharm settings changed during setup: {self.path}")
        ET.indent(self.tree, space="  ")
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(ET.tostring(self.tree, encoding="utf-8", xml_declaration=True) + b"\n")
        try:
            if self.previous_bytes is not None:
                backup = self.path.with_name(f"{self.path.name}.sssep-{uuid4().hex}.bak")
                backup.write_bytes(self.previous_bytes)
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)


def component(tree: ET.Element, name: str, **attributes: str) -> ET.Element:
    existing = tree.find(f"component[@name='{name}']")
    return existing if existing is not None else ET.SubElement(tree, "component", name=name, **attributes)


def register_sdk(table: ET.Element, root: Path, python: Path) -> str:
    sdks = component(table, "ProjectJdkTable")
    names = set()
    for sdk in sdks.findall("jdk"):
        label = sdk.find("name")
        kind = sdk.find("type")
        home = sdk.find("homePath")
        if label is None or not label.get("value"):
            continue
        names.add(label.get("value"))
        if kind is not None and kind.get("value") == "Python SDK" and home is not None:
            path = home.get("value", "").replace("$USER_HOME$", str(Path.home()))
            if path and Path(path) == python:
                return label.attrib["value"]

    base = f"Python 3.13 (SSSEP: {root.name})"
    name = base
    suffix = 2
    while name in names:
        name = f"{base} [{suffix}]"
        suffix += 1
    sdk = ET.SubElement(sdks, "jdk", version="2")
    for tag, value in (
        ("name", name), ("type", "Python SDK"),
        ("version", f"Python {platform.python_version()}"), ("homePath", python.as_posix()),
    ):
        ET.SubElement(sdk, tag, value=value)
    roots = ET.SubElement(sdk, "roots")
    for tag in ("classPath", "sourcePath"):
        ET.SubElement(ET.SubElement(roots, tag), "root", type="composite")
    ET.SubElement(sdk, "additional", ASSOCIATED_PROJECT_PATH=root.as_posix(), SDK_UUID=str(uuid4()))
    return name


def project_module(root: Path, modules: SettingsFile) -> tuple[str | None, SettingsFile | None]:
    if modules.previous_bytes is not None:
        paths = []
        for entry in modules.tree.findall("component[@name='ProjectModuleManager']/modules/module"):
            path = Path(entry.get("filepath", "").replace("$PROJECT_DIR$", str(root)))
            if path.suffix == ".iml" and path.resolve().is_relative_to(root) and path.is_file():
                paths.append(path)
        matching = next((path for path in paths if path.stem in (MODULE_NAME, root.name)), None)
        if matching is None and len(paths) == 1:
            matching = paths[0]
        return (matching.stem if matching else None), None

    relative = f".idea/{MODULE_NAME}.iml"
    module = SettingsFile(root, root / relative, "module", type="PYTHON_MODULE", version="4")
    if module.previous_bytes is None:
        manager = component(module.tree, "NewModuleRootManager")
        content = ET.SubElement(manager, "content", url="file://$MODULE_DIR$")
        ET.SubElement(content, "excludeFolder", url="file://$MODULE_DIR$/.venv")
        ET.SubElement(manager, "orderEntry", type="inheritedJdk")
        ET.SubElement(manager, "orderEntry", type="sourceFolder", forTests="false")
    manager = component(modules.tree, "ProjectModuleManager")
    ET.SubElement(ET.SubElement(manager, "modules"), "module",
                  fileurl=f"file://$PROJECT_DIR$/{relative}", filepath=f"$PROJECT_DIR$/{relative}")
    return MODULE_NAME, module


def configure(root: Path, python: Path, profile: Path | None) -> None:
    idea = root / ".idea"
    run = SettingsFile(root, idea / "runConfigurations/NERD_Lab_SSSEP.xml", "component",
                       name="ProjectRunConfigurationManager")
    config = run.tree.find("configuration")
    if config is None and run.previous_bytes is None:
        config = ET.SubElement(run.tree, "configuration", default="false", name=RUN_NAME,
                               type="PythonConfigurationType", factoryName="Python")
        ET.SubElement(config, "method", v="2")
    elif (config is None or config.get("name") != RUN_NAME
          or config.get("type") != "PythonConfigurationType"):
        raise ValueError(f"An existing run configuration occupies {run.path}")

    options = {
        "SDK_HOME": f"$PROJECT_DIR$/{python.relative_to(root).as_posix()}",
        "IS_MODULE_SDK": "false",
        "WORKING_DIRECTORY": "$PROJECT_DIR$",
        "SCRIPT_NAME": "$PROJECT_DIR$/main.py",
        "MODULE_MODE": "false",
    }
    settings = []
    if profile is not None:
        table = SettingsFile(profile, profile / "options/jdk.table.xml", "application")
        project = SettingsFile(root, idea / "misc.xml", "project", version="4")
        modules = SettingsFile(root, idea / "modules.xml", "project", version="4")
        module_name, module = project_module(root, modules)
        sdk = register_sdk(table.tree, root, python)
        manager = component(project.tree, "ProjectRootManager", version="2")
        if not manager.get("project-jdk-name"):
            manager.set("project-jdk-name", sdk)
            manager.set("project-jdk-type", "Python SDK")
        if module_name:
            selection = config.find("module")
            if selection is None:
                selection = ET.SubElement(config, "module")
            selection.set("name", module_name)
        if (interpreter := config.find("option[@name='INTERPRETER']")) is not None:
            config.remove(interpreter)
        options["SDK_NAME"] = sdk
        settings.extend(item for item in (table, project, module, modules) if item is not None)

    for name, value in options.items():
        option = config.find(f"option[@name='{name}']")
        if option is None:
            option = ET.SubElement(config, "option", name=name)
        option.set("value", value)
    for item in (*settings, run):
        item.save()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-only", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    python = root / ".venv" / "Scripts" / "python.exe"
    try:
        if Path(sys.prefix).resolve() != python.parents[1].resolve():
            raise ValueError("Run this setup with the checkout's .venv interpreter.")
        profile = None if args.project_only else find_profile()
        configure(root, python, profile)
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"Could not configure PyCharm: {error}", file=sys.stderr)
        return 1
    if profile is not None:
        print("The SSSEP run configuration is ready in PyCharm.")
    elif args.project_only:
        print("The SSSEP run configuration was saved. Close PyCharm and rerun setup to register its interpreter.")
    else:
        print("The SSSEP run configuration was saved. Rerun setup after installing PyCharm to register its interpreter.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
