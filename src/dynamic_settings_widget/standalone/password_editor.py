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

"""PasswordEditor – verdeckte Eingabe mit bewusstem Sichtbarmachen.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from password_editor import PasswordEditor

    editor = PasswordEditor(placeholder="API-Schlüssel")
    editor.set_value(PasswordEditor.STORED)   # „ein Wert ist hinterlegt“ – Inhalt unbekannt
    editor.value()                             # → PasswordEditor.STORED, solange nichts eingegeben wurde
    editor.value_edited.connect(lambda v: ...)  # Klartext nur bei Benutzereingabe

Ein hinterlegter Wert wird nie angezeigt, sondern nur als „gesetzt“ gekennzeichnet;
ein leeres Feld bedeutet dann „unverändert“. Nach ``set_value(...)`` ist die Eingabe
wieder verdeckt. Optionen (``configure``): ``optional``, ``placeholder``, ``revealable``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QToolButton, QWidget

__all__ = ["PasswordEditor", "STORED_SECRET"]


class _StoredSecret:
    """Marke: Ein Geheimwert ist hinterlegt, sein Inhalt ist unbekannt."""

    def __repr__(self) -> str:
        return "<gesetzt>"

    def __copy__(self) -> "_StoredSecret":
        return self

    def __deepcopy__(self, memo: dict) -> "_StoredSecret":
        return self


STORED_SECRET = _StoredSecret()

_EYE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1 8s2.6-5 7-5 7 5 7 5-2.6 5-7 5-7-5-7-5z" '
    'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>'
    '<circle cx="8" cy="8" r="2.2" fill="currentColor"/></svg>'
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


class PasswordEditor(_ValueWidget):
    """Verdeckte Eingabe; ``STORED`` kennzeichnet einen hinterlegten, unbekannten Wert."""

    #: Marke für „hinterlegt“; eine Anwendung darf eine eigene Marke einsetzen (Klassenattribut).
    STORED: Any = STORED_SECRET
    OPTIONS = ("optional", "placeholder", "revealable")

    def __init__(self, parent: QWidget | None = None, *, revealable: bool = True, placeholder: str = "") -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        self._revealable = revealable
        self._stored = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._edit = QLineEdit(self)
        self._edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._edit.setMinimumWidth(80)
        self._edit.textEdited.connect(self._user_changed)
        layout.addWidget(self._edit, 1)
        self._reveal = QToolButton(self)
        self._reveal.setCheckable(True)
        self._reveal.setAutoRaise(True)
        self._reveal.toggled.connect(self._on_reveal)
        layout.addWidget(self._reveal)
        self.setFocusProxy(self._edit)
        self._on_reveal(False)
        _SchemeFollower(self, self._update_icons)
        self._apply_options()

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    def _on_reveal(self, visible: bool) -> None:
        self._edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        text = "Eingabe verbergen" if visible else "Eingabe anzeigen"
        self._reveal.setToolTip(text)
        self._reveal.setAccessibleName(text)

    def hide_text(self) -> None:
        """Verdeckt die Eingabe wieder."""
        self._reveal.setChecked(False)

    def text(self) -> str:
        """Aktuell eingegebener Klartext (leer, wenn nichts eingegeben wurde)."""
        return self._edit.text()

    def value(self) -> Any:
        text = self._edit.text()
        if not text:
            return self.STORED if self._stored else (None if self._optional else "")
        return text

    def _apply_value(self, value: Any) -> None:
        if value is not None and value is not self.STORED and not isinstance(value, str):
            raise ValueError("Text erwartet")
        self._stored = value is self.STORED
        text = value if isinstance(value, str) else ""
        if self._edit.text() != text:
            self._edit.setText(text)
        if not text:
            self.hide_text()
        self._apply_options()

    def _apply_options(self) -> None:
        self._reveal.setVisible(bool(self._revealable))
        hint = "•••••• (gesetzt, leer lassen = unverändert)" if self._stored else self._placeholder
        self._edit.setPlaceholderText(hint)
        self._update_icons()

    def _update_icons(self) -> None:
        self._reveal.setIcon(_svg_icon(_EYE, self))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "_reveal"):
            self._update_icons()

    def _apply_read_only(self, read_only: bool) -> None:
        self._edit.setReadOnly(read_only)
        self._reveal.setEnabled(not read_only)


def _demo() -> None:  # pragma: no cover – python password_editor.py
    from PySide6.QtWidgets import QApplication, QVBoxLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    fresh, stored = PasswordEditor(placeholder="Neuer Schlüssel"), PasswordEditor()
    stored.set_value(PasswordEditor.STORED)
    for editor in (fresh, stored):
        editor.value_edited.connect(lambda v: print("Benutzer hat etwas eingegeben" if v else "leer"))
        layout.addWidget(editor)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
