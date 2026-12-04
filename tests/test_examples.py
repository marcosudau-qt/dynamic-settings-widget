"""Die dokumentierten Beispiele funktionieren tatsächlich."""

from __future__ import annotations

import json
import re
import runpy
from pathlib import Path

import pytest

import dynamic_settings_widget
from dynamic_settings_widget import default_registry

from conftest import wait_until

ROOT = Path(__file__).parents[1]


def example(name):
    return runpy.run_path(str(ROOT / "examples" / f"{name}.py"), run_name="beispiel")


@pytest.mark.usefixtures("app")
class TestExamples:
    def test_minimal_dialog(self):
        dialog = example("minimaler_dialog")["build"]()
        dialog.show()
        view = dialog.panel.view
        wait_until(lambda: view.widgets["volume"].editor.value() == 40)
        view.widgets["volume"].editor.slider.setValue(70)
        dialog.panel.ok_button.click()
        wait_until(lambda: not dialog.isVisible())

    def test_single_widgets(self):
        window = example("einzelne_widgets")["build"]()
        window.show()
        assert not window.grab().isNull()

    def test_own_adapter_persists(self, tmp_path):
        path = tmp_path / "s.json"
        dialog = example("eigener_adapter")["build"](path)
        dialog.show()
        row = dialog.panel.view.widgets["interval"]
        wait_until(lambda: row.editor.value() == 5)
        row.editor.spin_box.setValue(9)
        dialog.panel.ok_button.click()
        wait_until(lambda: not dialog.isVisible())
        assert json.loads(path.read_text(encoding="utf-8")) == {"interval": 9}

    def test_own_types(self):
        dialog = example("eigener_typ")["build"]()
        dialog.show()
        row = dialog.panel.view.widgets["speed"]
        wait_until(lambda: row.editor.value() == 4)
        row.editor._dial.setValue(8)
        assert dialog.panel.session.value("speed") == 8
        dialog.panel.cancel_button.click()


@pytest.mark.parametrize("path", sorted(ROOT.glob("docs/*.md")) + [ROOT / "README.md"], ids=lambda p: p.name)
def test_documented_links_exist(path):
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#]+)", text):
        if "://" not in target:
            assert (path.parent / target).exists(), target


def test_documentation_mentions_every_type():
    registry = default_registry()
    text = (ROOT / "docs" / "DEFINITIONSFORMAT.md").read_text(encoding="utf-8")
    for name in [*registry.elements, *registry.widgets]:
        assert f"`{name}`" in text, name


def test_documented_json_blocks_are_valid():
    for path in ROOT.glob("docs/*.md"):
        for block in re.findall(r"```json\n(.*?)```", path.read_text(encoding="utf-8"), re.S):
            json.loads(block)


def test_public_api_is_importable():
    for name in ("SettingsDialog", "SettingsSession", "MemoryAdapter", "load_definitions", "default_registry", "ValueEditor"):
        assert hasattr(dynamic_settings_widget, name)
