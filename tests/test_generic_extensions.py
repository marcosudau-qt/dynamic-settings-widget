"""Regressionsnachweise für die additiven generischen Verträge."""

from threading import Event

import jsonschema
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from dynamic_settings_widget import (
    UNSET, ActionResult, ApplyInfo, ChangeDetails, Constraints, ContextChanged, DefinitionError, KeyMeta,
    MetadataChanged, OperationMeta, SettingsPanel, Status, ValueReport, ValueSource, ValueState,
    ValuesChanged, WriteResult, WriteStatus, catalog_from_description, load_catalog_layout, load_definitions,
)
from dynamic_settings_widget.core.datatypes import check_constraints, validate_value, values_equal
from dynamic_settings_widget.core.parser import load_json
from dynamic_settings_widget.testlab.app import TestLabWindow
from dynamic_settings_widget.testlab.structured import DATA, PROFILE
from conftest import GatedAdapter, document, param, pump, setting, wait_until

SCHEMAS = DATA.parent.parent / "data"


@pytest.mark.parametrize(("kind", "raw", "value", "ok"), [
    ("string_list", {}, ["z", "a", "z"], True),
    ("string_list", {"unique_items": True}, ["z", "a", "z"], False),
    ("string_list", {"items": {"min_length": 2}}, ["x"], False),
    ("int_list", {"items": {"max": 2**63 - 1}}, [2**63 - 1, -(2**53 + 1)], True),
    ("int_list", {}, [True, 1], False),
    ("int_list", {}, [1.0], False),
    ("float_list", {}, [0.125, 3], True),
    ("float_list", {}, [float("nan")], False),
    ("float_list", {}, ["0.125"], False),
    ("string_map", {"optional": True}, None, True),
    ("string_map", {}, {}, True),
    ("string_map", {}, UNSET, False),
    ("string_map", {"keys": {"min_length": 1}}, {"": "Text"}, False),
    ("string_map", {}, {"key": None}, False),
    ("string_map", {}, {1: "Text"}, False),
    ("object", {"additional_properties": False, "properties": {"n": {"datatype": "int"}}}, {"n": True}, False),
    ("object", {"additional_properties": False}, {"n": 1}, False),
    ("object", {"required": ["n"]}, {}, False),
    ("object", {"properties": {"n": {"datatype": "int", "optional": True}}}, {"n": None}, True),
    ("object", {}, {"n": [2**63 - 1, {}, [], None]}, True),
    ("object_list", {}, [None], False),
    ("object_list", {"items": {"required": ["n"]}}, [{}], False),
    ("object_list", {}, [], True),
])
def test_native_structured_values(kind, raw, value, ok):
    constraints, errors = check_constraints(kind, raw)
    assert not errors
    assert (validate_value(kind, constraints, value) is None) is ok


def test_structured_equality_keeps_order_and_types():
    assert not values_equal("int_list", [1, 2], [2, 1])
    assert not values_equal("float_list", [1], [1.0])
    assert not values_equal("object", {"a": 1}, {"a": 1.0})
    assert values_equal("string_map", {"a": "x", "b": "y"}, {"b": "y", "a": "x"})
    assert values_equal("multi_choice", ["x", "y"], ["y", "x"])
    assert not values_equal("string_map", None, {})
    assert not values_equal("string_map", None, UNSET)


