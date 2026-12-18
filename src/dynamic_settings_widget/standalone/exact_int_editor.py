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

"""Exakte Dezimal-Ganzzahlen. Kopierbare Einzeldatei mit stdlib und PySide6."""

from copy import deepcopy
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

__all__ = ["ExactIntEditor"]


# ── Strukturwertbasis ──
class _ValueWidget(QWidget):
    """Gemeinsames Signal- und Lebenszyklusverhalten der autarken Editoren."""

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)
    input_pending_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = None
        self._unknown = False
        self._read_only = False
        self._options = {"optional": False}
        self._error = ""
        self._pending = False

    def value(self):
        return deepcopy(self._value)

    def options(self):
        return deepcopy(self._options)

    def constraints(self):
        return self.options()

    def set_constraints(self, **options):
        self.configure(**options)

    def configure(self, **options):
        if unknown := options.keys() - self._options.keys():
            raise TypeError(f"Unbekannte Optionen: {', '.join(sorted(unknown))}")
        self._options.update(deepcopy(options))
        self._sync_controls()
        self._check_error()

    def set_optional(self, optional):
        self.configure(optional=bool(optional))

    def is_optional(self):
        return self._options["optional"]

    def set_choices(self, choices):
        """Freie Eingabe; Auswahllisten haben hier keine Wirkung."""

    def set_read_only(self, read_only):
        self._read_only = bool(read_only)
        self._sync_controls()

    def is_read_only(self):
        return self._read_only

    def is_unknown(self):
        return self._unknown

    def set_unknown(self):
        self._set_value(None, unknown=True)

    def set_value(self, value):
        self._set_value(value, unknown=False)

    def _set_value(self, value, *, unknown):
        self._check_type(value)
        changed = not self._equal(value, self._value) or self._unknown != unknown
        self._unknown = unknown
        self._value = deepcopy(value)
        self._render()
        if changed:
            self.value_changed.emit(self.value())
        self._check_error()

    @staticmethod
    def _equal(first, second):
        return first == second

    def _publish(self, value):
        changed = self._unknown or not self._equal(value, self._value)
        self._unknown = False
        self._value = deepcopy(value)
        self._sync_controls()
        if changed:
            self.value_changed.emit(self.value())
            self.value_edited.emit(self.value())
        self._check_error()

    def has_uncommitted_input(self):
        return self._pending

    def _set_pending(self, pending):
        if self._pending != pending:
            self._pending = pending
            self.input_pending_changed.emit(pending)

    def _check_error(self):
        error = self.input_error()
        self._display_error(error)
        if error != self._error:
            self._error = error
            self.input_error_changed.emit(error)
# ── Ende Strukturwertbasis ──


class ExactIntEditor(_ValueWidget):
    """Textbasierte Ganzzahl mit exakten Python-Bounds und optionalem Nullwert."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._options.update(minimum=None, maximum=None, unit="")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.line_edit = QLineEdit(self)
        self.line_edit.setAccessibleName("Ganzzahl")
        self.line_edit.setMinimumWidth(90)
        self.line_edit.setMaxLength(32767)
        self.line_edit.textEdited.connect(self._edited)
        self.line_edit.editingFinished.connect(self.commit)
        self.unit_label = QLabel(self)
        self.unit_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.line_edit, 1)
        layout.addWidget(self.unit_label)
        self.setFocusProxy(self.line_edit)
        self._sync_controls()

    @staticmethod
    def _check_type(value):
        if value is not None and type(value) is not int:
            raise ValueError("Ganzzahl erwartet")
        if value is not None:
            str(value)  # Python schützt vor extrem langen Dezimaldarstellungen.

    def _render(self):
        self._set_pending(False)
        self.line_edit.setText("" if self._value is None else str(self._value))
        self._sync_controls()

    def _sync_controls(self):
        self.line_edit.setReadOnly(self._read_only)
        self.line_edit.setPlaceholderText("Unbekannt" if self._unknown else "Nicht gesetzt")
        unit = self._options["unit"]
        self.unit_label.setText(unit)
        self.unit_label.setVisible(bool(unit))

    def _edited(self, _text):
        self._set_pending(True)
        self._check_error()

    def _parse(self):
        text = self.line_edit.text()
        if not text and (self.is_optional() or not self._pending and self._value is None):
            return None
        if not re.fullmatch(r"[+-]?[0-9]+", text):
            raise ValueError("Ganzzahl in Dezimalschreibweise eingeben")
        try:
            number = int(text)
        except ValueError:
            raise ValueError("Ganzzahldarstellung ist zu lang") from None
        low, high = self._options["minimum"], self._options["maximum"]
        if low is not None and number < low or high is not None and number > high:
            raise ValueError("Ganzzahl liegt außerhalb der erlaubten Grenzen")
        return number

    def input_error(self):
        try:
            self._parse()
        except ValueError as exc:
            return str(exc)
        return ""

    def _display_error(self, error):
        self.line_edit.setToolTip(error)

    def commit(self):
        if self._read_only or not self.isEnabled() or not self._pending:
            return
        try:
            value = self._parse()
        except ValueError:
            self._check_error()
            return
        self._set_pending(False)
        self._publish(value)


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    editor = ExactIntEditor()
    editor.set_value(2**63 - 1)
    editor.show()
    app.exec()
