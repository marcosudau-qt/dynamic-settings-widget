"""Fachlicher Katalog und getrenntes Layout laden (mitgelieferte Beispieldaten).

Der Katalog beschreibt *was* es gibt (Bindung, Datentyp, Grenzen), das Layout
*wo und wie* es erscheint. Beide Dateien liegen im installierten Paket unter
``dynamic_settings_widget/data``.
"""

from __future__ import annotations

from pathlib import Path

import dynamic_settings_widget
from dynamic_settings_widget import (
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    default_registry,
    load_catalog_layout,
)

DATA = Path(dynamic_settings_widget.__file__).resolve().parent / "data"


def build() -> SettingsDialog:
    registry = default_registry()
    loaded = load_catalog_layout(
        DATA / "example_catalog.json", DATA / "example_layout.json", registry=registry, use_env=False
    )
    adapter = MemoryAdapter("app", {"reading.lines": MemoryParameter(KeyMeta("int", writable=True), 12)})
    session = SettingsSession(loaded.tree, [adapter])
    session.start()
    dialog = SettingsDialog(session, registry, diagnostics=loaded.diagnostics)
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    build().exec()
