"""Echter HTTP-Testserver (eigener Prozess bzw. Thread) und zugehöriger Adapter."""

from __future__ import annotations

import http.client
import json
import socket
import subprocess
import sys
import threading

import pytest

from dynamic_settings_widget import (
    AdapterError,
    AuthStatus,
    OutcomeUnknown,
    PermissionDenied,
    ScopeRef,
    SecretValue,
    SettingsSession,
    Status,
    WriteRequest,
    WriteStatus,
    load_definitions,
)
from dynamic_settings_widget.core.common import SECRET_SET
from dynamic_settings_widget.testlab.dummy import DummyAdapter
from dynamic_settings_widget.testlab.extensions import register_testlab_types
from dynamic_settings_widget.testlab.http_adapter import ConnectionAdapter, HttpTestAdapter, check_loopback
from dynamic_settings_widget.testlab.http_server import DUMMY_CREDENTIALS, TestServer
from dynamic_settings_widget.testlab import http_server

from conftest import pump, wait_until
from test_definitions import DEFS

ADMIN = ScopeRef("http", "admin")
ADMIN_KEY = DUMMY_CREDENTIALS["admin"]["key"]


@pytest.fixture
def server():
    instance = TestServer(0)
    thread = threading.Thread(target=instance.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


def raw_request(server, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    connection.request(method, path, None if body is None else json.dumps(body), headers or {})
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response.status, json.loads(data)


@pytest.fixture
def adapter(server):
    instance = HttpTestAdapter(url=f"{server.url}/api/v1", timeout=2)
    yield instance
    instance.close()


@pytest.fixture
def demo(app, server, adapter, registry):
    register_testlab_types(registry)
    loaded = load_definitions(DEFS / "demo.json", registry=registry, use_env=False)
    memory = DummyAdapter()
    memory.scenario.latency = 0
    session = SettingsSession(loaded.tree, [memory, adapter, ConnectionAdapter(adapter)], operation_timeout=5)
    session.events = []
    session.event_logged.connect(session.events.append)
    session.start()
    wait_until(lambda: session.state("session.timeout").known and session.adapter_status("http")[0] == "online")
    wait_until(lambda: not any(op.kind in ("read", "describe", "choices") for op in session._ops.values()))
    yield session
    session.close()


def submit(session):
    report = session.submit()
    wait_until(lambda: report.finished, timeout=8)
    return report


def unlock(session, element_id="administration.defaults", key=ADMIN_KEY, **extra):
    scope = session.element(element_id).auth.scope
    assert session.authenticate(element_id, {"key": key, **extra})
    wait_until(lambda: session.auth(scope).status is not AuthStatus.CHECKING, timeout=8)
    return session.auth(scope).status


# ------------------------------------------------------------------ Server allein
def test_server_binds_to_loopback_only(server):
    assert server.server_address[0] == "127.0.0.1"
    assert raw_request(server, "GET", "/api/v1/ping")[1]["ok"] is True


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "http://evil.example"}])
def test_server_rejects_foreign_origins(server, headers):
    assert raw_request(server, "GET", "/api/v1/ping", headers=headers)[0] == 403


def test_server_rejects_malformed_requests(server):
    assert raw_request(server, "GET", "/nirgendwo")[0] == 404
    assert raw_request(server, "PATCH", "/api/v1/values", {"changes": "x"})[0] == 400
    assert raw_request(server, "POST", "/control", {"fail": "quatsch"})[0] == 400
    assert raw_request(server, "POST", "/control", {"set": {"gibtsnicht": 1}})[0] == 400


def test_server_enforces_write_permission_without_any_ui(server):
    change = {"changes": [{"key": "defaults.max_sessions", "value": 2}]}
    assert raw_request(server, "PATCH", "/api/v1/values", change)[1]["results"][0]["status"] == "denied"
    forged = {"Authorization": "Bearer gefälscht".encode("ascii", "ignore").decode()}
    assert raw_request(server, "PATCH", "/api/v1/values", change, forged)[1]["results"][0]["status"] == "denied"
    status, body = raw_request(server, "POST", "/api/v1/auth", {"scope": "admin", "credentials": {"key": ADMIN_KEY}})
    token = {"Authorization": f"Bearer {body['token']}"}
    assert raw_request(server, "PATCH", "/api/v1/values", change, token)[1]["results"][0]["status"] == "applied"
    raw_request(server, "DELETE", "/api/v1/auth", {}, token)
    assert raw_request(server, "PATCH", "/api/v1/values", change, token)[1]["results"][0]["status"] == "denied"


