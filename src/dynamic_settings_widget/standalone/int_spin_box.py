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

"""IntSpinBox – Ganzzahleingabe mit Grenzen, Schrittweite, Einheit und „nicht gesetzt“.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from int_spin_box import IntSpinBox

    spin = IntSpinBox()
    spin.configure(minimum=0, maximum=5000, step=50, unit="ms")
    spin.set_value(250)
    spin.value_edited.connect(print)          # nur Benutzereingaben
    spin.configure(inline_edit=True)          # kompakte Wertanzeige, Klick/F2 öffnet die Spinbox

Exakt bis ±2⁵³. Werte werden nie still gekappt: Ein programmatisch gesetzter Wert
außerhalb der Grenzen bleibt erhalten und sichtbar. Optionen (``configure``):
``optional``, ``minimum``, ``maximum``, ``step``, ``precision`` (ohne Wirkung), ``unit``,
``inline_edit``.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QFont, QKeyEvent, QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QToolButton, QWidget

__all__ = ["IntSpinBox", "MAX_SAFE_INT"]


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


# ── Zahlenkern ─ identisch in int_spin_box.py, float_spin_box.py, slider_spin_box.py (bewusst kopiert) ──
#: Größter exakt darstellbarer Ganzzahlbetrag (Basis ist QDoubleSpinBox, QSpinBox hätte nur 32 Bit).
MAX_SAFE_INT = 2**53
_FLOAT_LIMIT = 1e15
_DEFAULT_PRECISION = 2


def _format_number(value: float | int) -> str:
    return str(value) if isinstance(value, int) else f"{value:.12g}"


class _SpinBox(QDoubleSpinBox):
    """Spinbox mit „nicht gesetzt“-Zustand; Punkt und Komma gelten als Dezimaltrennzeichen."""

    null_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        self._null = False
        self.allow_null = False
        super().__init__(parent)
        self._unit = ""
        self.setGroupSeparatorShown(False)
        self.setKeyboardTracking(True)
        self.setAccelerated(True)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lineEdit().textEdited.connect(self._on_text_edited)
        self.editingFinished.connect(self._restore_suffix)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(min(max(hint.width(), 110), 170), hint.height())

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 90), hint.height())

    def is_null(self) -> bool:
        return self._null

    def set_null(self, null: bool) -> None:
        self._null = null
        # setSuffix() erneuert die Anzeige über textFromValue().
        super().setSuffix("​")
        super().setSuffix("" if null or not self._unit else f" {self._unit}")

    def set_unit(self, unit: str) -> None:
        self._unit = unit
        self.set_null(self._null)

    def textFromValue(self, value: float) -> str:
        return "" if self._null else super().textFromValue(value)

    def _normalize(self, text: str) -> str:
        point = self.locale().decimalPoint()
        return text.replace(".", point).replace(",", point)

    def validate(self, text: str, pos: int):
        suffix = self.suffix()
        body = text[: -len(suffix)] if suffix and text.endswith(suffix) else text
        normalized = self._normalize(body) + (suffix if body is not text else "")
        if self.allow_null and not body.strip():
            return QValidator.State.Intermediate, normalized, pos
        state = super().validate(normalized, pos)
        return (state[0], normalized, pos) if isinstance(state, tuple) else (state, normalized, pos)

    def valueFromText(self, text: str) -> float:
        suffix = self.suffix()
        body = text[: -len(suffix)] if suffix and text.endswith(suffix) else text
        return super().valueFromText(self._normalize(body) + (suffix if body is not text else ""))

    def _body(self) -> str:
        text = self.lineEdit().text()
        suffix = self.suffix().strip()
        return text.removesuffix(suffix).strip() if suffix else text.strip()

    def _on_text_edited(self, _: str) -> None:
        body = self._body()
        if not body:
            if self.allow_null and not self._null:
                self.set_null(True)
                self.null_changed.emit()
        elif self._null and self.hasAcceptableInput():
            self._null = False
            self.null_changed.emit()

    def leave_null(self) -> None:
        """Ein Wert wurde eingegeben; laufende Texteingaben werden dabei nicht umformatiert."""
        self._null = False
        if not self.lineEdit().text():
            self.set_null(False)

    def _restore_suffix(self) -> None:
        if not self._null and self._unit and not self.suffix():
            self.set_null(False)

    def stepBy(self, steps: int) -> None:
        if self._null:
            start = 0.0 if self.minimum() <= 0 <= self.maximum() else self.minimum()
            self.blockSignals(True)
            self.setValue(start)
            self.blockSignals(False)
            self.set_null(False)
            self.null_changed.emit()
            return
        super().stepBy(steps)

    def stepEnabled(self):
        if self._null and not self.isReadOnly():
            return self.StepEnabledFlag.StepUpEnabled | self.StepEnabledFlag.StepDownEnabled
        return super().stepEnabled()


class _ValueButton(QToolButton):
    """Kompakte Wertanzeige des Inline-Modus; Klick, Eingabe, Leertaste oder F2 öffnen den Editor."""

    activated = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        font = self.font()
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.setToolTip("Zum Bearbeiten klicken (oder Eingabe/F2)")
        self.clicked.connect(self.activated)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            self.activated.emit()
            return
        super().keyPressEvent(event)


class _NumberEditor(_ValueWidget):
    """Gemeinsame Logik der Zahleneditoren.

    Programmatisch gesetzte Werte bleiben exakt erhalten, auch wenn die Anzeige weniger
    Nachkommastellen hat. Ein gesetzter Wert außerhalb der Grenzen wird nicht gekappt; der
    Eingabebereich wird vorübergehend erweitert.
    """

    integer = False
    OPTIONS: tuple[str, ...] = ("optional", "minimum", "maximum", "step", "precision", "unit", "inline_edit")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._exact: int | float | None = 0
        self._minimum: int | float | None = None
        self._maximum: int | float | None = None
        self._step: int | float | None = None
        self._precision: int | None = None
        self._unit = ""
        self._inline_edit = False
        self._inline_start: int | float | None = None
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._spin = _SpinBox(self)
        _guard_wheel(self._spin)
        self._display = _ValueButton(self)
        self._display.activated.connect(self.start_inline_edit)
        self._display.hide()
        self._value_host = QWidget(self)
        host = QHBoxLayout(self._value_host)
        host.setContentsMargins(0, 0, 0, 0)
        host.setSpacing(0)
        host.addWidget(self._spin)
        host.addWidget(self._display)
        self._layout.addWidget(self._value_host)
        self._layout.addStretch(1)
        self.setFocusProxy(self._spin)
        self._spin.installEventFilter(self)
        with self._programmatic():
            self._apply_options()
        self._spin.valueChanged.connect(self._on_value_changed)
        self._spin.null_changed.connect(self._on_spin)
        self._spin.editingFinished.connect(self._finish_inline_edit)

    # -- Konfiguration -------------------------------------------------------------------
    @property
    def spin_box(self) -> QDoubleSpinBox:
        """Die eigentliche Spinbox (auch bei Ganzzahlen eine ``QDoubleSpinBox``)."""
        return self._spin

    def set_range(self, minimum: int | float | None, maximum: int | float | None) -> None:
        self.configure(minimum=minimum, maximum=maximum)

    def minimum(self) -> int | float | None:
        return self._minimum

    def maximum(self) -> int | float | None:
        return self._maximum

    def set_step(self, step: int | float | None) -> None:
        self.configure(step=step)

    def set_precision(self, precision: int | None) -> None:
        self.configure(precision=precision)

    def set_unit(self, unit: str) -> None:
        self.configure(unit=unit)

    def unit(self) -> str:
        return self._unit

    def _set_option(self, key: str, value: Any) -> None:
        if key in ("minimum", "maximum", "step") and value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{key}: Zahl oder None erwartet")
            if key == "step" and value <= 0:
                raise ValueError("step muss größer als 0 sein")
        if key == "precision" and value is not None:
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 12:
                raise ValueError("precision: Ganzzahl von 0 bis 12 oder None erwartet")
        if key == "unit":
            value = "" if value is None else str(value)
        if key == "inline_edit":
            value = bool(value)
        super()._set_option(key, value)
        if self._minimum is not None and self._maximum is not None and self._minimum > self._maximum:
            raise ValueError("minimum ist größer als maximum")

    def precision(self) -> int:
        """Angezeigte Nachkommastellen (aus ``precision`` oder abgeleitet aus ``step``)."""
        if self.integer:
            return 0
        if self._precision is not None:
            return self._precision
        if self._step is not None:
            exponent = Decimal(str(self._step)).normalize().as_tuple().exponent
            return max(_DEFAULT_PRECISION if self._step >= 1 else 0, -int(exponent))
        return _DEFAULT_PRECISION

    def step(self) -> float:
        if self._step is not None:
            return self._step
        return 1 if self.integer else 10 ** -self.precision()

    def bounds(self) -> tuple[float, float]:
        limit = MAX_SAFE_INT if self.integer else _FLOAT_LIMIT
        return (-limit if self._minimum is None else self._minimum, limit if self._maximum is None else self._maximum)

    def _apply_options(self) -> None:
        value = self._exact
        self._spin.allow_null = self._optional
        self._spin.setDecimals(self.precision())
        self._spin.setSingleStep(self.step())
        self._spin.set_unit(self._unit)
        self._apply_value(value)
        if self._minimum is not None and self._maximum is not None:
            self._spin.setToolTip(f"{_format_number(self._minimum)} bis {_format_number(self._maximum)} {self._unit}".strip())
        else:
            self._spin.setToolTip("")
        if not self._inline_edit:
            self._display.hide()
            self._spin.show()
            self.setFocusProxy(self._spin)
        elif not self._spin.hasFocus():
            self._show_display()

    # -- Wert ----------------------------------------------------------------------------
    def value(self) -> int | float | None:
        return self._exact

    def commit(self) -> None:
        self._spin.interpretText()

    def _from_spin(self) -> int | float:
        raw = self._spin.value()
        return int(round(raw)) if self.integer else round(raw, self.precision())

    def _on_value_changed(self, _: float) -> None:
        if not self._silent:
            self._spin.leave_null()
            self._on_spin()

    def _on_spin(self) -> None:
        if self._silent:
            return
        self._exact = None if self._spin.is_null() else self._from_spin()
        self._restore_range()
        self._after_spin()
        self._update_display()
        self._user_changed()

    def _after_spin(self) -> None:
        """Erweiterungspunkt: weitere Darstellungen nachführen."""

    def _restore_range(self) -> None:
        low, high = self.bounds()
        if self._exact is not None and low <= self._exact <= high:
            if (self._spin.minimum(), self._spin.maximum()) != (low, high):
                with self._programmatic():
                    self._spin.setRange(low, high)

    def _check_type(self, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, bool) or not isinstance(value, int if self.integer else (int, float)):
            raise ValueError("Ganzzahl erwartet" if self.integer else "Zahl erwartet")
        if not math.isfinite(value):
            raise ValueError("Endliche Zahl erwartet")
        if abs(value) > (MAX_SAFE_INT if self.integer else _FLOAT_LIMIT):
            raise ValueError("Zahl außerhalb des darstellbaren Bereichs")

    def _apply_value(self, value: Any) -> None:
        self._check_type(value)
        self._exact = value
        if value is None:
            self._spin.set_null(True)
        else:
            low, high = self.bounds()
            self._spin.setRange(min(low, value), max(high, value))
            self._spin.setValue(value)
            self._spin.set_null(False)
        self._update_display()

    def _apply_read_only(self, read_only: bool) -> None:
        if read_only:
            self._finish_inline_edit()
        self._spin.setReadOnly(read_only)
        buttons = QDoubleSpinBox.ButtonSymbols
        self._spin.setButtonSymbols(buttons.NoButtons if read_only else buttons.UpDownArrows)
        self._display.setEnabled(not read_only)

    # -- Inline-Modus --------------------------------------------------------------------
    def display_text(self) -> str:
        """Angezeigter Wert samt Einheit („–“, wenn nicht gesetzt)."""
        if self._exact is None:
            return "–"
        number = self._spin.locale().toString(float(self._exact), "f", self.precision())
        return f"{number} {self._unit}" if self._unit else number

    def _update_display(self) -> None:
        text = self.display_text()
        self._display.setText(text)
        self._display.setAccessibleName(f"Wert {text}, zum Bearbeiten aktivieren")

    def _show_display(self) -> None:
        self._update_display()
        self._spin.hide()
        self._display.show()
        self.setFocusProxy(self._display)

    def is_inline_editing(self) -> bool:
        """Im Inline-Modus: ist der Editor gerade geöffnet?"""
        return self._inline_edit and not self._spin.isHidden()

    def start_inline_edit(self) -> None:
        """Öffnet im Inline-Modus die Spinbox (Eingabe übernimmt, Esc stellt den alten Wert her)."""
        if not self._inline_edit or self._read_only:
            return
        self._inline_start = self._exact
        self._display.hide()
        self._spin.show()
        self.setFocusProxy(self._spin)
        self._spin.setFocus(Qt.FocusReason.OtherFocusReason)
        self._spin.selectAll()

    def _finish_inline_edit(self) -> None:
        if self._inline_edit and not self._spin.isHidden():
            had_focus = self._spin.hasFocus()
            self._show_display()
            if had_focus:
                self._display.setFocus(Qt.FocusReason.OtherFocusReason)

    def _cancel_inline_edit(self) -> None:
        start = self._inline_start
        if not _same(start, self._exact):
            with self._programmatic():
                self._apply_value(start)
            self._after_spin()
            self._user_changed()
        self._finish_inline_edit()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        spin = getattr(self, "_spin", None)
        if obj is spin and spin is not None and self._inline_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self._cancel_inline_edit()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.commit()
                self._finish_inline_edit()
                return True
        return super().eventFilter(obj, event)
# ── Ende Zahlenkern ──


class IntSpinBox(_NumberEditor):
    """Ganzzahlen mit Grenzen, Schrittweite und Einheit."""

    integer = True


def _demo() -> None:  # pragma: no cover – python int_spin_box.py
    from PySide6.QtWidgets import QApplication, QFormLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    form = QFormLayout(host)
    normal, inline = IntSpinBox(), IntSpinBox()
    normal.configure(minimum=0, maximum=5000, step=50, unit="ms")
    inline.configure(minimum=1, maximum=16, inline_edit=True)
    normal.set_value(250)
    inline.set_value(4)
    for label, editor in (("Verzögerung", normal), ("Sitzungen (inline)", inline)):
        editor.value_edited.connect(lambda v, n=label: print(n, v))
        form.addRow(label, editor)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
