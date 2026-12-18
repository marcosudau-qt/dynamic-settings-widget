"""Isolationsprüfung einer einzelnen Widget-Datei in einem eigenen Python-Prozess.

Aufruf (von ``test_standalone.py`` oder von Hand)::

    python -I -B tests/standalone_scenarios.py <ordner_mit_genau_einer_datei> <modulname> [geschwister …]

Der Ordner enthält ausschließlich die kopierte Widget-Datei. Das Skript

* sperrt Importe von ``dynamic_settings_widget`` und von allen anderen Widget-Dateien (Geschwister),
* protokolliert über einen Audit-Hook jede von Python geöffnete Datei und lässt nur die
  Python-Installation, PySide6 und die Widget-Datei selbst zu (keine Ressourcen-Dateien),
* importiert das Modul, prüft dessen Herkunft und führt das Szenario des Widgets aus
  (Instanziierung, Werte, Grenzen, Auswahl, Read-only, Fehler, Signale, Benutzereingaben).

Es importiert selbst nichts aus dem Projekt. Ausgabe: eine Zeile je Prüfung, am Ende
``ISOLATION OK <modul>``; jeder Fehler beendet mit Rückgabewert ≠ 0.
"""

from __future__ import annotations

import importlib.abc
import os
import sys
import tempfile

folder, module_name, *siblings = sys.argv[1:]
folder = os.path.abspath(folder)
blocked = {"dynamic_settings_widget", *siblings} - {module_name}
if module_name == "sound_selection_widget":
    blocked.add("PySide6.QtMultimedia")
opened: list[str] = []


class _Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in blocked or fullname.split(".")[0] in blocked:
            raise ImportError(f"Isolation verletzt: Import von {fullname!r} ist gesperrt")
        return None


sys.meta_path.insert(0, _Blocker())


def _audit(event: str, args: tuple) -> None:
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        opened.append(os.fsdecode(args[0]))


sys.addaudithook(_audit)
sys.path.insert(0, folder)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

app = QApplication.instance() or QApplication([])
module = __import__(module_name)
checks: list[str] = []


def ok(condition: bool, text: str) -> None:
    if not condition:
        print(f"FEHLER {text}")
        sys.exit(2)
    checks.append(text)
    print(f"ok     {text}")


def pump(rounds: int = 5) -> None:
    for _ in range(rounds):
        app.processEvents()


class Spy:
    def __init__(self, widget) -> None:
        self.changed: list = []
        self.edited: list = []
        widget.value_changed.connect(self.changed.append)
        widget.value_edited.connect(self.edited.append)


def raises(call, exc=ValueError) -> bool:
    try:
        call()
    except exc:
        return True
    return False


def contract(widget, good, other, wrong=object()) -> Spy:
    """Gemeinsamer Wertvertrag: programmatisch ≠ Benutzer, Typprüfung, Read-only, optional."""
    spy = Spy(widget)
    widget.set_value(good)
    ok(widget.value() == good, "set_value/value")
    ok(spy.edited == [] and len(spy.changed) <= 1, "set_value meldet kein value_edited")
    ok(raises(lambda: widget.set_value(wrong)), "falscher Typ → ValueError")
    ok(widget.value() == good, "Wert nach Fehler unverändert")
    widget.set_read_only(True)
    ok(widget.is_read_only(), "set_read_only")
    widget.set_value(other)
    ok(widget.value() == other, "programmatisch trotz Read-only möglich")
    widget.set_read_only(False)
    widget.configure(optional=True)
    widget.set_value(None)
    ok(widget.value() is None and widget.is_optional(), "optional: None = nicht gesetzt")
    ok(raises(lambda: widget.configure(gibt_es_nicht=1), TypeError), "unbekannte Option → TypeError")
    widget.configure(optional=False)
    spy.changed.clear()
    spy.edited.clear()
    return spy


# ---------------------------------------------------------------------------- Szenarien
def s_text_editor(m):
    w = m.TextEditor(placeholder="Name")
    contract(w, "a", "b", 5)
    w.set_value("")
    spy = Spy(w)
    QTest.keyClicks(w.line_edit, "xy")
    ok(w.value() == "xy" and spy.edited == ["x", "xy"], "Tippen meldet value_edited")
    w.set_read_only(True)
    QTest.keyClicks(w.line_edit, "z")
    ok(w.value() == "xy", "Read-only verhindert Eingabe")
    multi = m.TextEditor(multiline=True, lines=3)
    multi.set_value("1\n2")
    ok(multi.value() == "1\n2", "mehrzeilig")


