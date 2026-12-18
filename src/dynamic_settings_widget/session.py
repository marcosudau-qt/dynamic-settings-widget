"""Sitzung: verbindet Definition, Adapter, Zustände und Berechtigungen.

Die Sitzung lebt im GUI-Thread und ist unabhängig von sichtbaren Widgets. Sie
überdauert das Schließen eines Dialogs, sodass laufende Übermittlungen weiterhin
korrekt zugeordnet werden.
"""

from __future__ import annotations

import itertools
import logging
import zlib
from copy import deepcopy
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from .adapters.base import (
    ActionResult,
    AdapterDescription,
    AdapterError,
    AdapterEvent,
    AdapterUnavailable,
    AuthResult,
    ChoicesChanged,
    ContextChanged,
    KeyMeta,
    MetadataChanged,
    OperationMeta,
    OutcomeUnknown,
    PermissionChanged,
    PermissionDenied,
    SettingsAdapter,
    StatusChanged,
    ValuesChanged,
)
from .adapters.runner import AdapterRunner
from .core.common import SECRET_SET, UNSET, WITHHELD, Redactor, SecretValue
from .core.conditions import evaluate
from .core.datatypes import (
    DATATYPES,
    DEFAULT_WIDGETS,
    STRUCTURED_TYPES,
    Constraints,
    Option,
    check_constraints,
    datatype_compatible,
    editor_representation_error,
    is_json_value,
    intersect,
    parse_options,
    validate_selection_change,
)
from .core.diagnostics import Diagnostic, Diagnostics
from .core.model import ActionRef, Binding, ChoicesSource, Element, ScopeRef, SettingsTree
from .core.state import ApplyInfo, ChangeDetails, Status, ValueReport, ValueSource, ValueState, WriteRequest, WriteResult, WriteStatus

_log = logging.getLogger("dynamic_settings_widget")


class AuthStatus(str, Enum):
    LOCKED = "locked"
    CHECKING = "checking"
    GRANTED = "granted"
    FAILED = "failed"


@dataclass
class AuthState:
    status: AuthStatus = AuthStatus.LOCKED
    message: str = ""
    generation: int = 0
    external: bool = False


@dataclass(frozen=True)
class Access:
    """Berechnete Bedienbarkeit eines Elements samt Gründen."""

    visible: bool = True
    enabled: bool = True
    read_only: bool = False
    locked: bool = False
    reasons: tuple[str, ...] = ()

    @property
    def editable(self) -> bool:
        return self.visible and self.enabled and not self.read_only and not self.locked


@dataclass
class ActionState:
    busy: bool = False
    result: ActionResult | None = None
    finished_at: datetime | None = None


@dataclass(frozen=True)
class LogEvent:
    """Bereits geschwärzter Eintrag für Monitor und Protokoll."""

    time: datetime
    kind: str
    target: str
    message: str
    data: Any = None


@dataclass
class SubmissionReport:
    """Ergebnis eines „Übernehmen“ über alle Adapter hinweg."""

    results: dict[str, WriteResult] = field(default_factory=dict)  # Element-ID → Ergebnis
    invalid: list[str] = field(default_factory=list)
    withheld: list[str] = field(default_factory=list)
    finished: bool = False

    @property
    def ok(self) -> bool:
        return not self.invalid and not self.withheld and not self.failed

    def count(self, *statuses: WriteStatus) -> int:
        return sum(r.status in statuses for r in self.results.values())

    @property
    def failed(self) -> list[str]:
        good = (WriteStatus.APPLIED, WriteStatus.PENDING)
        return [i for i, r in self.results.items() if r.status not in good]

    @property
    def first_problem(self) -> str | None:
        return next(iter(self.invalid or self.failed or self.withheld), None)

    def summary(self) -> str:
        if self.invalid:
            return f"Nicht übernommen: {len(self.invalid)} ungültige Eingabe(n)"
        parts = []
        for label, statuses in (
            ("übernommen", (WriteStatus.APPLIED,)),
            ("angenommen, noch nicht wirksam", (WriteStatus.PENDING,)),
            ("abgelehnt", (WriteStatus.REJECTED, WriteStatus.DENIED)),
            ("im Konflikt", (WriteStatus.CONFLICT,)),
            ("nicht übermittelt", (WriteStatus.FAILED,)),
            ("mit unklarem Ausgang", (WriteStatus.UNKNOWN,)),
        ):
            if n := self.count(*statuses):
                parts.append(f"{n} {label}")
        if self.withheld:
            parts.append(f"{len(self.withheld)} zurückgehalten (nicht bedienbar)")
        return ", ".join(parts) or "Keine Änderungen"


def _items(result: Any) -> list[Any]:
    """Nimmt auch fehlerhafte Adapterantworten hin, ohne die Sitzung zu gefährden."""
    return list(result) if isinstance(result, Iterable) and not isinstance(result, (str, bytes)) else []


class _UnknownResult(ActionResult):
    """Aktionsergebnis mit unklarem Ausgang."""


class _ContextSwitched(AdapterUnavailable):
    """Der Verbindungskontext hat vor der Ausführung gewechselt."""


@dataclass
class _Operation:
    adapter: str
    kind: str
    context: int
    done: Callable[[Any, BaseException | None], None]
    late: Callable[[Any], None] | None = None
    timer: QTimer | None = None


@dataclass
class _Submission:
    report: SubmissionReport
    open: set[Binding] = field(default_factory=set)
    collecting: bool = True