def test_schema_parser_catalog_layout_and_override(registry):
    catalog = load_json(DATA / "structured_catalog.json")
    layout = load_json(DATA / "structured_layout.json")
    def validator(kind):
        return jsonschema.Draft202012Validator(load_json(SCHEMAS / f"settings_{kind}.schema.json"))

    validator("catalog").validate(catalog)
    validator("layout").validate(layout)
    loaded = load_catalog_layout(catalog, layout, registry=registry, use_env=False)
    validator("definition").validate(loaded.raw)
    ref = loaded.tree.by_id["demo_aliases_reset"].action
    assert ref.setting == "demo_aliases" and ref.operation == "reset"
    layout["root"]["children"][1]["children"][0]["action"] = {"operation": "undo", "setting": "aliases"}
    with pytest.raises(DefinitionError):
        load_catalog_layout(catalog, layout, registry=registry, use_env=False)

    raw = document(setting("entries", "int_list", items={"min": 0}))
    override = {"format": "dynamic-settings-override", "version": 1,
                "operations": [{"op": "update", "target": "entries", "patch": {"items": None}}]}
    loaded = load_definitions(raw, override, registry=registry, use_env=False)
    assert loaded.override_error and loaded.tree.by_id["entries"].constraints.items == {"min": 0}

    unknown = document(setting("bad", "object_list", items={"properties": {"x": {"datatype": "int", "mystery": 1}}}))
    with pytest.raises(DefinitionError, match="mystery"):
        load_definitions(unknown, registry=registry, use_env=False)
    assert not validator("definition").is_valid(unknown)


@pytest.mark.parametrize("token", ["1e9999", "1e-9999", "0.100000000000000000001"])
def test_json_preserves_numeric_input_or_rejects_it(tmp_path, token):
    path = tmp_path / "decimal.json"
    path.write_text(f"[{token}]", encoding="utf-8")
    with pytest.raises(DefinitionError, match="darstellbaren Präzision"):
        load_json(path)


def test_metadata_intersection_and_no_spurious_write(make_session):
    adapter = GatedAdapter("mem", {
        "entries": param("int_list", [2], constraints={"items": {"max": 3}}),
    })
    session = make_session(document(setting("entries", "int_list", items={"min": 1})), adapter)
    assert session.edit("entries", [4])
    assert session.submit().invalid == ["entries"] and adapter.count("write") == 0
    assert session.edit("entries", [0])
    assert session.submit().invalid == ["entries"] and adapter.count("write") == 0
    adapter.parameters["entries"].meta = KeyMeta("int_list", writable=True, constraints={"items": {"max": 5}})
    adapter.emit(MetadataChanged())
    wait_until(lambda: session.validate(session.element("entries"), [5, 1, 5]) is None)
    assert adapter.count("write") == 0
    assert session.edit("entries", [5, 1, 5])
    result = session.submit()
    wait_until(lambda: result.finished)
    assert result.ok and adapter.parameters["entries"].value == [5, 1, 5]
    session.value("entries").clear()
    assert session.state("entries").effective == [5, 1, 5]

    adapter.parameters["entries"].meta = KeyMeta("int_list", writable=True, constraints={"unhandled": 1})
    adapter.emit(MetadataChanged())
    wait_until(lambda: session.access("entries").read_only)
    assert not session.edit("entries", [2]) and adapter.count("write") == 1
    with pytest.raises(DefinitionError, match="unhandled"):
        catalog_from_description("mem", adapter.describe())


def test_large_integers_have_separate_editor_representability(make_session, registry):
    raw = document(
        setting("exact", widget="exact_int", min=-(2**63), max=2**63 - 1),
        setting("legacy", min=0, max=2**63 - 1),
        setting("outside", widget="slider_spin", min=-(2**53), max=2**53),
        setting("precise", "float", precision=3),
    )
    adapter = GatedAdapter("mem", {
        "exact": param("int", 2**53 + 1), "legacy": param("int", 5),
        "outside": param("int", -(2**53 + 1)), "precise": param("float", 1.23456),
    })
    session = make_session(raw, adapter)
    panel = SettingsPanel(session, registry)
    exact = panel.view.widgets["exact"].editor
    assert exact.value() == 2**53 + 1
    assert session.state("outside").effective == -(2**53 + 1)
    for name in ("outside", "legacy", "precise"):
        assert session.access(name).read_only
    assert "±2^53" in " ".join(session.access("outside").reasons)
    assert "Nachkommastellen" in " ".join(session.access("precise").reasons)
    assert not session.edit("legacy", 3)
    assert session.edit("exact", 2**63 - 1)
    report = panel.apply()
    wait_until(lambda: report.finished)
    assert report.ok and adapter.parameters["exact"].value == 2**63 - 1 and adapter.count("write") == 1


