"""Renderer: erzeugt aus einer Sitzung die vollständige Oberfläche."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from ..core.model import Element
from ..core.presentation import MODES, resolve_presentation
from ..core.registry import TypeRegistry
from ..core.state import Status
from ..session import SettingsSession
from .base import BuildContext, ContainerWidget, ElementWidget
from .editing import EditCoordinator
from .row import SettingRow

_PROBLEMS = (Status.INVALID, Status.REJECTED, Status.CONFLICT, Status.UNKNOWN)


class SettingsView(QWidget):
    """Rendert den Elementbaum. Der Renderer kennt keine konkreten Typen, nur das Register."""

    element_built = Signal(str)
    pending_input_changed = Signal()

    def __init__(self, session: SettingsSession, registry: TypeRegistry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.registry = registry
        self.widgets: dict[str, QWidget] = {}
        self._containers: dict[str, ContainerWidget] = {}
        self.edit_coordinator = EditCoordinator()
        self._presentation_mode = None
        missing = [
            t.name
            for t in (registry.elements[e.type] for e in session.tree.walk())
            if t.builder is None
        ]
        if missing:
            raise ValueError(f"Keine Bauvorschrift für: {', '.join(sorted(set(missing)))}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.root_widget = self._build(session.tree.root)
        layout.addWidget(self.root_widget)
        for element in session.tree.walk():
            self._apply_access(element)
        self._badge_timer = QTimer(self)
        self._badge_timer.setSingleShot(True)
        self._badge_timer.timeout.connect(self._update_badges)

        session.state_changed.connect(self._on_state)
        session.draft_discarded.connect(self._on_draft_discarded)
        session.access_changed.connect(self._on_access)
        session.choices_changed.connect(self._on_choices)
        session.constraints_changed.connect(self._on_constraints)
        session.structure_changed.connect(self._on_structure)
        session.auth_changed.connect(self._on_auth)
        session.adapter_status_changed.connect(self._on_adapter_status)
        session.action_changed.connect(self._on_action)
        QApplication.instance().focusChanged.connect(self._on_focus_changed)
        self._update_badges()

    def _on_focus_changed(self, old: QWidget | None, new: QWidget | None) -> None:
        rows = set()
        for widget in (old, new):
            while widget is not None and not isinstance(widget, SettingRow):
                widget = widget.parentWidget()
            if isinstance(widget, SettingRow) and widget.context.view is self:
                rows.add(widget)
        for row in rows:
            row.update_description()

    # -- Aufbau ----------------------------------------------------------------------------
    def _build(self, element: Element) -> QWidget:
        element_type = self.registry.elements[element.type]
        widget = element_type.builder(BuildContext(self, element))
        self.widgets[element.id] = widget
        if isinstance(widget, SettingRow):
            pending = getattr(widget.editor, "input_pending_changed", None)
            if pending is not None:
                pending.connect(lambda _: self.pending_input_changed.emit())
        widget.setObjectName(element.id)
        if element.is_container:
            if not isinstance(widget, ContainerWidget):
                raise TypeError(f"Bauvorschrift für Container {element.type!r} muss ein ContainerWidget liefern")
            self._containers[element.id] = widget
            for child in element.children:
                widget.add_child(child, self._build(child))
        self.element_built.emit(element.id)
        return widget

    def _forget(self, element_id: str) -> None:
        widget = self.widgets.pop(element_id, None)
        self._containers.pop(element_id, None)
        if isinstance(widget, SettingRow):
            widget.abort_edit()
        if widget is not None:
            widget.deleteLater()

    def presentation_for(self, element: Element):
        presentation = resolve_presentation(self.session.tree, element)
        if self._presentation_mode is not None:
            return replace(presentation, editor_mode=self._presentation_mode, show_edit_button=True)
        return presentation

    def set_presentation_mode(self, mode: str | None) -> None:
        """Vergleicht alle Zeilen der Ansicht in einem Modus. None nutzt die Definition."""
        if mode is not None and mode not in MODES:
            raise ValueError(f"Unbekannter Darstellungsmodus {mode!r}")
        self._presentation_mode = mode
        for row in self.widgets.values():
            if isinstance(row, SettingRow):
                row.set_presentation(self.presentation_for(row.element))

    def _on_structure(self, container_id: str) -> None:
        """Erneuert die aus Metadaten erzeugten Kinder einer Auffanggruppe."""
        container = self._containers.get(container_id)
        if container is None:
            return
        element = self.session.tree.by_id[container_id]
        auto = {c.id: c for c in element.children if c.origin == "metadata"}
        for element_id in [i for i in self.widgets if i.startswith("auto.")]:
            widget = self.widgets[element_id]
            if getattr(widget, "element", None) is not None and widget.element.parent is element:
                container.remove_child(element_id, widget)
                self._forget(element_id)
        for child in auto.values():
            container.add_child(child, self._build(child))
            self._apply_access(child)
        self._update_badges()

    # -- Signale der Sitzung -----------------------------------------------------------------
    def _on_state(self, element_id: str) -> None:
        widget = self.widgets.get(element_id)
        if isinstance(widget, ElementWidget):
            widget.refresh()
        self._badge_timer.start(0)

    def _apply_access(self, element: Element) -> None:
        widget = self.widgets.get(element.id)
        if widget is None:
            return
        access = self.session.access(element)
        if isinstance(widget, ElementWidget):
            widget.apply_access(access)
        elif not element.is_container:
            widget.setEnabled(access.editable)
        if element.parent is not None:
            parent = self._containers.get(element.parent.id)
            if parent is not None:
                parent.set_child_visible(element.id, widget, access.visible)
        else:
            widget.setVisible(access.visible)

    def _on_access(self, element_id: str) -> None:
        element = self.session.tree.by_id.get(element_id)
        if element is not None:
            self._apply_access(element)
            for target in self.session.tree.walk():
                if target.source and target.source.get("action_result") == element_id:
                    self.widgets[target.id].refresh()
        self._badge_timer.start(0)

    def _on_choices(self, element_id: str) -> None:
        widget = self.widgets.get(element_id)
        if isinstance(widget, SettingRow):
            widget.update_choices()
            widget.refresh()

    def _on_constraints(self, element_id: str) -> None:
        widget = self.widgets.get(element_id)
        if isinstance(widget, SettingRow):
            widget.update_constraints()
            widget.refresh()

    def _on_auth(self, adapter: str, scope: str) -> None:
        # Auch verschachtelte Authentifizierungsbereiche hängen von äußeren Sperren ab.
        for element in self.session.tree.walk():
            widget = self.widgets.get(element.id)
            if element.auth is not None and isinstance(widget, ElementWidget):
                widget.refresh()

    def _on_adapter_status(self, adapter: str) -> None:
        for element in self.session.tree.walk():
            if element.source and element.source.get("adapter_status") == adapter:
                widget = self.widgets.get(element.id)
                if isinstance(widget, ElementWidget):
                    widget.refresh()

    def _on_action(self, element_id: str) -> None:
        widget = self.widgets.get(element_id)
        if widget is not None and hasattr(widget, "action_changed"):
            widget.action_changed()
        for element in self.session.tree.walk():
            if element.source and element.source.get("action_result") == element_id:
                target = self.widgets.get(element.id)
                if isinstance(target, ElementWidget):
                    target.refresh()

    # -- Marken und Navigation -------------------------------------------------------------------
    def badge(self, element: Element) -> str:
        """Textmarke für Register: ⚠ bei Problemen, ● bei Änderungen."""
        changed = False
        for child in element.walk():
            if not child.is_setting or not self.session.access(child).visible:
                continue
            state = self.session.state(child)
            if state.status in _PROBLEMS:
                return "  ⚠"
            changed = changed or state.has_draft
        return "  ●" if changed else ""

    def _update_badges(self) -> None:
        for container in self._containers.values():
            container.update_badges()

    def navigate_to(self, reference: str) -> bool:
        """Zeigt ein Element (ID oder Layoutpfad), öffnet dazu Register und Gruppen."""
        element = self.session.tree.find(reference)
        if element is None or element.id not in self.widgets or not self.session.access(element).visible:
            return False
        chain = [element, *element.ancestors()]
        for child, parent in zip(chain, chain[1:]):
            container = self._containers.get(parent.id)
            if container is not None:
                container.reveal_child(child.id)
        widget = self.widgets[element.id]
        node = widget.parentWidget()
        while node is not None and node is not self:
            if isinstance(node, QScrollArea):
                node.ensureWidgetVisible(widget, 20, 40)
            node = node.parentWidget()
        if isinstance(widget, ElementWidget) and not element.is_container:
            widget.focus_editor()
        return True

    def _on_draft_discarded(self, element_id: str) -> None:
        row = self.widgets.get(element_id)
        if isinstance(row, SettingRow) and row.has_pending_input():
            row.reset_input()

    def has_pending_input(self) -> bool:
        return any(isinstance(row, SettingRow) and row.element.apply != "explicit" and row.has_pending_input()
                   for row in self.widgets.values())

    def commit_editors(self) -> list[str]:
        """Schließt angefangene Texteingaben ab (vor Übernehmen)."""
        invalid = []
        for widget in self.widgets.values():
            if isinstance(widget, SettingRow):
                widget.commit()
                if widget.blocks_submit():
                    invalid.append(widget.element.id)
        return invalid

    def confirm(self, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "Bestätigung", text, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes
