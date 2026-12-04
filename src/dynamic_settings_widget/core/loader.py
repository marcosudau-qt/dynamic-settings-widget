"""Laden von Basisdefinition und Overrides mit sicherem Rückfall auf die Basis."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .diagnostics import DefinitionError, Diagnostic, Diagnostics, Severity
from .model import SettingsTree
from .overrides import apply_override
from .parser import load_json, parse_document
from .registry import TypeRegistry

#: Umgebungsvariable mit dem Pfad einer optionalen Override-Datei.
OVERRIDE_ENV = "DYNAMIC_SETTINGS_OVERRIDE"

Source = str | Path | Mapping[str, Any]


@dataclass
class LoadResult:
    """Ergebnis eines Ladevorgangs.

    ``tree`` ist stets vollständig und gültig: Schlägt der Override fehl, gilt
    unverändert die Basisdefinition und ``override_error`` ist gesetzt.
    """

    tree: SettingsTree
    raw: dict[str, Any]
    base_source: str
    override_sources: list[str] = field(default_factory=list)
    override_applied: bool = False
    override_error: DefinitionError | None = None
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity is Severity.ERROR]


def _read(source: Source) -> tuple[Any, str]:
    if isinstance(source, Mapping):
        return dict(source), "<Daten>"
    return load_json(source), str(source)


def load_definitions(
    base: Source,
    override: Source | Sequence[Source] | None = None,
    *,
    registry: TypeRegistry,
    use_env: bool = True,
    environ: Mapping[str, str] | None = None,
    _validate_override: Callable[[SettingsTree, Diagnostics], None] | None = None,
) -> LoadResult:
    """Lädt eine Definition und wendet optional Overrides an.

    Vorrang: Ein ausdrücklich übergebener ``override`` (auch als Liste, spätere
    gewinnen) ersetzt die Angabe in :data:`OVERRIDE_ENV`. Fehler in der Basis
    werden als :class:`DefinitionError` gemeldet, Fehler im Override führen zum
    vollständigen Rückfall auf die Basis.
    """
    base_raw, base_name = _read(base)
    tree, diag = parse_document(base_raw, registry, base_name)
    result = LoadResult(tree, base_raw, base_name, diagnostics=list(diag.items))

    sources: list[Source] = []
    if override is not None:
        sources = [override] if isinstance(override, (str, Path, Mapping)) else list(override)
    elif use_env:
        path = (environ if environ is not None else os.environ).get(OVERRIDE_ENV, "").strip()
        if path:
            sources = [path]
    if not sources:
        return result

    current_raw, merged = base_raw, tree
    collected: list[Diagnostic] = []
    result.override_sources = [s if isinstance(s, str) else "<Daten>" if isinstance(s, Mapping) else str(s) for s in sources]
    try:
        for source in sources:
            override_raw, name = _read(source)
            # Geprüft wird immer gegen die ursprüngliche, vertrauenswürdige Basis.
            current_raw, merged, override_diag = apply_override(current_raw, override_raw, tree, registry, name)
            if _validate_override is not None:
                _validate_override(merged, override_diag)
                override_diag.raise_if_errors()
            collected = override_diag.items
    except DefinitionError as exc:
        result.override_error = exc
        result.diagnostics.extend(exc.diagnostics)
        notice = Diagnostics("Override")
        notice.warning("override-rejected", "Der Override wurde vollständig verworfen; es gilt die Basisdefinition.")
        result.diagnostics.extend(notice.items)
        return result
    result.tree, result.raw, result.override_applied = merged, current_raw, True
    result.diagnostics.extend(d for d in collected if d not in result.diagnostics)
    return result
