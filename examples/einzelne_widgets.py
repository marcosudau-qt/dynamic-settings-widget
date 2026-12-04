"""Einzelne Widgets ohne Definition, Sitzung oder Adapter verwenden."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFormLayout, QLabel, QWidget

from dynamic_settings_widget import testlab
from dynamic_settings_widget.core.datatypes import Constraints
from dynamic_settings_widget.standalone import SoundSelectionWidget
from dynamic_settings_widget.widgets import HotkeyEditor, ServerConnectionEditor, SliderSpinBox, SwitchEditor


def build() -> QWidget:
    window = QWidget()
    window.setWindowTitle("Einzelne Widgets")
    form = QFormLayout(window)
    shown = QLabel("Noch nichts geändert")

    gain = SliderSpinBox()  # Dezimalzahlen; SliderSpinBox(integer=True) für Ganzzahlen
    gain.set_constraints(Constraints(min=-20, max=20, step=0.5, precision=1, unit="dB"))
    gain.set_value(1.5)
    gain.value_edited.connect(lambda value: shown.setText(f"Verstärkung: {value} dB"))
    form.addRow("Verstärkung", gain)

    switch = SwitchEditor(on_text="Aktiv", off_text="Inaktiv")
    switch.set_value(True)
    switch.value_edited.connect(lambda value: shown.setText(f"Schalter: {value}"))
    form.addRow("Schalter", switch)

    hotkey = HotkeyEditor()
    hotkey.set_constraints(Constraints(optional=True))
    hotkey.set_known_conflicts({"Ctrl+Alt+K": "Andere Funktion"})
    hotkey.add_conflict_checker(lambda sequence: "Fenster schließen" if sequence == "Alt+F4" else None)
    hotkey.value_edited.connect(lambda value: shown.setText(f"Tastenkombination: {value}"))
    form.addRow("Tastenkombination", hotkey)

    connection = ServerConnectionEditor(schemes=["http", "https"], endpoints=["/api/v1", "/api/v2"])
    connection.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
    connection.test_requested.connect(lambda data: connection.show_result(True, f"Würde {data['url']} testen"))
    connection.apply_requested.connect(lambda data: connection.show_result(True, f"Würde {data['url']} übernehmen"))
    form.addRow("Verbindung", connection)

    sounds = SoundSelectionWidget(resource_root=Path(testlab.__file__).parent, bundled_path="assets/sounds")
    sounds.set_value("bundled:Benachrichtigung.wav")
    sounds.value_edited.connect(lambda value: shown.setText(f"Sound: {value or 'Kein Sound'}"))
    form.addRow("Vorschau", sounds)

    form.addRow(shown)
    return window


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = build()
    window.show()
    app.exec()
