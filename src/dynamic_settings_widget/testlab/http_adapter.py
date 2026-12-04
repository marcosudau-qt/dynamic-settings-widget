"""Adapter zum lokalen HTTP-Testserver sowie Adapter für dessen Verbindungsdaten."""

from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import quote, urlsplit

from .. import (
    SECRET_SET,
    UNSET,
    ActionResult,
    AdapterDescription,
    AdapterError,
    AdapterUnavailable,
    AuthResult,
    ChoicesChanged,
    ContextChanged,
    KeyMeta,
    MetadataChanged,
    Option,
    OutcomeUnknown,
    PermissionChanged,
    PermissionDenied,
    SecretValue,
    SettingsAdapter,
    StatusChanged,
    ValueReport,
    ValuesChanged,
    WriteRequest,
    WriteResult,
    WriteStatus,
)
from .http_server import API, DEFAULT_PORT

_LOOPBACK = ("127.0.0.1", "localhost")


def check_loopback(url: str) -> tuple[str, int, str]:
    """Liefert Host, Port und Pfad; das TestLab spricht ausschließlich mit dem eigenen Rechner."""
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in _LOOPBACK:
        raise AdapterError("Das TestLab verbindet sich nur mit http://localhost bzw. http://127.0.0.1")
    return "127.0.0.1", parts.port or 80, parts.path.rstrip("/")


@dataclass(frozen=True)
class _Target:
    host: str
    port: int
    path: str
    generation: int


@dataclass
class _Grant:
    token: str
    target: _Target = field(repr=False)


