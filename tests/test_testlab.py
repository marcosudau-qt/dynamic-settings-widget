"""TestLab-Fenster mit echtem Serverprozess."""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QProcess, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton

from dynamic_settings_widget import OVERRIDE_ENV, SettingsPanel, SettingsView, Status
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.dummy import DUMMY_INNER_KEY, DUMMY_LOCAL_KEY
from dynamic_settings_widget.testlab.gallery import EDITORS
from dynamic_settings_widget.testlab.http_server import DUMMY_CREDENTIALS
from dynamic_settings_widget.widgets import theme

from conftest import pump, wait_until
from test_definitions import DEFS


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def lab(app):
    window = TestLabWindow(port=free_port())
    window.memory_latency.setValue(0)
    window.show()
    wait_until(lambda: window.session.state("session.timeout").status is Status.CLEAN, timeout=20)
    wait_until(lambda: not any(op.kind in ("read", "describe", "choices") for op in window.session._ops.values()))
    yield window
    window.close()


def choose(combo: QComboBox, text: str) -> None:
    index = next(i for i in range(combo.count()) if text in combo.itemText(i))
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def click(window, text):
    next(b for b in window.findChildren(QPushButton) if b.text() == text).click()


def loaded(window, element_id):
    wait_until(lambda: window.session.state(element_id).known, timeout=8)


def test_lab_uses_real_renderer_and_both_adapters(lab):
    assert isinstance(lab.panel, SettingsPanel) and isinstance(lab.panel.view, SettingsView)
    assert lab.server.state() == QProcess.ProcessState.Running
    tabs = lab.panel.view.root_widget.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Client", "Server"]
    assert set(lab.session.adapters) == {"memory", "http", "connection"}


def test_edit_apply_is_visible_in_monitor_and_json(lab):
    row = lab.panel.view.widgets["clipboard.delay"]
    row.editor.spin_box.setValue(500)
    lab.panel.apply_button.click()
    wait_until(lambda: lab.memory.parameters["clipboard.delay"].value == 500)
    lab.panel.view.widgets["audio.mic_test"].widget.button.click()
    wait_until(lambda: "Simulierter Mikrofontest" in lab.panel.view.widgets["audio.mic_test"].widget.result_text())
    pump(0.3)
    text = lab.monitor.text()
    for needle in ("edit\t", "submit\t", "result\t", "action\t", "action_result\t", "state\t", "read\t"):
        assert needle in text, needle
    values = json.loads(lab.monitor.json.toPlainText())
    assert values["memory:clipboard.delay"]["wirksam"] == 500


def test_http_roundtrip_through_ui(lab):
    row = lab.panel.view.widgets["session.timeout"]
    lab.panel.view.navigate_to("session.timeout")
    row.editor.spin_box.setValue(60)
    lab.panel.apply_button.click()
    wait_until(lambda: lab.session.state("session.timeout").effective == 60)
    click(lab, "Fremdänderung (Zeitlimit = 77)")
    wait_until(lambda: row.editor.value() == 77)
    click(lab, "Neuen Parameter hinzufügen")
    wait_until(lambda: "auto.http.extra.new_threshold" in lab.panel.view.widgets)


def test_auth_through_ui_and_no_secret_anywhere(lab, caplog):
    caplog.set_level(logging.DEBUG)
    view = lab.panel.view
    view.navigate_to("administration.defaults")
    auth = view.widgets["administration.defaults"].auth_panel.widget
    for key in ("voellig-falsch-123", DUMMY_CREDENTIALS["admin"]["key"]):
        QTest.keyClicks(auth.input("key")._edit, key)
        auth._unlock.click()
        wait_until(lambda: auth.state() in ("failed", "granted"), timeout=8)
    assert auth.state() == "granted" and view.widgets["defaults.max_sessions"].editor.isEnabled()
    row = view.widgets["defaults.service_key"]
    QTest.keyClicks(row.editor._edit, "neuer-geheimer-dienst")
    lab.panel.apply_button.click()
    wait_until(lambda: lab.session.state("defaults.service_key").status is Status.CLEAN and not lab.session.dirty)
    click(lab, "Admin-Freigabe entziehen")
    wait_until(lambda: auth.state() == "locked")
    pump(0.3)
    text = lab.monitor.text() + caplog.text + "\n".join(lab.server_output) + repr(lab.session.values())
    for secret in ("voellig-falsch-123", DUMMY_CREDENTIALS["admin"]["key"], "neuer-geheimer-dienst", "dummy-gespeichert"):
        assert secret not in text, secret


