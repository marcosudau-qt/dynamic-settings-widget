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

"""TypedListEditor als kopierbare Einzeldatei mit stdlib und PySide6."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import math
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QVBoxLayout, QWidget

__all__ = ["TypedListEditor"]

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


# ── Tabellenentwurf ──
class _TableEditor(_ValueWidget):
    def __init__(self, parent, headers):
        super().__init__(parent)
        self._options.update(min_items=None, max_items=None)
        self._columns = len(headers)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, self._columns, self)
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setMinimumWidth(140)
        self.table.setFixedHeight(148)
        self.table.currentCellChanged.connect(self._sync_controls)
        layout.addWidget(self.table)
        self._bar = QHBoxLayout()
        layout.addLayout(self._bar)
        self.add_button = self._button("Hinzufügen", self._add)
        self.remove_button = self._button("Entfernen", self._remove)
        self.empty_button = self._button("Leeren", self._clear)
        self.null_button = self._button("Nicht setzen", self._clear_to_none)
        self._error_label = QLabel(self)
        self._error_label.setWordWrap(True)
        self._error_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._error_label)
        self.setFocusProxy(self.table)

    def _button(self, label, slot):
        button = QPushButton(label, self)
        button.clicked.connect(slot)
        self._bar.addWidget(button)
        return button

    def _add_row(self, row, cells):
        self.table.insertRow(row)
        for column, value in enumerate(cells):
            field = QLineEdit(self.table)
            field.setAccessibleName(self.table.horizontalHeaderItem(column).text())
            field.setPlaceholderText("Eingabe")
            field.setProperty("raw_value", value)
            field.setMaxLength(max(32767, 2 * len(value or "")))
            field.setText(value if value is not None else "")
            field.textEdited.connect(lambda _text, edit=field: self._cell_edited(edit))
            field.editingFinished.connect(self.commit)
            field.setReadOnly(self._read_only)
            self.table.setCellWidget(row, column, field)

    def _cell_edited(self, field):
        if self._read_only:
            return
        field.setProperty("raw_value", field.text())
        self._set_pending(True)
        self._check_error()

    def _cells(self, row):
        fields = [self.table.cellWidget(row, column) for column in range(self._columns)]
        return [field.property("raw_value") for field in fields]

    def _silence_row(self, row):
        for column in range(self._columns):
            self.table.cellWidget(row, column).blockSignals(True)

    def _clear_rows(self):
        for row in range(self.table.rowCount()):
            self._silence_row(row)
        self.table.setRowCount(0)

    def _render(self):
        self._set_pending(False)
        self._clear_rows()
        for row, cells in enumerate(self._rows(self._value)):
            self._add_row(row, cells)
        self._sync_controls()

    def _sync_controls(self, *_):
        row, count = self.table.currentRow(), self.table.rowCount()
        editable = not self._read_only
        for index in range(count):
            for column in range(self._columns):
                field = self.table.cellWidget(index, column)
                if field is not None:
                    field.setReadOnly(not editable)
        self.add_button.setEnabled(editable)
        self.remove_button.setEnabled(editable and row >= 0)
        self.empty_button.setEnabled(editable and (count > 0 or self._value is None))
        self.null_button.setVisible(self.is_optional())
        self.null_button.setEnabled(editable and (self._unknown or count > 0 or self._value is not None))

    def _add(self):
        if self._read_only:
            return
        row = self.table.rowCount()
        self._add_row(row, [None] * self._columns)
        self.table.setCurrentCell(row, 0)
        self.table.cellWidget(row, 0).setFocus()
        self._set_pending(True)
        self.commit()

    def _remove(self):
        row = self.table.currentRow()
        if self._read_only or row < 0:
            return
        self._silence_row(row)
        self.table.removeRow(row)
        self._set_pending(True)
        self.commit()
        self._sync_controls()

    def _clear(self):
        if not self._read_only:
            self._clear_rows()
            self._set_pending(True)
            self.commit()
            self._sync_controls()

    def _clear_to_none(self):
        if self._read_only or not self.is_optional():
            return
        self._set_pending(False)
        self._clear_rows()
        self._publish(None)

    def _draft(self):
        if not self._pending and self._value is None:
            return None
        count = self.table.rowCount()
        minimum, maximum = self._options["min_items"], self._options["max_items"]
        if minimum is not None and count < minimum or maximum is not None and count > maximum:
            raise ValueError("Anzahl der Einträge liegt außerhalb der erlaubten Grenzen")
        return self._parse_rows()

    def input_error(self):
        try:
            self._draft()
        except ValueError as exc:
            return str(exc)
        return ""

    def _display_error(self, error):
        if self._unknown:
            blank = "Unbekannt"
        elif self._value is None:
            blank = "Nicht gesetzt"
        else:
            blank = self._empty_label
        text = error or (blank if self.table.rowCount() == 0 else "")
        self._error_label.setText(text)
        self._error_label.setVisible(bool(text))

    def commit(self):
        if self._read_only or not self.isEnabled() or not self._pending:
            return
        try:
            value = self._draft()
        except ValueError:
            self._check_error()
            return
        self._set_pending(False)
        self._publish(value)
# ── Ende Tabellenentwurf ──

_INTEGER = re.compile(r"[+-]?[0-9]+")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class TypedListEditor(_TableEditor):
    """Geordnete Liste von Texten, Ganzzahlen oder endlichen JSON-Zahlen."""

    _empty_label = "Leere Liste"

    def __init__(self, parent=None, *, item_type="string"):
        if item_type not in ("string", "int", "float"):
            raise ValueError("item_type muss string, int oder float sein")
        self.item_type = item_type
        super().__init__(parent, ["Eintrag"])
        self._options.update(minimum=None, maximum=None, min_length=None, max_length=None, unique_items=False)
        self.up_button = self._button("Nach oben", lambda: self._move(-1))
        self.down_button = self._button("Nach unten", lambda: self._move(1))
        self._sync_controls()
        self._check_error()

    def _sync_controls(self, *_):
        super()._sync_controls()
        row = self.table.currentRow()
        self.up_button.setEnabled(not self._read_only and row > 0)
        self.down_button.setEnabled(not self._read_only and 0 <= row < self.table.rowCount() - 1)

    def _move(self, offset):
        row = self.table.currentRow()
        target = row + offset
        if self._read_only or row < 0 or not 0 <= target < self.table.rowCount():
            return
        cells = self._cells(row)
        self._silence_row(row)
        self.table.removeRow(row)
        self._add_row(target, cells)
        self.table.setCurrentCell(target, 0)
        self._set_pending(True)
        self.commit()

    @staticmethod
    def _equal(first, second):
        if first is None or second is None:
            return first is second
        return len(first) == len(second) and all(type(a) is type(b) and a == b for a, b in zip(first, second))

    def _check_type(self, value):
        if value is None:
            return
        types = {"string": (str,), "int": (int,), "float": (int, float)}[self.item_type]
        if type(value) is not list or any(type(item) not in types for item in value):
            raise ValueError(f"Liste mit Einträgen des Typs {self.item_type} erwartet")
        for item in value:
            if type(item) is float and not math.isfinite(item):
                raise ValueError("Endliche Zahlen erwartet")
            if type(item) is int:
                str(item)

    def _rows(self, value):
        return ((str(item),) for item in value or [])

    def _parse_item(self, text):
        if text is None:
            raise ValueError("Eingabe fehlt")
        if self.item_type == "string":
            length = len(text)
            low, high = self._options["min_length"], self._options["max_length"]
            if low is not None and length < low or high is not None and length > high:
                raise ValueError("Textlänge liegt außerhalb der erlaubten Grenzen")
            return text
        if _INTEGER.fullmatch(text):
            value = int(text)
        elif self.item_type == "float" and _DECIMAL.fullmatch(text):
            value = float(text)
            try:
                representable = math.isfinite(value) and Decimal(repr(value)) == Decimal(text)
            except InvalidOperation:
                representable = False
            if not representable:
                raise ValueError("Dezimalzahl liegt außerhalb der darstellbaren Präzision")
        else:
            raise ValueError("Ganzzahl erwartet" if self.item_type == "int" else "Dezimalzahl erwartet")
        low, high = self._options["minimum"], self._options["maximum"]
        if low is not None and value < low or high is not None and value > high:
            raise ValueError("Zahl liegt außerhalb der erlaubten Grenzen")
        return value

    def _parse_rows(self):
        result = []
        for row in range(self.table.rowCount()):
            try:
                item = self._parse_item(self._cells(row)[0])
            except ValueError as exc:
                raise ValueError(f"Eintrag {row + 1}: {exc}") from None
            if self._options["unique_items"] and any(type(item) is type(other) and item == other for other in result):
                raise ValueError(f"Eintrag {row + 1} ist mehrfach enthalten")
            result.append(item)
        return result


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    editor = TypedListEditor(item_type="int")
    editor.set_value([2**53 + 1, 2**63 - 1])
    editor.show()
    app.exec()