def action(id_, op, *, params=None, params_from=None):
    ref = {"operation": op, "setting": "item"}
    if params is not None:
        ref["params"] = params
    if params_from is not None:
        ref["params_from"] = params_from
    return {"id": id_, "type": "action", "label": id_, "action": ref}


@pytest.mark.parametrize("bad_ref", [
    {"operation": "set", "setting": "item"},
    {"operation": "reset", "setting": "missing"},
    {"operation": "reset", "setting": "item", "params": {"base_revision": 5}},
    {"operation": "reset", "setting": "item", "name": "other"},
])
def test_invalid_bound_references_rejected(registry, bad_ref):
    raw = document(setting("item"), {"type": "action", "id": "run", "action": bad_ref})
    with pytest.raises(DefinitionError):
        load_definitions(raw, registry=registry, use_env=False)


def test_bound_action_requires_advertisement_revision_permission_and_valid_input(make_session):
    adapter = GatedAdapter("mem", {
        "item": param("int", 3, operations={
            "reset": OperationMeta("change", permission="operator"),
            "update": OperationMeta("change", required_params=("value",)),
            "remove": OperationMeta("change", available=False, reason="Offline"),
        }),
        "input": param("int", 5, constraints={"min": 0}),
    }, actions={"change": lambda params: ActionResult(True)})
    s = make_session(document(setting("item"), setting("input", min=0),
                              action("reset", "reset"), action("update", "update", params_from={"value": "input"}),
                              action("remove", "remove"), action("batch", "batch")), adapter)
    assert set(s.operations("item")) == {"reset", "update", "remove"}
    assert not s.trigger("reset") and not s.trigger("remove") and not s.trigger("batch")
    assert s.edit("input", -1)
    assert not s.trigger("update")
    s.discard("input")
    adapter.set_permission("operator", True)
    wait_until(lambda: s.access("reset").editable)
    assert s.trigger("reset")
    wait_until(lambda: not s.busy)
    assert adapter.calls[-1] == ("invoke", ("change", {"operation": "reset", "key": "item", "base_revision": 1}))
    assert s.trigger("update")
    wait_until(lambda: not s.busy)
    assert adapter.calls[-1] == ("invoke", ("change", {"operation": "update", "key": "item", "base_revision": 1, "value": 5}))
    adapter.set_permission("operator", False)
    wait_until(lambda: not s.access("reset").editable)
    assert not s.trigger("reset") and adapter.count("invoke") == 2 and adapter.count("write") == 0


@pytest.mark.parametrize(("event", "message"), [("permission", "entzogen"), ("context", "gewechselt")])
def test_late_action_reports_do_not_cross_context_or_grant(make_session, event, message):
    adapter = GatedAdapter("mem", {
        "item": param("int", 3, operations={"reset": OperationMeta("change", permission="operator")}),
        "side": param("string", "alt"),
    }, actions={"change": lambda _: ActionResult(
        True, "späte Antwort", details=ChangeDetails(reports=(
            ValueReport("item", effective=99, revision=2, sequence=99),
            ValueReport("side", effective="spät", revision=2, sequence=99),
        )))})
    adapter.set_permission("operator", True)
    s = make_session(document(setting("item"), setting("side", "string"), action("reset", "reset")), adapter)
    gate = adapter.hold("invoke")
    try:
        assert s.trigger("reset")
        wait_until(lambda: adapter.count("invoke") == 1)
        assert not s.trigger("reset")
        if event == "permission":
            adapter.set_permission("operator", False, message)
        else:
            adapter.set_permission("operator", False)
            adapter.emit(ContextChanged(message))
        wait_until(lambda: not s.permission_granted("mem", "operator"))
    finally:
        gate.set()
    wait_until(lambda: not s.busy)
    pump()
    assert s.value("item") == 3 and s.value("side") == "alt"
    assert s.action_state("reset").result.status is WriteStatus.UNKNOWN
    assert adapter.count("invoke") == 1 and adapter.count("write") == 0


