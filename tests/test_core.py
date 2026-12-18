"""Datentypen, Bedingungen, Redaktion und Zustandsmodell (ohne Qt)."""

from __future__ import annotations

import copy
import json
import pickle

import pytest

from dynamic_settings_widget.core import conditions
from dynamic_settings_widget.core.common import REDACTED, SECRET_SET, UNSET, Redactor, SecretValue
from dynamic_settings_widget.core.datatypes import (
    Constraints,
    Option,
    check_constraints,
    datatype_compatible,
    intersect,
    same,
    validate_value,
    values_equal,
    weakened,
)
from dynamic_settings_widget.core.state import Status, ValueReport, ValueState, WriteResult, WriteStatus

ABC = (Option("a", "A"), Option("b", "B"))


# --------------------------------------------------------------------------- Datentypen
@pytest.mark.parametrize(
    ("datatype", "constraints", "value", "ok"),
    [
        ("bool", {}, True, True),
        ("bool", {}, 1, False),
        ("int", {"min": 0, "max": 10}, 0, True),
        ("int", {"min": 0, "max": 10}, 10, True),
        ("int", {"min": 0, "max": 10}, 11, False),
        ("int", {}, 5.0, False),
        ("int", {}, True, False),
        ("int", {}, "5", False),
        ("int", {}, 2**53 + 1, True),
        ("int", {}, -(2**53 + 1), True),
        ("int", {"max": 2**63 - 1}, 2**63 - 1, True),
        ("int", {"max": 2**63 - 1}, 2**63, False),
        ("float", {}, 5, True),
        ("float", {"max": 1}, 1.0000001, False),
        ("float", {}, float("nan"), False),
        ("float", {}, float("inf"), False),
        ("float", {}, False, False),
        ("string", {"min_length": 1}, "", False),
        ("string", {"max_length": 3}, "abcd", False),
        ("string", {"pattern": "[a-z]+"}, "abc", True),
        ("string", {"pattern": "[a-z]+"}, "abc1", False),
        ("string", {}, 3, False),
        ("string", {}, None, False),
        ("string", {"optional": True}, None, True),
        ("secret", {"min_length": 4}, SecretValue("abc"), False),
        ("secret", {"min_length": 4}, SecretValue("abcd"), True),
        ("secret", {}, SECRET_SET, True),
        ("color", {}, "#12aBeF", True),
        ("color", {}, "#12aBeF00", False),
        ("color", {"alpha": True}, "#12aBeF00", True),
        ("color", {}, "red", False),
        ("choice", {"choices": ABC}, "a", True),
        ("choice", {"choices": ABC}, "c", False),
        ("choice", {"choices": (Option(1, "1"),)}, True, False),
        ("multi_choice", {"choices": ABC}, ["a", "b"], True),
        ("multi_choice", {"choices": ABC}, ["a", "a"], False),
        ("multi_choice", {"choices": ABC, "max_items": 1}, ["a", "b"], False),
        ("multi_choice", {}, "a", False),
        ("hotkey", {}, "", False),
        ("connection", {}, {"address": "x", "endpoint": ""}, True),
        ("connection", {}, {"address": "x"}, False),
    ],
)
def test_validate_value_is_strict(datatype, constraints, value, ok):
    assert (validate_value(datatype, Constraints(**constraints), value) is None) is ok


def test_bool_and_int_are_never_equal():
    assert not same(True, 1) and not same([1], [True]) and same([1, "a"], [1, "a"])
    assert values_equal("color", "#ABCDEF", "#abcdef")
    assert values_equal("multi_choice", ["a", "b"], ["b", "a"])


@pytest.mark.parametrize(
    ("datatype", "raw"),
    [
        ("int", {"min": 1.5}),
        ("int", {"step": 0}),
        ("int", {"precision": 2}),
        ("float", {"precision": 13}),
        ("float", {"min": 2, "max": 1}),
        ("string", {"pattern": "["}),
        ("string", {"min": 1}),
        ("choice", {"choices": ["a", "a"]}),
        ("choice", {"choices": "ab"}),
        ("choice", {"choices": [{"label": "ohne Wert"}]}),
        ("bool", {"optional": "ja"}),
    ],
)
def test_invalid_constraints_are_diagnosed(datatype, raw):
    _, errors = check_constraints(datatype, raw)
    assert errors


