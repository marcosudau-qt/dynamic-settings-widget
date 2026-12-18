"""Autarke Einzeldatei-Widgets: Isolation, Ressourcenunabhängigkeit, Konsistenz der kopierten Blöcke.

Jede Datei wird allein in ein frisches temporäres Verzeichnis kopiert und in einem
eigenen Python-Prozess (``-I``: ohne Benutzer-/Umgebungspfade, ``-B``: ohne .pyc) geprüft.
Importe von ``dynamic_settings_widget`` und anderen Widget-Dateien sind dort gesperrt, damit eine
installierte oder editierbare Paketversion den Test nicht unbemerkt bestehen lässt.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "src" / "dynamic_settings_widget" / "standalone"
SCENARIOS = Path(__file__).with_name("standalone_scenarios.py")
FILES = sorted(p for p in FOLDER.glob("*.py") if p.name != "__init__.py")
MODULES = [p.stem for p in FILES]

EDITORS_15 = {
    "text_editor", "password_editor", "int_spin_box", "float_spin_box", "slider_spin_box", "hotkey_editor",
    "check_box_editor", "switch_editor", "dropdown_editor", "choice_buttons_editor", "multi_choice_editor",
    "color_editor", "font_editor", "path_editor", "server_connection_editor",
}  # fmt: skip
FURTHER = {
    "editable_label", "sound_selection_widget", "action_button", "info_label", "status_label",
    "auth_widget", "protected_group_box",
}


def test_every_widget_has_its_own_file():
    new = {"exact_int_editor", "typed_list_editor", "string_map_editor", "structure_viewer"}
    assert EDITORS_15 | FURTHER | new == set(MODULES)
    from dynamic_settings_widget.standalone import FILES as listed

    assert set(listed) == {p.name for p in FILES}


def test_every_standalone_file_carries_the_full_mit_header():
    required = (
        "# MIT License",
        "Copyright (c) 2026 marcosudau-vps",
        "Permission is hereby granted, free of charge",
        'THE SOFTWARE IS PROVIDED "AS IS"',
        "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE",
    )
    for path in FILES:
        header = path.read_text(encoding="utf-8")[:2500]
        assert header.startswith("# MIT License"), path.name
        for needle in required:
            assert needle in header, f"{needle!r} fehlt in {path.name}"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_only_stdlib_and_pyside6_and_no_resources(path):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"relativer Import in {path.name}"
            root = (node.module or "").split(".")[0]
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root in sys.stdlib_module_names or root == "PySide6", f"{alias.name} in {path.name}"
            continue
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in ("__import__", "exec", "eval", "open", "compile"), f"{node.func.id}() in {path.name}"
            continue
        else:
            continue
        assert root in sys.stdlib_module_names or root == "PySide6", f"{node.module} in {path.name}"
        assert root not in ("importlib", "pkgutil"), f"dynamischer Import in {path.name}"
    for module in MODULES:
        assert f"import {module}" not in source.replace(f"from {path.stem} import", "") or module == path.stem
    # keine externen Ressourcen: Bild-, Stil-, Daten-Dateien oder Qt-Ressourcenpfade
    assert not re.search(r"[\w-]+\.(png|jpe?g|svg|ico|qss|json|ui|qrc|ttf)\b['\"]", source), path.name
    assert not re.search(r"[\"']:/[^/]", source), f"Qt-Ressourcenpfad in {path.name}"
    assert "dynamic_settings_widget" not in source.split('"""', 2)[-1], f"Projektbezug in {path.name}"


@pytest.mark.parametrize("module", MODULES)
def test_single_file_works_in_isolated_process(module, tmp_path):
    target = tmp_path / "nur_diese_datei"
    target.mkdir()
    shutil.copy2(FOLDER / f"{module}.py", target)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(SCENARIOS), str(target), module, *MODULES],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert f"ISOLATION OK {module}" in result.stdout, output
    assert os.listdir(target) == [f"{module}.py"], "Prüfung hat Dateien im Kopierordner hinterlassen"