class HttpTestAdapter(SettingsAdapter):
    """Echte HTTP-Anbindung an den Testserver.

    Jeder Aufruf arbeitet mit einem Schnappschuss des Ziels. Token werden nur im
    Speicher gehalten und verfallen bei Zielwechsel oder neuer Serverinstanz.
    """

    def __init__(self, name: str = "http", url: str = f"http://127.0.0.1:{DEFAULT_PORT}{API}", *, timeout: float = 4.0) -> None:
        super().__init__(name)
        self.timeout = timeout
        # Meldungen werden unter derselben Sperre abgesetzt, mit der das Ziel wechselt:
        # Nach einem Kontextwechsel kann keine Meldung des alten Servers mehr folgen.
        self._lock = threading.RLock()
        host, port, path = check_loopback(url)
        self._target = _Target(host, port, path, 0)
        self._tokens: dict[str, _Grant] = {}
        self._auth_epoch: dict[str, int] = {}
        self._instance: str | None = None
        self._describe_failed = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        target = self._target
        return f"http://{target.host}:{target.port}{target.path}"

    def set_target(self, url: str) -> None:
        """Wechselt den Server: Freigaben verfallen, Werte werden neu geladen."""
        host, port, path = check_loopback(url)
        with self._lock:
            self._target = _Target(host, port, path, self._target.generation + 1)
            self._tokens.clear()
            self._instance = None
            self.emit(ContextChanged(f"Verbindung gewechselt: {host}:{port}"))

    # -- Lebenszyklus ------------------------------------------------------------------------
    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._poll, name=f"events-{self.name}", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()

    # -- HTTP ---------------------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        target: _Target | None = None,
        tokens: Sequence[str] = (),
        timeout: float | None = None,
    ) -> tuple[int, Any]:
        target = target or self._target
        connection = http.client.HTTPConnection(target.host, target.port, timeout=timeout or self.timeout)
        headers = {"Content-Type": "application/json", "Connection": "close"}
        if tokens:
            headers["Authorization"] = "Bearer " + ",".join(tokens)
        try:
            try:
                connection.connect()
            except OSError as exc:
                raise AdapterUnavailable(f"Testserver nicht erreichbar ({target.host}:{target.port})") from exc
            try:
                connection.request(method, target.path + path, None if body is None else json.dumps(body), headers)
                response = connection.getresponse()
                data = response.read()
            except (OSError, http.client.HTTPException) as exc:
                kind = "Zeitüberschreitung" if isinstance(exc, TimeoutError) else "Verbindung abgebrochen"
                raise (AdapterUnavailable if method == "GET" else OutcomeUnknown)(kind) from exc
        finally:
            connection.close()
        instance = response.getheader("X-Test-Instance")
        self._check_instance(target, instance)
        try:
            result = json.loads(data)
        except ValueError:
            raise (AdapterError if method == "GET" else OutcomeUnknown)("Antwort des Servers ist nicht lesbar") from None
        return response.status, result

    def _check_instance(self, target: _Target, instance: str | None) -> None:
        if instance is None:
            return
        with self._lock:
            if target.generation != self._target.generation:
                return
            changed = self._instance is not None and self._instance != instance
            self._instance = instance
            if changed:
                self._tokens.clear()
                self._target = replace(self._target, generation=target.generation + 1)
                self.emit(ContextChanged("Testserver wurde neu gestartet"))

    def _ok(self, method: str, path: str, body: Any = None, **kwargs: Any) -> Any:
        status, result = self._request(method, path, body, **kwargs)
        if status == 200 and isinstance(result, dict):
            return result
        message = str(result.get("error")) if isinstance(result, dict) and result.get("error") else f"HTTP-Status {status}"
        if status in (401, 403):
            raise PermissionDenied(message)
        if status >= 500:
            raise (AdapterError if method == "GET" else OutcomeUnknown)(f"Serverfehler: {message}")
        raise AdapterError(message)

    def _active_tokens(self, target: _Target) -> list[str]:
        with self._lock:
            return [g.token for g in self._tokens.values() if g.target.generation == target.generation]

    # -- Operationen -----------------------------------------------------------------------------
    def describe(self) -> AdapterDescription:
        try:
            data = self._ok("GET", "/metadata")
        except AdapterError:
            self._describe_failed = True  # sobald der Server antwortet, erneut abrufen
            raise
        self._describe_failed = False
        try:
            keys = {
                key: KeyMeta(
                    datatype=str(meta["type"]),
                    label=str(meta.get("label", "")),
                    description=str(meta.get("description", "")),
                    writable=meta.get("writable") is True,
                    permission=meta.get("permission"),
                    constraints=dict(meta.get("constraints", {})),
                    choices_list=meta.get("choices_list"),
                    default=meta.get("default", UNSET),
                    effect=str(meta.get("effect", "")),
                )
                for key, meta in data["parameters"].items()
            }
            permissions = {str(k): v is True for k, v in data.get("permissions", {}).items()}
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise AdapterError("Metadaten des Servers sind unvollständig") from exc
        return AdapterDescription(keys, permissions, complete=True)

    @staticmethod
    def _value(raw: Any) -> Any:
        if isinstance(raw, dict) and "secret_set" in raw:
            return SECRET_SET if raw["secret_set"] else None
        return raw

    def _report(self, key: str, raw: Mapping[str, Any]) -> ValueReport:
        return ValueReport(
            key,
            effective=self._value(raw["effective"]) if "effective" in raw else UNSET,
            requested=self._value(raw["requested"]) if "requested" in raw else UNSET,
            revision=raw.get("revision"),
            effective_from=str(raw.get("effective_from", "")),
            sequence=raw.get("sequence"),
        )

    def read(self, keys: Sequence[str]) -> list[ValueReport]:
        values = self._ok("GET", "/values").get("values")
        if not isinstance(values, dict):
            raise AdapterError("Werte des Servers sind unvollständig")
        return [
            self._report(k, values[k]) if k in values else ValueReport(k, available=False, message="Vom Server nicht geliefert")
            for k in keys
        ]

    def write(self, changes: Sequence[WriteRequest]) -> list[WriteResult]:
        target = self._target
        body = {
            "changes": [
                {
                    "key": c.key,
                    "value": c.value.reveal() if isinstance(c.value, SecretValue) else c.value,
                    "base_revision": c.base_revision,
                }
                for c in changes
            ]
        }
        data = self._ok("PATCH", "/values", body, target=target, tokens=self._active_tokens(target))
        results = []
        for item in data.get("results", []):
            try:
                report = self._report(item["key"], item["report"]) if "report" in item else None
                results.append(WriteResult(item["key"], WriteStatus(item["status"]), str(item.get("message", "")), report))
            except (KeyError, TypeError, ValueError):
                continue  # fehlende Ergebnisse meldet die Sitzung als „unklar“
        return results

    def choices(self, list_name: str) -> list[Option]:
        data = self._ok("GET", f"/lists/{quote(list_name, safe='')}")
        return [Option.parse(o) for o in data.get("options", [])]

    def invoke(self, action: str, params: Mapping[str, Any]) -> ActionResult:
        target = self._target
        try:
            data = self._ok("POST", f"/actions/{quote(action, safe='')}", {}, target=target, tokens=self._active_tokens(target))
        except PermissionDenied as exc:
            return ActionResult(False, str(exc))
        return ActionResult(data.get("ok") is True, str(data.get("message", "")))

    def authenticate(self, scope: str, credentials: Mapping[str, SecretValue]) -> AuthResult:
        target = self._target
        with self._lock:
            epoch = self._auth_epoch[scope] = self._auth_epoch.get(scope, 0) + 1
        body = {"scope": scope, "credentials": {k: v.reveal() for k, v in credentials.items()}}
        try:
            data = self._ok("POST", "/auth", body, target=target)
        except PermissionDenied as exc:
            return AuthResult(False, str(exc))
        token = data.get("token")
        if not isinstance(token, str) or not token:
            return AuthResult(False, "Server hat keine Freigabe erteilt")
        with self._lock:
            current = self._target.generation == target.generation and self._auth_epoch[scope] == epoch
            if current:
                self._tokens[scope] = _Grant(token, target)
        if not current:
            self._drop_token(target, token)
            return AuthResult(False, "Freigabe ist inzwischen überholt")
        return AuthResult(True)

    def revoke(self, scope: str) -> None:
        with self._lock:
            self._auth_epoch[scope] = self._auth_epoch.get(scope, 0) + 1
            grant = self._tokens.pop(scope, None)
        if grant is not None:
            self._drop_token(grant.target, grant.token)

    def _drop_token(self, target: _Target, token: str) -> None:
        try:
            self._request("DELETE", "/auth", target=target, tokens=[token])
        except AdapterError:
            pass  # Token ist lokal verworfen und damit nicht mehr verwendbar

    # -- Meldungen -----------------------------------------------------------------------------
    def _poll(self) -> None:
        online: bool | None = None
        target: _Target | None = None
        since = 0
        while not self._stop.is_set():
            current = self._target
            try:
                if target is None or current.generation != target.generation:
                    target, since = current, -1
                wait = 0 if since < 0 else 2
                status, data = self._request("GET", f"/events?since={max(since, 0)}&wait={wait}", target=target, timeout=5)
                if self._stop.is_set():
                    return
                if status != 200 or not isinstance(data, dict):
                    raise AdapterError(f"HTTP-Status {status}")
                if self._target.generation != target.generation:
                    continue
                first = since < 0
                since = int(data["sequence"])
                if online is not True:
                    if online is False:
                        self._describe_failed = True
                    online = True
                    self.emit(StatusChanged("online", f"{target.host}:{target.port}"))
                if self._describe_failed:
                    self._describe_failed = False
                    self.emit(MetadataChanged())
                events = data.get("events", [])
                if not first:
                    for event in events:
                        self._handle(event, target)
                    continue
                # Rückstand vor der ersten Abfrage: Werte sind durch ihre Sequenz eingeordnet.
                # Alte Berechtigungsmeldungen werden nie nachgespielt, sondern neu abgefragt.
                for event in events:
                    if event.get("type") == "values":
                        self._handle(event, target)
                if any(event.get("type") != "values" for event in events):
                    self.emit(MetadataChanged())
            except (AdapterError, KeyError, TypeError, ValueError) as exc:
                if self._stop.is_set():
                    return
                if online is not False:
                    online = False
                    self.emit(StatusChanged("offline", str(exc) if isinstance(exc, AdapterError) else "Unlesbare Meldung"))
                self._stop.wait(0.7)

    def _handle(self, event: Mapping[str, Any], target: _Target) -> None:
        with self._lock:
            if self._target.generation == target.generation:
                self._forward(event)

    def _forward(self, event: Mapping[str, Any]) -> None:
        kind = event.get("type")
        if kind == "values":
            self.emit(ValuesChanged(tuple(self._report(k, v) for k, v in event["values"].items())))
        elif kind == "permission":
            scope, granted = str(event["scope"]), event["granted"] is True
            if not granted:
                self._tokens.pop(scope, None)
            self.emit(PermissionChanged(scope, granted, str(event.get("reason", ""))))
        elif kind == "choices":
            self.emit(ChoicesChanged(str(event["list"])))
        elif kind == "metadata":
            self.emit(MetadataChanged())

    # -- Steuerung der Szenarien (nur TestLab) ----------------------------------------------------
    def control(self, **command: Any) -> Any:
        target = self._target
        root = _Target(target.host, target.port, "", target.generation)
        return self._ok("POST", "/control", command, target=root)


