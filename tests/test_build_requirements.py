"""Every build gets the packages the app needs (#644).

CI, the preview builds and the release install requirements-dev.txt, not
requirements.txt, so a package only requirements.txt names is left out of
every build. grpcio was: PyInstaller only warned, and every 4.0.0 preview's
telemetry tabs said Reader missing. requirements-dev.txt now lists it, and
build_exe.py refuses to build when a package it collects whole does not
import (scripts/build/build_checks.py).
"""
from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "scripts" / "build"

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _load_build_checks():
    """scripts/build/build_checks.py, loaded from its file: build_exe.py
    imports it from its own folder, which is not a package."""
    spec = importlib.util.spec_from_file_location(
        "build_checks", BUILD_DIR / "build_checks.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_checks = _load_build_checks()


def _requirement_floors(path: Path) -> dict:
    """Each package a requirements file lists, by its name as pip compares
    names (any case, and runs of -, _ and . alike), mapped to the lowest
    version its ``>=`` allows as a tuple of numbers, or None without one.
    Comments, blank lines and pip options (-r, -e, --index-url) are left
    out."""
    floors = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line).group(0)
        floor = re.search(r">=\s*(\d+(?:\.\d+)*)", line)
        floors[re.sub(r"[-_.]+", "-", name).lower()] = (
            tuple(int(part) for part in floor.group(1).split(".")) if floor else None
        )
    return floors


def _padded(version: tuple, width: int = 4) -> tuple:
    """*version* with zeros added, so 1.60 and 1.60.0 compare as equal."""
    return version + (0,) * (width - len(version))


def _batch_commands(bat: str) -> list:
    """The lines of batch file text *bat* that do something: blank lines,
    comments and echo lines left out."""
    return [
        line.strip() for line in bat.splitlines()
        if line.strip() and not re.match(r"(?i)(rem\b|::|@?echo\b)", line.strip())
    ]


def _deletes_before_build_exe(bat: str) -> list:
    """The commands in batch file text *bat* that delete build or dist before
    the first line that runs build_exe.py. Comments and echo lines are left
    out, and so is anything after that line."""
    commands = _batch_commands(bat)
    runs = [i for i, line in enumerate(commands) if "build_exe.py" in line]
    assert runs, "the batch file no longer runs build_exe.py: update this test"
    return [
        line for line in commands[:runs[0]]
        if re.search(r"(?i)\b(rmdir|rd|del|erase)\b", line)
        and re.search(r"(?i)\b(build|dist)\b", line)
    ]


def test_the_dev_requirements_hold_every_app_requirement():
    app = _requirement_floors(ROOT / "requirements.txt")
    dev = _requirement_floors(ROOT / "requirements-dev.txt")
    assert "grpcio" in app, "requirements.txt no longer names grpcio: update this test"
    missing = sorted(set(app) - set(dev))
    assert not missing, (
        f"requirements-dev.txt lacks {missing}: CI, the preview builds and the release "
        "install only that file, so every build would leave them out (#644)"
    )


def test_the_dev_requirements_ask_no_older_version_than_the_app():
    """A lower floor in requirements-dev.txt lets a build keep a version the
    app says it cannot use (lxml was 6.1.0 there and 6.1.1 here)."""
    app = _requirement_floors(ROOT / "requirements.txt")
    dev = _requirement_floors(ROOT / "requirements-dev.txt")
    older = {
        name: (dev.get(name), floor) for name, floor in app.items()
        if floor and (dev.get(name) is None or _padded(dev[name]) < _padded(floor))
    }
    assert not older, f"requirements-dev.txt asks older versions than requirements.txt: {older}"


def test_requirements_are_read_as_pip_reads_them(tmp_path):
    reqs = tmp_path / "requirements.txt"
    reqs.write_text(
        "# a comment\n"
        "\n"
        "PyQt6>=6.10.0\n"
        "Pillow>=10.0.0  # why it is here\n"
        "grpcio[protobuf]>=1.60\n"
        "-r other.txt\n"
        "--index-url https://example.invalid/simple\n"
        "sphinx_RTD.theme\n",
        encoding="utf-8",
    )
    assert _requirement_floors(reqs) == {
        "pyqt6": (6, 10, 0), "pillow": (10, 0, 0), "grpcio": (1, 60),
        "sphinx-rtd-theme": None,
    }
    assert _padded((1, 60)) == _padded((1, 60, 0)) < _padded((1, 60, 1))


