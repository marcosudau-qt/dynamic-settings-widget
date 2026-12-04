"""Korrekturlauf 01: R01 (kurze Geheimwerte), FW-01…FW-06, EditableLabel und neue Optionen im Renderer.

Ausschließlich synthetische Dummy-Daten; keine echten Zugangsdaten, keine Netzwerkziele außer 127.0.0.1.
"""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from dynamic_settings_widget import (
    ActionResult,
    AdapterUnavailable,
    AuthResult,
    AuthStatus,
    ContextChanged,
    DefinitionError,
    PermissionChanged,
    ScopeRef,
    SettingsView,
    Status,
    StatusChanged,
    ValueReport,
    ValuesChanged,
    WriteResult,
    WriteStatus,
    load_definitions,
)
from dynamic_settings_widget.core.common import WITHHELD, Redactor
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.dummy import DummyAdapter, demo_parameters
from dynamic_settings_widget.testlab.extensions import register_testlab_types

from conftest import GatedAdapter, document, param, pump, setting, wait_until
from test_definitions import DEFS

ADMIN = ScopeRef("mem", "admin")
#: Synthetische Kurz-Geheimwerte, die in keinem Text der Bibliothek vorkommen.
SHORT_SECRETS = ["Q", "ZX"]


@pytest.fixture
def make_view(make_session, registry):
    def build(raw, *adapters, **kwargs):
        session = make_session(raw, *adapters, **kwargs)
        view = SettingsView(session, registry)
        view.resize(900, 700)
        view.show()
        pump(0.02)
        return session, view

    return build


def everything(session) -> str:
    """Alles, was Monitor, Zustände und Anzeige über die Sitzung erreichen kann."""
    parts = [repr([(e.kind, e.target, e.message, e.data) for e in session.events]), repr(session.values())]
    for scope, state in session._auth.items():
        parts.append(f"{scope}:{state.message}")
    for binding, state in session._states.items():
        parts.append(f"{binding}:{state.message}:{state.problem_message}:{state.effective_from}")
    parts.extend(f"{a}:{m}" for a, (_, m) in session._status.items())
    for element in session.tree.walk():
        if element.family == "action":
            result = session.action_state(element.id).result
            parts.append(result.message if result else "")
    return "\n".join(parts)


def leaked(text: str, secret: str) -> bool:
    return f"Echo<{secret}>".casefold() in text.casefold() or f"<{secret}>".casefold() in text.casefold()


# ------------------------------------------------------------------ R01
@pytest.mark.parametrize("secret", ["xy", "k"])
def test_redactor_minimal_reproduction_from_review(secret):
    r = Redactor()
    r.register(secret)
    assert r.scrub_text(f"echo {secret}") != f"echo {secret}"
    assert r.scrub_message(f"Fehler{secret}Ende") == WITHHELD  # auch ohne Wortgrenze bei Freitext von außen
    assert r.scrub_text("Normale Meldung ohne Treffer") == "Normale Meldung ohne Treffer" or secret in "normale meldung ohne treffer"
    long = Redactor()
    long.register("lang-geheim")
    assert long.scrub_text("a lang-geheim b") == "a ••• b"  # lange Werte weiterhin gezielt ersetzt


@pytest.mark.parametrize("secret", SHORT_SECRETS)
def test_short_secret_echo_in_auth_responses_is_withheld(make_session, secret):
    mem = GatedAdapter("mem", {"a": param("int", 5, permission="admin")})
    replies = iter(
        [
            AuthResult(False, f"Echo<{secret}> abgelehnt"),
            AuthResult(True, f"Echo<{secret}> akzeptiert"),
        ]
    )
    mem.hooks["authenticate"] = lambda scope, call: next(replies)
    raw = document({"id": "g", "type": "protected_group", "auth": {"scope": "admin"}, "children": [setting("a")]})
    s = make_session(raw, mem)
    for expected in (AuthStatus.FAILED, AuthStatus.GRANTED):
        assert s.authenticate("g", {"key": secret})
        wait_until(lambda: s.auth(ADMIN).status is not AuthStatus.CHECKING)
        assert s.auth(ADMIN).status is expected
        assert WITHHELD in s.auth(ADMIN).message
    assert not leaked(everything(s), secret)