def test_scenarios_rejection_unknown_and_offline(lab):
    session, row = lab.session, lab.panel.view.widgets["clipboard.delay"]
    for mode, status in (("reject", Status.REJECTED), ("unavailable", Status.REJECTED), ("lost", Status.UNKNOWN), ("conflict", Status.CONFLICT)):
        lab.memory_mode.setCurrentIndex(lab.memory_mode.findData(mode))
        row.editor.spin_box.setValue(1000)
        report = lab.panel.apply()
        wait_until(lambda: report.finished)
        pump(0.1)
        assert session.state("clipboard.delay").status is status, mode
        session.discard("clipboard.delay")
        lab.memory_mode.setCurrentIndex(0)
        session.reload("memory")
        wait_until(lambda: session.state("clipboard.delay").status is Status.CLEAN)
    lab.memory_offline.setChecked(True)
    wait_until(lambda: "Nicht verbunden" in lab.panel.view.widgets["diagnostics.memory_status"].widget.text())
    lab.memory_offline.setChecked(False)
    wait_until(lambda: "Verbunden" in lab.panel.view.widgets["diagnostics.memory_status"].widget.text())


def test_deferred_effect_with_delay(lab):
    lab.memory_effect.setValue(1)
    lab.panel.view.widgets["audio.gain"].editor.slider.setValue(60)
    report = lab.panel.apply()
    wait_until(lambda: report.finished)
    state = lab.session.state("audio.gain")
    assert state.status is Status.PENDING
    wait_until(lambda: state.status is Status.CLEAN, timeout=4)
    assert state.effective == 10.0


def test_example_override_and_faulty_overrides(lab):
    choose(lab.override_combo, "Beispiel")
    loaded(lab, "session.timeout")
    assert "Basis mit Override" in lab.load_status.text()
    assert "override.hint" in lab.panel.view.widgets
    wait_until(lambda: lab.session.access("defaults.max_sessions").locked)
    for name in ("ungültige Verweise", "schwächt", "Syntax"):
        choose(lab.override_combo, name)
        assert "Override verworfen" in lab.load_status.text() and lab.panel is not None
        assert "override.hint" not in lab.panel.view.widgets
        assert "override-rejected" in lab.monitor.diagnostics.toPlainText()


def test_override_from_environment(lab, monkeypatch):
    monkeypatch.setenv(OVERRIDE_ENV, str(DEFS / "override_example.json"))
    choose(lab.override_combo, "Umgebungsvariable")
    assert lab.loaded.override_applied and "override.hint" in lab.panel.view.widgets


def test_broken_base_is_safe_and_recoverable(lab):
    choose(lab.base_combo, "Fehlerhafte")
    assert lab.panel is None and lab.session is None and "nicht verwendbar" in lab.load_status.text()
    assert not lab.dialog_button.isEnabled()
    for handler in (lab._memory_external_change, lab._memory_revoke, lab._memory_invalid_value, lab.generate):
        handler()
    choose(lab.base_combo, "Demo")
    assert lab.panel is not None and lab.dialog_button.isEnabled()


def test_gallery_definition_and_regeneration(lab):
    choose(lab.base_combo, "Galerie")
    loaded(lab, "gallery.int")
    for _ in range(3):
        lab.generate_button.click()
    loaded(lab, "gallery.int")
    click(lab, "Ungültigen Wert melden")
    wait_until(lambda: "Ungültig" in lab.panel.view.widgets["gallery.int"].chip_text())


def test_standalone_gallery_covers_all_widgets(lab):
    # Vier generische F3-Komponenten ergänzen die zuvor 28 Galerieeinträge.
    assert set(lab.gallery.editors) == set(EDITORS) and len(EDITORS) == 32
    from dynamic_settings_widget import standalone

    shown = {type(e) for e in lab.gallery.editors.values()} | {type(lab.gallery.action), type(lab.gallery.auth),
                                                               type(lab.gallery.connection), type(lab.gallery.protected)}  # fmt: skip
    for name in ("TextEditor", "EditableLabel", "PasswordEditor", "IntSpinBox", "FloatSpinBox", "SliderSpinBox",
                 "HotkeyEditor", "CheckBoxEditor", "SwitchEditor", "DropdownEditor", "ChoiceButtonsEditor",
                 "MultiChoiceEditor", "ColorEditor", "FontEditor", "PathEditor", "ServerConnectionEditor",
                 "ExactIntEditor", "TypedListEditor", "StringMapEditor", "StructureViewer",
                 "ActionButton", "AuthWidget", "ProtectedGroupBox"):  # fmt: skip
        assert getattr(standalone, name) in shown, name
    lab.tabs.setCurrentWidget(lab.gallery)
    editor = lab.gallery.editors["Integer-Spinbox"]
    editor.spin_box.setValue(9)
    assert lab.gallery.values["Integer-Spinbox"].text() == "Wert: 9"
    QTest.keyClicks(lab.gallery.editors["Passwort-/Key-Editor"]._edit, "geheim")
    assert "geheim" not in lab.gallery.values["Passwort-/Key-Editor"].text()
    lab.gallery.action.button.click()
    wait_until(lambda: "beendet" in lab.gallery.action.result_text())
    lab.gallery.connection._test.click()
    wait_until(lambda: "erreichbar" in lab.gallery.connection.result_text())
    QTest.keyClicks(lab.gallery.auth.input("key")._edit, DUMMY_LOCAL_KEY)
    lab.gallery.auth._unlock.click()
    wait_until(lambda: lab.gallery.auth.state() == "granted")
    assert not lab.gallery.protected.is_locked() and lab.gallery.protected.content().isEnabled()


