"""Sitzung: Übernahme, Konflikte, Metadaten, Berechtigungen, verspätete Antworten."""

from __future__ import annotations

import threading
import time

import pytest

from dynamic_settings_widget import (
    ActionResult,
    AdapterDescription,
    AdapterUnavailable,
    AuthStatus,
    ContextChanged,
    KeyMeta,
    MetadataChanged,
    OutcomeUnknown,
    PermissionChanged,
    ScopeRef,
    SecretValue,
    SettingsAdapter,
    Status,
    StatusChanged,
    ValueReport,
    ValuesChanged,
    WriteResult,
    WriteStatus,
)
from dynamic_settings_widget.core.common import SECRET_SET
from dynamic_settings_widget.core.model import Binding

from conftest import GatedAdapter, document, param, pump, setting, wait_until

ADMIN = ScopeRef("mem", "admin")
INNER = ScopeRef("mem", "inner")


def check(scope, credentials):
    return credentials["key"] == SecretValue(f"ok-{scope}")


def adapter(**params):
    params = params or {"a": param("int", 5, constraints={"min": 0, "max": 10}, default=3)}
    return GatedAdapter("mem", params, check_credentials=check)


def submit(session):
    report = session.submit()
    wait_until(lambda: report.finished)
    return report


# ------------------------------------------------------------------ Übernahme
def test_apply_roundtrip_and_reload(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    assert s.value("a") == 5 and s.state("a").server_default == 3
    assert s.edit("a", 8)
    assert mem.parameters["a"].value == 5 and s.dirty
    report = submit(s)
    assert report.ok and mem.parameters["a"].value == 8 and s.state("a").status is Status.CLEAN
    assert report.summary() == "1 übernommen"


def test_gui_thread_is_never_blocked(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    start = time.monotonic()
    report = s.submit()
    assert time.monotonic() - start < 0.5
    pump(0.1)
    assert s.busy and not report.finished and s.state("a").status is Status.SUBMITTING
    assert threading.get_ident() not in mem.threads
    gate.set()
    wait_until(lambda: report.finished)
    assert not s.busy


def test_edit_during_submission_keeps_newer_draft(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    report = s.submit()
    s.edit("a", 9)
    gate.set()
    wait_until(lambda: report.finished)
    assert s.value("a") == 9 and s.state("a").effective == 8 and s.state("a").status is Status.MODIFIED


def test_apply_again_while_in_flight_is_queued(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    s.submit()
    s.edit("a", 9)
    second = s.submit()
    gate.set()
    wait_until(lambda: second.finished)
    assert second.ok and mem.parameters["a"].value == 9 and s.state("a").status is Status.CLEAN


def test_queued_value_is_not_replaced_by_unapplied_edit(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    s.submit()
    s.edit("a", 9)
    second = s.submit()
    s.edit("a", 10)  # nach „Übernehmen“ weiter bearbeitet: nicht freigegeben
    gate.set()
    wait_until(lambda: second.finished)
    assert mem.parameters["a"].value == 8 and s.value("a") == 10


def test_deferred_effect(make_session):
    mem = adapter(a=param("int", 5, deferred=True))
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    report = submit(s)
    state = s.state("a")
    assert report.ok and report.count(WriteStatus.PENDING) == 1
    assert (state.status, state.display, state.effective) == (Status.PENDING, 8, 5)
    s.edit("a", 7)  # erneute Bearbeitung während des Wartens
    mem.activate()
    wait_until(lambda: state.effective == 8)
    assert state.display == 7 and state.status is Status.MODIFIED
    s.discard("a")
    assert state.status is Status.CLEAN and state.display == 8


def test_invalid_input_blocks_everything(make_session):
    mem = adapter(a=param("int", 5, constraints={"max": 10}), b=param("int", 1))
    s = make_session(document(setting("a"), setting("b")), mem)
    s.edit("a", 11)
    s.edit("b", 2)
    report = s.submit()
    assert report.finished and report.invalid == ["a"] and mem.count("write") == 0
    assert s.state("a").status is Status.INVALID and "Maximum" in s.state("a").local_error


def test_rejection_by_adapter(make_session):
    mem = adapter()
    mem.hooks["write"] = lambda changes, call: [WriteResult(c.key, WriteStatus.REJECTED, "nicht erlaubt") for c in changes]
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    report = submit(s)
    assert not report.ok and report.first_problem == "a"
    assert s.state("a").status is Status.REJECTED and s.value("a") == 8 and s.state("a").effective == 5


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (AdapterUnavailable("weg"), WriteStatus.FAILED),
        (OutcomeUnknown("Timeout"), WriteStatus.UNKNOWN),
        (RuntimeError("Absturz"), WriteStatus.UNKNOWN),
    ],
)
def test_failures_never_claim_success(make_session, error, expected):
    mem = adapter()

    def fail(changes, call):
        raise error

    mem.hooks["write"] = fail
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    report = submit(s)
    assert report.results["a"].status is expected and not report.ok
    pump(0.1)
    assert s.value("a") == 8 and s.state("a").effective == 5 and s.state("a").status is not Status.CLEAN


def test_unknown_outcome_rereads_and_detects_execution(make_session):
    mem = adapter()

    def executed(changes, call):
        call()
        raise OutcomeUnknown("Antwort verloren")

    mem.hooks["write"] = executed
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    submit(s)
    wait_until(lambda: s.state("a").status is Status.CLEAN)
    assert s.state("a").effective == 8


def test_missing_result_is_unknown(make_session):
    mem = adapter()
    mem.hooks["write"] = lambda changes, call: []
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    assert submit(s).results["a"].status is WriteStatus.UNKNOWN


def test_timeout_and_late_write_result(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem, operation_timeout=0.15)
    gate = mem.hold("write")
    s.edit("a", 8)
    report = submit(s)
    assert report.results["a"].status is WriteStatus.UNKNOWN
    wait_until(lambda: s.state("a").effective == 8)  # erneutes Lesen klärt den Stand
    s.edit("a", 9)
    gate.set()
    wait_until(lambda: any(e.kind == "late" for e in s.events))
    assert s.value("a") == 9


def test_external_change_conflict(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    s.edit("a", 8)
    mem.set_value("a", 6)
    wait_until(lambda: s.state("a").effective == 6)
    assert s.value("a") == 8 and s.state("a").external_change
    report = submit(s)
    assert report.results["a"].status is WriteStatus.CONFLICT
    assert mem.parameters["a"].value == 6  # fremde Änderung nicht verloren
    assert submit(s).ok and mem.parameters["a"].value == 8


def test_partial_failure_across_adapters(make_session):
    one = GatedAdapter("one", {"x": param("int", 1)})
    two = GatedAdapter("two", {"y": param("int", 1)})

    def down(changes, call):
        raise AdapterUnavailable("offline")

    two.hooks["write"] = down
    raw = document(
        setting("x"), setting("y", bind={"adapter": "two", "key": "y"}), adapters=("one", "two")
    )
    s = make_session(raw, one, two)
    s.edit("x", 2)
    s.edit("y", 2)
    report = submit(s)
    assert not report.ok and report.results["x"].status is WriteStatus.APPLIED and report.results["y"].status is WriteStatus.FAILED
    assert s.state("x").status is Status.CLEAN and s.state("y").status is Status.REJECTED
    assert "1 übernommen" in report.summary() and "1 nicht übermittelt" in report.summary()


def test_slow_adapter_does_not_delay_the_other(make_session):
    one = GatedAdapter("one", {"x": param("int", 1)})
    two = GatedAdapter("two", {"y": param("int", 1)})
    s = make_session(document(setting("x"), setting("y", bind={"adapter": "two", "key": "y"}), adapters=("one", "two")), one, two)
    gate = two.hold("write")
    s.edit("x", 2)
    s.edit("y", 2)
    report = s.submit()
    wait_until(lambda: s.state("x").status is Status.CLEAN)
    assert s.state("y").status is Status.SUBMITTING and not report.finished
    gate.set()
    wait_until(lambda: report.finished)


def test_cancel_discards_drafts_but_not_submitted(make_session):
    mem = adapter(a=param("int", 5), b=param("int", 1))
    s = make_session(document(setting("a"), setting("b")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    report = s.submit()
    s.edit("b", 2)
    s.discard_all()
    assert not s.dirty and s.value("b") == 1 and s.value("a") == 8
    gate.set()
    wait_until(lambda: report.finished)
    assert mem.parameters["a"].value == 8 and s.state("a").effective == 8


def test_immediate_policy_debounces(make_session):
    mem = adapter()
    s = make_session(document(setting("a", apply="immediate")), mem)
    for value in (6, 7, 8):
        s.edit("a", value)
    wait_until(lambda: s.state("a").effective == 8)
    assert mem.count("write") == 1


def test_reload_keeps_drafts(make_session):
    mem = adapter(a=param("int", 5), b=param("int", 1))
    s = make_session(document(setting("a"), setting("b")), mem)
    s.edit("a", 8)
    mem.parameters["b"].value = 4
    s.reload()
    wait_until(lambda: s.value("b") == 4)
    assert s.value("a") == 8


def test_slow_read_does_not_overwrite_newer_write(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("read")
    s.reload()
    wait_until(lambda: mem.count("read") == 2)
    s.edit("a", 8)
    submit(s)
    gate.set()
    wait_until(lambda: any("Veraltete" in e.message for e in s.events))
    assert s.state("a").effective == 8


def test_invalid_value_from_adapter_is_reported_not_clamped(make_session):
    mem = adapter()
    s = make_session(document(setting("a", max=10)), mem)
    mem.set_value("a", 99)
    wait_until(lambda: s.state("a").effective == 99)
    assert s.value("a") == 99
    s.edit("a", 50)
    assert s.state("a").status is Status.INVALID


def test_hidden_or_disabled_drafts_are_withheld(make_session):
    mem = adapter(led=param("bool", True), level=param("int", 1))
    raw = document(setting("led", "bool"), setting("level", visible={"setting": "led", "equals": True}))
    s = make_session(raw, mem)
    s.edit("level", 2)
    s.edit("led", False)
    assert not s.access("level").visible
    report = submit(s)
    assert report.withheld == ["level"] and not report.ok and mem.parameters["level"].value == 1
    assert mem.parameters["led"].value is False


# ------------------------------------------------------------------ Abhängigkeiten, Metadaten
def test_dynamic_visibility_and_enabled(make_session):
    mem = adapter(led=param("bool", False), level=param("int", 50), color=param("color", "#000000"))
    raw = document(
        setting("led", "bool"),
        setting("level", visible={"setting": "led", "equals": True}),
        setting("color", "color", enabled={"all": [{"setting": "led", "equals": True}, {"setting": "level", "gt": 10}]}),
    )
    s = make_session(raw, mem)
    assert not s.access("level").visible and not s.access("color").enabled
    s.edit("led", True)
    assert s.access("level").visible and s.access("color").editable
    s.edit("level", 5)
    assert not s.access("color").enabled and s.access("color").reasons
    s.discard_all()
    assert not s.access("level").visible


def test_condition_on_effective_value_and_adapter_status(make_session):
    mem = adapter(a=param("int", 5), b=param("int", 1), c=param("int", 1))
    raw = document(
        setting("a"),
        setting("b", enabled={"setting": "a", "equals": 8, "of": "effective"}),
        setting("c", enabled={"adapter": "mem", "status": "online"}),
    )
    s = make_session(raw, mem)
    s.edit("a", 8)
    assert not s.access("b").enabled
    submit(s)
    assert s.access("b").enabled
    mem.emit(StatusChanged("offline", "Kabel gezogen"))
    wait_until(lambda: not s.access("c").enabled)


def test_metadata_tightens_limits_and_write_permission(make_session):
    mem = adapter(
        a=param("int", 5, constraints={"min": 2, "max": 7}),
        ro=param("int", 1, writable=False),
        guarded=param("int", 1, permission="admin"),
    )
    s = make_session(document(setting("a", min=0, max=100), setting("ro"), setting("guarded")), mem)
    assert (s.constraints(s.element("a")).min, s.constraints(s.element("a")).max) == (2, 7)
    s.edit("a", 9)
    assert s.state("a").status is Status.INVALID
    assert s.access("ro").read_only and not s.edit("ro", 2)
    assert s.access("guarded").locked and not s.edit("guarded", 2)


def test_incompatible_type_is_not_editable(make_session):
    mem = adapter(a=param("string", "x"), b=param("matrix", [[1]]))
    s = make_session(document(setting("a"), setting("b", "string")), mem)
    for name in ("a", "b"):
        assert s.access(name).read_only and any("Nicht editierbar" in r for r in s.access(name).reasons)
    assert any(d.code == "metadata" for d in s.diagnostics)


def test_unoffered_parameter_is_unavailable(make_session):
    s = make_session(document(setting("a"), setting("weg")), adapter())
    assert s.state("weg").status is Status.UNAVAILABLE and not s.access("weg").editable


def test_undeclared_adapter_instance_is_diagnosed(make_session):
    s = make_session(document(setting("a"), adapters=("mem",)), start=False)
    assert any(d.code == "adapter" for d in s.diagnostics) and not s.access("a").editable


def test_catch_all_follows_server_metadata(make_session):
    mem = adapter(a=param("int", 5), extra=param("float", 0.5, constraints={"max": 1}), odd=param("matrix", []),
                  ro=param("string", "x", writable=False), sec=param("secret", SecretValue("geheim-xyz")))  # fmt: skip
    raw = document(setting("a"), {"id": "rest", "type": "group", "catch_all": {}})
    s = make_session(raw, mem)
    names = {c.id: c for c in s.element("rest").children}
    assert set(names) == {"auto.mem.extra", "auto.mem.odd", "auto.mem.ro", "auto.mem.sec"}
    assert names["auto.mem.extra"].widget == "float_spin" and s.access("auto.mem.extra").editable
    assert names["auto.mem.odd"].family == "info" and "Nicht editierbar" in names["auto.mem.odd"].text
    assert s.access("auto.mem.ro").read_only  # Existenz allein gibt kein Schreibrecht
    wait_until(lambda: s.value("auto.mem.sec") is SECRET_SET)
    changes = []
    s.structure_changed.connect(changes.append)
    mem.parameters["later"] = param("bool", True)
    del mem.parameters["extra"]
    mem.emit(MetadataChanged())
    wait_until(lambda: changes == ["rest"])
    assert "auto.mem.later" in s.tree.by_id and "auto.mem.extra" not in s.tree.by_id
    wait_until(lambda: s.value("auto.mem.later") is True)
    s.edit("auto.mem.later", False)
    assert submit(s).ok and mem.parameters["later"].value is False


def test_colliding_metadata_keys_stay_distinct(make_session):
    mem = adapter(**{"x/y": param("int", 1), "x y": param("int", 2)})
    s = make_session(document({"id": "rest", "type": "group", "catch_all": {}}), mem)
    values = {str(e.bind): s.value(e.id) for e in s.element("rest").children}
    assert values == {"mem:x/y": 1, "mem:x y": 2}


def test_uncovered_parameters_are_reported(make_session):
    s = make_session(document(setting("a")), adapter(a=param("int", 1), other=param("int", 1)))
    assert any(d.code == "uncovered" and "other" in d.message for d in s.diagnostics)


def test_dynamic_choices(make_session):
    mem = GatedAdapter("mem", {"dev": param("choice", "a", choices_list="devices")}, choices={"devices": ["a", "b"]})
    s = make_session(document(setting("dev", "choice", choices_from="devices")), mem)
    assert [o.value for o in s.constraints(s.element("dev")).choices] == ["a", "b"]
    s.edit("dev", "b")
    mem.set_choices("devices", ["a", "c"])
    wait_until(lambda: s.state("dev").status is Status.INVALID)
    s.edit("dev", "c")
    assert submit(s).ok


def test_choices_from_metadata_only(make_session):
    mem = GatedAdapter("mem", {"m": param("choice", "x", constraints={"choices": ["x", "y"]})})
    s = make_session(document(setting("m", "choice")), mem)
    assert [o.value for o in s.constraints(s.element("m")).choices] == ["x", "y"]


def test_unreachable_adapter_is_visible_and_recovers(make_session):
    mem = adapter()

    def down(*_):
        raise AdapterUnavailable("nicht erreichbar")

    mem.hooks["describe"] = down
    s = make_session(document(setting("a")), mem)
    assert s.state("a").status is Status.UNAVAILABLE and s.adapter_status("mem")[0] == "offline"
    mem.hooks.clear()
    s.reload()
    wait_until(lambda: s.value("a") == 5)
    assert s.adapter_status("mem")[0] == "online" and s.access("a").editable


# ------------------------------------------------------------------ Berechtigungen
def protected():
    return document(
        {
            "id": "outer",
            "type": "protected_group",
            "auth": {"scope": "admin"},
            "children": [
                setting("a"),
                setting("ro", read_only=True),
                {"id": "act", "type": "action", "action": {"adapter": "mem", "name": "do"}},
                {
                    "id": "inner",
                    "type": "protected_group",
                    "auth": {"scope": "inner"},
                    "children": [{"id": "deep", "type": "group", "children": [setting("b")]}],
                },
            ],
        }
    )


def guarded():
    mem = GatedAdapter(
        "mem",
        {"a": param("int", 5, permission="admin"), "ro": param("int", 5), "b": param("int", 1, permission="inner")},
        check_credentials=check,
        actions={"do": lambda p: ActionResult(True, "ok")},
    )
    return mem


def unlock(s, element_id="outer", key=None):
    scope = s.element(element_id).auth.scope
    assert s.authenticate(element_id, {"key": key or f"ok-{scope.scope}"})
    wait_until(lambda: s.auth(scope).status is not AuthStatus.CHECKING)
    return s.auth(scope).status


def test_locked_until_confirmed_and_recursive(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    for name in ("a", "act", "b"):
        assert s.access(name).locked
    assert not s.edit("a", 8) and not s.trigger("act")
    gate = mem.hold("authenticate")
    s.authenticate("outer", {"key": "ok-admin"})
    pump(0.05)
    assert s.auth(ADMIN).status is AuthStatus.CHECKING and s.access("a").locked
    gate.set()
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.GRANTED)
    assert s.access("a").editable and s.access("act").editable
    assert s.access("ro").read_only  # andere Sperrgründe bleiben
    assert s.access("b").locked  # innerer Schutz bleibt
    s.edit("a", 8)
    assert submit(s).ok and mem.parameters["a"].value == 8


def test_failed_authentication_stays_locked(make_session):
    s = make_session(protected(), guarded())
    assert unlock(s, key="falsch") is AuthStatus.FAILED
    assert s.access("a").locked and s.auth(ADMIN).message


def test_nested_area_cannot_bypass_outer_lock(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    assert not s.authenticate("inner", {"key": "ok-inner"}) and mem.count("authenticate") == 0
    unlock(s)
    assert unlock(s, "inner") is AuthStatus.GRANTED
    assert s.access("b").editable
    s.lock(ADMIN)
    assert s.access("b").locked and s.auth(INNER).status is AuthStatus.GRANTED


def test_late_grant_after_lock_does_not_unlock(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    gate = mem.hold("authenticate")
    s.authenticate("outer", {"key": "ok-admin"})
    wait_until(lambda: mem.count("authenticate") == 1)
    s.lock(ADMIN, "Schlüssel geändert")
    gate.set()
    wait_until(lambda: any("Verspätete Authentifizierung" in e.message for e in s.events))
    assert s.auth(ADMIN).status is AuthStatus.LOCKED and s.access("a").locked
    wait_until(lambda: not mem.has_permission("admin"))  # Adapter gibt die ungewollte Freigabe zurück


def test_late_failure_does_not_lock_newer_grant(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    gate = mem.hold("authenticate")
    s.authenticate("outer", {"key": "falsch"})
    wait_until(lambda: mem.count("authenticate") == 1)
    s.authenticate("outer", {"key": "ok-admin"})
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.GRANTED)
    gate.set()
    pump(0.15)
    assert s.auth(ADMIN).status is AuthStatus.GRANTED


def test_timeout_of_authentication_then_late_grant(make_session):
    mem = guarded()
    s = make_session(protected(), mem, operation_timeout=0.15)
    gate = mem.hold("authenticate")
    s.authenticate("outer", {"key": "ok-admin"})
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.FAILED)
    gate.set()
    wait_until(lambda: any(e.kind == "late" for e in s.events))
    pump(0.1)
    assert s.access("a").locked and not mem.has_permission("admin")


def test_revocation_by_adapter(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    unlock(s)
    s.edit("a", 8)
    mem.set_permission("admin", False, "Entzogen")
    wait_until(lambda: s.access("a").locked)
    report = submit(s)
    assert report.withheld == ["a"] and mem.parameters["a"].value == 5


def test_adapter_enforces_rights_even_if_ui_is_unlocked(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    unlock(s)
    mem._granted.clear()  # Server vergisst die Freigabe ohne Meldung
    s.edit("a", 8)
    report = submit(s)
    assert report.results["a"].status is WriteStatus.DENIED and mem.parameters["a"].value == 5
    assert s.auth(ADMIN).status is AuthStatus.LOCKED and s.access("a").locked


def test_context_change_invalidates_everything(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    unlock(s)
    s.edit("a", 8)
    gate = mem.hold("authenticate")
    s.authenticate("outer", {"key": "ok-admin"})
    wait_until(lambda: mem.count("authenticate") == 2)
    mem.emit(ContextChanged("anderer Server"))
    wait_until(lambda: s.auth(ADMIN).status is AuthStatus.LOCKED)
    gate.set()
    pump(0.15)
    assert s.access("a").locked and s.value("a") == 8 and s.state("a").external_change


def test_context_change_during_write_is_unknown(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    report = s.submit()
    wait_until(lambda: mem.count("write") == 1)
    mem.emit(ContextChanged("Wechsel"))
    wait_until(lambda: report.finished)
    assert report.results["a"].status is WriteStatus.UNKNOWN
    gate.set()
    pump(0.1)


def test_credentials_scope_is_not_granted_by_events(make_session):
    mem = guarded()
    s = make_session(protected(), mem)
    mem.emit(PermissionChanged("admin", True, "untergeschoben"))
    pump(0.1)
    assert s.access("a").locked


def test_external_permission(make_session):
    mem = GatedAdapter("mem", {"a": param("int", 5, permission="op")})
    raw = document({"id": "g", "type": "protected_group", "auth": {"scope": "op", "mode": "external"}, "children": [setting("a")]})
    s = make_session(raw, mem)
    assert s.access("a").locked and not s.authenticate("g", {"key": "x"})
    mem.set_permission("op", True)
    wait_until(lambda: s.access("a").editable)
    mem.set_permission("op", False)
    wait_until(lambda: s.access("a").locked)


def test_slow_description_does_not_restore_revoked_permission(make_session):
    mem = GatedAdapter("mem", {"a": param("int", 5, permission="op")})
    mem._external["op"] = True
    raw = document({"id": "g", "type": "protected_group", "auth": {"scope": "op", "mode": "external"}, "children": [setting("a")]})
    s = make_session(raw, mem)
    assert s.access("a").editable
    gate = mem.hold("describe")
    s.reload()
    wait_until(lambda: mem.count("describe") == 2)
    mem.set_permission("op", False, "Entzogen")
    wait_until(lambda: s.access("a").locked)
    gate.set()
    pump(0.2)
    assert s.access("a").locked


@pytest.mark.parametrize(("display", "visible", "locked", "read_only"), [("hidden", False, True, False), ("read_only", True, False, True)])
def test_locked_display_variants(make_session, display, visible, locked, read_only):
    raw = document({"id": "g", "type": "protected_group", "auth": {"scope": "admin", "locked_display": display}, "children": [setting("a")]})
    s = make_session(raw, adapter())
    access = s.access("a")
    assert (access.visible, access.locked, access.read_only) == (visible, locked, read_only)
    assert s.access("g").visible and not s.edit("a", 8)
    unlock(s, "g")
    assert s.access("a").editable


def test_moved_by_override_stays_locked(make_session):
    override = {"format": "dynamic-settings-override", "version": 1, "operations": [{"op": "move", "target": "a", "parent": "root"}]}
    mem = guarded()
    s = make_session(protected(), mem, override=override)
    assert s.access("a").locked and not s.edit("a", 8)
    unlock(s)
    assert s.access("a").editable


# ------------------------------------------------------------------ Aktionen
def test_action_busy_result_and_params(make_session):
    seen = []

    def run(params):
        seen.append(dict(params))
        return ActionResult(True, "fertig", {"x": 1})

    mem = GatedAdapter("mem", {"a": param("int", 5)}, actions={"run": run})
    raw = document(setting("a"), {"id": "act", "type": "action", "action": {"adapter": "mem", "name": "run", "params": {"k": 1}, "params_from": {"v": "a"}}})
    s = make_session(raw, mem)
    s.edit("a", 9)
    gate = mem.hold("invoke")
    assert s.trigger("act") and s.action_state("act").busy and not s.trigger("act")
    gate.set()
    wait_until(lambda: not s.action_state("act").busy)
    assert s.action_state("act").result.message == "fertig" and seen == [{"k": 1, "v": 9}]
    assert mem.parameters["a"].value == 5  # Aktion übernimmt keine Einstellung


def test_action_errors_are_results(make_session):
    mem = adapter()
    raw = document({"id": "act", "type": "action", "action": {"adapter": "mem", "name": "gibtsnicht"}}, {"id": "app", "type": "action", "action": "host"})
    s = make_session(raw, mem)
    s.trigger("act")
    wait_until(lambda: s.action_state("act").result)
    assert not s.action_state("act").result.ok
    assert any(d.code == "action" for d in s.diagnostics)
    s.register_action("host", lambda p: (_ for _ in ()).throw(ValueError("kaputt")))
    s.trigger("app")
    assert not s.action_state("app").result.ok and "kaputt" in s.action_state("app").result.message


def connection_session(make_session):
    mem = GatedAdapter(
        "mem",
        {"c": param("connection", {"address": "alt:1", "endpoint": "/a"})},
        actions={"test": lambda p: ActionResult("gut" in p["address"], "Test"), "connect": lambda p: ActionResult("gut" in p["value"]["address"], "Verbindung")},
    )
    raw = document(
        setting("c", "connection", actions={"test": {"adapter": "mem", "name": "test"}, "apply": {"adapter": "mem", "name": "connect"}})
    )
    return mem, make_session(raw, mem)


def test_explicit_apply_is_separate_from_dialog_apply(make_session):
    mem, s = connection_session(make_session)
    value = {"address": "gut:2", "endpoint": "/a"}
    s.edit("c", value)
    report = s.submit()
    assert report.finished and not report.results and mem.count("invoke") == 0
    results = []
    assert s.run_element_action("c", "test", value, results.append)
    wait_until(lambda: results)
    assert results[0].ok and s.state("c").effective["address"] == "alt:1" and s.state("c").has_draft
    assert s.submit_explicit("c")
    wait_until(lambda: s.state("c").status is Status.CLEAN)
    assert s.state("c").effective == value


def test_explicit_apply_failure_keeps_old_connection(make_session):
    mem, s = connection_session(make_session)
    s.edit("c", {"address": "schlecht:2", "endpoint": "/a"})
    s.submit_explicit("c")
    wait_until(lambda: s.state("c").status is Status.REJECTED)
    assert s.state("c").effective["address"] == "alt:1" and s.value("c")["address"] == "schlecht:2"


# ------------------------------------------------------------------ Hotkeys, Geheimnisse, Ende
def test_hotkey_conflicts_between_settings_and_external(make_session):
    mem = GatedAdapter(
        "mem",
        {"h1": param("hotkey", "Ctrl+Alt+A"), "h2": param("hotkey", "Ctrl+Alt+B")},
        choices={"used": [{"value": "Ctrl+Alt+X", "label": "Fremd-App"}]},
    )
    raw = document(
        setting("h1", "hotkey", options={"conflicts_from": "used", "reserved": {"Alt+F4": "Schließen"}}), setting("h2", "hotkey")
    )
    s = make_session(raw, mem)
    for sequence, owner in (("Ctrl+Alt+B", "h2"), ("Ctrl+Alt+X", "Fremd-App"), ("Alt+F4", "Schließen")):
        s.edit("h1", sequence)
        assert s.state("h1").status is Status.INVALID and owner in s.state("h1").local_error
    s.edit("h1", "Ctrl+Alt+B")
    s.edit("h2", "Ctrl+Alt+A")  # Tausch: kein Konflikt mehr
    assert s.state("h1").status is Status.MODIFIED and s.state("h2").status is Status.MODIFIED
    assert submit(s).ok


def test_secret_handling_end_to_end(make_session):
    mem = adapter(key=param("secret", SecretValue("gespeichert-123"), constraints={"optional": True}))
    s = make_session(document(setting("key", "secret", optional=True)), mem)
    assert s.value("key") is SECRET_SET
    s.edit("key", "neues-geheimnis")
    assert isinstance(s.state("key").draft, SecretValue)
    s.edit("key", "")
    assert not s.dirty  # leer = unverändert
    s.edit("key", "neues-geheimnis")
    assert submit(s).ok and mem.parameters["key"].value.reveal() == "neues-geheimnis"
    assert s.value("key") is SECRET_SET
    s.edit("key", None)
    assert submit(s).ok and mem.parameters["key"].value is None
    text = repr([(e.kind, e.target, e.message, e.data) for e in s.events]) + repr(s.values())
    assert "neues-geheimnis" not in text and "gespeichert-123" not in text


def test_adapter_echoing_credentials_is_redacted(make_session):
    mem = guarded()

    def leak(scope, call):
        raise AdapterUnavailable("Fehler bei Schlüssel mein-schluessel-42")

    mem.hooks["authenticate"] = leak
    s = make_session(protected(), mem)
    unlock(s, key="mein-schluessel-42")
    text = s.auth(ADMIN).message + repr([(e.message, e.data) for e in s.events])
    assert "mein-schluessel-42" not in text and "•••" in text


def test_adapter_delivering_clear_secret_is_masked(make_session):
    class Leaky(SettingsAdapter):
        def describe(self):
            return AdapterDescription({"k": KeyMeta("secret", writable=True)})

        def read(self, keys):
            return [ValueReport(k, effective="klartext-geheim") for k in keys]

    s = make_session(document(setting("k", "secret"), {"id": "i", "type": "info", "source": {"value": "k"}}), Leaky("mem"))
    assert s.value("k") is SECRET_SET
    s.adapters["mem"].emit(ValuesChanged((ValueReport("k", effective="klartext-geheim"),)))
    pump(0.05)
    assert "klartext-geheim" not in repr(s.values()) + repr([(e.message, e.data) for e in s.events])


def test_close_is_immediate_and_ignores_late_answers(make_session):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    gate = mem.hold("write")
    s.edit("a", 8)
    s.submit()
    start = time.monotonic()
    s.close()
    assert time.monotonic() - start < 0.5
    gate.set()
    pump(0.1)
    assert s.state("a").effective == 5


def test_future_based_adapter(make_session):
    from concurrent.futures import ThreadPoolExecutor

    pool = ThreadPoolExecutor(1)

    class Async(SettingsAdapter):
        def read(self, keys):
            return pool.submit(lambda: [ValueReport(k, effective=1) for k in keys])

        def write(self, changes):
            return pool.submit(lambda: [WriteResult(c.key, WriteStatus.APPLIED) for c in changes])

    s = make_session(document(setting("a")), Async("mem"))
    assert s.value("a") == 1
    s.edit("a", 2)
    assert submit(s).ok and s.state("a").effective == 2
    pool.shutdown()


@pytest.mark.parametrize("answer", [None, 5, "text", [None, "x"], object()])
def test_malformed_adapter_answers_are_survived(make_session, answer):
    mem = adapter()
    s = make_session(document(setting("a")), mem)
    for operation in ("write", "read", "describe", "invoke", "authenticate"):
        mem.hooks[operation] = lambda payload, call: answer
    s.edit("a", 8)
    assert submit(s).results["a"].status is WriteStatus.UNKNOWN
    s.reload()
    wait_until(lambda: not s._ops)
    assert s.value("a") == 8


def test_bindings_shared_by_two_elements(make_session):
    s = make_session(document(setting("a"), setting("a2", bind="a")), adapter())
    s.edit("a2", 9)
    assert s.value("a") == 9 and s.state("a") is s.state("a2") and s.state("a") is s._states[Binding("mem", "a")]
    assert submit(s).ok
