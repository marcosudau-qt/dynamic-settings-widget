"""TestLab-Hauptfenster: verwendet ausschließlich die reale Bibliothek."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import (
    OVERRIDE_ENV,
    ActionResult,
    DefinitionError,
    LoadResult,
    LogEvent,
    SettingsDialog,
    SettingsPanel,
    SettingsSession,
    default_registry,
    load_definitions,
)
from ..adapters.base import AdapterError
from ..widgets import InfoLabel
from ..standalone import SoundSelectionWidget
from .dummy import DUMMY_INNER_KEY, DUMMY_LOCAL_KEY, WRITE_MODES, DummyAdapter, demo_parameters
from .extensions import register_testlab_types
from .gallery import GalleryWidget
from .http_adapter import ConnectionAdapter, HttpTestAdapter
from .http_server import DEFAULT_PORT, DUMMY_CREDENTIALS, FAIL_MODES
from .structured import PROFILE as STRUCTURED_PROFILE, StructuredDemoAdapter, open_structured_profile
from .voice_v2 import PROFILE as VOICE_PROFILE, VoiceDemoAdapter, open_profile

RESOURCE_ROOT = Path(__file__).parent
DEFINITIONS = RESOURCE_ROOT / "definitions"
BASES = {
    "Demo (Client/Server)": "demo.json",
    "Galerie (generiert)": "gallery.json",
    "Fehlerhafte Basisdefinition": "broken_base.json",
    "Voice STT V2 (Offline)": VOICE_PROFILE,
    "Strukturierte Einstellungen (Offline)": STRUCTURED_PROFILE,
}
OVERRIDES = {
    "Kein Override": "",
    f"Umgebungsvariable {OVERRIDE_ENV}": "<env>",
    "Beispiel-Override": "override_example.json",
    "Fehlerhaft: ungültige Verweise": "override_invalid.json",
    "Fehlerhaft: schwächt Grenzen ab": "override_weaken.json",
    "Fehlerhaft: JSON-Syntax": "override_syntax_error.json",
}


class MonitorWidget(QWidget):
    """Ereignis- und Wertemonitor. Die Sitzung liefert bereits geschwärzte Daten."""

    MAX_ROWS = 1500

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        self.filter = QComboBox(self)
        self.filter.addItem("Alle Ereignisse", "")
        for text, kinds in (
            ("Bearbeitung & Übernahme", "edit,submit,result,state"),
            ("Aktionen", "action,action_result,custom"),
            ("Werte & Abrufe", "value,read,choices,metadata,late"),
            ("Berechtigungen", "auth,permission"),
            ("Verbindung & Fehler", "status,error,context,lifecycle,late"),
        ):
            self.filter.addItem(text, kinds)
        self.filter.currentIndexChanged.connect(self._apply_filter)
        clear = QPushButton("Leeren", self)
        bar.addWidget(self.filter, 1)
        bar.addWidget(clear)
        layout.addLayout(bar)
        self.tabs = QTabWidget(self)
        self.tree = QTreeWidget(self)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setHeaderLabels(["Zeit", "Art", "Ziel", "Meldung", "Daten"])
        for column, width in enumerate((90, 85, 170, 230, 220)):
            self.tree.setColumnWidth(column, width)
        clear.clicked.connect(self.tree.clear)
        self.json = QPlainTextEdit(self)
        self.json.setReadOnly(True)
        self.json.setFont(QFont("Consolas", 9))
        self.json.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diagnostics = QPlainTextEdit(self)
        self.diagnostics.setReadOnly(True)
        self.tabs.addTab(self.tree, "Ereignisse")
        self.tabs.addTab(self.json, "Werte (JSON)")
        self.tabs.addTab(self.diagnostics, "Diagnosen")
        layout.addWidget(self.tabs, 1)

    def add(self, event: LogEvent) -> None:
        data = "" if event.data is None else json.dumps(event.data, ensure_ascii=False, default=str)
        item = QTreeWidgetItem([event.time.strftime("%H:%M:%S.%f")[:-3], event.kind, event.target, event.message, data])
        item.setToolTip(3, event.message)
        item.setToolTip(4, data)
        self.tree.addTopLevelItem(item)
        item.setHidden(not self._matches(event.kind))
        if self.tree.topLevelItemCount() > self.MAX_ROWS:
            self.tree.takeTopLevelItem(0)
        self.tree.scrollToBottom()

    def _matches(self, kind: str) -> bool:
        kinds = self.filter.currentData()
        return not kinds or kind in kinds.split(",")

    def _apply_filter(self) -> None:
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            item.setHidden(not self._matches(item.text(1)))

    def text(self) -> str:
        """Gesamter sichtbarer Inhalt (für Prüfungen auf Geheimnisse)."""
        rows = []
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            rows.append("\t".join(item.text(c) for c in range(5)))
        return "\n".join([*rows, self.json.toPlainText(), self.diagnostics.toPlainText()])


class TestLabWindow(QMainWindow):
    __test__ = False

    def __init__(self, *, port: int = DEFAULT_PORT, start_server: bool = True, profile: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Dynamic Settings – TestLab")
        self._fit_to_screen()
        self.registry = register_testlab_types(default_registry(resource_root=RESOURCE_ROOT))
        self.session: SettingsSession | None = None
        self.panel: SettingsPanel | None = None
        self.loaded: LoadResult | None = None
        self.memory: DummyAdapter | None = None
        self.http: HttpTestAdapter | None = None
        self.server: QProcess | None = None
        self.server_output: list[str] = []
        self._closing = False
        self._log_window: QPlainTextEdit | None = None

        self.monitor = MonitorWidget(self)
        self._build_center()
        if profile in (VOICE_PROFILE, STRUCTURED_PROFILE):
            self.base_combo.setCurrentIndex(self.base_combo.findData(profile))
        self._build_docks(port)
        self._build_menu()

        self._json_timer = QTimer(self)
        self._json_timer.setSingleShot(True)
        self._json_timer.setInterval(150)
        self._json_timer.timeout.connect(self._update_json)
        if start_server and profile not in (VOICE_PROFILE, STRUCTURED_PROFILE):
            self.start_server()
        self.generate()

    # -- Aufbau -----------------------------------------------------------------------------
    def _fit_to_screen(self) -> None:
        """Höchstens 1440×900, aber nie größer als der verfügbare Bildschirm (z. B. 1080p bei 150 %)."""
        screen = QGuiApplication.primaryScreen()
        width, height = 1440, 900
        if screen is not None:
            area = screen.availableGeometry()
            width, height = min(width, int(area.width() * 0.95)), min(height, int(area.height() * 0.92))
        self.resize(width, height)

    def _build_center(self) -> None:
        center = QWidget(self)
        layout = QVBoxLayout(center)
        base_bar, override_bar = QHBoxLayout(), QHBoxLayout()
        self.base_combo = QComboBox(center)
        for text, name in BASES.items():
            self.base_combo.addItem(text, name if name in (VOICE_PROFILE, STRUCTURED_PROFILE) else str(DEFINITIONS / name))
        self.override_combo = QComboBox(center)
        for text, name in OVERRIDES.items():
            self.override_combo.addItem(text, name if name in ("", "<env>") else str(DEFINITIONS / name))
        if os.environ.get(OVERRIDE_ENV):
            self.override_combo.setCurrentIndex(1)
        for combo in (self.base_combo, self.override_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)
            combo.activated.connect(lambda _: self.generate())
        self.open_base = QPushButton("Datei …", center)
        self.open_base.clicked.connect(lambda: self._choose_file(self.base_combo, "Basisdefinition"))
        self.open_override = QPushButton("Datei …", center)
        self.open_override.clicked.connect(lambda: self._choose_file(self.override_combo, "Override"))
        self.generate_button = QPushButton("Neu generieren", center)
        self.generate_button.clicked.connect(self.generate)
        self.dialog_button = QPushButton("Als Dialog öffnen", center)
        self.dialog_button.clicked.connect(self.open_dialog)
        for bar, text, combo, opener, button in (
            (base_bar, "Basis", self.base_combo, self.open_base, self.generate_button),
            (override_bar, "Override", self.override_combo, self.open_override, self.dialog_button),
        ):
            label = QLabel(text, center)
            label.setFixedWidth(62)
            button.setMinimumWidth(150)
            bar.addWidget(label)
            bar.addWidget(combo, 1)
            bar.addWidget(opener)
            bar.addWidget(button)
            layout.addLayout(bar)
        self.load_status = InfoLabel("", center, style="plain")
        layout.addWidget(self.load_status)
        self.tabs = QTabWidget(center)
        self.generated_host = QWidget()
        host_layout = QVBoxLayout(self.generated_host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.generated_host, "Generierte Oberfläche")
        self.gallery = GalleryWidget()
        self.tabs.addTab(self.gallery, "Einzelne Widgets")
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(center)

    def _build_docks(self, port: int) -> None:
        monitor_dock = QDockWidget("Monitor", self)
        monitor_dock.setObjectName("monitor")
        monitor_dock.setWidget(self.monitor)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, monitor_dock)
        scenario_dock = QDockWidget("Szenarien", self)
        scenario_dock.setObjectName("scenarios")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scenarios = self._scenario_widget(port)
        for combo in scenarios.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(9)
        scroll.setWidget(scenarios)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(scenarios.minimumSizeHint().width() + 24)
        scenario_dock.setWidget(scroll)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, scenario_dock)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        # Die generierte Oberfläche ist der Prüfgegenstand: Der Monitor bekommt höchstens ein Fünftel der Höhe.
        self.resizeDocks([monitor_dock], [max(120, min(230, self.height() // 5))], Qt.Orientation.Vertical)
        self.resizeDocks([scenario_dock], [380], Qt.Orientation.Horizontal)
        self._docks = (monitor_dock, scenario_dock)

    def _scenario_widget(self, port: int) -> QWidget:
        host = QWidget()
        layout = QVBoxLayout(host)

        def button(text: str, handler, target) -> QPushButton:
            widget = QPushButton(text)
            widget.clicked.connect(lambda _=False: handler())
            target.addRow(widget)
            return widget

        # -- Dummy --
        box = QGroupBox("In-Memory-Dummy")
        form = QFormLayout(box)
        self.memory_latency = QSpinBox()
        self.memory_latency.setRange(0, 10000)
        self.memory_latency.setSingleStep(250)
        self.memory_latency.setValue(250)
        self.memory_latency.setSuffix(" ms")
        self.memory_mode = QComboBox()
        for key, text in WRITE_MODES.items():
            self.memory_mode.addItem(text, key)
        self.memory_auth = QComboBox()
        for key, text in (("normal", "Normal prüfen"), ("deny", "Immer ablehnen"), ("error", "Prüfstelle gestört")):
            self.memory_auth.addItem(text, key)
        self.memory_effect = QSpinBox()
        self.memory_effect.setRange(0, 60)
        self.memory_effect.setSpecialValueText("nur manuell")
        self.memory_effect.setSuffix(" s")
        self.memory_offline = QCheckBox("Offline")
        form.addRow("Verzögerung", self.memory_latency)
        form.addRow("Schreiben", self.memory_mode)
        form.addRow("Anmeldung", self.memory_auth)
        form.addRow("Wirksam nach", self.memory_effect)
        form.addRow(self.memory_offline)
        self.memory_latency.valueChanged.connect(self._apply_memory_scenario)
        self.memory_mode.currentIndexChanged.connect(self._apply_memory_scenario)
        self.memory_auth.currentIndexChanged.connect(self._apply_memory_scenario)
        self.memory_effect.valueChanged.connect(self._apply_memory_scenario)
        self.memory_offline.toggled.connect(lambda on: self.memory and self.memory.set_offline(on))
        button("Ausstehendes wirksam machen", lambda: self.memory and self.memory.activate(), form)
        button("Fremdänderung an Werten", self._memory_external_change, form)
        button("Auswahllisten ändern", self._memory_change_lists, form)
        button("Ungültigen Wert melden", self._memory_invalid_value, form)
        button("Berechtigungen entziehen", self._memory_revoke, form)
        self.memory_operator = QCheckBox("Externe Rolle „operator“ erteilt")
        self.memory_operator.toggled.connect(lambda on: self.memory and self.memory.set_permission("operator", on, "Rolle geändert"))
        form.addRow(self.memory_operator)
        layout.addWidget(box)

        # -- HTTP --
        box = QGroupBox("HTTP-Testserver")
        form = QFormLayout(box)
        self.server_port = QSpinBox()
        self.server_port.setRange(1024, 65535)
        self.server_port.setValue(port)
        self.server_status = QLabel("gestoppt")
        self.server_status.setWordWrap(True)
        self.server_toggle = QPushButton("Server starten")
        self.server_toggle.clicked.connect(self._toggle_server)
        self.http_latency = QSpinBox()
        self.http_latency.setRange(0, 10000)
        self.http_latency.setSingleStep(250)
        self.http_latency.setSuffix(" ms")
        self.http_fail = QComboBox()
        labels = {
            "none": "Kein Fehler",
            "http500": "HTTP 500",
            "drop_before": "Abbruch vor Ausführung",
            "drop_after": "Abbruch nach Ausführung",
            "malformed": "Unlesbare Antwort",
            "reject": "Änderungen ablehnen",
            "timeout": "Zeitüberschreitung",
        }
        for mode in FAIL_MODES:
            self.http_fail.addItem(labels[mode], mode)
        form.addRow("Port", self.server_port)
        form.addRow(self.server_toggle)
        form.addRow("Zustand", self.server_status)
        form.addRow("Verzögerung", self.http_latency)
        form.addRow("Fehlerfall", self.http_fail)
        self.http_latency.valueChanged.connect(lambda v: self.control(latency_ms=v))
        self.http_fail.currentIndexChanged.connect(lambda _: self.control(fail=self.http_fail.currentData()))
        button("Nächste Aktivierung", lambda: self.control(activate=True), form)
        button("Fremdänderung (Zeitlimit = 77)", lambda: self.control(set={"session.timeout": 77}), form)
        button("Neuen Parameter hinzufügen", self._http_add_parameter, form)
        button("Auswahlliste ändern", self._http_change_list, form)
        button("Admin-Freigabe entziehen", lambda: self.control(revoke="admin"), form)
        button("Neue Serverinstanz simulieren", lambda: self.control(new_instance=True), form)
        self.http_operator = QCheckBox("Externe Rolle „operator“ erteilt")
        self.http_operator.toggled.connect(lambda on: self.control(operator=on))
        form.addRow(self.http_operator)
        layout.addWidget(box)

        box = QGroupBox("Dummy-Zugangsdaten (nur TestLab)")
        form = QFormLayout(box)
        admin, superadmin = DUMMY_CREDENTIALS["admin"], DUMMY_CREDENTIALS["superadmin"]
        for label, text in (
            ("Serverstandards", admin["key"]),
            ("Gefahrenbereich", f"{superadmin['user']} / {superadmin['key']}"),
            ("Galerie", DUMMY_LOCAL_KEY),
            ("Galerie innen", DUMMY_INNER_KEY),
        ):
            value = QLabel(text)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(label, value)
        layout.addWidget(box)
        layout.addStretch(1)
        return host

    def _build_menu(self) -> None:
        view = self.menuBar().addMenu("&Ansicht")
        group = QActionGroup(self)
        for text, scheme in (
            ("System", Qt.ColorScheme.Unknown),
            ("Hell", Qt.ColorScheme.Light),
            ("Dunkel", Qt.ColorScheme.Dark),
        ):
            action = QAction(text, self, checkable=True)
            action.triggered.connect(lambda _=False, s=scheme: self.set_color_scheme(s))
            action.setChecked(scheme == Qt.ColorScheme.Unknown)
            group.addAction(action)
            view.addAction(action)
        view.addSeparator()
        for text, size in (("Klein (900 × 600)", (900, 600)), ("Mittel (1200 × 800)", (1200, 800)), ("Groß (1600 × 1000)", (1600, 1000))):
            action = QAction(text, self)
            action.triggered.connect(lambda _=False, s=size: self.resize(*s))
            view.addAction(action)
        view.addSeparator()
        refresh = view.addAction("Soundkataloge neu einlesen")
        refresh.triggered.connect(self.refresh_sound_catalogs)
        modes = view.addMenu("Editor-Darstellung")
        for text, mode in (("Mischdefinition", None), ("A · Immer sichtbar", "always_visible"),
                           ("B · Inline", "inline"), ("C · Aufklappbar", "expandable")):
            modes.addAction(text, lambda value=mode: self.panel and self.panel.view.set_presentation_mode(value))
        for dock in self._docks:
            view.addAction(dock.toggleViewAction())

    def refresh_sound_catalogs(self) -> None:
        for editor in self.findChildren(SoundSelectionWidget):
            editor.refresh_sounds()

    def set_color_scheme(self, scheme: Qt.ColorScheme) -> None:
        QApplication.styleHints().setColorScheme(scheme)

    # -- Definition laden -----------------------------------------------------------------------
    def _choose_file(self, combo: QComboBox, title: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, f"{title} öffnen", str(DEFINITIONS), "JSON (*.json)")
        if path:
            combo.addItem(Path(path).name, path)
            combo.setCurrentIndex(combo.count() - 1)
            self.generate()

    def generate(self) -> None:
        """Lädt die gewählten Definitionen und erzeugt die Oberfläche vollständig neu."""
        base = self.base_combo.currentData()
        override = self.override_combo.currentData()
        voice = base == VOICE_PROFILE
        structured = base == STRUCTURED_PROFILE
        offline_profile = voice or structured
        if offline_profile and self.server is not None:
            self.stop_server()
        source = override if override not in ("", "<env>") else None
        memory = None
        try:
            if voice:
                loaded, memory = open_profile(self.registry, source, use_env=override == "<env>")
            elif structured:
                loaded, memory = open_structured_profile(self.registry, source, use_env=override == "<env>")
            else:
                loaded = load_definitions(base, source, registry=self.registry, use_env=override == "<env>")
        except DefinitionError as exc:
            # Sicherer Zustand: keine teilweise Oberfläche, nur die verständlichen Fehler.
            self._teardown()
            self.loaded = None
            self.load_status.set_text(f"Definition nicht verwendbar – {len(exc.diagnostics)} Meldung(en):\n{exc}", "error")
            self.monitor.diagnostics.setPlainText(str(exc))
            self.monitor.json.clear()
            self.dialog_button.setEnabled(False)
            return
        self._teardown()
        self.loaded = loaded
        if memory is None:
            gallery = "http" not in loaded.tree.adapters
            memory = DummyAdapter(parameters={k: p for k, p in demo_parameters().items() if k.startswith("gallery.") == gallery})
        self.memory = memory
        self._apply_memory_scenario()
        adapters: list[Any] = [self.memory]
        self.http = None
        if "http" in loaded.tree.adapters:
            self.http = HttpTestAdapter(url=f"http://127.0.0.1:{self.server_port.value()}/api/v1")
            adapters += [self.http, ConnectionAdapter(self.http)]
        self.session = SettingsSession(loaded.tree, adapters, operation_timeout=15, parent=self)
        if voice:
            memory.wire(self.session)
            self.monitor.tree.clear()
            self.monitor.json.clear()
        self.session.event_logged.connect(self._monitor_event)
        self.session.event_logged.connect(lambda _: self._json_timer.start())
        self.session.auth_changed.connect(lambda *_: self._json_timer.start())
        self.session.diagnostics_changed.connect(self._update_diagnostics)
        self.session.register_action("open_logs", self._open_logs)
        self.panel = SettingsPanel(self.session, self.registry, diagnostics=loaded.diagnostics)
        self.server_toggle.setEnabled(not offline_profile)
        self.panel.accepted.connect(lambda: self.panel and self.panel.status.show_message("OK: alles übernommen", "success"))
        self.generated_host.layout().addWidget(self.panel)
        self.session.start()
        if self.memory_operator.isChecked():
            self.memory.set_permission("operator", True, "Rolle geändert")
        if self.memory_offline.isChecked():
            self.memory.set_offline(True)
        if loaded.override_error is not None:
            self.load_status.set_text(
                "Override verworfen, es gilt die Basisdefinition:\n" + str(loaded.override_error), "error"
            )
        elif loaded.override_applied:
            self.load_status.set_text(f"Basis mit Override: {', '.join(Path(s).name for s in loaded.override_sources)}", "success")
        elif voice:
            self.load_status.set_text(
                "Voice STT V2 · Quellstandards und Dummy-Werte im RAM · Admin-Dummy-Key dummy-local", "info"
            )
        elif structured:
            self.load_status.set_text("Strukturierte Einstellungen · Beispielspeicher", "info")
        else:
            self.load_status.set_text(f"Basisdefinition: {Path(loaded.base_source).name}", "info")
        self.dialog_button.setEnabled(True)
        self._update_diagnostics()

    def _teardown(self) -> None:
        if self.panel is not None:
            self.generated_host.layout().removeWidget(self.panel)
            self.panel.hide()
            self.panel.deleteLater()
            self.panel = None
        if self.session is not None:
            self.session.close()
            self.session.deleteLater()
            self.session = None

    def _update_diagnostics(self) -> None:
        if self.session is None or self.loaded is None:
            return
        items = [*self.loaded.diagnostics, *self.session.diagnostics]
        self.monitor.diagnostics.setPlainText("\n".join(str(d) for d in items) or "Keine Diagnosen")

    def _update_json(self) -> None:
        if self.session is not None:
            self.monitor.json.setPlainText(json.dumps(self.session.values(), ensure_ascii=False, indent=2, default=str))

    def _monitor_event(self, event: LogEvent) -> None:
        if isinstance(self.memory, VoiceDemoAdapter) and event.target.startswith(
            ("/admin/", "memory:admin.", "memory:server.")
        ):
            event = replace(event, message="Geschützter Vorgang", data=None)
        self.monitor.add(event)

    def open_dialog(self) -> SettingsDialog | None:
        if self.session is None or self.loaded is None:
            return None
        dialog = SettingsDialog(self.session, self.registry, self, diagnostics=self.loaded.diagnostics)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()
        return dialog

    def _open_logs(self, params: Any) -> ActionResult:
        window = QPlainTextEdit()
        window.setWindowTitle("Protokoll (Simulation)")
        window.setReadOnly(True)
        window.setPlainText("Fachlich eigenständiges Fenster, über eine Aktion geöffnet.\n\n" + self.monitor.text()[:20000])
        window.resize(700, 400)
        window.show()
        self._log_window = window
        return ActionResult(True, "Protokollfenster geöffnet")

    # -- Szenarien: Dummy -------------------------------------------------------------------------
    def _apply_memory_scenario(self) -> None:
        if self.memory is None:
            return
        scenario = self.memory.scenario
        scenario.latency = self.memory_latency.value() / 1000
        scenario.write_mode = self.memory_mode.currentData()
        scenario.auth_mode = self.memory_auth.currentData()
        scenario.effect_delay = self.memory_effect.value() or None

    def _memory_external_change(self) -> None:
        if self.memory is None:
            return
        if isinstance(self.memory, VoiceDemoAdapter):
            key = "session.activation.initialSpeechTimeoutMs"
            self.memory.set_value(key, 17000)
            return
        if isinstance(self.memory, StructuredDemoAdapter):
            self.memory.set_value("paths", ["extern"])
            return
        for key, value in (("audio.gain", 7.5), ("gallery.int", 9), ("clipboard.delay", 1000)):
            if key in self.memory.parameters:
                self.memory.set_value(key, value)

    def _memory_change_lists(self) -> None:
        if self.memory is None:
            return
        if isinstance(self.memory, VoiceDemoAdapter):
            self.memory.change_wake_availability()
            return
        self.memory.set_choices(
            "audio_devices",
            [{"value": "default", "label": "Standardgerät"}, {"value": "usb-9", "label": "Neu angeschlossenes USB-Mikrofon"}],
        )

    def _memory_invalid_value(self) -> None:
        if self.memory is None:
            return
        if isinstance(self.memory, VoiceDemoAdapter):
            self.memory.set_value("session.activation.initialSpeechTimeoutMs", 50)
            return
        for key, value in (("gallery.int", 99), ("appearance.font_size", "groß")):
            if key in self.memory.parameters:
                self.memory.set_value(key, value)

    def _memory_revoke(self) -> None:
        if self.memory is None:
            return
        for scope in ("local_admin", "inner"):
            self.memory.set_permission(scope, False, "Vom Adapter entzogen")
        self.memory_operator.setChecked(False)

    # -- Szenarien: HTTP ----------------------------------------------------------------------------
    def control(self, **command: Any) -> bool:
        """Steuert den Testserver über dessen Steuerendpunkt."""
        if self.http is None or self._closing:
            return False
        try:
            self.http.control(**command)
        except AdapterError as exc:
            if self.session is not None:
                self.session.log("error", "Szenario", f"Steuerung nicht möglich: {exc}")
            return False
        return True

    def _http_add_parameter(self) -> None:
        self.control(
            add_parameter={
                "key": "extra.new_threshold",
                "type": "float",
                "value": 0.25,
                "constraints": {"min": 0, "max": 1},
                "label": "Neuer Schwellwert",
                "description": "Zur Laufzeit hinzugekommen",
            }
        )

    def _http_change_list(self) -> None:
        self.control(
            list={
                "name": "languages",
                "options": [
                    {"value": "de", "label": "Deutsch"},
                    {"value": "en", "label": "Englisch"},
                    {"value": "es", "label": "Spanisch (neu)"},
                ],
            }
        )

    def _toggle_server(self) -> None:
        if self.server is not None and self.server.state() != QProcess.ProcessState.NotRunning:
            self.stop_server()
        else:
            self.start_server()

    def start_server(self) -> None:
        """Startet den echten Testserver als eigenen Prozess."""
        process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        environment.insert("PYTHONIOENCODING", "utf-8")
        process.setProcessEnvironment(environment)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(lambda: self._server_output(process))
        process.finished.connect(lambda *_: self._server_finished(process))
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        self.server = process
        self.server_status.setText("startet …")
        self.server_toggle.setText("Server stoppen")
        process.start(
            str(python), ["-m", "dynamic_settings_widget.testlab.http_server", "--port", str(self.server_port.value()), "--quiet"]
        )

    def _server_output(self, process: QProcess) -> None:
        try:
            text = bytes(process.readAllStandardOutput()).decode("utf-8", "replace").strip()
            if text and not self._closing:
                self.server_output.append(text)
                self.server_status.setText(text.splitlines()[-1])
        except RuntimeError:  # Fenster bereits abgebaut (z. B. beim Beenden des Interpreters)
            pass

    def _server_finished(self, process: QProcess) -> None:
        if self._closing or process is not self.server:
            return
        try:
            if "nicht geöffnet" not in self.server_status.text():
                self.server_status.setText("gestoppt")
            self.server_toggle.setText("Server starten")
        except RuntimeError:  # Fenster bereits abgebaut
            pass

    def stop_server(self) -> None:
        if self.server is not None:
            self.server.kill()
            self.server.waitForFinished(2000)

    # -- Ende -----------------------------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:
        self._closing = True
        self._json_timer.stop()
        self._teardown()
        self.stop_server()
        if self._log_window is not None:
            self._log_window.close()
        event.accept()



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dynamic Settings TestLab")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port des lokalen Testservers")
    parser.add_argument("--no-server", action="store_true", help="Testserver nicht automatisch starten")
    parser.add_argument("--profile", choices=(VOICE_PROFILE, STRUCTURED_PROFILE), help="Offline-Beispielprofil öffnen")
    parser.add_argument("--theme", choices=("system", "light", "dark"), default="system")
    parser.add_argument("--style", default="", help="Qt-Stil, z. B. Fusion (Standard: Stil des Systems)")
    args, qt_args = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    if args.style:
        app.setStyle(args.style)
    window = TestLabWindow(port=args.port, start_server=not args.no_server, profile=args.profile)
    if args.theme != "system":
        window.set_color_scheme(Qt.ColorScheme.Light if args.theme == "light" else Qt.ColorScheme.Dark)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