def test_dialog_and_embedded_view_share_session(lab):
    dialog = lab.open_dialog()
    dialog.panel.view.widgets["clipboard.delay"].editor.spin_box.setValue(750)
    assert lab.panel.view.widgets["clipboard.delay"].editor.value() == 750
    dialog.panel.cancel_button.click()
    assert lab.panel.view.widgets["clipboard.delay"].editor.value() == 250


def test_log_window_action(lab):
    lab.panel.view.widgets["diagnostics.logs"].widget.button.click()
    assert lab._log_window is not None and lab._log_window.isVisible()


def test_server_stop_and_restart(lab):
    lab.stop_server()
    wait_until(lambda: lab.session.adapter_status("http")[0] == "offline", timeout=10)
    assert lab.server_toggle.text() == "Server starten"
    lab._toggle_server()
    wait_until(lambda: lab.session.adapter_status("http")[0] == "online", timeout=15)


def test_monitor_filter(lab):
    lab.monitor.filter.setCurrentIndex(lab.monitor.filter.findText("Aktionen"))
    tree = lab.monitor.tree
    visible = [tree.topLevelItem(i).text(1) for i in range(tree.topLevelItemCount()) if not tree.topLevelItem(i).isHidden()]
    assert set(visible) <= {"action", "action_result", "custom"}


@pytest.mark.parametrize("size", [(900, 600), (1200, 800), (1920, 1080)])
def test_window_sizes(lab, size):
    lab.resize(*size)
    pump(0.1)
    assert lab.width() <= size[0] + 1 and not lab.grab().isNull()
    for element_id in ("hotkey.primary", "audio.gain", "feedback.sounds", "server.connection", "defaults.vad_threshold"):
        assert lab.panel.view.navigate_to(element_id)
        pump(0.03)
        row = lab.panel.view.widgets[element_id]
        assert row.isVisible() and row.width() > 0


def test_color_schemes(lab):
    for scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Unknown):
        lab.set_color_scheme(scheme)
        pump(0.3)
        assert not lab.grab().isNull()
        # Auch bereits bestehende Widgets folgen dem Wechsel zur Laufzeit.
        palette = QApplication.palette()
        assert theme.css(palette, "accent") in lab.load_status.styleSheet()
        label = lab.panel.view.widgets["clipboard.delay"]._description
        assert theme.css(palette, "muted") in label.styleSheet()


def test_clean_shutdown_kills_server(app):
    window = TestLabWindow(port=free_port())
    window.show()
    wait_until(lambda: window.server.state() == QProcess.ProcessState.Running)
    server = window.server
    start = time.monotonic()
    window.close()
    assert time.monotonic() - start < 3 and server.state() == QProcess.ProcessState.NotRunning


def test_module_start_and_exit():
    """Echter Prozessstart des TestLabs; endet ohne Fehlerausgabe."""
    code = (
        "import sys; from PySide6.QtCore import QTimer; from PySide6.QtWidgets import QApplication;"
        "app=QApplication([]); QTimer.singleShot(1500, app.closeAllWindows);"
        "from dynamic_settings_widget.testlab.app import main;"
        f"sys.exit(main(['--port','{free_port()}']))"
    )
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=60, env=os.environ.copy(), encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr and "Error" not in result.stderr, result.stderr


def test_no_credentials_in_definitions():
    secrets = [DUMMY_LOCAL_KEY, DUMMY_INNER_KEY, "dummy-gespeichert", "dummy-geheim", "dummy-service"]
    secrets += [v for c in DUMMY_CREDENTIALS.values() for k, v in c.items() if k == "key"]
    for path in DEFS.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        for secret in secrets:
            assert secret not in text, (path.name, secret)


def test_library_is_independent_of_voice_stt():
    root = DEFS.parents[1]
    for path in root.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(?:from|import)\s+(?:voice|stt|requests|httpx)", source, re.M), path
        assert not re.search(r"\b(?:eval|exec)\(", re.sub(r"\.exec\(", "", source)), path
        assert "importlib" not in source, path
    QApplication.processEvents()
