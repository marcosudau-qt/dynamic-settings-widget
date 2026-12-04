"""Verständliche Diagnosen für Definitionen, Overrides und Metadaten."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Diagnostic:
    severity: Severity
    code: str
    message: str
    source: str = ""
    location: str = ""

    def __str__(self) -> str:
        label = {"error": "Fehler", "warning": "Warnung", "info": "Hinweis"}[self.severity.value]
        where = " · ".join(part for part in (self.source, self.location) if part)
        return f"{label} [{self.code}]{' ' + where if where else ''}: {self.message}"


class Diagnostics:
    """Sammelt Diagnosen, damit alle Fehler einer Datei gemeinsam gemeldet werden."""

    def __init__(self, source: str = "") -> None:
        self.source = source
        self.items: list[Diagnostic] = []

    def _add(self, severity: Severity, code: str, message: str, location: str) -> None:
        item = Diagnostic(severity, code, message, self.source, location)
        if item not in self.items:
            self.items.append(item)

    def error(self, code: str, message: str, location: str = "") -> None:
        self._add(Severity.ERROR, code, message, location)

    def warning(self, code: str, message: str, location: str = "") -> None:
        self._add(Severity.WARNING, code, message, location)

    def info(self, code: str, message: str, location: str = "") -> None:
        self._add(Severity.INFO, code, message, location)

    @property
    def errors(self) -> list[Diagnostic]:
        return [item for item in self.items if item.severity is Severity.ERROR]

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    def raise_if_errors(self) -> None:
        if self.has_errors:
            raise DefinitionError(self.items)


class DefinitionError(ValueError):
    """Eine Definition oder ein Override ist nicht verwendbar."""

    def __init__(self, diagnostics: Iterable[Diagnostic]) -> None:
        self.diagnostics = list(diagnostics)
        super().__init__("\n".join(str(d) for d in self.diagnostics) or "Ungültige Definition")
