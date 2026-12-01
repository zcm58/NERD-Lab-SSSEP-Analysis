from importlib.metadata import version
from pathlib import Path
from xml.etree import ElementTree as ET

from PySide6.QtOpenGL import QOpenGLWindow

from scripts.configure_pycharm import configure


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _runtime_requirements() -> list[str]:
    return [
        line.strip().casefold()
        for line in (PROJECT_ROOT / "requirements.txt").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_requirements_use_qt_presentation_without_psychopy() -> None:
    requirements = _runtime_requirements()

    assert requirements.count("pyside6==6.9.1") == 1
    assert requirements.count("pyserial==3.5") == 1
    assert not any(line.startswith("psychopy") for line in requirements)


def test_installed_task_libraries_match_pins() -> None:
    assert version("PySide6") == "6.9.1"
    assert version("pyserial") == "3.5"
    assert hasattr(QOpenGLWindow, "frameSwapped")


def test_installer_creates_a_python_313_environment() -> None:
    installer = (PROJECT_ROOT / "install.ps1").read_text(encoding="utf-8")

    assert '"3.13"' in installer
    assert '"-3.13"' in installer
    assert "QOpenGLWindow" in installer
    assert "psychopy" not in installer.casefold()


def test_windows_setup_calls_installer_from_its_own_folder() -> None:
    setup = (PROJECT_ROOT / "Setup Windows.cmd").read_text(encoding="utf-8")
    assert '-File "%~dp0install.ps1"' in setup
    assert "DisableDelayedExpansion" in setup


def test_configure_pycharm_creates_a_portable_run_and_reuses_the_sdk(tmp_path) -> None:
    checkout = tmp_path / "Checkout (with spaces) !"
    interpreter = checkout / ".venv" / "Scripts" / "python.exe"
    profile = tmp_path / "PyCharm profile"
    checkout.mkdir()
    profile.mkdir()

    configure(checkout, interpreter, profile)

    run_file = checkout / ".idea" / "runConfigurations" / "NERD_Lab_SSSEP.xml"
    sdk_file = profile / "options" / "jdk.table.xml"
    sdk = ET.parse(sdk_file).find("./component/jdk")
    assert sdk is not None
    assert sdk.find("homePath").get("value") == interpreter.as_posix()
    sdk_name = sdk.find("name").get("value")
    config = ET.parse(run_file).find("configuration")
    assert config is not None and config.get("name") == "SSSEP"
    options = {element.get("name"): element.get("value") for element in config.findall("option")}
    assert options["SCRIPT_NAME"] == "$PROJECT_DIR$/main.py"
    assert options["WORKING_DIRECTORY"] == "$PROJECT_DIR$"
    assert options["SDK_HOME"] == "$PROJECT_DIR$/.venv/Scripts/python.exe"
    assert options["SDK_NAME"] == sdk_name
    project = ET.parse(checkout / ".idea" / "misc.xml").find("component")
    assert project.get("project-jdk-name") == sdk_name
    before = {path: path.read_bytes() for path in (*checkout.rglob("*.xml"), sdk_file)}

    configure(checkout, interpreter, profile)

    assert {path: path.read_bytes() for path in before} == before
    assert list(tmp_path.rglob("*.bak")) == []


def test_pycharm_setup_preserves_existing_project_settings(tmp_path) -> None:
    checkout = tmp_path / "Existing project"
    idea = checkout / ".idea"
    idea.mkdir(parents=True)
    project = idea / "misc.xml"
    project_bytes = b'<project><component name="ProjectRootManager" project-jdk-name="Personal Python"/></project>'
    project.write_bytes(project_bytes)
    workspace = idea / "workspace.xml"
    workspace_bytes = b'<project><component name="LocalSetting"/></project>'
    workspace.write_bytes(workspace_bytes)
    profile = tmp_path / "PyCharm profile"
    sdk_file = profile / "options" / "jdk.table.xml"
    sdk_file.parent.mkdir(parents=True)
    sdk_bytes = (
        b'<application><component name="ProjectJdkTable"><jdk version="2">'
        b'<name value="Personal Python"/><type value="Python SDK"/>'
        b'</jdk></component></application>'
    )
    sdk_file.write_bytes(sdk_bytes)

    configure(checkout, checkout / ".venv" / "Scripts" / "python.exe", profile)

    assert project.read_bytes() == project_bytes
    assert workspace.read_bytes() == workspace_bytes
    assert len(ET.parse(sdk_file).findall("./component/jdk")) == 2
    assert [path.read_bytes() for path in sdk_file.parent.glob("jdk.table.xml.sssep-*.bak")] == [sdk_bytes]