def test_authoritative_unknown_none_and_stale_sequence():
    state = ValueState("string_map")
    inherited = ValueSource("inherited", "Gruppe")
    assert state.report(ValueReport("k", effective={}, default={"a": "default"}, revision=4, sequence=6,
                                    effective_source=inherited, authoritative=True))
    assert state.report(ValueReport("k", requested=None, revision=5, sequence=7, authoritative=True,
                                    requested_source=ValueSource("configured"), apply_info=ApplyInfo("deferred")))
    assert state.effective is UNSET and state.server_default is UNSET and state.requested is None
    assert state.status is Status.PENDING and state.effective_source is None
    assert not state.report(ValueReport("k", effective={}, revision=4, sequence=6, effective_source=inherited))
    state.reset_context()
    assert state.requested_source is None and state.apply_info is None
    assert state.requested is UNSET and state.sequence is None


def test_detailed_write_without_report_does_not_confirm_a_value(make_session):
    adapter = GatedAdapter("mem", {"item": param("int", 3)})
    adapter.hooks["write"] = lambda *_: [WriteResult("item", WriteStatus.APPLIED, details=ChangeDetails(
        field_errors={"item": "Bestätigung fehlt"}, affected_keys=("item",)
    ))]
    s = make_session(document(setting("item")), adapter)
    assert s.edit("item", 7)
    result = s.submit()
    wait_until(lambda: result.finished and not s.busy)
    assert result.results["item"].status is WriteStatus.UNKNOWN
    assert s.state("item").effective == 3 and s.state("item").draft == 7
    assert s.state("item").field_errors == {"item": "Bestätigung fehlt"}
    assert adapter.count("write") == 1


@pytest.mark.parametrize(("status", "offered", "details"), [
    pytest.param(WriteStatus.APPLIED, ValueReport("item", authoritative=True, revision=2), ChangeDetails(),
                 id="r1-review-a-empty-authoritative"),
    pytest.param(WriteStatus.APPLIED, None, ChangeDetails(apply_info=ApplyInfo("deferred")),
                 id="r1-review-b-deferred-without-request"),
    pytest.param(WriteStatus.APPLIED, ValueReport("item", authoritative=True, available=False, revision=2),
                 ChangeDetails(), id="r1-review-c-unavailable"),
    pytest.param(WriteStatus.APPLIED, ValueReport("item", requested=7, authoritative=True), None,
                 id="applied-needs-effective"),
    pytest.param(WriteStatus.PENDING, None, ChangeDetails(), id="pending-needs-report"),
    pytest.param(WriteStatus.PENDING, ValueReport("item", effective=3, authoritative=True), None,
                 id="pending-needs-request"),
    pytest.param(WriteStatus.PENDING, ValueReport("item", requested=7, available=False), ChangeDetails(),
                 id="pending-needs-available-report"),
    pytest.param(WriteStatus.APPLIED, ValueReport("item", effective=3, apply_info=ApplyInfo("pending")), None,
                 id="marked-pending-needs-request"),
    pytest.param(WriteStatus.APPLIED, ValueReport("other", effective=7, authoritative=True), None,
                 id="wrong-key-does-not-become-legacy"),
    pytest.param(WriteStatus.APPLIED, ValueReport("item", effective=True, authoritative=True), None,
                 id="effective-must-match-type"),
    pytest.param(WriteStatus.APPLIED, ValueReport("item", effective=7, apply_info=ApplyInfo("unknown")), None,
                 id="explicitly-unknown-application"),
])
def test_extended_write_needs_usable_confirmation(make_session, status, offered, details):
    adapter = GatedAdapter("mem", {"item": param("int", 3)})
    adapter.hooks["write"] = lambda *_: [WriteResult("item", status, report=offered, details=details)]
    session = make_session(document(setting("item")), adapter)
    assert session.edit("item", 7)
    result = session.submit()
    wait_until(lambda: result.finished)
    assert result.results["item"].status is WriteStatus.UNKNOWN and not result.ok
    wait_until(lambda: adapter.count("read") == 2)
    pump()
    state = session.state("item")
    assert state.status is Status.UNKNOWN and state.draft == 7
    assert state.effective == 3 and state.requested is UNSET
    assert adapter.count("write") == 1


