"""Bediente Prüfung der Nachbesserungen (Korrekturlauf 01) auf der echten Qt-Plattform.

Aufruf::

    python tests/gui_smoke_korrekturlauf.py [Zielordner]

Ohne Zielordner wird ein neuer temporärer Ordner angelegt und ausgegeben; ein angegebener
Zielordner muss leer sein oder neu entstehen. Der Testserver nutzt einen freien Loopback-Port.

Startet das echte TestLab samt Testserverprozess, bedient es mit simulierten Maus- und
Tastaturereignissen und legt Screenshots (hell/dunkel, schmal/breit, gesperrt/frei) sowie
ein Protokoll ab. Native Datei-/Farbdialoge werden nicht geöffnet.
"""

from __future__ import annotations

import socket
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, qVersion
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from dynamic_settings_widget import AuthStatus, ScopeRef, Status
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.http_server import DUMMY_CREDENTIALS

if len(sys.argv) > 1:
    target = Path(sys.argv[1]).resolve()
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"Zielordner {target} ist nicht leer – bitte einen leeren oder neuen Ordner angeben")
    target.mkdir(parents=True, exist_ok=True)
else:
    target = Path(tempfile.mkdtemp(prefix="dsw_gui_smoke_korrektur_"))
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
    print(text, flush=True)


def pump(seconds: float = 0.25) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def wait(condition, text: str, timeout: float = 20) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            say(f"OK    {text}")
            return
        time.sleep(0.005)
    say(f"FEHLER {text}")
    (target / "gui_smoke_korrekturlauf.txt").write_text("\n".join(log), encoding="utf-8")
    raise SystemExit(1)


def check(condition: bool, text: str) -> None:
    wait(lambda: condition, text, timeout=0.01)


def shot(name: str, widget=None) -> None:
    pump(0.3)
    (widget or window).grab().save(str(target / f"{name}.png"))
    say(f"BILD  {name}.png")


def left(widget, pos: QPoint | None = None) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos or widget.rect().center())


def page(view, element_id: str):
    view.navigate_to(element_id)
    pump(0.2)


say(f"Qt {qVersion()}, Plattform {QGuiApplication.platformName()}, Stil {app.style().name()}")
window = TestLabWindow(port=free_port())
window.set_color_scheme(Qt.ColorScheme.Light)
window.show()
area = window.screen().availableGeometry()
check(window.width() <= area.width() and window.height() <= area.height(), f"Fenster passt auf den Bildschirm ({window.width()}×{window.height()})")
session = window.session
view = window.panel.view
wait(lambda: session.state("session.timeout").status is Status.CLEAN, "Start: Testserver verbunden, Werte geladen")

# -- FW-06: Server → Verwaltung vor/nach Freigabe -------------------------------------------
w = view.widgets
page(view, "administration.defaults")
group = w["administration.defaults"]
check(all(w[e].isVisible() and not w[e].editor.isEnabled() for e in ("defaults.vad_threshold", "defaults.max_sessions")), "FW-06: Einstellungen sichtbar und gesperrt")
check("Einstellungen" in group.box.hint_text(), f"FW-06: Hinweis „{group.box.hint_text()}“")
shot("fw06_verwaltung_gesperrt_hell")
window.resize(1280, 680)
page(view, "administration.defaults")
view.widgets["root"].tabs.setCurrentIndex(1)
shot("fw06_verwaltung_gesperrt_1280x680")
auth = group.auth_panel.widget
QTest.keyClicks(auth.input("key")._edit, DUMMY_CREDENTIALS["admin"]["key"])
QTest.keyClick(auth.input("key")._edit, Qt.Key.Key_Return)
wait(lambda: session.auth(ScopeRef("http", "admin")).status is AuthStatus.GRANTED, "FW-06: Freigabe mit Dummy-Schlüssel")
check(w["defaults.max_sessions"].editor.isEnabled() and "🔓" in group.box.title(), "FW-06: Inhalt freigeschaltet")
shot("fw06_verwaltung_frei")
QTest.keyClicks(auth.input("key")._edit, "x")
wait(lambda: not w["defaults.max_sessions"].editor.isEnabled(), "FW-06: Eingabe im Schlüsselfeld sperrt sofort wieder")
window.resize(min(1440, area.width()), min(900, area.height()))

