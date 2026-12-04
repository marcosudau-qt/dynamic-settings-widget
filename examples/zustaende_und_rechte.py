"""Werte, Grenzen, Auswahllisten, Zustände, Rechte, Aktionen und Fehler zum Ausprobieren.

Alles läuft im Arbeitsspeicher (``MemoryAdapter``). Die Schaltflächen rechts
simulieren, was eine echte Anwendung oder ein Server tun würde:

- *Ausstehendes wirksam machen*: Werte mit ``effect: next_activation`` stehen nach
  dem Übernehmen auf „Ausstehend“, bis die Anwendung sie aktiviert.
- *Fremdänderung*: ein Wert ändert sich außerhalb des Dialogs; ein offener
  Entwurf desselben Werts führt beim Übernehmen zu einem Konflikt.
- *Geräteliste ändern*: die vom Adapter gelieferte Auswahlliste ändert sich.
- *Freigabe entziehen*: der geschützte Bereich wird sofort wieder gesperrt.

Der Beispielschlüssel für den geschützten Bereich lautet ``demo`` (nur Beispiel).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from dynamic_settings_widget import (
    ActionResult,
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SecretValue,
    SettingsPanel,
    SettingsSession,
    default_registry,
    load_definitions,
)

DEMO_KEY = "demo"  # Beispielwert, kein echtes Geheimnis

DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Zustände und Rechte",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "tabs",
        "children": [
            {
                "id": "values",
                "type": "page",
                "label": "Werte",
                "children": [
                    {
                        "id": "audio.gain",
                        "type": "setting",
                        "label": "Verstärkung",
                        "description": "Grenzen aus Definition und Adapter gelten gemeinsam.",
                        "datatype": "float",
                        "widget": "slider_spin",
                        "bind": "audio.gain",
                        "min": -20,
                        "max": 20,
                        "step": 0.5,
                        "precision": 1,
                        "unit": "dB",
                    },
                    {
                        "id": "audio.device",
                        "type": "setting",
                        "label": "Gerät",
                        "description": "Die Auswahl liefert der Adapter (choices_from).",
                        "datatype": "choice",
                        "bind": "audio.device",
                        "choices_from": "devices",
                    },
                    {
                        "id": "audio.formats",
                        "type": "setting",
                        "label": "Formate",
                        "datatype": "multi_choice",
                        "bind": "audio.formats",
                        "choices": ["WAV", "FLAC", "OGG", "MP3"],
                        "min_items": 1,
                    },
                    {
                        "id": "profile.code",
                        "type": "setting",
                        "label": "Kürzel",
                        "description": "Zwei bis vier Großbuchstaben.",
                        "datatype": "string",
                        "bind": "profile.code",
                        "pattern": "^[A-Z]{2,4}$",
                    },
                    {
                        "id": "audio.buffer",
                        "type": "setting",
                        "label": "Puffer",
                        "datatype": "int",
                        "bind": "audio.buffer",
                        "min": 64,
                        "max": 4096,
                        "step": 64,
                        "unit": "Samples",
                        "effect": "next_activation",
                    },
                    {
                        "id": "app.version",
                        "type": "setting",
                        "label": "Version",
                        "description": "Vom Adapter nicht als beschreibbar gemeldet.",
                        "datatype": "string",
                        "bind": "app.version",
                    },
                ],
            },
            {
                "id": "actions",
                "type": "page",
                "label": "Aktionen",
                "children": [
                    {
                        "id": "actions.check",
                        "type": "action",
                        "label": "Gerät prüfen",
                        "confirm": "Prüfung starten?",
                        "action": {"adapter": "app", "name": "check_device", "params_from": {"device": "audio.device"}},
                    },
                    {"id": "actions.check_result", "type": "info", "label": "Ergebnis", "source": {"action_result": "actions.check"}},
                    {"id": "actions.fail", "type": "action", "label": "Aktion mit Fehler", "action": {"adapter": "app", "name": "fail"}},
                ],
            },
            {
                "id": "admin",
                "type": "page",
                "label": "Verwaltung",
                "children": [
                    {
                        "id": "admin.area",
                        "type": "protected_group",
                        "label": "Geschützter Bereich",
                        "auth": {
                            "adapter": "app",
                            "scope": "admin",
                            "mode": "credentials",
                            "locked_display": "disabled",
                            "fields": [{"name": "key", "label": "Schlüssel"}],
                        },
                        "children": [
                            {
                                "id": "admin.max_users",
                                "type": "setting",
                                "label": "Höchstzahl Benutzer",
                                "datatype": "int",
                                "bind": "admin.max_users",
                                "min": 1,
                                "max": 100,
                            }
                        ],
                    }
                ],
            },
        ],
    },
}


def _check_device(params: Mapping[str, Any]) -> ActionResult:
    device = params.get("device")
    if device is None:
        return ActionResult(False, "Kein Gerät gewählt")
    return ActionResult(True, f"{device} antwortet (simuliert)")


def _fail(_params: Mapping[str, Any]) -> ActionResult:
    return ActionResult(False, "Absichtlich fehlgeschlagen (Beispiel)")


def _check_credentials(scope: str, credentials: Mapping[str, SecretValue]) -> bool:
    key = credentials.get("key")
    return scope == "admin" and key is not None and key.reveal() == DEMO_KEY


def create_adapter() -> MemoryAdapter:
    return MemoryAdapter(
        "app",
        {
            "audio.gain": MemoryParameter(KeyMeta("float", writable=True, constraints={"min": -12, "max": 12}), 0.0),
            "audio.device": MemoryParameter(KeyMeta("choice", writable=True, choices_list="devices"), "Mikrofon A"),
            "audio.formats": MemoryParameter(KeyMeta("multi_choice", writable=True), ["WAV"]),
            "profile.code": MemoryParameter(KeyMeta("string", writable=True), "AB"),
            "audio.buffer": MemoryParameter(KeyMeta("int", writable=True, effect="next_activation"), 512, deferred=True),
            "app.version": MemoryParameter(KeyMeta("string"), "1.0"),
            "admin.max_users": MemoryParameter(KeyMeta("int", writable=True, permission="admin"), 10),
        },
        choices={"devices": ["Mikrofon A", "Mikrofon B"]},
        actions={"check_device": _check_device, "fail": _fail},
        check_credentials=_check_credentials,
    )


class Window(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Zustände und Rechte")
        registry = default_registry()
        loaded = load_definitions(DEFINITION, registry=registry, use_env=False)
        self.adapter = create_adapter()
        self.session = SettingsSession(loaded.tree, [self.adapter], parent=self)
        self.session.start()
        self.panel = SettingsPanel(self.session, registry, self, diagnostics=loaded.diagnostics)

        controls = QVBoxLayout()
        for text, handler in (
            ("Ausstehendes wirksam machen", lambda: self.adapter.activate()),
            ("Fremdänderung: Verstärkung = 3", lambda: self.adapter.set_value("audio.gain", 3.0)),
            ("Geräteliste ändern", lambda: self.adapter.set_choices("devices", ["Mikrofon B", "Headset"])),
            ("Freigabe entziehen", lambda: self.adapter.set_permission("admin", False, "Vom Beispiel entzogen")),
        ):
            button = QPushButton(text, self)
            button.clicked.connect(handler)
            controls.addWidget(button)
        controls.addStretch(1)

        layout = QHBoxLayout(self)
        layout.addWidget(self.panel, 1)
        layout.addLayout(controls)
        self.resize(900, 560)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.session.close()
        super().closeEvent(event)


def build() -> Window:
    return Window()


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = build()
    window.show()
    app.exec()