@pytest.mark.parametrize("secret", SHORT_SECRETS)
def test_short_secret_echo_in_errors_actions_writes_and_events_is_withheld(make_session, secret):
    mem = GatedAdapter(
        "mem",
        {"a": param("int", 5, permission="admin"), "b": param("int", 1)},
        check_credentials=lambda scope, c: True,
        actions={"do": lambda p: ActionResult(True, f"Echo<{secret}> fertig", {"echo": f"Echo<{secret}>"})},
    )
    raw = document(
        {"id": "g", "type": "protected_group", "auth": {"scope": "admin"}, "children": [setting("a")]},
        setting("b"),
        {"id": "act", "type": "action", "action": {"adapter": "mem", "name": "do"}},
    )
    s = make_session(raw, mem)
    assert s.authenticate("g", {"key": secret})
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.GRANTED)
    # Aktionsantwort
    assert s.trigger("act")
    wait_until(lambda: s.action_state("act").result is not None)
    assert WITHHELD in s.action_state("act").result.message
    # Schreibantwort
    mem.hooks["write"] = lambda changes, call: [WriteResult(c.key, WriteStatus.REJECTED, f"Echo<{secret}> abgelehnt") for c in changes]
    s.edit("b", 2)
    report = s.submit()
    wait_until(lambda: report.finished)
    assert WITHHELD in s.state("b").problem_message
    # Fehlertext einer Ausnahme
    mem.hooks["write"] = lambda changes, call: (_ for _ in ()).throw(AdapterUnavailable(f"Echo<{secret}> weg"))
    s.edit("b", 3)
    report = s.submit()
    wait_until(lambda: report.finished)
    # Ereignisse und Wertmeldungen mit Freitext
    mem.emit(StatusChanged("online", f"Echo<{secret}> Status"))
    mem.emit(PermissionChanged("other", True, f"Echo<{secret}> Grund"))
    mem.emit(ValuesChanged((ValueReport("b", effective=1, message=f"Echo<{secret}> Hinweis", effective_from=f"Echo<{secret}>"),)))
    mem.emit(ContextChanged(f"Echo<{secret}> Kontext"))
    pump(0.2)
    assert not leaked(everything(s), secret)


def test_long_secret_handling_unchanged(make_session):
    mem = GatedAdapter("mem", {"a": param("int", 5, permission="admin")})
    mem.hooks["authenticate"] = lambda scope, call: AuthResult(False, "Schlüssel dummy-lang-123 falsch")
    s = make_session(document({"id": "g", "type": "protected_group", "auth": {"scope": "admin"}, "children": [setting("a")]}), mem)
    s.authenticate("g", {"key": "dummy-lang-123"})
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.FAILED)
    assert s.auth(ADMIN).message.endswith("Schlüssel ••• falsch") and "dummy-lang-123" not in everything(s)


# ------------------------------------------------------------------ FW-06
def protected_doc(display="disabled"):
    return document(
        {
            "id": "g",
            "type": "protected_group",
            "label": "Serverstandards",
            "auth": {"scope": "admin", "locked_display": display},
            "children": [setting("a"), setting("b"), {"id": "act", "type": "action", "action": {"adapter": "mem", "name": "do"}}],
        }
    )


def admin_adapter():
    return GatedAdapter(
        "mem",
        {"a": param("int", 5, permission="admin"), "b": param("int", 6, permission="admin")},
        check_credentials=lambda scope, c: c["key"].reveal() == "dummy-ok",
        actions={"do": lambda p: ActionResult(True)},
    )


def test_protected_settings_visible_disabled_and_announced_before_auth(make_view):
    s, view = make_view(protected_doc(), admin_adapter())
    group = view.widgets["g"]
    for eid in ("a", "b"):
        row = view.widgets[eid]
        assert row.isVisible() and not row.editor.isEnabled() and "Gesperrt" in row.chip_text()
    assert "2 Einstellungen und 1 Aktion – sichtbar, bis zur Freigabe gesperrt" in group.box.hint_text()
    assert "🔒" in group.box.title()
    height = group.height()
    auth = group.auth_panel.widget
    QTest.keyClicks(auth.input("key")._edit, "dummy-ok")
    auth._unlock.click()
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.GRANTED)
    pump(0.05)
    assert view.widgets["a"].editor.isEnabled() and "🔓" in group.box.title() and group.box.hint_text() == ""
    s.lock(ADMIN, "Manuell gesperrt")
    pump(0.05)
    assert not view.widgets["a"].editor.isEnabled() and "gesperrt" in group.box.hint_text()
    assert abs(group.height() - height) <= 30  # Layout bleibt weitgehend stabil


def test_hidden_locked_display_names_what_follows(make_view):
    _, view = make_view(protected_doc("hidden"), admin_adapter())
    assert not view.widgets["a"].isVisible()
    assert "werden nach der Freigabe angezeigt" in view.widgets["g"].box.hint_text()


