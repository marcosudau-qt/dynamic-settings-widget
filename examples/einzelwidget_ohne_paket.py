"""Autarke Einzeldateien ohne installiertes Paket verwenden.

Jede Datei aus ``src/dynamic_settings_widget/standalone/`` lässt sich in ein eigenes
Projekt kopieren und dort direkt importieren. Dieses Beispiel tut genau das:
Es lädt die Dateien aus einem Ordner (Standard: der Quellordner im Repository)
und verweigert jeden Import von ``dynamic_settings_widget``.

Aufruf::

    python examples/einzelwidget_ohne_paket.py [ORDNER_MIT_KOPIERTEN_DATEIEN]

Benötigt werden nur Python ≥ 3.11 und PySide6 (``PySide6-Essentials`` genügt).
"""

from __future__ import annotations

import importlib.abc
import sys
from pathlib import Path

DEFAULT_FOLDER = Path(__file__).resolve().parents[1] / "src" / "dynamic_settings_widget" / "standalone"


class _NoPackage(importlib.abc.MetaPathFinder):
    """Belegt die Unabhängigkeit: ``dynamic_settings_widget`` darf nicht importiert werden."""

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "dynamic_settings_widget":
            raise ImportError("Dieses Beispiel nutzt nur die kopierten Einzeldateien")
        return None


def build(folder: Path = DEFAULT_FOLDER):
    sys.meta_path.insert(0, _NoPackage())
    sys.path.insert(0, str(folder))

    from PySide6.QtWidgets import QFormLayout, QLabel, QWidget

    from int_spin_box import IntSpinBox
    from server_connection_editor import ServerConnectionEditor, compose_url
    from slider_spin_box import SliderSpinBox
    from switch_editor import SwitchEditor

    window = QWidget()
    window.setWindowTitle("Einzeldateien ohne Paket")
    form = QFormLayout(window)
    shown = QLabel("Noch nichts geändert")

    gain = SliderSpinBox()
    gain.configure(minimum=-20, maximum=20, step=0.5, precision=1, unit="dB")
    gain.set_value(1.5)
    gain.value_edited.connect(lambda value: shown.setText(f"Verstärkung: {value} dB"))
    form.addRow("Verstärkung", gain)

    delay = IntSpinBox()
    delay.configure(minimum=0, maximum=5000, step=50, unit="ms")
    delay.set_value(250)
    delay.value_edited.connect(lambda value: shown.setText(f"Verzögerung: {value} ms"))
    form.addRow("Verzögerung", delay)

    switch = SwitchEditor(on_text="Aktiv", off_text="Inaktiv")
    switch.set_value(True)
    switch.value_edited.connect(lambda value: shown.setText(f"Schalter: {value}"))
    form.addRow("Schalter", switch)

    server = ServerConnectionEditor(endpoints=["/api/v1", "/api/v2"])
    server.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
    # Das Widget baut selbst keine Verbindung auf; die Anwendung entscheidet.
    server.test_requested.connect(lambda data: server.show_result(True, f"Würde {data['url']} testen"))
    form.addRow("Server", server)

    form.addRow(QLabel(f"compose_url: {compose_url('example.org', '/api')}"))
    form.addRow(shown)
    return window


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = build(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER)
    window.show()
    app.exec()
