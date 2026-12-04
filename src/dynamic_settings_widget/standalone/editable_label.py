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

"""EditableLabel – Text, der wie eine Beschriftung aussieht und bei Bedarf direkt bearbeitet wird.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from editable_label import EditableLabel

    name = EditableLabel(placeholder="Profilname eingeben")
    name.set_value("Büro")
    name.value_edited.connect(print)     # erst nach Bestätigung (Eingabe oder Fokuswechsel)

Bedienung: Doppelklick, F2, Eingabe oder der Stift-Knopf öffnen das Eingabefeld;
Eingabe/Fokuswechsel übernimmt, Esc verwirft. Während der Bearbeitung entstehen keine
Wertsignale – erst die Bestätigung im Feld meldet ``value_edited``. Das ist eine lokale
Bestätigung der Eingabe, keine Speicherung: Was damit geschieht, entscheidet die Anwendung.

Optionen (``configure``): ``optional`` (leer = ``None``), ``placeholder``, ``commit_on_focus_out``.
Weitere Signale: ``editing_started()``, ``editing_finished(bool übernommen)``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QFocusEvent, QGuiApplication, QIcon, QKeyEvent, QMouseEvent, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QToolButton, QWidget

__all__ = ["EditableLabel"]

_PENCIL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M10.8 2.2l3 3-8.3 8.3-3.6.6.6-3.6z" '
    'fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>'
    '<path d="M9.3 3.7l3 3" stroke="currentColor" stroke-width="1.3"/></svg>'
)


# ── Symbole ─ identisch in allen Dateien mit eingebetteten Symbolen (bewusst kopiert) ──
def _svg_icon(svg: str, widget: QWidget, size: int = 16) -> QIcon:
    """Färbt ein eingebettetes SVG (``currentColor``) mit der Palette ein, auch für „deaktiviert“."""
    icon = QIcon()
    ratio = max(1.0, widget.devicePixelRatioF())
    palette = widget.palette()
    for mode, group in ((QIcon.Mode.Normal, QPalette.ColorGroup.Active), (QIcon.Mode.Disabled, QPalette.ColorGroup.Disabled)):
        color = palette.color(group, QPalette.ColorRole.ButtonText).name()
        renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))
        pixmap = QPixmap(int(size * ratio), int(size * ratio))
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap, mode)
    return icon


class _SchemeFollower(QObject):
    """Ruft ``callback`` nach einem Wechsel des Farbschemas erneut auf.

    Paletten werden je nach Stil verzögert aktualisiert, deshalb zweimal (sofort und nach
    150 ms). Als Kindobjekt mit gebundener Methode verbunden: Nach dem Löschen des Widgets
    wird nichts mehr aufgerufen.
    """

    def __init__(self, parent: QWidget, callback) -> None:
        super().__init__(parent)
        self._callback = callback
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._changed)

    def _changed(self, *_: object) -> None:
        for delay in (0, 150):
            QTimer.singleShot(delay, self, self._callback)
# ── Ende Symbole ──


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


class _Display(QLabel):
    """Fokussierbare Anzeige; Doppelklick, F2 und Eingabe öffnen die Bearbeitung."""

    activated = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setContentsMargins(3, 2, 3, 2)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit()
        else:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_F2, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.activated.emit()
            return
        super().keyPressEvent(event)


class _Line(QLineEdit):
    """Eingabefeld mit Esc = verwerfen und Fokusverlust = übernehmen."""

    cancelled = Signal()
    focus_lost = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.focus_lost.emit()


class EditableLabel(_ValueWidget):
    """Beschriftung, die sich bei Bedarf in ein Eingabefeld verwandelt."""

    OPTIONS = ("optional", "placeholder", "commit_on_focus_out")

    editing_started = Signal()
    editing_finished = Signal(bool)

    def __init__(self, parent: QWidget | None = None, *, placeholder: str = "— leer —") -> None:
        super().__init__(parent)
        self._text: str | None = ""
        self._placeholder = placeholder
        self._commit_on_focus_out = True
        self._editing = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._label = _Display(self)
        self._label.activated.connect(self.start_editing)
        self._edit = _Line(self)
        self._edit.setMinimumWidth(80)
        self._edit.hide()
        self._edit.returnPressed.connect(lambda: self.finish_editing(True))
        self._edit.cancelled.connect(lambda: self.finish_editing(False))
        self._edit.focus_lost.connect(self._on_focus_lost)
        self._button = QToolButton(self)
        self._button.setAutoRaise(True)
        self._button.setToolTip("Bearbeiten (F2)")
        self._button.setAccessibleName("Bearbeiten")
        self._button.clicked.connect(self.start_editing)
        layout.addWidget(self._label, 1)
        layout.addWidget(self._edit, 1)
        layout.addWidget(self._button)
        self.setFocusProxy(self._label)
        _SchemeFollower(self, self._update_icon)
        self._apply_options()

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    # -- Bearbeitung ----------------------------------------------------------------------
    def is_editing(self) -> bool:
        return self._editing

    def start_editing(self) -> None:
        if self._editing or self._read_only or not self.isEnabled():
            return
        self._editing = True
        self._edit.setText(self._text or "")
        self._label.hide()
        self._edit.show()
        self.setFocusProxy(self._edit)
        self._edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._edit.selectAll()
        self.editing_started.emit()

    def finish_editing(self, accept: bool = True) -> None:
        """Beendet die Bearbeitung; ``accept`` übernimmt den eingegebenen Text."""
        if not self._editing:
            return
        self._editing = False
        draft = self._edit.text()
        new = None if (not draft and self._optional) else draft
        changed = accept and not _same(new, self._text)
        if changed:
            self._text = new
        had_focus = self._edit.hasFocus()
        self._edit.hide()
        self._label.show()
        self.setFocusProxy(self._label)
        self._show_text()
        if had_focus:
            self._label.setFocus(Qt.FocusReason.OtherFocusReason)
        if changed:
            self._user_changed()
        self.editing_finished.emit(bool(accept))

    def _on_focus_lost(self) -> None:
        if self._editing:
            self.finish_editing(self._commit_on_focus_out)

    def commit(self) -> None:
        self.finish_editing(True)

    # -- Wert ----------------------------------------------------------------------------
    def value(self) -> str | None:
        if not self._text and self._optional:
            return None
        return self._text

    def text(self) -> str:
        return self._text or ""

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ValueError("Text erwartet")
        if self._editing:  # eine programmatische Änderung beendet die Bearbeitung ohne Übernahme
            self._editing = False
            self._edit.hide()
            self._label.show()
            self.setFocusProxy(self._label)
            self.editing_finished.emit(False)
        self._text = value
        self._show_text()

    def _apply_options(self) -> None:
        self._commit_on_focus_out = bool(self._commit_on_focus_out)
        self._edit.setPlaceholderText(self._placeholder)
        self._show_text()
        self._update_icon()

    def _show_text(self) -> None:
        text = self._text or ""
        palette_role = QPalette.ColorRole.PlaceholderText if not text else QPalette.ColorRole.WindowText
        self._label.setForegroundRole(palette_role)
        self._label.setText(text or self._placeholder)
        self._label.setToolTip(text)
        self._label.setAccessibleName(f"{text or 'leer'} – zum Bearbeiten F2")

    def _update_icon(self) -> None:
        self._button.setIcon(_svg_icon(_PENCIL, self))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "_button"):
            self._update_icon()

    def _apply_read_only(self, read_only: bool) -> None:
        if read_only and self._editing:
            self.finish_editing(False)
        self._edit.setReadOnly(read_only)
        self._button.setEnabled(not read_only)
        self._button.setVisible(not read_only)


def _demo() -> None:  # pragma: no cover – python editable_label.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    label = EditableLabel()
    label.set_value("Doppelklick zum Bearbeiten")
    label.value_edited.connect(print)
    label.resize(320, 40)
    label.show()
    app.exec()


if __name__ == "__main__":
    _demo()