def test_unknown_values_are_not_invented(make_view):
    mem = GatedAdapter("mem", {"a": param("int", 5), "f": param("float", 0.5)})
    gate = mem.hold("read")
    raw = document(setting("a"), setting("f", "float", widget="slider_spin", min=0, max=1))
    s, view = make_view(raw, mem, start=False)
    s.start()
    pump(0.1)
    spin = view.widgets["a"].editor
    slider = view.widgets["f"].editor
    assert spin.value() is None and spin.spin_box.text() == "" and slider.slider.unknown
    gate.set()
    wait_until(lambda: s.state("a").known)
    pump(0.05)
    assert spin.value() == 5 and not slider.slider.unknown


def test_testlab_window_fits_on_small_screens(app):
    window = TestLabWindow(start_server=False)
    try:
        area = window.screen().availableGeometry()
        assert window.width() <= area.width() and window.height() <= area.height()
        assert window.width() <= 1440 and window.height() <= 900
    finally:
        window.close()


# ------------------------------------------------------------------ FW-01 … FW-05 im Renderer
def gallery_view(make_view, registry):
    register_testlab_types(registry)
    parameters = {k: p for k, p in demo_parameters().items() if k.startswith("gallery.")}
    dummy = DummyAdapter(parameters=parameters)
    dummy.scenario.latency = 0
    return make_view(json.loads((DEFS / "gallery.json").read_text(encoding="utf-8")), dummy) + (dummy,)


def test_slider_and_spin_options_from_definition(make_view, registry):
    s, view, _ = gallery_view(make_view, registry)
    inline = view.widgets["gallery.slider_inline"].editor
    assert inline.options()["inline_edit"] and inline.options()["value_position"] == "left"
    assert inline._layout.indexOf(inline.slider) == 1 and inline.display_text() == "70 %"
    view.navigate_to("gallery.slider_inline")
    inline.start_inline_edit()
    line = inline.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClicks(line, "75")
    QTest.keyClick(inline.spin_box, Qt.Key.Key_Return)
    assert s.state("gallery.slider_inline").draft == 75 and not inline.is_inline_editing()
    spin = view.widgets["gallery.int_inline"].editor
    assert spin.options()["inline_edit"] and spin.display_text() == "4"


def test_font_editor_shows_sensible_default(make_view, registry):
    _, view, _ = gallery_view(make_view, registry)
    optional = view.widgets["gallery.font"].editor
    assert optional.value() is None and optional.combo_box.currentText().startswith("Systemstandard (")
    assert optional.shown_family() == optional.default_family()
    raw = document(setting("f", "font", default="Gibt Es Nicht Sans"))
    mem = GatedAdapter("mem", {"f": param("font", None, constraints={"optional": True})})
    s, view2 = make_view(raw, mem)
    editor = view2.widgets["f"].editor
    assert editor.default_family() == "Gibt Es Nicht Sans" and "Gibt Es Nicht Sans" in editor.combo_box.placeholderText()
    assert not s.dirty  # reine Anzeige erzeugt keinen Entwurf


def test_path_check_require_blocks_and_warn_does_not(make_view, registry, tmp_path):
    existing = tmp_path / "da.txt"
    existing.write_text("x", encoding="utf-8")
    raw = document(
        setting("must", "path", options={"mode": "open", "check": "require"}),
        setting("hint", "path", options={"mode": "open", "check": "warn"}),
    )
    mem = GatedAdapter("mem", {"must": param("path", str(existing)), "hint": param("path", str(existing))})
    s, view = make_view(raw, mem)
    must, hint = view.widgets["must"].editor, view.widgets["hint"].editor
    for editor in (must, hint):
        editor.line_edit.selectAll()
        QTest.keyClicks(editor.line_edit, str(tmp_path / "fehlt.txt"))
    assert s.state("must").status is Status.INVALID and "nicht gefunden" in s.state("must").local_error
    assert s.state("hint").status is Status.MODIFIED and hint.check_result()[0] == "problem"
    assert not s.submit().ok or s.state("must").status is Status.INVALID
    assert not (tmp_path / "fehlt.txt").exists()


def test_path_check_cannot_be_weakened_by_override(registry):
    base = document(setting("p", "path", options={"check": "require"}))
    weaken = {"format": "dynamic-settings-override", "version": 1, "operations": [{"op": "update", "target": "p", "set": {"options": {"check": "warn"}}}]}
    loaded = load_definitions(base, weaken, registry=registry, use_env=False)
    assert loaded.override_error is not None and "verschärft" in str(loaded.override_error)
    tighten = {"format": "dynamic-settings-override", "version": 1, "operations": [{"op": "update", "target": "p", "set": {"options": {"check": "require", "start_dir": "C:/"}}}]}
    assert load_definitions(document(setting("p", "path", options={"check": "warn"})), tighten, registry=registry, use_env=False).override_error is None


