"""Renderer, Container, Einstellungszeile und Dialog mit echten Widgets."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QTabWidget

from dynamic_settings_widget import (
    ActionResult,
    BoxContainer,
    DefinitionError,
    ElementWidget,
    SettingsDialog,
    SettingsPanel,
    SettingsView,
    Status,
    WriteResult,
    WriteStatus,
    load_definitions,
)
from dynamic_settings_widget.core.common import SECRET_SET
from dynamic_settings_widget.testlab.dummy import DUMMY_INNER_KEY, DUMMY_LOCAL_KEY, DummyAdapter, demo_parameters
from dynamic_settings_widget.testlab.extensions import GridContainer, RatingEditor, register_testlab_types
from dynamic_settings_widget.ui.row import SettingRow, STATUS_STYLE
from dynamic_settings_widget.widgets import SliderSpinBox, SwitchEditor

from conftest import GatedAdapter, document, param, pump, setting, wait_until
from test_definitions import DEFS


@pytest.fixture
def make_view(make_session, registry):
    def build(raw, *adapters, cls=SettingsView, **kwargs):
        session = make_session(raw, *adapters, **kwargs)
        view = cls(session, registry)
        view.resize(900, 600)
        view.show()
        pump(0.02)
        return session, view

    return build


def mem(**params):
    return GatedAdapter("mem", params or {"a": param("int", 5, constraints={"min": 0, "max": 10}, default=3)})


# ------------------------------------------------------------------ Container
def test_tab_positions_and_nesting(make_view):
    for position, expected in (
        ("top", QTabWidget.TabPosition.North),
        ("bottom", QTabWidget.TabPosition.South),
        ("left", QTabWidget.TabPosition.West),
        ("right", QTabWidget.TabPosition.East),
    ):
        raw = document()
        raw["root"] = {
            "type": "tabs",
            "options": {"position": position},
            "children": [
                {"id": "p1", "type": "page", "label": "Eins & Zwei", "children": [setting("a")]},
                {"id": "t", "type": "tabs", "children": [{"id": "p2", "type": "page", "children": []}]},
            ],
        }
        _, view = make_view(raw, mem())
        tabs = view.root_widget.tabs
        assert tabs.tabPosition() == expected and tabs.count() == 2
        assert tabs.tabText(0).startswith("Eins")
        assert not tabs.grab().isNull()


def test_side_tabs_are_readable_horizontally(make_view):
    raw = document()
    raw["root"] = {"type": "tabs", "options": {"position": "left"}, "children": [{"id": "p", "type": "page", "label": "Darstellung"}]}
    _, view = make_view(raw, mem(a=param("int", 1)))
    size = view.root_widget.tabs.tabBar().tabRect(0).size()
    assert size.width() > size.height()


def test_container_types_and_order(make_view):
    raw = document(
        {"id": "g", "type": "group", "label": "Gruppe", "children": [setting("a")]},
        {"id": "c", "type": "collapsible", "label": "Auf/Zu", "children": [{"id": "i1", "type": "info", "text": "x"}]},
        {"id": "h", "type": "hbox", "children": [{"id": "i2", "type": "info", "text": "l"}, {"id": "i3", "type": "info", "text": "r"}]},
        {"id": "v", "type": "vbox", "children": [{"id": "i4", "type": "info", "text": "o"}, {"id": "i5", "type": "info", "text": "u"}]},
    )
    _, view = make_view(raw, mem())
    w = view.widgets
    assert w["g"].box.title() == "Gruppe"
    assert w["i2"].mapToGlobal(w["i2"].rect().topLeft()).x() < w["i3"].mapToGlobal(w["i3"].rect().topLeft()).x()
    assert w["i4"].mapToGlobal(w["i4"].rect().topLeft()).y() < w["i5"].mapToGlobal(w["i5"].rect().topLeft()).y()
    assert not w["i1"].isVisible() and not w["c"].is_expanded()
    w["c"].toggle.click()
    pump(0.02)
    assert w["i1"].isVisible()
    w["c"].toggle.click()
    assert not w["i1"].isVisible()


def test_hbox_stacks_when_narrow(make_view):
    raw = document({"id": "h", "type": "hbox", "children": [setting("a"), setting("b")]})
    _, view = make_view(raw, mem(a=param("int", 1), b=param("int", 2)))
    view.resize(1200, 400)
    pump(0.05)
    assert not view.widgets["h"].is_stacked()
    view.resize(420, 400)
    pump(0.05)
    assert view.widgets["h"].is_stacked()
    view.resize(1200, 400)
    pump(0.05)
    assert not view.widgets["h"].is_stacked()


def test_custom_container_widget_element_and_page(make_session, registry):
    register_testlab_types(registry)
    raw = document(
        {
            "id": "grid",
            "type": "grid",
            "options": {"columns": 2},
            "children": [setting("a", widget="rating"), {"id": "m", "type": "level_meter", "options": {"setting": "a"}}],
        },
        {"id": "s", "type": "swatch_page"},
    )
    loaded = load_definitions(raw, registry=registry, use_env=False)
    from dynamic_settings_widget import SettingsSession

    session = SettingsSession(loaded.tree, [mem(a=param("int", 2, constraints={"min": 0, "max": 5}))])
    session.start()
    view = SettingsView(session, registry)
    view.show()
    wait_until(lambda: session.value("a") == 2)
    assert isinstance(view.widgets["grid"], GridContainer) and isinstance(view.widgets["a"].editor, RatingEditor)
    view.widgets["a"].editor.buttons[3].click()
    assert session.value("a") == 4 and view.widgets["m"].bar.value() == 58
    view.widgets["s"].button.click()
    assert view.widgets["s"].count == 1
    session.close()


def test_builder_contract_is_enforced(make_session, registry):
    registry.register_container("falsch", lambda c: ElementWidget(c))
    registry.register_element("ohne_access", lambda c: QLineEdit("frei"))
    raw = document({"id": "x", "type": "ohne_access", "enabled": False})
    session = make_session(raw)
    view = SettingsView(session, registry)
    assert not view.widgets["x"].isEnabled()  # auch beliebige QWidgets werden gesperrt
    session = make_session(document({"id": "x", "type": "falsch"}))
    with pytest.raises(TypeError):
        SettingsView(session, registry)


def test_custom_container_subclass_is_small(make_session, registry):
    class Plain(BoxContainer):
        def __init__(self, context):
            super().__init__(context)
            from PySide6.QtWidgets import QVBoxLayout

            QVBoxLayout(self).addWidget(self.content)

    registry.register_container("plain", Plain)
    session = make_session(document({"id": "p", "type": "plain", "children": [setting("a")]}), mem())
    view = SettingsView(session, registry)
    assert view.widgets["a"].editor.value() == 5


# ------------------------------------------------------------------ Alle Typen generiert
USER_EDITS = {
    "gallery.text": "neu",
    "gallery.multiline": "eins\nzwei",
    "gallery.password": "geheim-neu",
    "gallery.int": 7,
    "gallery.float": 2.5,
    "gallery.slider_int": 55,
    "gallery.slider_float": 0.6,
    "gallery.optional_int": 3,
    "gallery.hotkey": "Ctrl+Alt+F9",
    "gallery.checkbox": False,
    "gallery.switch": True,
    "gallery.dropdown": "c",
    "gallery.dynamic": "mic-2",
    "gallery.buttons": 3,
    "gallery.multi": ["stop", "done"],
    "gallery.color": "#AABBCC",
    "gallery.color_alpha": "#11AABBCC",
    "gallery.font": "Arial",
    "gallery.path": "C:/x.txt",
    "gallery.directory": "C:/",
    "gallery.rating": 1,
    "gallery.deferred": 9,
    "gallery.immediate": True,
}


@pytest.fixture
def gallery(make_session, registry):
    register_testlab_types(registry)
    parameters = {k: p for k, p in demo_parameters().items() if k.startswith("gallery.")}
    dummy = DummyAdapter(parameters=parameters)
    dummy.scenario.latency = 0
    session = make_session(json.loads((DEFS / "gallery.json").read_text(encoding="utf-8")), dummy)
    panel = SettingsPanel(session, registry)
    panel.resize(1000, 700)
    panel.show()
    pump(0.05)
    return session, panel, dummy


def test_gallery_contains_every_builtin_type(gallery, registry):
    session, panel, _ = gallery
    used = {e.type for e in session.tree.walk()}
    assert set(registry.elements) - {"level_meter"} <= used
    widgets = {e.widget for e in session.tree.walk() if e.is_setting}
    from dynamic_settings_widget.testlab.structured import open_structured_profile

    structured, _ = open_structured_profile(registry)
    structured_widgets = {e.widget for e in structured.tree.settings()}
    assert {"typed_list", "string_map", "structure_view", "exact_int"} <= structured_widgets
    assert set(registry.widgets) <= widgets | structured_widgets
    assert set(panel.view.widgets) == {e.id for e in session.tree.walk()}


@pytest.mark.parametrize("element_id", USER_EDITS)
def test_every_editor_roundtrip_in_generated_ui(gallery, element_id):
    session, panel, dummy = gallery
    row = panel.view.widgets[element_id]
    assert panel.view.navigate_to(element_id)
    editor = row.editor
    if element_id != "gallery.password":
        assert editor.value() == session.value(element_id)
    value = USER_EDITS[element_id]
    editor.set_value(value)  # Anzeige …
    editor._user_changed()  # … und Meldung wie durch den Benutzer
    state = session.state(element_id)
    if element_id != "gallery.immediate":
        assert state.status is Status.MODIFIED and "Geändert" in row.chip_text()
        assert panel.apply_button.isEnabled()
        report = panel.apply()
        wait_until(lambda: report.finished)
        assert report.ok, report
    expected = Status.PENDING if element_id == "gallery.deferred" else Status.CLEAN
    wait_until(lambda: state.status is expected)
    stored = dummy.parameters[element_id]
    actual = stored.requested if element_id == "gallery.deferred" else stored.value
    assert (actual.reveal() if element_id == "gallery.password" else actual) == value
    if element_id == "gallery.password":
        assert editor.value() is SECRET_SET and editor.text() == ""
    else:
        assert editor.value() == value


def test_adapter_changes_reach_every_editor(gallery):
    session, panel, dummy = gallery
    for element_id, value in USER_EDITS.items():
        if element_id != "gallery.password":
            dummy.set_value(element_id, value)
    for element_id, value in USER_EDITS.items():
        if element_id != "gallery.password":
            wait_until(lambda e=element_id, v=value: panel.view.widgets[e].editor.value() == v, message=element_id)
    assert not session.dirty


def test_gallery_actions_infos_and_catch_all(gallery):
    session, panel, dummy = gallery
    w = panel.view.widgets
    w["gallery.action_fail"].widget.button.click()
    wait_until(lambda: "Fehlschlag" in w["gallery.result"].widget.text())
    assert w["gallery.result"].widget.style_name() == "error"
    dummy.set_value("gallery.switch", True)
    wait_until(lambda: w["gallery.live"].widget.text().endswith("Ein"))
    assert "auto.memory.gallery.extra_compatible" in w
    assert "Nicht editierbar" in w["auto.memory.gallery.extra_unsupported"].widget.text()


def test_gallery_connection_widget(gallery):
    session, panel, dummy = gallery
    row = panel.view.widgets["gallery.connection"]
    editor = row.editor
    assert editor._url.text() == "http://localhost:8765/api/v1"
    before = dict(dummy.parameters["gallery.connection"].value)
    editor._address.selectAll()
    QTest.keyClicks(editor._address, "https://neu.example:9")
    editor._test.click()
    wait_until(lambda: "erreichbar" in editor.result_text())
    assert dummy.parameters["gallery.connection"].value == before  # Test ohne Übernahme
    assert session.state("gallery.connection").status is Status.MODIFIED
    assert not panel.apply_button.isEnabled()  # gehört nicht zur allgemeinen Übernahme
    editor._apply.click()
    wait_until(lambda: "Verbunden" in editor.result_text())
    assert dummy.parameters["gallery.connection"].value["address"] == "https://neu.example:9"
    assert session.state("gallery.connection").status is Status.CLEAN
    editor._address.selectAll()
    QTest.keyClicks(editor._address, "fail.example")
    editor._apply.click()
    wait_until(lambda: session.state("gallery.connection").status is Status.REJECTED)
    assert "abgelehnt" in editor.result_text()
    assert dummy.parameters["gallery.connection"].value["address"] == "https://neu.example:9"


def test_protected_groups_in_ui(gallery):
    session, panel, dummy = gallery
    panel.view.navigate_to("g.protected_group")
    w = panel.view.widgets
    group, row, inner = w["g.protected_group"], w["gallery.protected"], w["gallery.inner"]
    auth = group.auth_panel.widget
    inner_auth = w["g.inner"].auth_panel.widget
    assert auth._unlock.isEnabled() and not row.editor.isEnabled() and "Gesperrt" in row.chip_text()
    assert not w["gallery.protected_action"].widget.button.isEnabled()
    assert not inner_auth._unlock.isEnabled()
    assert not w["gallery.hidden"].isVisible()
    assert w["gallery.readable"].editor.isEnabled() and w["gallery.readable"].editor.is_read_only()
    assert "🔒" in group.box.title()
    dummy.scenario.latency = 0.1
    QTest.keyClicks(auth.input("key")._edit, "falsch")
    auth._unlock.click()
    assert "geprüft" in auth.status_text() and not row.editor.isEnabled()
    wait_until(lambda: "nicht akzeptiert" in auth.status_text())
    assert not row.editor.isEnabled()
    QTest.keyClicks(auth.input("key")._edit, DUMMY_LOCAL_KEY)
    auth._unlock.click()
    wait_until(lambda: row.editor.isEnabled())
    assert auth.input("key")._edit.text() == "" and "🔓" in group.box.title()
    assert w["gallery.hidden"].isVisible() and not w["gallery.readable"].editor.is_read_only()
    assert w["gallery.protected_action"].widget.button.isEnabled()
    assert not inner.editor.isEnabled() and inner_auth._unlock.isEnabled()
    QTest.keyClicks(inner_auth.input("key")._edit, DUMMY_INNER_KEY)
    inner_auth._unlock.click()
    wait_until(lambda: inner.editor.isEnabled())
    # Änderung des Schlüssels hebt die Freigabe sofort auf – auch für innere Bereiche.
    QTest.keyClicks(auth.input("key")._edit, "x")
    assert not row.editor.isEnabled() and not inner.editor.isEnabled() and not inner_auth._unlock.isEnabled()
    wait_until(lambda: not dummy.has_permission("local_admin"))
    # Externe Berechtigung
    external = w["gallery.external"]
    assert not external.editor.isEnabled()
    dummy.set_permission("operator", True)
    wait_until(lambda: external.editor.isEnabled())


def test_key_change_during_check_wins(gallery):
    session, panel, dummy = gallery
    w = panel.view.widgets
    auth = w["g.protected_group"].auth_panel.widget
    dummy.scenario.latency = 0.15
    QTest.keyClicks(auth.input("key")._edit, DUMMY_LOCAL_KEY)
    auth._unlock.click()
    QTest.keyClicks(auth.input("key")._edit, "x")
    pump(0.5)
    assert not w["gallery.protected"].editor.isEnabled() and not dummy.has_permission("local_admin")


# ------------------------------------------------------------------ Einstellungszeile
def test_row_shows_every_state_with_text(make_view):
    adapter = mem(a=param("int", 5, deferred=True, constraints={"min": 0, "max": 10}))
    session, view = make_view(document(setting("a", effect="next_activation")), adapter)
    row = view.widgets["a"]
    assert row.chip_text() == ""
    row.editor.spin_box.setValue(8)
    assert row.chip_text() == "● Geändert"
    gate = adapter.hold("write")
    report = session.submit()
    pump(0.05)
    assert "Übermittlung" in row.chip_text()
    row.editor.spin_box.setValue(9)
    assert "Geändert" in row.chip_text()
    session.discard("a")
    gate.set()
    wait_until(lambda: report.finished)
    assert "Ausstehend" in row.chip_text() and "derzeit noch: 5" in row.message_text()
    assert row.editor.value() == 8
    adapter.activate()
    wait_until(lambda: row.chip_text() == "")
    for status, text in ((WriteStatus.REJECTED, "Abgelehnt"), (WriteStatus.CONFLICT, "Konflikt"), (WriteStatus.UNKNOWN, "Unklar")):
        adapter.hooks["write"] = lambda changes, call, s=status: [WriteResult(c.key, s, f"Grund {s.value}") for c in changes]
        row.editor.spin_box.setValue(3)
        report = session.submit()
        wait_until(lambda: report.finished)
        pump(0.05)
        assert text in row.chip_text() and "Grund" in row.message_text()
        session.discard("a")
        session.reload()
        wait_until(lambda: not session._ops)
    assert all(symbol and text for status, (symbol, text, _) in STATUS_STYLE.items() if status is not Status.CLEAN)


def test_row_marks_out_of_range_and_wrong_type_values(make_view):
    adapter = mem()
    session, view = make_view(document(setting("a", max=10)), adapter)
    row = view.widgets["a"]
    adapter.set_value("a", 99)
    wait_until(lambda: "Ungültig" in row.chip_text())
    assert row.editor.value() == 99 and not session.dirty
    adapter.set_value("a", "kaputt")
    wait_until(lambda: "nicht darstellbar" in row.message_text())
    assert row.editor.value() is None and not session.dirty
    row.editor.spin_box.setValue(4)
    assert session.value("a") == 4 and "Geändert" in row.chip_text()


def test_details_popup_values_and_resets(make_view):
    session, view = make_view(document(setting("a", default=2, optional=True)), mem(a=param("int", 5, constraints={"optional": True}, default=3)))
    row = view.widgets["a"]
    row.editor.spin_box.setValue(8)
    popup = row.show_details()
    assert popup.texts["Entwurf"] == "8" and popup.texts["Wirksam"] == "5"
    assert popup.texts["Serverstandard"] == "3" and popup.texts["Definitionsstandard"] == "2"
    assert popup.texts["Pfad"] == "/a" and popup.texts["Bindung"] == "mem:a"
    popup.buttons["Serverstandard"].click()
    assert session.value("a") == 3
    row.show_details().buttons["Definitionsstandard"].click()
    assert session.value("a") == 2
    row.show_details().buttons["Nicht setzen"].click()
    assert session.value("a") is None and row.editor.value() is None
    row.show_details().buttons["Entwurf verwerfen"].click()
    assert session.value("a") == 5


def test_details_of_secret_show_no_text(make_view):
    session, view = make_view(document(setting("k", "secret")), mem(k=param("secret", None)))
    session.edit("k", "streng-geheim")
    popup = view.widgets["k"].show_details()
    assert "streng-geheim" not in json.dumps(popup.texts)


def test_dependency_updates_ui(make_view):
    raw = document(setting("led", "bool", widget="switch"), setting("level", widget="slider_spin", min=0, max=100, visible={"setting": "led", "equals": True}))
    session, view = make_view(raw, mem(led=param("bool", False), level=param("int", 5)))
    level = view.widgets["level"]
    assert isinstance(level.editor, SliderSpinBox) and not level.isVisible()
    switch = view.widgets["led"].editor
    assert isinstance(switch, SwitchEditor)
    switch._button.click()
    assert level.isVisible()
    switch._button.click()
    assert not level.isVisible()


def test_hidden_tab(make_view):
    raw = document()
    raw["root"] = {
        "type": "tabs",
        "children": [
            {"id": "p1", "type": "page", "children": [setting("a")]},
            {"id": "p2", "type": "page", "visible": {"setting": "a", "gt": 7}, "children": []},
        ],
    }
    session, view = make_view(raw, mem())
    tabs = view.root_widget.tabs
    assert not tabs.isTabVisible(1)
    session.edit("a", 9)
    assert tabs.isTabVisible(1)
    assert view.navigate_to("/p2") and tabs.currentIndex() == 1
    session.discard_all()
    assert not tabs.isTabVisible(1) and not view.navigate_to("p2")


def test_badges_and_navigation(make_view):
    raw = document()
    raw["root"] = {
        "type": "tabs",
        "children": [
            {"id": "p1", "type": "page"},
            {"id": "p2", "type": "page", "children": [{"id": "c", "type": "collapsible", "children": [setting("a")]}]},
        ],
    }
    session, view = make_view(raw, mem())
    assert view.navigate_to("/p2/c/a")
    assert view.root_widget.tabs.currentIndex() == 1 and view.widgets["c"].is_expanded()
    session.edit("a", 8)
    wait_until(lambda: "●" in view.root_widget.tabs.tabText(1))
    session.edit("a", 99)
    wait_until(lambda: "⚠" in view.root_widget.tabs.tabText(1))
    session.discard_all()
    wait_until(lambda: view.root_widget.tabs.tabText(1) == "p2")
    assert not view.navigate_to("gibtsnicht")


def test_catch_all_updates_ui_at_runtime(make_view):
    from dynamic_settings_widget import MetadataChanged

    adapter = mem(a=param("int", 1))
    _, view = make_view(document({"id": "rest", "type": "group", "catch_all": {}}), adapter)
    assert isinstance(view.widgets["auto.mem.a"], SettingRow)
    adapter.parameters["b"] = param("bool", True)
    del adapter.parameters["a"]
    adapter.emit(MetadataChanged())
    wait_until(lambda: "auto.mem.b" in view.widgets and view.widgets["auto.mem.b"].editor.value() is True)
    assert "auto.mem.a" not in view.widgets
    view.widgets["auto.mem.b"].editor._box.click()
    assert view.session.value("auto.mem.b") is False


def test_metadata_constraints_reach_editor(make_view):
    adapter = mem(a=param("int", 5, constraints={"min": 2, "max": 7, "unit": "dB"}))
    _, view = make_view(document(setting("a", min=0, max=100)), adapter)
    spin = view.widgets["a"].editor.spin_box
    assert (spin.minimum(), spin.maximum()) == (2, 7) and spin.text() == "5 dB"


def test_action_confirmation(make_view, monkeypatch):
    adapter = GatedAdapter("mem", {}, actions={"do": lambda p: ActionResult(True, "fertig")})
    session, view = make_view(document({"id": "x", "type": "action", "confirm": "Sicher?", "action": {"adapter": "mem", "name": "do"}}), adapter)
    answers = [False, True]
    asked = []
    monkeypatch.setattr(view, "confirm", lambda text: asked.append(text) or answers.pop(0))
    button = view.widgets["x"].widget
    button.button.click()
    assert asked == ["Sicher?"] and adapter.count("invoke") == 0
    gate = adapter.hold("invoke")
    button.button.click()
    assert button.is_busy() and not button.button.isEnabled()
    gate.set()
    wait_until(lambda: "fertig" in button.result_text())


# ------------------------------------------------------------------ Dialog
def test_ok_applies_and_closes_only_after_confirmation(make_view):
    adapter = mem()
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    results = []
    dialog.finished.connect(results.append)
    session.edit("a", 8)
    gate = adapter.hold("write")
    dialog.panel.ok_button.click()
    pump(0.05)
    assert dialog.isVisible() and results == []
    gate.set()
    wait_until(lambda: results == [1])
    assert adapter.parameters["a"].value == 8


def test_ok_stays_open_on_error(make_view):
    adapter = mem()
    adapter.hooks["write"] = lambda changes, call: [WriteResult(c.key, WriteStatus.REJECTED, "nein") for c in changes]
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    session.edit("a", 8)
    dialog.panel.ok_button.click()
    wait_until(lambda: "abgelehnt" in dialog.panel.status.text())
    assert dialog.isVisible() and session.value("a") == 8
    session.edit("a", 99)
    dialog.panel.ok_button.click()
    assert dialog.isVisible() and "ungültige" in dialog.panel.status.text()


def test_ok_without_changes_closes_directly(make_view):
    _, dialog = make_view(document(setting("a")), mem(), cls=SettingsDialog)
    dialog.panel.ok_button.click()
    assert not dialog.isVisible()


def test_ok_does_not_close_over_newer_edits(make_view):
    adapter = mem()
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    session.edit("a", 8)
    gate = adapter.hold("write")
    dialog.panel.ok_button.click()
    session.edit("a", 9)
    gate.set()
    wait_until(lambda: "neuere" in dialog.panel.status.text())
    assert dialog.isVisible() and session.value("a") == 9


@pytest.mark.parametrize("how", ["button", "escape", "close"])
def test_cancel_discards_drafts(make_view, how):
    adapter = mem()
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    session.edit("a", 8)
    if how == "button":
        dialog.panel.cancel_button.click()
    elif how == "escape":
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        dialog.close()
    pump(0.02)
    assert not dialog.isVisible() and not session.dirty and adapter.parameters["a"].value == 5 and adapter.count("write") == 0


def test_cancel_during_ok_keeps_running_write(make_view):
    adapter = mem()
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    session.edit("a", 8)
    gate = adapter.hold("write")
    dialog.panel.ok_button.click()
    dialog.panel.cancel_button.click()
    assert not dialog.isVisible()
    gate.set()
    wait_until(lambda: session.state("a").effective == 8)  # nicht scheinbar rückgängig gemacht
    assert adapter.parameters["a"].value == 8


def test_ok_asks_before_dropping_explicit_drafts(make_view, monkeypatch):
    adapter = GatedAdapter("mem", {"c": param("connection", {"address": "alt:1", "endpoint": ""})})
    raw = document(setting("c", "connection", actions={"apply": {"adapter": "mem", "name": "connect"}}))
    session, dialog = make_view(raw, adapter, cls=SettingsDialog)
    session.edit("c", {"address": "neu:1", "endpoint": ""})
    answers = [False, True]
    monkeypatch.setattr(dialog.panel, "confirm_discard", lambda text: answers.pop(0))
    dialog.panel.ok_button.click()
    assert dialog.isVisible() and session.dirty
    dialog.panel.ok_button.click()
    assert not dialog.isVisible() and not session.dirty


def test_unfinished_typing_is_committed_on_apply(make_view):
    adapter = mem(a=param("int", 50, constraints={"min": 10, "max": 100}))
    session, panel = make_view(document(setting("a", min=10, max=100)), adapter, cls=SettingsPanel)
    line = panel.view.widgets["a"].editor.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClicks(line, "75")
    panel.apply_button.click()
    wait_until(lambda: adapter.parameters["a"].value == 75)


def test_reopening_dialog_shows_session_state(make_view, registry):
    adapter = mem(a=param("int", 5, deferred=True))
    session, dialog = make_view(document(setting("a")), adapter, cls=SettingsDialog)
    session.edit("a", 8)
    dialog.panel.ok_button.click()
    wait_until(lambda: not dialog.isVisible())
    again = SettingsDialog(session, registry)
    again.show()
    row = again.panel.view.widgets["a"]
    assert row.editor.value() == 8 and "Ausstehend" in row.chip_text()


def test_search_jumps_to_setting(make_view):
    raw = document()
    raw["root"] = {"type": "tabs", "children": [{"id": "p1", "type": "page"}, {"id": "p2", "type": "page", "children": [setting("a", label="Empfindlichkeit")]}]}
    _, panel = make_view(raw, mem(), cls=SettingsPanel)
    panel.search.setText("empfind")
    QTest.keyClick(panel.search, Qt.Key.Key_Return)
    assert panel.view.root_widget.tabs.currentIndex() == 1


def test_banner_shows_rejected_override(make_session, registry):
    bad = {"format": "dynamic-settings-override", "version": 1, "operations": [{"op": "hide", "target": "weg"}]}
    loaded = load_definitions(document(setting("a")), bad, registry=registry, use_env=False)
    session = make_session(document(setting("a")), mem())
    panel = SettingsPanel(session, registry, diagnostics=loaded.diagnostics)
    assert not panel.banner.isHidden() and "weg" in panel.banner.text()
    assert SettingsPanel(session, registry).banner.isHidden()


def test_broken_definition_creates_no_dialog(registry):
    with pytest.raises(DefinitionError):
        load_definitions(DEFS / "broken_base.json", registry=registry)


# ------------------------------------------------------------------ Größe, Farbe
LONG = "Eine außergewöhnlich lange Beschriftung, die in keinem Fenster einzeilig Platz findet und umbrechen muss"


def test_narrow_window_and_long_labels(make_view):
    raw = document(setting("a", label=LONG, description=LONG), setting("b", "choice", choices=[LONG, "kurz"]))
    _, view = make_view(raw, mem(a=param("int", 1), b=param("choice", "kurz")))
    row = view.widgets["a"]
    view.resize(900, 500)
    pump(0.05)
    assert not row.is_stacked()
    view.resize(400, 500)
    pump(0.05)
    assert row.is_stacked()
    assert row.width() <= view.width()
    assert row._label.height() >= row._label.heightForWidth(row._label.width()) - 2
    area = view.root_widget.scroll_area
    assert area.horizontalScrollBar().maximum() == 0


@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_light_and_dark_colors_have_contrast(make_view, scheme):
    from PySide6.QtGui import QColor, QPalette

    from dynamic_settings_widget.widgets import theme

    session, view = make_view(document(setting("a")), mem())
    palette = QPalette(QColor("#f0f0f0") if scheme == Qt.ColorScheme.Light else QColor("#202020"))
    view.setPalette(palette)
    session.edit("a", 8)
    pump(0.02)
    assert theme.is_dark(view.palette()) is (scheme == Qt.ColorScheme.Dark)
    assert theme.css(view.palette(), "modified") in view.widgets["a"]._chip.styleSheet()

    def luminance(color):
        channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (color.redF(), color.greenF(), color.blueF())]
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    background = luminance(palette.color(QPalette.ColorRole.Window))
    for role in ("muted", "modified", "busy", "pending", "success", "warning", "error", "locked"):
        tone = luminance(theme.color(palette, role))
        ratio = (max(tone, background) + 0.05) / (min(tone, background) + 0.05)
        assert ratio >= 4.5, (role, ratio)


def test_views_can_be_destroyed_while_operations_run(make_view):
    adapter = mem()
    session, view = make_view(document(setting("a")), adapter)
    gate = adapter.hold("write")
    session.edit("a", 8)
    report = session.submit()
    view.close()
    view.deleteLater()
    QApplication.processEvents()
    gate.set()
    wait_until(lambda: report.finished)
    adapter.set_value("a", 1)
    pump(0.1)
    assert session.state("a").effective == 1
