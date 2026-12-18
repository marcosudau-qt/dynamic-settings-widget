"""Galerie einzelner Widgets – die autarken Einzeldateien direkt instanziiert.

Es werden die Klassen aus ``dynamic_settings_widget/standalone`` verwendet, ohne Framework-Bridge,
Definition, Sitzung oder Adapter – genau so, wie sie nach dem Kopieren in ein anderes
Projekt benutzt würden (Konfiguration über ``configure()``). Einzige Ausnahme ist das
Beispiel eines eigenen Framework-Editors (Sterne), der den Erweiterungsvertrag zeigt.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.datatypes import Constraints
from ..standalone import (
    ActionButton,
    AuthWidget,
    CheckBoxEditor,
    ChoiceButtonsEditor,
    ColorEditor,
    DropdownEditor,
    EditableLabel,
    ExactIntEditor,
    TypedListEditor,
    StringMapEditor,
    StructureViewer,
    FloatSpinBox,
    FontEditor,
    HotkeyEditor,
    InfoLabel,
    IntSpinBox,
    MultiChoiceEditor,
    PasswordEditor,
    PathEditor,
    ProtectedGroupBox,
    ServerConnectionEditor,
    SliderSpinBox,
    SoundSelectionWidget,
    StatusLabel,
    SwitchEditor,
    TextEditor,
)
from .dummy import DUMMY_LOCAL_KEY
from .extensions import RatingEditor

_OPTIONS = [("a", "Option A"), ("b", "Option B"), ("c", "Option C")]
_ROOT = os.path.abspath(os.sep)
_SOUND_OPTIONS = {
    "resource_root": Path(__file__).parent,
    "bundled_path": "assets/sounds",
    "additional_paths": ["assets/extra_sounds"],
    "env_variable": "APP_SOUND_PATHS",
}


def _hotkey() -> HotkeyEditor:
    editor = HotkeyEditor()
    editor.set_known_conflicts({"Ctrl+Alt+Space": "Simulierte Anwendung"})
    editor.add_conflict_checker(lambda s: "Fenster schließen" if s == "Alt+F4" else None)
    return editor


#: Name → (Fabrik, Optionen für ``configure()``, Auswahl, Anfangswert)
EDITORS: dict[str, tuple[Callable[[], Any], dict[str, Any], list | None, object]] = {
    "Texteditor": (TextEditor, {}, None, "Text"),
    "Texteditor mehrzeilig": (lambda: TextEditor(multiline=True, lines=3), {}, None, "Zeile 1\nZeile 2"),
    "Bearbeitbare Beschriftung": (EditableLabel, {}, None, "Doppelklick oder F2"),
    "Passwort-/Key-Editor": (PasswordEditor, {"optional": True}, None, None),
    "Exakte Ganzzahl": (ExactIntEditor, {"minimum": -(2**63), "maximum": 2**63 - 1}, None, 2**63 - 1),
    "Typisierte Liste": (lambda: TypedListEditor(item_type="int"), {"optional": True}, None, [2**53 + 1, 2**53 + 1]),
    "Textzuordnung": (StringMapEditor, {"optional": True}, None, {"kurz": "Beispiel"}),
    "Strukturansicht": (StructureViewer, {}, None, {"status": "bereit", "werte": [1, None]}),
    "Integer-Spinbox": (IntSpinBox, {"minimum": 0, "maximum": 10, "unit": "Stück"}, None, 5),
    "Integer-Spinbox (inline)": (IntSpinBox, {"minimum": 1, "maximum": 16, "inline_edit": True}, None, 4),
    "Float-Spinbox": (FloatSpinBox, {"minimum": 0, "maximum": 10, "step": 0.25, "precision": 2, "unit": "s"}, None, 1.25),
    "SliderSpinBox (Integer)": (lambda: SliderSpinBox(integer=True), {"minimum": 0, "maximum": 100, "step": 5, "unit": "%"}, None, 40),
    "SliderSpinBox (Float)": (SliderSpinBox, {"minimum": 0, "maximum": 1, "step": 0.1, "precision": 3}, None, 0.333),
    "SliderSpinBox (inline, links)": (
        lambda: SliderSpinBox(integer=True),
        {"minimum": -20, "maximum": 20, "unit": "dB", "inline_edit": True, "value_position": "left"},
        None,
        3,
    ),
    "HotkeyEditor": (_hotkey, {"optional": True}, None, "Ctrl+Alt+K"),
    "Checkbox": (lambda: CheckBoxEditor(text="Aktiviert"), {}, None, True),
    "Switch": (SwitchEditor, {}, None, False),
    "Dropdown": (DropdownEditor, {}, _OPTIONS, "b"),
    "ChoiceButtons": (ChoiceButtonsEditor, {}, _OPTIONS, "a"),
    "Mehrfachauswahl": (MultiChoiceEditor, {}, _OPTIONS, ["a", "c"]),
    "Mehrfachauswahl (max. 4 Zeilen)": (MultiChoiceEditor, {"max_lines": 4}, [f"Wort {i}" for i in range(1, 11)], ["Wort 2"]),
    "Farbeditor": (ColorEditor, {"alpha": True}, None, "#336699"),
    "Schriftarteditor": (FontEditor, {"optional": True}, None, None),
    "Schriftarteditor (Pflicht)": (FontEditor, {}, None, "__standard__"),
    "Sound (manuelle Vorschau)": (SoundSelectionWidget, _SOUND_OPTIONS, None, "bundled:Benachrichtigung.wav"),
    "Sound (Auto-Play)": (SoundSelectionWidget, {**_SOUND_OPTIONS, "auto_play": True}, None, None),
    "Sound (Datei fehlt)": (SoundSelectionWidget, _SOUND_OPTIONS, None, "bundled:fehlt.wav"),
    "Dateieditor": (PathEditor, {}, None, ""),
    "Datei mit Prüfung (Hinweis)": (lambda: PathEditor(mode="open"), {"check": "warn"}, None, os.path.join(_ROOT, "gibt_es_nicht.txt")),
    "Ordner mit Prüfung (Pflicht)": (lambda: PathEditor(mode="directory"), {"check": "require"}, None, _ROOT),
    "Speicherort (Pflicht)": (lambda: PathEditor(mode="save", filter="CSV (*.csv)"), {"check": "require"}, None, ""),
    "Custom-Widget (Sterne)": (RatingEditor, {}, None, 3),
}


class GalleryWidget(QScrollArea):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        host = QWidget()
        layout = QVBoxLayout(host)
        box = QGroupBox("Editoren – autarke Einzeldateien, direkt verwendet")
        grid = QGridLayout(box)
        self.editors: dict[str, Any] = {}
        self.values: dict[str, QLabel] = {}
        for row, (name, (factory, constraints, choices, value)) in enumerate(EDITORS.items()):
            editor = factory()
            if hasattr(editor, "configure"):
                editor.configure(**constraints)
            else:  # eigener Framework-Editor (Erweiterungsvertrag)
                editor.set_constraints(Constraints(min=0, max=5))
            if choices:
                editor.set_choices(choices)
            if value != "__standard__":  # FontEditor startet mit der Standardschrift
                editor.set_value(value)
            read_only = QCheckBox("Nur lesen")
            read_only.toggled.connect(editor.set_read_only)
            shown = QLabel()
            shown.setWordWrap(True)
            shown.setMinimumWidth(170)
            editor.value_changed.connect(lambda _, n=name: self._show(n))
            editor.input_error_changed.connect(lambda _, n=name: self._show(n))
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(editor, row, 1)
            grid.addWidget(read_only, row, 2)
            grid.addWidget(shown, row, 3)
            self.editors[name], self.values[name] = editor, shown
            self._show(name)
        grid.setColumnStretch(1, 1)
        layout.addWidget(box)
        layout.addWidget(self._special())
        layout.addStretch(1)
        self.setWidget(host)

    def _show(self, name: str) -> None:
        editor = self.editors[name]
        if isinstance(editor, PasswordEditor):
            text = f"{len(editor.text())} Zeichen (verdeckt)"
        else:
            text = f"Wert: {editor.value()!r}"
            if not isinstance(editor, SoundSelectionWidget):
                text = editor.input_error() or text
        self.values[name].setText(text)

    def _special(self) -> QWidget:
        box = QGroupBox("Aktion, Information, Verbindung, Authentifizierung (einzeln verwendet)")
        layout = QVBoxLayout(box)
        self.action = ActionButton("Aktion ausführen")

        def run() -> None:
            self.action.set_busy(True)
            QTimer.singleShot(700, self._action_done)

        self.action.triggered.connect(run)
        layout.addWidget(self.action)
        row = QHBoxLayout()
        for style in ("info", "success", "warning", "error"):
            row.addWidget(InfoLabel(f"Hinweis „{style}“", style=style))
        layout.addLayout(row)
        self.connection = ServerConnectionEditor(endpoints=["/api/v1", "/api/v2"])
        self.connection.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
        self.connection.test_requested.connect(lambda payload: self._connection("test", payload))
        self.connection.apply_requested.connect(lambda payload: self._connection("apply", payload))
        layout.addWidget(self.connection)
        status = StatusLabel()
        status.show_message("StatusLabel: Meldung mit Symbol und Farbe", "success")
        layout.addWidget(status)
        # ProtectedGroupBox + AuthWidget: zwei Einzeldateien zusammen, Prüfung durch die „Anwendung“ (hier: TestLab)
        self.protected = ProtectedGroupBox("ProtectedGroupBox mit AuthWidget")
        self.auth = AuthWidget([("key", "Dummy-Schlüssel", True)])
        self.auth.auth_requested.connect(self._auth)
        self.auth.lock_requested.connect(self._lock)
        self.auth.credentials_edited.connect(self._lock)
        self.protected.set_header_widget(self.auth)
        self.protected.set_summary("2 Einstellungen")
        protected_switch = SwitchEditor(on_text="Wartungsmodus an", off_text="Wartungsmodus aus")
        protected_spin = IntSpinBox()
        protected_spin.configure(minimum=1, maximum=16)
        protected_spin.set_value(4)
        self.protected.add_widget(protected_switch)
        self.protected.add_widget(protected_spin)
        layout.addWidget(self.protected)
        return box

    def _lock(self) -> None:
        self.auth.set_state("locked")
        self.protected.set_locked(True)

    def _action_done(self) -> None:
        self.action.set_busy(False)
        self.action.show_result(True, "Simulierte Aktion beendet")

    def _connection(self, kind: str, payload: dict) -> None:
        self.connection.set_busy(kind)
        ok = "fail" not in payload["address"]
        text = f"{payload['url']} {'erreichbar' if ok else 'nicht erreichbar'} (simuliert)"
        QTimer.singleShot(600, lambda: self.connection.show_result(ok, text))

    def _auth(self, credentials: dict) -> None:
        self.auth.set_state("checking")
        ok = credentials["key"] == DUMMY_LOCAL_KEY

        def finish() -> None:
            if self.auth.state() == "checking":
                self.auth.set_state("granted" if ok else "failed", "" if ok else "Falscher Dummy-Schlüssel")
                self.protected.set_locked(not ok)

        QTimer.singleShot(500, finish)
