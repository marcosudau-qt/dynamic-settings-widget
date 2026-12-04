"""Einzelne Widgets: Wert-/Signal-Roundtrip und Bedienlogik ohne Sitzung."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QToolButton

from dynamic_settings_widget.core.common import SECRET_SET, SecretValue
from dynamic_settings_widget.core.datatypes import Constraints
from dynamic_settings_widget.core.model import AuthField
from dynamic_settings_widget.testlab.extensions import RatingEditor
from dynamic_settings_widget.widgets import (
    ActionButton,
    AuthWidget,
    CheckBoxEditor,
    ChoiceButtonsEditor,
    ColorEditor,
    ConnectionInputError,
    DropdownEditor,
    FloatSpinBox,
    FontEditor,
    HotkeyEditor,
    InfoLabel,
    IntSpinBox,
    MultiChoiceEditor,
    PasswordEditor,
    PathEditor,
    ServerConnectionEditor,
    SliderSpinBox,
    SwitchEditor,
    TextEditor,
    compose_url,
)

from conftest import pump

pytestmark = pytest.mark.usefixtures("app")
ABC = ["a", "b", "c"]


class Spy:
    def __init__(self, editor):
        self.changed, self.edited = [], []
        editor.value_changed.connect(self.changed.append)
        editor.value_edited.connect(self.edited.append)


EDITORS = {
    "text": (TextEditor, Constraints(), "x", "y"),
    "multiline": (lambda: TextEditor(multiline=True), Constraints(), "x\ny", "z"),
    "password": (PasswordEditor, Constraints(), "alt", "neu"),
    "int": (IntSpinBox, Constraints(min=0, max=10), 3, 7),
    "float": (FloatSpinBox, Constraints(min=0, max=10), 1.5, 2.25),
    "slider_int": (lambda: SliderSpinBox(integer=True), Constraints(min=0, max=10), 3, 7),
    "slider_float": (SliderSpinBox, Constraints(min=0, max=1, step=0.1), 0.3, 0.7),
    "hotkey": (HotkeyEditor, Constraints(optional=True), "Ctrl+Alt+A", "F9"),
    "checkbox": (CheckBoxEditor, Constraints(), True, False),
    "switch": (SwitchEditor, Constraints(), True, False),
    "dropdown": (DropdownEditor, Constraints(), "a", "b"),
    "choice_buttons": (ChoiceButtonsEditor, Constraints(), "a", "b"),
    "multi_choice": (MultiChoiceEditor, Constraints(), ["a"], ["b", "c"]),
    "color": (ColorEditor, Constraints(), "#112233", "#445566"),
    "font": (FontEditor, Constraints(), "Arial", "Courier New"),
    "path": (PathEditor, Constraints(), "a.txt", "b.txt"),
    "connection": (
        lambda: ServerConnectionEditor(endpoints=["/a", "/b"]),
        Constraints(),
        {"address": "h:1", "endpoint": "/a"},
        {"address": "h:2", "endpoint": "/b"},
    ),
    "rating": (RatingEditor, Constraints(), 2, 4),
}


def build(name):
    factory, constraints, first, second = EDITORS[name]
    editor = factory()
    editor.set_constraints(constraints)
    if name in ("dropdown", "choice_buttons", "multi_choice"):
        editor.set_choices(ABC)
    editor.set_value(first)
    editor.show()
    return editor, first, second


@pytest.mark.parametrize("name", EDITORS)
def test_value_and_signal_roundtrip(name):
    editor, first, second = build(name)
    assert editor.value() == first
    spy = Spy(editor)
    editor.set_value(second)
    assert editor.value() == second and spy.changed == [second] and spy.edited == []
    editor.set_value(second)
    assert spy.changed == [second]  # keine Meldung ohne Änderung
    editor.set_value(first)
    assert spy.changed == [second, first] and spy.edited == []


@pytest.mark.parametrize("name", EDITORS)
def test_wrong_type_is_rejected_and_none_supported(name):
    editor, first, _ = build(name)
    with pytest.raises(ValueError):
        editor.set_value(object())
    assert editor.value() == first
    editor.set_constraints(editor.constraints().merged(optional=True))
    editor.set_value(None)
    assert editor.value() is None
    editor.set_value(first)
    assert editor.value() == first


@pytest.mark.parametrize("name", EDITORS)
def test_read_only_blocks_user_input(name):
    editor, first, second = build(name)
    spy = Spy(editor)
    editor.set_read_only(True)
    assert editor.is_read_only()
    for child in editor.findChildren(QPushButton) + editor.findChildren(QToolButton):
        child.click()
    for line in editor.findChildren(QLineEdit):
        QTest.keyClicks(line, "9")
    target = editor.focusProxy() or editor
    QTest.keyClick(target, Qt.Key.Key_Up)
    QTest.keyClick(target, Qt.Key.Key_Space)
    assert spy.edited == [] and editor.value() == first
    editor.set_value(second)  # programmatisch weiterhin möglich
    assert editor.value() == second
    editor.set_read_only(False)
    assert not editor.is_read_only()


# ------------------------------------------------------------------ Text
def test_text_typing_and_optional():
    editor = TextEditor()
    spy = Spy(editor)
    QTest.keyClicks(editor._edit, "ab")
    assert editor.value() == "ab" and spy.edited == ["a", "ab"]
    editor._edit.clear()
    assert editor.value() == ""
    editor.set_constraints(Constraints(optional=True))
    assert editor.value() is None


def test_password_hidden_revealed_and_stored_marker():
    editor = PasswordEditor()
    editor.set_value(SECRET_SET)
    assert editor.value() is SECRET_SET and editor.text() == "" and "gesetzt" in editor._edit.placeholderText()
    QTest.keyClicks(editor._edit, "geheim")
    assert editor._edit.echoMode() == QLineEdit.EchoMode.Password and "geheim" not in editor._edit.displayText()
    editor._reveal.click()
    assert editor._edit.echoMode() == QLineEdit.EchoMode.Normal
    editor.set_value(SECRET_SET)
    assert editor.text() == "" and editor._edit.echoMode() == QLineEdit.EchoMode.Password
    editor.set_value(SecretValue("abc"))
    assert editor.value() == "abc"
    assert not PasswordEditor(revealable=False)._reveal.isVisibleTo(None)


def test_path_dialog_result_is_user_edit(monkeypatch):
    for mode in ("open", "save", "directory"):
        editor = PathEditor(mode=mode)
        spy = Spy(editor)
        monkeypatch.setattr(editor, "choose", lambda: "C:/neu.txt")
        editor._button.click()
        assert editor.value() == "C:/neu.txt" and spy.edited == ["C:/neu.txt"]
        monkeypatch.setattr(editor, "choose", lambda: "")
        editor._button.click()
        assert editor.value() == "C:/neu.txt"
    with pytest.raises(ValueError):
        PathEditor(mode="x")


# ------------------------------------------------------------------ Zahlen
def type_into(editor, text):
    line = editor.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClicks(line, text)
    editor.commit()


def test_int_bounds_step_unit_and_typing():
    editor = IntSpinBox()
    editor.set_constraints(Constraints(min=0, max=100, step=5, unit="ms"))
    editor.set_value(10)
    assert editor.spin_box.text() == "10 ms"
    spy = Spy(editor)
    editor.spin_box.stepUp()
    assert editor.value() == 15 and isinstance(editor.value(), int) and spy.edited == [15]
    type_into(editor, "42")
    assert editor.value() == 42
    editor.spin_box.setValue(1000)
    assert editor.value() == 100


def test_large_integers_are_exact():
    editor = IntSpinBox()
    for value in (2**40 + 1, -(2**53), 2**53):
        editor.set_value(value)
        assert editor.value() == value and int(editor.spin_box.value()) == value
    with pytest.raises(ValueError):
        editor.set_value(2**53 + 1)


@pytest.mark.parametrize("typed", ["1.5", "1,5"])
def test_decimal_separators(typed):
    editor = FloatSpinBox()
    editor.set_constraints(Constraints(min=0, max=100, precision=2, unit="s"))
    editor.set_value(0)
    type_into(editor, typed)
    assert editor.value() == 1.5


def test_programmatic_value_keeps_full_precision():
    editor = FloatSpinBox()
    editor.set_constraints(Constraints(min=0, max=1, precision=2))
    spy = Spy(editor)
    editor.set_value(0.123456)
    assert editor.value() == 0.123456
    editor.spin_box.setFocus()
    editor.commit()
    editor.spin_box.clearFocus()
    assert editor.value() == 0.123456 and spy.edited == []


def test_precision_follows_step_and_explicit_value():
    editor = FloatSpinBox()
    editor.set_constraints(Constraints(step=0.005))
    assert editor.precision() == 3 and editor.spin_box.decimals() == 3
    editor.set_constraints(Constraints(step=0.005, precision=1))
    assert editor.spin_box.decimals() == 1


def test_out_of_range_value_is_shown_not_clamped():
    editor = IntSpinBox()
    editor.set_constraints(Constraints(min=0, max=10))
    spy = Spy(editor)
    editor.set_value(99)
    assert editor.value() == 99 and editor.spin_box.value() == 99 and spy.edited == []
    type_into(editor, "5")
    assert editor.value() == 5 and editor.spin_box.maximum() == 10


def test_changing_bounds_does_not_change_value():
    editor = SliderSpinBox(integer=True)
    editor.set_constraints(Constraints(min=0, max=100))
    editor.set_value(80)
    spy = Spy(editor)
    editor.set_constraints(Constraints(min=0, max=50))
    assert editor.value() == 80 and spy.changed == []


def test_optional_number_can_be_cleared_and_set_to_zero():
    editor = IntSpinBox()
    editor.set_constraints(Constraints(optional=True, min=-5, max=5, unit="x"))
    editor.set_value(None)
    assert editor.value() is None and editor.spin_box.text() == ""
    spy = Spy(editor)
    type_into(editor, "0")
    assert editor.value() == 0 and spy.edited[-1] == 0
    line = editor.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClick(line, Qt.Key.Key_Delete)
    assert editor.value() is None and spy.edited[-1] is None
    editor.spin_box.stepUp()
    assert editor.value() is not None
    editor.set_value(None)
    spy.edited.clear()
    editor.spin_box.setValue(3)
    assert editor.value() == 3 and editor.spin_box.text() == "3 x" and spy.edited == [3]


def test_required_number_restores_after_clearing():
    editor = IntSpinBox()
    editor.set_value(4)
    line = editor.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClick(line, Qt.Key.Key_Delete)
    editor.commit()
    assert editor.value() == 4


@pytest.mark.parametrize("integer", [True, False])
def test_slider_and_spin_are_synchronous(integer):
    editor = SliderSpinBox(integer=integer)
    editor.set_constraints(Constraints(min=0, max=10, step=1) if integer else Constraints(min=0, max=1, step=0.1))
    editor.set_value(2 if integer else 0.2)
    spy = Spy(editor)
    editor.slider.setValue(7)
    assert editor.value() == (7 if integer else 0.7) and editor.spin_box.value() == pytest.approx(editor.value())
    assert len(spy.edited) == 1  # keine Signalrekursion
    editor.spin_box.setValue(3 if integer else 0.3)
    assert editor.slider.value() == 3 and len(spy.edited) == 2
    editor.set_value(5 if integer else 0.5)
    assert editor.slider.value() == 5 and len(spy.edited) == 2


def test_slider_every_tick_is_exact():
    editor = SliderSpinBox()
    editor.set_constraints(Constraints(min=-1, max=1, step=0.1, precision=1))
    for tick in range(21):
        editor.slider.setValue(tick)
        assert editor.value() == round(-1 + tick * 0.1, 10)


def test_slider_does_not_round_values_off_the_grid():
    editor = SliderSpinBox()
    editor.set_constraints(Constraints(min=0, max=1, step=0.1, precision=3))
    spy = Spy(editor)
    editor.set_value(0.333)
    assert editor.value() == 0.333 and editor.slider.value() == 3 and spy.edited == []
    type_into(editor, editor.spin_box.locale().toString(0.457, "f", 3))
    assert editor.value() == 0.457 and editor.slider.value() == 5


def test_slider_reaches_maximum_off_grid_and_hides_without_bounds():
    editor = SliderSpinBox(integer=True)
    editor.set_constraints(Constraints(min=0, max=10, step=3))
    editor.slider.setValue(editor.slider.maximum())
    assert editor.value() == 10
    editor.set_constraints(Constraints())
    assert editor.slider.isHidden()
    editor.set_constraints(Constraints(min=0, max=2**52, step=1))
    editor.set_value(2**51)
    assert editor.value() == 2**51 and editor.slider.maximum() <= 100_000


def test_slider_keyboard():
    editor = SliderSpinBox(integer=True)
    editor.set_constraints(Constraints(min=0, max=100, step=5))
    editor.set_value(50)
    editor.show()
    QTest.keyClick(editor.slider, Qt.Key.Key_Right)
    assert editor.value() == 55


def test_wheel_without_focus_does_not_change_values():
    editor = IntSpinBox()
    editor.set_value(5)
    editor.show()
    event = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(editor.spin_box, event)
    assert editor.value() == 5


# ------------------------------------------------------------------ Auswahl, bool
def test_checkbox_and_switch_by_user():
    for editor, button in ((e := CheckBoxEditor(), e._box), (s := SwitchEditor(), s._button)):
        editor.set_value(None)
        assert editor.value() is None
        spy = Spy(editor)
        button.click()
        assert editor.value() is True and spy.edited == [True]
        QTest.keyClick(button, Qt.Key.Key_Space)
        assert editor.value() is False
    assert s._label.text() == "Aus"


def test_dropdown_user_selection_and_missing_value():
    editor = DropdownEditor()
    editor.set_choices([{"value": 1, "label": "Eins"}, {"value": True, "label": "Wahr"}])
    editor.set_value(True)
    assert editor.value() is True and editor.combo_box.currentText() == "Wahr"
    editor.set_value(7)
    assert editor.value() == 7 and "nicht verfügbar" in editor.combo_box.currentText()
    spy = Spy(editor)
    editor.combo_box.setCurrentIndex(0)
    editor.combo_box.activated.emit(0)
    assert editor.value() == 1 and type(editor.value()) is int and spy.edited == [1]
    assert editor.combo_box.count() == 2
    editor.set_choices([{"value": 2, "label": "Zwei"}])
    assert editor.value() == 1  # nie still ersetzt


def test_choice_buttons_are_exclusive():
    editor = ChoiceButtonsEditor()
    editor.set_choices(ABC)
    editor.set_value("a")
    spy = Spy(editor)
    editor.buttons()[2].click()
    assert editor.value() == "c" and spy.edited == ["c"]
    assert [b.isChecked() for b in editor.buttons()] == [False, False, True]
    editor.buttons()[2].click()
    assert editor.buttons()[2].isChecked() and spy.edited == ["c"]
    editor.set_value("weg")
    assert "nicht verfügbar" in editor.buttons()[-1].text()


def test_multi_choice_items_and_buttons():
    editor = MultiChoiceEditor()
    editor.set_choices(ABC)
    editor.set_value(["b", "weg"])
    spy = Spy(editor)
    editor.list_widget.item(0).setCheckState(Qt.CheckState.Checked)
    assert editor.value() == ["a", "b", "weg"] and len(spy.edited) == 1
    editor._none.click()
    assert editor.value() == []
    editor._all.click()
    assert set(editor.value()) >= set(ABC)


def test_color_validation_and_dialog(monkeypatch):
    editor = ColorEditor()
    editor.set_value("#112233")
    spy = Spy(editor)
    errors = []
    editor.input_error_changed.connect(errors.append)
    QTest.keyClicks(editor._edit, "zz")
    assert editor.input_error() and errors[-1]
    monkeypatch.setattr(editor, "choose", lambda c: QColor("#abcdef"))
    editor._swatch.click()
    assert editor.value() == "#ABCDEF" and not editor.input_error() and spy.edited[-1] == "#ABCDEF"
    monkeypatch.setattr(editor, "choose", lambda c: QColor())
    editor._swatch.click()
    assert editor.value() == "#ABCDEF"


def test_font_selection_and_missing_font():
    editor = FontEditor()
    assert editor.families()
    editor.set_value("Gibt Es Nicht 123")
    assert editor.value() == "Gibt Es Nicht 123" and "nicht installiert" in editor.combo_box.currentText()
    spy = Spy(editor)
    family = editor.families()[0]
    editor.combo_box.activated.emit(editor.combo_box.findData(family))
    assert editor.value() == family and spy.edited == [family]


# ------------------------------------------------------------------ Hotkey
def hotkey(**kwargs):
    editor = HotkeyEditor(**kwargs)
    editor.set_constraints(Constraints(optional=True))
    editor.show()
    return editor


CTRL_ALT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier


def test_hotkey_capture():
    editor = hotkey()
    spy = Spy(editor)
    editor._record.click()
    assert editor.is_capturing()
    QTest.keyPress(editor._field, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier)
    assert editor.is_capturing() and "Ctrl" in editor._field.text()
    QTest.keyClick(editor._field, Qt.Key.Key_K, CTRL_ALT)
    assert not editor.is_capturing() and editor.value() == "Ctrl+Alt+K" and spy.edited == ["Ctrl+Alt+K"]
    assert "keine systemweite Garantie" in editor._status.text()


@pytest.mark.parametrize(
    ("key", "modifiers", "expected"),
    [
        (Qt.Key.Key_F8, Qt.KeyboardModifier.NoModifier, "F8"),
        (Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier, "Ctrl+Tab"),
        (Qt.Key.Key_Space, CTRL_ALT, "Ctrl+Alt+Space"),
        (Qt.Key.Key_Escape, Qt.KeyboardModifier.ControlModifier, "Ctrl+Esc"),
        (Qt.Key.Key_Plus, Qt.KeyboardModifier.ControlModifier, "Ctrl++"),
    ],
)
def test_hotkey_special_keys(key, modifiers, expected):
    editor = hotkey()
    editor.start_capture()
    QTest.keyClick(editor._field, key, modifiers)
    assert editor.value() == expected


def test_hotkey_single_letters_need_modifier_and_escape_cancels():
    editor = hotkey()
    editor.set_value("Ctrl+Alt+A")
    editor.start_capture()
    QTest.keyClick(editor._field, Qt.Key.Key_K)
    assert editor.is_capturing() and editor.value() == "Ctrl+Alt+A"
    QTest.keyClick(editor._field, Qt.Key.Key_Escape)
    assert not editor.is_capturing() and editor.value() == "Ctrl+Alt+A"
    free = hotkey(require_modifier=False)
    free.start_capture()
    QTest.keyClick(free._field, Qt.Key.Key_K)
    assert free.value() == "K"


def test_hotkey_focus_loss_cancels_and_clear_works():
    editor = hotkey()
    editor.set_value("Ctrl+Alt+A")
    other = QLineEdit()
    other.show()
    editor.start_capture()
    editor._field.cancelled.emit()
    assert not editor.is_capturing()
    spy = Spy(editor)
    editor._clear.click()
    assert editor.value() is None and spy.edited == [None]
    editor.set_constraints(Constraints(optional=False))
    assert editor._clear.isHidden()


def test_hotkey_generator_avoids_known_conflicts():
    editor = hotkey(suggestions=["Ctrl+Alt+1", "Ctrl+Alt+2", "Ctrl+Alt+3"])
    editor.set_known_conflicts({"ctrl+alt+1": "Andere App"})
    editor.add_conflict_checker(lambda s: "Prüfer" if s == "Ctrl+Alt+2" else None)
    assert editor.suggest() == "Ctrl+Alt+3" and editor.conflict() is None
    assert editor.conflict("Ctrl+Alt+1") == "Andere App" and editor.conflict("Ctrl+Alt+2") == "Prüfer"
    editor.add_conflict_checker(lambda s: "alles belegt")
    editor.set_value(None)
    assert editor.suggest() is None and "Kein Vorschlag" in editor._status.text()


def test_hotkey_conflict_is_shown():
    editor = hotkey()
    editor.set_known_conflicts({"Ctrl+Alt+A": "Andere App"})
    editor.set_value("Ctrl+Alt+A")
    assert "Andere App" in editor._status.text() and not editor._status.isHidden()


def test_hotkey_rejects_invalid_text():
    with pytest.raises(ValueError):
        hotkey().set_value("Ctrl+K, Ctrl+B")
    with pytest.raises(ValueError):
        hotkey().set_value("Quatsch+Unsinn")


# ------------------------------------------------------------------ Verbindung
@pytest.mark.parametrize(
    ("address", "endpoint", "expected"),
    [
        ("example.org", "/api", "http://example.org/api"),
        ("https://example.org:8443/", "api", "https://example.org:8443/api"),
        (" localhost:80 ", "", "http://localhost:80"),
        ("[::1]:9", "/x", "http://[::1]:9/x"),
        ("127.0.0.1", "/x", "http://127.0.0.1/x"),
        ("müller.example", "/x", "http://müller.example/x"),
    ],
)
def test_compose_url(address, endpoint, expected):
    assert compose_url(address, endpoint) == expected


@pytest.mark.parametrize(
    "address",
    ["", "   ", "ftp://x", "http://", "a b", "host:0", "host:99999", "host:abc", "host:", "http://user:pw@host", "user@host",
     "host?x=1", "host#f", "host/pfad", "-host", "a..b", "999.1.1.1", "[::zz]", "ho\\st", "javascript:alert(1)", "x" * 300],
)  # fmt: skip
def test_compose_url_rejects(address):
    with pytest.raises(ConnectionInputError) as info:
        compose_url(address, "/api")
    assert str(info.value)


def test_compose_url_rules_are_configurable():
    assert compose_url("host/base", "/api", allow_path=True) == "http://host/base/api"
    assert compose_url("host", "", schemes=["wss", "ws"], default_scheme="ws") == "ws://host"
    with pytest.raises(ConnectionInputError):
        compose_url("http://host", "", schemes=["https"])


def connection():
    editor = ServerConnectionEditor(endpoints=["/v1", "/v2"])
    editor.set_value({"address": "host:1", "endpoint": "/v1"})
    tests, applies = [], []
    editor.test_requested.connect(tests.append)
    editor.apply_requested.connect(applies.append)
    return editor, tests, applies


def test_connection_test_and_apply_are_separate():
    editor, tests, applies = connection()
    spy = Spy(editor)
    editor._test.click()
    assert tests == [{"address": "host:1", "endpoint": "/v1", "url": "http://host:1/v1"}] and not applies and not spy.edited
    editor._apply.click()
    assert len(applies) == 1


def test_connection_invalid_input_disables_actions():
    editor, tests, _ = connection()
    editor._address.selectAll()
    QTest.keyClicks(editor._address, "ftp://x")
    assert editor.input_error() and not editor._test.isEnabled() and "✖" in editor._url.text()
    editor._address.selectAll()
    QTest.keyClicks(editor._address, "neu:5")
    assert editor._url.text() == "http://neu:5/v1" and editor._apply.isEnabled()
    editor._combo.activated.emit(1)
    assert editor._url.text() == "http://neu:5/v2"
    editor.set_choices(["/v9"])
    assert editor.input_error() and not editor._apply.isEnabled()


def test_connection_feedback_and_outdated_result():
    editor, _, _ = connection()
    editor.set_busy("test")
    assert not editor._test.isEnabled() and "getestet" in editor.result_text()
    editor.show_result(True, "erreichbar")
    assert "erreichbar" in editor.result_text() and editor._test.isEnabled()
    editor.set_busy("test")
    QTest.keyClicks(editor._address, "9")
    editor.show_result(True, "erreichbar")
    assert "vorherige Eingabe" in editor.result_text()
    editor.show_result(False, "Fehler")
    QTest.keyClicks(editor._address, "9")
    assert editor.result_text() == ""


# ------------------------------------------------------------------ Aktion, Info, Auth
def test_action_button_busy_and_result():
    widget = ActionButton("Los & mehr")
    clicks = []
    widget.triggered.connect(lambda: clicks.append(1))
    widget.button.click()
    widget.set_busy(True)
    widget.button.click()
    assert clicks == [1] and "Läuft" in widget.result_text()
    widget.set_busy(False)
    widget.show_result(False, "kaputt")
    assert "kaputt" in widget.result_text() and "✖" in widget.result_text()
    widget.set_allowed(False)
    widget.button.click()
    assert clicks == [1]


def test_info_label_styles():
    widget = InfoLabel("Hallo <b>kein HTML</b>", style="warning")
    assert widget.text() == "Hallo <b>kein HTML</b>" and "⚠" in widget._label.text()
    widget.set_text("ok", "success")
    assert widget.style_name() == "success" and "✔" in widget._label.text()


def test_auth_widget_flow():
    widget = AuthWidget([AuthField("user", "Benutzer", False), AuthField("key", "Schlüssel")])
    requests, edits, locks = [], [], []
    widget.auth_requested.connect(requests.append)
    widget.credentials_edited.connect(lambda: edits.append(1))
    widget.lock_requested.connect(lambda: locks.append(1))
    widget._unlock.click()
    assert not requests and "ausfüllen" in widget.status_text()
    QTest.keyClicks(widget.input("user"), "demo")
    key = widget.input("key")._edit
    QTest.keyClicks(key, "geheim")
    assert edits and key.echoMode() == QLineEdit.EchoMode.Password
    count = len(edits)
    QTest.keyClick(key, Qt.Key.Key_Return)
    assert requests == [{"user": "demo", "key": "geheim"}]
    assert key.text() == "" and len(edits) == count  # Eingabe gelöscht, ohne als Änderung zu gelten
    widget.set_state("checking")
    assert not widget._unlock.isEnabled() and "geprüft" in widget.status_text()
    widget.set_state("granted")
    assert not widget._lock.isHidden()
    widget._lock.click()
    QTest.keyClicks(key, "x")
    assert locks == [1] and len(edits) == count + 1
    widget.set_state("failed", "falsch")
    assert "falsch" in widget.status_text()
    widget.set_allowed(False)
    assert not widget._unlock.isEnabled() and not widget.input("key").isEnabled()


def test_widgets_need_no_session():
    """Alle Editoren sind ohne Renderer anzeigbar."""
    for name in EDITORS:
        editor, *_ = build(name)
        editor.resize(300, 60)
        assert not editor.grab().isNull()
    pump(0.01)
