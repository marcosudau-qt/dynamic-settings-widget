"""Serververbindung mit Test/Übernehmen und Soundauswahl in einer generierten Oberfläche.

- Die Verbindung (Datentyp ``connection``) wird nicht mit „OK“ gespeichert,
  sondern ausdrücklich über die Aktion ``apply``; ``test`` ändert nichts.
  Adressen, die „fail“ enthalten, scheitern in diesem Beispiel absichtlich.
  Es wird keine echte Netzwerkverbindung aufgebaut.
- Die Soundauswahl liest die kurzen synthetischen Testtöne des TestLabs. Für die
  Vorschau (Play-Knopf) ist das optionale Extra ``audio`` nötig; ohne es bleibt
  die Auswahl nutzbar und der Knopf nennt die fehlende Komponente.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dynamic_settings_widget import (
    ActionResult,
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    default_registry,
    load_definitions,
    testlab,
)

# Ressourcenbasis der Anwendung. Eine eigene Anwendung verwendet hier in der Regel
# Path(__file__).resolve().parent und liefert ihre Sounds selbst mit.
RESOURCES = Path(testlab.__file__).resolve().parent

DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Verbindung und Sound",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "page",
        "children": [
            {
                "id": "server.target",
                "type": "setting",
                "label": "Server",
                "description": "„Testen“ ändert nichts. Erst „Übernehmen“ wechselt das Ziel.",
                "datatype": "connection",
                "bind": "server.target",
                "choices_from": "endpoints",
                "actions": {
                    "test": {"adapter": "app", "name": "connection_test"},
                    "apply": {"adapter": "app", "name": "connection_apply"},
                },
                "options": {"schemes": ["http", "https"], "placeholder": "localhost:8765"},
            },
            {
                "id": "notify.sound",
                "type": "setting",
                "label": "Benachrichtigungston",
                "datatype": "string",
                "widget": "sound_selection",
                "bind": "notify.sound",
                "optional": True,
                "options": {"bundled_path": "assets/sounds", "auto_play": False},
            },
        ],
    },
}


class AppAdapter(MemoryAdapter):
    def __init__(self) -> None:
        super().__init__(
            "app",
            {
                "server.target": MemoryParameter(
                    KeyMeta("connection", writable=True), {"address": "localhost:8765", "endpoint": "/api/v1"}
                ),
                "notify.sound": MemoryParameter(KeyMeta("string", writable=True), "bundled:feedback/Signal.wav"),
            },
            choices={"endpoints": ["/api/v1", "/api/v2"]},
            actions={"connection_test": self._test, "connection_apply": self._apply},
        )

    def _test(self, params: Mapping[str, Any]) -> ActionResult:
        if "fail" in str(params.get("address", "")):
            return ActionResult(False, "Gegenstelle antwortet nicht (simuliert)")
        return ActionResult(True, f"{params.get('url')} erreichbar (simuliert)")

    def _apply(self, params: Mapping[str, Any]) -> ActionResult:
        value = params["value"]
        if "fail" in value["address"]:
            return ActionResult(False, "Verbindung abgelehnt (simuliert)")
        with self.lock:
            parameter = self.parameters["server.target"]
            parameter.value = dict(value)
            parameter.revision += 1
        return ActionResult(True, f"Verbunden mit {value['address']} (simuliert)")


def build() -> SettingsDialog:
    registry = default_registry(resource_root=RESOURCES)
    loaded = load_definitions(DEFINITION, registry=registry, use_env=False)
    session = SettingsSession(loaded.tree, [AppAdapter()])
    session.start()
    dialog = SettingsDialog(session, registry, diagnostics=loaded.diagnostics)
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    build().exec()
