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

"""ColorEditor – Farbwert als Text (#RRGGBB) mit Vorschau und Farbdialog.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from color_editor import ColorEditor

    color = ColorEditor()
    color.configure(alpha=True)            # erlaubt zusätzlich #AARRGGBB
    color.set_value("#33AA77")
    color.value_edited.connect(print)

Ungültige Eingaben werden nicht umgewandelt: ``value()`` liefert den Text,
``input_error()`` nennt das erwartete Format. Optionen (``configure``): ``optional``, ``alpha``.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QLineEdit, QPushButton, QWidget

__all__ = ["ColorEditor"]

_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_HEX_ALPHA = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})")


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


class ColorEditor(_ValueWidget):
    """Farbwert mit Vorschau und Auswahldialog."""

    OPTIONS = ("optional", "alpha")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._null = False
        self._alpha = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._swatch = QPushButton(self)
        self._swatch.setFixedSize(38, 24)
        self._swatch.setIconSize(QSize(28, 14))
        self._swatch.setAutoDefault(False)
        self._swatch.setToolTip("Farbe auswählen")
        self._swatch.setAccessibleName("Farbe auswählen")
        self._swatch.clicked.connect(self._pick)
        self._edit = QLineEdit("#000000", self)
        self._edit.setMaximumWidth(120)
        self._edit.setMinimumWidth(80)
        self._edit.textEdited.connect(self._on_text)
        layout.addWidget(self._swatch)
        layout.addWidget(self._edit)
        layout.addStretch(1)
        self.setFocusProxy(self._edit)
        self._apply_options()

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    def _pattern(self) -> re.Pattern[str]:
        return _HEX_ALPHA if self._alpha else _HEX

    def input_error(self) -> str:
        text = self._edit.text().strip()
        if not text and (self._null or self._optional):
            return ""
        if self._pattern().fullmatch(text):
            return ""
        return "Farbe im Format #RRGGBB" + (" oder #AARRGGBB" if self._alpha else "") + " eingeben"

    def value(self) -> str | None:
        """Gültiger Farbwert oder der eingegebene Text (siehe ``input_error``)."""
        text = self._edit.text().strip()
        if not text and (self._null or self._optional):
            return None
        return text

    def _on_text(self, *_: Any) -> None:
        self._null = False
        self._paint_swatch()
        self._user_changed()

    def choose(self, current: QColor) -> QColor:
        """Öffnet den Farbdialog (in Tests ersetzbar)."""
        options = QColorDialog.ColorDialogOption(0)
        if self._alpha:
            options = QColorDialog.ColorDialogOption.ShowAlphaChannel
        return QColorDialog.getColor(current, self, "Farbe auswählen", options)

    def _pick(self) -> None:
        if self._read_only:
            return
        visible = self.isVisible()
        chosen = self.choose(QColor(self._edit.text()))
        if chosen.isValid() and not self._read_only and (not visible or self.isVisible()):
            hex_format = QColor.NameFormat.HexArgb if self._alpha and chosen.alpha() < 255 else QColor.NameFormat.HexRgb
            self._edit.setText(chosen.name(hex_format).upper())
            self._on_text()

    def _apply_value(self, value: Any) -> None:
        if value is not None and (not isinstance(value, str) or not _HEX_ALPHA.fullmatch(value)):
            raise ValueError("Farbe im Format #RRGGBB erwartet")
        self._null = value is None
        self._edit.setText(value or "")
        self._paint_swatch()

    def _apply_options(self) -> None:
        self._edit.setPlaceholderText("nicht gesetzt" if self._optional else "#RRGGBB")
        self._paint_swatch()

    def _paint_swatch(self) -> None:
        pixmap = QPixmap(28, 14)
        palette = self.palette()
        pixmap.fill(palette.color(QPalette.ColorRole.Base))
        painter = QPainter(pixmap)
        color = QColor(self._edit.text().strip())
        if color.isValid():
            if color.alpha() < 255:  # Schachbrett zeigt Transparenz
                for x in range(0, 28, 7):
                    for y in range(0, 14, 7):
                        if (x + y) // 7 % 2:
                            painter.fillRect(x, y, 7, 7, QColor("#c8c8c8"))
            painter.fillRect(pixmap.rect(), QBrush(color))
        else:
            painter.setPen(palette.color(QPalette.ColorRole.WindowText))
            painter.drawLine(0, 13, 27, 0)
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(0, 0, 27, 13)
        painter.end()
        self._swatch.setIcon(QIcon(pixmap))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.PaletteChange and hasattr(self, "_swatch"):
            self._paint_swatch()

    def _apply_read_only(self, read_only: bool) -> None:
        self._edit.setReadOnly(read_only)
        self._swatch.setEnabled(not read_only)


def _demo() -> None:  # pragma: no cover – python color_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    color = ColorEditor()
    color.configure(alpha=True)
    color.set_value("#33AA77")
    color.value_edited.connect(print)
    color.show()
    app.exec()


if __name__ == "__main__":
    _demo()