def test_intersection_takes_the_stricter_bound_and_detects_contradictions():
    result, problem = intersect(Constraints(min=0, max=100, optional=True), Constraints(min=10, max=50))
    assert problem is None and (result.min, result.max, result.optional) == (10, 50, False)
    _, problem = intersect(Constraints(min=60), Constraints(max=50))
    assert problem
    _, problem = intersect(Constraints(choices=ABC), Constraints(choices=(Option("z", "Z"),)))
    assert problem
    both, _ = intersect(Constraints(pattern="[a-z]+"), Constraints(pattern=".{3}"))
    assert validate_value("string", both, "abc") is None
    assert validate_value("string", both, "abcd") and validate_value("string", both, "ab1")


def test_weakened_lists_every_loosened_bound():
    base = Constraints(min=0, max=10, pattern="a", choices=ABC)
    assert weakened(base, base.merged(min=1, max=9)) == []
    loosened = weakened(base, Constraints(optional=True, min=-1, max=None, choices=(*ABC, Option("c", "C"))))
    assert set(loosened) == {"optional", "min", "max", "pattern", "choices"}


def test_secret_never_shown_by_less_strict_type():
    assert datatype_compatible("secret", "string")
    assert not datatype_compatible("string", "secret")
    assert not datatype_compatible("int", "float")


# --------------------------------------------------------------------------- Bedingungen
class Env:
    values = {"a": 5, "flag": True, "list": ["x"], "none": None, "secret": SecretValue("geheim"), "missing": UNSET}

    def condition_value(self, element_id, of):
        return self.values[element_id]

    def permission_granted(self, adapter, scope):
        return scope == "ok"

    def adapter_status_name(self, adapter):
        return "online"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (True, True),
        ({"setting": "a", "equals": 5}, True),
        ({"setting": "a", "gt": 5}, False),
        ({"setting": "a", "gte": 5}, True),
        ({"setting": "a", "lt": "text"}, False),
        ({"setting": "a", "in": [1, 5]}, True),
        ({"setting": "flag", "equals": 1}, False),
        ({"setting": "flag", "truthy": True}, True),
        ({"setting": "list", "contains": "x"}, True),
        ({"setting": "none", "is_set": False}, True),
        ({"setting": "missing", "not_equals": 5}, False),
        ({"setting": "secret", "equals": "geheim"}, False),
        ({"setting": "secret", "is_set": True}, True),
        ({"all": [{"setting": "a", "equals": 5}, {"permission": {"adapter": "m", "scope": "ok"}}]}, True),
        ({"any": [{"permission": {"adapter": "m", "scope": "nein"}}, {"not": True}]}, False),
        ({"adapter": "m", "status": "online"}, True),
    ],
)
def test_conditions(raw, expected):
    assert conditions.check_condition(raw) == []
    assert conditions.evaluate(raw, Env()) is expected


@pytest.mark.parametrize(
    "raw",
    [
        "a > 5",
        {},
        {"all": []},
        {"setting": "a"},
        {"setting": "a", "equals": 1, "gt": 2},
        {"setting": "/pfad", "equals": 1},
        {"setting": "a", "eval": "1"},
        {"setting": "a", "in": 5},
        {"setting": "a", "equals": 1, "of": "unbekannt"},
        {"permission": "x"},
        {"adapter": "m", "status": "vielleicht"},
        {"__import__": "os"},
    ],
)
def test_malformed_conditions_are_rejected(raw):
    assert conditions.check_condition(raw)


# --------------------------------------------------------------------------- Geheimnisse
def test_secret_value_does_not_leak():
    secret = SecretValue("sehr-geheim")
    for text in (repr(secret), str(secret), f"{secret}", f"{[secret]}", f"{ {'k': secret} }"):
        assert "sehr-geheim" not in text
    with pytest.raises(TypeError):
        pickle.dumps(secret)
    with pytest.raises(TypeError):
        json.dumps(secret)
    assert copy.deepcopy(secret) is secret
    assert secret == SecretValue("sehr-geheim") and secret != SecretValue("x") and secret != "sehr-geheim"


def test_redactor_scrubs_known_values_and_sensitive_names():
    redactor = Redactor()
    redactor.register(SecretValue('p"ss wörd'))
    data = redactor.redact(
        {
            "msg": 'Fehler bei p"ss wörd',
            "json": json.dumps({"k": 'p"ss wörd'}),
            "url": "x?k=p%22ss%20w%C3%B6rd",
            "password": "anderes",
            "nested": [{"api_key": "abc", "x": SecretValue("y")}],
            "token": ["a"],
            "obj": object,
        }
    )
    text = json.dumps(data, ensure_ascii=False)
    assert "ss w" not in text and "%22ss" not in text and "anderes" not in text and "abc" not in text
    assert data["nested"][0]["x"] == REDACTED


