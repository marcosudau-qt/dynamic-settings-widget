# MIT License
#
# Copyright (c) 2026 marcosudau-vps
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""ServerConnectionEditor – Serveradresse und Endpunkt mit URL-Vorschau, Test und getrennter Übernahme.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Enthält
außerdem ``compose_url()`` und ``ConnectionInputError`` (auch ohne Widget nutzbar).

Beispiel::

    from server_connection_editor import ServerConnectionEditor, compose_url

    editor = ServerConnectionEditor(schemes=["https", "http"], endpoints=["/api/v1", "/api/v2"])
    editor.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
    editor.test_requested.connect(lambda p: editor.show_result(True, "erreichbar"))   # p: address, endpoint, url
    editor.apply_requested.connect(lambda p: print("verbinden mit", p["url"]))
    compose_url("example.org", "/api")   # → "http://example.org/api"

Ein Test ändert nichts; die Übernahme ist eine eigene Aktion. Das Widget baut selbst
keine Verbindung auf – das übernimmt die Anwendung über die beiden Signale und meldet
mit ``set_busy()``/``show_result()`` zurück. Ergebnisse zu inzwischen geänderten Eingaben
werden als „vorherige Eingabe“ gekennzeichnet. Zugangsdaten in der Adresse werden abgelehnt.
Optionen (``configure``): ``optional``. Endpunkte: Konstruktor oder ``set_choices()``.
"""

from __future__ import annotations

import ipaddress
import math
import re
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

__all__ = ["ServerConnectionEditor", "ConnectionInputError", "compose_url"]


# ── Statustext ─ identisch in allen Dateien mit Statusanzeige (bewusst kopiert, Test prüft Gleichheit) ──
_ROLE_COLORS = {
    # Rolle: (hell, dunkel) – Kontrast ≥ 4,5:1 auf Standardhintergründen
    "accent": ("#1f6feb", "#5aa2ff"),
    "muted": ("#5f6773", "#a3abb8"),
    "success": ("#1a7a37", "#6fd08c"),
    "warning": ("#8a5a00", "#f0b44c"),
    "error": ("#b3261e", "#ff8f87"),
    "busy": ("#1f5fbf", "#7db4ff"),
    "locked": ("#5f6773", "#a3abb8"),
}
_ROLE_SYMBOLS = {"success": "✔", "error": "✖", "warning": "⚠", "busy": "⟳", "info": "ℹ", "locked": "🔒", "plain": ""}


def _base_palette(widget: QWidget) -> QPalette:
    """Ausdrücklich gesetzte Fensterpalette, sonst die der Anwendung (Stylesheets verfälschen die eigene)."""
    window = widget.window()
    return window.palette() if window.testAttribute(Qt.WidgetAttribute.WA_SetPalette) else QGuiApplication.palette()


def _role_color(widget: QWidget, role: str) -> QColor:
    light, dark = _ROLE_COLORS.get(role, _ROLE_COLORS["muted"])
    return QColor(dark if _base_palette(widget).color(QPalette.ColorRole.Window).lightness() < 128 else light)


class _StatusText(QLabel):
    """Einzeiliger oder umbrechender Statustext: ``show_message(text, role)``."""

    _role = "plain"  # Klassenwert: Qt kann Ereignisse schon während der Konstruktion liefern

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._role = "plain"
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._scheme_changed)

    def _scheme_changed(self, *_: object) -> None:
        # Paletten werden je nach Stil verzögert aktualisiert; deshalb zweimal abgleichen.
        for delay in (0, 150):
            QTimer.singleShot(delay, self, self._recolor)

    def show_message(self, text: str, role: str = "plain") -> None:
        symbol = _ROLE_SYMBOLS.get(role, "")
        self.setText(f"{symbol} {text}".strip() if text else "")
        self._role = role
        self._recolor()

    def role(self) -> str:
        return self._role

    def _recolor(self) -> None:
        sheet = ""
        if self._role not in ("plain", ""):
            sheet = f"color: {_role_color(self, 'accent' if self._role == 'info' else self._role).name()};"
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._recolor()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self._recolor()
# ── Ende Statustext ──


# ── Wertbasis ─ identisch in allen Editor-Dateien (bewusst kopiert, Test prüft Gleichheit) ──
def _same(a: Any, b: Any) -> bool:
    """Gleichheit ohne Pythons ``True == 1``-Vermischung."""
    if a is b:
        return True
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    try:
        return bool(a == b)
    except Exception:  # noqa: BLE001 – fremde Typen ohne Vergleich
        return False


class _ValueWidget(QWidget):
    """Gemeinsamer Vertrag aller Editoren.

    * ``value()`` / ``set_value(v)`` – ``None`` bedeutet „nicht gesetzt“; ein Wert falschen
      Typs löst ``ValueError`` aus und wird nie still umgewandelt.
    * ``value_changed(object)`` – jede Wertänderung, auch programmatisch.
    * ``value_edited(object)`` – nur Änderungen durch den Benutzer.
    * ``configure(**optionen)`` – Schlüssel aus ``OPTIONS``; unbekannte → ``TypeError``.
    * ``set_read_only(bool)``, ``input_error()`` / ``input_error_changed(str)``, ``commit()``.
    """

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)

    #: Schlüssel, die ``configure()`` annimmt.
    OPTIONS: tuple[str, ...] = ("optional",)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._optional = False
        self._read_only = False
        self._silent = 0
        self._last_error = ""

    # -- von Unterklassen bereitzustellen ------------------------------------------------
    def value(self) -> Any:
        raise NotImplementedError

    def _apply_value(self, value: Any) -> None:
        raise NotImplementedError

    def _apply_options(self) -> None:
        """Darstellung nach ``configure()`` nachführen."""

    def _apply_read_only(self, read_only: bool) -> None:
        self.setEnabled(not read_only)

    def input_error(self) -> str:
        """Grund, warum die aktuelle Eingabe keinen gültigen Wert ergibt (sonst leer)."""
        return ""

    def commit(self) -> None:
        """Schließt eine angefangene Eingabe ab."""

    # -- öffentliche Schnittstelle --------------------------------------------------------
    def set_value(self, value: Any) -> None:
        """Setzt den Wert programmatisch (ohne ``value_edited``)."""
        old = self.value()
        with self._programmatic():
            self._apply_value(value)
        new = self.value()
        if not _same(old, new):
            self.value_changed.emit(new)
        self._check_error()

    def configure(self, **options: Any) -> None:
        """Setzt mehrere Optionen auf einmal, z. B. ``configure(optional=True)``."""
        unknown = sorted(set(options) - set(self.OPTIONS))
        if unknown:
            raise TypeError(f"{type(self).__name__}: unbekannte Option(en) {', '.join(unknown)}")
        for key, value in options.items():
            self._set_option(key, value)
        with self._programmatic():
            self._apply_options()
        self._check_error()

    def options(self) -> dict[str, Any]:
        """Aktuelle Optionen."""
        return {key: getattr(self, f"_{key}") for key in self.OPTIONS}

    def _set_option(self, key: str, value: Any) -> None:
        if key == "optional":
            value = bool(value)
        setattr(self, f"_{key}", value)

    def set_optional(self, optional: bool) -> None:
        self.configure(optional=optional)

    def is_optional(self) -> bool:
        return self._optional

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = bool(read_only)
        self._apply_read_only(self._read_only)

    def is_read_only(self) -> bool:
        return self._read_only

    # -- Hilfen für Unterklassen ----------------------------------------------------------
    @contextmanager
    def _programmatic(self):
        self._silent += 1
        try:
            yield
        finally:
            self._silent -= 1

    def _user_changed(self, *_: Any) -> None:
        """Nach einer echten Benutzereingabe aufzurufen."""
        if self._silent:
            return
        value = self.value()
        self._check_error()
        self.value_changed.emit(value)
        self.value_edited.emit(value)

    def _check_error(self) -> None:
        error = self.input_error()
        if error != self._last_error:
            self._last_error = error
            self.input_error_changed.emit(error)
# ── Ende Wertbasis ──


# ── Mausrad-Schutz ─ identisch in allen Dateien mit Rad-empfindlichen Feldern (bewusst kopiert) ──
class _WheelGuard(QObject):
    """Verhindert versehentliche Wertänderungen beim Scrollen einer Seite (nur mit Fokus)."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(obj, QWidget) and not obj.hasFocus():
            event.ignore()
            return True
        return False


