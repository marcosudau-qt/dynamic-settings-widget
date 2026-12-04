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

"""ChoiceButtonsEditor – exklusive Auswahl über nebeneinanderliegende Schaltflächen.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Enthält
außerdem ``FlowLayout``, ein umbrechendes Layout, das auch einzeln nutzbar ist.

Beispiel::

    from choice_buttons_editor import ChoiceButtonsEditor

    buttons = ChoiceButtonsEditor()
    buttons.set_choices([("off", "Aus"), ("standard", "Standard"), ("high", "Stark")])
    buttons.set_value("standard")
    buttons.value_edited.connect(print)

Bei Platzmangel brechen die Schaltflächen um. Die Auswahl ist zusätzlich zur Farbe
durch Fettschrift gekennzeichnet. Ein Wert, der nicht (mehr) angeboten wird, erscheint
als „⚠ … (nicht verfügbar)“. Optionen (``configure``): ``optional``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QLayout, QLayoutItem, QPushButton, QWidget

__all__ = ["ChoiceButtonsEditor", "FlowLayout"]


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


class FlowLayout(QLayout):
    """Ordnet Elemente nebeneinander an und bricht bei Platzmangel um."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(QMargins(0, 0, 0, 0))
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        width = sum(i.sizeHint().width() for i in self._items) + self.spacing() * max(0, len(self._items) - 1)
        height = max((i.sizeHint().height() for i in self._items), default=0)
        return QSize(width, height)

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect: QRect, *, apply: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            hint = item.sizeHint().boundedTo(QSize(max(rect.width(), item.minimumSize().width()), 10_000))
            if x + hint.width() > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + self.spacing(), 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            line = max(line, hint.height())
        return y + line - rect.y()


class ChoiceButtonsEditor(_ValueWidget):
    """Exklusive Auswahl über Schaltflächen."""

    OPTIONS = ("optional",)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current: Any = None
        self._options: list[_Choice] = []
        self._flow = FlowLayout(self)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self._on_clicked)

    def buttons(self) -> list[QPushButton]:
        return [b for b in self._group.buttons() if isinstance(b, QPushButton)]

    def set_choices(self, choices: Iterable[Any]) -> None:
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

    def _on_clicked(self, index: int) -> None:
        option = self._shown()[index]
        value = option.value
        if self._read_only or not option.available or _same(value, self._current):
            return
        self._current = value
        with self._programmatic():
            self._mark()
        self._user_changed()

    def _shown(self) -> list[_Choice]:
        options = list(self._options)
        if self._current is not None and not any(_same(self._current, o.value) for o in options):
            options.append(_Choice(self._current, str(self._current), available=False))
        return options

    def value(self) -> Any:
        return self._current

    def _apply_value(self, value: Any) -> None:
        if value is not None and not _is_scalar(value):
            raise ValueError("Skalarer Auswahlwert erwartet")
        self._current = value
        self._rebuild()

    def _rebuild(self) -> None:
        shown = self._shown()
        labels = [o.label if o.available else f"⚠ {o.label} (nicht verfügbar)" for o in shown]
        if [b.text().replace("&&", "&") for b in self.buttons()] != labels:
            for button in self.buttons():
                self._group.removeButton(button)
                self._flow.removeWidget(button)
                button.deleteLater()
            for index, label in enumerate(labels):
                button = QPushButton(label.replace("&", "&&"), self)
                button.setCheckable(True)
                button.setAutoDefault(False)
                self._group.addButton(button, index)
                self._flow.addWidget(button)
                button.show()
            self.updateGeometry()
            if self.buttons():
                self.setFocusProxy(self.buttons()[0])
        self._mark()

    def _mark(self) -> None:
        self._group.setExclusive(False)
        for option, button in zip(self._shown(), self.buttons()):
            button.setEnabled(option.available)
            button.setToolTip("\n".join(filter(None, (option.description, option.unavailable_reason))))
            selected = _same(option.value, self._current)
            button.setChecked(selected)
            font = button.font()
            font.setBold(selected)
            button.setFont(font)
        self._group.setExclusive(True)


def _demo() -> None:  # pragma: no cover – python choice_buttons_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    buttons = ChoiceButtonsEditor()
    buttons.set_choices([("off", "Aus"), ("standard", "Standard"), ("high", "Stark")])
    buttons.set_value("standard")
    buttons.value_edited.connect(print)
    buttons.show()
    app.exec()


if __name__ == "__main__":
    _demo()
