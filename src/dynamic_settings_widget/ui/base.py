"""Basisklassen der gerenderten Elemente und der Baukontext."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QWidget

from ..core.model import Element
from ..session import Access, SettingsSession

if TYPE_CHECKING:
    from .view import SettingsView


class BuildContext:
    """Alles, was eine Bauvorschrift über Element, Sitzung und Ansicht wissen muss."""

    def __init__(self, view: "SettingsView", element: Element) -> None:
        self.view = view
        self.session: SettingsSession = view.session
        self.element = element

    def option(self, name: str, default: Any = None) -> Any:
        return self.element.options.get(name, default)


class ElementWidget(QWidget):
    """Gerendertes Element. Unterklassen überschreiben, was sie benötigen."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__()
        self.context = context
        self.element = context.element
        self.session = context.session

    def refresh(self) -> None:
        """Übernimmt den aktuellen Zustand aus der Sitzung."""

    def apply_access(self, access: Access) -> None:
        """Übernimmt Bedienbarkeit; die Sichtbarkeit steuert die Ansicht."""

    def focus_editor(self) -> None:
        self.setFocus()


class ContainerWidget(ElementWidget):
    """Gerenderter Container; die Ansicht fügt die Kinder einzeln hinzu."""

    def add_child(self, element: Element, widget: QWidget) -> None:
        raise NotImplementedError

    def remove_child(self, element_id: str, widget: QWidget) -> None:
        widget.setParent(None)

    def set_child_visible(self, element_id: str, widget: QWidget, visible: bool) -> None:
        widget.setVisible(visible)

    def reveal_child(self, element_id: str) -> None:
        """Macht ein Kind erreichbar (Register wechseln, aufklappen …)."""

    def update_badges(self) -> None:
        """Aktualisiert Änderungs- und Fehlermarken."""
