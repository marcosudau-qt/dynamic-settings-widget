"""In-Memory-Dummy: deterministische Simulation ohne Netzwerk.

Alle Zugangsdaten hier sind eindeutig gekennzeichnete Dummy-Werte ohne Wirkung
außerhalb des TestLabs.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .. import (
    ActionResult,
    AdapterDescription,
    AdapterUnavailable,
    AuthResult,
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    OutcomeUnknown,
    SecretValue,
    StatusChanged,
    ValueReport,
    WriteRequest,
    WriteResult,
    WriteStatus,
)

#: Dummy-Schlüssel der Dummy-Anbindung – nur für das TestLab.
DUMMY_LOCAL_KEY = "dummy-local"
DUMMY_INNER_KEY = "dummy-inner"

WRITE_MODES = {
    "normal": "Normal",
    "reject": "Ablehnen",
    "unavailable": "Verbindungsstörung",
    "unknown": "Unklarer Ausgang (wird ausgeführt)",
    "lost": "Unklarer Ausgang (wird nicht ausgeführt)",
    "conflict": "Konflikt (Fremdänderung)",
    "partial": "Teilfehler (jede zweite Änderung)",
    "crash": "Unerwarteter Adapterfehler",
}


@dataclass
class Scenario:
    """Steuerbare Simulation."""

    latency: float = 0.25
    write_mode: str = "normal"
    auth_mode: str = "normal"  # normal | deny | error
    offline: bool = False
    effect_delay: float | None = None  # None: nur manuell wirksam machen


class DummyAdapter(MemoryAdapter):
    def __init__(self, name: str = "memory", parameters: Mapping[str, MemoryParameter] | None = None) -> None:
        super().__init__(
            name,
            parameters if parameters is not None else demo_parameters(),
            choices={
                "audio_devices": [
                    {"value": "default", "label": "Standardgerät"},
                    {"value": "mic-1", "label": "Simuliertes Mikrofon 1"},
                    {"value": "mic-2", "label": "Simuliertes Headset"},
                ],
                "sounds": [
                    {"value": "start", "label": "Beginn der Aufnahme"},
                    {"value": "stop", "label": "Ende der Aufnahme"},
                    {"value": "error", "label": "Fehler"},
                    {"value": "done", "label": "Text eingefügt"},
                ],
                "used_hotkeys": [
                    {"value": "Ctrl+Alt+Space", "label": "Simulierte andere Anwendung"},
                    {"value": "Ctrl+Shift+Space", "label": "Simulierter Passwortmanager"},
                ],
                "led_effects": [
                    {"value": "off", "label": "Kein Effekt"},
                    {"value": "solid", "label": "Dauerlicht"},
                    {"value": "blink", "label": "Blinken"},
                    {"value": "pulse", "label": "Pulsieren"},
                ],
                # Simuliert das Ergebnis eines Ordnerscans – es wird kein Dateisystem gelesen.
                "sound_files": [
                    {"value": "", "label": "Kein Ton"},
                    {"value": "klick.wav", "label": "klick.wav"},
                    {"value": "gong.wav", "label": "gong.wav"},
                    {"value": "hinweis.ogg", "label": "hinweis.ogg"},
                ],
                "endpoints": [
                    {"value": "/api/v1", "label": "API Version 1"},
                    {"value": "/api/v2", "label": "API Version 2 (Vorschau)"},
                ],
            },
            actions={
                "mic_test": self._mic_test,
                "clear_history": lambda p: ActionResult(True, "Verlauf geleert (simuliert)"),
                "activate": self._activate,
                "fail": lambda p: ActionResult(False, "Simulierter Fehlschlag"),
                "protected_task": self._protected_task,
                "connection_test": self._connection_test,
                "connection_apply": self._connection_apply,
            },
            check_credentials=self._check,
        )
        self.scenario = Scenario()
        self._closed = threading.Event()
        self._timers: list[threading.Timer] = []

    # -- Simulation -----------------------------------------------------------------------
    def _wait(self) -> None:
        if self.scenario.latency > 0:
            self._closed.wait(self.scenario.latency)

    def _require_online(self) -> None:
        if self.scenario.offline:
            raise AdapterUnavailable("Simulierte Verbindungsstörung")

    def set_offline(self, offline: bool) -> None:
        self.scenario.offline = offline
        self.emit(StatusChanged("offline" if offline else "online", "Simulierte Störung" if offline else ""))

    def start(self) -> None:
        self._closed.clear()

    def close(self) -> None:
        self._closed.set()
        for timer in self._timers:
            timer.cancel()
        self._timers.clear()

    # -- Operationen ------------------------------------------------------------------------
    def describe(self) -> AdapterDescription:
        self._wait()
        self._require_online()
        return super().describe()

    def read(self, keys: Sequence[str]) -> list[ValueReport]:
        self._wait()
        self._require_online()
        return super().read(keys)

    def write(self, changes: Sequence[WriteRequest]) -> list[WriteResult]:
        mode = self.scenario.write_mode
        self._wait()
        self._require_online()
        return self._simulate_write(changes, mode)

    def _simulate_write(self, changes: Sequence[WriteRequest], mode: str) -> list[WriteResult]:
        if mode == "unavailable":
            raise AdapterUnavailable("Simulierte Verbindungsstörung")
        if mode == "crash":
            raise RuntimeError("Simulierter interner Fehler")
        if mode == "lost":
            raise OutcomeUnknown("Simulierte Zeitüberschreitung")
        if mode == "reject":
            return [WriteResult(c.key, WriteStatus.REJECTED, "Simulierte Ablehnung", self._safe_report(c.key)) for c in changes]
        if mode == "conflict":
            with self.lock:
                for change in changes:
                    if change.key in self.parameters:
                        self.parameters[change.key].revision += 1
        results = super().write(changes)
        if mode == "partial":
            results = [
                WriteResult(r.key, WriteStatus.REJECTED, "Simulierter Teilfehler", self._safe_report(r.key)) if i % 2 else r
                for i, r in enumerate(results)
            ]
        if mode == "unknown":
            raise OutcomeUnknown("Simulierte Zeitüberschreitung nach Ausführung")
        pending = [r.key for r in results if r.status is WriteStatus.PENDING]
        if pending and self.scenario.effect_delay is not None:
            timer = threading.Timer(self.scenario.effect_delay, lambda: self.activate(pending))
            timer.daemon = True
            self._timers.append(timer)
            timer.start()
        return results

    def _safe_report(self, key: str) -> ValueReport:
        with self.lock:
            return self.report(key)

    def invoke(self, action: str, params: Mapping[str, Any]) -> ActionResult:
        self._wait()
        self._require_online()
        return super().invoke(action, params)

    def authenticate(self, scope: str, credentials: Mapping[str, SecretValue]) -> AuthResult:
        self._wait()
        self._require_online()
        if self.scenario.auth_mode == "error":
            raise AdapterUnavailable("Prüfstelle nicht erreichbar (simuliert)")
        if self.scenario.auth_mode == "deny":
            return AuthResult(False, "Simulierte Ablehnung")
        return super().authenticate(scope, credentials)

    # -- Dummy-Logik -------------------------------------------------------------------------
    @staticmethod
    def _check(scope: str, credentials: Mapping[str, SecretValue]) -> bool:
        expected = {"local_admin": DUMMY_LOCAL_KEY, "inner": DUMMY_INNER_KEY}.get(scope)
        key = credentials.get("key")
        return expected is not None and key is not None and key == SecretValue(expected)

    def _mic_test(self, params: Mapping[str, Any]) -> ActionResult:
        time.sleep(0.3)
        return ActionResult(
            True,
            f"Simulierter Mikrofontest: Gerät „{params.get('device')}“, Verstärkung {params.get('gain')} dB",
            {"pegel": 42},
        )

    def _activate(self, params: Mapping[str, Any]) -> ActionResult:
        changed = self.activate()
        return ActionResult(True, f"{len(changed)} ausstehende Werte wirksam" if changed else "Nichts ausstehend")

    def _protected_task(self, params: Mapping[str, Any]) -> ActionResult:
        if not self.has_permission("local_admin"):
            return ActionResult(False, "Adapter: Berechtigung „local_admin“ fehlt")
        return ActionResult(True, "Geschützte Aktion ausgeführt (simuliert)")

    def _connection_test(self, params: Mapping[str, Any]) -> ActionResult:
        address = str(params.get("address", ""))
        if "fail" in address or self.scenario.write_mode == "unavailable":
            return ActionResult(False, "Gegenstelle antwortet nicht (simuliert)")
        return ActionResult(True, f"{params.get('url')} erreichbar (simuliert)")

    def _connection_apply(self, params: Mapping[str, Any]) -> ActionResult:
        value = params["value"]
        if "fail" in value["address"]:
            return ActionResult(False, "Verbindung abgelehnt (simuliert)")
        with self.lock:
            parameter = self.parameters["gallery.connection"]
            parameter.value = dict(value)
            parameter.revision += 1
        return ActionResult(True, f"Verbunden mit {value['address']} (simuliert)")


def _p(datatype: str, value: Any, *, deferred: str = "", permission: str | None = None, writable: bool = True,
       default: Any = None, choices_list: str | None = None, **constraints: Any) -> MemoryParameter:  # fmt: skip
    from .. import UNSET

    return MemoryParameter(
        KeyMeta(
            datatype,
            writable=writable,
            permission=permission,
            constraints=constraints,
            choices_list=choices_list,
            default=UNSET if default is None else default,
        ),
        value,
        deferred=bool(deferred),
        effective_from=deferred,
    )


_ROOT = os.path.abspath(os.sep)  # Laufwerkswurzel bzw. „/“ – neutral, ohne Benutzerdaten


def demo_parameters() -> dict[str, MemoryParameter]:
    """Kontrollierte Testdaten für Demo und Galerie."""
    next_time = "ab der nächsten Aktivierung"
    return {
        # Demo
        "hotkey.primary": _p("hotkey", "Ctrl+Alt+R", optional=False),
        "hotkey.secondary": _p("hotkey", None, optional=True),
        "clipboard.restore": _p("bool", True, default=True),
        "clipboard.delay": _p("int", 250, default=250, min=0, max=5000),
        "ui.language": _p("choice", "de", choices=["de", "en", "fr"]),
        "audio.device": _p("choice", "default", choices_list="audio_devices"),
        "audio.gain": _p("float", 0.0, deferred=next_time, default=0.0, min=-20, max=20),
        "audio.sample_rate": _p("int", 16000, writable=False),
        "audio.notification_sound": _p("string", "bundled:Benachrichtigung.wav", optional=True),
        "audio.noise_gate": _p("bool", False),
        "audio.auto_gain": _p("bool", True),
        "appearance.theme": _p("choice", "system", choices=["system", "light", "dark"]),
        "appearance.accent": _p("color", "#1F6FEB", default="#1F6FEB"),
        "appearance.font": _p("font", None, optional=True),
        "appearance.font_size": _p("int", 10, default=10, min=6, max=32),
        "appearance.opacity": _p("float", 0.95, min=0.2, max=1.0),
        "feedback.led": _p("bool", False),
        "feedback.led_brightness": _p("int", 60, default=60, min=0, max=100),
        "feedback.led_color": _p("color", "#00AA55"),
        "feedback.sounds": _p("multi_choice", ["start", "stop"], choices_list="sounds"),
        "feedback.rating": _p("int", 3, min=0, max=5),
        # Machbarkeitsdemo ereignisbezogener Rückmeldung (generisch, ohne LED-/Audio-Fachlogik)
        "feedback.event.start.effect": _p("choice", "pulse", choices_list="led_effects"),
        "feedback.event.start.color": _p("color", "#1F6FEB"),
        "feedback.event.start.speed": _p("int", 60, min=10, max=100),
        "feedback.event.start.sound": _p("choice", "klick.wav", choices_list="sound_files"),
        "feedback.event.stop.effect": _p("choice", "off", choices_list="led_effects"),
        "feedback.event.stop.color": _p("color", "#1A7A37"),
        "feedback.event.stop.speed": _p("int", 40, min=10, max=100),
        "feedback.event.stop.sound": _p("choice", "", choices_list="sound_files"),
        "history.enabled": _p("bool", True),
        "history.days": _p("int", 30, optional=True, min=1, max=365),
        "history.export_path": _p("path", "", optional=False),
        "diagnostics.level": _p("choice", "info", choices=["debug", "info", "warning", "error"]),
        "diagnostics.notes": _p("string", "Testnotiz", max_length=500),
        "client.local_key": _p("secret", SecretValue("dummy-gespeichert"), optional=True),
        # Galerie
        "gallery.text": _p("string", "Beispieltext", max_length=60),
        "gallery.editable": _p("string", "Profil Büro", max_length=40),
        "gallery.multiline": _p("string", "Erste Zeile\nZweite Zeile"),
        "gallery.password": _p("secret", SecretValue("dummy-geheim"), optional=True),
        "gallery.int": _p("int", 5, min=0, max=10, default=5),
        "gallery.float": _p("float", 1.25, min=0, max=10),
        "gallery.int_inline": _p("int", 4, min=1, max=16),
        "gallery.slider_inline": _p("int", 70, min=0, max=100),
        "gallery.slider_int": _p("int", 40, min=0, max=100),
        "gallery.slider_float": _p("float", 0.333, min=0, max=1),
        "gallery.optional_int": _p("int", None, optional=True, min=-5, max=5),
        "gallery.hotkey": _p("hotkey", "Ctrl+Alt+K", optional=True),
        "gallery.checkbox": _p("bool", True),
        "gallery.switch": _p("bool", False),
        "gallery.dropdown": _p("choice", "b", choices=["a", "b", "c"]),
        "gallery.dynamic": _p("choice", "mic-1", choices_list="audio_devices"),
        "gallery.buttons": _p("choice", 2, choices=[1, 2, 3]),
        "gallery.multi": _p("multi_choice", ["start"], choices_list="sounds"),
        "gallery.multi_long": _p("multi_choice", ["Wort 3", "Wort 7"]),
        "gallery.color": _p("color", "#336699"),
        "gallery.color_alpha": _p("color", "#80336699", alpha=True),
        "gallery.font": _p("font", None, optional=True),
        "gallery.font_required": _p("font", "Arial"),
        "gallery.sound_manual": _p("string", "bundled:Benachrichtigung.wav", optional=True),
        "gallery.sound_auto": _p("string", None, optional=True),
        "gallery.sound_missing": _p("string", "bundled:fehlt.wav", optional=True),
        "gallery.path": _p("path", ""),
        "gallery.directory": _p("path", ""),
        # Pfadprüfung: Laufwerkswurzel existiert; die anderen Pfade bewusst nicht (es wird nichts angelegt).
        "gallery.path_checked": _p("path", os.path.join(_ROOT, "gibt_es_nicht.txt")),
        "gallery.save_path": _p("path", os.path.join(_ROOT, "kein_solcher_ordner", "export.csv")),
        "gallery.directory_checked": _p("path", _ROOT),
        "gallery.rating": _p("int", 4, min=0, max=5),
        "gallery.read_only": _p("string", "Nur lesbar", writable=False),
        "gallery.deferred": _p("int", 5, deferred=next_time, default=5, min=0, max=10),
        "gallery.immediate": _p("bool", False),
        "gallery.protected": _p("int", 7, permission="local_admin", min=0, max=10),
        "gallery.inner": _p("string", "Innerer Wert", permission="inner"),
        "gallery.external": _p("string", "Extern freigegeben", permission="operator"),
        "gallery.hidden": _p("string", "Verborgen bis zur Freigabe", permission="local_admin"),
        "gallery.readable": _p("string", "Vor Freigabe lesbar", permission="local_admin"),
        "gallery.connection": _p("connection", {"address": "localhost:8765", "endpoint": "/api/v1"}),
        "gallery.extra_compatible": _p("float", 0.5, min=0, max=1),
        "gallery.extra_unsupported": _p("matrix", [[1, 0], [0, 1]]),
    }


__all__ = ["DUMMY_INNER_KEY", "DUMMY_LOCAL_KEY", "DummyAdapter", "Scenario", "WRITE_MODES", "demo_parameters"]
