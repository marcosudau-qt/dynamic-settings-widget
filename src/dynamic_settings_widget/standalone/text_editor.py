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

"""TextEditor – ein- oder mehrzeiliger Text.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Die Datei
kann allein in ein anderes Projekt kopiert werden.

Beispiel::

    from text_editor import TextEditor

    editor = TextEditor(placeholder="Name")
    editor.set_value("Anna")                 # programmatisch, kein value_edited
    editor.value_edited.connect(print)       # nur Benutzereingaben
    editor.configure(optional=True)          # leeres Feld = None („nicht gesetzt“)

Optionen (``configure``): ``optional``, ``placeholder``.
Konstruktor: ``multiline`` (mehrzeilig), ``lines`` (sichtbare Zeilen), ``placeholder``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QWidget

__all__ = ["TextEditor"]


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


class TextEditor(_ValueWidget):
    """Ein- oder mehrzeiliger Text. Bei ``optional`` bedeutet ein leeres Feld „nicht gesetzt“ (``None``)."""

    OPTIONS = ("optional", "placeholder")

    def __init__(
        self, parent: QWidget | None = None, *, multiline: bool = False, lines: int = 4, placeholder: str = ""
    ) -> None:
        super().__init__(parent)
        self._null = False
        self._placeholder = placeholder
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._edit: QLineEdit | QPlainTextEdit
        if multiline:
            edit = QPlainTextEdit(self)
            edit.setTabChangesFocus(True)
            edit.setFixedHeight(edit.fontMetrics().lineSpacing() * max(2, lines) + 14)
            edit.textChanged.connect(self._on_text)
            self._edit = edit
        else:
            line = QLineEdit(self)
            line.textEdited.connect(self._on_text)
            self._edit = line
        self._edit.setMinimumWidth(80)
        layout.addWidget(self._edit)
        self.setFocusProxy(self._edit)
        self._apply_options()

    @property
    def line_edit(self) -> QLineEdit | QPlainTextEdit:
        """Das eigentliche Eingabefeld (``QLineEdit`` bzw. ``QPlainTextEdit``)."""
        return self._edit

    def text(self) -> str:
        return self._edit.text() if isinstance(self._edit, QLineEdit) else self._edit.toPlainText()

    def _on_text(self, *_: Any) -> None:
        if not self._silent:
            self._null = False
            self._user_changed()

    def value(self) -> str | None:
        text = self.text()
        if not text and (self._null or self._optional):
            return None
        return text

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ValueError("Text erwartet")
        self._null = value is None
        text = value or ""
        if self.text() != text:
            if isinstance(self._edit, QLineEdit):
                self._edit.setText(text)
            else:
                self._edit.setPlainText(text)

    def _apply_options(self) -> None:
        self._edit.setPlaceholderText(self._placeholder)

    def _apply_read_only(self, read_only: bool) -> None:
        self._edit.setReadOnly(read_only)


def _demo() -> None:  # pragma: no cover – python text_editor.py
    from PySide6.QtWidgets import QApplication, QVBoxLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    single, multi = TextEditor(placeholder="Einzeilig"), TextEditor(multiline=True, lines=3)
    for editor in (single, multi):
        editor.value_edited.connect(lambda v: print("Benutzer:", repr(v)))
        layout.addWidget(editor)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