@pytest.mark.parametrize(
    ("datatype", "initial", "submitted", "status", "offered", "details", "expected_status", "effective", "requested"),
    [
        pytest.param("int", 3, 7, WriteStatus.APPLIED, ValueReport("item", effective=6, authoritative=True), None,
                     WriteStatus.APPLIED, 6, UNSET, id="normalized-effective"),
        pytest.param("int", 3, 7, WriteStatus.APPLIED, ValueReport("item", effective=3), ChangeDetails(),
                     WriteStatus.APPLIED, 3, UNSET, id="confirmed-no-op"),
        pytest.param("string_map", {"a": "x"}, None, WriteStatus.APPLIED,
                     ValueReport("item", effective=None, authoritative=True), ChangeDetails(),
                     WriteStatus.APPLIED, None, UNSET, id="effective-null"),
        pytest.param("int_list", [3], [], WriteStatus.APPLIED,
                     ValueReport("item", effective=[], authoritative=True), None,
                     WriteStatus.APPLIED, [], UNSET, id="effective-empty"),
        pytest.param("string_map", {"a": "x"}, {}, WriteStatus.APPLIED, ValueReport("item", requested={}),
                     ChangeDetails(apply_info=ApplyInfo("deferred")), WriteStatus.PENDING, {"a": "x"}, {},
                     id="deferred-in-details-with-empty-request"),
        pytest.param("string_map", {"a": "x"}, None, WriteStatus.APPLIED,
                     ValueReport("item", effective={"a": "x"}, requested=None, apply_info=ApplyInfo("deferred")),
                     None, WriteStatus.PENDING, {"a": "x"}, None, id="deferred-in-report-with-null-request"),
        pytest.param("int", 3, 7, WriteStatus.PENDING, ValueReport("item", effective=3, requested=3),
                     ChangeDetails(), WriteStatus.PENDING, 3, 3, id="normalized-pending-no-op"),
        pytest.param("int", 3, 7, WriteStatus.APPLIED, None, None,
                     WriteStatus.APPLIED, 7, UNSET, id="legacy-reportless-applied"),
        pytest.param("int", 3, 7, WriteStatus.PENDING, None, None,
                     WriteStatus.PENDING, 3, 7, id="legacy-reportless-pending"),
    ],
)
def test_write_accepts_confirmed_values(
    make_session, datatype, initial, submitted, status, offered, details, expected_status, effective, requested,
):
    adapter = GatedAdapter("mem", {"item": param(datatype, initial, constraints={"optional": True})})
    adapter.hooks["write"] = lambda *_: [WriteResult("item", status, report=offered, details=details)]
    session = make_session(document(setting("item", datatype, optional=True)), adapter)
    assert session.edit("item", submitted)
    result = session.submit()
    wait_until(lambda: result.finished)
    state = session.state("item")
    assert result.ok and result.results["item"].status is expected_status
    assert state.effective == effective and state.requested == requested and state.draft is UNSET
    assert state.status is (Status.PENDING if expected_status is WriteStatus.PENDING else Status.CLEAN)
    assert adapter.count("read") == adapter.count("write") == 1