class ConnectionAdapter(SettingsAdapter):
    """Verwaltet die Verbindungsdaten des HTTP-Adapters als eigene, unabhängige Anbindung.

    ``test`` prüft eine Adresse, ohne die bestehende Verbindung zu berühren;
    ``connect`` übernimmt sie ausdrücklich.
    """

    def __init__(self, http_adapter: HttpTestAdapter, name: str = "connection") -> None:
        super().__init__(name)
        self._http = http_adapter
        self._revision = 1

    def _current(self) -> dict[str, str]:
        parts = urlsplit(self._http.url)
        return {"address": f"http://{parts.netloc}", "endpoint": parts.path or API}

    def describe(self) -> AdapterDescription:
        return AdapterDescription({"target": KeyMeta("connection", writable=True)}, complete=True)

    def read(self, keys: Sequence[str]) -> list[ValueReport]:
        return [ValueReport(k, effective=self._current(), revision=self._revision) for k in keys]

    def choices(self, list_name: str) -> list[Option]:
        if list_name != "endpoints":
            raise AdapterError(f"Unbekannte Auswahlliste {list_name!r}")
        return [Option(API, "Test-API v1"), Option("/api/missing", "Nicht vorhandener Endpunkt (Fehlerfall)")]

    @staticmethod
    def _ping(url: str) -> ActionResult:
        host, port, path = check_loopback(url)
        connection = http.client.HTTPConnection(host, port, timeout=3)
        try:
            connection.request("GET", path + "/ping", headers={"Connection": "close"})
            response = connection.getresponse()
            data = response.read()
            if response.status != 200:
                return ActionResult(False, f"Server antwortet mit Status {response.status}")
            name = json.loads(data).get("name", "unbekannt")
            return ActionResult(True, f"Erreichbar: {name}")
        except (OSError, http.client.HTTPException):
            return ActionResult(False, f"Keine Verbindung zu {host}:{port}")
        except (ValueError, AttributeError):
            return ActionResult(False, "Antwort ist nicht lesbar")
        finally:
            connection.close()

    def invoke(self, action: str, params: Mapping[str, Any]) -> ActionResult:
        if action == "test":
            return self._ping(str(params["url"]))
        if action == "connect":
            value = params["value"]
            address = value["address"] if "://" in value["address"] else f"http://{value['address']}"
            url = address.rstrip("/") + value["endpoint"]
            result = self._ping(url)
            if not result.ok:
                return ActionResult(False, f"Nicht übernommen: {result.message}")
            self._http.set_target(url)
            self._revision += 1
            return ActionResult(True, f"Verbunden mit {url}")
        raise AdapterError(f"Unbekannte Aktion {action!r}")
