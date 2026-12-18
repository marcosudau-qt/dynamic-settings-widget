"""Eigenständiges Offline-Beispiel für strukturierte Werte und Bindungsaktionen."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from .. import (
    UNSET, ActionResult, ApplyInfo, ChangeDetails, KeyMeta, MemoryParameter, OperationMeta, ValueSource,
    WriteStatus, load_catalog_layout,
)
from ..core.datatypes import CONSTRAINT_FIELDS
from ..core.parser import load_json
from .dummy import DummyAdapter

PROFILE = "structured"
DATA = Path(__file__).parent / "definitions"
_GROUP_ALIASES = {"common": "group default"}
_INITIAL_VALUES = {
    "paths": ["assets", "local", "assets"],
    "samples": [-(2**53 + 1), 2**53, 2**63 - 1],
    "intervals": [0.125, 1.5, 0.125],
    "aliases": {"short": "configured value"},
    "counter": 2**53 + 1,
    "summary": {"aliases": 1},
    "records": [{"ready": True, "name": "Eingaben"}, {"ready": False, "name": "Hintergrundprüfung"}],
}


def open_structured_profile(registry, override=None, *, use_env=False):
    catalog = load_json(DATA / "structured_catalog.json")
    loaded = load_catalog_layout(catalog, DATA / "structured_layout.json", override, registry=registry, use_env=use_env)
    return loaded, StructuredDemoAdapter(catalog["entries"])


class StructuredDemoAdapter(DummyAdapter):
    """Simuliert unabhängige Konfiguration, Gruppenvorgabe und verzögerte Wirkung."""

    def __init__(self, entries):
        self._alias_history = None
        self._inherited = False
        parameters = {}
        for key, initial in _INITIAL_VALUES.items():
            entry = entries[key]
            operations = {
                "reset": OperationMeta("aliases"),
                "undo": OperationMeta("aliases", permission="operator"),
                "remove": OperationMeta("aliases", available=False, reason="Einzelentfernung im Beispiel deaktiviert"),
            } if key == "aliases" else {}
            meta = KeyMeta(entry["datatype"], writable=not entry.get("read_only", False),
                           constraints={k: v for k, v in entry.items() if k in CONSTRAINT_FIELDS},
                           default=entry.get("default", UNSET), operations=operations)
            parameters[key] = MemoryParameter(meta, deepcopy(initial), deferred=key == "intervals")
        super().__init__(parameters=parameters)
        self.actions = {"aliases": self._operate}

    def report(self, key):
        report = super().report(key)
        if key not in self.parameters:
            return report
        pending = report.requested is not UNSET
        source = (ValueSource("inherited", "Gruppenvorgabe", "group")
                  if key == "aliases" and self._inherited else ValueSource("configured", "Beispielspeicher"))
        return replace(report, authoritative=True, effective_source=source,
                       requested_source=ValueSource("configured", "Übernahme") if pending else None,
                       apply_info=ApplyInfo("deferred", when="bei der nächsten Aktivierung") if pending
                       else ApplyInfo("effective"))

    def _record_alias_count(self):
        alias_count = len(self.parameters["aliases"].value or {})
        summary = self.parameters["summary"]
        summary.value = {"aliases": alias_count}
        summary.revision += 1
        self._sequence += 1
        return self.report("summary")

    def _write_one(self, change):
        parameter = self.parameters.get(change.key)
        previous = (deepcopy(parameter.value), self._inherited) if change.key == "aliases" else None
        result = super()._write_one(change)
        success = result.status in (WriteStatus.APPLIED, WriteStatus.PENDING)
        if previous is not None and success:
            self._alias_history = previous
            self._inherited = False
            related = (self._record_alias_count(),)
        else:
            related = ()
        details = ChangeDetails(
            field_errors={change.key: result.message} if not success and result.message else {},
            affected_keys=(change.key, *(report.key for report in related)) if success else (),
            reports=related,
        )
        return replace(result, details=details, report=self.report(change.key))

    def _operate(self, params):
        if self.scenario.write_mode == "lost":
            return ActionResult(False, "Antwort ausgeblieben", status=WriteStatus.UNKNOWN)
        action = params.get("operation")
        with self.lock:
            if self._closed.is_set():
                return ActionResult(False, "Beispielsitzung beendet", status=WriteStatus.FAILED)
            if params.get("key") != "aliases" or params.keys() != {"key", "operation", "base_revision"}:
                return ActionResult(False, "Ungültige Parameter", status=WriteStatus.REJECTED)
            parameter = self.parameters["aliases"]
            capability = parameter.meta.operations.get(action)
            if capability is None or not capability.available or not parameter.meta.writable:
                return ActionResult(False, "Operation nicht verfügbar", status=WriteStatus.DENIED)
            if capability.permission and not self.has_permission(capability.permission):
                return ActionResult(False, "Berechtigung fehlt", status=WriteStatus.DENIED)
            if params.get("base_revision") != parameter.revision:
                return ActionResult(False, "Basisrevision geändert", status=WriteStatus.CONFLICT,
                                    details=ChangeDetails(reports=(self.report("aliases"),)))
            if action == "undo" and self._alias_history is None:
                return ActionResult(False, "Keine Aliasänderung vorhanden", status=WriteStatus.REJECTED)
            if action == "reset":
                self._alias_history = (deepcopy(parameter.value), self._inherited)
                parameter.value, self._inherited = deepcopy(_GROUP_ALIASES), True
            else:
                parameter.value, self._inherited = self._alias_history
                self._alias_history = None
            parameter.requested = UNSET
            parameter.revision += 1
            companion = self._record_alias_count()
            reports = (self.report("aliases"), companion)
            return ActionResult(True, "Gruppenvorgabe aktiv" if action == "reset" else "Aliasänderung rückgängig gemacht",
                                details=ChangeDetails(affected_keys=("aliases", "summary"), reports=reports),
                                status=WriteStatus.APPLIED)
