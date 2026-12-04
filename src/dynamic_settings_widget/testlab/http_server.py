"""Einfacher lokaler HTTP-Testserver (nur Standardbibliothek, nur Loopback).

Start::

    python -m dynamic_settings_widget.testlab.http_server --port 8765

Das Protokoll dient ausschließlich dem TestLab. Schlüssel sind Dummy-Werte,
alle Daten liegen im Speicher. Der Server prüft Schreibrechte selbst.
"""

from __future__ import annotations

import argparse
import json
import math
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

DEFAULT_PORT = 8765
API = "/api/v1"
NEXT = "ab der nächsten Aktivierung"

#: Dummy-Zugangsdaten – nur für das TestLab, ohne Wirkung außerhalb.
DUMMY_CREDENTIALS: dict[str, dict[str, str]] = {
    "admin": {"key": "dummy-admin"},
    "superadmin": {"user": "demo", "key": "dummy-super"},
}

FAIL_MODES = ("none", "http500", "drop_before", "drop_after", "malformed", "reject", "timeout")


def _param(type_: str, value: Any, **extra: Any) -> dict[str, Any]:
    data = {"type": type_, "value": value, "revision": 1, "writable": True, "constraints": {}}
    data.update(extra)
    return data


def initial_parameters() -> dict[str, dict[str, Any]]:
    return {
        "server.display_name": _param("string", "Lokaler Testserver", constraints={"min_length": 1, "max_length": 40}),
        "session.language": _param("choice", "de", choices_list="languages", default="de"),
        "session.model": _param("choice", "small", choices_list="models", effect=NEXT, deferred=True),
        "session.timeout": _param("int", 30, constraints={"min": 5, "max": 120, "unit": "s"}, default=30),
        "wake_word.enabled": _param("bool", True),
        "wake_word.sensitivity": _param(
            "float", 0.5, constraints={"min": 0.0, "max": 1.0, "step": 0.05}, default=0.5, effect=NEXT, deferred=True
        ),
        "wake_word.words": _param("multi_choice", ["hallo"], choices_list="wake_words"),
        "defaults.vad_threshold": _param(
            "float", 0.6, constraints={"min": 0.1, "max": 0.9}, default=0.6, permission="admin"
        ),
        "defaults.noise_suppression": _param(
            "choice", "standard", constraints={"choices": ["off", "standard", "high"]}, permission="admin"
        ),
        "defaults.max_sessions": _param("int", 4, constraints={"min": 1, "max": 16}, default=4, permission="admin"),
        "defaults.service_key": _param("secret", "dummy-service", constraints={"optional": True}, permission="admin"),
        "danger.maintenance": _param("bool", False, permission="superadmin"),
        "operator.notice": _param("string", "Keine Meldung", permission="operator"),
        "status.uptime": _param("int", 0, writable=False, constraints={"unit": "s"}, label="Laufzeit"),
        # Ohne lokale Darstellung → Auffanggruppe
        "extra.beam_size": _param("int", 5, constraints={"min": 1, "max": 10}, label="Beam Size",
                                  description="Nur vom Server beschrieben"),  # fmt: skip
        "extra.read_only_info": _param("string", "Build 2026-11", writable=False, label="Build"),
        "extra.matrix": _param("matrix", [[1, 0], [0, 1]], label="Mischmatrix"),
        "extra.admin_limit": _param("int", 10, constraints={"min": 0, "max": 100}, permission="admin", label="Admin-Limit"),
    }