def _imported_utils(path: Path) -> set:
    """Every ``src.utils`` module *path* imports, wherever the import is."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module == "src.utils":
            found |= {f"src.utils.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("src.utils."):
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found |= {a.name for a in node.names if a.name.startswith("src.utils.")}
    return found


@pytest.mark.parametrize("build_file", ["SmartCitizen.spec", "scripts/build/build_exe.py"])
def test_the_builds_hold_every_helper_the_generator_imports(build_file):
    """PyInstaller bundles the generator script as data and never reads its
    imports. A helper no other module imports has to be named in both build
    lists, or the script falls back to doing without it in a frozen build
    only: the progress bar never counted, and open_ahead would open nothing."""
    wanted = _imported_utils(ROOT / "scripts" / "generate_enhancements_ini.py")
    assert "src.utils.open_ahead" in wanted, "the generator no longer imports it: update this test"
    in_the_app = set()
    for module in (ROOT / "src").rglob("*.py"):
        in_the_app |= _imported_utils(module)
    named = set(re.findall(r"src\.utils\.\w+", (ROOT / build_file).read_text(encoding="utf-8")))
    assert not sorted(wanted - in_the_app - named)


class TestTheBuildRefusesAMissingPackage:
    def test_the_collected_packages_are_the_collect_all_names(self):
        args = [
            "src/main.py", "--collect-all=lxml", "--hidden-import=grpc",
            "--collect-all=grpc", "--name", "SmartCitizen",
        ]
        assert build_checks.collected_packages(args) == ["lxml", "grpc"]

    def test_a_package_that_does_not_import_is_missing(self):
        def fake_import(name):
            if name == "grpc":
                raise ModuleNotFoundError("No module named 'grpc'")
            if name == "broken":
                raise OSError("DLL load failed while importing cygrpc")
            return object()

        missing = build_checks.missing_packages(["lxml", "grpc", "broken"], fake_import)
        assert [name for name, _error in missing] == ["grpc", "broken"]
        assert "No module named 'grpc'" in str(missing[0][1])
        assert "DLL load failed" in str(missing[1][1])

    def test_nothing_is_missing_when_every_package_imports(self):
        assert build_checks.missing_packages(["os", "json"]) == []

    def test_build_exe_checks_what_it_collects_before_it_cleans_or_builds(self):
        """build_exe.py builds as soon as it runs, so read it: the check takes
        its own argument list, comes after the last --collect-all it covers,
        stops the build, and runs before the old build is cleaned away and
        before PyInstaller runs."""
        text = (BUILD_DIR / "build_exe.py").read_text(encoding="utf-8")
        assert "grpc" in re.findall(r"'--collect-all=([\w.]+)'", text)
        check = text.index("missing_packages(collected_packages(common_args))")
        stop = text.index("sys.exit(1)", check)
        assert text.rindex("'--collect-all=") < check < stop
        assert stop < text.index("shutil.rmtree(path)")
        assert stop < text.index("PyInstaller.__main__.run(")

    def test_build_exe_finds_build_checks_without_the_script_folder_on_its_path(self):
        """Under -P, -I or PYTHONSAFEPATH Python does not put the script's own
        folder on sys.path, so build_exe.py adds it before the import."""
        text = (BUILD_DIR / "build_exe.py").read_text(encoding="utf-8")
        added = text.index("sys.path.insert(0, project_dir)")
        assert added < text.index("from build_checks import")
        assert text.index("project_dir = os.path.dirname(os.path.abspath(__file__))") < added

    def test_the_spec_checks_its_runtime_import_before_analysis(self):
        """SmartCitizen.spec lists grpc as a hidden import, which PyInstaller
        only warns about when it is missing, so the spec stops first."""
        text = (ROOT / "SmartCitizen.spec").read_text(encoding="utf-8")
        assert re.search(r"hiddenimports=\[[^\]]*'grpc'", text)
        check = text.index("missing_packages(['grpc', 'winrt.windows.media.ocr', 'av'])")
        assert text.index("os.path.join(SPECPATH, 'scripts', 'build')") < check
        assert check < text.index("raise SystemExit(", check) < text.index("Analysis(")

    def test_build_all_leaves_the_clean_to_build_exe(self):
        """build_all.bat used to delete build and dist itself before it ran
        build_exe.py, so a build the check refused had already lost the last
        one. build_exe.py cleans both after its check."""
        bat = (BUILD_DIR / "build_all.bat").read_text(encoding="utf-8")
        assert _deletes_before_build_exe(bat) == []

    def test_a_clean_before_build_exe_is_seen(self):
        bat = (
            "@echo off\r\n"
            "REM if exist dist rmdir /s /q dist\r\n"
            ":: del /q dist\r\n"
            "echo Step 1: Cleaning old builds...\r\n"
            "if exist build rmdir /s /q build\r\n"
            "IF EXIST dist RD /S /Q dist\r\n"
            "del /q dist\\*.zip\r\n"
            "if exist other rmdir /s /q other\r\n"
            ".venv\\Scripts\\python.exe scripts\\build\\build_exe.py\r\n"
            "if exist build rmdir /s /q build\r\n"
        )
        assert _deletes_before_build_exe(bat) == [
            "if exist build rmdir /s /q build",
            "IF EXIST dist RD /S /Q dist",
            "del /q dist\\*.zip",
        ]


class TestBuildAllRunsFromTheRepoRoot:
    """build_all.bat names .venv, scripts\\build\\build_exe.py, dist and
    installer.iss from the repo root, while the build docs start it from
    scripts/build and a double-click starts it there too, so it moves to the
    repo root before anything else."""

    def test_its_first_command_moves_two_folders_up(self):
        bat = (BUILD_DIR / "build_all.bat").read_text(encoding="utf-8")
        assert _batch_commands(bat)[0] == 'cd /d "%~dp0..\\.."'

    @pytest.mark.skipif(sys.platform != "win32", reason="runs cmd.exe")
    def test_cmd_lands_in_the_repo_root_wherever_it_starts(self, tmp_path):
        """That first command, run by cmd.exe from a copy of the batch file two
        folders down a path with a space in it, lands two folders up whether
        cmd starts in the batch file's folder, in that root or elsewhere."""
        bat = (BUILD_DIR / "build_all.bat").read_text(encoding="utf-8")
        root = tmp_path / "my repo"
        build = root / "scripts" / "build"
        build.mkdir(parents=True)
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        probe = build / "probe.bat"
        # "cd" alone prints the folder cmd is in. Bytes, so the line ends stay
        # CRLF as in the real file (text mode would turn \r\n into \r\r\n).
        probe.write_bytes(f"@echo off\r\n{_batch_commands(bat)[0]}\r\ncd\r\n".encode("ascii"))
        for start in (build, root, elsewhere):
            done = subprocess.run(
                f'cmd /d /c call "{probe}"', cwd=start,
                capture_output=True, text=True, check=True,
            )
            assert Path(done.stdout.strip()).resolve() == root.resolve(), start