def test_server_validates_values(server):
    for key, value in (("session.timeout", 999), ("session.timeout", "30"), ("session.timeout", True), ("session.language", "xx"),
                       ("wake_word.sensitivity", None), ("status.uptime", 1), ("gibtsnicht", 1)):  # fmt: skip
        result = raw_request(server, "PATCH", "/api/v1/values", {"changes": [{"key": key, "value": value}]})[1]["results"][0]
        assert result["status"] in ("rejected", "denied"), key


def test_server_never_returns_secret_values(server):
    text = json.dumps(raw_request(server, "GET", "/api/v1/values")[1]) + json.dumps(raw_request(server, "GET", "/api/v1/metadata")[1])
    assert "dummy-service" not in text


def test_server_script_starts_separately():
    process = subprocess.Popen(
        [sys.executable, "-m", "dynamic_settings_widget.testlab.http_server", "--port", "0", "--quiet"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
    )  # fmt: skip
    try:
        line = process.stdout.readline()
        assert "Testserver bereit: http://127.0.0.1:" in line
        adapter = HttpTestAdapter(url=line.split()[-1] + "/api/v1")
        assert adapter.describe().keys["session.timeout"].writable
    finally:
        process.kill()
        process.communicate(timeout=5)


def test_server_reports_occupied_port():
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        result = subprocess.run(
            [sys.executable, "-m", "dynamic_settings_widget.testlab.http_server", "--port", str(blocker.getsockname()[1])],
            capture_output=True, timeout=20,
        )  # fmt: skip
        assert result.returncode == 1 and "nicht geöffnet".encode() in result.stderr


# ------------------------------------------------------------------ Adapter allein
def test_adapter_reads_metadata_values_and_lists(adapter):
    description = adapter.describe()
    assert description.complete and description.keys["wake_word.sensitivity"].constraints["max"] == 1.0
    reports = {r.key: r for r in adapter.read(["session.timeout", "defaults.service_key", "weg"])}
    assert reports["session.timeout"].effective == 30 and reports["defaults.service_key"].effective is SECRET_SET
    assert not reports["weg"].available
    assert [o.value for o in adapter.choices("languages")] == ["de", "en"]
    with pytest.raises(AdapterError):
        adapter.choices("gibtsnicht")


@pytest.mark.parametrize("mode", ["http500", "drop_before", "drop_after", "malformed"])
def test_adapter_distinguishes_unknown_outcome(adapter, server, mode):
    adapter.control(fail=mode, count=1)
    with pytest.raises(OutcomeUnknown):
        adapter.write([WriteRequest("session.timeout", 40)])
    executed = server.state.parameters["session.timeout"]["value"] == 40
    assert executed is (mode in ("drop_after", "malformed"))


def test_adapter_only_speaks_to_loopback():
    for url in ("http://example.org/api", "https://127.0.0.1/", "http://192.168.0.1:80/", "ftp://localhost"):
        with pytest.raises(AdapterError):
            check_loopback(url)


def test_adapter_discards_token_after_target_change(adapter, server):
    assert adapter.authenticate("admin", {"key": SecretValue(ADMIN_KEY)}).granted
    assert adapter._active_tokens(adapter._target)
    adapter.set_target(f"{server.url}/api/v1")
    assert adapter.write([WriteRequest("defaults.max_sessions", 2)])[0].status is WriteStatus.DENIED


def test_adapter_late_token_after_revoke_is_returned(adapter, server):
    adapter.control(auth_latency_ms=300)
    results = []
    thread = threading.Thread(target=lambda: results.append(adapter.authenticate("admin", {"key": SecretValue(ADMIN_KEY)})))
    thread.start()
    pump(0.1)
    adapter.revoke("admin")
    thread.join(5)
    assert not results[0].granted and not server.state.tokens


def test_adapter_wrong_credentials(adapter):
    assert not adapter.authenticate("admin", {"key": SecretValue("falsch")}).granted
    assert not adapter.authenticate("gibtsnicht", {"key": SecretValue(ADMIN_KEY)}).granted
    assert not adapter.invoke("factory_reset", {}).ok
    with pytest.raises(PermissionDenied):
        adapter._ok("POST", "/actions/factory_reset", {})


# ------------------------------------------------------------------ Sitzung + Server
def test_write_roundtrip(demo, server):
    demo.edit("session.timeout", 45)
    assert submit(demo).ok and server.state.parameters["session.timeout"]["value"] == 45
    assert demo.state("session.timeout").status is Status.CLEAN


def test_pending_until_activation(demo, server):
    demo.edit("wake_word.sensitivity", 0.8)
    report = submit(demo)
    state = demo.state("wake_word.sensitivity")
    assert report.ok and state.status is Status.PENDING and (state.display, state.effective) == (0.8, 0.5)
    demo.trigger("session.activate")
    wait_until(lambda: state.status is Status.CLEAN)
    assert state.effective == 0.8
    # unmittelbar folgende Aktivierung überholt die Schreibantwort nicht dauerhaft
    for value in (0.1, 0.2, 0.3):
        demo.edit("wake_word.sensitivity", value)
        report = demo.submit()
        wait_until(lambda: server.state.parameters["wake_word.sensitivity"].get("requested") == value or report.finished)
        with server.state.lock:
            server.state.activate()
        wait_until(lambda: report.finished and state.status is Status.CLEAN and state.effective == value)


def test_metadata_limits_apply_locally(demo):
    c = demo.constraints(demo.element("session.timeout"))
    assert (c.min, c.max, c.unit) == (5, 120, "s")  # lokal 1–600, Server strenger
    demo.edit("session.timeout", 300)
    assert demo.submit().invalid == ["session.timeout"]
    vad = demo.constraints(demo.element("defaults.vad_threshold"))
    assert (vad.min, vad.max) == (0.1, 0.9)


def test_authentication_write_and_revocation(demo, server):
    assert demo.access("defaults.max_sessions").locked
    assert unlock(demo, key="falsch") is AuthStatus.FAILED
    assert unlock(demo) is AuthStatus.GRANTED
    demo.edit("defaults.max_sessions", 8)
    assert submit(demo).ok and server.state.parameters["defaults.max_sessions"]["value"] == 8
    demo.adapters["http"].control(revoke="admin")
    wait_until(lambda: demo.access("defaults.max_sessions").locked)
    assert "entzogen" in demo.auth(ADMIN).message


def test_server_side_denial_relocks(demo, server):
    unlock(demo)
    with server.state.lock:
        server.state.tokens.clear()  # ohne Meldung
    demo.edit("defaults.max_sessions", 9)
    report = submit(demo)
    assert report.results["defaults.max_sessions"].status is WriteStatus.DENIED
    assert demo.access("defaults.max_sessions").locked and server.state.parameters["defaults.max_sessions"]["value"] == 4


def test_nested_protection_over_http(demo, server):
    assert not demo.authenticate("administration.danger", {"user": "demo", "key": DUMMY_CREDENTIALS["superadmin"]["key"]})
    unlock(demo)
    assert demo.access("danger.factory_reset").locked
    assert unlock(demo, "administration.danger", DUMMY_CREDENTIALS["superadmin"]["key"], user="demo") is AuthStatus.GRANTED
    demo.edit("danger.maintenance", True)
    assert submit(demo).ok
    demo.trigger("danger.factory_reset")
    wait_until(lambda: demo.state("danger.maintenance").effective is False)
    demo.lock(ADMIN)
    assert demo.access("danger.maintenance").locked
    wait_until(lambda: "admin" not in server.state.tokens.values())


def test_late_http_auth_does_not_unlock(demo, server):
    demo.adapters["http"].control(auth_latency_ms=400)
    demo.authenticate("administration.defaults", {"key": ADMIN_KEY})
    pump(0.1)
    demo.lock(ADMIN, "Schlüssel geändert")
    pump(0.7)
    assert demo.access("defaults.max_sessions").locked and not server.state.tokens


def test_external_permission_over_http(demo):
    assert demo.access("operator.notice").locked
    demo.adapters["http"].control(operator=True)
    wait_until(lambda: demo.access("operator.notice").editable)
    demo.edit("operator.notice", "neu")
    assert submit(demo).ok
    demo.adapters["http"].control(operator=False)
    wait_until(lambda: demo.access("operator.notice").locked)


def test_new_server_parameter_and_unsupported_type(demo):
    ids = {c.id for c in demo.element("server.catch_all").children}
    assert {"auto.http.extra.beam_size", "auto.http.extra.matrix", "auto.http.extra.admin_limit"} <= ids
    assert demo.access("auto.http.extra.admin_limit").locked
    assert demo.element("auto.http.extra.matrix").family == "info"
    demo.adapters["http"].control(add_parameter={"key": "extra.neu", "type": "float", "value": 0.25, "constraints": {"max": 1}})
    wait_until(lambda: "auto.http.extra.neu" in demo.tree.by_id and demo.state("auto.http.extra.neu").known)
    demo.edit("auto.http.extra.neu", 0.5)
    assert submit(demo).ok
    unlock(demo)
    assert demo.access("auto.http.extra.admin_limit").editable


def test_dynamic_list_change_is_pushed(demo):
    demo.adapters["http"].control(list={"name": "languages", "options": [{"value": "de", "label": "D"}, {"value": "es", "label": "S"}]})
    wait_until(lambda: [o.value for o in demo.constraints(demo.element("session.language")).choices] == ["de", "es"])
    demo.edit("session.language", "es")
    assert submit(demo).ok


def test_external_change_is_pushed_and_conflicts(demo, server):
    demo.edit("session.timeout", 50)
    demo.adapters["http"].control(set={"session.timeout": 77})
    wait_until(lambda: demo.state("session.timeout").effective == 77)
    assert demo.value("session.timeout") == 50
    assert submit(demo).results["session.timeout"].status is WriteStatus.CONFLICT
    assert server.state.parameters["session.timeout"]["value"] == 77


@pytest.mark.parametrize(
    ("mode", "final", "value"),
    [
        ("http500", Status.UNKNOWN, 30),
        ("drop_before", Status.UNKNOWN, 30),
        ("drop_after", Status.CLEAN, 44),
        ("malformed", Status.CLEAN, 44),
    ],
)
def test_http_failures_end_in_truthful_state(demo, server, mode, final, value):
    demo.adapters["http"].control(fail=mode, count=1)
    demo.edit("session.timeout", 44)
    report = submit(demo)
    assert report.results["session.timeout"].status is WriteStatus.UNKNOWN and not report.ok
    state = demo.state("session.timeout")
    wait_until(lambda: not any(op.kind == "read" for op in demo._ops.values()))
    wait_until(lambda: state.status is final)
    assert state.effective == value == server.state.parameters["session.timeout"]["value"]
    if final is Status.UNKNOWN:
        assert submit(demo).ok  # bewusster neuer Versuch


def test_timeout_does_not_block_and_is_unknown(demo, server):
    demo.adapters["http"].timeout = 0.4
    demo.adapters["http"].control(fail="timeout", count=1)
    demo.edit("session.timeout", 44)
    report = demo.submit()
    ticks = 0
    for _ in range(20):
        pump(0.01)
        ticks += 1
    assert ticks == 20 and demo.busy
    wait_until(lambda: report.finished)
    assert report.results["session.timeout"].status is WriteStatus.UNKNOWN


def test_rejection_by_server(demo):
    demo.adapters["http"].control(fail="reject")
    demo.edit("session.timeout", 44)
    assert submit(demo).results["session.timeout"].status is WriteStatus.REJECTED
    assert demo.state("session.timeout").status is Status.REJECTED


def test_mixed_submit_with_memory_and_failing_http(demo):
    demo.adapters["http"].control(fail="http500", count=1)
    demo.edit("clipboard.delay", 500)
    demo.edit("session.timeout", 44)
    report = submit(demo)
    assert report.results["clipboard.delay"].status is WriteStatus.APPLIED
    assert report.results["session.timeout"].status is WriteStatus.UNKNOWN


def test_restarted_server_instance_locks_and_reloads(demo, server):
    unlock(demo)
    demo.edit("session.timeout", 50)
    submit(demo)
    demo.adapters["http"].control(new_instance=True)
    wait_until(lambda: demo.auth(ADMIN).status is AuthStatus.LOCKED)
    wait_until(lambda: demo.state("session.timeout").effective == 30)
    assert demo.access("defaults.max_sessions").locked


def test_server_down_and_back(app, registry):
    register_testlab_types(registry)
    first = TestServer(0)
    port = first.port
    threading.Thread(target=first.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    loaded = load_definitions(DEFS / "demo.json", registry=registry, use_env=False)
    adapter = HttpTestAdapter(url=f"http://127.0.0.1:{port}/api/v1", timeout=1)
    memory = DummyAdapter()
    memory.scenario.latency = 0
    session = SettingsSession(loaded.tree, [memory, adapter, ConnectionAdapter(adapter)], operation_timeout=5)
    session.start()
    try:
        wait_until(lambda: session.state("session.timeout").known)
        first.shutdown()
        first.server_close()
        wait_until(lambda: session.adapter_status("http")[0] == "offline", timeout=10)
        assert not session.access("session.language").enabled  # Abhängigkeit vom Adapterzustand
        assert session.access("clipboard.delay").editable  # andere Adapter unberührt
        second = TestServer(port)
        threading.Thread(target=second.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        wait_until(lambda: session.adapter_status("http")[0] == "online", timeout=10)
        wait_until(lambda: session.access("session.language").editable, timeout=10)
        second.shutdown()
        second.server_close()
    finally:
        session.close()


def test_start_without_server_then_start(app, registry):
    register_testlab_types(registry)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    loaded = load_definitions(DEFS / "demo.json", registry=registry, use_env=False)
    adapter = HttpTestAdapter(url=f"http://127.0.0.1:{port}/api/v1", timeout=1)
    memory = DummyAdapter()
    memory.scenario.latency = 0
    session = SettingsSession(loaded.tree, [memory, adapter, ConnectionAdapter(adapter)])
    session.start()
    try:
        wait_until(lambda: session.state("session.timeout").status is Status.UNAVAILABLE, timeout=10)
        server = TestServer(port)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        wait_until(lambda: session.state("session.timeout").status is Status.CLEAN, timeout=10)
        wait_until(lambda: "auto.http.extra.beam_size" in session.tree.by_id, timeout=10)
        server.shutdown()
        server.server_close()
    finally:
        session.close()


def test_connection_editor_against_real_servers(demo, server):
    second = TestServer(0)
    threading.Thread(target=second.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        unlock(demo)
        second.state.parameters["session.timeout"]["value"] = 99
        value = {"address": second.url, "endpoint": "/api/v1"}
        results = []
        demo.run_element_action("server.connection", "test", {**value, "url": second.url + "/api/v1"}, results.append)
        wait_until(lambda: results)
        assert results[0].ok and demo.adapters["http"].url == f"{server.url}/api/v1"
        assert demo.auth(ADMIN).status is AuthStatus.GRANTED
        demo.run_element_action("server.connection", "test", {**value, "url": second.url + "/api/missing"}, results.append)
        wait_until(lambda: len(results) == 2)
        assert not results[1].ok
        # Fehlgeschlagene Übernahme lässt die bestehende Verbindung bestehen.
        demo.edit("server.connection", {"address": second.url, "endpoint": "/api/missing"})
        demo.submit_explicit("server.connection")
        wait_until(lambda: demo.state("server.connection").status is Status.REJECTED)
        assert demo.adapters["http"].url == f"{server.url}/api/v1"
        demo.edit("server.connection", value)
        demo.submit_explicit("server.connection")
        wait_until(lambda: demo.state("server.connection").status is Status.CLEAN)
        wait_until(lambda: demo.state("session.timeout").effective == 99)
        assert demo.auth(ADMIN).status is AuthStatus.LOCKED  # Kontextwechsel hebt Freigaben auf
        demo.edit("session.timeout", 60)
        assert submit(demo).ok and second.state.parameters["session.timeout"]["value"] == 60
        assert server.state.parameters["session.timeout"]["value"] == 30
    finally:
        second.shutdown()
        second.server_close()


def test_no_credentials_in_events_or_values(demo, server):
    unlock(demo, key="ganz-falscher-schluessel")
    unlock(demo)
    demo.edit("defaults.service_key", "neuer-dienstschluessel-77")
    assert submit(demo).ok and server.state.parameters["defaults.service_key"]["value"] == "neuer-dienstschluessel-77"
    tokens = list(server.state.tokens)
    text = repr([(e.kind, e.target, e.message, e.data) for e in demo.events]) + json.dumps(demo.values(), default=str)
    for secret in ("ganz-falscher-schluessel", ADMIN_KEY, "neuer-dienstschluessel-77", *tokens):
        assert secret not in text


def test_server_log_contains_no_secrets(capsys):
    instance = TestServer(0, verbose=True)
    threading.Thread(target=instance.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    raw_request(instance, "POST", "/api/v1/auth?key=geheim-im-pfad", {"scope": "admin", "credentials": {"key": "geheim-im-body"}})
    instance.shutdown()
    instance.server_close()
    err = capsys.readouterr().err
    assert "/api/v1/auth" in err and "geheim" not in err


def test_close_does_not_wait_for_hanging_request(demo):
    demo.adapters["http"].control(fail="timeout", count=1)
    demo.edit("session.timeout", 44)
    demo.submit()
    pump(0.1)
    import time

    start = time.monotonic()
    demo.close()
    assert time.monotonic() - start < 0.5


def test_module_has_no_third_party_imports():
    source = open(http_server.__file__, encoding="utf-8").read()
    assert "PySide6" not in source and "requests" not in source.replace("anfragen", "")


def test_new_instance_detected_by_control_request_keeps_target(adapter):
    adapter.describe()
    url = adapter.url
    adapter.control(new_instance=True)
    assert adapter.url == url and adapter.read(["session.timeout"])[0].effective == 30
