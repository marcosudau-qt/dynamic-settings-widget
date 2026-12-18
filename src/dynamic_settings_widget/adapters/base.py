"""Adaptervertrag.

Die Sitzung ruft alle Operationen in Hintergrundthreads auf: Adapter dürfen also
blockieren und benötigen kein Qt. Alternativ darf eine Operation ein
``concurrent.futures.Future`` zurückgeben. Unaufgeforderte Meldungen gehen
jederzeit und aus jedem Thread über :meth:`SettingsAdapter.emit`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..core.common import SecretValue, UNSET
from ..core.datatypes import Option
from ..core.state import ChangeDetails, ValueReport, WriteRequest, WriteResult, WriteStatus


class AdapterError(Exception):
    """Operation ist mit verständlicher Meldung gescheitert."""


class AdapterUnavailable(AdapterError):
    """Gegenstelle nicht erreichbar; die Operation wurde sicher nicht ausgeführt."""


class PermissionDenied(AdapterError):
    """Der Adapter verweigert die Operation."""


class OutcomeUnknown(AdapterError):
    """Es ist unklar, ob die Operation ausgeführt wurde (z. B. Zeitüberschreitung)."""


@dataclass(frozen=True)
class OperationMeta:
    """Entdeckbare Fähigkeit für einen Key; der Adapter prüft jeden Aufruf erneut."""

    action: str
    available: bool = True
    reason: str = ""
    required_params: tuple[str, ...] = ()
    requires_revision: bool = True
    permission: str | None = None
    mutating: bool = True


@dataclass(frozen=True)
class KeyMeta:
    """Verbindliche Metadaten eines Parameters.

    Aus der bloßen Existenz folgt keine Schreibberechtigung: ``writable`` muss
    ausdrücklich gesetzt sein. ``constraints`` verwendet die Feldnamen des
    Definitionsformats (``min``, ``max``, ``choices`` …).
    """

    datatype: str
    label: str = ""
    description: str = ""
    writable: bool = False
    permission: str | None = None
    constraints: Mapping[str, Any] = field(default_factory=dict)
    choices_list: str | None = None
    default: Any = UNSET
    effect: str = ""
    operations: Mapping[str, OperationMeta] = field(default_factory=dict)


@dataclass(frozen=True)
class AdapterDescription:
    """Beschreibung des Adapters.

    ``complete``: Nicht aufgeführte Schlüssel existieren nicht.
    ``permissions``: aktuell bekannte Berechtigungen (für ``mode: external``).
    """

    keys: Mapping[str, KeyMeta] = field(default_factory=dict)
    permissions: Mapping[str, bool] = field(default_factory=dict)
    complete: bool = False


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    message: str = ""
    data: Any = None
    details: ChangeDetails | None = None
    status: WriteStatus | None = None


@dataclass(frozen=True)
class AuthResult:
    granted: bool
    message: str = ""


class AdapterEvent:
    """Basisklasse unaufgeforderter Meldungen."""


@dataclass(frozen=True)
class ValuesChanged(AdapterEvent):
    reports: tuple[ValueReport, ...]


@dataclass(frozen=True)
class ChoicesChanged(AdapterEvent):
    list_name: str


@dataclass(frozen=True)
class PermissionChanged(AdapterEvent):
    scope: str
    granted: bool
    reason: str = ""


@dataclass(frozen=True)
class StatusChanged(AdapterEvent):
    status: str  # unknown | online | offline
    message: str = ""


@dataclass(frozen=True)
class ContextChanged(AdapterEvent):
    """Der maßgebliche Verbindungskontext hat gewechselt (anderer Server, neue Instanz)."""

    reason: str = ""


@dataclass(frozen=True)
class MetadataChanged(AdapterEvent):
    """Beschreibung und Werte sind neu abzurufen."""


class SettingsAdapter:
    """Basisklasse aller Anbindungen. Nur benötigte Methoden überschreiben."""

    #: Höchstzahl gleichzeitiger Aufrufe durch die Sitzung.
    max_concurrency = 4

    def __init__(self, name: str) -> None:
        self.name = name
        self._listeners: list[Callable[[AdapterEvent], None]] = []
        self._listener_lock = threading.Lock()

    # -- Lebenszyklus (Aufruf im GUI-Thread; darf nicht blockieren) -------------------
    def start(self) -> None:
        """Wird beim Start der Sitzung aufgerufen."""

    def close(self) -> None:
        """Wird beim Schließen der Sitzung aufgerufen."""

    # -- Operationen (Aufruf in Hintergrundthreads) ------------------------------------
    def describe(self) -> AdapterDescription:
        return AdapterDescription()

    def read(self, keys: Sequence[str]) -> Sequence[ValueReport]:
        raise AdapterError("Dieser Adapter liefert keine Werte")

    def write(self, changes: Sequence[WriteRequest]) -> Sequence[WriteResult]:
        """Muss Schreibrechte selbst prüfen und jede Änderung einzeln beantworten."""
        raise AdapterError("Dieser Adapter nimmt keine Werte an")

    def choices(self, list_name: str) -> Sequence[Option]:
        raise AdapterError(f"Unbekannte Auswahlliste {list_name!r}")

    def invoke(self, action: str, params: Mapping[str, Any]) -> ActionResult:
        raise AdapterError(f"Unbekannte Aktion {action!r}")

    def authenticate(self, scope: str, credentials: Mapping[str, SecretValue]) -> AuthResult:
        return AuthResult(False, "Dieser Adapter unterstützt keine Authentifizierung")

    def revoke(self, scope: str) -> None:
        """Gibt eine erteilte Berechtigung zurück."""

    # -- Meldungen -----------------------------------------------------------------------
    def subscribe(self, listener: Callable[[AdapterEvent], None]) -> Callable[[], None]:
        with self._listener_lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._listener_lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def emit(self, event: AdapterEvent) -> None:
        with self._listener_lock:
            listeners = list(self._listeners)
        for listener in listeners:
            listener(event)