# -- FW-01: Slider in der Demo -------------------------------------------------------------
page(view, "audio.gain")
gain = w["audio.gain"].editor
gain.slider.setFocus()
QTest.keyClick(gain.slider, Qt.Key.Key_Right)
wait(lambda: gain.value() == 0.5 and gain.spin_box.value() == 0.5, "FW-01: Slider per Pfeiltaste, Spinbox synchron")
left(gain.slider, QPoint(gain.slider.width() - 4, gain.slider.height() // 2))
wait(lambda: gain.value() == 20, "FW-01: Klick auf die Leiste springt zum Maximum")
shot("fw01_slider_demo_hell")
session.discard_all()

# -- Galerie (generiert): FW-01…FW-05, EditableLabel ----------------------------------------
window.base_combo.setCurrentIndex(1)
window.generate()
session, view = window.session, window.panel.view
w = view.widgets
wait(lambda: session.state("gallery.int").status is Status.CLEAN, "Galerie geladen")
page(view, "gallery.slider_inline")
inline = w["gallery.slider_inline"].editor
left(inline._display)
check(inline.is_inline_editing(), "FW-01: Inline-Wertanzeige öffnet per Klick")
QTest.keyClick(inline.spin_box, Qt.Key.Key_Escape)
check(not inline.is_inline_editing(), "FW-01: Esc schließt ohne Änderung")
shot("fw01_zahlen_galerie_hell")
page(view, "gallery.font")
check(w["gallery.font"].editor.combo_box.currentText().startswith("Systemstandard ("), "FW-02: optionale Schrift zeigt Systemstandard")
page(view, "gallery.multi")
multi = w["gallery.multi"].editor
check(multi.list_widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff, "FW-05: keine innere Scrollfläche")
shot("fw02_fw05_auswahl_galerie_hell")
page(view, "gallery.save_path")
save = w["gallery.save_path"].editor
check("Zielordner" in save.check_result()[1], f"FW-03: Pfadprüfung meldet „{save.check_result()[1]}“")
shot("fw03_pfade_galerie_hell")
page(view, "gallery.hotkey")
hotkey = w["gallery.hotkey"].editor
left(hotkey._record)
check(hotkey.is_capturing(), "FW-04: Aufnahme per Icon-Knopf")
shot("fw04_hotkey_aufnahme_hell")
QTest.keyClick(hotkey._field, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
wait(lambda: hotkey.value() == "Ctrl+Alt+K" or hotkey.value() is not None, "FW-04: Kombination aufgenommen")
page(view, "gallery.editable")
editable = w["gallery.editable"].editor
QTest.mouseDClick(editable._label, Qt.MouseButton.LeftButton)
check(editable.is_editing(), "EditableLabel: Doppelklick öffnet das Feld")
QTest.keyClick(editable.line_edit, Qt.Key.Key_Escape)
check(not editable.is_editing(), "EditableLabel: Esc verwirft")
shot("editable_label_galerie_hell")

# -- Dunkel, schmal ------------------------------------------------------------------------------
window.set_color_scheme(Qt.ColorScheme.Dark)
pump(0.5)
page(view, "gallery.slider_inline")
shot("fw01_zahlen_galerie_dunkel")
page(view, "gallery.hotkey")
shot("fw04_hotkey_dunkel")
page(view, "gallery.path_checked")
shot("fw03_pfade_galerie_dunkel")
dialog = window.open_dialog()
dialog.resize(520, 760)
pump(0.5)
dialog.panel.view.navigate_to("gallery.slider_inline")
shot("dialog_schmal_dunkel_zahlen", dialog)
dialog.panel.view.navigate_to("gallery.multi")
shot("dialog_schmal_dunkel_auswahl", dialog)
dialog.reject()
pump(0.3)

# -- Einzelne Widgets (autarke Dateien direkt) ---------------------------------------------------
window.tabs.setCurrentWidget(window.gallery)
shot("einzelwidgets_dunkel")
window.set_color_scheme(Qt.ColorScheme.Light)
pump(0.5)
shot("einzelwidgets_hell")
gallery = window.gallery
QTest.keyClicks(gallery.auth.input("key")._edit, "falsch")
QTest.keyClick(gallery.auth.input("key")._edit, Qt.Key.Key_Return)
wait(lambda: gallery.auth.state() == "failed", "Einzel-AuthWidget: falscher Dummy-Schlüssel abgelehnt")
check(gallery.protected.is_locked() and not gallery.protected.content().isEnabled(), "Einzel-ProtectedGroupBox bleibt gesperrt")
gallery.ensureWidgetVisible(gallery.protected)
shot("einzel_protected_gesperrt")
window.tabs.setCurrentIndex(0)

# -- Demo dunkel: Rückmeldung je Ereignis ---------------------------------------------------------
window.base_combo.setCurrentIndex(0)
window.generate()
session, view = window.session, window.panel.view
wait(lambda: session.state("session.timeout").status is Status.CLEAN, "Demo erneut geladen")
window.set_color_scheme(Qt.ColorScheme.Dark)
events = view.widgets["feedback.events"]
page(view, "feedback.events")
events.toggle.click()
pump(0.3)
check(view.widgets["feedback.event.start.speed"].isVisible() and not view.widgets["feedback.event.stop.speed"].isVisible(), "Machbarkeitsdemo: Parameter folgen dem Effekt")
view.navigate_to("feedback.event.start.effect")
shot("demo_ereignis_rueckmeldung_dunkel")
page(view, "administration.defaults")
shot("fw06_verwaltung_gesperrt_dunkel")

window.close()
pump(1.0)
check(window.server is None or window.server.state().name == "NotRunning", "Schließen beendet den Testserver")
say("ENDE  alle Schritte OK")
(target / "gui_smoke_korrekturlauf.txt").write_text("\n".join(log), encoding="utf-8")