# --------------------------------------------------------------------------- Zustandsmodell
def loaded(value=5, **kwargs) -> ValueState:
    state = ValueState(datatype="int")
    state.report(ValueReport("k", effective=value, revision=1, **kwargs))
    return state


def test_spec_example_5_to_8():
    state = loaded(5)
    assert state.status is Status.CLEAN
    state.edit(8)
    assert (state.status, state.display) == (Status.MODIFIED, 8)
    request = state.begin_submit(1)
    assert request.value == 8 and request.base_revision == 1
    assert (state.status, state.display) == (Status.SUBMITTING, 8)
    assert state.finish_submit(1, WriteResult("k", WriteStatus.PENDING, "später"))
    assert (state.status, state.display, state.effective) == (Status.PENDING, 8, 5)
    state.report(ValueReport("k", effective=8, revision=2))
    assert (state.status, state.display) == (Status.CLEAN, 8)


def test_editing_back_to_baseline_clears_draft():
    state = loaded(5)
    state.edit(8)
    state.edit(5)
    assert not state.has_draft and state.status is Status.CLEAN


def test_rejection_keeps_wish_and_reason():
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.REJECTED, "zu groß"))
    assert (state.status, state.display, state.effective, state.problem_message) == (Status.REJECTED, 8, 5, "zu groß")
    state.edit(7)
    assert state.status is Status.MODIFIED


@pytest.mark.parametrize("status", list(WriteStatus))
def test_newer_draft_survives_every_late_result(status):
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.edit(9)
    state.finish_submit(1, WriteResult("k", status, "x"))
    assert state.display == 9 and state.has_draft
    assert state.status is not Status.CLEAN


def test_stale_token_is_ignored():
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.REJECTED, "nein"))
    state.begin_submit(2)
    assert not state.finish_submit(1, WriteResult("k", WriteStatus.APPLIED))
    assert state.status is Status.SUBMITTING and state.effective == 5


def test_read_started_before_write_is_discarded():
    state = loaded(5)
    epoch = state.epoch
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.APPLIED))
    assert not state.report(ValueReport("k", effective=5, revision=1), epoch=epoch)
    assert state.effective == 8


def test_old_push_is_discarded_by_sequence():
    state = loaded(5, sequence=10)
    assert not state.report(ValueReport("k", effective=4, sequence=9))
    assert state.report(ValueReport("k", effective=6, sequence=11))


def test_activation_overtaking_the_write_result_is_not_undone():
    state = loaded(5, sequence=1)
    state.edit(8)
    state.begin_submit(1)
    state.report(ValueReport("k", effective=8, revision=2, sequence=3))
    state.finish_submit(1, WriteResult("k", WriteStatus.PENDING, "später", ValueReport("k", effective=5, requested=8, revision=2, sequence=2)))
    assert state.status is Status.CLEAN and state.effective == 8


def test_external_change_keeps_draft_and_base_revision():
    state = loaded(5)
    state.edit(8)
    state.report(ValueReport("k", effective=6, revision=2))
    assert state.display == 8 and state.external_change
    assert state.begin_submit(1).base_revision == 1  # der Adapter kann den Konflikt erkennen


def test_conflict_then_conscious_overwrite():
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.CONFLICT, "extern", ValueReport("k", effective=6, revision=7)))
    assert state.status is Status.CONFLICT and state.display == 8 and state.baseline == 6
    assert state.begin_submit(2).base_revision == 7


def test_unknown_outcome_is_reconciled_by_report():
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.UNKNOWN, "Timeout"))
    assert state.status is Status.UNKNOWN and state.display == 8
    state.report(ValueReport("k", effective=8, revision=2), epoch=state.epoch)
    assert state.status is Status.CLEAN
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.UNKNOWN, "Timeout"))
    state.report(ValueReport("k", effective=5, revision=1), epoch=state.epoch)
    assert state.status is Status.UNKNOWN and state.display == 8


def test_discard_does_not_pretend_to_undo_submitted_values():
    state = loaded(5)
    state.edit(8)
    state.begin_submit(1)
    state.edit(9)
    state.discard()
    assert state.display == 8 and state.status is Status.SUBMITTING


def test_unavailable_and_loading():
    assert ValueState().status is Status.LOADING
    state = loaded()
    state.report(ValueReport("k", available=False, message="weg"))
    assert state.status is Status.UNAVAILABLE


def test_secret_is_not_kept_after_success():
    state = ValueState(datatype="secret")
    state.report(ValueReport("k", effective=None))
    state.edit(SecretValue("geheim"))
    state.begin_submit(1)
    state.finish_submit(1, WriteResult("k", WriteStatus.APPLIED))
    assert state.effective is SECRET_SET and state.submitted is UNSET and state.draft is UNSET