@pytest.mark.parametrize("confirmed", [False, True])
def test_extended_write_keeps_followup_rules(make_session, confirmed):
    adapter = GatedAdapter("mem", {"item": param("int", 3)})
    gate = Event()

    def write(changes, _):
        change, = changes
        if change.value == 7:
            assert gate.wait(5)
            effective = change.value if confirmed else UNSET
        else:
            effective = change.value
        return [WriteResult("item", WriteStatus.APPLIED,
                            report=ValueReport("item", effective=effective, authoritative=True))]

    adapter.hooks["write"] = write
    session = make_session(document(setting("item")), adapter)
    try:
        assert session.edit("item", 7)
        first = session.submit()
        wait_until(lambda: adapter.count("write") == 1)
        assert session.edit("item", 9)
        second = session.submit()
    finally:
        gate.set()
    wait_until(lambda: first.finished and second.finished)
    state = session.state("item")
    if confirmed:
        assert first.ok and second.ok
        assert state.effective == 9 and state.draft is UNSET and adapter.count("write") == 2
    else:
        wait_until(lambda: adapter.count("read") == 2)
        pump()
        assert first.results["item"].status is second.results["item"].status is WriteStatus.UNKNOWN
        assert state.effective == 3 and state.draft == 9 and adapter.count("write") == 1


def test_extended_stale_confirmation_does_not_replace_newer_event(make_session):
    adapter = GatedAdapter("mem", {"item": param("int", 3)})
    gate = Event()

    def write(*_):
        assert gate.wait(5)
        return [WriteResult("item", WriteStatus.APPLIED,
                            report=ValueReport("item", effective=7, sequence=2, revision=2, authoritative=True))]

    adapter.hooks["write"] = write
    session = make_session(document(setting("item")), adapter)
    try:
        assert session.edit("item", 7)
        result = session.submit()
        wait_until(lambda: adapter.count("write") == 1)
        adapter.emit(ValuesChanged((ValueReport("item", effective=8, sequence=3, revision=3),)))
        wait_until(lambda: session.state("item").effective == 8)
    finally:
        gate.set()
    wait_until(lambda: result.finished)
    state = session.state("item")
    assert result.ok and state.effective == 8 and state.sequence == 3 and state.revision == 3
    assert adapter.count("read") == adapter.count("write") == 1


def test_related_reports_preserve_draft_and_redact_result(make_session):
    adapter = GatedAdapter("mem", {"item": param("int", 3), "related": param("object", {"n": 1}),
                                   "side": param("string", "vorher"), "credential": param("secret", "private-echo")})
    adapter.hooks["write"] = lambda *_: [WriteResult(
        "item", WriteStatus.APPLIED, report=ValueReport("item", effective=4, revision=2, authoritative=True),
        details=ChangeDetails(affected_keys=("item", "side", "related"), reports=(
            ValueReport("side", effective="adapter", revision=2, sequence=2),
            ValueReport("related", effective={"api_key": "private-echo", "n": 2}, revision=2, sequence=2),
        )))]

    raw = document(setting("item"), setting("related", "object"), setting("side", "string"),
                   setting("credential", "secret"))
    s = make_session(raw, adapter)
    s.redactor.register("private-echo")
    assert s.edit("side", "Entwurf")
    assert s.edit("item", 4)
    state = s.state("side")
    gate = adapter.hold("write")
    original_hook = adapter.hooks["write"]
    adapter.hooks["write"] = lambda req, call: (gate.wait(4), original_hook(req, call))[1]
    result = s.submit()
    try:
        wait_until(lambda: adapter.count("write") == 1)
        assert s.edit("side", "neuer Entwurf")
        adapter.emit(ValuesChanged((ValueReport("side", effective="neuer Adapterwert", revision=3, sequence=3),)))
        wait_until(lambda: state.effective == "neuer Adapterwert")
    finally:
        gate.set()
    wait_until(lambda: result.finished)
    assert state.effective == "neuer Adapterwert" and state.draft == "neuer Entwurf"
    assert s.state("related").effective["n"] == 2 and not s.state("related").has_draft
    assert "private-echo" not in repr(result.results["item"].details) + repr(s.values())


