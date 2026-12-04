"""Einstellungen in ein eigenes Fenster einbetten: SettingsPanel und SettingsView.

- ``SettingsPanel`` bringt Suche, Diagnosehinweis und die Leiste mit „Übernehmen“,
  „OK“, „Abbrechen“ und „Neu laden“ mit.
- ``SettingsView`` ist nur die generierte Ansicht; Übernehmen steuert die Anwendung
  selbst über ``session.submit()``.

Die Sitzung gehört hier dem Hauptfenster und endet erst mit dessen Schließen.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QPushButton, QTabWidget, QVBoxLayout, QWidget

from dynamic_settings_widget import (
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsPanel,
    SettingsSession,
    SettingsView,
    default_registry,
    load_definitions,
)
from dynamic_settings_widget.widgets import StatusLabel

DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Eingebettete Einstellungen",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "page",
        "children": [
            {
                "id": "editor",
                "type": "group",
                "label": "Editor",
                "children": [
                    {"id": "editor.wrap", "type": "setting", "label": "Zeilen umbrechen", "datatype": "bool", "bind": "editor.wrap"},
                    {
                        "id": "editor.tab_width",
                        "type": "setting",
                        "label": "Tabulatorbreite",
                        "datatype": "int",
                        "bind": "editor.tab_width",
                        "min": 1,
                        "max": 16,
                        "unit": "Zeichen",
                    },
                    {
                        "id": "editor.theme",
                        "type": "setting",
                        "label": "Farbschema",
                        "datatype": "choice",
                        "widget": "choice_buttons",
                        "bind": "editor.theme",
                        "choices": [
                            {"value": "system", "label": "System"},
                            {"value": "light", "label": "Hell"},
                            {"value": "dark", "label": "Dunkel"},
                        ],
                    },
                ],
            }
        ],
    },
}


def create_adapter() -> MemoryAdapter:
    return MemoryAdapter(
        "app",
        {
            "editor.wrap": MemoryParameter(KeyMeta("bool", writable=True), True),
            "editor.tab_width": MemoryParameter(KeyMeta("int", writable=True), 4),
            "editor.theme": MemoryParameter(KeyMeta("choice", writable=True), "system"),
        },
    )


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Eigene Anwendung")
        registry = default_registry()
        loaded = load_definitions(DEFINITION, registry=registry, use_env=False)
        self.session = SettingsSession(loaded.tree, [create_adapter()], parent=self)
        self.session.start()

        tabs = QTabWidget(self)
        # 1) Vollständiges Panel – OK/Abbrechen melden sich über accepted/rejected.
        self.panel = SettingsPanel(self.session, registry, diagnostics=loaded.diagnostics)
        self.panel.accepted.connect(lambda: self.statusBar().showMessage("Übernommen", 3000))
        self.panel.rejected.connect(lambda: self.statusBar().showMessage("Entwürfe verworfen", 3000))
        tabs.addTab(self.panel, "SettingsPanel")

        # 2) Nur die Ansicht – eigene Schaltflächen der Anwendung.
        page = QWidget()
        layout = QVBoxLayout(page)
        self.view = SettingsView(self.session, registry, page)
        layout.addWidget(self.view, 1)
        bar = QHBoxLayout()
        self.status = StatusLabel(page)
        save = QPushButton("Speichern", page)
        save.clicked.connect(self.save)
        discard = QPushButton("Verwerfen", page)
        discard.clicked.connect(self.session.discard_all)
        bar.addWidget(self.status, 1)
        bar.addWidget(discard)
        bar.addWidget(save)
        layout.addLayout(bar)
        tabs.addTab(page, "SettingsView")

        self.setCentralWidget(tabs)
        self.session.submission_finished.connect(lambda report: self.status.show_message(report.summary(), "info"))
        self.resize(640, 420)

    def save(self) -> None:
        if not self.session.dirty:
            self.status.show_message("Keine Änderungen", "info")
            return
        self.session.submit()  # asynchron; Ergebnis kommt über submission_finished

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        self.session.close()
        super().closeEvent(event)


def build() -> MainWindow:
    return MainWindow()


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = build()
    window.show()
    app.exec()
