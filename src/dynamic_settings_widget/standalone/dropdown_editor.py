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

"""DropdownEditor – Auswahl genau eines beschrifteten Werts aus einer Liste.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from dropdown_editor import DropdownEditor

    combo = DropdownEditor(placeholder="Bitte wählen")
    combo.set_choices([("de", "Deutsch"), ("en", "Englisch"), {"value": "fr", "label": "Französisch"}])
    combo.set_value("de")
    combo.value_edited.connect(print)

Werte dürfen Text, Zahl oder Wahrheitswert sein und behalten ihren Typ (``True`` bleibt
``True``, nicht ``1``). Ist der aktuelle Wert nicht (mehr) in der Liste, bleibt er als
„⚠ … (nicht verfügbar)“ sichtbar, statt still ersetzt zu werden. Das Mausrad wirkt nur
mit Fokus. Optionen (``configure``): ``optional`` (Eintrag „— nicht gesetzt —“), ``placeholder``.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

__all__ = ["DropdownEditor"]

_VALUE = Qt.ItemDataRole.UserRole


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


class DropdownEditor(_ValueWidget):
    """Auswahl aus beschrifteten Werten."""

    OPTIONS = ("optional", "placeholder")

    def __init__(self, parent: QWidget | None = None, *, placeholder: str = "Bitte auswählen") -> None:
        super().__init__(parent)
        self._options: list[_Choice] = []
        self._current: Any = None
        self._placeholder = placeholder
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._combo = QComboBox(self)
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._combo.setMinimumContentsLength(10)
        _guard_wheel(self._combo)
        self._combo.activated.connect(self._on_activated)
        layout.addWidget(self._combo)
        self.setFocusProxy(self._combo)
        self._apply_options()

    @property
    def combo_box(self) -> QComboBox:
        return self._combo

    def set_choices(self, choices: Iterable[Any]) -> None:
        """Neue Auswahlliste; der aktuelle Wert bleibt erhalten (ggf. als „nicht verfügbar“)."""
        self._options = [_Choice.parse(c) for c in choices]
        with self._programmatic():
            self._rebuild()

    def choices(self) -> list[dict[str, Any]]:
        return [
            {"value": o.value, "label": o.label, "description": o.description,
             **({"available": False} if not o.available else {}),
             **({"unavailable_reason": o.unavailable_reason} if o.unavailable_reason else {})}
            for o in self._options
        ]

    def _on_activated(self, index: int) -> None:
        box = self._combo.itemData(index, _VALUE)
        if box is None or not box.available or self._read_only:
            with self._programmatic():
                self._rebuild()
            return
        if _same(box.value, self._current):
            return
        self._current = box.value
        with self._programmatic():
            self._rebuild()
        self._user_changed()

    def value(self) -> Any:
        return self._current

    def _apply_value(self, value: Any) -> None:
        if value is not None and not _is_scalar(value):
            raise ValueError("Skalarer Auswahlwert erwartet")
        self._current = value
        self._rebuild()

    def _apply_options(self) -> None:
        self._combo.setPlaceholderText(self._placeholder)
        self._rebuild()

    def _rebuild(self) -> None:
        self._combo.clear()
        if self._optional:
            self._combo.addItem("— nicht gesetzt —", _Choice(None, ""))
        options = list(self._options)
        if self._current is not None and not any(_same(self._current, o.value) for o in self._options):
            options.append(_Choice(self._current, str(self._current), available=False))
        for option in options:
            label = option.label if option.available else f"⚠ {option.label} (nicht verfügbar)"
            self._combo.addItem(label, option)
            index = self._combo.count() - 1
            tooltip = "\n".join(filter(None, (option.description, option.unavailable_reason)))
            if tooltip:
                self._combo.setItemData(index, tooltip, Qt.ItemDataRole.ToolTipRole)
            if not option.available:
                self._combo.model().item(index).setEnabled(False)
        index = -1
        for position in range(self._combo.count()):
            if _same(self._combo.itemData(position, _VALUE).value, self._current):
                index = position
        self._combo.setCurrentIndex(index)


def _demo() -> None:  # pragma: no cover – python dropdown_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    combo = DropdownEditor()
    combo.set_choices([("de", "Deutsch"), ("en", "Englisch")])
    combo.value_edited.connect(print)
    combo.show()
    app.exec()


if __name__ == "__main__":
    _demo()
