"""Darstellungsmodi, Vererbung und Lebenszyklus der gemeinsamen Einstellungszeile."""

from pathlib import Path
import runpy

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from dynamic_settings_widget import (
    SECRET_SET, ContextChanged, DefinitionError, ScopeRef, SettingsPanel, SettingsView, Status, load_definitions,
)
from dynamic_settings_widget.core.presentation import MODES, resolve_presentation

from conftest import GatedAdapter, document, param, pump, setting, wait_until


VALUES = {
    "text": ("string", "Zeile", {}), "editable_label": ("string", "Name", {}),
    "password": ("secret", "lokal", {}), "int_spin": ("int", 3, {}),
    "float_spin": ("float", 2.5, {}), "slider_spin": ("float", .6, {"min": 0, "max": 1}),
    "hotkey": ("hotkey", "Ctrl+K", {}), "checkbox": ("bool", True, {}), "switch": ("bool", False, {}),
    "dropdown": ("choice", "a", {"choices": ["a", "b"]}),
    "choice_buttons": ("choice", "a", {"choices": ["a", "b"]}),
    "multi_choice": ("multi_choice", ["b"], {"choices": ["a", "b"]}),
    "color": ("color", "#44AABB", {}), "font": ("font", "Arial", {}),
    "path": ("path", "", {}), "sound_selection": ("string", "bundled:unbekannt.wav", {}),
    "server_connection": ("connection", {"address": "localhost", "endpoint": "/ws/v2"}, {"apply": "manual"}),
    "dial": ("int", 7, {"min": 0, "max": 8}), "text_line": ("string", "Qt", {}),
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("widget", VALUES)
def test_all_editors_use_one_instance(make_session, registry, widget, mode):
    if widget in ("dial", "text_line"):
        runpy.run_path(str(Path(__file__).parents[1] / "examples" / "eigener_typ.py"))["register_editors"](registry)
    datatype, initial, fields = VALUES[widget]
    raw = document(setting("x", datatype, widget=widget, description="Hinweis", **fields),
                   presentation={"editor_mode": mode, "status_display": "symbol", "show_description": "on_edit"})
    adapter = GatedAdapter("mem", {"x": param(datatype, initial)})
    session = make_session(raw, adapter)
    view = SettingsView(session, registry)
    view.resize(850, 380)
    view.show()
    row = view.widgets["x"]
    editor = row.editor
    changed = []
    editor.value_edited.connect(changed.append)
    pump(.01)
    assert (not editor.isHidden()) == (mode == "always_visible")
    assert row._value.isHidden() == (mode == "always_visible")
    if datatype == "secret":
        assert editor.value() is SECRET_SET and initial not in row._value.toolTip()
    else:
        assert editor.value() == initial
    if mode != "always_visible":
        closed_height = row.sizeHint().height()
        assert row.open_editor() and row.is_editing and not editor.isHidden()
        assert row._value.isHidden() == (mode == "inline")
        assert row._description.isVisible()
        assert row.sizeHint().height() >= closed_height
        row._toggle_edit()
        assert not row.is_editing and editor.isHidden()
        assert row.sizeHint().height() == closed_height
    for other in ("always_visible", "expandable", "inline", None):
        view.set_presentation_mode(other)
        assert row.editor is editor
    view.resize(420, 270)
    pump(.01)
    assert row.editor is editor and row.width() > 0
    assert not changed and adapter.count("write") == 0
    row.apply_access(type(session.access("x"))(read_only=True))
    assert editor.is_read_only()


def test_precedence_uses_actual_default_and_maps_per_level(registry):
    raw = document(
        setting("outside", "bool"),
        {"id": "outer", "type": "group", "presentation": {
            "editor_mode": "expandable", "show_status": False, "by_datatype": {"string": "always_visible"}
        }, "children": [
            setting("inside", "bool", widget="switch"),
            setting("typed", "string"),
            {"id": "inner", "type": "collapsible", "presentation": {
                "by_datatype": {"bool": "expandable"}, "by_widget": {"checkbox": "inline"}
            }, "children": [setting("default_widget", "bool"),
                            setting("local", "bool", presentation={"editor_mode": "always_visible", "show_status": True})]}
        ]},
        presentation={"editor_mode": "inline", "by_datatype": {"bool": "always_visible"},
                      "by_widget": {"checkbox": "expandable", "switch": "always_visible"}, "show_description": "never"},
    )
    tree = load_definitions(raw, registry=registry, use_env=False).tree
    expected = {"outside": "expandable", "inside": "expandable", "typed": "always_visible",
                "default_widget": "inline", "local": "always_visible"}
    for name, mode in expected.items():
        presentation = resolve_presentation(tree, tree.by_id[name])
        assert presentation.editor_mode == mode and presentation.show_description == "never"
        assert presentation.show_status == (name in ("outside", "local"))


def override(*ops):
    return {"format": "dynamic-settings-override", "version": 1, "operations": ops and list(ops)}


def test_presentation_override_merge_move_add_and_atomic_validation(registry):
    raw = document(setting("one", "bool"), {"id": "g", "type": "group", "children": []})
    raw["root"]["presentation"] = {"by_widget": {"switch": "always_visible", "checkbox": "inline"},
                                   "status_display": "symbol"}
    patch = {"op": "update", "target": "root", "set": {"presentation": {"by_widget": {"checkbox": "expandable"}}}}
    move = {"op": "move", "target": "one", "parent": "g"}
    add = {"op": "add", "parent": "g", "element": setting("two", "bool", widget="switch")}
    merged = load_definitions(raw, override(patch, move, add, {"op": "hide", "target": "one"},
                                           {"op": "show", "target": "one"}), registry=registry)
    assert merged.override_applied and merged.tree.find("/g/one").visible is True
    assert resolve_presentation(merged.tree, merged.tree.find("one")).editor_mode == "expandable"
    assert resolve_presentation(merged.tree, merged.tree.find("two")).editor_mode == "always_visible"
    assert merged.tree.root.presentation["status_display"] == "symbol"
    bad = {"op": "update", "target": "g", "set": {"presentation": {"show_edit_button": False,
           "edit_on_value_click": False}}}
    failed = load_definitions(raw, [override(patch), override(move, bad)], registry=registry)
    assert failed.override_error and failed.tree.find("/one") and failed.raw == raw


@pytest.mark.parametrize("bad", [
    {"by_widget": {"slider": "inline"}}, {"by_datatype": {"number": "inline"}},
    {"editor_mode": []}, {"exclusive_editing": 1}, {"by_widget": True},
    {"show_status": "false"}, {"exclusive_scope": "window"}, {"show_description": "sometimes"},
])
def test_invalid_presentation_diagnostics(bad, registry):
    with pytest.raises(DefinitionError, match="presentation"):
        load_definitions(document(setting("a"), presentation=bad), registry=registry)


def test_custom_factory_diagnostic(registry, make_session):
    registry.register_widget("broken", lambda _: QWidget(), datatypes={"string"})
    session = make_session(document(setting("x", "string", widget="broken")),
                           GatedAdapter("mem", {"x": param("string", "text")}))
    with pytest.raises(TypeError, match="broken.*QWidget-Vertrag.*set_value"):
        SettingsView(session, registry)


def test_scope_pairs_and_independent_views(registry, make_session):
    raw = document(presentation={"editor_mode": "inline", "exclusive_scope": "group"})
    raw["root"] = {"type": "tabs", "children": [
        {"id": "p", "type": "page", "children": [
            {"id": "left", "type": "group", "children": [
                setting("a"), setting("b", presentation={"exclusive_editing": False})]},
            {"id": "right", "type": "group", "children": [setting("c")]},
            setting("page_fallback", presentation={"exclusive_editing": True}),
        ]},
        {"id": "other", "type": "page", "children": [
            setting("d", presentation={"exclusive_scope": "dialog"}),
            setting("e", presentation={"editor_mode": "always_visible"}),
        ]},
    ]}
    adapter = GatedAdapter("mem", {key: param("int", 1) for key in ("a", "b", "c", "d", "e", "page_fallback")})
    session = make_session(raw, adapter)
    first, second = [SettingsView(session, registry) for _ in range(2)]
    a, b, c, d, e, fallback = (first.widgets[k] for k in ("a", "b", "c", "d", "e", "page_fallback"))
    a.open_editor()
    c.open_editor()
    assert a.is_editing and c.is_editing
    b.open_editor()
    assert not a.is_editing and b.is_editing and c.is_editing
    fallback.open_editor()
    assert not b.is_editing and not c.is_editing and fallback.is_editing
    second.widgets["a"].open_editor()
    d.open_editor()
    assert d.is_editing and not fallback.is_editing and second.widgets["a"].is_editing
    assert not e.editor.isHidden() and not e.is_editing
    assert adapter.count("write") == 0


def test_local_commit_escape_invalid_and_context_loss(registry, make_session):
    raw = document(setting("a", "string", min_length=3), setting("b"), setting("c", "int"),
                   presentation={"editor_mode": "inline", "show_status": False, "status_display": "symbol"})
    adapter = GatedAdapter("mem", {"a": param("string", "initial"), "b": param("int", 42), "c": param("int", 5)})
    session = make_session(raw, adapter)
    panel = SettingsPanel(session, registry)
    panel.resize(1000, 500)
    panel.show()
    panel.activateWindow()
    pump(.03)
    a, b, c = (panel.view.widgets[key] for key in ("a", "b", "c"))
    session.edit("a", "früher")
    session.edit("b", 24)
    a.focus_editor()
    QTest.keyClick(a._value, Qt.Key.Key_F2)
    assert a.is_editing
    a.editor.line_edit.selectAll()
    QTest.keyClicks(a.editor.line_edit, "x")
    assert session.state("a").status is Status.INVALID and not a._chip.isHidden() and "Ungültig" in a._chip.toolTip()
    a._toggle.click()
    assert a.is_editing and not b.open_editor()
    QTest.keyClick(a.editor.line_edit, Qt.Key.Key_Escape)
    assert not a.is_editing and session.value("a") == "früher" and session.value("b") == 24
    assert c.open_editor()
    line = c.editor.spin_box.lineEdit()
    line.selectAll()
    QTest.keyClick(line, Qt.Key.Key_Backspace)
    assert c.editor.input_error()
    c._toggle.click()
    assert c.is_editing and panel.apply().invalid == ["c"]
    panel.view.set_presentation_mode("expandable")
    assert c.is_editing and c.editor.input_error()
    c.cancel_edit()
    assert not c.is_editing and not c.editor.input_error() and session.value("c") == 5
    assert a.open_editor()
    adapter.emit(ContextChanged("Kontextwechsel"))
    wait_until(lambda: not a.is_editing)
    assert adapter.count("write") == 0 and session.value("a") == "früher"


def test_detail_popup_hides_protected_values_on_revocation(registry, make_session):
    protected = {"id": "admin", "type": "protected_group", "auth": {"scope": "admin", "mode": "external",
                 "locked_display": "hidden"}, "children": [setting("key", "secret"), setting("a", "string")]}
    adapter = GatedAdapter("mem", {"key": param("secret", "passphrase", permission="admin"),
                                   "a": param("string", "nur für Admin", permission="admin")})
    adapter.set_permission("admin", True)
    session = make_session(document(protected, presentation={"editor_mode": "inline"}), adapter)
    view = SettingsView(session, registry)
    view.show()
    row = view.widgets["a"]
    assert row.open_editor()
    popup = row.show_details()
    assert popup.texts["Wirksam"] == "nur für Admin" and popup.texts["Revision"] == "1"
    session.lock(ScopeRef("mem", "admin"))
    pump(.01)
    assert not row.is_editing and row.isHidden() and row._popup is None
    assert "nur für Admin" not in str(session.values())
    assert "passphrase" not in str(view.widgets["key"].show_details().texts)
