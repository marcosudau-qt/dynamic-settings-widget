"""Kleinste vollständige Verwendung: Definition, Speicheradapter, Dialog."""

from __future__ import annotations

from dynamic_settings_widget import (
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    default_registry,
    load_definitions,
)

DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Minimalbeispiel",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "page",
        "children": [
            {"id": "name", "type": "setting", "label": "Name", "datatype": "string", "bind": "name"},
            {
                "id": "volume",
                "type": "setting",
                "label": "Lautstärke",
                "datatype": "int",
                "widget": "slider_spin",
                "bind": "volume",
                "min": 0,
                "max": 100,
                "unit": "%",
            },
        ],
    },
}


def build() -> SettingsDialog:
    registry = default_registry()
    loaded = load_definitions(DEFINITION, registry=registry)
    adapter = MemoryAdapter(
        "app",
        {
            "name": MemoryParameter(KeyMeta("string", writable=True), "Demo"),
            "volume": MemoryParameter(KeyMeta("int", writable=True, constraints={"min": 0, "max": 100}), 40),
        },
    )
    session = SettingsSession(loaded.tree, [adapter])
    session.start()
    dialog = SettingsDialog(session, registry, diagnostics=loaded.diagnostics)
    # Die Sitzung überdauert den Dialog; hier endet sie mit ihm.
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    build().exec()