def test_isolation_check_detects_forbidden_import(tmp_path):
    """Gegenprobe: Eine Datei, die das Projektpaket importiert, fällt durch."""
    target = tmp_path / "kaputt"
    target.mkdir()
    (target / "text_editor.py").write_text("import dynamic_settings_widget\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(SCENARIOS), str(target), "text_editor", *MODULES],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        env={**{k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode != 0 and "Isolation verletzt" in result.stderr


def _block(source: str, start: str) -> str | None:
    match = re.search(rf"^# ── {start}.*?^# ── Ende {start} ──$", source, re.S | re.M)
    return match.group(0) if match else None


@pytest.mark.parametrize("block", [
    "Wertbasis", "Statustext", "Mausrad-Schutz", "Symbole", "Auswahloptionen", "Zahlenkern",
    "Strukturwertbasis", "Tabellenentwurf",
])
def test_copied_blocks_are_identical(block):
    """Bewusst kopierte Hilfen dürfen nicht auseinanderlaufen."""
    found = {p.name: b for p in FILES if (b := _block(p.read_text(encoding="utf-8"), block))}
    assert len(found) >= 2, block
    assert len(set(found.values())) == 1, f"{block} weicht ab in: {sorted(found)}"


def test_framework_uses_the_standalone_classes():
    """Keine zweite Implementierung: Die Framework-Klassen sind Unterklassen der Einzeldateien."""
    from dynamic_settings_widget import standalone, widgets

    for name in ("TextEditor", "PasswordEditor", "IntSpinBox", "FloatSpinBox", "SliderSpinBox", "HotkeyEditor",
                 "CheckBoxEditor", "SwitchEditor", "DropdownEditor", "ChoiceButtonsEditor", "MultiChoiceEditor",
                 "ColorEditor", "FontEditor", "PathEditor", "ServerConnectionEditor", "EditableLabel",
                 "SoundSelectionWidget", "ExactIntEditor", "TypedListEditor", "StringMapEditor",
                 "StructureViewer"):  # fmt: skip
        assert issubclass(getattr(widgets, name), getattr(standalone, name)), name
        bridge_source = Path(sys.modules[getattr(widgets, name).__module__].__file__).read_text(encoding="utf-8")
        assert "def _apply_value" not in bridge_source  # Wertlogik nur in der Einzeldatei
    for name in ("ActionButton", "AuthWidget", "InfoLabel", "StatusLabel", "ProtectedGroupBox", "FlowLayout"):
        assert getattr(widgets, name) is getattr(standalone, name), name
    old = {"actions", "choices", "connection", "hotkey", "numbers", "pickers", "text", "toggles"}
    assert not {p.stem for p in (ROOT / "src" / "dynamic_settings_widget" / "widgets").glob("*.py")} & old


_PREAMBLE = """
import importlib.abc, os, sys
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] == 'dynamic_settings_widget':
            raise ImportError('Isolation verletzt')
sys.meta_path.insert(0, _Block())
sys.path.insert(0, os.getcwd())
from PySide6.QtWidgets import QApplication
app = QApplication([])
"""


def _doc_examples() -> list[str]:
    text = (ROOT / "docs" / "EINZELWIDGETS.md").read_text(encoding="utf-8")
    return re.findall(r"```python\n(.*?)```", text, re.S)


@pytest.mark.parametrize("example", _doc_examples(), ids=lambda e: re.search(r"from (\w+)", e).group(1))
def test_documented_minimal_example_runs_with_only_its_file(example, tmp_path):
    used = set(re.findall(r"^from (\w+) import", example, re.M)) & set(MODULES)
    assert len(used) == 1, "jedes Minimalbeispiel nutzt genau eine Einzeldatei"
    for module in used:
        shutil.copy2(FOLDER / f"{module}.py", tmp_path)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", _PREAMBLE + example + "\nprint('BEISPIEL OK')"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )  # fmt: skip
    assert result.returncode == 0 and "BEISPIEL OK" in result.stdout, result.stdout + result.stderr
    assert len(_doc_examples()) >= 22