class ServerState:
    """Gesamter Zustand des Testservers, durch ein Lock geschützt."""

    def __init__(self) -> None:
        self.lock = threading.Condition()
        self.instance = secrets.token_hex(4)
        self.started = time.monotonic()
        self.parameters = initial_parameters()
        self.lists: dict[str, list[Any]] = {
            "languages": [{"value": "de", "label": "Deutsch"}, {"value": "en", "label": "Englisch"}],
            "models": [{"value": "small", "label": "Klein"}, {"value": "large", "label": "Groß"}],
            "wake_words": [{"value": "hallo", "label": "Hallo"}, {"value": "computer", "label": "Computer"}],
        }
        self.tokens: dict[str, str] = {}
        self.operator = False
        self.sequence = 0
        self.events: list[dict[str, Any]] = []
        self.latency = 0.0
        self.auth_latency = 0.0
        self.fail = "none"
        self.fail_count = 0

    # -- Ereignisse --
    def event(self, kind: str, **data: Any) -> None:
        self.sequence += 1
        self.events.append({"sequence": self.sequence, "type": kind, **data})
        del self.events[:-200]
        self.lock.notify_all()

    # -- Darstellung --
    def report(self, key: str) -> dict[str, Any]:
        p = self.parameters[key]
        secret = p["type"] == "secret"
        value = p["value"]
        if key == "status.uptime":
            value = int(time.monotonic() - self.started)
        out: dict[str, Any] = {"revision": p["revision"], "sequence": self.sequence}
        out["effective"] = {"secret_set": bool(value)} if secret else value
        if "requested" in p:
            out["requested"] = {"secret_set": True} if secret else p["requested"]
            out["effective_from"] = p.get("effect", "")
        return out

    def metadata(self) -> dict[str, Any]:
        fields = ("type", "writable", "permission", "constraints", "choices_list", "default", "effect", "label", "description")
        return {
            "instance": self.instance,
            "parameters": {k: {f: p[f] for f in fields if f in p} for k, p in self.parameters.items()},
            "permissions": {"operator": self.operator},
        }

    # -- Prüfung --
    def granted(self, tokens: list[str]) -> set[str]:
        scopes = {self.tokens[t] for t in tokens if t in self.tokens}
        if self.operator:
            scopes.add("operator")
        return scopes

    def problem(self, p: dict[str, Any], value: Any) -> str | None:
        c, kind = p.get("constraints", {}), p["type"]
        if value is None:
            return None if c.get("optional") else "Wert erforderlich"
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        ok = {
            "bool": isinstance(value, bool),
            "int": isinstance(value, int) and not isinstance(value, bool),
            "float": number and math.isfinite(value) if number else False,
            "string": isinstance(value, str),
            "secret": isinstance(value, str),
            "choice": isinstance(value, (str, int, float, bool)),
            "multi_choice": isinstance(value, list),
        }.get(kind, False)
        if not ok:
            return f"Wert passt nicht zum Typ {kind}"
        if "min" in c and value < c["min"]:
            return f"Minimum {c['min']} unterschritten"
        if "max" in c and value > c["max"]:
            return f"Maximum {c['max']} überschritten"
        if "min_length" in c and len(value) < c["min_length"]:
            return "Eingabe zu kurz"
        if "max_length" in c and len(value) > c["max_length"]:
            return "Eingabe zu lang"
        allowed = c.get("choices")
        if allowed is None and "choices_list" in p:
            allowed = [o["value"] for o in self.lists[p["choices_list"]]]
        if allowed is not None:
            for item in value if isinstance(value, list) else [value]:
                if item not in allowed:
                    return f"{item!r} ist nicht erlaubt"
        return None

    def write(self, change: dict[str, Any], scopes: set[str]) -> dict[str, Any]:
        key = change.get("key")
        p = self.parameters.get(key)
        if p is None:
            return {"key": key, "status": "rejected", "message": "Unbekannter Parameter"}
        if not p["writable"]:
            return {"key": key, "status": "denied", "message": "Schreibgeschützt"}
        if p.get("permission") and p["permission"] not in scopes:
            return {"key": key, "status": "denied", "message": f"Berechtigung „{p['permission']}“ fehlt"}
        if self.fail == "reject":
            return {"key": key, "status": "rejected", "message": "Simulierte Ablehnung", "report": self.report(key)}
        if problem := self.problem(p, change.get("value")):
            return {"key": key, "status": "rejected", "message": problem, "report": self.report(key)}
        base = change.get("base_revision")
        if base is not None and base != p["revision"]:
            return {"key": key, "status": "conflict", "message": "Zwischenzeitlich extern geändert", "report": self.report(key)}
        p["revision"] += 1
        if p.get("deferred") and change["value"] != p["value"]:
            p["requested"] = change["value"]
            status, message = "pending", p.get("effect", "")
        else:
            p.pop("requested", None)
            p["value"] = change["value"]
            status, message = "applied", ""
        self.event("values", keys=[key])
        return {"key": key, "status": status, "message": message, "report": self.report(key)}

    def activate(self) -> int:
        keys = [k for k, p in self.parameters.items() if "requested" in p]
        for key in keys:
            self.parameters[key]["value"] = self.parameters[key].pop("requested")
        if keys:
            self.event("values", keys=keys)
        return len(keys)

    # -- Steuerung durch das TestLab --
    def control(self, body: dict[str, Any]) -> dict[str, Any]:
        if "latency_ms" in body:
            self.latency = max(0.0, min(30_000, float(body["latency_ms"]))) / 1000
        if "auth_latency_ms" in body:
            self.auth_latency = max(0.0, min(30_000, float(body["auth_latency_ms"]))) / 1000
        if "fail" in body:
            if body["fail"] not in FAIL_MODES:
                raise ValueError("Unbekannter Fehlermodus")
            self.fail = body["fail"]
            self.fail_count = int(body.get("count", 0))  # 0 = dauerhaft
        if "revoke" in body:
            scope = body["revoke"]
            self.tokens = {t: s for t, s in self.tokens.items() if s != scope}
            if scope == "operator":
                self.operator = False
            self.event("permission", scope=scope, granted=False, reason="Vom Server entzogen")
        if "operator" in body:
            self.operator = bool(body["operator"])
            self.event("permission", scope="operator", granted=self.operator, reason="Rolle geändert")
        if "set" in body:
            for key, value in body["set"].items():
                p = self.parameters[key]
                p["value"] = value
                p.pop("requested", None)
                p["revision"] += 1
            self.event("values", keys=list(body["set"]))
        if "add_parameter" in body:
            spec = dict(body["add_parameter"])
            key = spec.pop("key")
            self.parameters[key] = _param(spec.pop("type"), spec.pop("value"), **spec)
            self.event("metadata")
        if "list" in body:
            name = body["list"]["name"]
            self.lists[name] = body["list"]["options"]
            self.event("choices", list=name)
        if body.get("activate"):
            self.activate()
        if body.get("new_instance"):
            self.instance = secrets.token_hex(4)
            self.tokens.clear()
            self.operator = False
            self.parameters = initial_parameters()
            self.events.clear()
            self.sequence = 0
            self.lock.notify_all()
        return {"ok": True, "instance": self.instance}

    def take_failure(self) -> str:
        mode = self.fail
        if mode not in ("none", "reject") and self.fail_count > 0:
            self.fail_count -= 1
            if self.fail_count == 0:
                self.fail = "none"
        return mode


