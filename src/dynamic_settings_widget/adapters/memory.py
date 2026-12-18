"""Adapter, der Werte im Speicher hält – einfache lokale Anbindung und Referenzbeispiel."""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..core.common import SECRET_SET, UNSET, SecretValue
from ..core.datatypes import STRUCTURED_TYPES, Option, check_constraints, same, structured_equal, validate_selection_change
from ..core.state import ValueReport, WriteRequest, WriteResult, WriteStatus
from .base import (
    ActionResult,
    AdapterDescription,
    AdapterError,
    AuthResult,
    ChoicesChanged,
    KeyMeta,
    PermissionChanged,
    SettingsAdapter,
    ValuesChanged,
)


@dataclass
class MemoryParameter:
    """Ein Parameter samt verbindlichen Metadaten und aktuellem Stand."""

    meta: KeyMeta
    value: Any
    requested: Any = UNSET
    revision: int = 1
    deferred: bool = False  # Änderungen werden erst mit activate() wirksam
    effective_from: str = ""


class MemoryAdapter(SettingsAdapter):
    """Thread-sichere In-Memory-Anbindung mit Berechtigungen, Aktionen und Auswahllisten.

    Schreibrechte und Grenzen prüft der Adapter selbst; die Sperren der
    Oberfläche sind nur Komfort.
    """

    def __init__(
        self,
        name: str,
        parameters: Mapping[str, MemoryParameter] | None = None,
        *,
        choices: Mapping[str, Iterable[Any]] | None = None,
        actions: Mapping[str, Callable[[Mapping[str, Any]], ActionResult]] | None = None,
        check_credentials: Callable[[str, Mapping[str, SecretValue]], bool] | None = None,
        complete: bool = True,
    ) -> None:
        super().__init__(name)
        self.lock = threading.RLock()
        self.parameters: dict[str, MemoryParameter] = dict(parameters or {})
        self.lists: dict[str, list[Option]] = {k: [Option.parse(o) for o in v] for k, v in (choices or {}).items()}
        self.actions = dict(actions or {})
        self.complete = complete
        self._check_credentials = check_credentials
        self._granted: set[str] = set()
        self._external: dict[str, bool] = {}
        self._sequence = 0

    # -- Operationen ------------------------------------------------------------------
    def describe(self) -> AdapterDescription:
        with self.lock:
            return AdapterDescription(
                {key: p.meta for key, p in self.parameters.items()}, dict(self._external), self.complete
            )

    def read(self, keys: Sequence[str]) -> list[ValueReport]:
        with self.lock:
            return [self.report(key) for key in keys]

    def write(self, changes: Sequence[WriteRequest]) -> list[WriteResult]:
        with self.lock:
            return [self._write_one(change) for change in changes]

    def choices(self, list_name: str) -> list[Option]:
        with self.lock:
            if list_name not in self.lists:
                raise AdapterError(f"Unbekannte Auswahlliste {list_name!r}")
            return list(self.lists[list_name])

    def invoke(self, action: str, params: Mapping[str, Any]) -> ActionResult:
        handler = self.actions.get(action)
        if handler is None:
            raise AdapterError(f"Unbekannte Aktion {action!r}")
        return handler(params)

    def authenticate(self, scope: str, credentials: Mapping[str, SecretValue]) -> AuthResult:
        if self._check_credentials is None or not self._check_credentials(scope, credentials):
            return AuthResult(False, "Zugangsdaten nicht akzeptiert")
        with self.lock:
            self._granted.add(scope)
        return AuthResult(True)

    def revoke(self, scope: str) -> None:
        with self.lock:
            self._granted.discard(scope)

    # -- Verwaltung durch die Anwendung --------------------------------------------------
    def has_permission(self, scope: str) -> bool:
        with self.lock:
            return scope in self._granted or self._external.get(scope, False)

    def set_permission(self, scope: str, granted: bool, reason: str = "") -> None:
        """Setzt eine extern verwaltete Berechtigung und meldet sie."""
        with self.lock:
            self._external[scope] = granted
            if not granted:
                self._granted.discard(scope)
        self.emit(PermissionChanged(scope, granted, reason))

    def set_value(self, key: str, value: Any) -> None:
        """Fremdänderung: Wert wird unabhängig vom Dialog gesetzt und gemeldet."""
        with self.lock:
            parameter = self.parameters[key]
            parameter.value, parameter.requested = value, UNSET
            parameter.revision += 1
            self._sequence += 1
            report = self.report(key)
        self.emit(ValuesChanged((report,)))

    def set_choices(self, list_name: str, options: Iterable[Any]) -> None:
        with self.lock:
            self.lists[list_name] = [Option.parse(o) for o in options]
        self.emit(ChoicesChanged(list_name))

    def activate(self, keys: Iterable[str] | None = None) -> list[str]:
        """Macht angenommene, noch ausstehende Werte wirksam."""
        with self.lock:
            selected = list(self.parameters) if keys is None else list(keys)
            changed = [k for k in selected if self.parameters[k].requested is not UNSET]
            for key in changed:
                parameter = self.parameters[key]
                parameter.value, parameter.requested = parameter.requested, UNSET
                self._sequence += 1
            reports = tuple(self.report(key) for key in changed)
        if reports:
            self.emit(ValuesChanged(reports))
        return changed

    # -- intern ---------------------------------------------------------------------------
    def report(self, key: str) -> ValueReport:
        parameter = self.parameters.get(key)
        if parameter is None:
            return ValueReport(key, available=False, message="Unbekannter Parameter")
        return ValueReport(
            key,
            effective=self._public(parameter, parameter.value),
            requested=self._public(parameter, parameter.requested),
            default=UNSET if parameter.meta.datatype == "secret" else parameter.meta.default,
            revision=parameter.revision,
            effective_from=parameter.effective_from if parameter.requested is not UNSET else "",
            sequence=self._sequence,
        )

    @staticmethod
    def _public(parameter: MemoryParameter, value: Any) -> Any:
        if parameter.meta.datatype == "secret" and value is not UNSET:
            return SECRET_SET if value else None
        return copy.deepcopy(value)

    def _validate(self, parameter: MemoryParameter, value: Any) -> str | None:
        constraints, errors = check_constraints(parameter.meta.datatype, dict(parameter.meta.constraints))
        if errors:
            return errors[0]
        if parameter.meta.choices_list is not None:
            constraints = constraints.merged(choices=tuple(self.lists.get(parameter.meta.choices_list, ())))
        previous = parameter.value if parameter.requested is UNSET else parameter.requested
        return validate_selection_change(parameter.meta.datatype, constraints, value, previous)

    def _write_one(self, change: WriteRequest) -> WriteResult:
        key = change.key
        parameter = self.parameters.get(key)
        if parameter is None:
            return WriteResult(key, WriteStatus.REJECTED, "Unbekannter Parameter")
        if not parameter.meta.writable:
            return WriteResult(key, WriteStatus.DENIED, "Parameter ist schreibgeschützt")
        scope = parameter.meta.permission
        if scope is not None and not self.has_permission(scope):
            return WriteResult(key, WriteStatus.DENIED, f"Berechtigung „{scope}“ fehlt")
        if problem := self._validate(parameter, change.value):
            return WriteResult(key, WriteStatus.REJECTED, problem, self.report(key))
        if change.base_revision is not None and change.base_revision != parameter.revision:
            return WriteResult(
                key, WriteStatus.CONFLICT, "Der Wert wurde zwischenzeitlich von anderer Stelle geändert", self.report(key)
            )
        value = copy.deepcopy(change.value)
        parameter.revision += 1
        self._sequence += 1
        equal = structured_equal if parameter.meta.datatype in STRUCTURED_TYPES else same
        if parameter.deferred and not equal(value, parameter.value):
            parameter.requested = value
            message = parameter.effective_from or "Wird später wirksam"
            return WriteResult(key, WriteStatus.PENDING, message, self.report(key))
        parameter.value, parameter.requested = value, UNSET
        return WriteResult(key, WriteStatus.APPLIED, "", self.report(key))
