"""Interaktive Startprüfung auf der echten Qt-Plattform mit Bildschirmfotos.

Aufruf::

    python tests/gui_smoke.py [Zielordner]

Ohne Zielordner wird ein neuer temporärer Ordner angelegt und ausgegeben; ein angegebener
Zielordner muss leer sein oder neu entstehen. Der Testserver nutzt einen freien Loopback-Port.

Öffnet das echte TestLab samt Serverprozess, bedient es mit simulierten Maus- und
Tastaturereignissen und legt Screenshots sowie ein Protokoll ab.
"""

from __future__ import annotations

import socket
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt, qVersion
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from dynamic_settings_widget import Status
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.http_server import DUMMY_CREDENTIALS

if len(sys.argv) > 1:
    target = Path(sys.argv[1]).resolve()
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"Zielordner {target} ist nicht leer – bitte einen leeren oder neuen Ordner angeben")
    target.mkdir(parents=True, exist_ok=True)
else:
    target = Path(tempfile.mkdtemp(prefix="dsw_gui_smoke_"))
print(f"Ausgabe: {target}", flush=True)
app = QApplication([])
log: list[str] = []


def free_port() -> int:
    """Freier Loopback-Port statt eines festen Ports."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def say(text: str) -> None:
    log.append(text)
    print(text)


def pump(seconds: float = 0.2) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def wait(condition, text: str, timeout: float = 15) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            say(f"OK    {text}")
            return
        time.sleep(0.005)
    say(f"FEHLER {text}")
    raise SystemExit(1)


def shot(name: str, widget=None) -> None:
    pump(0.25)
    (widget or window).grab().save(str(target / f"{name}.png"))


def left(widget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


say(f"Qt {qVersion()}, Plattform {QGuiApplication.platformName()}, Stil {app.style().name()}")
window = TestLabWindow(port=free_port())
window.set_color_scheme(Qt.ColorScheme.Light)
window.show()
view = window.panel.view
session = window.session
wait(lambda: session.state("session.timeout").status is Status.CLEAN, "Start: Testserver verbunden, Werte geladen")
shot("01_start_hell")

w = view.widgets
view.navigate_to("hotkey.secondary")
hotkey = w["hotkey.secondary"].editor
left(hotkey._record)
QTest.keyClick(hotkey._field, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
wait(lambda: hotkey.value() == "Ctrl+Alt+Space", "Hotkey aufgenommen")
wait(lambda: session.state("hotkey.secondary").status is Status.INVALID, "Bekannter Konflikt erkannt")
shot("02_hotkey_konflikt")
left(hotkey._suggest)
wait(lambda: session.state("hotkey.secondary").status is Status.MODIFIED, f"Vorschlag ohne Konflikt: {hotkey.value()}")
left(hotkey._clear)
wait(lambda: hotkey.value() is None, "Hotkey gelöscht")

view.navigate_to("audio.gain")
gain = w["audio.gain"].editor
gain.slider.setFocus()
for _ in range(6):
    QTest.keyClick(gain.slider, Qt.Key.Key_Right)
wait(lambda: gain.value() == 3.0 and gain.spin_box.value() == 3.0, "Slider und Spinbox synchron (3,0 dB)")
shot("03_geaendert")
left(window.panel.apply_button)
wait(lambda: session.state("audio.gain").status is Status.PENDING, "Angenommen, noch nicht wirksam")
shot("04_ausstehend")
left(w["audio.mic_test"].widget.button)
wait(lambda: "Simulierter" in w["audio.mic_test"].widget.result_text(), "Aktion mit Rückmeldung")
left(w["audio.activate"].widget.button)
wait(lambda: session.state("audio.gain").status is Status.CLEAN, "Wirksam nach Aktivierung")

view.navigate_to("feedback.led")
left(w["feedback.led"].editor._button)
wait(lambda: w["feedback.led_brightness"].isVisible(), "Abhängige Einstellung sichtbar")
shot("05_abhaengigkeit")
left(window.panel.cancel_button)
wait(lambda: not w["feedback.led_brightness"].isVisible(), "Abbrechen verwirft Entwurf")

view.navigate_to("server.connection")
connection = w["server.connection"].editor
left(connection._test)
wait(lambda: "Erreichbar" in connection.result_text(), "Verbindungstest über HTTP erfolgreich")
shot("06_verbindung")
connection._address.selectAll()
QTest.keyClicks(connection._address, "http://localhost:1")
left(connection._apply)
wait(lambda: "Nicht übernommen" in connection.result_text(), "Fehlgeschlagene Übernahme gemeldet")
shot("07_verbindung_fehler")
session.discard("server.connection")

view.navigate_to("administration.defaults")
auth = w["administration.defaults"].auth_panel.widget
QTest.keyClicks(auth.input("key")._edit, "falsch")
left(auth._unlock)
wait(lambda: auth.state() == "failed", "Falscher Schlüssel abgewiesen")
shot("08_geschuetzt_fehler")
QTest.keyClicks(auth.input("key")._edit, DUMMY_CREDENTIALS["admin"]["key"])
QTest.keyClick(auth.input("key")._edit, Qt.Key.Key_Return)
wait(lambda: w["defaults.max_sessions"].editor.isEnabled(), "Freigeschaltet nach Bestätigung")
shot("09_geschuetzt_frei")

window.http_fail.setCurrentIndex(window.http_fail.findData("reject"))
w["defaults.max_sessions"].editor.spin_box.setValue(9)
left(window.panel.apply_button)
wait(lambda: session.state("defaults.max_sessions").status is Status.REJECTED, "Ablehnung durch Server sichtbar")
shot("10_abgelehnt")
window.http_fail.setCurrentIndex(0)
session.discard_all()

window.set_color_scheme(Qt.ColorScheme.Dark)
view.navigate_to("server.catch_all")
shot("11_auffanggruppe_dunkel")
popup = None
view.navigate_to("session.timeout")
popup = w["session.timeout"].show_details()
shot("12_detailbereich", popup)
popup.close()

window.override_combo.setCurrentIndex(2)
window.generate()
wait(lambda: window.session.state("session.timeout").known, "Override geladen und neu generiert")
shot("13_override_dunkel")
window.override_combo.setCurrentIndex(3)
window.generate()
shot("14_override_fehler")
window.override_combo.setCurrentIndex(0)
window.base_combo.setCurrentIndex(2)
window.generate()
shot("15_basis_fehlerhaft")

window.base_combo.setCurrentIndex(1)
window.generate()
wait(lambda: window.session.state("gallery.int").known, "Galerie generiert")
for number, (element_id, name) in enumerate(
    (("gallery.int", "zahlen"), ("gallery.color", "auswahl"), ("gallery.connection", "spezial"), ("g.collapsible", "container"),
     ("g.protected_group", "geschuetzt"), ("g.swatch", "eigene_seite")),
    start=16,
):  # fmt: skip
    window.panel.view.navigate_to(element_id)
    shot(f"{number}_galerie_{name}")
window.set_color_scheme(Qt.ColorScheme.Light)
window.tabs.setCurrentIndex(1)
shot("22_einzelwidgets_hell")
window.tabs.setCurrentIndex(0)
window.resize(900, 600)
window.base_combo.setCurrentIndex(0)
window.generate()
wait(lambda: window.session.state("session.timeout").known, "Kleines Fenster")
window.panel.view.navigate_to("hotkey.primary")
shot("23_klein_900x600")
dialog = window.open_dialog()
dialog.resize(520, 600)
dialog.panel.view.navigate_to("hotkey.primary")
shot("24_dialog_schmal", dialog)
dialog.close()
window.close()
wait(lambda: window.server.state().value == 0, "Serverprozess sauber beendet")
(target / "gui_smoke.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
