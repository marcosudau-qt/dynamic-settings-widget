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

"""StringMapEditor als kopierbare Einzeldatei mit stdlib und PySide6."""

from copy import deepcopy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QVBoxLayout, QWidget

__all__ = ["StringMapEditor"]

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

class StringMapEditor(_TableEditor):
    """Textschlüssel und Textwerte. Unvollständige und doppelte Zeilen bleiben korrigierbar."""

    _empty_label = "Leere Zuordnung"

    def __init__(self, parent=None):
        super().__init__(parent, ["Schlüssel", "Wert"])
        self._sync_controls()
        self._check_error()

    @staticmethod
    def _check_type(value):
        if value is not None and (type(value) is not dict or any(
            type(key) is not str or type(item) is not str for key, item in value.items()
        )):
            raise ValueError("Objekt mit Textschlüsseln und Textwerten erwartet")

    @staticmethod
    def _rows(value):
        return (value or {}).items()

    def _parse_rows(self):
        result = {}
        for row in range(self.table.rowCount()):
            key, value = self._cells(row)
            if key is None or value is None:
                raise ValueError(f"Zeile {row + 1}: Schlüssel und Wert eingeben")
            if key in result:
                raise ValueError(f"Zeile {row + 1}: Schlüssel ist bereits vorhanden")
            result[key] = value
        return result


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    editor = StringMapEditor()
    editor.set_value({"kurz": "kurzbeschreibung"})
    editor.show()
    app.exec()