def _type(field, text):
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, text)


@pytest.mark.parametrize("mode", ["always_visible", "inline", "expandable"])
def test_generated_map_draft_blocks_submit_and_discard_is_local(mode, make_session, registry):
    raw = document(setting("aliases", "string_map", optional=True))
    raw["root"]["children"][0]["presentation"] = {"editor_mode": mode}
    adapter = GatedAdapter("mem", {"aliases": param("string_map", {"a": "x"}, constraints={"optional": True})})
    session = make_session(raw, adapter)
    panel = SettingsPanel(session, registry)
    panel.show()
    row = panel.view.widgets["aliases"]
    if mode != "always_visible":
        assert row.open_editor()
    editor = row.editor
    editor.add_button.click()
    _type(editor.table.cellWidget(1, 0), "a")
    _type(editor.table.cellWidget(1, 1), "y")
    assert panel.apply().invalid == ["aliases"] and adapter.count("write") == 0
    assert editor.table.cellWidget(1, 0).text() == "a"
    session.discard("aliases")
    assert editor.table.rowCount() == 1 and not editor.input_error() and adapter.count("write") == 0
    editor.empty_button.click()
    report = panel.apply()
    wait_until(lambda: report.finished)
    assert report.ok and session.state("aliases").effective == {}
    editor.null_button.click()
    report = panel.apply()
    wait_until(lambda: report.finished)
    assert report.ok and session.state("aliases").effective is None
    assert session.values()["mem:aliases"]["wirksam"] is None


def test_structured_testlab_actions_and_requested_effective(app):
    lab = TestLabWindow(start_server=False, profile=PROFILE)
    lab.show()
    session = lab.session
    try:
        wait_until(lambda: session.state("demo_counter").known and not session.busy)
        assert lab.server is None and lab.http is None
        assert {"Typisierte Liste", "Textzuordnung", "Strukturansicht", "Exakte Ganzzahl"} <= lab.gallery.editors.keys()
        assert session.value("demo_counter") == 2**53 + 1
        assert not session.access("demo_aliases_remove").editable
        assert not session.access("demo_aliases_undo").editable
        assert session.edit("demo_aliases", {"a": "b", "c": "d"})
        assert session.edit("demo_intervals", [0.125, 2.5])
        report = lab.panel.apply()
        wait_until(lambda: report.finished)
        assert report.ok and session.value("demo_summary") == {"aliases": 2}
        intervals = session.state("demo_intervals")
        assert intervals.status is Status.PENDING and intervals.effective == [0.125, 1.5, 0.125]
        assert intervals.requested == [0.125, 2.5] and intervals.apply_info.status == "deferred"
        lab.memory.activate()
        wait_until(lambda: intervals.effective == [0.125, 2.5])
        with lab.memory.lock:
            lab.memory.parameters["aliases"].revision += 1
        assert session.trigger("demo_aliases_reset")
        wait_until(lambda: not session.action_state("demo_aliases_reset").busy)
        assert session.action_state("demo_aliases_reset").result.status is WriteStatus.CONFLICT
        assert session.state("demo_aliases").effective == {"a": "b", "c": "d"}
        assert session.trigger("demo_aliases_reset")
        wait_until(lambda: not session.action_state("demo_aliases_reset").busy)
        aliases = session.state("demo_aliases")
        assert aliases.effective == {"common": "group default"} and aliases.server_default == {}
        assert aliases.effective_source == ValueSource("inherited", "Gruppenvorgabe", "group")
        assert not aliases.has_draft and session.value("demo_summary") == {"aliases": 1}
        lab.memory_operator.setChecked(True)
        wait_until(lambda: session.access("demo_aliases_undo").editable)
        assert session.trigger("demo_aliases_undo")
        wait_until(lambda: not session.action_state("demo_aliases_undo").busy)
        assert aliases.effective == {"a": "b", "c": "d"}
        lab.memory_operator.setChecked(False)
        wait_until(lambda: not session.access("demo_aliases_undo").editable)
        assert not session.trigger("demo_aliases_undo")
    finally:
        lab.close()


