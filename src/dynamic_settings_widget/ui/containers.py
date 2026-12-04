"""Eingebaute Container."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGroupBox,
    QLabel,
    QLayout,
    QScrollArea,
    QStyle,
    QStyleOptionTab,
    QStylePainter,
    QTabBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Element
from ..session import Access
from ..widgets import theme
from ..widgets import AuthWidget, ProtectedGroupBox, StatusLabel
from .base import BuildContext, ContainerWidget, ElementWidget


def description_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = MutedLabel(text, parent)
    label.setWordWrap(True)
    label.setVisible(bool(text))
    return label


class MutedLabel(theme.ThemedMixin, QLabel):
    """Zurückhaltender Hinweistext, passend zur Palette."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._follow_theme()

    def _recolor(self) -> None:
        sheet = f"color: {theme.css(theme.base_palette(self), 'muted')};"
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)


class SideTabBar(QTabBar):
    """Seitliche Register mit waagerechtem Text."""

    MAX_WIDTH = 220

    def _plain(self, index: int) -> str:
        return self.tabText(index).replace("&&", "&")

    def tabSizeHint(self, index: int) -> QSize:
        metrics = self.fontMetrics()
        width = int(metrics.horizontalAdvance(self._plain(index)) * 1.1) + 34
        return QSize(min(max(width, 110), self.MAX_WIDTH), metrics.height() + 18)

    def minimumTabSizeHint(self, index: int) -> QSize:
        return self.tabSizeHint(index)

    def paintEvent(self, event) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionTab()
        for index in range(self.count()):
            if not self.isTabVisible(index):
                continue
            self.initStyleOption(option, index)
            painter.drawControl(QStyle.ControlElement.CE_TabBarTabShape, option)
            rect: QRect = self.tabRect(index).adjusted(12, 0, -8, 0)
            text = self.fontMetrics().elidedText(self._plain(index), Qt.TextElideMode.ElideRight, rect.width())
            selected = index == self.currentIndex()
            font = painter.font()
            font.setBold(selected)
            painter.setFont(font)
            if selected:
                accent = theme.color(self.palette(), "accent")
                tab = self.tabRect(index)
                painter.fillRect(QRect(tab.left() + 2, tab.top() + 6, 3, tab.height() - 12), accent)
            painter.drawItemText(
                rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                self.palette(),
                self.isTabEnabled(index),
                text,
                QPalette.ColorRole.WindowText,
            )


class TabsContainer(ContainerWidget):
    """Registerseiten; Position oben, unten, links oder rechts."""

    _POSITIONS = {
        "top": QTabWidget.TabPosition.North,
        "bottom": QTabWidget.TabPosition.South,
        "left": QTabWidget.TabPosition.West,
        "right": QTabWidget.TabPosition.East,
    }

    class _Tabs(QTabWidget):
        def use_side_bar(self) -> None:
            self.setTabBar(SideTabBar(self))

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        position = context.option("position", "top")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(description_label(self.element.description, self))
        self.tabs = self._Tabs(self)
        if position in ("left", "right"):
            self.tabs.use_side_bar()
        self.tabs.setTabPosition(self._POSITIONS[position])
        self.tabs.setUsesScrollButtons(True)
        layout.addWidget(self.tabs)
        self._order: list[Element] = []

    def add_child(self, element: Element, widget: QWidget) -> None:
        self._order.append(element)
        index = self.tabs.addTab(widget, element.title.replace("&", "&&"))
        self.tabs.setTabToolTip(index, element.description or element.title)

    def _index(self, element_id: str) -> int:
        return next((i for i, e in enumerate(self._order) if e.id == element_id), -1)

    def remove_child(self, element_id: str, widget: QWidget) -> None:
        index = self._index(element_id)
        if index >= 0:
            self._order.pop(index)
            self.tabs.removeTab(index)
        widget.setParent(None)

    def set_child_visible(self, element_id: str, widget: QWidget, visible: bool) -> None:
        index = self._index(element_id)
        if index >= 0:
            self.tabs.setTabVisible(index, visible)

    def reveal_child(self, element_id: str) -> None:
        index = self._index(element_id)
        if index >= 0:
            self.tabs.setCurrentIndex(index)

    def update_badges(self) -> None:
        for index, element in enumerate(self._order):
            text = element.title.replace("&", "&&") + self.context.view.badge(element)
            if self.tabs.tabText(index) != text:
                self.tabs.setTabText(index, text)


