"""Definitionen, Validierung, Overrides und JSON-Schema."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

import dynamic_settings_widget
from dynamic_settings_widget import OVERRIDE_ENV, DefinitionError, default_registry, load_definitions
from dynamic_settings_widget.testlab.extensions import register_testlab_types

from conftest import document, setting

PACKAGE = Path(dynamic_settings_widget.__file__).parent
DEFS = PACKAGE / "testlab" / "definitions"


def load(raw, override=None, registry=None, **kwargs):
    kwargs.setdefault("use_env", False)
    return load_definitions(raw, override, registry=registry or default_registry(), **kwargs)


def codes(exc: DefinitionError) -> set[str]:
    return {d.code for d in exc.diagnostics if d.severity.value == "error"}


def override(*operations, **extra):
    return {"format": "dynamic-settings-override", "version": 1, "operations": list(operations), **extra}


# ------------------------------------------------------------------ Hierarchie und Pfade
def nested():
    return {
        "format": "dynamic-settings",
        "version": 1,
        "adapters": {"mem": "Speicher"},
        "default_adapter": "mem",
        "root": {
            "type": "tabs",
            "children": [
                {
                    "id": "client",
                    "type": "tabs",
                    "options": {"position": "left"},
                    "children": [
                        {
                            "id": "client.general",
                            "type": "page",
                            "children": [
                                {"id": "hot", "name": "hotkeys", "type": "group", "children": [setting("primary_key", "string")]},
                                {"id": "clip", "type": "group", "children": [setting("restore", "bool")]},
                            ],
                        },
                        {"id": "client.audio", "type": "page", "children": [setting("gain", "float", min=-10, max=10)]},
                    ],
                },
                {"id": "server", "type": "page", "children": []},
            ],
        },
    }


def test_canonical_paths_and_identity():
    tree = load(nested()).tree
    element = tree.find("/client/general/hotkeys/primary_key")
    assert element.id == "primary_key" and tree.find("primary_key") is element
    assert element.path == "/client/general/hotkeys/primary_key"
    assert tree.find("/") is tree.root
    assert [a.id for a in element.ancestors()] == ["hot", "client.general", "client", "root"]


def test_paths_do_not_depend_on_labels():
    raw = nested()
    raw["root"]["children"][0]["label"] = "Übersetzt / anders"
    assert load(raw).tree.find("/client/general") is not None


def test_order_and_defaults():
    raw = document(setting("a"), setting("b"), setting("c", order=15), setting("d", order=1))
    tree = load(raw).tree
    assert [c.id for c in tree.root.children] == ["d", "a", "c", "b"]
    element = tree.by_id["a"]
    assert (element.widget, element.apply, element.title) == ("int_spin", "manual", "a")


def test_deep_nesting_beyond_two_tab_levels():
    node = {"id": "leaf", "type": "page", "children": [setting("x")]}
    for level in range(6):
        node = {"id": f"t{level}", "type": "tabs", "children": [node]}
    raw = document()
    raw["root"] = {"type": "tabs", "children": [node]}
    assert load(raw).tree.by_id["x"].path == "/t5/t4/t3/t2/t1/t0/leaf/x"


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda r: r.update(version=2), "version"),
        (lambda r: r.update(version=True), "version"),
        (lambda r: r.update(format="x"), "format"),
        (lambda r: r.update(unbekannt=1), "unknown-field"),
        (lambda r: r.pop("root"), "root"),
        (lambda r: r["root"]["children"].append(setting("a")), "duplicate-id"),
        (lambda r: r["root"]["children"].append(setting("z", name="a")), "path-conflict"),
        (lambda r: r["root"]["children"].append({"id": "q", "type": "gibtsnicht"}), "unknown-type"),
        (lambda r: r["root"]["children"].append({"type": "info"}), "id"),
        (lambda r: r["root"]["children"].append({"id": "a/b", "type": "info"}), "id"),
        (lambda r: r["root"]["children"].append({"id": "q", "name": "a b", "type": "info"}), "name"),
        (lambda r: r["root"]["children"].append({"id": "q", "type": "page"}), "hierarchy"),
        (lambda r: r["root"]["children"].append({"id": "q", "type": "info", "children": [{"id": "w", "type": "info"}]}), "hierarchy"),
        (lambda r: r["root"]["children"][0].update(lable="Tippfehler"), "unknown-field"),
        (lambda r: r["root"]["children"][0].update(widget="color"), "incompatible"),
        (lambda r: r["root"]["children"][0].update(widget="gibtsnicht"), "widget"),
        (lambda r: r["root"]["children"][0].update(datatype="complex"), "datatype"),
        (lambda r: r["root"]["children"][0].update(default="5"), "default"),
        (lambda r: r["root"]["children"][0].update(default=99, max=10), "default"),
        (lambda r: r["root"]["children"][0].update(bind={"adapter": "fremd", "key": "a"}), "adapter"),
        (lambda r: r["root"]["children"][0].update(bind={"key": ""}), "binding"),
        (lambda r: r["root"]["children"][0].pop("bind"), "missing-field"),
        (lambda r: r["root"]["children"][0].update(visible="x > 1"), "condition"),
        (lambda r: r["root"]["children"][0].update(enabled={"setting": "weg", "equals": 1}), "reference"),
        (lambda r: r["root"]["children"][0].update(options={"gibtsnicht": 1}), "unknown-option"),
        (lambda r: r["root"]["children"][0].update(apply="explicit"), "apply"),
        (lambda r: r["root"]["children"].append(setting("s", "secret", default="geheim")), "credentials"),
        (
            lambda r: r["root"]["children"].append(
                {"id": "q", "type": "action", "action": {"adapter": "mem", "name": "n", "params": {"password": "x"}}}
            ),
            "credentials",
        ),
        (lambda r: r["root"]["children"].append({"id": "b2", "type": "setting", "datatype": "bool", "bind": "a"}), "binding"),
        (lambda r: r["root"]["children"].append({"id": "p", "type": "protected_group"}), "missing-field"),
        (lambda r: r["root"]["children"].append({"id": "p", "type": "protected_group", "auth": {"scope": "s", "mode": "x"}}), "auth"),
        (lambda r: r["root"]["children"].append({"id": "auto.x", "type": "info"}), "id"),
        (lambda r: r["root"].update(type="setting"), "missing-field"),
    ],
)
def test_invalid_definitions_are_diagnosed(mutate, code):
    raw = document(setting("a"))
    load(copy.deepcopy(raw))
    mutate(raw)
    with pytest.raises(DefinitionError) as info:
        load(raw)
    assert code in codes(info.value), str(info.value)
    assert all(d.message for d in info.value.diagnostics)


def test_all_errors_of_a_file_are_reported_together():
    with pytest.raises(DefinitionError) as info:
        load(DEFS / "broken_base.json")
    assert {"incompatible", "unknown-type", "duplicate-id", "constraint", "adapter", "hierarchy", "reference"} <= codes(info.value)


@pytest.mark.parametrize(
    "text",
    ["{", '{"format": 1, "format": 2}', '{"x": NaN}', "[" * 3000, "￾\x00", "[]", "null"],
)
def test_broken_json_files(tmp_path, text):
    path = tmp_path / "x.json"
    path.write_bytes(text.encode("utf-16") if "\x00" in text else text.encode("utf-8"))
    with pytest.raises(DefinitionError):
        load(path)


def test_missing_file_has_readable_message(tmp_path):
    with pytest.raises(DefinitionError, match="nicht gelesen"):
        load(tmp_path / "fehlt.json")


# ------------------------------------------------------------------ Overrides
def test_override_update_add_move_hide_reorder():
    base = nested()
    untouched = copy.deepcopy(base)
    result = load(
        base,
        override(
            {"op": "update", "target": "/client/audio", "set": {"label": "Ton"}},
            {"op": "update", "target": "gain", "set": {"max": 5, "widget": "slider_spin"}},
            {"op": "add", "parent": "server", "element": {"id": "hint", "type": "info", "text": "neu"}},
            {"op": "move", "target": "gain", "parent": "/client/general", "before": "clip"},
            {"op": "move", "target": "client.audio", "before": "client.general"},
            {"op": "hide", "target": "/client/general/hotkeys"},
        ),
    )
    tree = result.tree
    assert result.override_applied and base == untouched
    assert tree.by_id["client.audio"].label == "Ton"
    assert [c.id for c in tree.by_id["client"].children] == ["client.audio", "client.general"]
    gain = tree.by_id["gain"]
    assert gain.path == "/client/general/gain" and gain.constraints.max == 5 and gain.widget == "slider_spin"
    # Verschieben ändert weder Identität noch Bindung.
    assert str(gain.bind) == "mem:gain"
    assert [c.id for c in tree.by_id["client.general"].children] == ["hot", "gain", "clip"]
    assert tree.by_id["hot"].visible is False
    assert tree.by_id["hint"].origin == "override"


def test_operations_apply_in_order_and_later_wins():
    result = load(
        nested(),
        override(
            {"op": "update", "target": "gain", "set": {"label": "Eins"}},
            {"op": "update", "target": "gain", "set": {"label": "Zwei", "unit": "dB"}},
            {"op": "update", "target": "gain", "set": {"unit": None}},
            {"op": "hide", "target": "gain"},
            {"op": "show", "target": "gain"},
        ),
    )
    gain = result.tree.by_id["gain"]
    assert (gain.label, gain.constraints.unit, gain.visible) == ("Zwei", "", True)


def test_several_overrides_in_sequence():
    result = load(
        nested(),
        [
            override({"op": "update", "target": "gain", "set": {"label": "A"}}),
            override({"op": "update", "target": "gain", "set": {"label": "B"}}),
        ],
    )
    assert result.tree.by_id["gain"].label == "B"


def test_override_via_environment_variable(tmp_path, monkeypatch):
    path = tmp_path / "o.json"
    path.write_text(json.dumps(override({"op": "update", "target": "gain", "set": {"label": "Aus Umgebung"}})), encoding="utf-8")
    monkeypatch.setenv(OVERRIDE_ENV, str(path))
    result = load(nested(), use_env=True)
    assert result.override_applied and result.tree.by_id["gain"].label == "Aus Umgebung"
    # Ausdrückliche Angabe hat Vorrang.
    result = load(nested(), override({"op": "update", "target": "gain", "set": {"label": "Explizit"}}), use_env=True)
    assert result.tree.by_id["gain"].label == "Explizit"
    assert load(nested(), use_env=False).tree.by_id["gain"].label == ""


def test_missing_override_file_falls_back_to_base(monkeypatch, tmp_path):
    monkeypatch.setenv(OVERRIDE_ENV, str(tmp_path / "fehlt.json"))
    result = load(nested(), use_env=True)
    assert not result.override_applied and result.override_error is not None
    assert any(d.code == "override-rejected" for d in result.diagnostics)
    assert result.tree.by_id["gain"] is not None


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "explode"},
        {"op": "hide"},
        {"op": "hide", "target": "gain", "extra": 1},
        {"op": "hide", "target": "/gibt/es/nicht"},
        {"op": "update", "target": "gain", "set": {}},
        {"op": "update", "target": "gain", "set": {"datatype": "int"}},
        {"op": "update", "target": "gain", "set": {"bind": "restore"}},
        {"op": "update", "target": "gain", "set": {"widget": "color"}},
        {"op": "update", "target": "gain", "set": {"max": 11}},
        {"op": "update", "target": "gain", "set": {"min": None}},
        {"op": "update", "target": "gain", "set": {"optional": True}},
        {"op": "update", "target": "gain", "set": {"type": "info"}},
        {"op": "update", "target": "gain", "set": {"unbekannt": 1}},
        {"op": "add", "parent": "server", "element": {"id": "gain", "type": "info"}},
        {"op": "add", "parent": "server", "element": {"type": "info"}},
        {"op": "add", "parent": "gain", "element": {"id": "n", "type": "info"}},
        {"op": "add", "parent": "root", "element": {"id": "n", "type": "info"}},
        {"op": "add", "parent": "server", "element": setting("n", "float", bind="gain", max=99)},
        {"op": "move", "target": "client", "parent": "client.general"},
        {"op": "move", "target": "root", "parent": "server"},
        {"op": "move", "target": "gain", "before": "server"},
        {"op": "move", "target": "gain", "index": 7},
        {"op": "move", "target": "gain", "parent": "hot", "name": "primary_key"},
    ],
)
def test_bad_override_is_rejected_completely(operation):
    good = {"op": "update", "target": "restore", "set": {"label": "darf nicht wirken"}}
    result = load(nested(), override(good, operation))
    assert result.override_error is not None and not result.override_applied
    assert result.tree.by_id["restore"].label == ""
    assert result.tree.by_id["gain"].constraints.max == 10
    assert str(result.override_error)


def test_second_override_cannot_loosen_what_base_defines():
    result = load(
        nested(),
        [
            override({"op": "update", "target": "gain", "set": {"max": 5}}),
            override({"op": "update", "target": "gain", "set": {"max": 12}}),
        ],
    )
    assert result.override_error is not None


def protected():
    return document(
        {
            "id": "guarded",
            "type": "protected_group",
            "auth": {"scope": "admin"},
            "children": [setting("limit", "int", min=0, max=10), {"id": "reset", "type": "action", "action": {"adapter": "mem", "name": "reset"}, "confirm": "Sicher?"}],
        },
        {"id": "fixed", "type": "group", "read_only": True, "children": [setting("ro")]},
        {"id": "free", "type": "group", "children": []},
        {"id": "perm", "type": "info", "text": "x", "visible": {"permission": {"adapter": "mem", "scope": "admin"}}},
    )


def guard_kinds(element):
    return {(g.kind, str(g.payload)) for g in element.guards}


def test_moving_out_of_protection_keeps_the_lock():
    tree = load(protected(), override({"op": "move", "target": "limit", "parent": "free"}, {"op": "move", "target": "ro", "parent": "free"})).tree
    assert ("scope", "mem:admin") in guard_kinds(tree.by_id["limit"])
    assert ("read_only", "True") in guard_kinds(tree.by_id["ro"])


def test_second_representation_inherits_lock_and_limits():
    tree = load(
        protected(),
        override(
            {"op": "add", "parent": "free", "element": setting("copy", "int", bind="limit")},
            {"op": "add", "parent": "free", "element": {"id": "copy2", "type": "action", "action": {"adapter": "mem", "name": "reset"}}},
        ),
    ).tree
    assert ("scope", "mem:admin") in guard_kinds(tree.by_id["copy"])
    assert ("scope", "mem:admin") in guard_kinds(tree.by_id["copy2"])
    assert tree.by_id["copy"].constraints.max == 10


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "update", "target": "guarded", "set": {"auth": None}},
        {"op": "update", "target": "guarded", "set": {"auth": {"scope": "anders"}}},
        {"op": "update", "target": "guarded", "set": {"type": "group"}},
        {"op": "update", "target": "reset", "set": {"confirm": None}},
        {"op": "update", "target": "reset", "set": {"action": {"adapter": "mem", "name": "x"}}},
        {"op": "update", "target": "perm", "set": {"visible": True}},
        {"op": "show", "target": "perm"},
    ],
)
def test_protection_cannot_be_weakened(operation):
    result = load(protected(), override(operation))
    assert result.override_error is not None


@pytest.mark.parametrize("change", [{"schemes": ["http", "ftp"]}, {"allow_path": True}, {"schemes": None}])
def test_protocol_rules_cannot_be_changed(change):
    raw = document(
        setting("c", "connection", options={"schemes": ["https"]}, actions={"apply": {"adapter": "mem", "name": "connect"}})
    )
    assert load(raw, override({"op": "update", "target": "c", "set": {"options": change}})).override_error is not None
    assert load(raw, override({"op": "update", "target": "c", "set": {"options": None}})).override_error is not None
    assert load(raw, override({"op": "update", "target": "c", "set": {"options": {"placeholder": "x"}}})).override_applied


def test_read_only_of_base_stays_even_if_override_says_otherwise():
    result = load(protected(), override({"op": "update", "target": "fixed", "set": {"read_only": False}}))
    assert result.override_applied
    assert ("read_only", "True") in guard_kinds(result.tree.by_id["ro"])
    assert any(d.code == "base-guard" for d in result.diagnostics)


def test_override_cannot_redirect_catch_all():
    raw = document({"id": "all", "type": "group", "catch_all": {}}, {"id": "free", "type": "group"})
    result = load(raw, override({"op": "add", "parent": "free", "element": {"id": "x", "type": "group", "catch_all": {}}}))
    assert result.override_error is not None
    raw = document(
        {"id": "g", "type": "protected_group", "auth": {"scope": "admin"}, "children": [{"id": "all", "type": "group", "catch_all": {}}]}
    )
    tree = load(raw, override({"op": "add", "parent": "root", "element": setting("neu", "int")})).tree
    assert ("scope", "mem:admin") in guard_kinds(tree.by_id["neu"])


# ------------------------------------------------------------------ Erweiterung, Schema
def test_no_code_execution_from_json():
    raw = document({"id": "x", "type": "os.system"})
    with pytest.raises(DefinitionError):
        load(raw)
    raw = document(setting("y", "int", widget="builtins.eval"))
    with pytest.raises(DefinitionError):
        load(raw)


def test_custom_types_only_need_registration():
    raw = document({"id": "grid", "type": "grid", "options": {"columns": 3}, "children": [setting("r", "int", widget="rating")]})
    with pytest.raises(DefinitionError):
        load(raw)
    tree = load(raw, registry=register_testlab_types(default_registry())).tree
    assert tree.by_id["r"].widget == "rating"
    with pytest.raises(ValueError):
        register_testlab_types(register_testlab_types(default_registry()))


def schema(name):
    return json.loads((PACKAGE / "data" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["demo.json", "gallery.json"])
def test_examples_match_schema_and_load(name):
    raw = json.loads((DEFS / name).read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema("settings_definition.schema.json"))
    assert [e.message for e in validator.iter_errors(raw)] == []
    result = load(DEFS / name, registry=register_testlab_types(default_registry()))
    assert result.errors == []


@pytest.mark.parametrize("name", ["override_example.json", "override_invalid.json", "override_weaken.json"])
def test_override_examples_match_schema(name):
    raw = json.loads((DEFS / name).read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema("settings_override.schema.json")).validate(raw)


def test_example_override_works_on_demo():
    result = load(DEFS / "demo.json", DEFS / "override_example.json", registry=register_testlab_types(default_registry()))
    assert result.override_error is None
    tree = result.tree
    assert tree.find("/client/appearance/main/language").id == "ui.language"
    assert ("scope", "http:admin") in guard_kinds(tree.by_id["defaults.max_sessions"])
    assert ("scope", "http:admin") in guard_kinds(tree.by_id["override.vad"])
    assert tree.by_id["client.diagnostics"].visible is False


@pytest.mark.parametrize("name", ["override_invalid.json", "override_weaken.json", "override_syntax_error.json"])
def test_faulty_example_overrides_fall_back(name):
    result = load(DEFS / "demo.json", DEFS / name, registry=register_testlab_types(default_registry()))
    assert result.override_error is not None
    assert result.tree.by_id["audio.gain"].label == "Verstärkung"


def test_schema_covers_all_datatypes_and_is_valid():
    from dynamic_settings_widget.core.datatypes import DATATYPES

    for name in ("settings_definition.schema.json", "settings_override.schema.json"):
        jsonschema.Draft202012Validator.check_schema(schema(name))
    assert set(schema("settings_definition.schema.json")["$defs"]["elementBody"]["properties"]["datatype"]["enum"]) == DATATYPES