def test_invalid_new_options_are_diagnosed(registry):
    for bad in ({"widget": "slider_spin", "options": {"value_position": "oben"}}, {"datatype": "path", "options": {"check": "immer"}}):
        raw = document(setting("x", bad.pop("datatype", "int"), **bad))
        with pytest.raises(DefinitionError):
            load_definitions(raw, registry=registry, use_env=False)


def test_multi_choice_natural_height_follows_dynamic_options(make_view, registry):
    s, view, dummy = gallery_view(make_view, registry)
    multi = view.widgets["gallery.multi"].editor
    assert multi.list_widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert multi.visible_rows() == multi.list_widget.count() == 4
    before = multi.list_widget.height()
    sounds = [*dummy.choices("sounds"), {"value": "neu", "label": "Neu"}]
    dummy.set_choices("sounds", sounds)  # meldet ChoicesChanged
    wait_until(lambda: multi.list_widget.count() == 5)
    assert multi.list_widget.height() > before
    long = view.widgets["gallery.multi_long"].editor
    assert long.visible_rows() == 5 and long.list_widget.count() == 12
    assert long.list_widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_editable_label_in_generated_ui(make_view, registry):
    s, view, _ = gallery_view(make_view, registry)
    view.navigate_to("gallery.editable")
    editor = view.widgets["gallery.editable"].editor
    assert editor.value() == "Profil Büro"
    editor.start_editing()
    editor.line_edit.selectAll()
    QTest.keyClicks(editor.line_edit, "Labor")
    assert not s.dirty  # vor der Bestätigung kein Entwurf
    QTest.keyClick(editor.line_edit, Qt.Key.Key_Return)
    assert s.state("gallery.editable").draft == "Labor"


def test_hotkey_icon_buttons_in_generated_ui(make_view, registry):
    _, view, _ = gallery_view(make_view, registry)
    editor = view.widgets["gallery.hotkey"].editor
    for button in (editor._record, editor._suggest, editor._clear):
        assert button.text() == "" and not button.icon().isNull() and button.toolTip() and button.accessibleName()
    editor._record.click()
    assert editor.is_capturing() and editor._field.styleSheet() and "Aufnahme läuft" in editor._status.text()
    QTest.keyClick(editor._field, Qt.Key.Key_Escape)
    assert not editor.is_capturing() and editor._field.styleSheet() == ""


def test_event_feedback_demo_conditions(make_view, registry):
    register_testlab_types(registry)
    raw = json.loads((DEFS / "demo.json").read_text(encoding="utf-8"))
    dummy = DummyAdapter()
    dummy.scenario.latency = 0
    s, view = make_view(raw, dummy)
    assert s.access("feedback.event.start.speed").visible and s.access("feedback.event.start.color").visible
    assert not s.access("feedback.event.stop.speed").visible and not s.access("feedback.event.stop.color").visible
    s.edit("feedback.event.stop.effect", "solid")
    assert s.access("feedback.event.stop.color").visible and not s.access("feedback.event.stop.speed").visible
    sounds = [o.value for o in s.constraints(s.element("feedback.event.start.sound")).choices]
    assert "" in sounds and "gong.wav" in sounds


def _icon_ink(button) -> int:
    """Mittlere Helligkeit der gezeichneten (nicht transparenten) Symbolpixel."""
    image = button.icon().pixmap(16, 16).toImage()
    values = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    ink = [c.lightness() for c in values if c.alpha() > 200]
    assert ink, "Symbol ist leer"
    return sum(ink) // len(ink)


def test_standalone_icons_follow_runtime_color_scheme(app):
    """Symbole passen nach jedem Wechsel zur gerade gültigen Palette.

    Offscreen ändert ``setColorScheme`` die Palette nicht; dort prüft der zweite Teil den
    Weg über eine ausdrücklich gesetzte Fensterpalette. Auf der echten Plattform
    (``DSW_GUI=1``) wechselt das Schema tatsächlich.
    """
    from PySide6.QtGui import QColor, QPalette

    window = TestLabWindow(start_server=False)
    try:
        window.show()
        gallery = window.gallery
        buttons = [gallery.editors["Dateieditor"].browse_button, gallery.editors["Bearbeitbare Beschriftung"]._button,
                   gallery.editors["HotkeyEditor"]._suggest]  # fmt: skip

        def check() -> None:
            for button in buttons:
                light_ink = button.palette().color(QPalette.ColorRole.ButtonText).lightness() > 128
                assert (_icon_ink(button) > 128) == light_ink, button.accessibleName()

        for scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
            window.set_color_scheme(scheme)
            pump(0.4)
            check()
        dark = QPalette(QColor("#202124"))
        dark.setColor(QPalette.ColorRole.ButtonText, QColor("#f0f0f0"))
        window.setPalette(dark)
        pump(0.2)
        check()
        assert _icon_ink(buttons[0]) > 128
    finally:
        window.close()