def s_password_editor(m):
    w = m.PasswordEditor()
    contract(w, "geheim", "anders", 5)
    w.set_value(m.PasswordEditor.STORED)
    ok(w.value() is m.PasswordEditor.STORED and "gesetzt" in w.line_edit.placeholderText(), "hinterlegter Wert nur markiert")
    spy = Spy(w)
    QTest.keyClicks(w.line_edit, "neu")
    ok(spy.edited[-1] == "neu" and w.line_edit.echoMode() == QLineEdit.EchoMode.Password, "verdeckte Eingabe")
    w._reveal.click()
    ok(w.line_edit.echoMode() == QLineEdit.EchoMode.Normal, "bewusst sichtbar machen")
    w.set_value(None)
    ok(w.line_edit.echoMode() == QLineEdit.EchoMode.Password, "nach set_value wieder verdeckt")


def _number(m, cls, integer):
    w = cls()
    w.configure(minimum=0, maximum=10, step=1 if integer else 0.25, unit="ms")
    contract(w, 5 if integer else 2.5, 7 if integer else 7.25, "x")
    w.set_value(3 if integer else 1.5)
    ok(raises(lambda: w.set_value(1.5)) if integer else not raises(lambda: w.set_value(1.5)), "Ganzzahl-/Dezimalprüfung")
    w.set_value(50)
    ok(w.value() == 50, "Wert außerhalb der Grenzen wird nicht gekappt")
    w.set_value(4)
    spy = Spy(w)
    line = w.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClicks(line, "6" if integer else "6,5")
    ok(w.value() == (6 if integer else 6.5) and spy.edited[-1] == w.value(), "Tippen (Komma als Dezimalzeichen)")
    w.spin_box.stepBy(1)
    ok(spy.edited[-1] == w.value(), "Pfeiltasten melden value_edited")
    w.configure(inline_edit=True)
    pump()
    ok(not w._display.isHidden() and "ms" in w.display_text(), "Inline-Modus zeigt kompakte Wertanzeige")
    before = w.value()
    w.start_inline_edit()
    ok(w.is_inline_editing(), "Inline-Editor geöffnet")
    QTest.keyClick(w.spin_box, Qt.Key.Key_Up)
    QTest.keyClick(w.spin_box, Qt.Key.Key_Escape)
    ok(w.value() == before and not w.is_inline_editing(), "Esc stellt den alten Wert her")
    return w


def s_int_spin_box(m):
    _number(m, m.IntSpinBox, True)
    big = m.IntSpinBox()
    big.set_value(2**53)
    ok(big.value() == 2**53, "exakt bis 2^53")


def s_float_spin_box(m):
    w = _number(m, m.FloatSpinBox, False)
    w.configure(inline_edit=False, precision=1)
    w.set_value(0.123456)
    ok(w.value() == 0.123456, "programmatischer Wert behält volle Genauigkeit")


