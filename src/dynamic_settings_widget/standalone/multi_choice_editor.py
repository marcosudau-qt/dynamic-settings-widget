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

"""MultiChoiceEditor – mehrere Werte aus einer Liste ankreuzen.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from multi_choice_editor import MultiChoiceEditor

    multi = MultiChoiceEditor()
    multi.set_choices([("hey", "Hey Computer"), ("ok", "OK Rechner"), ("hallo", "Hallo Assistent")])
    multi.set_value(["hey"])
    multi.value_edited.connect(print)            # Liste in Anzeigereihenfolge

Höhe: Standardmäßig wächst die Liste mit der Zahl der Optionen, alle Einträge sind
gleichzeitig sichtbar und gescrollt wird mit der umgebenden Seite (keine verschachtelte
Scrollfläche). Ändern sich die Optionen, passt sich die Höhe an. Für außergewöhnlich
lange Listen begrenzt ``max_lines`` die Höhe; erst dann scrollt die Liste selbst.
``lines`` ist die Mindesthöhe in Zeilen (früher: feste Höhe; bestehende Angaben bleiben
gültig). Nicht mehr angebotene, aber gewählte Werte bleiben als „⚠ … (nicht verfügbar)“
sichtbar und gewählt. Optionen (``configure``): ``optional``, ``lines``, ``max_lines``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

__all__ = ["MultiChoiceEditor"]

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


class _List(QListWidget):
    """Liste ohne eigene Scrollfläche, solange alles hineinpasst; das Mausrad scrollt dann die Seite."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.verticalScrollBar().maximum() == 0 or not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class MultiChoiceEditor(_ValueWidget):
    """Liste mehrerer auswählbarer Werte."""

    OPTIONS = ("optional", "lines", "max_lines")

    def __init__(self, parent: QWidget | None = None, *, lines: int = 1, max_lines: int | None = None) -> None:
        super().__init__(parent)
        self._current: list[Any] | None = []
        self._options: list[_Choice] = []
        self._lines = lines
        self._max_lines = max_lines
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._list = _List(self)
        self._list.setMinimumWidth(80)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._list.itemChanged.connect(self._on_item)
        layout.addWidget(self._list)
        bar = QHBoxLayout()
        self._all = QPushButton("Alle", self)
        self._none = QPushButton("Keine", self)
        self._invert = QPushButton("Invertieren", self)
        for button, checked in ((self._all, True), (self._none, False)):
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, c=checked: self._set_all(c))
            bar.addWidget(button)
        self._invert.setAutoDefault(False)
        self._invert.clicked.connect(self._invert_selection)
        bar.addWidget(self._invert)
        bar.addStretch(1)
        layout.addLayout(bar)
        self.setFocusProxy(self._list)
        self._apply_options()

    @property
    def list_widget(self) -> QListWidget:
        return self._list

    def set_choices(self, choices: Iterable[Any]) -> None:
        """Neue Optionen; die Höhe folgt der neuen Anzahl."""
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

    def _set_option(self, key: str, value: Any) -> None:
        if key == "lines" and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError("lines: Ganzzahl ≥ 1 erwartet")
        if key == "max_lines" and value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError("max_lines: Ganzzahl ≥ 1 oder None erwartet")
        super()._set_option(key, value)

    def _apply_options(self) -> None:
        self._update_height()

    def value(self) -> list[Any] | None:
        return None if self._current is None else list(self._current)

    def _apply_value(self, value: Any) -> None:
        if value is not None and (not isinstance(value, list) or not all(_is_scalar(v) for v in value)):
            raise ValueError("Liste skalarer Werte erwartet")
        self._current = None if value is None else list(value)
        self._rebuild()

    def visible_rows(self) -> int:
        """Zeilen, für die die Liste Platz bietet (ohne eigenes Scrollen)."""
        rows = max(self._lines, self._list.count(), 1)
        return rows if self._max_lines is None else min(rows, max(self._max_lines, 1))

    def _row_height(self) -> int:
        return self._list.sizeHintForRow(0) if self._list.count() else self._list.fontMetrics().height() + 8

    def _update_height(self) -> None:
        frame = 2 * self._list.frameWidth()
        self._list.setFixedHeight(self._row_height() * self.visible_rows() + frame + 2)
        capped = self._max_lines is not None and self._list.count() > self._max_lines
        policy = Qt.ScrollBarPolicy.ScrollBarAsNeeded if capped else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        self._list.setVerticalScrollBarPolicy(policy)
        self.updateGeometry()

    def _rebuild(self) -> None:
        self._list.clear()
        current = self._current or []
        shown = list(self._options)
        for value in current:
            if not any(_same(value, o.value) for o in shown):
                shown.append(_Choice(value, str(value), available=False))
        for option in shown:
            label = option.label if option.available else f"⚠ {option.label} (nicht verfügbar)"
            item = QListWidgetItem(label)
            item.setData(_VALUE, option)
            item.setToolTip("\n".join(filter(None, (option.description or label, option.unavailable_reason))))
            checked = any(_same(option.value, v) for v in current)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self._list.addItem(item)
        self._apply_read_only(self._read_only)
        self._update_height()

    def _items(self) -> list[QListWidgetItem]:
        return [self._list.item(i) for i in range(self._list.count())]

    def _on_item(self, item: QListWidgetItem) -> None:
        if self._silent or self._read_only:
            return
        option = item.data(_VALUE)
        selected = any(_same(option.value, value) for value in self._current or ())
        if not selected and not option.available:
            with self._programmatic():
                item.setCheckState(Qt.CheckState.Unchecked)
            return
        self._take_checked()

    def _set_all(self, checked: bool) -> None:
        if self._read_only:
            return
        with self._programmatic():
            for item in self._items():
                if not checked or item.data(_VALUE).available:
                    item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self._take_checked()

    def _invert_selection(self) -> None:
        if self._read_only:
            return
        with self._programmatic():
            for item in self._items():
                check = item.data(_VALUE).available and item.checkState() != Qt.CheckState.Checked
                item.setCheckState(Qt.CheckState.Checked if check else Qt.CheckState.Unchecked)
        self._take_checked()

    def _take_checked(self) -> None:
        previous = self._current
        self._current = [item.data(_VALUE).value for item in self._items()
                         if item.checkState() == Qt.CheckState.Checked]
        self._apply_read_only(self._read_only)
        if not _same(previous, self._current):
            self._user_changed()

    def _apply_read_only(self, read_only: bool) -> None:
        # Die Liste bleibt lesbar; nur die Häkchen sind gesperrt.
        with self._programmatic():
            for item in self._items():
                flags = Qt.ItemFlag.ItemIsSelectable
                if not read_only and (item.data(_VALUE).available or item.checkState() == Qt.CheckState.Checked):
                    flags |= Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
        self._all.setEnabled(not read_only)
        self._none.setEnabled(not read_only)
        self._invert.setEnabled(not read_only)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange) and hasattr(self, "_list"):
            self._update_height()


def _demo() -> None:  # pragma: no cover – python multi_choice_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    multi = MultiChoiceEditor()
    multi.set_choices([("hey", "Hey Computer"), ("ok", "OK Rechner"), ("hallo", "Hallo Assistent"), ("los", "Los geht's")])
    multi.set_value(["hey"])
    multi.value_edited.connect(print)
    multi.show()
    app.exec()


if __name__ == "__main__":
    _demo()