class Handler(BaseHTTPRequestHandler):
    server_version = "DynamicSettingsTestServer/1"
    protocol_version = "HTTP/1.1"
    state: ServerState

    # -- Grundgerüst --
    def log_message(self, format: str, *args: Any) -> None:
        # Nur Methode, Pfad und Status – nie Köpfe oder Inhalte.
        if getattr(self.server, "verbose", False):
            sys.stderr.write(f"{self.command} {urlsplit(self.path).path} → {args[1] if len(args) > 1 else ''}\n")

    def _allowed(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost") and self.headers.get("Origin") is None

    def _send(self, status: int, body: Any) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Test-Instance", self.state.instance)
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise ValueError("Anfrage zu groß")
        body = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(body, dict):
            raise ValueError("JSON-Objekt erwartet")
        return body

    def _tokens(self) -> list[str]:
        value = self.headers.get("Authorization", "")
        return value.removeprefix("Bearer ").split(",") if value.startswith("Bearer ") else []

    def _drop(self) -> None:
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _dispatch(self) -> None:
        if not self._allowed():
            self.close_connection = True
            self._send(403, {"error": "Nur lokale Zugriffe"})
            return
        parts = urlsplit(self.path)
        try:
            body = self._body() if self.command != "GET" else {}
        except ValueError as exc:
            self._send(400, {"error": str(exc)})
            return
        if parts.path == "/control" and self.command == "POST":
            try:
                with self.state.lock:
                    result = self.state.control(body)
                self._send(200, result)
            except (KeyError, TypeError, ValueError) as exc:
                self._send(400, {"error": f"Ungültige Steueranweisung: {exc}"})
            return
        if not parts.path.startswith(API + "/"):
            self._send(404, {"error": "Unbekannter Endpunkt"})
            return
        path = parts.path[len(API) :]
        if path == "/events" and self.command == "GET":
            self._events(parts.query)
            return
        with self.state.lock:
            latency, failure = self.state.latency, self.state.take_failure()
        if latency:
            time.sleep(latency)
        if failure == "timeout":
            time.sleep(6)
            self._drop()
            return
        if failure == "drop_before":
            self._drop()
            return
        if failure == "http500":
            self._send(500, {"error": "Simulierter Serverfehler"})
            return
        status, result = self._route(path, body)
        if failure == "drop_after":
            self._drop()
        elif failure == "malformed":
            data = b"{kein json"
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._send(status, result)

    def do_GET(self) -> None:
        self._dispatch()

    do_POST = do_PATCH = do_DELETE = do_GET

    # -- Endpunkte --
    def _route(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        state, method = self.state, self.command
        if path == "/auth" and method == "POST" and state.auth_latency:
            time.sleep(state.auth_latency)
        with state.lock:
            if path == "/ping" and method == "GET":
                return 200, {"ok": True, "name": state.parameters["server.display_name"]["value"]}
            if path == "/metadata" and method == "GET":
                return 200, state.metadata()
            if path == "/values" and method == "GET":
                return 200, {"values": {k: state.report(k) for k in state.parameters}}
            if path == "/values" and method == "PATCH":
                changes = body.get("changes")
                if not isinstance(changes, list) or not all(isinstance(c, dict) for c in changes):
                    return 400, {"error": "„changes“ erwartet"}
                scopes = state.granted(self._tokens())
                return 200, {"results": [state.write(c, scopes) for c in changes]}
            if path.startswith("/lists/") and method == "GET":
                name = path.removeprefix("/lists/")
                return (200, {"options": state.lists[name]}) if name in state.lists else (404, {"error": "Unbekannte Liste"})
            if path == "/auth" and method == "POST":
                expected = DUMMY_CREDENTIALS.get(str(body.get("scope")))
                if expected is None or body.get("credentials") != expected:
                    return 403, {"error": "Zugangsdaten nicht akzeptiert"}
                token = secrets.token_urlsafe(16)
                state.tokens[token] = body["scope"]
                return 200, {"token": token}
            if path == "/auth" and method == "DELETE":
                for token in self._tokens():
                    state.tokens.pop(token, None)
                return 200, {"ok": True}
            if path.startswith("/actions/") and method == "POST":
                return self._action(path.removeprefix("/actions/"))
        return 404, {"error": "Unbekannter Endpunkt"}

    def _action(self, name: str) -> tuple[int, Any]:
        state = self.state
        scopes = state.granted(self._tokens())
        if name == "activate":
            return 200, {"ok": True, "message": f"Aktivierung: {state.activate()} Werte wirksam"}
        if name == "restart_session":
            return 200, {"ok": True, "message": "Sitzung neu gestartet (simuliert)"}
        if name == "factory_reset":
            if not {"admin", "superadmin"} <= scopes:
                return 403, {"error": "Berechtigungen „admin“ und „superadmin“ erforderlich"}
            state.parameters = initial_parameters()
            # Neue Revisionen: Der Reset ist eine Fremdänderung, keine ältere Meldung.
            for parameter in state.parameters.values():
                parameter["revision"] = state.sequence + 2
            state.event("values", keys=list(state.parameters))
            return 200, {"ok": True, "message": "Auf Werkseinstellungen zurückgesetzt (simuliert)"}
        return 404, {"error": f"Unbekannte Aktion {name}"}

    def _events(self, query: str) -> None:
        state = self.state
        params = parse_qs(query)
        since = int(params.get("since", ["0"])[0])
        deadline = time.monotonic() + min(10.0, float(params.get("wait", ["5"])[0]))
        instance = state.instance
        with state.lock:
            while state.sequence <= since and state.instance == instance and time.monotonic() < deadline:
                state.lock.wait(max(0.05, deadline - time.monotonic()))
            events = []
            for event in state.events:
                if event["sequence"] > since:
                    item = dict(event)
                    if item["type"] == "values":
                        item["values"] = {k: state.report(k) for k in item["keys"] if k in state.parameters}
                    events.append(item)
            result = {"sequence": state.sequence, "events": events}
        try:
            self._send(200, result)
        except OSError:
            self.close_connection = True


class TestServer(ThreadingHTTPServer):
    """Bindet ausschließlich an 127.0.0.1."""

    daemon_threads = True
    # Unix: ein soeben gestoppter Server darf sofort wieder denselben Port binden
    # (TIME_WAIT). Windows behält die strikte Einstellung, weil SO_REUSEADDR dort
    # auch zwei gleichzeitig laufende Listener zulassen würde.
    allow_reuse_address = sys.platform != "win32"
    __test__ = False  # keine pytest-Klasse

    def __init__(self, port: int = DEFAULT_PORT, *, verbose: bool = False) -> None:
        self.state = ServerState()
        self.verbose = verbose
        handler = type("BoundHandler", (Handler,), {"state": self.state})
        super().__init__(("127.0.0.1", port), handler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Abgebrochene Verbindungen gehören zu den Szenarien.
        if self.verbose and not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lokaler HTTP-Testserver des Dynamic Settings TestLab (nur 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port (Standard {DEFAULT_PORT}, 0 = frei wählen)")
    parser.add_argument("--quiet", action="store_true", help="keine Anfragen protokollieren")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not 0 <= args.port <= 65535:
        parser.error("Port muss zwischen 0 und 65535 liegen")
    try:
        server = TestServer(args.port, verbose=not args.quiet)
    except OSError as exc:
        print(f"Port {args.port} kann nicht geöffnet werden: {exc}", file=sys.stderr)
        return 1
    print(f"Testserver bereit: {server.url}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