class BoxContainer(ContainerWidget):
    """Gemeinsame Grundlage: Inhalt untereinander."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        self.content = QWidget(self)
        self.content_layout: QLayout = self._make_layout()

    def _make_layout(self) -> QLayout:
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.context.option("spacing", 8))
        return layout

    def add_child(self, element: Element, widget: QWidget) -> None:
        self.content_layout.addWidget(widget)

    def remove_child(self, element_id: str, widget: QWidget) -> None:
        self.content_layout.removeWidget(widget)
        widget.setParent(None)


class VBoxContainer(BoxContainer):
    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if self.element.label:
            heading = QLabel(self.element.label, self)
            font = heading.font()
            font.setBold(True)
            heading.setFont(font)
            layout.addWidget(heading)
        layout.addWidget(description_label(self.element.description, self))
        layout.addWidget(self.content)


class HBoxContainer(BoxContainer):
    """Elemente nebeneinander; bei Platzmangel automatisch untereinander."""

    def _make_layout(self) -> QLayout:
        layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.context.option("spacing", 16))
        return layout

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(description_label(self.element.description, self))
        self.content = _ResponsiveHost(self.content, self.content_layout, self)
        layout.addWidget(self.content)

    def add_child(self, element: Element, widget: QWidget) -> None:
        self.content_layout.addWidget(widget, 1, Qt.AlignmentFlag.AlignTop)

    def is_stacked(self) -> bool:
        return self.content_layout.direction() == QBoxLayout.Direction.TopToBottom


class _ResponsiveHost(QWidget):
    def __init__(self, inner: QWidget, box: QBoxLayout, parent: QWidget) -> None:
        super().__init__(parent)
        self._box = box
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(inner)

    def _children(self) -> list[QWidget]:
        items = [self._box.itemAt(i).widget() for i in range(self._box.count())]
        return [w for w in items if w is not None and not w.isHidden()]

    def _needed(self) -> int:
        children = self._children()
        spacing = self._box.spacing() * max(0, len(children) - 1)
        return sum(max(w.minimumSizeHint().width(), min(w.sizeHint().width(), 260)) for w in children) + spacing

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(max((w.minimumSizeHint().width() for w in self._children()), default=0), hint.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        stacked = self.width() < self._needed()
        direction = QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        if self._box.direction() != direction:
            self._box.setDirection(direction)
            self.updateGeometry()


class PageContainer(BoxContainer):
    """Zusammenhängender, bei Bedarf scrollbarer Inhaltsbereich."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(14, 12, 14, 12)
        inner_layout.setSpacing(10)
        inner_layout.addWidget(description_label(self.element.description, inner))
        # Verschachtelte Tabs erhalten im ungescrollten Umschlag den verfügbaren Platz;
        # die Unterseiten haben ihre eigenen Scrollbereiche.
        scroll = context.option("scroll", True)
        fills_page = not scroll and any(node.type == "tabs" for node in self.element.walk())
        inner_layout.addWidget(self.content, int(fills_page))
        if not fills_page:
            inner_layout.addStretch(1)
        self.scroll_area: QScrollArea | None = None
        if scroll:
            self.scroll_area = QScrollArea(self)
            self.scroll_area.setWidgetResizable(True)
            self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
            self.scroll_area.setWidget(inner)
            # Hintergrund des umgebenden Registers durchscheinen lassen.
            inner.setAutoFillBackground(False)
            self.scroll_area.viewport().setAutoFillBackground(False)
            outer.addWidget(self.scroll_area)
        else:
            outer.addWidget(inner)
        self.content_layout.setSpacing(context.option("spacing", 12))