def test_batch_is_one_adapter_operation_and_read_only_blocks_mutations(make_session):
    commands = [{"operation": "update", "key": "item", "value": 4}, {"operation": "remove", "key": "other"}]
    adapter = GatedAdapter("mem", {
        "item": param("int", 3, operations={
            "batch": OperationMeta("transaction", required_params=("operations",)),
            "refresh": OperationMeta("refresh", requires_revision=False, mutating=False),
        }),
    }, actions={"transaction": lambda _: ActionResult(False, "Transaktion abgelehnt", status=WriteStatus.REJECTED),
                "refresh": lambda _: ActionResult(True)})
    s = make_session(document(setting("item"), action("batch", "batch", params={"operations": commands})), adapter)
    assert s.trigger("batch")
    wait_until(lambda: not s.busy)
    assert not s.action_state("batch").result.ok
    assert ("invoke", ("transaction", {"key": "item", "operation": "batch", "base_revision": 1,
                                        "operations": commands})) in adapter.calls
    assert adapter.count("invoke") == 1 and adapter.count("write") == 0 and s.value("item") == 3

    limited = make_session(document(setting("item", read_only=True),
                                   action("batch", "batch", params={"operations": commands}),
                                   action("refresh", "refresh")), adapter)
    assert not limited.trigger("batch")
    assert limited.trigger("refresh")
    wait_until(lambda: not limited.busy)
    assert ("invoke", ("refresh", {"key": "item", "operation": "refresh"})) in adapter.calls
    assert adapter.count("invoke") == 2 and adapter.count("write") == 0


def test_unknown_operation_reloads_without_retry(make_session):
    adapter = GatedAdapter("mem", {
        "item": param("int", 3, operations={"reset": OperationMeta("change")}),
    }, actions={"change": lambda _: ActionResult(False, status=WriteStatus.UNKNOWN)})
    s = make_session(document(setting("item"), action("reset", "reset")), adapter)
    assert s.trigger("reset")
    wait_until(lambda: adapter.count("read") == 2 and not s.busy)
    pump()
    assert s.action_state("reset").result.status is WriteStatus.UNKNOWN
    assert "unklar" in s.action_state("reset").result.message
    assert adapter.count("invoke") == 1 and adapter.count("write") == 0


def test_new_catalog_editors_keep_their_instances_across_modes(app):
    lab = TestLabWindow(start_server=False, profile=PROFILE)
    lab.show()
    try:
        session, view = lab.session, lab.panel.view
        wait_until(lambda: session.state("demo_counter").known and not session.busy)
        ids = ("demo_paths", "demo_samples", "demo_intervals", "demo_aliases", "demo_counter",
               "demo_summary", "demo_records")
        editors = {name: view.widgets[name].editor for name in ids}
        values = {name: session.value(name) for name in ids}
        assert editors["demo_summary"].is_read_only() and editors["demo_records"].is_read_only()
        for mode in ("inline", "expandable", "always_visible"):
            view.set_presentation_mode(mode)
            for name in ids:
                row = view.widgets[name]
                assert row.presentation.editor_mode == mode and row.editor is editors[name]
                assert row.editor.value() == values[name]
                if mode != "always_visible" and session.access(name).editable:
                    assert row.open_editor()
                    assert row.can_finish_edit()
                    row.end_edit()
        assert not session.dirty
    finally:
        lab.close()