def s_slider_spin_box(m):
    w = m.SliderSpinBox()
    w.configure(minimum=-20, maximum=20, step=0.5, precision=1, unit="dB")
    contract(w, 1.5, -3.0, "x")
    w.set_value(1.5)
    spy = Spy(w)
    w.slider.setFocus()
    QTest.keyClick(w.slider, Qt.Key.Key_Right)
    ok(w.value() == 2.0 and spy.edited == [2.0], "Slider-Taste: genau ein value_edited")
    ok(w.spin_box.value() == 2.0, "Spinbox synchron")
    w.resize(400, 40)
    w.show()
    pump()
    QTest.mouseClick(w.slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(w.slider.width() - 3, w.slider.height() // 2))
    ok(w.value() == 20, "Klick auf die Leiste springt an die Stelle")
    w.set_value(0.333)
    ok(w.value() == 0.333, "Wert zwischen Rasterpunkten bleibt erhalten")
    w.configure(value_position="left", inline_edit=True)
    ok(w._layout.indexOf(w.slider) == 1, "Wertanzeige links")
    ok(raises(lambda: w.configure(value_position="oben")), "ungültige Anordnung abgelehnt")
    w.configure(optional=True)
    w.set_value(None)
    ok(w.slider.unknown, "unbekannter Wert ohne Griff")
    whole = m.SliderSpinBox(integer=True)
    whole.configure(minimum=0, maximum=100)
    whole.set_value(40)
    ok(raises(lambda: whole.set_value(1.5)), "Ganzzahlmodus")
    w.set_read_only(True)
    ok(not w.slider.isEnabled(), "Read-only sperrt den Slider")


def s_hotkey_editor(m):
    w = m.HotkeyEditor()
    contract(w, "Ctrl+Alt+K", "F9", 5)
    w.set_known_conflicts({"Ctrl+Alt+Space": "Andere Funktion"})
    spy = Spy(w)
    w.resize(360, 60)
    w.show()
    pump()
    w._record.click()
    ok(w.is_capturing() and "Esc" in w._record.toolTip(), "Aufnahmezustand erkennbar")
    QTest.keyClick(w._field, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
    ok(w.value() == "Ctrl+Alt+J" and spy.edited == ["Ctrl+Alt+J"], "aufgenommen, genau ein value_edited")
    w.set_value("Ctrl+Alt+Space")
    ok(w.conflict() == "Andere Funktion", "bekannter Konflikt")
    suggestion = w.suggest()
    ok(suggestion and w.conflict(suggestion) is None, "Vorschlag ohne bekannten Konflikt")
    for button in (w._record, w._suggest, w._clear):
        ok(button.toolTip() and button.accessibleName() and not button.icon().isNull(), f"Icon-Knopf {button.accessibleName()}")
    ok(raises(lambda: w.set_value("Quatsch+Unsinn")), "ungültige Kombination abgelehnt")


def _toggle(m, cls):
    w = cls()
    contract(w, True, False, 1)
    w.set_value(False)
    spy = Spy(w)
    target = w.check_box if hasattr(w, "check_box") else w.button
    target.click()
    ok(w.value() is True and spy.edited == [True], "Klick meldet value_edited")


def s_check_box_editor(m):
    _toggle(m, m.CheckBoxEditor)


def s_switch_editor(m):
    _toggle(m, m.SwitchEditor)
    w = m.SwitchEditor(on_text="An", off_text="Aus")
    w.set_value(True)
    ok(w._label.text() == "An", "Zustandstext")


def s_dropdown_editor(m):
    w = m.DropdownEditor()
    w.set_choices([("a", "A"), {"value": "b", "label": "B"}, True])
    contract(w, "a", "b", [1])
    w.set_value(True)
    ok(w.value() is True, "bool bleibt bool")
    w.set_value("weg")
    ok("nicht verfügbar" in w.combo_box.currentText(), "fehlender Wert bleibt sichtbar")
    spy = Spy(w)
    w.combo_box.activated.emit(1)
    ok(spy.edited == ["b"], "Auswahl meldet value_edited")


def s_choice_buttons_editor(m):
    w = m.ChoiceButtonsEditor()
    w.set_choices([(1, "Eins"), (2, "Zwei"), (3, "Drei")])
    contract(w, 1, 2, [1])
    w.set_value(1)
    spy = Spy(w)
    w.buttons()[2].click()
    ok(w.value() == 3 and spy.edited == [3], "Knopf wählt aus")
    ok(sum(b.isChecked() for b in w.buttons()) == 1, "exklusiv")
    layout = m.FlowLayout()
    ok(layout.hasHeightForWidth(), "FlowLayout einzeln nutzbar")


def s_multi_choice_editor(m):
    w = m.MultiChoiceEditor()
    w.set_choices(["a", "b", "c"])
    contract(w, ["a"], ["b", "c"], "a")
    w.set_value([])
    three = w.list_widget.height()
    w.set_choices([f"o{i}" for i in range(8)])
    pump()
    ok(w.list_widget.height() > three and w.visible_rows() == 8, "Höhe wächst mit den Optionen")
    ok(w.list_widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff, "keine eigene Scrollfläche")
    spy = Spy(w)
    w.list_widget.item(1).setCheckState(Qt.CheckState.Checked)
    ok(spy.edited == [["o1"]], "Ankreuzen meldet value_edited")
    w.configure(max_lines=3)
    ok(w.visible_rows() == 3 and w.list_widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded, "max_lines begrenzt")
    w.set_value(["weg"])
    ok("nicht verfügbar" in w.list_widget.item(w.list_widget.count() - 1).text(), "verschwundene Option bleibt sichtbar")


def s_color_editor(m):
    w = m.ColorEditor()
    contract(w, "#112233", "#445566", 5)
    spy = Spy(w)
    w.line_edit.selectAll()
    QTest.keyClicks(w.line_edit, "#12")
    ok(w.input_error() and spy.edited[-1] == "#12", "unvollständige Farbe → input_error")
    w.configure(alpha=True)
    w.set_value("#80112233")
    ok(w.value() == "#80112233" and not w.input_error(), "Alpha")
    w.choose = lambda current: __import__("PySide6.QtGui", fromlist=["QColor"]).QColor("#abcdef")
    w._swatch.click()
    ok(w.value() == "#ABCDEF", "Farbdialog-Ergebnis übernommen (Dialog ersetzt)")


def s_font_editor(m):
    w = m.FontEditor()
    ok(isinstance(w.value(), str) and w.value() == w.default_family(), "startet mit sinnvoller Standardschrift (ohne Signal)")
    families = w.families()
    contract(w, families[0], families[-1], 5)
    w.configure(optional=True)
    w.set_value(None)
    ok(w.combo_box.currentText().startswith("Systemstandard (") and w.shown_family() == w.default_family(), "Vererbung sichtbar")
    w.configure(default_family="Gibt Es Nicht Sans")
    ok("Gibt Es Nicht Sans" in w.combo_box.currentText(), "eigene Standardschrift")
    w.set_value("Gibt Es Nicht Sans")
    ok("nicht installiert" in w.combo_box.currentText(), "nicht installierte Schrift gekennzeichnet")
    spy = Spy(w)
    index = w.combo_box.findData(families[0])
    w.combo_box.activated.emit(index)
    ok(spy.edited == [families[0]], "Auswahl meldet value_edited")


def s_path_editor(m):
    base = tempfile.mkdtemp(prefix="dsw_pfad_")
    existing = os.path.join(base, "da.txt")
    with open(existing, "w", encoding="utf-8") as handle:  # Testdatei im eigenen Temp-Ordner
        handle.write("x")
    w = m.PathEditor(mode="open")
    contract(w, existing, base, 5)
    w.configure(check="require")
    w.set_value(existing)
    ok(w.input_error() == "" and w.check_result()[0] == "ok", "vorhandene Datei")
    w.set_value(base)
    ok("Ordner" in w.input_error(), "Ordner statt Datei → Fehler")
    w.configure(mode="directory")
    ok(w.input_error() == "", "Ordner im Ordnermodus")
    w.configure(mode="save")
    w.set_value(os.path.join(base, "neu.csv"))
    ok(w.input_error() == "" and not os.path.exists(os.path.join(base, "neu.csv")), "save: neue Datei erlaubt, nichts angelegt")
    w.set_value(os.path.join(base, "fehlt", "neu.csv"))
    ok("Zielordner" in w.input_error(), "save: fehlender Zielordner")
    w.configure(check="warn")
    ok(w.input_error() == "" and w.check_result()[0] == "problem", "warn blockiert nicht")
    w.set_value(r"\\server\freigabe\datei.txt")
    ok(w.check_result()[0] == "skipped", "Netzwerkpfad wird nicht geprüft")
    spy = Spy(w)
    w.choose = lambda: existing
    w.browse_button.click()
    ok(spy.edited == [existing], "Dialogergebnis als Benutzereingabe (Dialog ersetzt)")
    w.choose = lambda: ""
    w.browse_button.click()
    ok(w.value() == existing, "Abbruch ändert nichts")
    for mode in ("open", "save", "directory"):
        w.configure(mode=mode)
        ok(not w.browse_button.icon().isNull() and w.browse_button.accessibleName(), f"Icon-Knopf {mode}")
    os.remove(existing)
    os.rmdir(base)


def s_server_connection_editor(m):
    w = m.ServerConnectionEditor(endpoints=["/v1", "/v2"])
    contract(w, {"address": "h:1", "endpoint": "/v1"}, {"address": "h:2", "endpoint": "/v2"}, "x")
    w.set_value({"address": "h:1", "endpoint": "/v1"})
    tests, applies = [], []
    w.test_requested.connect(tests.append)
    w.apply_requested.connect(applies.append)
    w._test.click()
    ok(tests == [{"address": "h:1", "endpoint": "/v1", "url": "http://h:1/v1"}] and not applies, "Test getrennt von Übernahme")
    ok(m.compose_url("example.org", "/api") == "http://example.org/api", "compose_url")
    ok(raises(lambda: m.compose_url("user:pw@host", "/"), m.ConnectionInputError), "Zugangsdaten in Adresse abgelehnt")


def s_editable_label(m):
    w = m.EditableLabel()
    contract(w, "Büro", "Labor", 5)
    w.set_value("Büro")
    spy = Spy(w)
    w.resize(300, 30)
    w.show()
    pump()
    w.start_editing()
    QTest.keyClicks(w.line_edit, "x")
    ok(spy.edited == [] and w.value() == "Büro", "während der Bearbeitung kein Wertsignal")
    QTest.keyClick(w.line_edit, Qt.Key.Key_Return)
    ok(spy.edited == ["x"] and w.value() == "x", "Eingabe übernimmt (genau ein value_edited)")
    w.start_editing()
    QTest.keyClicks(w.line_edit, "verworfen")
    QTest.keyClick(w.line_edit, Qt.Key.Key_Escape)
    ok(w.value() == "x" and len(spy.edited) == 1, "Esc verwirft")
    w.set_read_only(True)
    w.start_editing()
    ok(not w.is_editing(), "Read-only verhindert Bearbeitung")


def s_sound_selection_widget(m):
    import wave
    from pathlib import Path

    widget = m.SoundSelectionWidget()
    contract(widget, "bundled:signal.wav", "bundled:fehlt.wav", 42)
    ok(widget.input_error() == "Ein Sound ist erforderlich.", "Pflichtwert")
    widget.set_constraints(optional=True)
    widget.show()
    with tempfile.TemporaryDirectory(dir=folder) as fixture:
        path = Path(fixture) / "Übung.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            clip.writeframes(b"\0\0" * 80)
        widget.configure(bundled_path=Path(fixture).name)
        for _ in range(200):
            if widget.combo_box.isEnabled():
                break
            QTest.qWait(25)
        widget.commit()
        ok(widget.value() is None and widget.combo_box.currentText() == "Kein Sound", "None bleibt bei Refresh")
        spy = Spy(widget)
        QTest.keyClick(widget.combo_box, Qt.Key.Key_Down)
        ok(widget.value() == "bundled:Übung.wav" and spy.edited == ["bundled:Übung.wav"],
           "lokale WAV-Auswahl per Tastatur in der kopierten Einzeldatei")
        ok("PySide6.QtMultimedia" not in sys.modules, "QtMultimedia nicht geladen")
        ok(not widget.play_button.isEnabled() and "QtMultimedia" in widget.play_button.toolTip(),
           "fehlendes Addon verhindert nur Vorschau")
    widget.close()


def s_action_button(m):
    w = m.ActionButton("Los")
    hits = []
    w.triggered.connect(lambda: hits.append(1))
    w.button.click()
    w.set_busy(True)
    w.button.click()
    ok(hits == [1] and "Läuft" in w.result_text(), "Busy verhindert Doppelauslösung")
    w.set_busy(False)
    w.show_result(False, "kaputt")
    ok("✖" in w.result_text(), "Rückmeldung mit Symbol")


def s_info_label(m):
    w = m.InfoLabel("Hinweis <b>kein HTML</b>", style="warning")
    ok(w.text() == "Hinweis <b>kein HTML</b>" and "⚠" in w._label.text(), "Text und Symbol")
    w.set_text("ok", "success")
    ok(w.style_name() == "success" and "border" in w.styleSheet(), "Stilwechsel")


def s_status_label(m):
    w = m.StatusLabel()
    w.show_message("fertig", "success")
    ok(w.text() == "✔ fertig" and w.role() == "success" and "color" in w.styleSheet(), "Rolle mit Symbol und Farbe")
    w.show_message("")
    ok(w.text() == "", "leeren")


def s_auth_widget(m):
    w = m.AuthWidget([("user", "Benutzer", False), {"name": "key", "label": "Schlüssel"}])
    requests, edits = [], []
    w.auth_requested.connect(requests.append)
    w.credentials_edited.connect(lambda: edits.append(1))
    QTest.keyClicks(w.input("user"), "demo")
    QTest.keyClicks(w.input("key")._edit, "dummy")
    QTest.keyClick(w.input("key")._edit, Qt.Key.Key_Return)
    ok(requests == [{"user": "demo", "key": "dummy"}] and edits, "Prüfung angefordert")
    ok(w.input("key").text() == "", "Geheimfeld nach dem Absenden geleert")
    w.set_state("granted")
    ok(w.state() == "granted" and "Freigeschaltet" in w.status_text(), "Zustand")
    ok(raises(lambda: w.set_state("unbekannt")), "ungültiger Zustand abgelehnt")
    single = m.AuthWidget()
    ok(single.state() == "locked", "Einzelfeld kompakt")


def s_protected_group_box(m):
    box = m.ProtectedGroupBox("Bereich")
    inner = QPushButton("Inhalt")
    box.add_widget(inner)
    box.set_header_widget(QLabel("Kopf"))
    box.set_summary("1 Einstellung")
    ok(box.is_locked() and not box.content().isEnabled() and "🔒" in box.title(), "gesperrt, Inhalt sichtbar und ausgegraut")
    ok("1 Einstellung" in box.hint_text(), "Hinweis nennt den gesperrten Inhalt")
    changes = []
    box.lock_changed.connect(changes.append)
    box.set_locked(False)
    ok(box.content().isEnabled() and "🔓" in box.title() and changes == [False], "Freigabe")
    box.set_locked_display("hidden")
    box.set_locked(True, "Schlüssel geändert")
    ok(box.content().isHidden() and "nach der Freigabe" in box.hint_text(), "Darstellung hidden")
    ok(raises(lambda: box.set_locked_display("bunt")), "ungültige Darstellung abgelehnt")


def _replace_text(field, text):
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, text)


def s_exact_int_editor(m):
    editor = m.ExactIntEditor()
    spy = contract(editor, 2**63 - 1, -(2**63), True)
    editor.configure(optional=True, minimum=-(2**63), maximum=2**63 - 1)
    editor.show()
    pump()
    ok(editor.focusProxy() is editor.line_edit, "Fokusproxy")
    _replace_text(editor.line_edit, str(2**53 + 1))
    ok(spy.edited == [], "Texteingabe vor Commit")
    QTest.keyClick(editor.line_edit, Qt.Key.Key_Return)
    editor.commit()
    ok(editor.value() == 2**53 + 1 and spy.edited == [2**53 + 1], "exakt, idempotenter Commit")
    _replace_text(editor.line_edit, str(2**63))
    editor.commit()
    ok(bool(editor.input_error()) and editor.line_edit.text() == str(2**63), "kein Clamping")
    editor.set_read_only(True)
    QTest.keyClicks(editor.line_edit, "4")
    ok(editor.line_edit.text() == str(2**63), "Read-only verhindert Benutzereingabe")
    editor.set_choices([1, 2])
    editor.set_unknown()
    ok(editor.is_unknown() and not editor.input_error(), "unbekannt bleibt unterscheidbar")
    editor.set_value(None)
    ok(not editor.is_unknown() and editor.value() is None, "expliziter Nullwert")


def s_typed_list_editor(m):
    editor = m.TypedListEditor(item_type="int")
    spy = contract(editor, [2**63 - 1, 2**53 + 1, 2**63 - 1], [], [True])
    editor.configure(optional=True, minimum=0, maximum=2**63 - 1)
    editor.set_value([2**63 - 1, 2**53 + 1])
    editor.show()
    pump()
    editor.value().clear()
    ok(editor.value() == [2**63 - 1, 2**53 + 1], "defensive Kopie")
    editor.table.setCurrentCell(1, 0)
    editor.up_button.click()
    ok(spy.edited == [[2**53 + 1, 2**63 - 1]], "Reihenfolge geändert")
    editor.add_button.click()
    field = editor.table.cellWidget(2, 0)
    ok(field.hasFocus(), "neue Zeile fokussiert")
    _replace_text(field, str(2**53 + 1))
    editor.commit()
    editor.commit()
    ok(spy.edited[-1] == [2**53 + 1, 2**63 - 1, 2**53 + 1] and len(spy.edited) == 2, "Duplikate und exakte Zahlen")
    editor.configure(unique_items=True)
    ok(bool(editor.input_error()) and len(spy.edited) == 2, "Grenzänderung ohne Edit-Signal")
    editor.set_choices(["keine Auswahlliste"])
    editor.set_read_only(True)
    editor.remove_button.click()
    ok(len(editor.value()) == 3 and field.isReadOnly(), "Read-only sperrt Tabelle und Entfernen")
    floats = m.TypedListEditor(item_type="float")
    floats.set_value([0.125])
    floats.show()
    pump()
    floats.add_button.click()
    field = floats.table.cellWidget(1, 0)
    for text in ("1e9999", "1e-9999", "0.100000000000000000001"):
        _replace_text(field, text)
        floats.commit()
        ok(bool(floats.input_error()) and floats.value() == [0.125], "keine stille Dezimalrundung")
    _replace_text(field, "0.5")
    floats.commit()
    ok(floats.value() == [0.125, 0.5], "darstellbare Dezimalzahl bestätigt")


def s_string_map_editor(m):
    editor = m.StringMapEditor()
    spy = contract(editor, {"a": "x"}, {}, {"a": 1})
    editor.configure(optional=True)
    editor.set_value({"a": "x"})
    editor.show()
    pump()
    editor.add_button.click()
    key, value = (editor.table.cellWidget(1, col) for col in range(2))
    _replace_text(key, "a")
    _replace_text(value, "zweiter")
    editor.commit()
    ok(bool(editor.input_error()) and editor.value() == {"a": "x"} and spy.edited == [],
       "doppelte Schlüssel bleiben als ungültiger Entwurf")
    _replace_text(key, "b")
    editor.commit()
    ok(spy.edited == [{"a": "x", "b": "zweiter"}], "gültiger Entwurf genau einmal übernommen")
    editor.empty_button.click()
    editor.null_button.click()
    ok(spy.edited[-2:] == [{}, None], "leer und null getrennt")


def s_structure_viewer(m):
    viewer = m.StructureViewer(object_list=True)
    spy = Spy(viewer)
    viewer.set_value([{"name": "Status", "values": [2**63 - 1, None]}])
    viewer.value()[0]["values"].clear()
    viewer.set_read_only(False)
    viewer.set_constraints(optional=True)
    viewer.set_choices([])
    viewer.commit()
    ok(viewer.is_read_only() and viewer.value()[0]["values"] == [2**63 - 1, None], "Leseansicht mit nativen Typen")
    ok(str(2**63 - 1) in viewer.text_view.toPlainText() and spy.edited == [], "formatierter Wert ohne Edit-Signal")
    ok(raises(lambda: viewer.set_value([{"invalid": float("inf")}])), "nicht-endliche Zahl abgelehnt")
    viewer.set_unknown()
    ok(viewer.text_view.toPlainText() == "Unbekannt", "unbekannt getrennt")


SCENARIOS = {name[2:]: func for name, func in globals().items() if name.startswith("s_")}

# ---------------------------------------------------------------------------- Ablauf
ok(os.path.dirname(os.path.abspath(module.__file__)) == folder, f"Modul stammt aus dem Prüfordner ({module.__file__})")
ok("dynamic_settings_widget" not in sys.modules, "dynamic_settings_widget nicht geladen")
ok(not any(s in sys.modules for s in siblings if s != module_name), "keine Geschwisterdatei geladen")
ok(sorted(os.listdir(folder)) == [f"{module_name}.py"], "Prüfordner enthält nur die Widget-Datei")
SCENARIOS[module_name](module)
pump()
allowed = [os.path.abspath(p) for p in (sys.prefix, sys.base_prefix, folder)]
if module_name == "path_editor":  # nur das Pfad-Szenario legt eigene Testdateien an
    allowed.append(os.path.abspath(tempfile.gettempdir()))
pyside = os.path.dirname(os.path.dirname(os.path.abspath(sys.modules["PySide6"].__file__)))
allowed.append(pyside)
foreign = [p for p in opened if not any(os.path.abspath(p).startswith(a) for a in allowed)]
ok(not foreign, f"keine fremden Dateien geöffnet {foreign}")
ok("dynamic_settings_widget" not in sys.modules, "dynamic_settings_widget auch nach dem Szenario nicht geladen")
print(f"ISOLATION OK {module_name} ({len(checks)} Prüfungen)")
