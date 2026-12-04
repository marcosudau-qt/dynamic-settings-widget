"""R02: Erstreports und Batchechos mit ausschließlich synthetischen Geheimwerten."""

import json
import logging

import pytest

from dynamic_settings_widget import (
    SECRET_SET, UNSET, AdapterDescription, AdapterUnavailable, KeyMeta, SecretValue, SettingsView,
    ValueReport, ValuesChanged, WriteResult, WriteStatus,
)
from dynamic_settings_widget.core.common import REDACTED, WITHHELD
from dynamic_settings_widget.testlab.app import MonitorWidget
from dynamic_settings_widget.ui.row import DetailPopup

from conftest import GatedAdapter, document, param, setting, wait_until


def echo(*values):
    return "Echo<" + "><".join(values) + ">"


@pytest.mark.parametrize("secret", ("Q", "ZX", "dummy-lange-r02-471"))
@pytest.mark.parametrize("channel", ("read", "event", "write"))
def test_first_secret_report_scrubs_entire_batch(make_session, registry, caplog, secret, channel):
    caplog.set_level(logging.DEBUG, logger="dynamic_settings_widget")
    requested = "dummy-r02-wunsch-387"
    default = "dummy-r02-standard-541"
    unsafe = echo(secret, requested, default)
    # Der normale Parameter kommt vor dem Geheimparameter und spiegelt dessen Felder.
    reports = (
        ValueReport("number", effective=2, message=unsafe, effective_from=unsafe),
        ValueReport("vault", effective=secret, requested=SecretValue(requested),
                    default=default, message=unsafe, effective_from=unsafe),
    )
    adapter = GatedAdapter("mem", {"number": param("int", 1),
                                  "vault": param("secret", None, constraints={"optional": True})})
    raw = document(setting("number"), setting("vault", "secret", optional=True))
    if channel == "read":
        adapter.hooks["read"] = lambda keys, call: reports
    session = make_session(raw, adapter, start=False)
    monitor = MonitorWidget()
    session.event_logged.connect(monitor.add)
    notifications = []
    session.state_changed.connect(lambda key: notifications.append(repr(session.state(key))))
    session.start()
    wait_until(lambda: session.state("vault").known)
    results = None
    if channel == "event":
        adapter.emit(ValuesChanged(reports))
    if channel == "write":
        adapter.hooks["write"] = lambda changes, call: (
            WriteResult("number", WriteStatus.REJECTED, unsafe, reports[0]),
            WriteResult("vault", WriteStatus.PENDING, unsafe, reports[1]),
        )
        assert session.edit("number", 3)
        assert session.edit("vault", "submitted-dummy-value")
        result = session.submit()
        wait_until(lambda: result.finished)
        results = result.results
        for entry in results.values():
            assert entry.message == (WITHHELD if len(secret) <= 2 else echo(REDACTED, REDACTED, REDACTED))
            assert entry.report is not None
        assert results["vault"].report.default is UNSET and results["vault"].report.requested is SECRET_SET
    wait_until(lambda: session.state("vault").effective is SECRET_SET)
    state = session.state("vault")
    assert state.requested is UNSET and state.server_default is UNSET  # Beide Markierungen gelten als gleich.
    expected = WITHHELD if len(secret) <= 2 else echo(REDACTED, REDACTED, REDACTED)
    for key in ("number", "vault"):
        assert session.state(key).message == expected
        assert session.state(key).effective_from == expected
    view = SettingsView(session, registry)
    details = DetailPopup(view.widgets["vault"])
    assert details.texts["Wirksam"] == "gesetzt" and details.texts["Wirksamkeit"] == expected
    # Nachdem die Werte verworfen sind, bleiben auch spätere Fehlerantworten bereinigt.
    def failure(keys, call):
        raise AdapterUnavailable(unsafe)

    adapter.hooks["read"] = failure
    session._read("mem")
    wait_until(lambda: session.adapter_status("mem")[0] == "offline")
    monitor.json.setPlainText(json.dumps(session.values(), ensure_ascii=False))
    monitor.diagnostics.setPlainText(repr(session.diagnostics))
    visible = "\n".join((repr(notifications), repr(details.texts), monitor.text(), caplog.text,
                         repr(session.adapter_status("mem")), repr(results)))
    assert f"<{secret}>" not in visible
    assert requested not in visible and default not in visible


@pytest.mark.parametrize("reported, expected", ((None, None), ("", None), (SecretValue(""), None),
                                                (SECRET_SET, SECRET_SET), (UNSET, UNSET)))
def test_secret_report_sentinel_and_null_semantics(make_session, reported, expected):
    session = make_session(document(), start=False)
    from dynamic_settings_widget.core.state import ValueState

    cleaned = session._sanitize(ValueState(datatype="secret"), ValueReport(
        "vault", effective=reported, requested=reported, default="dummy-zu-verwerfen",
        message=echo("dummy-zu-verwerfen"),
    ))
    assert cleaned.effective is expected and cleaned.requested is expected and cleaned.default is UNSET
    assert cleaned.message == echo(REDACTED)


@pytest.mark.parametrize("field", ("effective", "requested", "default"))
@pytest.mark.parametrize("dummy", ("Q", "ZX", "r02-dummy-lang-863"))
def test_sanitize_discovers_each_secret_field_before_messages(make_session, field, dummy):
    from dynamic_settings_widget.core.state import ValueState

    session = make_session(document(), start=False)
    cleaned = session._sanitize(ValueState(datatype="secret"), ValueReport(
        "vault", message=echo(dummy), effective_from=echo(dummy), **{field: dummy},
    ))
    assert cleaned.message == cleaned.effective_from == (WITHHELD if len(dummy) < 3 else echo(REDACTED))
    assert getattr(cleaned, field) is (UNSET if field == "default" else SECRET_SET)


def test_adapter_description_discards_secret_default_before_related_text(make_session):
    dummy = "r02-dummy-metadaten-951"
    adapter = GatedAdapter("mem", {"vault": param("secret", None), "number": param("int", 1)})
    adapter.hooks["describe"] = lambda scope, call: AdapterDescription({
        "number": KeyMeta("int", effect=echo(dummy)),
        "vault": KeyMeta("secret", default=SecretValue(dummy), description=echo(dummy)),
    })
    session = make_session(document(setting("number"), setting("vault", "secret")), adapter)
    metas = {binding.key: meta for binding, meta in session._meta.items()}
    assert metas["vault"].default is UNSET
    assert metas["vault"].description == metas["number"].effect == echo(REDACTED)
    assert session.state("vault").server_default is UNSET