class GroupContainer(BoxContainer):
    """Beschriftete thematische Gruppe."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.box = self._make_box()
        outer.addWidget(self.box)

    def _make_box(self) -> QGroupBox:
        box = QGroupBox(self._title(), self)
        inner = QVBoxLayout(box)
        inner.setSpacing(8)
        inner.addWidget(description_label(self.element.description, box))
        inner.addWidget(self.content)
        return box

    def _title(self) -> str:
        return self.element.title.replace("&", "&&")


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


class ProtectedGroupContainer(GroupContainer):
    """Gruppe mit vorgeschalteter Authentifizierung; die Sperre vererbt sich auf alle Nachfahren.

    Darstellung über das autarke ``ProtectedGroupBox``-Widget. Die Inhalte sperrt die
    Sitzung je Element (mit Gründen, verschachtelten Sperren und ``locked_display``);
    die Box zeigt Titel mit 🔒/🔓, den Authentifizierungsbereich und einen Hinweis, was
    bis zur Freigabe gesperrt ist – auch wenn der Inhalt außerhalb des Sichtbereichs liegt.
    """

    box: ProtectedGroupBox

    def _make_box(self) -> ProtectedGroupBox:
        box = ProtectedGroupBox(self.element.title, self, locked_display="none")
        box.set_description(self.element.description)
        self.auth_panel = AuthPanel(self.context)
        box.set_header_widget(self.auth_panel)
        box.set_content_widget(self.content)
        return box

    def locked_summary(self) -> str:
        """Beschreibt die im Bereich enthaltenen Einstellungen und Aktionen (aus der Definition)."""
        settings = actions = 0
        for element in self.element.walk():
            if element is self.element:
                continue
            settings += element.is_setting
            actions += element.family == "action"
        parts = [_plural(settings, "Einstellung", "Einstellungen")] if settings else []
        if actions:
            parts.append(_plural(actions, "Aktion", "Aktionen"))
        return " und ".join(parts) or "Der Inhalt"

    def refresh(self) -> None:
        self.auth_panel.refresh()
        scope = self.element.auth.scope
        granted = self.session.permission_granted(scope.adapter, scope.scope)
        summary = self.locked_summary()
        display = self.element.auth.locked_display
        if display == "hidden":
            hint = f"{summary} {'wird' if summary.startswith('1 ') else 'werden'} nach der Freigabe angezeigt."
        elif display == "read_only":
            hint = f"{summary} – sichtbar, bis zur Freigabe schreibgeschützt."
        else:
            hint = f"{summary} – sichtbar, bis zur Freigabe gesperrt."
        self.box.set_locked_hint(hint)
        self.box.set_locked(not granted)

    def apply_access(self, access: Access) -> None:
        self.refresh()


class AuthPanel(ElementWidget):
    """Authentifizierungsbereich – im Protected-Container oder als eigenes Element ``auth``."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        spec = self.element.auth
        self.widget: AuthWidget | None = None
        self.status: StatusLabel | None = None
        if spec.mode == "credentials":
            self.widget = AuthWidget(spec.fields, self)
            self.widget.auth_requested.connect(self._request)
            self.widget.lock_requested.connect(self._lock)
            self.widget.credentials_edited.connect(self._edited)
            layout.addWidget(self.widget)
        else:
            self.status = StatusLabel(self)
            layout.addWidget(self.status)

    def _request(self, credentials: dict) -> None:
        self.session.authenticate(self.element.id, credentials)

    def _lock(self) -> None:
        self.session.lock(self.element.auth.scope, "Manuell gesperrt")

    def _edited(self) -> None:
        # Geänderte Zugangsdaten machen Freigabe und laufende Prüfung ungültig.
        self.session.lock(self.element.auth.scope, "Zugangsdaten geändert – erneute Freigabe erforderlich")

    def refresh(self) -> None:
        state = self.session.auth(self.element.auth.scope)
        if self.widget is not None:
            self.widget.set_allowed(self.session.auth_area_access(self.element).editable)
            self.widget.set_state(state.status.value, state.message)
        if self.status is not None:
            granted = state.status.value == "granted"
            text = "Freigegeben durch bestehende Berechtigung" if granted else "Gesperrt – Berechtigung wird extern verwaltet"
            self.status.show_message(f"{text}{f' ({state.message})' if state.message else ''}", "success" if granted else "locked")

    def apply_access(self, access: Access) -> None:
        self.refresh()


class CollapsibleContainer(BoxContainer):
    """Ein- und ausklappbare Gruppe."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        self.toggle = QToolButton(self)
        self.toggle.setCheckable(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setAutoRaise(True)
        self.toggle.setText(self.element.title.replace("&", "&&"))
        font = self.toggle.font()
        font.setBold(True)
        self.toggle.setFont(font)
        self.toggle.toggled.connect(self._on_toggled)
        outer.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.body = QFrame(self)
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(18, 2, 0, 6)
        body_layout.addWidget(description_label(self.element.description, self.body))
        body_layout.addWidget(self.content)
        outer.addWidget(self.body)
        expanded = context.option("expanded", False)
        self.toggle.setChecked(expanded)
        self._on_toggled(expanded)

    def _on_toggled(self, expanded: bool) -> None:
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)

    def is_expanded(self) -> bool:
        return self.toggle.isChecked()

    def reveal_child(self, element_id: str) -> None:
        self.toggle.setChecked(True)

    def update_badges(self) -> None:
        self.toggle.setText(self.element.title.replace("&", "&&") + self.context.view.badge(self.element))
