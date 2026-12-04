"""Basisklasse für eigene Editoren (Erweiterungsvertrag des Frameworks).

Die eingebauten Editoren sind autarke Einzeldateien (``dynamic_settings_widget/standalone``)
und erfüllen denselben Vertrag strukturell; ``StatusLabel`` wird von dort übernommen.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QWidget

from ..core.datatypes import Constraints, Option, same
from ..standalone.status_label import StatusLabel


class ValueEditor(QWidget):
    """Basisklasse: ein bearbeitbarer Wert, unabhängig von Dialog und Adapter.

    * ``value()`` / ``set_value()`` – lesen und setzen; ``None`` bedeutet „nicht gesetzt“.
    * ``value_changed`` – bei jeder Wertänderung (auch programmatisch).
    * ``value_edited`` – nur bei Änderung durch den Benutzer.
    * ``set_read_only()``, ``set_constraints()``, ``set_choices()`` – Konfiguration.
    * ``input_error()`` – Grund, falls die aktuelle Eingabe keinen Wert ergibt.

    ``set_value`` wandelt nie still um: Ein Wert falschen Typs löst ``ValueError``
    aus. Werte außerhalb der Grenzen werden unverändert dargestellt.
    """

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._constraints = Constraints()
        self._read_only = False
        self._silent = 0
        self._last_error = ""

    # -- von Unterklassen zu implementieren ----------------------------------------------
    def value(self) -> Any:
        raise NotImplementedError

    def _apply_value(self, value: Any) -> None:
        raise NotImplementedError

    def _apply_constraints(self, constraints: Constraints) -> None:
        pass

    def _apply_choices(self, choices: list[Option]) -> None:
        pass

    def _apply_read_only(self, read_only: bool) -> None:
        self.setEnabled(not read_only)

    def input_error(self) -> str:
        return ""

    def commit(self) -> None:
        """Übernimmt eine noch nicht abgeschlossene Texteingabe."""

    # -- öffentliche Schnittstelle -------------------------------------------------------
    def set_value(self, value: Any) -> None:
        old = self.value()
        with self._programmatic():
            self._apply_value(value)
        new = self.value()
        if not same(old, new):
            self.value_changed.emit(new)
        self._check_error()

    def set_constraints(self, constraints: Constraints) -> None:
        self._constraints = constraints
        with self._programmatic():
            self._apply_constraints(constraints)
            if constraints.choices is not None:
                self._apply_choices(list(constraints.choices))

    def constraints(self) -> Constraints:
        return self._constraints

    def set_choices(self, choices: Iterable[Any]) -> None:
        options = [Option.parse(c) for c in choices]
        self._constraints = self._constraints.merged(choices=tuple(options))
        with self._programmatic():
            self._apply_choices(options)

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = read_only
        self._apply_read_only(read_only)

    def is_read_only(self) -> bool:
        return self._read_only

    # -- Hilfen für Unterklassen ------------------------------------------------------------
    @contextmanager
    def _programmatic(self):
        self._silent += 1
        try:
            yield
        finally:
            self._silent -= 1

    def _user_changed(self, *_: Any) -> None:
        """Von Unterklassen bei Benutzereingaben aufzurufen."""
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


class _WheelGuard(QObject):
    """Verhindert versehentliche Wertänderungen beim Scrollen einer Seite."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(obj, QWidget) and not obj.hasFocus():
            event.ignore()
            return True
        return False


_guard: _WheelGuard | None = None


def guard_wheel(widget: QWidget) -> None:
    global _guard
    if _guard is None:
        _guard = _WheelGuard()
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.installEventFilter(_guard)


__all__ = ["StatusLabel", "ValueEditor", "guard_wheel"]