def _guard_wheel(widget: QWidget) -> None:
    guard = widget.findChild(_WheelGuard, "_wheel_guard")
    if guard is None:
        guard = _WheelGuard(widget)
        guard.setObjectName("_wheel_guard")
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.installEventFilter(guard)
# ── Ende Mausrad-Schutz ──


# ── Auswahloptionen ─ identisch in allen Dateien mit Auswahllisten (bewusst kopiert) ──
def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) and not (isinstance(value, float) and not math.isfinite(value))


class _Choice:
    """Ein auswählbarer Wert mit Beschriftung (intern; nimmt Qt-Umwandlungen wie bool↔int aus dem Spiel)."""

    __slots__ = ("value", "label", "description", "available", "unavailable_reason")

    def __init__(self, value: Any, label: str, description: str = "",
                 available: bool = True, unavailable_reason: str = "") -> None:
        self.value, self.label, self.description = value, label, description
        self.available, self.unavailable_reason = available, unavailable_reason

    @classmethod
    def parse(cls, raw: Any) -> "_Choice":
        """Akzeptiert Skalar, ``(value, label[, description])``, ``{"value", "label", "description"}``
        oder ein Objekt mit den Attributen ``value``/``label``/``description``."""
        available, reason = True, ""
        if isinstance(raw, dict):
            if "value" not in raw or set(raw) - {"value", "label", "description", "available", "unavailable_reason"}:
                raise ValueError(f"Auswahloption {raw!r}: erwartet value, label, description")
            value, label, description = raw["value"], raw.get("label", str(raw["value"])), raw.get("description", "")
            available, reason = raw.get("available", True), raw.get("unavailable_reason", "")
        elif isinstance(raw, (tuple, list)):
            if not 1 <= len(raw) <= 3:
                raise ValueError(f"Auswahloption {raw!r}: erwartet (value, label[, description])")
            value, label, description = raw[0], (raw[1] if len(raw) > 1 else str(raw[0])), (raw[2] if len(raw) > 2 else "")
        elif _is_scalar(raw):
            value, label, description = raw, str(raw), ""
        elif hasattr(raw, "value") and hasattr(raw, "label"):
            value, label, description = raw.value, raw.label, getattr(raw, "description", "") or ""
            available, reason = getattr(raw, "available", True), getattr(raw, "unavailable_reason", "")
        else:
            raise ValueError(f"Auswahloption {raw!r} nicht lesbar")
        if not _is_scalar(value):
            raise ValueError(f"Auswahlwert {value!r} muss Text, Zahl oder Wahrheitswert sein")
        if not isinstance(label, str) or not isinstance(description, str):
            raise ValueError(f"Auswahloption {value!r}: label/description müssen Text sein")
        if type(available) is not bool or not isinstance(reason, str):
            raise ValueError("available muss boolesch und unavailable_reason Text sein")
        return cls(value, label, description, available, reason)
