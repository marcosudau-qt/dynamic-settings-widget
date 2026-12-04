"""Beispielhafte eigene Typen: Widget, Container, Inhaltselement und Seite.

Alle werden nur registriert; der Renderer bleibt unverändert.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget

from .. import BoxContainer, BuildContext, ElementWidget, TypeRegistry, ValueEditor, opt
from ..core.model import Element
from ..session import Access
from ..widgets import theme


class RatingEditor(ValueEditor):
    """Eigenes Widget: Ganzzahl als Sterne (auch per Pfeiltasten über die Schaltflächen bedienbar)."""

    def __init__(self, parent: QWidget | None = None, *, stars: int = 5) -> None:
        super().__init__(parent)
        self._value: int | None = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.buttons: list[QToolButton] = []
        for number in range(1, stars + 1):
            button = QToolButton(self)
            button.setAutoRaise(True)
            button.setAccessibleName(f"{number} von {stars} Sternen")
            button.clicked.connect(lambda _=False, n=number: self._choose(n))
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch(1)
        self._paint()

    def _choose(self, number: int) -> None:
        # Erneuter Klick auf den einzigen Stern setzt auf 0 zurück.
        self._value = 0 if self._value == number == 1 else number
        self._paint()
        self._user_changed()

    def _paint(self) -> None:
        for number, button in enumerate(self.buttons, start=1):
            button.setText("★" if number <= (self._value or 0) else "☆")

    def value(self) -> int | None:
        return self._value

    def _apply_value(self, value: Any) -> None:
        if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
            raise ValueError("Ganzzahl erwartet")
        self._value = value
        self._paint()


class GridContainer(BoxContainer):
    """Eigener Container: ordnet Kinder in Spalten an."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        if self.element.label:
            outer.addWidget(QLabel(self.element.label, self))
        outer.addWidget(self.content)

    def _make_layout(self) -> QGridLayout:
        layout = QGridLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        return layout

    def add_child(self, element: Element, widget: QWidget) -> None:
        columns = self.context.option("columns", 2)
        index = self.content_layout.count()
        self.content_layout.addWidget(widget, index // columns, index % columns, Qt.AlignmentFlag.AlignTop)
        self.content_layout.setColumnStretch(index % columns, 1)


class LevelMeter(ElementWidget):
    """Eigenes Inhaltselement: simulierter Pegel zu einem Einstellungswert (kein Mikrofonzugriff)."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(self.element.title, self))
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setFormat("%p % (simuliert)")
        layout.addWidget(self.bar, 1)
        self.session.state_changed.connect(self._on_state)
        self.refresh()

    def _on_state(self, element_id: str) -> None:
        if element_id == self.context.option("setting"):
            self.refresh()

    def refresh(self) -> None:
        value = self.session.value(self.context.option("setting"))
        if isinstance(value, (int, float)):
            self.bar.setValue(max(0, min(100, int(50 + value * 2))))


class SwatchPage(ElementWidget):
    """Eigene Seite: vollständig selbst gezeichneter Inhalt mit eigener Schaltfläche."""

    class _Canvas(QWidget):
        def sizeHint(self) -> QSize:
            return QSize(260, 90)

        def paintEvent(self, event) -> None:
            painter = QPainter(self)
            names = ("accent", "success", "modified", "pending", "error", "muted")
            width = self.width() / len(names)
            for index, name in enumerate(names):
                painter.fillRect(int(index * width), 0, int(width) + 1, self.height(), theme.color(self.palette(), name))

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(context.option("caption", "Individuell gezeichnete Seite"), self))
        self.canvas = self._Canvas(self)
        layout.addWidget(self.canvas, 1)
        self.button = QPushButton("Zähler erhöhen", self)
        self.count = 0
        self.button.clicked.connect(self._increase)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)

    def _increase(self) -> None:
        self.count += 1
        self.button.setText(f"Zähler: {self.count}")
        self.session.log("custom", self.element.path, f"Eigene Seite: Zähler {self.count}")

    def apply_access(self, access: Access) -> None:
        self.button.setEnabled(access.editable)


def register_testlab_types(registry: TypeRegistry) -> TypeRegistry:
    registry.register_widget(
        "rating", lambda c: RatingEditor(stars=c.option("stars", 5)), datatypes={"int"}, options={"stars": opt(int)}
    )
    registry.register_container("grid", GridContainer, options={"columns": opt(int)})
    registry.register_element("level_meter", LevelMeter, options={"setting": opt(str)})
    registry.register_element("swatch_page", SwatchPage, options={"caption": opt(str)})
    return registry
