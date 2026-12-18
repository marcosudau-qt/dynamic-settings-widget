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

"""StructureViewer als kopierbare Einzeldatei mit stdlib und PySide6."""

from copy import deepcopy
import json
import math

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout, QWidget

__all__ = ["StructureViewer"]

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


def _is_json(value, depth=0):
    if depth > 40:
        return False
    if value is None or type(value) in (str, bool, int):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return all(_is_json(item, depth + 1) for item in value)
    if type(value) is dict:
        return all(type(key) is str and _is_json(item, depth + 1) for key, item in value.items())
    return False


class StructureViewer(_ValueWidget):
    """Lesbare Ansicht für JSON-Objekte und Listen von JSON-Objekten."""

    def __init__(self, parent=None, *, object_list=False):
        super().__init__(parent)
        self._object_list = object_list
        self._read_only = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.text_view = QPlainTextEdit(self)
        self.text_view.setReadOnly(True)
        self.text_view.setAccessibleName("Strukturierter Wert")
        self.text_view.setMinimumHeight(72)
        self.text_view.setMaximumHeight(160)
        layout.addWidget(self.text_view)
        self.setFocusProxy(self.text_view)
        self._render()

    @staticmethod
    def _serialize(value):
        return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=True)

    @classmethod
    def _equal(cls, first, second):
        return cls._serialize(first) == cls._serialize(second)

    def _check_type(self, value):
        if value is None:
            return
        root_ok = type(value) is list and all(type(item) is dict for item in value) if self._object_list else type(value) is dict
        if not root_ok or not _is_json(value):
            raise ValueError("Liste von JSON-Objekten erwartet" if self._object_list else "JSON-Objekt erwartet")
        self._serialize(value)

    def _render(self):
        if self._unknown:
            text = "Unbekannt"
        elif self._value is None:
            text = "Nicht gesetzt"
        else:
            text = self._serialize(self._value)
        self.text_view.setPlainText(text)

    def _sync_controls(self):
        self.text_view.setReadOnly(True)

    def set_read_only(self, read_only):
        """Die Strukturansicht bleibt immer schreibgeschützt."""

    def _display_error(self, error):
        pass

    def input_error(self):
        return ""

    def commit(self):
        pass


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    viewer = StructureViewer()
    viewer.set_value({"status": "bereit", "werte": [1, None]})
    viewer.show()
    app.exec()
