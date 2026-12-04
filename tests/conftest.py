"""Gemeinsame Testhilfen. Standardmäßig offscreen; DSW_GUI=1 nutzt die echte Plattform."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

if os.environ.get("DSW_GUI") != "1":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.pop("DYNAMIC_SETTINGS_OVERRIDE", None)

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from dynamic_settings_widget import KeyMeta, MemoryAdapter, MemoryParameter, SettingsSession, default_registry, load_definitions


@pytest.fixture(scope="session")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture(autouse=True)
def _clean_qt(app):
    yield
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def pump(seconds: float = 0.05) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.002)


def wait_until(condition: Callable[[], Any], timeout: float = 5.0, message: str = "") -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return
        time.sleep(0.002)
    raise AssertionError(message or "Bedingung wurde nicht rechtzeitig erfüllt")


class GatedAdapter(MemoryAdapter):
    """Speicheradapter, dessen Operationen gezielt angehalten werden können."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.gates: dict[str, list[threading.Event]] = {}
        self.calls: list[tuple[str, Any]] = []
        self.threads: set[int] = set()
        self.hooks: dict[str, Callable[..., Any]] = {}

    def hold(self, operation: str) -> threading.Event:
        """Hält den nächsten Aufruf an, bis das gelieferte Event gesetzt wird."""
        gate = threading.Event()
        self.gates.setdefault(operation, []).append(gate)
        return gate

    def _pass(self, operation: str, payload: Any, call: Callable[[], Any]) -> Any:
        self.threads.add(threading.get_ident())
        self.calls.append((operation, payload))
        gate = self.gates[operation].pop(0) if self.gates.get(operation) else None
        if operation in self.hooks:
            return self.hooks[operation](payload, call)
        # Ausführung vor dem Warten: Das Ergebnis verspätet sich, nicht die Wirkung.
        result = call()
        if gate is not None:
            gate.wait(10)
        return result

    def count(self, operation: str) -> int:
        return sum(1 for name, _ in self.calls if name == operation)

    def describe(self):
        return self._pass("describe", None, super().describe)

    def read(self, keys):
        return self._pass("read", tuple(keys), lambda: super(GatedAdapter, self).read(keys))

    def write(self, changes):
        return self._pass("write", tuple(changes), lambda: super(GatedAdapter, self).write(changes))

    def choices(self, list_name):
        return self._pass("choices", list_name, lambda: super(GatedAdapter, self).choices(list_name))

    def invoke(self, action, params):
        return self._pass("invoke", (action, dict(params)), lambda: super(GatedAdapter, self).invoke(action, params))

    def authenticate(self, scope, credentials):
        return self._pass("authenticate", scope, lambda: super(GatedAdapter, self).authenticate(scope, credentials))

    def revoke(self, scope):
        return self._pass("revoke", scope, lambda: super(GatedAdapter, self).revoke(scope))


def param(datatype: str, value: Any, **meta: Any) -> MemoryParameter:
    deferred = meta.pop("deferred", False)
    meta.setdefault("writable", True)
    return MemoryParameter(KeyMeta(datatype, **meta), value, deferred=deferred, effective_from="später" if deferred else "")


def document(*children: dict[str, Any], adapters: tuple[str, ...] = ("mem",), **extra: Any) -> dict[str, Any]:
    return {
        "format": "dynamic-settings",
        "version": 1,
        "adapters": {a: a for a in adapters},
        "default_adapter": adapters[0],
        "root": {"type": "page", "children": list(children)},
        **extra,
    }


def setting(element_id: str, datatype: str = "int", **extra: Any) -> dict[str, Any]:
    return {"id": element_id, "type": "setting", "datatype": datatype, "bind": element_id, **extra}


@pytest.fixture
def registry():
    return default_registry()


@pytest.fixture
def make_session(app, registry):
    sessions: list[SettingsSession] = []

    def build(raw: Any, *adapters: Any, start: bool = True, override: Any = None, **kwargs: Any) -> SettingsSession:
        loaded = load_definitions(raw, override, registry=registry, use_env=False)
        assert loaded.override_error is None, loaded.override_error
        kwargs.setdefault("immediate_delay", 0.02)
        session = SettingsSession(loaded.tree, adapters, **kwargs)
        session.events = []
        session.event_logged.connect(session.events.append)
        sessions.append(session)
        if start:
            session.start()
            wait_until(
                lambda: all(s.known or not s.available for s in session._states.values()), message="Werte nicht geladen"
            )
            # Auch Auswahllisten abwarten.
            wait_until(lambda: not any(op.kind in ("read", "describe", "choices") for op in session._ops.values()))
        return session

    yield build
    for session in sessions:
        session.close()
