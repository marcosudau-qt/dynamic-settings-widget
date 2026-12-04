"""Eigenes Widget und eigener Container – nur registriert, ohne Änderung am Renderer."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDial, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from dynamic_settings_widget import (
    BoxContainer,
    BuildContext,
    Constraints,
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    ValueEditor,
    default_registry,
    load_definitions,
    opt,
)


class DialEditor(ValueEditor):
    """Ganzzahl als Drehregler."""

    def __init__(self, parent=None, *, notches: bool = True) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._null = False
        self._current = 0
        self._dial = QDial(self)
        self._dial.setNotchesVisible(notches)
        self._dial.valueChanged.connect(self._on_dial)
        self._label = QLabel("0", self)
        layout.addWidget(self._dial)
        layout.addWidget(self._label, 1)
        self.setFocusProxy(self._dial)

    def _on_dial(self, value: int) -> None:
        if not self._silent:
            self._null = False
            self._current = value
            self._label.setText(str(value))
            self._user_changed()

    def value(self) -> int | None:
        return None if self._null else self._current

    def _apply_value(self, value: Any) -> None:
        if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
            raise ValueError("Ganzzahl erwartet")
        self._null = value is None
        if value is not None:
            self._current = value
            self._dial.setValue(min(max(value, self._dial.minimum()), self._dial.maximum()))
        self._label.setText("–" if value is None else str(value))

    def _apply_constraints(self, constraints) -> None:
        low = 0 if constraints.min is None else constraints.min
        high = 100 if constraints.max is None else constraints.max
        self._dial.setRange(max(-(2**31), min(2**31 - 1, low)), max(-(2**31), min(2**31 - 1, high)))


class TextLineEditor(QLineEdit):
    """Unabhängiges Qt-Widget mit dem strukturellen DSW-Editorvertrag."""

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self._value = None
        self._constraints = Constraints()
        self.textEdited.connect(self._on_text_edited)

    def value(self):
        return self._value

    def set_value(self, value):
        if value is not None and not isinstance(value, str):
            raise ValueError("Text erwartet")
        previous, self._value = self._value, value
        self.setText(value or "")
        if value != previous:
            self.value_changed.emit(value)

    def _on_text_edited(self, text):
        value = None if self._constraints.optional and not text else text
        if not self.is_read_only() and value != self._value:
            self._value = value
            self.value_changed.emit(value)
            self.value_edited.emit(value)

    def set_constraints(self, constraints):
        self._constraints = constraints

    def constraints(self):
        return self._constraints

    def set_choices(self, choices):
        """Freitext verwendet keine Auswahloptionen."""

    def set_read_only(self, read_only):
        self.setReadOnly(read_only)

    def is_read_only(self):
        return self.isReadOnly()

    def input_error(self):
        return ""

    def commit(self):
        """Texteingaben werden unmittelbar lokal erfasst."""


class CardContainer(BoxContainer):
    """Gerahmte Karte mit Überschrift."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        frame = QFrame(self)
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        inner = QVBoxLayout(frame)
        title = QLabel(self.element.title, frame)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inner.addWidget(title)
        inner.addWidget(self.content)
        QVBoxLayout(self).addWidget(frame)


DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Eigene Typen",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "page",
        "children": [
            {
                "id": "card",
                "type": "card",
                "label": "Karte",
                "children": [
                    {
                        "id": "speed",
                        "type": "setting",
                        "label": "Tempo",
                        "datatype": "int",
                        "widget": "dial",
                        "bind": "speed",
                        "min": 0,
                        "max": 10,
                        "options": {"notches": True},
                    }
                ],
            }
        ],
    },
}


def register_editors(registry):
    registry.register_widget(
        "dial", lambda c: DialEditor(notches=c.option("notches", True)), datatypes={"int"}, options={"notches": opt(bool)}
    )
    registry.register_widget("text_line", lambda _: TextLineEditor(), datatypes={"string"}, options={})


def build() -> SettingsDialog:
    registry = default_registry()
    register_editors(registry)
    registry.register_container("card", CardContainer, options={})
    loaded = load_definitions(DEFINITION, registry=registry)
    adapter = MemoryAdapter("app", {"speed": MemoryParameter(KeyMeta("int", writable=True), 4)})
    session = SettingsSession(loaded.tree, [adapter])
    session.start()
    dialog = SettingsDialog(session, registry)
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    build().exec()
