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

"""SwitchEditor – Wahrheitswert als gezeichneter Umschalter mit Zustandstext.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from switch_editor import SwitchEditor

    switch = SwitchEditor(on_text="Aktiv", off_text="Inaktiv")
    switch.set_value(False)
    switch.value_edited.connect(print)     # Klick oder Leertaste

Der Zustand steht immer auch als Text daneben (nicht nur als Farbe); ``None`` zeigt
„Nicht gesetzt“ mit mittig stehendem Knopf. Farben kommen aus der Palette.
Optionen (``configure``): ``optional``, ``on_text``, ``off_text``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QWidget

__all__ = ["SwitchEditor"]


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


class _SwitchButton(QAbstractButton):
    """Gezeichneter Umschalter, per Maus und Leertaste bedienbar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.undefined = False

    def sizeHint(self) -> QSize:
        return QSize(44, 24)

    minimumSizeHint = sizeHint

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = self.palette()
        track = QRectF(2, (self.height() - 20) / 2, 40, 20)
        on = self.isChecked() and not self.undefined
        enabled = self.isEnabled()
        accent = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight)
        text = palette.color(QPalette.ColorGroup.Active if enabled else QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
        muted = QColor(text)
        muted.setAlpha(150)
        if enabled:
            fill = accent if on else palette.color(QPalette.ColorRole.Base)
            border = accent if on else muted
        else:
            border = QColor(text)
            border.setAlpha(90)
            fill = QColor(border) if on else palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window)
        painter.setPen(QPen(border, 1.4))
        painter.setBrush(fill)
        painter.drawRoundedRect(track, 10, 10)
        x = track.center().x() - 7 if self.undefined else (track.right() - 17 if on else track.left() + 3)
        painter.setPen(Qt.PenStyle.NoPen)
        knob = palette.color(QPalette.ColorRole.HighlightedText) if on and enabled else border
        painter.setBrush(knob)
        painter.drawEllipse(QRectF(x, track.top() + 3, 14, 14))
        if self.hasFocus():
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track.adjusted(-1.5, -1.5, 1.5, 1.5), 11, 11)


class SwitchEditor(_ValueWidget):
    """Wahrheitswert als Umschalter mit Zustandstext."""

    OPTIONS = ("optional", "on_text", "off_text")

    def __init__(self, parent: QWidget | None = None, *, on_text: str = "Ein", off_text: str = "Aus") -> None:
        super().__init__(parent)
        self._on_text, self._off_text = on_text, off_text
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._button = _SwitchButton(self)
        self._button.clicked.connect(self._on_clicked)
        self._label = QLabel(off_text, self)
        layout.addWidget(self._button)
        layout.addWidget(self._label)
        layout.addStretch(1)
        self.setFocusProxy(self._button)
        self._update_label()

    @property
    def button(self) -> QAbstractButton:
        return self._button

    def _on_clicked(self) -> None:
        self._button.undefined = False
        self._update_label()
        self._user_changed()

    def _update_label(self) -> None:
        if self._button.undefined:
            self._label.setText("Nicht gesetzt")
        else:
            self._label.setText(self._on_text if self._button.isChecked() else self._off_text)
        self._button.setAccessibleName(self._label.text())

    def value(self) -> bool | None:
        return None if self._button.undefined else self._button.isChecked()

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, bool):
            raise ValueError("Wahrheitswert erwartet")
        self._button.undefined = value is None
        self._button.setChecked(bool(value))
        self._update_label()
        self._button.update()

    def _apply_options(self) -> None:
        self._update_label()


def _demo() -> None:  # pragma: no cover – python switch_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    switch = SwitchEditor(on_text="Aktiv", off_text="Inaktiv")
    switch.value_edited.connect(print)
    switch.show()
    app.exec()


if __name__ == "__main__":
    _demo()
