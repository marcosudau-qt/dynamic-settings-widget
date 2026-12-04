"""Offline-Profil mit Quellstandards, typisierten Facetten und RAM-Szenarien."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from .. import (
    UNSET, ActionResult, KeyMeta, MemoryParameter, Option, ValueReport, WriteResult, WriteStatus,
    load_catalog_layout,
)
from ..core.datatypes import CONSTRAINT_FIELDS, check_constraints, validate_selection_change
from ..core.parser import load_json
from .dummy import DummyAdapter

if TYPE_CHECKING:
    from ..session import SettingsSession

PROFILE = "voice-v2"
DATA = Path(__file__).parent / "definitions" / "voice_v2"
ADMIN = "local_admin"

ENGINE_FIELDS = {
    "server.transcription_engine": ("server.model", "final_models"),
    "server.realtime_transcription_engine": ("server.realtime_model", "realtime_models"),
}
SHARED_MODEL = "server.use_main_model_for_realtime"
WATCHDOG = ("segmentWatchdogWarningMs", "segmentWatchdogInitialMs", "segmentWatchdogRefreshMs")
WATCHDOG_GROUPS = tuple(tuple(f"{scope}.activation.{key}" for key in WATCHDOG) for scope in ("session", "admin"))
DEFERRED_EFFECTS = {
    "next_activation": "ab der nächsten Aktivierung",
    "next_session": "ab der nächsten Sitzung",
    "app_restart": "nach dem simulierten Anwendungsneustart",
    "audio_restart": "nach dem simulierten Audioneustart",
    "session_reconnect": "nach dem simulierten Neuverbinden",
    "explicit_operation": "bei der nächsten simulierten Modellübernahme",
}


def seconds_to_ms(value: float) -> int:
    """Grenze zwischen Qt-Sekunden und exakten Protokoll-Millisekunden."""
    if type(value) not in (int, float):
        raise ValueError("Zeitwert muss numerisch sein")
    milliseconds = Decimal(str(value)) * 1000
    if not milliseconds.is_finite() or milliseconds != milliseconds.to_integral_value():
        raise ValueError("Zeitwert in Sekunden mit höchstens drei Nachkommastellen erwartet")
    if abs(milliseconds) > 2**53:
        raise ValueError("Zeitwert kann nicht verlustfrei als Millisekunden dargestellt werden")
    return int(milliseconds)


def open_profile(registry, override=None, *, use_env=False):
    catalog = load_json(DATA / "catalog.json")
    loaded = load_catalog_layout(catalog, DATA / "01_left_top.json", override, registry=registry, use_env=use_env)
    return loaded, VoiceDemoAdapter(catalog["entries"])


class VoiceDemoAdapter(DummyAdapter):
    """DSW-Adapter für die Demo. Die gespeicherten Zeitwerte bleiben int ms."""

    def __init__(self, entries: dict) -> None:
        self._timing = {key for key, fact in entries.items() if self._is_time(fact)}
        self.models = tuple(load_json(DATA / "models.json"))
        self.wakewords = tuple(load_json(DATA / "wakewords.json"))
        self._wake_offline = False
        self._license_simulated = False
        self._preview_engines = {}
        parameters = {}
        for key, fact in entries.items():
            if fact["type"] != "setting":
                continue
            default = fact["default"]
            value = seconds_to_ms(default) if key in self._timing else default
            effect = DEFERRED_EFFECTS.get(fact["effect"], "")
            permission = fact.get("permission", {}).get("scope")
            meta = KeyMeta(
                fact["datatype"], fact["label"], fact["description"], not fact["read_only"], permission,
                {key: val for key, val in fact.items() if key in CONSTRAINT_FIELDS},
                fact.get("choices_from"), default, effect or fact["effect"],
            )
            if key == "local.feedback.start_sound":
                value = "bundled:feedback/Signal.wav"  # expliziter Demo-Wert
            parameters[key] = MemoryParameter(meta, value, deferred=bool(effect), effective_from=effect)
        super().__init__(parameters=parameters)
        self.actions = {"connection_test": self._connection_test, "connection_apply": self._connection_apply}
        for key, fact in entries.items():
            if fact["type"] == "action":
                self.actions[key] = self._demo_action(key, fact["label"], "permission" in fact)
        self._update_wake_choices()
        self._update_model_choices()

    def wire(self, session: SettingsSession) -> None:
        def auth_changed(adapter, scope):
            if adapter == self.name and scope == ADMIN and session.permission_granted(adapter, scope):
                session.reload(adapter)

        def engine_changed(element_id):
            element = session.tree.by_id[element_id]
            if element.bind is not None and element.bind.key in ENGINE_FIELDS:
                self._update_model_choices({element.bind.key: session.value(element_id)})

        session.auth_changed.connect(auth_changed)
        session.state_changed.connect(engine_changed)

    def report(self, key: str) -> ValueReport:
        parameter = self.parameters.get(key)
        if parameter is not None and parameter.meta.permission and not self.has_permission(parameter.meta.permission):
            return ValueReport(key, available=False, message="Erfordert Admin-Freigabe")
        report = super().report(key)
        if key in self._timing:
            return replace(report, effective=self._seconds(report.effective), requested=self._seconds(report.requested))
        return report

    @staticmethod
    def _seconds(value):
        return value if value is UNSET else value / 1000

    @staticmethod
    def _is_time(fields):
        return fields.get("unit") == "s" and fields.get("precision") == 3

    def _candidate_value(self, key):
        parameter = self.parameters[key]
        return parameter.value if parameter.requested is UNSET else parameter.requested

    def _validate(self, parameter: MemoryParameter, value):
        if parameter.meta.choices_list in ("final_models", "realtime_models"):
            constraints, _ = check_constraints(parameter.meta.datatype, dict(parameter.meta.constraints))
            choices = tuple(self._model_options())
            current = parameter.value if parameter.requested is UNSET else parameter.requested
            return validate_selection_change("choice", constraints.merged(choices=choices), value, current)
        if self._is_time(parameter.meta.constraints):
            value = self._seconds(value)
        return super()._validate(parameter, value)

    def _validate_request(self, change):
        parameter = self.parameters[change.key]
        if not parameter.meta.writable or (parameter.meta.permission and not self.has_permission(parameter.meta.permission)):
            return WriteStatus.DENIED, "Schreibzugriff fehlt (Offline-Demo)"
        if change.base_revision is not None and change.base_revision != parameter.revision:
            return WriteStatus.CONFLICT, "Zwischenzeitlich geändert (Offline-Demo)"
        if problem := self._validate(parameter, change.value):
            return WriteStatus.REJECTED, problem
        return None

    def _check_candidate(self, keys, candidate):
        for warning, initial, refresh in WATCHDOG_GROUPS:
            if keys.intersection((warning, initial, refresh)) and not candidate(warning) < min(
                candidate(initial), candidate(refresh)
            ):
                return "Die Vorwarnzeit muss kleiner als beide Watchdog-Fristen sein."
        shared = candidate(SHARED_MODEL)
        for index, (engine_key, (model_key, _)) in enumerate(ENGINE_FIELDS.items()):
            lane = {engine_key, model_key}
            if index == 1:
                if shared and keys.intersection(lane):
                    return "Separate Realtime-Auswahl ist bei gemeinsamem Modell gesperrt."
                if shared:
                    continue
                lane.add(SHARED_MODEL)
            if keys.intersection(lane):
                model = candidate(model_key)
                if not any(option.value == model and option.available
                           for option in self._model_options(candidate(engine_key))):
                    return "Engine und verfügbares Modell müssen zusammenpassen."
        return ""

    def write(self, changes):
        mode = self.scenario.write_mode
        self._wait()
        self._require_online()
        with self.lock:
            normalized = []
            for change in changes:
                if change.key not in self.parameters:
                    return [WriteResult(item.key, WriteStatus.REJECTED, "Unbekannter Parameter im Auftrag") for item in changes]
                try:
                    if change.key in self._timing:
                        change = replace(change, value=seconds_to_ms(change.value))
                except ValueError as exc:
                    return [WriteResult(item.key, WriteStatus.REJECTED, str(exc)) for item in changes]
                if problem := self._validate_request(change):
                    status, message = problem
                    return [WriteResult(item.key, status, message, self.report(item.key)) for item in changes]
                normalized.append(change)
            updates = {change.key: change.value for change in normalized}
            if error := self._check_candidate(set(updates), lambda key: updates.get(key, self._candidate_value(key))):
                return [WriteResult(item.key, WriteStatus.REJECTED, error, self.report(item.key)) for item in changes]
            # Ein absichtlich abgelehnter Teil darf keinen ungültigen Zwischenstand hinterlassen.
            return self._simulate_write(normalized, "reject" if mode == "partial" else mode)

    def _connection_apply(self, params):
        value = params["value"]
        if "fail" in value["address"] or self.scenario.write_mode == "reject":
            return ActionResult(False, "Verbindung abgelehnt (simuliert)")
        self.set_value("connection.target", value)
        return ActionResult(True, "Dummy-Verbindungsziel übernommen.")

    def _model_options(self, engine=None):
        for model in self.models:
            if engine is not None and model["engine"] != engine:
                continue
            reason = ""
            if model.get("tier") == "pro" and not self._license_simulated:
                reason = "Simuliert: Pro-Lizenz fehlt"
            elif model["id"] == "faster-whisper-large-v3":
                reason = "Simuliert: Modell lokal nicht verfügbar"
            yield Option(model["id"], model["model"], available=not reason, unavailable_reason=reason)

    def _update_model_choices(self, preview=None):
        with self.lock:
            if preview is not None:
                self._preview_engines.update(preview)
            for key, (_, name) in ENGINE_FIELDS.items():
                engine = self._preview_engines.get(key, UNSET)
                if engine is UNSET:
                    engine = self._candidate_value(key)
                options = list(self._model_options(engine))
                if options != self.lists.get(name):
                    self.set_choices(name, options)

    def _update_wake_choices(self):
        unavailable = "alice" if self._wake_offline else "alexa"
        self.set_choices("wakewords", [
            Option(word["id"], word["displayName"], available=word["id"] != unavailable,
                   unavailable_reason="Simuliert: Wake-Modell nicht verfügbar" if word["id"] == unavailable else "")
            for word in self.wakewords
        ])

    def change_wake_availability(self):
        with self.lock:
            self._wake_offline = not self._wake_offline
            self._update_wake_choices()

    def _demo_action(self, key, label, protected):
        def run(_):
            with self.lock:
                if protected and not self.has_permission(ADMIN):
                    return ActionResult(False, "Admin-Freigabe fehlt")
                if key == "action.license":
                    self._license_simulated = not self._license_simulated
                    self._update_model_choices()
                    status = "freigegeben" if self._license_simulated else "gesperrt"
                    return ActionResult(True, f"Kroko Pro ist in der Simulation {status}.")
                if key == "action.wake_refresh":
                    self.change_wake_availability()
            return ActionResult(True, f"{label} – im Arbeitsspeicher simuliert.")

        return run
