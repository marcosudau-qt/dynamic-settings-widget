"""Paketierungsvertrag: Ressourcen, Version, Einstiegspunkte, optionale Extras.

Die Prüfungen arbeiten auf dem Quellbaum und ``pyproject.toml``. Die gebauten Artefakte
prüft ``scripts/check_dist.py`` (siehe ``tests/test_release_tools.py``), das installierte
Wheel ``scripts/smoke_installed.py``.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import dynamic_settings_widget

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT / "scripts"))

import check_dist  # noqa: E402

with (ROOT / "pyproject.toml").open("rb") as _handle:
    PYPROJECT = tomllib.load(_handle)
PROJECT = PYPROJECT["project"]


def test_every_resource_file_is_covered_by_package_data():
    assert check_dist.unmatched_resources(ROOT) == []


@pytest.mark.parametrize(
    "package,pattern",
    [(p, pattern) for p, patterns in PYPROJECT["tool"]["setuptools"]["package-data"].items() for pattern in patterns],
)
def test_every_package_data_pattern_matches_a_file(package, pattern):
    folder = SRC.joinpath(*package.split("."))
    assert any(path.is_file() for path in folder.glob(pattern)), f"{package}: {pattern}"


def test_every_python_folder_is_a_regular_package():
    for path in (SRC / "dynamic_settings_widget").rglob("*.py"):
        if "__pycache__" not in path.parts:
            assert (path.parent / "__init__.py").is_file(), path.parent


def test_packaged_files_include_typing_marker_and_schemas():
    files = check_dist.expected_package_files(ROOT)
    assert "dynamic_settings_widget/py.typed" in files
    for kind in ("definition", "catalog", "layout", "override"):
        assert f"dynamic_settings_widget/data/settings_{kind}.schema.json" in files


def test_dedicated_namespace_does_not_ship_the_foreign_package():
    """2.0.0 nutzt ausschließlich dynamic_settings_widget; dynamic_settings bleibt frei."""
    files = check_dist.expected_package_files(ROOT)
    assert files
    assert all(name == "dynamic_settings_widget" or name.startswith("dynamic_settings_widget/") for name in files)
    assert not any(name == "dynamic_settings" or name.startswith("dynamic_settings/") for name in files)


def test_version_is_declared_consistently():
    assert dynamic_settings_widget.__version__ == PROJECT["version"]
    assert "version" not in PROJECT.get("dynamic", [])


@pytest.mark.parametrize(
    "name,target",
    [*PROJECT.get("scripts", {}).items(), *PROJECT.get("gui-scripts", {}).items()],
)
def test_entry_points_resolve_to_callables(name, target):
    module, _, attribute = target.partition(":")
    assert callable(getattr(importlib.import_module(module), attribute)), name


def test_optional_extras_are_declared():
    extras = PROJECT.get("optional-dependencies", {})
    assert {"dev", "audio"} <= set(extras)
    assert any(dep.startswith("PySide6-Addons") for dep in extras["audio"])


def test_package_imports_without_audio_extra():
    """QtMultimedia (Extra ``audio``) ist optional: Paket und Soundauswahl funktionieren ohne."""
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'PySide6.QtMultimedia':\n"
        "            raise ImportError('blockiert')\n"
        "sys.meta_path.insert(0, Block())\n"
        "import dynamic_settings_widget, dynamic_settings_widget.testlab.app\n"
        "from PySide6.QtWidgets import QApplication\n"
        "from dynamic_settings_widget.standalone import SoundSelectionWidget\n"
        "app = QApplication([])\n"
        "SoundSelectionWidget()\n"
        "print('ok')\n"
    )
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=120, env=env)
    assert result.returncode == 0 and result.stdout.strip().endswith("ok"), result.stderr