# ── Ende Auswahloptionen ──


_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")


class ConnectionInputError(ValueError):
    """Verständlich beschriebene fehlerhafte Verbindungseingabe."""


def _check_host(host: str) -> None:
    if ":" in host:
        try:
            ipaddress.IPv6Address(host.split("%", 1)[0])
        except ValueError:
            raise ConnectionInputError(f"„{host}“ ist keine gültige IPv6-Adresse") from None
        return
    if re.fullmatch(r"[\d.]+", host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            raise ConnectionInputError(f"„{host}“ ist keine gültige IPv4-Adresse") from None
        return
    try:
        ascii_host = host.encode("idna").decode("ascii") if not host.isascii() else host
    except UnicodeError:
        raise ConnectionInputError(f"„{host}“ ist kein gültiger Hostname") from None
    if len(ascii_host) > 253 or not all(_LABEL.fullmatch(part) for part in ascii_host.rstrip(".").split(".")):
        raise ConnectionInputError(f"„{host}“ ist kein gültiger Hostname")


def compose_url(
    address: str,
    endpoint: str,
    *,
    schemes: Iterable[str] = ("http", "https"),
    default_scheme: str | None = None,
    allow_path: bool = False,
) -> str:
    """Setzt Adresse und Endpunkt zu einer URL zusammen oder wirft :class:`ConnectionInputError`."""
    allowed = list(schemes)
    text = address.strip()
    if not text:
        raise ConnectionInputError("Bitte eine Adresse eingeben")
    if re.search(r"\s", text) or any(ord(c) < 32 for c in text) or "\\" in text:
        raise ConnectionInputError("Die Adresse enthält unzulässige Zeichen")
    if "://" not in text:
        text = f"{default_scheme or allowed[0]}://{text}"
    try:
        parts = urlsplit(text)
        port = parts.port
        host = parts.hostname
    except ValueError:
        raise ConnectionInputError("Adresse oder Port ist ungültig (Port 1–65535)") from None
    if parts.scheme not in allowed:
        raise ConnectionInputError(f"Protokoll „{parts.scheme}“ ist nicht erlaubt (erlaubt: {', '.join(allowed)})")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ConnectionInputError("Zugangsdaten dürfen nicht Teil der Adresse sein")
    if not host:
        raise ConnectionInputError("Der Hostname fehlt")
    if port == 0 or parts.netloc.endswith(":"):
        raise ConnectionInputError("Adresse oder Port ist ungültig (Port 1–65535)")
    _check_host(host)
    if parts.query or parts.fragment or "?" in text or "#" in text:
        raise ConnectionInputError("Die Adresse darf keine Abfrage (?) und kein Fragment (#) enthalten")
    path = parts.path.rstrip("/")
    if path and not allow_path:
        raise ConnectionInputError("Die Adresse darf keinen Pfad enthalten – dafür gibt es den Endpunkt")
    suffix = endpoint if not endpoint or endpoint.startswith("/") else f"/{endpoint}"
    shown_host = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{shown_host}{f':{port}' if port is not None else ''}{path}{suffix}"


class ServerConnectionEditor(_ValueWidget):
    """Allgemeines Verbindungswidget.

    ``test_requested``/``apply_requested`` übergeben ``{"address", "endpoint", "url"}``.
    Ein Test ändert nichts; die Übernahme ist eine eigene Aktion. Ergebnisse werden
    mit :meth:`show_result` angezeigt und nach weiterer Bearbeitung als überholt behandelt.
    """

    test_requested = Signal(dict)
    apply_requested = Signal(dict)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        schemes: Iterable[str] = ("http", "https"),
        default_scheme: str | None = None,
        endpoints: Iterable[Any] = (),
        allow_path: bool = False,
        placeholder: str = "server.example:8080",
    ) -> None:
        super().__init__(parent)
        self._schemes = list(schemes)
        self._default_scheme = default_scheme
        self._allow_path = allow_path
        self._endpoint = ""
        self._options: list[_Choice] = [_Choice.parse(e) for e in endpoints]
        self._busy = ""
        self._busy_value: dict[str, str] | None = None
        self._result_value: dict[str, str] | None = None
        self._null = False

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self._address = QLineEdit(self)
        self._address.setPlaceholderText(placeholder)
        self._address.setMinimumWidth(80)
        self._address.setAccessibleName("Adresse")
        self._address.textEdited.connect(self._edited)
        self._combo = QComboBox(self)
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._combo.setMinimumContentsLength(10)
        self._combo.setAccessibleName("Endpunkt")
        _guard_wheel(self._combo)
        self._combo.activated.connect(self._on_endpoint)
        self._url = QLabel(self)
        self._url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._url.setWordWrap(True)
        self._url.setMinimumWidth(1)
        self._url.setTextFormat(Qt.TextFormat.PlainText)
        self._test = QPushButton("Testen", self)
        self._test.setToolTip("Prüft die Verbindung, ohne etwas zu übernehmen")
        self._apply = QPushButton("Übernehmen && Verbinden", self)
        for button, handler in ((self._test, self._on_test), (self._apply, self._on_apply)):
            button.setAutoDefault(False)
            button.clicked.connect(handler)
        self._result = _StatusText(self)
        for row, (text, widget) in enumerate((("Adresse", self._address), ("Endpunkt", self._combo), ("URL", self._url))):
            label = QLabel(text, self)
            label.setBuddy(widget)
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
        bar = QHBoxLayout()
        bar.addWidget(self._test)
        bar.addWidget(self._apply)
        bar.addStretch(1)
        grid.addLayout(bar, 3, 0, 1, 2)
        grid.addWidget(self._result, 4, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        self.setFocusProxy(self._address)
        with self._programmatic():
            self._apply_choices(self._options)
            if self._options and not self._endpoint:
                self._endpoint = str(self._options[0].value)
                self._apply_choices(self._options)

    # -- Wert -------------------------------------------------------------------------------
    def value(self) -> dict[str, str] | None:
        if self._null:
            return None
        return {"address": self._address.text().strip(), "endpoint": self._endpoint}

    def url(self) -> str:
        return compose_url(
            self._address.text(),
            self._endpoint,
            schemes=self._schemes,
            default_scheme=self._default_scheme,
            allow_path=self._allow_path,
        )

    def input_error(self) -> str:
        if self._null:
            return ""
        try:
            self.url()
        except ConnectionInputError as exc:
            return str(exc)
        if self._options and not any(str(o.value) == self._endpoint for o in self._options):
            return "Bitte einen erlaubten Endpunkt auswählen"
        return ""

    def _apply_value(self, value: Any) -> None:
        if value is not None and (
            not isinstance(value, dict)
            or set(value) != {"address", "endpoint"}
            or not all(isinstance(v, str) for v in value.values())
        ):
            raise ValueError("Verbindung mit address und endpoint erwartet")
        self._null = value is None
        value = value or {"address": "", "endpoint": ""}
        if self._address.text().strip() != value["address"]:
            self._address.setText(value["address"])
        self._endpoint = value["endpoint"]
        self._apply_choices(self._options)

    def set_choices(self, choices: Iterable[Any]) -> None:
        """Erlaubte Endpunkte (Text oder ``(wert, beschriftung)``); ein anderer Endpunkt gilt als Fehler."""
        with self._programmatic():
            self._apply_choices([_Choice.parse(c) for c in choices])
        self._check_error()

    def choices(self) -> list[dict[str, Any]]:
        return [
            {"value": o.value, "label": o.label, "description": o.description,
             **({"available": False} if not o.available else {}),
             **({"unavailable_reason": o.unavailable_reason} if o.unavailable_reason else {})}
            for o in self._options
        ]

    def _apply_choices(self, choices: list[_Choice]) -> None:
        self._options = choices
        self._combo.clear()
        for option in choices:
            label = option.label if option.available else f"⚠ {option.label} (nicht verfügbar)"
            self._combo.addItem(label, str(option.value))
            index = self._combo.count() - 1
            self._combo.setItemData(index, option.unavailable_reason or option.description, Qt.ItemDataRole.ToolTipRole)
            if not option.available:
                self._combo.model().item(index).setEnabled(False)
        index = self._combo.findData(self._endpoint)
        if index < 0 and self._endpoint:
            self._combo.addItem(f"⚠ {self._endpoint} (nicht erlaubt)", self._endpoint)
            index = self._combo.count() - 1
            self._combo.model().item(index).setEnabled(False)
        self._combo.setCurrentIndex(index)
        self._combo.setVisible(bool(choices) or bool(self._endpoint))
        self._refresh()

    def _on_endpoint(self, index: int) -> None:
        if self._read_only or index < 0 or not self._combo.model().item(index).isEnabled():
            self._combo.setCurrentIndex(self._combo.findData(self._endpoint))
            return
        endpoint = self._combo.itemData(index)
        if endpoint != self._endpoint:
            self._endpoint = endpoint
            self._edited()

    def _edited(self, *_: Any) -> None:
        self._null = False
        self._refresh()
        self._user_changed()

    # -- Aktionen ---------------------------------------------------------------------------
    def _payload(self) -> dict[str, str] | None:
        error = self.input_error()
        if error:
            self._result.show_message(error, "error")
            return None
        return {**(self.value() or {}), "url": self.url()}

    def _on_test(self) -> None:
        if payload := self._payload():
            self.test_requested.emit(payload)

    def _on_apply(self) -> None:
        if payload := self._payload():
            self.apply_requested.emit(payload)

    def set_busy(self, kind: str, message: str = "") -> None:
        """``kind``: ``"test"``, ``"apply"`` oder ``""`` (fertig)."""
        self._busy = kind
        if kind:
            self._busy_value = self.value()
            self._result.show_message(message or ("Verbindung wird getestet …" if kind == "test" else "Verbinden …"), "busy")
        self._refresh()

    def show_result(self, ok: bool, message: str) -> None:
        """Zeigt ein Ergebnis; bezieht es sich auf inzwischen geänderte Eingaben, wird das kenntlich gemacht."""
        outdated = self._busy_value is not None and self._busy_value != self.value()
        kind, self._busy = self._busy, ""
        prefix = "Test: " if kind == "test" else ""
        if outdated:
            self._result.show_message(f"{prefix}Ergebnis gilt für vorherige Eingabe: {message}", "warning")
            self._result_value = None
        else:
            self._result.show_message(prefix + message, "success" if ok else "error")
            self._result_value = self.value()
        self._busy_value = None
        self._refresh()

    def result_text(self) -> str:
        return self._result.text()

    # -- Darstellung ---------------------------------------------------------------------------
    def _refresh(self) -> None:
        error = self.input_error()
        if error and not self._null:
            self._url.setText(f"✖ {error}")
        else:
            self._url.setText("" if self._null else self.url())
        if self._result_value is not None and self._result_value != self.value():
            self._result_value = None
            self._result.show_message("")
        self._address.setReadOnly(self._read_only)
        self._combo.setEnabled(not self._read_only)
        usable = not self._read_only and not self._busy and not error and not self._null
        self._test.setEnabled(usable)
        self._apply.setEnabled(usable)

    def _apply_read_only(self, read_only: bool) -> None:
        self._refresh()


def _demo() -> None:  # pragma: no cover – python server_connection_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    editor = ServerConnectionEditor(endpoints=["/api/v1", "/api/v2"])
    editor.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
    editor.test_requested.connect(lambda p: editor.show_result(True, f"{p['url']} – Test simuliert"))
    editor.apply_requested.connect(lambda p: editor.show_result(True, "Übernahme simuliert"))
    editor.resize(460, 160)
    editor.show()
    app.exec()


if __name__ == "__main__":
    _demo()
