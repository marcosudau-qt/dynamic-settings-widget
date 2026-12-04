"""Öffentlicher Katalogvertrag, Auswahlverfügbarkeit und Voice-STT-Offlinedemo."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTabWidget

from dynamic_settings_widget import (
    UNSET, AdapterDescription, DefinitionError, KeyMeta, Option, SecretValue, SettingsSession, Status,
    WriteRequest, WriteStatus, catalog_from_description, load_catalog_layout,
)
from dynamic_settings_widget.core.datatypes import Constraints, intersect
from dynamic_settings_widget.standalone.dropdown_editor import DropdownEditor
from dynamic_settings_widget.standalone.multi_choice_editor import MultiChoiceEditor
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.voice_v2 import ADMIN, DATA, WATCHDOG_GROUPS, open_profile, seconds_to_ms

from conftest import GatedAdapter, param, pump, wait_until

SCHEMAS = DATA.parents[2] / "data"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_installed_data_matches_its_schemas_and_parser(registry):
    schemas = {kind: read(SCHEMAS / f"settings_{kind}.schema.json") for kind in ("definition", "catalog", "layout", "override")}
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
    for catalog, layout in ((DATA / "catalog.json", DATA / "01_left_top.json"),
                            (SCHEMAS / "example_catalog.json", SCHEMAS / "example_layout.json")):
        Draft202012Validator(schemas["catalog"]).validate(read(catalog))
        Draft202012Validator(schemas["layout"]).validate(read(layout))
        loaded = load_catalog_layout(catalog, layout, registry=registry, use_env=False)
        Draft202012Validator(schemas["definition"]).validate(loaded.raw)
        assert loaded.base_source == str(layout) and not loaded.errors
    Draft202012Validator(schemas["override"]).validate({
        "format": "dynamic-settings-override", "version": 1, "operations": [{
            "op": "update", "target": "root", "set": {"presentation": {"by_widget": {"switch": None}}}
        }],
    })


def example():
    catalog = read(SCHEMAS / "example_catalog.json")
    layout = read(SCHEMAS / "example_layout.json")
    return catalog, layout


@pytest.mark.parametrize("problem", ("reference", "duplicate", "binding", "constraint", "incompatible", "version", "option"))
def test_catalog_layout_diagnostics(registry, problem):
    catalog, layout = example()
    children = layout["root"]["children"]
    if problem == "reference":
        children[0]["ref"] = "fehlt"
    elif problem == "duplicate":
        children.append({"id": "extra", "ref": children[0]["ref"]})
    elif problem == "binding":
        children[0]["bind"] = "injected"
    elif problem == "constraint":
        children[0]["min"] = 0
    elif problem == "incompatible":
        children[0]["widget"] = "switch"
    elif problem == "version":
        catalog["version"] = 2
    else:
        children[0]["options"] = {"schemes": ["http"]}
    with pytest.raises(DefinitionError):
        load_catalog_layout(catalog, layout, registry=registry)


def test_keymeta_adapter_authority_and_override_for_omitted_entry(registry):
    catalog = catalog_from_description("mem", AdapterDescription({
        "present": KeyMeta("int", writable=True, constraints={"min": 2}, default=3),
        "not shown": KeyMeta("string", permission="protected"),
    }))
    layout = {"format": "dynamic-settings-layout", "version": 1, "root": {
        "type": "page", "children": [{"id": "present_row", "ref": "present"}],
    }}
    override = {"format": "dynamic-settings-override", "version": 1, "operations": [
        {"op": "add", "parent": "root", "element": {"id": "injected", "type": "setting", "datatype": "string",
         "bind": {"adapter": "mem", "key": "not shown"}}},
    ]}
    loaded = load_catalog_layout(catalog, layout, override, registry=registry)
    assert loaded.override_error and not loaded.tree.find("injected")
    adapter = GatedAdapter("mem", {"present": param("int", 8, writable=False, constraints={"min": 5})})
    session = SettingsSession(loaded.tree, [adapter])
    try:
        assert session.value("present_row") is UNSET
        session.start()
        wait_until(lambda: session.value("present_row") == 8)
        assert not session.access("present_row").editable
        assert session.constraints(loaded.tree.find("present_row")).min == 5
    finally:
        session.close()
    override["operations"] = [{"op": "update", "target": "present_row", "set": {"min": 0}}]
    assert load_catalog_layout(catalog, layout, override, registry=registry).override_error


def test_dropdown_and_multi_deselect_only_and_metadata_refresh():
    options = [Option("a", "Aktiv"), Option("b", "Später", available=False, unavailable_reason="Simuliert")]
    multi = MultiChoiceEditor()
    dropdown = DropdownEditor()
    changed = []
    multi.value_edited.connect(changed.append)
    dropdown.value_edited.connect(changed.append)
    multi.set_value(["b", "legacy"])
    dropdown.set_value("b")
    multi.set_choices(options)
    dropdown.set_choices(options)
    assert changed == [] and multi.value() == ["b", "legacy"] and dropdown.value() == "b"
    assert "nicht verfügbar" in dropdown.combo_box.currentText()
    assert not dropdown.combo_box.model().item(1).isEnabled()
    assert "Simuliert" in multi.list_widget.item(1).toolTip()
    multi._all.click()
    assert multi.value() == ["a", "b", "legacy"]
    multi.show()
    multi.list_widget.setCurrentRow(1)
    QTest.keyClick(multi.list_widget, Qt.Key.Key_Space)
    assert multi.value() == ["a", "legacy"]
    QTest.keyClick(multi.list_widget, Qt.Key.Key_Space)
    assert multi.value() == ["a", "legacy"]
    multi._invert.click()
    assert multi.value() == []
    multi._all.click()
    assert multi.value() == ["a"]
    dropdown._on_activated(0)
    dropdown._on_activated(1)
    assert dropdown.value() == "a"
    strict, _ = intersect(Constraints(choices=tuple(options)), Constraints(choices=(Option("b", "Server"),)))
    assert not strict.choices[0].available


def test_voice_backend_raw_ms_and_final_candidate(registry):
    _, adapter = open_profile(registry)
    adapter.scenario.latency = 0
    warning, initial, refresh = WATCHDOG_GROUPS[0]
    rejected = adapter.write([WriteRequest(warning, 190.125, 1)])
    assert rejected[0].status is WriteStatus.REJECTED and adapter.parameters[warning].requested is UNSET
    result = adapter.write([WriteRequest(warning, 190.125, 1), WriteRequest(refresh, 191.001, 1)])
    assert [item.status for item in result] == [WriteStatus.PENDING, WriteStatus.PENDING]
    assert adapter.parameters[warning].requested == 190125
    assert type(adapter.parameters[refresh].requested) is int
    assert adapter.report(refresh).requested == 191.001
    adapter.activate()
    assert adapter.report(warning).effective == 190.125
    assert seconds_to_ms(.123) == 123
    with pytest.raises(ValueError):
        seconds_to_ms(1.1234)
    assert adapter.write([WriteRequest("session.wakeWord.selection", ["alexa"], None)])[0].status is WriteStatus.REJECTED
    engine, model = "server.transcription_engine", "server.model"
    assert adapter.report(model).effective is UNSET
    assert adapter.write([WriteRequest(engine, "kroko_onnx", None)])[0].status is WriteStatus.DENIED
    assert adapter.authenticate(ADMIN, {"key": SecretValue("dummy-local")}).granted
    assert adapter.write([WriteRequest(engine, "kroko_onnx", None)])[0].status is WriteStatus.REJECTED
    changes = [WriteRequest(engine, "kroko_onnx", None), WriteRequest(model, "kroko-de-community-64-l", None)]
    assert all(r.status is WriteStatus.PENDING for r in adapter.write(changes))


def test_voice_testlab_profile_navigation_and_scenarios():
    window = TestLabWindow(profile="voice-v2")
    window.memory_latency.setValue(0)
    window.resize(1220, 790)
    window.show()
    view, session, adapter = window.panel.view, window.session, window.memory
    assert window.server is None and window.http is None and set(session.adapters) == {"memory"}
    assert len(list(session.tree.settings())) == len(adapter.parameters) == 121
    assert sum(node.family == "action" for node in session.tree.walk()) == 12
    assert len(adapter.models) == 23 and len(adapter.wakewords) == 25
    assert sum(key.startswith("session.") for key in adapter.parameters) == 16
    assert sum(key.startswith("admin.") for key in adapter.parameters) == 16
    assert view.root_widget.tabs.count() == 9 and view.root_widget.tabs.tabPosition() == QTabWidget.TabPosition.West
    for node_id in ("admin_tabs", "session", "feedback"):
        assert view.widgets[node_id].tabs.tabPosition() == QTabWidget.TabPosition.North
    wait_until(lambda: session.state("profile.manual").known)
    assert view.widgets["profile.manual"].presentation.editor_mode == "always_visible"
    connection = view.widgets["connection.target"]
    assert connection.presentation.editor_mode == "expandable"
    assert view.navigate_to("connection.target") and connection.open_editor()
    connection.editor.set_value({"address": "fail.local", "endpoint": "/ws/v2"})
    connection.editor.value_edited.emit(connection.editor.value())
    connection.editor._test.click()
    wait_until(lambda: "antwortet nicht" in connection.editor.result_text())
    connection.editor._apply.click()
    wait_until(lambda: session.state("connection.target").status is Status.REJECTED)
    assert session.state("connection.target").effective["endpoint"] == "/ws/v2"
    view.navigate_to("admin")
    assert not view.widgets["admin_tabs"].isVisible() and session.value("server.model") is UNSET
    assert session.values()["memory:server.model"] == {"status": "locked"}
    auth = view.widgets["protected"].auth_panel.widget
    QTest.keyClicks(auth.input("key").line_edit(), "dummy-local")
    auth._unlock.click()
    wait_until(lambda: session.access("server.model").editable)
    assert view.navigate_to("server.model")
    pump(.05)
    assert view.widgets["admin_tabs"].height() > 150
    assert not view.widgets["action.models_refresh"].widget.result_text()
    session.edit("server.transcription_engine", "kroko_onnx")
    model = view.widgets["server.model"]
    wait_until(lambda: any(o["value"] == "kroko-de-community-64-l" for o in model.editor.choices()))
    assert not any(o["value"] == "faster-whisper-tiny" for o in model.editor.choices())
    assert model.editor.value() == "faster-whisper-small"  # Der bisherige Wert bleibt erhalten.
    session.edit("server.use_main_model_for_realtime", True)
    assert not session.access("server.realtime_model").editable
    assert session.access("server.transcription_engine").editable
    assert not session.access("admin.kroko.forceCommunity").editable
    session.lock(session.tree.find("protected").auth.scope)
    assert not view.widgets["admin_tabs"].isVisible()
    assert session.values()["memory:server.model"] == {"status": "locked"}
    window.close()