class SettingsSession(QObject):
    """Zentrale, oberflächenunabhängige Steuerung."""

    draft_discarded = Signal(str)  # Element-ID, auch für unfertige lokale Eingaben
    state_changed = Signal(str)  # Element-ID
    access_changed = Signal(str)  # Element-ID
    choices_changed = Signal(str)  # Element-ID
    constraints_changed = Signal(str)  # Element-ID
    structure_changed = Signal(str)  # ID der Auffanggruppe
    auth_changed = Signal(str, str)  # Adapter, Berechtigung
    adapter_status_changed = Signal(str)
    action_changed = Signal(str)  # Element-ID
    submission_finished = Signal(object)  # SubmissionReport
    diagnostics_changed = Signal()
    busy_changed = Signal(bool)
    event_logged = Signal(object)  # LogEvent

    _outcome = Signal(int, object, object)
    _adapter_event = Signal(str, object)

    def __init__(
        self,
        tree: SettingsTree,
        adapters: Mapping[str, SettingsAdapter] | Iterable[SettingsAdapter],
        *,
        operation_timeout: float = 30.0,
        immediate_delay: float = 0.3,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        items = adapters.values() if isinstance(adapters, Mapping) else adapters
        self.tree = tree
        self.adapters: dict[str, SettingsAdapter] = {a.name: a for a in items}
        self.redactor = Redactor()
        self.operation_timeout = operation_timeout
        self.immediate_delay = immediate_delay
        self._diag = Diagnostics("Sitzung")
        self._states: dict[Binding, ValueState] = {}
        self._auth: dict[ScopeRef, AuthState] = {}
        self._meta: dict[Binding, KeyMeta] = {}
        self._described: dict[str, bool] = {}  # Adapter → vollständig beschrieben
        self._meta_problems: dict[Binding, str] = {}
        self._constraint_problems: dict[str, str] = {}
        self._adapter_diag: dict[str, Diagnostics] = {}
        self._late: dict[int, Callable[[Any], None]] = {}
        self._constraints: dict[str, Constraints] = {}
        self._choices: dict[ChoicesSource, tuple[Option, ...]] = {}
        self._status: dict[str, tuple[str, str]] = {}
        self._context: dict[str, int] = {}
        self._access: dict[str, Access] = {}
        self._actions: dict[str, ActionState] = {}
        self._bound_actions: set[Binding] = set()
        self._metadata_generation: dict[str, int] = {}
        self._metadata_pending: set[str] = set()
        self._app_actions: dict[str, Callable[[Mapping[str, Any]], ActionResult | None]] = {}
        self._runners: dict[str, AdapterRunner] = {}
        self._unsubscribe: list[Callable[[], None]] = []
        self._ops: dict[int, _Operation] = {}
        self._ids = itertools.count(1)
        self._submissions: list[_Submission] = []
        self._queued: dict[Binding, Any] = {}
        self._immediate: dict[Binding, QTimer] = {}
        self._last_status: dict[Binding, Status] = {}
        self._started = False
        self._closed = False
        self._was_busy = False
        self._outcome.connect(self._on_outcome, Qt.ConnectionType.QueuedConnection)
        self._adapter_event.connect(self._on_adapter_event, Qt.ConnectionType.QueuedConnection)
        for element in tree.settings():
            self._ensure_state(element)
        for name in tree.adapters:
            self._status[name] = ("unknown", "")
            self._context[name] = 0
            if name not in self.adapters:
                self._diag.error("adapter", f"Adapter „{name}“ ist deklariert, aber nicht angebunden")
                self._status[name] = ("offline", "Nicht angebunden")
        for element in tree.walk():
            for guard in element.guards:
                if guard.kind == "scope":
                    self._auth.setdefault(guard.payload, AuthState(external=True))
            if element.auth is not None:
                self._auth.setdefault(element.auth.scope, AuthState(external=True))
        # Über Zugangsdaten verwaltete Berechtigungen werden nie durch bloße Meldungen erteilt.
        for element in tree.walk():
            if element.auth is not None and element.auth.mode == "credentials":
                self._auth[element.auth.scope].external = False
        self._recompute_constraints()
        self._recompute_access(notify=False)

    # ------------------------------------------------------------------ Lebenszyklus
    def start(self) -> None:
        """Startet alle Adapter und lädt Metadaten, Auswahllisten und Werte."""
        if self._started:
            return
        self._started = True
        self._check_registered_actions()
        for name, adapter in self.adapters.items():
            if name not in self.tree.adapters:
                continue
            self._runners[name] = AdapterRunner(name, adapter.max_concurrency)
            self._unsubscribe.append(adapter.subscribe(lambda event, n=name: self._post_event(n, event)))
            adapter.start()
            self._refresh(name)

    def close(self) -> None:
        """Beendet die Sitzung sofort; spätere Antworten werden verworfen."""
        if self._closed:
            return
        self._closed = True
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        for timer in self._immediate.values():
            timer.stop()
        for op in self._ops.values():
            if op.timer:
                op.timer.stop()
        self._ops.clear()
        for runner in self._runners.values():
            runner.close()
        for name in self._runners:
            self.adapters[name].close()
        self.log("lifecycle", "", "Sitzung geschlossen")

    def reload(self, adapter: str | None = None) -> None:
        """Ruft Metadaten und Werte erneut ab; Entwürfe bleiben erhalten."""
        for name in [adapter] if adapter else list(self._runners):
            if name in self._runners:
                self._refresh(name)

    @property
    def busy(self) -> bool:
        """Läuft eine Übermittlung oder Prüfung?"""
        return any(op.kind in ("write", "authenticate", "action", "bound_action") for op in self._ops.values())

    # ------------------------------------------------------------------ Diagnose/Protokoll
    @property
    def diagnostics(self) -> list[Diagnostic]:
        items = list(self._diag.items)
        for diag in self._adapter_diag.values():
            items.extend(diag.items)
        return items

    def _warn(self, adapter: str, code: str, message: str, location: str = "") -> None:
        self._adapter_diag.setdefault(adapter, Diagnostics(f"Adapter {adapter}")).warning(code, message, location)

    def log(self, kind: str, target: str, message: str, data: Any = None, *, external: bool = False) -> None:
        """Protokolliert ein Ereignis; ``external`` kennzeichnet Daten von außen (strengere Redaktion)."""
        event = LogEvent(
            datetime.now(),
            kind,
            self.redactor.scrub_text(target),
            self.redactor.scrub_text(message),
            self.redactor.redact(data, strict=external),
        )
        _log.debug("%s %s: %s %s", event.kind, event.target, event.message, event.data)
        self.event_logged.emit(event)

    def _scrub_exception(self, exc: BaseException) -> str:
        text = str(exc) or type(exc).__name__
        if not isinstance(exc, AdapterError):
            text = f"Unerwarteter Adapterfehler ({type(exc).__name__}): {text}"
        return self.redactor.scrub_message(text, f"Adapterfehler ({type(exc).__name__}) – {WITHHELD}")

    def _check_registered_actions(self) -> None:
        for element in self.tree.walk():
            for ref in element.action_refs():
                if ref.adapter is None and ref.name not in self._app_actions:
                    self._diag.warning("action", f"Anwendungsaktion „{ref.name}“ ist nicht registriert", element.path)
        self.diagnostics_changed.emit()

    # ------------------------------------------------------------------ Aufrufe in Hintergrundthreads
    def _call(
        self,
        adapter: str,
        kind: str,
        call: Callable[[SettingsAdapter], Any],
        done: Callable[[Any, BaseException | None], None],
        late: Callable[[Any], None] | None = None,
    ) -> int:
        op_id = next(self._ids)
        runner = self._runners.get(adapter)
        op = _Operation(adapter, kind, self._context.get(adapter, 0), done, late)
        self._ops[op_id] = op
        if runner is None or self._closed:
            QTimer.singleShot(0, lambda: self._finish(op_id, None, AdapterUnavailable("Adapter nicht angebunden")))
            return op_id
        target = self.adapters[adapter]

        def guarded() -> Any:
            # Vor der Ausführung prüfen: Der Kontext kann inzwischen gewechselt haben.
            if kind not in ("action", "revoke") and self._context.get(adapter) != op.context:
                raise _ContextSwitched("Verbindungskontext hat gewechselt")
            return call(target)

        op.timer = QTimer(self)
        op.timer.setSingleShot(True)
        op.timer.timeout.connect(lambda: self._timed_out(op_id))
        op.timer.start(int(self.operation_timeout * 1000))
        runner.submit(guarded, lambda result, exc: self._post_outcome(op_id, result, exc))
        self._update_busy()
        return op_id

    def _post_outcome(self, op_id: int, result: Any, exc: BaseException | None) -> None:
        if not self._closed:
            try:
                self._outcome.emit(op_id, (result,), (exc,))
            except RuntimeError:  # Qt-Objekt wurde bereits zerstört
                pass

    def _post_event(self, adapter: str, event: AdapterEvent) -> None:
        if not self._closed:
            try:
                self._adapter_event.emit(adapter, event)
            except RuntimeError:
                pass

    @Slot(int, object, object)
    def _on_outcome(self, op_id: int, result: tuple, exc: tuple) -> None:
        self._finish(op_id, result[0], exc[0])

    def _finish(self, op_id: int, result: Any, exc: BaseException | None) -> None:
        op = self._ops.pop(op_id, None)
        if self._closed:
            return
        if op is None:
            late = self._late.pop(op_id, None)
            self.log("late", "", "Verspätete Antwort verworfen")
            if late and exc is None:
                late(result)
            return
        if op.timer:
            op.timer.stop()
            op.timer.deleteLater()
        if exc is None and op.kind != "authenticate":
            self._set_status(op.adapter, "online", "", implicit=True)
        elif isinstance(exc, (AdapterUnavailable, OutcomeUnknown)) and not isinstance(exc, _ContextSwitched):
            self._set_status(op.adapter, "offline", self._scrub_exception(exc))
        try:
            op.done(result, exc)
        finally:
            self._update_busy()

    def _timed_out(self, op_id: int) -> None:
        op = self._ops.get(op_id)
        if op is None:
            return
        if op.late is not None:
            self._late[op_id] = op.late
        self._finish(op_id, None, OutcomeUnknown("Zeitüberschreitung – keine Antwort des Adapters"))

    def _update_busy(self) -> None:
        busy = self.busy
        if busy != self._was_busy:
            self._was_busy = busy
            self.busy_changed.emit(busy)

    # ------------------------------------------------------------------ Abruf
    def _refresh(self, adapter: str) -> None:
        self.log("read", adapter, "Metadaten werden abgerufen")
        generation = self._metadata_generation.get(adapter, 0) + 1
        self._metadata_generation[adapter] = generation
        self._metadata_pending.add(adapter)
        self._recompute_access()
        generations = {s: a.generation for s, a in self._auth.items() if s.adapter == adapter}

        def described(result: Any, exc: BaseException | None) -> None:
            if generation != self._metadata_generation.get(adapter):
                return
            self._metadata_pending.discard(adapter)
            if exc is not None:
                self.log("error", adapter, f"Metadaten nicht verfügbar: {self._scrub_exception(exc)}")
                self._mark_unreachable(adapter, self._scrub_exception(exc))
            elif isinstance(result, AdapterDescription):
                self._take_description(adapter, result, generations)
            else:
                self.log("error", adapter, "Der Adapter liefert keine gültige Beschreibung")
            if exc is not None or not isinstance(result, AdapterDescription):
                # Die neuen Fähigkeiten gelten erst nach einer bestätigten Beschreibung.
                for binding, meta in list(self._meta.items()):
                    if binding.adapter == adapter and meta.operations:
                        self._meta[binding] = replace(meta, operations={})
                self._recompute_access()
            if isinstance(exc, (AdapterUnavailable, OutcomeUnknown)):
                return
            self._read(adapter)
            self._load_choices(adapter)

        self._call(adapter, "describe", lambda a: a.describe(), described)

    def _mark_unreachable(self, adapter: str, message: str) -> None:
        for binding, state in self._states.items():
            if binding.adapter == adapter and not state.known:
                state.available = False
                state.message = message
                self._notify_state(binding)
        self._recompute_access()

    def _read(self, adapter: str, keys: Sequence[str] | None = None) -> None:
        complete = self._described.get(adapter, False)
        if keys is None:
            keys = [
                b.key
                for b in self._states
                if b.adapter == adapter and (not complete or b in self._meta)
            ]
        else:
            keys = list(keys)
        if not keys:
            return
        epochs = {key: self._states[Binding(adapter, key)].epoch for key in keys}

        def done(result: Any, exc: BaseException | None) -> None:
            if exc is not None:
                text = self._scrub_exception(exc)
                self.log("error", adapter, f"Werte nicht verfügbar: {text}")
                self._mark_unreachable(adapter, text)
                return
            reports = [r for r in _items(result) if isinstance(r, ValueReport)]
            self._register_report_secrets(adapter, reports)
            self.log("value", adapter, f"{len(reports)} Werte empfangen")
            for report in reports:
                binding = Binding(adapter, report.key)
                if report.key in epochs:
                    self._take_report(binding, report, epochs[report.key])
            self._recompute_access()

        self._call(adapter, "read", lambda a: a.read(keys), done)

    def _take_report(self, binding: Binding, report: ValueReport, epoch: int | None) -> bool:
        state = self._states.get(binding)
        if state is None:
            return False
        report = self._sanitize(state, report)
        before = (state.effective, state.requested, state.available)
        if not state.report(report, epoch=epoch):
            self.log("late", str(binding), "Veraltete Meldung verworfen")
            return False
        if before != (state.effective, state.requested, state.available):
            self.log(
                "value",
                str(binding),
                "Wert gemeldet",
                {"wirksam": state.effective, "angefordert": state.requested, "verfügbar": state.available},
            )
        element = self._primary_element(binding)
        if element is not None and not state.has_draft and state.known:
            # Auch gemeldete Werte werden geprüft – angezeigt statt still angepasst.
            state.local_error = self.validate(element, state.display) or ""
        self._notify_state(binding)
        return True

    def _register_report_secrets(self, adapter: str, reports: Iterable[ValueReport]) -> None:
        """Vollständiger Batch vor der Bereinigung des ersten Freitextes."""
        for report in reports:
            if self._secret_binding(Binding(adapter, report.key)):
                self._register_secret_fields(self.redactor, report)

    def _secret_binding(self, binding: Binding) -> bool:
        return any(item is not None and item.datatype == "secret"
                   for item in (self._states.get(binding), self._meta.get(binding)))

    @staticmethod
    def _register_secret_fields(redactor: Redactor, report: ValueReport) -> None:
        for value in (report.effective, report.requested, report.default):
            if isinstance(value, (str, SecretValue)):
                redactor.register(value)

    def _sanitize(self, state: ValueState, report: ValueReport) -> ValueReport:
        """Maskiert Werte und bereinigt auch Echos im selben Report."""
        if state.datatype == "secret":
            SettingsSession._register_secret_fields(self.redactor, report)

            def clean(value: Any) -> Any:
                if isinstance(value, (str, SecretValue)):
                    return SECRET_SET if value else None
                return value

            report = replace(report, effective=clean(report.effective), requested=clean(report.requested), default=UNSET)
        elif state.datatype in STRUCTURED_TYPES:
            invalid = {name: UNSET for name in ("effective", "requested", "default")
                       if (value := getattr(report, name)) is not UNSET and not is_json_value(value)}
            if invalid:
                report = replace(report, available=False, message="Kein endlicher JSON-Wert gemeldet", **invalid)
            report = replace(report, effective=deepcopy(report.effective), requested=deepcopy(report.requested),
                             default=deepcopy(report.default))
        scrub = self.redactor.scrub_message

        def source(value: ValueSource | None) -> ValueSource | None:
            return ValueSource(scrub(value.kind), scrub(value.label), scrub(value.reference)) if value else None

        return replace(report, message=scrub(report.message), effective_from=scrub(report.effective_from),
                       requested_source=source(report.requested_source), effective_source=source(report.effective_source),
                       apply_info=self._sanitize_apply(report.apply_info))

    def _sanitize_apply(self, info: ApplyInfo | None) -> ApplyInfo | None:
        scrub = self.redactor.scrub_message
        return ApplyInfo(scrub(info.status), scrub(info.message), scrub(info.when)) if info else None

    def _sanitize_details(self, details: ChangeDetails, reports: tuple[ValueReport, ...]) -> ChangeDetails:
        scrub = self.redactor.scrub_message
        return ChangeDetails(
            self._sanitize_apply(details.apply_info),
            {scrub(key): scrub(message) for key, message in details.field_errors.items()},
            tuple(scrub(key) for key in details.affected_keys),
            reports,
        )

    def _result_reports(self, adapter: str, reports: Iterable[ValueReport], epochs: Mapping[str, int]) -> tuple[ValueReport, ...]:
        """Verarbeitet bestätigte Folgewerte über denselben Pfad wie ValuesChanged."""
        taken = []
        for report in reports:
            binding = Binding(adapter, report.key)
            state = self._states.get(binding)
            if state is None or report.key not in epochs:
                continue
            if self._take_report(binding, report, epochs[report.key]):
                owner = self._primary_element(binding)
                if owner is not None and (access := self._compute_access(owner)).visible and not access.locked:
                    safe = self._sanitize(state, report)
                    taken.append(replace(safe, **{
                        name: self.redactor.redact(getattr(safe, name), strict=True)
                        for name in ("effective", "requested", "default")
                        if state.datatype != "secret" and getattr(safe, name) is not UNSET
                    }))
        return tuple(taken)

    def _load_choices(self, adapter: str) -> None:
        sources = {s for e in self.tree.walk() for s in self._choice_sources(e) if s.adapter == adapter}
        for source in sorted(sources, key=lambda s: s.list_name):
            self._fetch_choices(source)

    def _choice_sources(self, element: Element) -> list[ChoicesSource]:
        sources = []
        if source := self.choices_source(element):
            sources.append(source)
        conflicts = element.options.get("conflicts_from")
        if isinstance(conflicts, ChoicesSource):
            sources.append(conflicts)
        return sources

    def choices_source(self, element: Element) -> ChoicesSource | None:
        if element.choices_from is not None:
            return element.choices_from
        meta = self._meta.get(element.bind) if element.bind else None
        if meta and meta.choices_list and element.datatype in ("choice", "multi_choice"):
            return ChoicesSource(element.bind.adapter, meta.choices_list)
        return None

    def options(self, source: ChoicesSource) -> tuple[Option, ...] | None:
        """Zuletzt geladene Auswahlliste oder ``None``."""
        return self._choices.get(source)

    def _fetch_choices(self, source: ChoicesSource) -> None:
        def done(result: Any, exc: BaseException | None) -> None:
            target = f"{source.adapter}:{source.list_name}"
            if exc is not None:
                self.log("error", target, f"Auswahlliste nicht verfügbar: {self._scrub_exception(exc)}")
                return
            options, problem = parse_options(_items(result))
            if problem:
                self._warn(source.adapter, "choices", f"Auswahlliste „{target}“ ist ungültig: {problem}")
                self.diagnostics_changed.emit()
                self.log("error", target, f"Auswahlliste ungültig: {problem}")
                return
            self._choices[source] = options
            self.log("choices", target, f"{len(options)} Auswahloptionen empfangen")
            self._recompute_constraints()
            for element in self.tree.walk():
                if source in self._choice_sources(element):
                    self.choices_changed.emit(element.id)
                    self._revalidate(element)
            self._recheck_hotkeys()

        self._call(source.adapter, "choices", lambda a: a.choices(source.list_name), done)

    # ------------------------------------------------------------------ Metadaten
    def _take_description(self, adapter: str, description: AdapterDescription, generations: dict[ScopeRef, int]) -> None:
        self._forget_metadata(adapter)
        # Adapter sollen keinen Geheimstandard liefern. Ein Echo desselben Werts kann
        # auch in den Metadaten eines anderen Schlüssels stehen.
        for meta in description.keys.values():
            if meta.datatype == "secret" and isinstance(meta.default, (str, SecretValue)):
                self.redactor.register(meta.default)
        scrub = self.redactor.scrub_message
        for key, meta in description.keys.items():
            operations = meta.operations if isinstance(meta.operations, Mapping) else {}
            capabilities = {
                name: replace(operation, reason=scrub(operation.reason), required_params=tuple(operation.required_params))
                for name, operation in operations.items()
                if isinstance(name, str) and name and name.lower() != "set"
                and isinstance(operation, OperationMeta) and isinstance(operation.action, str) and operation.action
                and isinstance(operation.reason, str)
                and (operation.permission is None or isinstance(operation.permission, str) and operation.permission)
                and isinstance(operation.required_params, (tuple, list))
                and all(isinstance(param, str) and param for param in operation.required_params)
                and type(operation.available) is bool and type(operation.mutating) is bool
                and type(operation.requires_revision) is bool
            }
            meta = replace(meta, operations=capabilities, label=scrub(meta.label), description=scrub(meta.description),
                           effect=scrub(meta.effect), default=UNSET if meta.datatype == "secret" else meta.default)
            self._meta[Binding(adapter, key)] = meta
            for permission in (meta.permission, *(op.permission for op in capabilities.values())):
                if permission:
                    self._auth.setdefault(ScopeRef(adapter, permission), AuthState(external=True))
        self._described[adapter] = description.complete
        for scope_name, granted in description.permissions.items():
            ref = ScopeRef(adapter, scope_name)
            state = self._auth.setdefault(ref, AuthState(external=True))
            if state.generation == generations.get(ref, 0):
                self._take_permission(ref, granted, "")
        self.log("metadata", adapter, f"{len(description.keys)} Parameter beschrieben")
        self._sync_catch_all(adapter)
        for binding, state in self._states.items():
            if binding.adapter != adapter:
                continue
            self._check_meta(binding)
            if description.complete and binding not in self._meta:
                state.available = False
                state.message = "Vom Adapter nicht angeboten"
                self._warn(adapter, "binding", f"Parameter „{binding.key}“ wird von „{adapter}“ nicht angeboten")
            else:
                state.available = True
                state.message = ""
                meta = self._meta.get(binding)
                if meta is not None and meta.datatype == "secret":
                    state.datatype = "secret"
                if meta is not None and meta.default is not UNSET and state.datatype != "secret":
                    state.server_default = meta.default
            self._notify_state(binding)
        self._recompute_constraints()
        self._recompute_access()
        self.diagnostics_changed.emit()

    def _forget_metadata(self, adapter: str) -> None:
        for binding in [b for b in self._meta if b.adapter == adapter]:
            del self._meta[binding]
        for binding in [b for b in self._meta_problems if b.adapter == adapter]:
            del self._meta_problems[binding]
        self._adapter_diag.pop(adapter, None)

    def _check_meta(self, binding: Binding) -> None:
        meta = self._meta.get(binding)
        if meta is None:
            return
        if meta.datatype not in DATATYPES:
            self._meta_problems[binding] = f"Typ „{meta.datatype}“ wird nicht unterstützt"
        else:
            for element in self.tree.by_binding.get(binding, []):
                if element.datatype and not datatype_compatible(element.datatype, meta.datatype):
                    self._meta_problems[binding] = (
                        f"Datentyp „{element.datatype}“ passt nicht zum Adaptertyp „{meta.datatype}“"
                    )
            if binding not in self._meta_problems:
                _, errors = check_constraints(meta.datatype, dict(meta.constraints))
                if errors:
                    self._meta_problems[binding] = f"Ungültige Metadaten: {errors[0]}"
        if problem := self._meta_problems.get(binding):
            self._warn(binding.adapter, "metadata", f"{binding}: {problem}; nicht editierbar")

    def _sync_catch_all(self, adapter: str) -> None:
        """Zeigt Parameter ohne eigene Darstellung in der definierten Auffanggruppe."""
        containers = [e for e in self.tree.walk() if e.catch_all and e.catch_all.adapter == adapter]
        local = {e.bind for e in self.tree.settings() if e.origin != "metadata"}
        remaining = {b: m for b, m in self._meta.items() if b.adapter == adapter and b not in local}
        for container in containers:
            wanted = {b: m for b, m in remaining.items() if container.catch_all.matches(b)}
            for binding in wanted:
                del remaining[binding]
            old = [c for c in container.children if c.origin == "metadata"]
            new = [self._auto_element(b, m, container) for b, m in sorted(wanted.items(), key=lambda i: i[0].key)]
            if [(e.bind, e.datatype, e.widget, e.label, e.constraints, e.text) for e in old] == [
                (e.bind, e.datatype, e.widget, e.label, e.constraints, e.text) for e in new
            ]:
                continue
            container.children = [c for c in container.children if c.origin != "metadata"] + new
            self.tree.reindex()
            for element in new:
                if element.bind is not None and element.is_setting:
                    self._ensure_state(element)
            self._recompute_constraints()
            self._recompute_access(notify=False)
            self.log("metadata", container.id, f"{len(new)} Parameter in Auffanggruppe")
            self.structure_changed.emit(container.id)
        if remaining:
            names = ", ".join(sorted(b.key for b in remaining))
            self._adapter_diag.setdefault(adapter, Diagnostics(f"Adapter {adapter}")).info(
                "uncovered", f"Ohne Darstellung und Auffanggruppe: {names}"
            )

    def _auto_element(self, binding: Binding, meta: KeyMeta, container: Element) -> Element:
        safe = "".join(c if c.isalnum() and c.isascii() or c in "_-." else "_" for c in binding.key)
        if safe != binding.key:
            safe += f"_{zlib.crc32(binding.key.encode()):08x}"  # verschiedene Schlüssel bleiben unterscheidbar
        element_id = f"auto.{binding.adapter}.{safe}"
        base = {
            "id": element_id,
            "name": "auto_" + safe.replace(".", "_"),
            "label": meta.label or binding.key,
            "description": meta.description,
            "parent": container,
            "origin": "metadata",
            "bind": binding,
        }
        constraints, errors = (Constraints(), [])
        if meta.datatype in DATATYPES:
            constraints, errors = check_constraints(meta.datatype, dict(meta.constraints))
        if meta.datatype not in DATATYPES or meta.datatype == "connection" or errors:
            reason = errors[0] if errors else f"Typ „{meta.datatype}“ kann nicht sicher dargestellt werden"
            base["bind"] = None
            return Element(type="info", family="info", text=f"Nicht editierbar: {reason}", options={"style": "warning"}, **base)
        return Element(
            type="setting",
            family="setting",
            datatype=meta.datatype,
            widget=DEFAULT_WIDGETS[meta.datatype],
            constraints=constraints,
            effect=meta.effect,
            **base,
        )

    def constraints(self, element: Element) -> Constraints:
        return self._constraints.get(element.id, element.constraints)

    def _recompute_constraints(self) -> None:
        for element in self.tree.settings():
            if not element.is_setting:
                continue
            result = element.constraints
            problem = None
            meta = self._meta.get(element.bind)
            if meta is not None and element.bind not in self._meta_problems:
                remote, errors = check_constraints(meta.datatype, dict(meta.constraints))
                if element.datatype != meta.datatype and not errors:
                    # Nur für den lokalen (strengeren) Typ sinnvolle Grenzen übernehmen.
                    remote = Constraints(optional=remote.optional, pattern=remote.pattern, min_length=remote.min_length,
                                         max_length=remote.max_length, min=remote.min, max=remote.max)  # fmt: skip
                result, problem = intersect(result, remote) if not errors else (result, errors[0])
            source = self.choices_source(element)
            if problem is None and source is not None and source in self._choices and element.datatype != "connection":
                result, problem = intersect(result, Constraints(optional=result.optional, alpha=result.alpha, choices=self._choices[source]))
            if problem is not None:
                self._constraint_problems[element.id] = problem
                self._warn(element.bind.adapter, "metadata", f"{element.bind}: {problem}; nicht editierbar", element.path)
            else:
                self._constraint_problems.pop(element.id, None)
            if self._constraints.get(element.id) != result:
                self._constraints[element.id] = result
                self.constraints_changed.emit(element.id)
                self._revalidate(element)

    # ------------------------------------------------------------------ Zustände
    def _ensure_state(self, element: Element) -> ValueState:
        state = self._states.get(element.bind)
        if state is None:
            state = self._states[element.bind] = ValueState(datatype=element.datatype or "string")
            if element.bind.adapter not in self.adapters:
                state.available = False
                state.message = f"Adapter „{element.bind.adapter}“ ist nicht angebunden"
        elif element.datatype:
            state.datatype = element.datatype
        return state

    def element(self, element_id: str) -> Element:
        return self.tree.by_id[element_id]

    def state(self, element: Element | str) -> ValueState:
        if isinstance(element, str):
            element = self.tree.by_id[element]
        return self._states[element.bind]

    def _notify_state(self, binding: Binding) -> None:
        state = self._states[binding]
        status = state.status
        previous = self._last_status.get(binding)
        if previous is not None and previous is not status:
            self.log("state", str(binding), f"{previous.value} → {status.value}")
        self._last_status[binding] = status
        for element in self.tree.by_binding.get(binding, []):
            self.state_changed.emit(element.id)

    def _revalidate(self, element: Element) -> None:
        state = self._states.get(element.bind)
        if state is None or not element.is_setting:
            return
        error = state.input_error or (self.validate(element, state.display) if state.display is not UNSET else None)
        if state.has_draft or error != (state.local_error or None):
            state.local_error = error or ""
            self._notify_state(element.bind)

    def value(self, element_id: str) -> Any:
        """Im Editor gezeigter Wert (Entwurf vor Wunsch vor wirksam)."""
        state = self.state(element_id)
        return deepcopy(state.display) if state.datatype in STRUCTURED_TYPES else state.display

    def values(self) -> dict[str, Any]:
        """Geschwärzte Übersicht aller Werte (für Roh-JSON-Ansichten)."""
        out: dict[str, Any] = {}
        for binding, state in sorted(self._states.items(), key=lambda i: str(i[0])):
            owners = self.tree.by_binding.get(binding, ())
            if owners and all((access := self._compute_access(owner)).locked or not access.visible for owner in owners):
                out[str(binding)] = {"status": "locked"}
                continue
            entry = {
                "status": state.status.value,
                "entwurf": state.draft,
                "übermittelt": state.submitted,
                "angefordert": state.requested,
                "wirksam": state.effective,
                "serverstandard": state.server_default,
                "revision": state.revision,
            }
            entry = {
                k: v for k, v in entry.items()
                if v is not UNSET and (v is not None or state.datatype in STRUCTURED_TYPES and k != "revision")
            }
            entry.update({key: asdict(value) for key, value in (
                ("requested_source", state.requested_source), ("effective_source", state.effective_source),
                ("apply_info", state.apply_info),
            ) if value is not None})
            if state.field_errors:
                entry["field_errors"] = dict(state.field_errors)
            if state.affected_keys:
                entry["affected_keys"] = state.affected_keys
            if state.datatype == "secret":
                entry = {k: ("•••" if k in ("entwurf", "übermittelt") else v) for k, v in entry.items()}
            out[str(binding)] = {
                k: next(iter(self.redactor.redact({binding.key: v}).values())) for k, v in entry.items()
            }
        return out

    # ------------------------------------------------------------------ Validierung
    def validate(self, element: Element, value: Any) -> str | None:
        constraints = self.constraints(element)
        error = validate_selection_change(element.datatype, constraints, value, self.state(element).baseline)
        error = error or editor_representation_error(element.widget, element.datatype, constraints, value) or None
        if error is None and element.datatype == "hotkey" and value:
            if element.options.get("conflict_policy", "error") == "error":
                if owner := self.hotkey_conflict(element, value):
                    error = f"Bereits belegt: {owner}"
        return error

    def hotkey_conflict(self, element: Element, sequence: str) -> str | None:
        """Bekannter Konflikt mit anderen Einstellungen, reservierten oder vom Adapter gemeldeten Kombinationen."""
        return self.known_hotkeys(element).get(sequence.casefold())

    def known_hotkeys(self, element: Element) -> dict[str, str]:
        known: dict[str, str] = {}
        conflicts = element.options.get("conflicts_from")
        if isinstance(conflicts, ChoicesSource):
            for option in self._choices.get(conflicts, ()):
                known[str(option.value).casefold()] = option.label
        for sequence, owner in (element.options.get("reserved") or {}).items():
            known[sequence.casefold()] = owner
        for other in self.tree.settings():
            if other.datatype == "hotkey" and other.bind != element.bind:
                value = self._states[other.bind].display
                if isinstance(value, str) and value:
                    known[value.casefold()] = other.title
        return known

    def _recheck_hotkeys(self) -> None:
        for element in self.tree.settings():
            if element.datatype == "hotkey":
                self._revalidate(element)
                self.state_changed.emit(element.id)

    # ------------------------------------------------------------------ Bearbeitung
    def edit(self, element_id: str, value: Any, *, input_error: str = "") -> bool:
        """Setzt einen Entwurf. ``False``, wenn das Element derzeit nicht bearbeitbar ist."""
        element = self.tree.by_id[element_id]
        if not self.access(element).editable:
            self.log("error", element_id, "Änderung eines nicht bedienbaren Elements verweigert")
            return False
        state = self._states[element.bind]
        if element.datatype in STRUCTURED_TYPES and not is_json_value(value):
            self.log("error", element_id, "Ein endlicher JSON-Wert ist erforderlich")
            return False
        if element.datatype == "secret":
            if isinstance(value, str):
                value = SecretValue(value)
            if isinstance(value, SecretValue):
                self.redactor.register(value)
                if not value and not input_error:
                    # Leere Eingabe heißt „unverändert lassen“.
                    state.discard()
                    self._after_edit(element, "Entwurf verworfen")
                    return True
        state.edit(deepcopy(value) if element.datatype in STRUCTURED_TYPES else value)
        state.input_error = input_error if state.has_draft else ""
        state.local_error = state.input_error or ((self.validate(element, value) or "") if state.has_draft else "")
        self._after_edit(element, "Bearbeitet", {"wert": value} if element.datatype != "secret" else {"wert": "•••"})
        if element.apply == "immediate" and state.has_draft and not state.local_error:
            self._schedule_immediate(element.bind)
        return True

    def discard(self, element_id: str) -> None:
        element = self.tree.by_id[element_id]
        state = self._states[element.bind]
        state.discard()
        self._queued.pop(element.bind, None)
        self._after_edit(element, "Entwurf verworfen")
        for owner in self.tree.by_binding.get(element.bind, ()):
            self.draft_discarded.emit(owner.id)

    def _draft_checkpoint(self, element: Element) -> tuple:
        state = self.state(element)
        return (state.epoch, state.draft, state.input_error, state.problem, state.problem_message,
                state._base_revision, state.external_change, state.baseline)

    def _restore_draft(self, element: Element, checkpoint: tuple, generation: int) -> None:
        """Verwirft lokale Bearbeitung seit dem Öffnen, ohne eine Übermittlung auszulösen."""
        state = self.state(element)
        epoch, draft, error, problem, message, revision, external, baseline = checkpoint
        if state._draft_generation != generation or not self.access(element).editable:
            return
        # Eine schon gestartete Übermittlung bleibt bestehen.
        if state.epoch != epoch:
            return
        state.discard()
        if draft is not UNSET and not state.equal(draft, state.baseline):
            state.draft, state.input_error = draft, error
            state._base_revision = revision
            state.external_change = external or not state.equal(baseline, state.baseline)
        state.problem, state.problem_message = problem, message
        state.local_error = state.input_error or (
            (self.validate(element, state.display) or "") if state.display is not UNSET else ""
        )
        if timer := self._immediate.get(element.bind):
            timer.stop()
        self._queued.pop(element.bind, None)
        self._after_edit(element, "Bearbeitung verworfen")

    def discard_all(self) -> None:
        """Verwirft alle nicht eingereichten Entwürfe (Abbrechen)."""
        for binding, state in self._states.items():
            elements = self.tree.by_binding.get(binding, [])
            if state.has_draft or state.local_error:
                state.discard()
                if elements:
                    self._after_edit(elements[0], "Entwurf verworfen")
            for owner in elements:
                self.draft_discarded.emit(owner.id)
        self._queued.clear()
        for timer in self._immediate.values():
            timer.stop()

    def _after_edit(self, element: Element, message: str, data: Any = None) -> None:
        self.log("edit", element.path, message, data)
        self._notify_state(element.bind)
        if element.datatype == "hotkey":
            self._recheck_hotkeys()
        self._recompute_access()

    def _schedule_immediate(self, binding: Binding) -> None:
        timer = self._immediate.get(binding)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self._submit_immediate(binding))
            self._immediate[binding] = timer
        timer.start(int(self.immediate_delay * 1000))

    def _submit_immediate(self, binding: Binding) -> None:
        state = self._states[binding]
        element = self._editable_element(binding)
        if element is None or not state.has_draft or state.local_error:
            return
        if state.in_flight:
            self._queued[binding] = state.draft
        else:
            self._write({binding.adapter: [binding]}, None)

    @property
    def dirty(self) -> bool:
        return any(s.has_draft for s in self._states.values())

    def drafts(self, *, apply: str | None = None) -> list[Element]:
        """Elemente mit nicht übernommenem Entwurf."""
        out = []
        for binding, state in self._states.items():
            if state.has_draft:
                element = self._primary_element(binding)
                if element is not None and (apply is None or element.apply == apply):
                    out.append(element)
        return out

    def _primary_element(self, binding: Binding) -> Element | None:
        elements = [e for e in self.tree.by_binding.get(binding, []) if e.is_setting]
        return self._editable_element(binding) or (elements[0] if elements else None)

    def _editable_element(self, binding: Binding) -> Element | None:
        for element in self.tree.by_binding.get(binding, []):
            if element.is_setting and self.access(element).editable:
                return element
        return None

    # ------------------------------------------------------------------ Übernehmen
    def submit(self) -> SubmissionReport:
        """Übermittelt alle Entwürfe mit ``apply`` ≠ ``explicit``.

        Ist eine bedienbare Eingabe ungültig, wird nichts übermittelt. Das
        zurückgegebene Objekt wird fortlaufend ergänzt und nach Abschluss mit
        :attr:`submission_finished` gemeldet (``finished`` ist dann gesetzt).
        """
        submission = _Submission(SubmissionReport())
        groups: dict[str, list[Binding]] = {}
        waiting: list[Binding] = []
        for binding, state in self._states.items():
            if not state.has_draft:
                # Bereits laufende Übermittlungen gehören zum Ergebnis dazu.
                if state.in_flight and (element := self._primary_element(binding)) and element.apply != "explicit":
                    waiting.append(binding)
                continue
            element = self._primary_element(binding)
            if element is None or element.apply == "explicit":
                continue
            editable = self._editable_element(binding)
            if editable is None:
                submission.report.withheld.append(element.id)
            elif state.local_error:
                submission.report.invalid.append(editable.id)
            elif state.in_flight:
                self._queued[binding] = state.draft
                waiting.append(binding)
            else:
                groups.setdefault(binding.adapter, []).append(binding)
        if submission.report.invalid:
            for binding in waiting:
                self._queued.pop(binding, None)
            self.log("submit", "", submission.report.summary(), submission.report.invalid)
            submission.report.finished = True
            self.submission_finished.emit(submission.report)
            return submission.report
        if submission.report.withheld:
            self.log("submit", "", "Nicht bedienbare Entwürfe zurückgehalten", submission.report.withheld)
        self._submissions.append(submission)
        submission.open.update(waiting)
        for bindings in groups.values():
            submission.open.update(bindings)
        self._write(groups, submission)
        submission.collecting = False
        if not submission.open:
            self._finish_submission(submission)
        return submission.report

    def _epochs(self, adapter: str) -> dict[str, int]:
        return {binding.key: state.epoch for binding, state in self._states.items() if binding.adapter == adapter}

    def _write(self, groups: dict[str, list[Binding]], submission: _Submission | None) -> None:
        for adapter, bindings in groups.items():
            requests: list[WriteRequest] = []
            tokens: dict[str, int] = {}
            for binding in bindings:
                token = next(self._ids)
                request = self._states[binding].begin_submit(token)
                tokens[binding.key] = token
                requests.append(WriteRequest(binding.key, request.value, request.base_revision))
            self.log(
                "submit",
                adapter,
                f"{len(requests)} Änderung(en) übermittelt",
                {r.key: ("•••" if self._states[Binding(adapter, r.key)].datatype == "secret" else r.value) for r in requests},
            )
            for binding in bindings:
                self._notify_state(binding)
            epochs = self._epochs(adapter)
            self._call(
                adapter,
                "write",
                lambda a, r=tuple(requests): a.write(r),
                lambda result, exc, n=adapter, t=tokens, e=epochs: self._written(n, t, result, exc, e),
            )

    def _written(self, adapter: str, tokens: dict[str, int], result: Any, exc: BaseException | None,
                 epochs: Mapping[str, int]) -> None:
        results: dict[str, WriteResult] = {}
        if exc is None:
            for item in _items(result):
                if isinstance(item, WriteResult) and item.key in tokens:
                    if item.report is not None:
                        if any(self._secret_binding(Binding(adapter, key)) for key in (item.key, item.report.key)):
                            self._register_secret_fields(self.redactor, item.report)
                    if item.details is not None:
                        self._register_report_secrets(adapter, item.details.reports)
                    results[item.key] = item
        reread: list[str] = []
        denied = False
        for key, token in tokens.items():
            outcome = results.get(key)
            if outcome is None:
                outcome = self._write_failure(key, exc)
            binding = Binding(adapter, key)
            state = self._states.get(binding)
            if state is None or token != state.token:
                self.log("late", str(binding), "Verspätetes Schreibergebnis verworfen")
                continue
            if outcome.report is not None and outcome.report.key == key:
                outcome = replace(outcome, report=self._sanitize(state, outcome.report))
            if outcome.details is not None:
                side_reports = self._result_reports(
                    adapter, (r for r in outcome.details.reports if r.key not in tokens), epochs)
                outcome = replace(outcome, details=self._sanitize_details(outcome.details, side_reports))
            outcome = replace(outcome, message=self.redactor.scrub_message(outcome.message))
            settled = state._finish_submit(token, outcome)
            if settled is None:
                self.log("late", str(binding), "Verspätetes Ergebnis verworfen", {"ergebnis": outcome.status})
                continue
            outcome = settled
            if state.has_draft:
                element = self._primary_element(binding)
                if element is not None:
                    state.local_error = self.validate(element, state.draft) or ""
            self.log("result", str(binding), outcome.message or outcome.status.value, {"ergebnis": outcome.status})
            denied = denied or outcome.status is WriteStatus.DENIED
            if outcome.status is WriteStatus.UNKNOWN:
                reread.append(key)
            self._notify_state(binding)
            self._settle(binding, outcome)
        if denied:
            self._after_denied(adapter, [k for k, r in results.items() if r.status is WriteStatus.DENIED])
        if reread:
            # Ausgang unklar: tatsächlichen Stand ermitteln statt Erfolg oder Misserfolg zu behaupten.
            self._read(adapter, reread)
        self._recheck_hotkeys()
        self._recompute_access()

    def _write_failure(self, key: str, exc: BaseException | None) -> WriteResult:
        if exc is None:
            return WriteResult(key, WriteStatus.UNKNOWN, "Der Adapter hat kein Ergebnis gemeldet")
        text = self._scrub_exception(exc)
        if isinstance(exc, PermissionDenied):
            return WriteResult(key, WriteStatus.DENIED, text)
        if isinstance(exc, AdapterUnavailable):
            return WriteResult(key, WriteStatus.FAILED, f"Nicht übermittelt: {text}")
        if isinstance(exc, AdapterError) and not isinstance(exc, OutcomeUnknown):
            return WriteResult(key, WriteStatus.REJECTED, text)
        return WriteResult(key, WriteStatus.UNKNOWN, f"Ausgang unklar: {text}")

    def _settle(self, binding: Binding, outcome: WriteResult) -> None:
        """Trägt ein Ergebnis in offene Übernahmen ein und startet vorgemerkte Folgeänderungen."""
        state = self._states[binding]
        queued = self._queued.pop(binding, UNSET)
        follow_up = (outcome.status is not WriteStatus.UNKNOWN and queued is not UNSET
                     and state.has_draft and state.equal(state.draft, queued) and not state.local_error)
        if follow_up and self._editable_element(binding) is not None:
            self._write({binding.adapter: [binding]}, None)
            return
        element = self._primary_element(binding)
        for submission in list(self._submissions):
            if binding in submission.open:
                submission.open.discard(binding)
                if element is not None:
                    submission.report.results[element.id] = outcome
                if not submission.open and not submission.collecting:
                    self._finish_submission(submission)

    def _finish_submission(self, submission: _Submission) -> None:
        if submission in self._submissions:
            self._submissions.remove(submission)
        submission.report.finished = True
        self.log("submit", "", f"Ergebnis: {submission.report.summary()}")
        self.submission_finished.emit(submission.report)

    def _after_denied(self, adapter: str, keys: Iterable[str]) -> None:
        """Der Adapter verweigert: betroffene Freigaben gelten nicht mehr."""
        scopes: set[ScopeRef] = set()
        for key in keys:
            binding = Binding(adapter, key)
            meta = self._meta.get(binding)
            if meta is not None and meta.permission:
                scopes.add(ScopeRef(adapter, meta.permission))
            for element in self.tree.by_binding.get(binding, []):
                scopes.update(g.payload for g in element.guards if g.kind == "scope" and g.payload.adapter == adapter)
        for scope in scopes:
            if self._auth.get(scope, AuthState()).status is AuthStatus.GRANTED:
                self._revoke(scope, "Der Adapter hat die Berechtigung verweigert")

    def submit_explicit(self, element_id: str) -> bool:
        """Übernimmt ein Element mit eigener Übernahmeaktion (z. B. Verbinden)."""
        element = self.tree.by_id[element_id]
        ref = element.actions.get("apply")
        state = self._states[element.bind]
        if ref is None or not self.access(element).editable or state.in_flight or state.input_error:
            return False
        value = state.display
        error = self.validate(element, value) if value is not UNSET else "Kein Wert vorhanden"
        if error:
            state.local_error = error
            self._notify_state(element.bind)
            return False
        if not state.has_draft:
            # Bewusstes erneutes Verbinden mit unverändertem Wert.
            state.draft = value
        token = next(self._ids)
        state.begin_submit(token)
        self._notify_state(element.bind)

        def finished(result: ActionResult) -> None:
            status = result.status or (WriteStatus.APPLIED if result.ok else
                                       WriteStatus.UNKNOWN if isinstance(result, _UnknownResult) else WriteStatus.REJECTED)
            report = None
            if result.details is not None:
                confirmation = next((r for r in reversed(result.details.reports) if r.key == element.bind.key), None)
                if ref.adapter == element.bind.adapter and confirmation is not None:
                    report = ValueReport(
                        element.bind.key, effective=state.effective if confirmation.effective is not UNSET else UNSET,
                        requested=state.requested if confirmation.requested is not UNSET else UNSET,
                        default=state.server_default,
                        revision=state.revision, available=state.available, message=state.message,
                        effective_from=state.effective_from, sequence=state.sequence, requested_source=state.requested_source,
                        effective_source=state.effective_source, apply_info=state.apply_info, authoritative=True,
                    )
            outcome = state._finish_submit(token, WriteResult(element.bind.key, status, result.message, report, result.details))
            if outcome is not None:
                self.log("result", str(element.bind), outcome.message or outcome.status.value, {"ergebnis": outcome.status})
                self._notify_state(element.bind)
                self._settle(element.bind, outcome)
                if outcome.status is WriteStatus.UNKNOWN:
                    self._read(element.bind.adapter, [element.bind.key])

        self._invoke(element, ref, {"value": value}, finished)
        return True

    # ------------------------------------------------------------------ Aktionen
    def register_action(self, name: str, handler: Callable[[Mapping[str, Any]], ActionResult | None]) -> None:
        """Registriert eine Anwendungsaktion (Aufruf im GUI-Thread, z. B. zum Öffnen eines Fensters)."""
        self._app_actions[name] = handler

    def action_state(self, element_id: str) -> ActionState:
        return self._actions.setdefault(element_id, ActionState())

    def operations(self, element: Element | str) -> Mapping[str, OperationMeta]:
        """Liefert die für eine sichtbare Bindung angebotenen Operationsmetadaten."""
        if isinstance(element, str):
            element = self.tree.by_id[element]
        if element.bind is None or element.bind.adapter in self._metadata_pending:
            return {}
        access = self._compute_access(element)
        meta = self._meta.get(element.bind)
        if meta is None or not access.visible or access.locked or self._scope_concealed(element):
            return {}
        return dict(meta.operations)

    def _bound_operation(self, ref: ActionRef) -> tuple[Element | None, OperationMeta | None, str]:
        target = self.tree.by_id.get(ref.setting)
        if target is None or not target.is_setting or target.bind is None:
            return target, None, "Die Operation benötigt eine gebundene Einstellung"
        binding = target.bind
        capability = self.operations(target).get(ref.operation)
        if capability is None:
            return target, None, "Operation für diese Bindung nicht angeboten"
        if not capability.available:
            return target, capability, capability.reason or "Operation derzeit nicht verfügbar"
        access = self._compute_access(target)
        missing_permission = any(g.kind == "scope" and not self.permission_granted(g.payload.adapter, g.payload.scope)
                                 for g in target.guards)
        if (missing_permission or capability.permission
                and not self.permission_granted(binding.adapter, capability.permission)):
            return target, capability, "Berechtigung für diese Operation fehlt"
        if not access.enabled or capability.mutating and not access.editable:
            return target, capability, "Gebundene Einstellung erlaubt diese Operation derzeit nicht"
        state = self._states[binding]
        if binding in self._bound_actions or state.in_flight:
            return target, capability, "Für diese Bindung läuft bereits eine Übermittlung"
        if capability.requires_revision and state.revision is None:
            return target, capability, "Keine bestätigte Basisrevision vorhanden"
        for source_id in ref.params_from.values():
            source = self.tree.by_id[source_id]
            source_access = self._compute_access(source)
            if (not source_access.visible or source_access.locked or self._scope_concealed(source)
                    or self.state(source).local_error):
                return target, capability, "Eingabe ist ungültig oder nicht verfügbar"
        for name in capability.required_params:
            if name in ref.params_from:
                if self.condition_value(ref.params_from[name], "draft") is UNSET:
                    return target, capability, "Benötigte Eingabe ist nicht verfügbar"
            elif name not in ref.params:
                return target, capability, "Benötigte Eingabe fehlt"
        return target, capability, ""

    def trigger(self, element_id: str) -> bool:
        """Löst die Aktion eines Aktionselements aus."""
        element = self.tree.by_id[element_id]
        if element.action is None or not self._compute_access(element).editable or self.action_state(element_id).busy:
            return False
        return self._invoke(element, element.action, {}, None)

    def run_element_action(
        self, element_id: str, name: str, params: Mapping[str, Any], done: Callable[[ActionResult], None]
    ) -> bool:
        """Führt eine benannte Elementaktion (z. B. ``test``) aus, ohne den Wert zu verändern."""
        element = self.tree.by_id[element_id]
        ref = element.actions.get(name)
        if ref is None or not self.access(element).editable:
            return False
        return self._invoke(element, ref, dict(params), done, track=False)

    def _invoke(
        self,
        element: Element,
        ref: ActionRef,
        extra: Mapping[str, Any],
        done: Callable[[ActionResult], None] | None,
        track: bool = True,
    ) -> bool:
        adapter, name = ref.adapter, ref.name
        params: dict[str, Any] = dict(ref.params)
        target_binding = None
        permissions: set[ScopeRef] = set()
        context_adapters = {adapter}
        if ref.operation is not None:
            target, capability, problem = self._bound_operation(ref)
            if problem:
                return False
            target_binding = target.bind
            adapter, name = target_binding.adapter, capability.action
            params.update(key=target_binding.key, operation=ref.operation)
            if capability.requires_revision:
                params["base_revision"] = self._states[target_binding].revision
            if capability.permission:
                permissions.add(ScopeRef(adapter, capability.permission))
            for owner in (element, target, *(self.tree.by_id[id_] for id_ in ref.params_from.values())):
                access = self._compute_access(owner)
                if not access.visible or access.locked or self._scope_concealed(owner):
                    return False
                guards = {guard.payload for guard in owner.guards if guard.kind == "scope"}
                if any(not self.permission_granted(scope.adapter, scope.scope) for scope in guards):
                    return False
                permissions.update(guards)
                if owner.bind is not None:
                    context_adapters.add(owner.bind.adapter)
                meta = self._meta.get(owner.bind)
                if meta is not None and meta.permission:
                    permissions.add(ScopeRef(owner.bind.adapter, meta.permission))
        for param, setting_id in ref.params_from.items():
            value = self.condition_value(setting_id, "draft")
            if value is not UNSET:
                params[param] = value
            elif target_binding is None:
                params[param] = None
        if target_binding is None:
            params.update(extra)
        elif extra:
            return False
        if target_binding is not None:
            params = deepcopy(params)
            self._bound_actions.add(target_binding)
        context_adapters.update(scope.adapter for scope in permissions)
        contexts = {name: self._context.get(name, 0) for name in context_adapters}
        metadata_generation = self._metadata_generation.get(adapter, 0)
        permission_generations = {scope: self._auth[scope].generation for scope in permissions}
        epochs = self._epochs(adapter) if adapter is not None else {}

        def same_context() -> bool:
            return all(self._context.get(name, 0) == value for name, value in contexts.items())

        def permission_current() -> bool:
            return all(self.permission_granted(scope.adapter, scope.scope)
                       and self._auth[scope].generation == generation
                       for scope, generation in permission_generations.items())

        state = self.action_state(element.id) if track else ActionState()
        state.busy = True
        state.result = None
        self.log("action", element.path, f"Aktion „{name}“ ausgelöst", params)
        self.action_changed.emit(element.id)
        if target_binding is not None:
            self._recompute_access()

        def finished(result: Any, exc: BaseException | None) -> None:
            context_current = same_context()
            authorized = permission_current()
            if target_binding is not None:
                self._bound_actions.discard(target_binding)
                if not context_current or not authorized:
                    result = ActionResult(False, "Kontext oder Berechtigung gewechselt – Ausgang unklar",
                                          status=WriteStatus.UNKNOWN)
                    exc = None
            if exc is not None:
                text = self._scrub_exception(exc)
                kind = _UnknownResult if not isinstance(exc, AdapterError) or isinstance(exc, OutcomeUnknown) else ActionResult
                result = kind(False, text, status=WriteStatus.UNKNOWN if kind is _UnknownResult else None)
            elif not isinstance(result, ActionResult):
                if target_binding is not None:
                    result = ActionResult(False, "Keine gültige Antwort – Ausgang unklar", status=WriteStatus.UNKNOWN)
                else:
                    result = ActionResult(True, "" if result is None else str(result))
            fallback = f"{'Erfolgreich' if result.ok else 'Fehlgeschlagen'} – {WITHHELD}"
            if result.status is not None and result.status not in (WriteStatus.APPLIED, WriteStatus.PENDING):
                result = replace(result, ok=False)
            if result.details is not None:
                if context_current and authorized and adapter is not None:
                    self._register_report_secrets(adapter, result.details.reports)
                    reports = self._result_reports(adapter, result.details.reports, epochs)
                    result = replace(result, details=self._sanitize_details(result.details, reports))
                else:
                    result = replace(result, details=None)
            default_message = "Ausgang unklar" if result.status is WriteStatus.UNKNOWN else ""
            result = replace(result, message=self.redactor.scrub_message(result.message or default_message, fallback))
            state.busy = False
            state.result = result
            state.finished_at = datetime.now()
            self.log("action_result", element.path, result.message or ("Erfolg" if result.ok else "Fehler"),
                     {"ok": result.ok, "daten": result.data}, external=True)  # fmt: skip
            self.action_changed.emit(element.id)
            if done is not None:
                done(result)
            if target_binding is not None:
                if context_current and authorized and result.status is WriteStatus.UNKNOWN:
                    self._read(adapter, [target_binding.key])
                self._recheck_hotkeys()
                self._recompute_access()
            elif result.details is not None:
                self._recheck_hotkeys()
                self._recompute_access()

        if adapter is None:
            handler = self._app_actions.get(name)
            if handler is None:
                finished(None, AdapterError(f"Aktion „{name}“ ist nicht registriert"))
                return True
            try:
                finished(handler(params), None)
            except Exception as exc:  # noqa: BLE001 – Fehler wird als Ergebnis angezeigt
                finished(None, exc)
            return True

        def invoke(target: SettingsAdapter) -> ActionResult:
            if target_binding is not None:
                if not same_context():
                    raise _ContextSwitched("Bindungskontext hat vor Ausführung gewechselt")
                if not permission_current():
                    raise PermissionDenied("Berechtigung vor Ausführung entzogen")
                if self._metadata_generation.get(adapter, 0) != metadata_generation:
                    raise AdapterUnavailable("Operationsmetadaten wurden vor Ausführung geändert")
            return target.invoke(name, params)

        self._call(adapter, "action" if target_binding is None else "bound_action", invoke, finished)
        return True

    # ------------------------------------------------------------------ Berechtigungen
    def auth(self, scope: ScopeRef) -> AuthState:
        return self._auth.setdefault(scope, AuthState(external=True))

    def authenticate(self, element_id: str, credentials: Mapping[str, str | SecretValue]) -> bool:
        """Übergibt Zugangsdaten zur Prüfung; die Freigabe folgt erst nach Bestätigung."""
        element = self.tree.by_id[element_id]
        spec = element.auth
        if spec is None or spec.mode != "credentials" or not self.auth_area_access(element).editable:
            return False
        scope = spec.scope
        secrets: dict[str, SecretValue] = {}
        for name, value in credentials.items():
            secret = value if isinstance(value, SecretValue) else SecretValue(value)
            self.redactor.register(secret)
            secrets[name] = secret
        state = self.auth(scope)
        state.generation += 1
        generation = state.generation
        self._set_auth(scope, AuthStatus.CHECKING, "Zugangsdaten werden geprüft …")

        def done(result: Any, exc: BaseException | None) -> None:
            if state.generation != generation:
                self._discard_late_grant(scope, result)
                return
            if exc is not None:
                self._set_auth(scope, AuthStatus.FAILED, self._scrub_exception(exc))
                if isinstance(exc, OutcomeUnknown) or not isinstance(exc, AdapterError):
                    self._release(scope)
            elif isinstance(result, AuthResult) and result.granted is True:
                self._set_auth(scope, AuthStatus.GRANTED, self.redactor.scrub_message(result.message, f"Freigegeben – {WITHHELD}"))
            else:
                message = getattr(result, "message", "") or "Zugangsdaten nicht akzeptiert"
                self._set_auth(scope, AuthStatus.FAILED, self.redactor.scrub_message(message, f"Zugangsdaten nicht akzeptiert – {WITHHELD}"))

        self._call(
            scope.adapter,
            "authenticate",
            lambda a: a.authenticate(scope.scope, secrets),
            done,
            late=lambda result: self._discard_late_grant(scope, result),
        )
        return True

    def _discard_late_grant(self, scope: ScopeRef, result: Any) -> None:
        self.log("late", str(scope), "Verspätete Authentifizierungsantwort verworfen")
        if getattr(result, "granted", False) and self.auth(scope).status not in (AuthStatus.GRANTED, AuthStatus.CHECKING):
            self._release(scope)

    def _release(self, scope: ScopeRef) -> None:
        """Lässt den Adapter eine nicht mehr gewollte Freigabe zurückgeben."""
        def done(result: Any, exc: BaseException | None) -> None:
            if exc is not None:
                self.log("error", str(scope), f"Rückgabe der Berechtigung fehlgeschlagen: {self._scrub_exception(exc)}")

        if scope.adapter in self._runners:
            self._call(scope.adapter, "revoke", lambda a: a.revoke(scope.scope), done)

    def lock(self, scope: ScopeRef, reason: str = "Gesperrt") -> None:
        """Sperrt bzw. meldet ab; laufende Prüfungen werden gegenstandslos."""
        state = self.auth(scope)
        if state.status in (AuthStatus.LOCKED, AuthStatus.FAILED):
            if state.status is AuthStatus.FAILED:
                self._set_auth(scope, AuthStatus.LOCKED, "")
            return
        self._revoke(scope, reason)
        self._release(scope)

    def _revoke(self, scope: ScopeRef, reason: str) -> None:
        self.auth(scope).generation += 1
        self._set_auth(scope, AuthStatus.LOCKED, reason)

    def _take_permission(self, scope: ScopeRef, granted: bool, reason: str) -> None:
        state = self.auth(scope)
        if granted:
            # Meldungen geben nur extern verwaltete Berechtigungen frei; sonst entscheidet allein die Prüfung.
            if state.external and state.status is not AuthStatus.GRANTED:
                state.generation += 1
                self._set_auth(scope, AuthStatus.GRANTED, reason)
        elif state.external or state.status is AuthStatus.GRANTED:
            if state.status is not AuthStatus.LOCKED or reason:
                self._revoke(scope, reason or "Berechtigung nicht erteilt")

    def _set_auth(self, scope: ScopeRef, status: AuthStatus, message: str) -> None:
        state = self.auth(scope)
        changed = (state.status, state.message) != (status, message)
        state.status, state.message = status, message
        if changed:
            self.log("auth", str(scope), message or status.value, {"status": status})
        self.auth_changed.emit(scope.adapter, scope.scope)
        self._recompute_access()

    def permission_granted(self, adapter: str, scope: str) -> bool:
        state = self._auth.get(ScopeRef(adapter, scope))
        return state is not None and state.status is AuthStatus.GRANTED

    # ------------------------------------------------------------------ Bedienbarkeit
    def condition_value(self, element_id: str, of: str) -> Any:
        element = self.tree.by_id.get(element_id)
        state = self._states.get(element.bind) if element is not None and element.bind else None
        if state is None or not state.available or self._scope_concealed(element):
            return UNSET
        if of == "effective":
            return state.effective
        if of == "requested":
            return state.baseline
        return state.display

    def _scope_concealed(self, element: Element) -> bool:
        for guard in element.guards:
            if (guard.kind == "scope" and guard.display != "read_only" and
                    not self.permission_granted(guard.payload.adapter, guard.payload.scope)):
                return True
        meta = self._meta.get(element.bind)
        if meta is None or not meta.permission or self.permission_granted(element.bind.adapter, meta.permission):
            return False
        scope = ScopeRef(element.bind.adapter, meta.permission)
        return not any(g.kind == "scope" and g.payload == scope and g.display == "read_only" for g in element.guards)

    def adapter_status_name(self, adapter: str) -> str:
        return self._status.get(adapter, ("unknown", ""))[0]

    def adapter_status(self, adapter: str) -> tuple[str, str]:
        return self._status.get(adapter, ("unknown", ""))

    def access(self, element: Element | str) -> Access:
        element_id = element if isinstance(element, str) else element.id
        cached = self._access.get(element_id)
        if cached is None:
            cached = self._access[element_id] = self._compute_access(self.tree.by_id[element_id])
        return cached

    def auth_area_access(self, element: Element) -> Access:
        """Bedienbarkeit des Authentifizierungsbereichs (ohne die eigene Sperre)."""
        return self._compute_access(element)

    def _visible(self, element: Element) -> bool:
        node: Element | None = element
        while node is not None:
            if not evaluate(node.visible, self):
                return False
            node = node.parent
        return True

    def _compute_access(self, element: Element) -> Access:
        visible = self._visible(element)
        enabled, read_only, locked = True, False, False
        reasons: list[str] = []

        def because(text: str) -> None:
            if text not in reasons:
                reasons.append(text)

        for guard in element.guards:
            owner = self.tree.by_id.get(guard.owner)
            owner_title = owner.title if owner is not None else guard.owner
            if guard.kind == "scope":
                if not self.permission_granted(guard.payload.adapter, guard.payload.scope):
                    if guard.display == "hidden":
                        visible = False
                    if guard.display == "read_only":
                        read_only = True
                    else:
                        locked = True
                    because(f"Gesperrt: Berechtigung „{guard.payload.scope}“ fehlt ({owner_title})")
            elif guard.kind == "enabled":
                if not evaluate(guard.payload, self):
                    enabled = False
                    because("Deaktiviert" if guard.payload is False else "Deaktiviert: Voraussetzung nicht erfüllt")
            elif evaluate(guard.payload, self):
                read_only = True
                because("Schreibgeschützt")
        if element.bind is not None:
            binding = element.bind
            state = self._states[binding]
            meta = self._meta.get(binding)
            if binding in self._bound_actions:
                read_only = True
                because("Für diese Bindung läuft eine Operation")
            if not state.available:
                enabled = False
                because(f"Nicht verfügbar: {state.message}" if state.message else "Nicht verfügbar")
            elif not state.known:
                enabled = False
                because("Wert wird geladen")
            representation = editor_representation_error(
                element.widget, element.datatype, self.constraints(element), state.baseline)
            if element.widget == "structure_view":
                representation = "Für diesen Strukturtyp steht eine Leseansicht zur Verfügung"
            if problem := self._meta_problems.get(binding) or self._constraint_problems.get(element.id) or representation:
                read_only = True
                because(f"Nicht editierbar: {problem}")
            if meta is not None:
                if element.is_setting and not meta.writable:
                    read_only = True
                    because("Vom Adapter als schreibgeschützt gemeldet")
                if meta.permission and not self.permission_granted(binding.adapter, meta.permission):
                    scope = ScopeRef(binding.adapter, meta.permission)
                    # Regelt bereits ein Container diese Berechtigung, gilt dessen Sperrdarstellung.
                    if not any(g.kind == "scope" and g.payload == scope for g in element.guards):
                        locked = True
                        because(f"Gesperrt: Berechtigung „{meta.permission}“ fehlt")
            elif element.origin == "metadata":
                read_only = True
                because("Keine Metadaten verfügbar")
        for ref in element.action_refs():
            if ref.operation is not None:
                _, _, problem = self._bound_operation(ref)
                if problem:
                    enabled = False
                    because(problem)
            if ref.adapter is not None and ref.adapter not in self.adapters:
                enabled = False
                because(f"Adapter „{ref.adapter}“ ist nicht angebunden")
        return Access(visible, enabled, read_only, locked, tuple(reasons))

    def _recompute_access(self, *, notify: bool = True) -> None:
        for element in self.tree.walk():
            new = self._compute_access(element)
            old = self._access.get(element.id)
            if new != old:
                self._access[element.id] = new
                if notify:
                    self.access_changed.emit(element.id)

    # ------------------------------------------------------------------ Adaptermeldungen
    def _set_status(self, adapter: str, status: str, message: str, *, implicit: bool = False) -> None:
        if implicit and self._status.get(adapter, ("", ""))[0] == status:
            return
        if self._status.get(adapter) == (status, message):
            return
        self._status[adapter] = (status, message)
        self.log("status", adapter, f"{status}{': ' + message if message else ''}")
        self.adapter_status_changed.emit(adapter)
        self._recompute_access()

    @Slot(str, object)
    def _on_adapter_event(self, adapter: str, event: AdapterEvent) -> None:
        if self._closed:
            return
        if isinstance(event, ValuesChanged):
            self._register_report_secrets(adapter, event.reports)
            for report in event.reports:
                self._take_report(Binding(adapter, report.key), report, None)
            self._recheck_hotkeys()
            self._recompute_access()
        elif isinstance(event, ChoicesChanged):
            for source in {s for e in self.tree.walk() for s in self._choice_sources(e)}:
                if source == ChoicesSource(adapter, event.list_name):
                    self._fetch_choices(source)
        elif isinstance(event, PermissionChanged):
            reason = self.redactor.scrub_message(event.reason)
            self.log("permission", f"{adapter}:{event.scope}", reason or ("erteilt" if event.granted else "entzogen"))
            self._take_permission(ScopeRef(adapter, event.scope), event.granted, reason)
        elif isinstance(event, StatusChanged):
            self._set_status(adapter, event.status, self.redactor.scrub_message(event.message))
        elif isinstance(event, ContextChanged):
            self._context_changed(adapter, self.redactor.scrub_message(event.reason))
        elif isinstance(event, MetadataChanged):
            self._refresh(adapter)

    def _context_changed(self, adapter: str, reason: str) -> None:
        self.log("context", adapter, reason or "Verbindungskontext gewechselt")
        self._context[adapter] = self._context.get(adapter, 0) + 1
        for scope in [s for s in self._auth if s.adapter == adapter]:
            self._revoke(scope, "Verbindungskontext gewechselt – erneute Freigabe erforderlich")
        for op_id, op in list(self._ops.items()):
            if op.adapter == adapter and op.kind == "bound_action":
                self._finish(op_id, None, _ContextSwitched("Verbindungskontext hat gewechselt"))
            elif op.adapter == adapter and op.kind in ("read", "describe", "choices", "authenticate"):
                if op.late is not None:
                    self._late[op_id] = op.late
                if op.timer:
                    op.timer.stop()
                del self._ops[op_id]
        for binding, state in self._states.items():
            if binding.adapter != adapter:
                continue
            element = self._primary_element(binding)
            if state.in_flight and (element is None or element.apply != "explicit"):
                state.invalidate_in_flight("Verbindungskontext während der Übermittlung gewechselt")
                self._settle(binding, WriteResult(binding.key, WriteStatus.UNKNOWN, state.problem_message))
            state.reset_context()
            self._notify_state(binding)
        self._forget_metadata(adapter)
        self._described[adapter] = False
        self._recompute_constraints()
        self._recompute_access()
        self._update_busy()
        self._refresh(adapter)

