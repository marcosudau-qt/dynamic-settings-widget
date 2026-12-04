"""Zustandsmodell eines gebundenen Werts (ohne Qt).

Unterschieden werden Entwurf, laufende Übermittlung, angeforderter und wirksamer
Wert. Jede Übermittlung trägt ein Token, jeder Abruf eine Epoche: verspätete
Antworten können dadurch weder Entwürfe noch neuere Ergebnisse überschreiben.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from .common import SECRET_SET, UNSET, SecretValue
from .datatypes import values_equal


class Status(str, Enum):
    LOADING = "loading"
    CLEAN = "clean"
    MODIFIED = "modified"
    SUBMITTING = "submitting"
    PENDING = "pending"
    INVALID = "invalid"
    REJECTED = "rejected"
    CONFLICT = "conflict"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


class WriteStatus(str, Enum):
    APPLIED = "applied"
    PENDING = "pending"
    REJECTED = "rejected"
    DENIED = "denied"  # fehlende Berechtigung
    CONFLICT = "conflict"
    FAILED = "failed"  # sicher nicht übermittelt
    UNKNOWN = "unknown"  # Ausgang unklar


@dataclass(frozen=True)
class ValueReport:
    """Vom Adapter gemeldeter Stand eines Werts.

    ``revision`` zählt angenommene Schreibvorgänge (nicht das Wirksamwerden)
    und dient der Erkennung fremder Änderungen. ``sequence`` wächst bei *jeder*
    Zustandsänderung des Adapters und ordnet Meldungen, die sich überholen.
    """

    key: str
    effective: Any = UNSET
    requested: Any = UNSET
    default: Any = UNSET
    revision: int | None = None
    available: bool = True
    message: str = ""
    effective_from: str = ""
    sequence: int | None = None


@dataclass(frozen=True)
class WriteRequest:
    key: str
    value: Any
    base_revision: int | None = None


@dataclass(frozen=True)
class WriteResult:
    key: str
    status: WriteStatus
    message: str = ""
    report: ValueReport | None = None


@dataclass
class ValueState:
    """Zustand einer Bindung."""

    datatype: str = "string"
    draft: Any = UNSET
    submitted: Any = UNSET
    requested: Any = UNSET
    effective: Any = UNSET
    server_default: Any = UNSET
    revision: int | None = None
    sequence: int | None = None
    available: bool = True
    message: str = ""
    effective_from: str = ""
    problem: Status | None = None  # REJECTED, CONFLICT oder UNKNOWN
    problem_message: str = ""
    local_error: str = ""
    input_error: str = ""  # vom Editor gemeldet: Eingabe ergibt keinen Wert
    external_change: bool = False
    token: int | None = None
    epoch: int = 0
    updated_at: datetime | None = None
    _base_revision: int | None = field(default=None, repr=False)
    _draft_generation: int = field(default=0, init=False, repr=False, compare=False)

    # -- abgeleitete Werte -----------------------------------------------------------
    @property
    def baseline(self) -> Any:
        """Zuletzt bestätigter Wunsch, sonst der wirksame Wert."""
        return self.requested if self.requested is not UNSET else self.effective

    @property
    def display(self) -> Any:
        """Im Editor gezeigter Wert: Entwurf, laufende Übermittlung, Wunsch, wirksam."""
        for value in (self.draft, self.submitted):
            if value is not UNSET:
                return value
        return self.baseline

    @property
    def has_draft(self) -> bool:
        return self.draft is not UNSET

    @property
    def in_flight(self) -> bool:
        return self.token is not None

    @property
    def pending(self) -> bool:
        return self.requested is not UNSET and not self.equal(self.requested, self.effective)

    @property
    def known(self) -> bool:
        return self.effective is not UNSET or self.requested is not UNSET

    @property
    def status(self) -> Status:
        if not self.available:
            return Status.UNAVAILABLE
        if self.local_error and self.has_draft:
            return Status.INVALID
        if self.problem is not None and (self.has_draft or self.problem is Status.UNKNOWN):
            return self.problem
        if self.has_draft:
            return Status.MODIFIED
        if self.in_flight:
            return Status.SUBMITTING
        if not self.known:
            return Status.LOADING
        if self.local_error:
            return Status.INVALID
        if self.pending:
            return Status.PENDING
        return Status.CLEAN

    def equal(self, a: Any, b: Any) -> bool:
        return values_equal(self.datatype, a, b)

    # -- Bearbeitung -------------------------------------------------------------------
    def edit(self, value: Any) -> None:
        self._draft_generation += 1
        if not self.has_draft:
            self._base_revision = self.revision
        self.problem = None
        self.problem_message = ""
        reference = self.submitted if self.in_flight else self.baseline
        if self.equal(value, reference):
            self.draft = UNSET
            self.external_change = False
        else:
            self.draft = value

    def discard(self) -> None:
        """Verwirft den Entwurf; laufende und bestätigte Übermittlungen bleiben bestehen."""
        self._draft_generation += 1
        self.draft = UNSET
        self.external_change = False
        self.local_error = self.input_error = ""
        if self.problem is not Status.UNKNOWN:
            self.problem = None
            self.problem_message = ""

    # -- Übermittlung --------------------------------------------------------------------
    def begin_submit(self, token: int) -> WriteRequest:
        if not self.has_draft or self.in_flight:
            raise RuntimeError("Keine Übermittlung möglich")
        self.token = token
        self.submitted, self.draft = self.draft, UNSET
        self.input_error = ""
        self.problem = None
        self.problem_message = ""
        self.external_change = False
        self.epoch += 1
        return WriteRequest("", self.submitted, self._base_revision)

    def finish_submit(self, token: int, result: WriteResult) -> bool:
        """Verarbeitet ein Ergebnis; ``False`` bei veralteter Antwort."""
        if token != self.token:
            return False
        submitted, newer = self.submitted, self.draft
        self.token = None
        self.submitted = UNSET
        self.epoch += 1
        self._touch()
        if result.status in (WriteStatus.APPLIED, WriteStatus.PENDING):
            stored = SECRET_SET if isinstance(submitted, SecretValue) else submitted
            if self._outdated(result.report):
                pass  # eine neuere Meldung hat das Ergebnis bereits überholt
            elif result.status is WriteStatus.APPLIED:
                self.effective, self.requested = stored, UNSET
                self.effective_from = ""
            else:
                self.requested = stored
                self.effective_from = result.message
            if result.report is not None and not self._outdated(result.report):
                self._take(result.report)
            self._base_revision = self.revision
            if newer is not UNSET and self.equal(newer, self.baseline):
                self.draft = UNSET
            return True
        if result.report is not None and not self._outdated(result.report):
            self._take(result.report)
        if newer is UNSET:
            if result.report is not None and self.equal(submitted, self.baseline):
                # Der Wunsch ist trotz Fehlermeldung nachweislich eingetragen.
                self._base_revision = self.revision
                return True
            self.draft = submitted
        self.problem = {
            WriteStatus.CONFLICT: Status.CONFLICT,
            WriteStatus.UNKNOWN: Status.UNKNOWN,
        }.get(result.status, Status.REJECTED)
        self.problem_message = result.message or "Keine Begründung angegeben"
        if newer is not UNSET:
            self.problem_message = f"Vorherige Übermittlung: {self.problem_message}"
            if self.problem is Status.REJECTED:
                # Der neuere Entwurf selbst ist nicht abgelehnt worden.
                self.message = self.problem_message
                self.problem, self.problem_message = None, ""
        # Nach angezeigtem Konflikt ist erneutes Übernehmen eine bewusste Entscheidung.
        self._base_revision = self.revision
        return True

    # -- Meldungen des Adapters -------------------------------------------------------------
    def report(self, report: ValueReport, *, epoch: int | None = None) -> bool:
        """Übernimmt einen gemeldeten Stand; ``False``, wenn er veraltet ist.

        ``epoch`` gehört zu einem Abruf. Unaufgeforderte Meldungen (``None``)
        werden anhand ihrer Revision eingeordnet.
        """
        if epoch is not None and epoch != self.epoch:
            return False
        if self._outdated(report):
            return False
        if epoch is None and report.sequence is None and report.revision is not None and self.revision is not None:
            if report.revision < self.revision:
                return False
        old_revision = self.revision
        old_baseline = self.baseline
        self._take(report)
        self._touch()
        if self.has_draft:
            if self.equal(self.draft, self.baseline) and not self.in_flight:
                self.draft = UNSET
                self.external_change = False
                self.local_error = self.input_error = ""
                self.problem, self.problem_message = None, ""
            elif not self.in_flight and old_baseline is not UNSET and (
                old_revision != self.revision or not self.equal(old_baseline, self.baseline)
            ):
                self.external_change = not self.equal(old_baseline, self.baseline)
        elif self.problem is Status.UNKNOWN and not self.in_flight:
            self.problem, self.problem_message = None, ""
        return True

    def invalidate_in_flight(self, message: str) -> None:
        """Bricht eine laufende Übermittlung ab, deren Ausgang nicht mehr feststellbar ist."""
        if self.token is not None:
            self.finish_submit(self.token, WriteResult("", WriteStatus.UNKNOWN, message))

    def reset_context(self) -> None:
        """Neuer Verbindungskontext: bekannte Werte gelten nicht mehr, Entwürfe bleiben."""
        self.requested = self.effective = self.server_default = UNSET
        self.revision = self.sequence = self._base_revision = None
        self.epoch += 1
        self.message = ""
        self.external_change = self.has_draft

    def _outdated(self, report: ValueReport | None) -> bool:
        return (
            report is not None
            and report.sequence is not None
            and self.sequence is not None
            and report.sequence < self.sequence
        )

    def _take(self, report: ValueReport) -> None:
        if report.sequence is not None:
            self.sequence = report.sequence
        self.available = report.available
        if report.effective is not UNSET:
            self.effective = report.effective
        self.requested = report.requested
        if self.requested is not UNSET and self.equal(self.requested, self.effective):
            self.requested = UNSET
        if report.default is not UNSET:
            self.server_default = report.default
        if report.revision is not None:
            self.revision = report.revision
            if not self.has_draft:
                self._base_revision = report.revision
        self.message = report.message
        if report.effective_from or self.requested is UNSET:
            self.effective_from = report.effective_from

    def _touch(self) -> None:
        self.updated_at = datetime.now()
