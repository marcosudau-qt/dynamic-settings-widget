"""Definition aus einer JSON-Datei laden, optional mit Override-Datei.

Aufruf::

    python examples/definition_aus_datei.py              # nur Basisdefinition
    python examples/definition_aus_datei.py --override   # mit daten/override.json

Ohne ``--override`` wird – wie in einer echten Anwendung – die Umgebungsvariable
``DYNAMIC_SETTINGS_OVERRIDE`` berücksichtigt, falls sie gesetzt ist.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dynamic_settings_widget import (
    KeyMeta,
    LoadResult,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    TypeRegistry,
    default_registry,
    load_definitions,
)

DATA = Path(__file__).resolve().parent / "daten"


def create_adapter() -> MemoryAdapter:
    """Werte der Anwendung. Grenzen des Adapters gelten zusätzlich zur Definition."""
    return MemoryAdapter(
        "app",
        {
            "profile.name": MemoryParameter(KeyMeta("string", writable=True), "Standard"),
            "ui.language": MemoryParameter(KeyMeta("choice", writable=True), "de"),
            "app.autostart": MemoryParameter(KeyMeta("bool", writable=True), False),
            "ui.font_size": MemoryParameter(KeyMeta("int", writable=True, constraints={"min": 8, "max": 32}), 12),
            "ui.accent": MemoryParameter(KeyMeta("color", writable=True), "#2F6FDE"),
        },
    )


def load(registry: TypeRegistry, with_override: bool = False) -> LoadResult:
    override = DATA / "override.json" if with_override else None
    loaded = load_definitions(DATA / "einstellungen.json", override, registry=registry)
    if loaded.override_error:
        # Ein fehlerhafter Override wird vollständig verworfen; die Basis gilt unverändert.
        print(f"Override verworfen: {loaded.override_error}", file=sys.stderr)
    return loaded


def build(with_override: bool = False) -> SettingsDialog:
    registry = default_registry()
    loaded = load(registry, with_override)
    session = SettingsSession(loaded.tree, [create_adapter()])
    session.start()
    dialog = SettingsDialog(session, registry, diagnostics=loaded.diagnostics)
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    build(with_override="--override" in sys.argv).exec()
