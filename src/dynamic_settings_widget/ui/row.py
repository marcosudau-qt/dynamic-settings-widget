"""Gemeinsame Einstellungszeile: Beschriftung, Editor, Zustand, Hinweise, Details."""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFormLayout,
    QFrame,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.common import SECRET_SET, UNSET, SecretValue
from ..core.datatypes import STRUCTURED_TYPES, format_number, is_json_value, same
from ..core.model import Element
from ..core.presentation import Presentation
from ..core.state import Status, ValueState
from ..session import Access, SettingsSession
from ..widgets import theme
from ..standalone.hotkey_editor import HotkeyEditor
from ..standalone.server_connection_editor import ServerConnectionEditor
from ..widgets import SoundSelectionWidget, StatusLabel, StructureViewer
from .base import BuildContext, ElementWidget
from .containers import MutedLabel

#: Status → (Symbol, Kurztext, Farbrolle)
STATUS_STYLE: dict[Status, tuple[str, str, str]] = {
    Status.LOADING: ("…", "Wird geladen", "muted"),
    Status.CLEAN: ("", "", "border"),
    Status.MODIFIED: ("●", "Geändert", "modified"),
    Status.SUBMITTING: ("⟳", "Übermittlung", "busy"),
    Status.PENDING: ("◷", "Ausstehend", "pending"),
    Status.INVALID: ("✖", "Ungültig", "error"),
    Status.REJECTED: ("✖", "Abgelehnt", "error"),
    Status.CONFLICT: ("⚠", "Konflikt", "warning"),
    Status.UNKNOWN: ("?", "Unklar", "warning"),
    Status.UNAVAILABLE: ("⊘", "Nicht verfügbar", "locked"),
}


def format_value(session: SettingsSession, element: Element, value: Any) -> str:
    """Menschenlesbare, bei Geheimwerten verdeckte Darstellung."""
    if value is UNSET:
        return "–"
    if (element.datatype == "secret" or isinstance(value, SecretValue) or value is SECRET_SET or
            element.bind is not None and session.state(element).datatype == "secret"):
        return "gesetzt" if value is SECRET_SET else "•••" if value else "nicht gesetzt"
    if value is None:
        return "nicht gesetzt"
    if isinstance(value, bool):
        return "Ein" if value else "Aus"
    constraints = session.constraints(element)
    choices = {repr(o.value): o for o in constraints.choices or ()}

    def choice_label(item: Any, fallback: str) -> str:
        option = choices.get(repr(item))
        if option is not None:
            return option.label if option.available else f"⚠ {option.label}"
        if constraints.choices is not None and element.datatype in ("choice", "multi_choice"):
            return f"⚠ {fallback}"
        return fallback

    if element.datatype in STRUCTURED_TYPES:
        if not is_json_value(value):
            return "Ungültiger strukturierter Wert"
        return json.dumps(session.redactor.redact(value, strict=True), ensure_ascii=False, allow_nan=False)
    if isinstance(value, list):
        return ", ".join(choice_label(v, str(v)) for v in value) or "keine"
    if isinstance(value, dict):
        return " ".join(str(v) for v in value.values())
    if isinstance(value, (int, float)):
        return choice_label(value, f"{format_number(value)} {constraints.unit}".strip())
    return choice_label(value, str(value))


class _ValueButton(QToolButton):
    """Wertanzeige mit bedarfsgerechter Breite und vollständig lesbarem Tooltip."""

    def set_value_text(self, text: str, title: str) -> None:
        self.full_text = text
        self.setToolTip(text)
        self.setAccessibleName(f"{title}: {text}")
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(
            getattr(self, "full_text", ""), Qt.TextElideMode.ElideRight, max(0, self.width() - 12)
        ).replace("&", "&&"))

    def paintEvent(self, event) -> None:
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        text = option.text.replace("&&", "&")
        option.text = ""
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        painter.drawItemText(
            self.rect().adjusted(6, 0, -6, 0), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            option.palette, True, text, QPalette.ColorRole.ButtonText,
        )


def _create_editor(context: BuildContext) -> QWidget:
    name = context.element.widget
    factory = context.view.registry.widgets[name].factory
    try:
        editor = factory(context) if factory is not None else None
    except Exception:
        raise TypeError(f"Editor-Factory {name!r} für {context.element.id!r} fehlgeschlagen") from None
    methods = (
        "value", "set_value", "set_constraints", "constraints", "set_choices", "set_read_only",
        "is_read_only", "input_error", "commit",
    )
    signals = ("value_changed", "value_edited", "input_error_changed")
    missing = [key for key in methods if not callable(getattr(editor, key, None))]
    missing.extend(key for key in signals if not callable(getattr(getattr(editor, key, None), "connect", None)))
    if not isinstance(editor, QWidget) or missing:
        detail = ", ".join(missing)
        raise TypeError(f"Editor-Factory {name!r} für {context.element.id!r}: QWidget-Vertrag verletzt ({detail})")
    return editor


def details_text(details) -> str:
    """Kompakte Rückmeldung für Zeilen- und Aktionsergebnisse."""
    lines = []
    if details.apply_info:
        lines.append(" · ".join(part for part in (
            details.apply_info.status, details.apply_info.when, details.apply_info.message) if part))
    lines.extend(f"{key}: {message}" for key, message in details.field_errors.items())
    if details.affected_keys:
        lines.append("Betroffen: " + ", ".join(details.affected_keys))
    return "\n".join(lines)


def _source_text(source) -> str:
    return " · ".join(part for part in (source.kind, source.label, source.reference) if part) if source else ""


class DetailPopup(QFrame):
    """Detailbereich mit allen bekannten Werten und Rücksetzaktionen."""

    def __init__(self, row: "SettingRow") -> None:
        super().__init__(row, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        session, element = row.session, row.element
        state = session.state(element)
        access = session.access(element)
        concealed = row.concealed(access)
        layout = QVBoxLayout(self)
        title = QLabel(element.title, self)
        title.setTextFormat(Qt.TextFormat.PlainText)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(3)
        symbol, text, _ = STATUS_STYLE[state.status]
        rows = [
            ("Status", f"{symbol} {text}".strip() or (
                "Unverändert" if state.apply_info is not None else "Unverändert und wirksam")),
            ("Beschreibung", element.description),
            ("Entwurf", format_value(session, element, state.draft) if state.has_draft else ""),
            ("In Übermittlung", format_value(session, element, state.submitted) if state.in_flight else ""),
            ("Angefordert", format_value(session, element, state.requested) if state.requested is not UNSET else ""),
            ("Wirksam", format_value(session, element, state.effective)),
            ("Herkunft des Wunschs", _source_text(state.requested_source)),
            ("Herkunft des wirksamen Werts", _source_text(state.effective_source)),
            ("Anwendung", details_text(state)),
            ("Serverstandard", format_value(session, element, state.server_default) if state.server_default is not UNSET else ""),
            ("Definitionsstandard", format_value(session, element, element.default) if element.default is not UNSET else ""),
            ("Wirksamkeit", state.effective_from or row.effect_text()),
            ("Hinweis", state.problem_message or state.local_error or state.message),
            ("Zugriff", "\n".join(access.reasons)),
            ("Bereich", row.bounds_text()),
            ("Aktualisiert", state.updated_at.strftime("%H:%M:%S") if state.updated_at else ""),
            ("Revision", str(state.revision) if state.revision is not None else ""),
            ("Pfad", element.path),
            ("ID", element.id),
            ("Bindung", str(element.bind)),
        ]
        self.texts: dict[str, str] = {}
        for label, value in rows:
            if concealed and label not in ("Zugriff", "Pfad", "ID", "Bindung"):
                continue
            if not value:
                continue
            self.texts[label] = value
            field = QLabel(value, self)
            field.setTextFormat(Qt.TextFormat.PlainText)
            field.setWordWrap(True)
            field.setMinimumWidth(220)
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(MutedLabel(label, self), field)
        layout.addLayout(form)
        bar = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        editable = access.editable
        for text, usable, action in (
            ("Entwurf verwerfen", state.has_draft and editable, lambda: session.discard(element.id)),
            (
                "Serverstandard",
                editable and state.server_default is not UNSET,
                lambda: session.edit(element.id, state.server_default),
            ),
            ("Definitionsstandard", editable and element.default is not UNSET, lambda: session.edit(element.id, element.default)),
            ("Nicht setzen", editable and session.constraints(element).optional, lambda: session.edit(element.id, None)),
        ):
            if usable:
                button = QPushButton(text, self)
                button.clicked.connect(lambda _=False, a=action: (a(), self.close()))
                bar.addWidget(button)
                self.buttons[text] = button
        bar.addStretch(1)
        layout.addLayout(bar)


class SettingRow(theme.ThemedMixin, ElementWidget):
    """Einheitliche Zeile für alle Editortypen; im schmalen Fenster zweizeilig."""

    LABEL_WIDTH = 190
    CHIP_WIDTH = 118

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        self.editor = _create_editor(context)
        self.presentation = context.view.presentation_for(self.element)
        self._open = False
        self._switching = False
        self._checkpoint = None
        self._edit_generation = None
        self._action_generation = 0
        self._stacked = None
        self._editor_problem = ""
        self._popup: DetailPopup | None = None

        self._bar = QFrame(self)
        self._bar.setFixedWidth(3)
        self._label = QLabel(self.element.title, self)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        self._label.setWordWrap(True)
        self._label.setBuddy(self.editor)
        self._label.setToolTip(self.element.help)
        self._chip = QLabel(self)
        self._chip.setTextFormat(Qt.TextFormat.PlainText)
        self._info = QToolButton(self)
        self._info.setText("ⓘ")
        self._info.setAutoRaise(True)
        self._info.setToolTip("Details anzeigen")
        self._info.setAccessibleName(f"Details zu {self.element.title}")
        self._info.clicked.connect(self.show_details)
        self._value = _ValueButton(self)
        self._value.setAutoRaise(True)
        self._value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._value.clicked.connect(self.open_editor)
        self._toggle = QToolButton(self)
        self._toggle.setAutoRaise(True)
        self._toggle.clicked.connect(self._toggle_edit)
        self._shortcuts = []
        for host, keys, handler in (
            (self._value, ("F2", "Return", "Enter"), self.open_editor),
            (self._toggle, ("F2", "Return", "Enter"), self._toggle_edit),
            (self, ("Esc",), self.cancel_edit),
        ):
            for key in keys:
                shortcut = QShortcut(QKeySequence(key), host)
                shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.activated.connect(handler)
                self._shortcuts.append(shortcut)
        self._description = MutedLabel(self.element.description, self)
        self._description.setWordWrap(True)
        self._description.setVisible(bool(self.element.description))
        self._message = StatusLabel(self)
        self._message.hide()
        self.editor.setParent(self)
        self.editor.setAccessibleName(self.element.title)
        self.editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        for widget in (self._label, self._message, self._description):
            widget.setMinimumWidth(1)

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 2, 0, 2)
        self._grid.setHorizontalSpacing(8)
        self._grid.setVerticalSpacing(2)
        self._arrange(False)

        self.editor.value_edited.connect(self._on_edited)
        if hasattr(self.editor, "input_error_changed"):
            self.editor.input_error_changed.connect(self._on_input_error)
        if isinstance(self.editor, ServerConnectionEditor):
            self.editor.test_requested.connect(self._on_test)
            self.editor.apply_requested.connect(self._on_apply)
        self._role = "border"
        self.update_constraints()
        self.update_choices()
        self.refresh()
        self._follow_theme()

    # -- Anordnung -------------------------------------------------------------------------
    def _arrange(self, stacked: bool, *, force: bool = False) -> None:
        if stacked == self._stacked and not force:
            return
        self._stacked = stacked
        grid = self._grid
        for widget in (self._bar, self._label, self.editor, self._chip, self._info,
                       self._description, self._message, self._value, self._toggle):
            grid.removeWidget(widget)
        for column in range(6):
            grid.setColumnStretch(column, 0)
        top = Qt.AlignmentFlag.AlignTop
        grid.addWidget(self._bar, 0, 0, 5, 1)
        mode = self.presentation.editor_mode
        if mode != "always_visible":
            self._label.setMinimumWidth(1)
            self._label.setMaximumWidth(16777215)
            self._label.setContentsMargins(0, 3, 0, 0)
            if not stacked:
                self._label.setFixedWidth(self.LABEL_WIDTH)
            self._chip.setMinimumWidth(0)
            self._chip.setMaximumWidth(16777215)
            grid.addWidget(self._label, 0, 1, 1, 2 if stacked else 1)
            column = 1 if stacked else 2
            line = int(stacked)
            grid.addWidget(self._value, line, column)
            if mode == "inline":
                grid.addWidget(self.editor, line, column)
            else:
                grid.addWidget(self.editor, line + 1, 1, 1, 5)
            grid.addWidget(self._chip, line, 3, top)
            grid.addWidget(self._toggle, line, 4, top)
            grid.addWidget(self._info, line, 5, top)
            grid.addWidget(self._description, line + 2, 1, 1, 5)
            grid.addWidget(self._message, line + 3, 1, 1, 5)
            grid.setColumnStretch(column, 1)
            return
        if stacked:
            self._label.setMinimumWidth(1)
            self._label.setMaximumWidth(16777215)
            self._label.setContentsMargins(0, 0, 0, 0)
            self._size_chip()
            grid.addWidget(self._label, 0, 1)
            grid.addWidget(self._chip, 0, 2)
            grid.addWidget(self._info, 0, 3)
            grid.addWidget(self.editor, 1, 1, 1, 3)
            grid.addWidget(self._description, 2, 1, 1, 3)
            grid.addWidget(self._message, 3, 1, 1, 3)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(2, 0)
        else:
            self._label.setFixedWidth(self.LABEL_WIDTH)
            self._label.setContentsMargins(0, 4, 0, 0)
            self._size_chip()
            grid.addWidget(self._label, 0, 1, 3, 1, top)
            grid.addWidget(self.editor, 0, 2)
            grid.addWidget(self._chip, 0, 3, top)
            grid.addWidget(self._info, 0, 4, top)
            grid.addWidget(self._description, 1, 2, 1, 3)
            grid.addWidget(self._message, 2, 2, 1, 3)
            grid.setColumnStretch(1, 0)
            grid.setColumnStretch(2, 1)
        self._chip.setMinimumHeight(24)

    def _size_chip(self) -> None:
        self._chip.setFixedWidth(self.CHIP_WIDTH if self.presentation.status_display == "text" else 28)

    def is_stacked(self) -> bool:
        return bool(self._stacked)

    def _wide_minimum(self) -> int:
        editor_width = self.editor.minimumSizeHint().width() if self.presentation.editor_mode == "always_visible" or (
            self._open and self.presentation.editor_mode == "inline"
        ) else 0
        status_width = self.CHIP_WIDTH if self.presentation.status_display == "text" else 28
        extra = 70 if self.presentation.editor_mode == "always_visible" else 82
        return self.LABEL_WIDTH + max(editor_width, 150) + status_width + extra

    def minimumSizeHint(self) -> QSize:
        width = max(self.editor.minimumSizeHint().width() if not self.editor.isHidden() else 0, 214) + 14
        return QSize(width, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange(self.width() < self._wide_minimum())

    # -- Benutzereingaben ------------------------------------------------------------------
    @property
    def is_editing(self) -> bool:
        return self._open

    def set_presentation(self, presentation: Presentation) -> None:
        was_always_visible = self.presentation.editor_mode == "always_visible"
        self.presentation = presentation
        if presentation.editor_mode == "always_visible":
            self._clear_edit()
        elif was_always_visible and self.session.access(self.element).editable and not self.editor.isHidden():
            incomplete = self.editor.input_error() or (
                callable(getattr(self.editor, "has_uncommitted_input", None)) and self.editor.has_uncommitted_input()
            )
            if incomplete and self.context.view.edit_coordinator.can_open_without_closing(self):
                self._begin_edit()
        self._update_presentation()
        self._show_status(self.session.state(self.element), self.session.access(self.element))

    def _update_presentation(self) -> None:
        access = self.session.access(self.element)
        mode = self.presentation.editor_mode
        compact = mode != "always_visible"
        previous = self._switching
        self._switching = True
        try:
            visible = not self.concealed(access) and (not compact or self._open)
            if not visible and not self.editor.isHidden():
                self._stop_editor_activity()
            self.editor.setVisible(visible)
            self._value.setVisible(compact and (mode == "expandable" or not self._open))
            click = self.presentation.edit_on_value_click and access.editable and not self._open
            self._value.setEnabled(click)
            self._value.setFocusPolicy(Qt.FocusPolicy.StrongFocus if click else Qt.FocusPolicy.NoFocus)
            self._toggle.setVisible(compact and (self.presentation.show_edit_button or self._open))
            self._toggle.setEnabled(access.editable)
            self._toggle.setText("✓" if self._open else "✎")
            name = ("Bearbeitung abschließen" if self._open else "Bearbeiten") + f" – {self.element.title}"
            self._toggle.setToolTip(name)
            self._toggle.setAccessibleName(name)
            self.update_description()
            self._shortcuts[-1].setEnabled(self._open)
            self._arrange(self.width() < self._wide_minimum(), force=True)
        finally:
            self._switching = previous
        self.updateGeometry()

    def update_description(self) -> None:
        mode = self.presentation.show_description
        focused = QApplication.focusWidget()
        active = self._open or (self.presentation.editor_mode == "always_visible" and (
            focused is self.editor or focused is not None and self.editor.isAncestorOf(focused)
        ))
        self._description.setVisible(bool(self.element.description) and (mode == "always" or mode == "on_edit" and active))

    def _toggle_edit(self) -> None:
        if self._open:
            if self.can_finish_edit():
                self.end_edit(restore_focus=True)
            else:
                self.focus_editor()
        else:
            self.open_editor()

    def open_editor(self) -> bool:
        if self._open:
            self.focus_editor()
            return True
        if self.presentation.editor_mode == "always_visible" or not self.session.access(self.element).editable:
            return False
        if not self.context.view.edit_coordinator.open(self):
            return False
        self._begin_edit()
        self._update_presentation()
        self.focus_editor()
        return True

    def _begin_edit(self) -> None:
        self._checkpoint = deepcopy(self.session._draft_checkpoint(self.element))
        self._open = True

    def can_finish_edit(self) -> bool:
        self.commit()
        if not self._open:
            return True
        state = self.session.state(self.element)
        error = self.editor.input_error() or (state.local_error if state.has_draft else "")
        if error:
            self._message.show_message(self.session.redactor.scrub_message(error), "error")
            self._message.show()
        return not error

    def _clear_edit(self) -> None:
        self.context.view.edit_coordinator.forget(self)
        self._open = False
        self._checkpoint = self._edit_generation = None
        self._action_generation += 1

    def end_edit(self, *, restore_focus: bool = False) -> None:
        self._clear_edit()
        self._update_presentation()
        self._show_status(self.session.state(self.element), self.session.access(self.element))
        if restore_focus:
            self.focus_editor()

    def cancel_edit(self) -> None:
        if not self._open:
            return
        self._switching = True
        try:
            if self._edit_generation is not None:
                self.session._restore_draft(self.element, self._checkpoint, self._edit_generation)
            self._show_value(self.session.state(self.element), force=True)
            self.end_edit(restore_focus=True)
        finally:
            self._switching = False

    def abort_edit(self) -> None:
        self._action_generation += 1
        if self._popup is not None:
            self._popup.close()
        if self._open:
            self.end_edit()
            self._show_value(self.session.state(self.element), force=True)

    def _on_edited(self, value: Any) -> None:
        if self._switching or not self.session.access(self.element).editable:
            return
        if self._open:
            self._edit_generation = self.session.state(self.element)._draft_generation + 1
        if value is SECRET_SET:
            self.session.discard(self.element.id)
            return
        self._editor_problem = ""
        if not self.session.edit(self.element.id, value, input_error=self.editor.input_error()):
            self.refresh()

    def _on_input_error(self, error: str) -> None:
        """Ein Eingabefehler, der erst nachträglich feststeht (z. B. Pfadprüfung im Hintergrund)."""
        if self._switching or not self.session.access(self.element).editable:
            return
        state = self.session.state(self.element)
        value = self.editor.value()
        if error and self._editor_active():
            self._message.show_message(self.session.redactor.scrub_message(error), "error")
            self._message.show()
        if not state.has_draft or value is SECRET_SET or not same(value, state.draft):
            return
        if error != state.input_error:
            if self._open:
                self._edit_generation = state._draft_generation + 1
            self.session.edit(self.element.id, value, input_error=error)

    def _editor_active(self) -> bool:
        return self._open or self.presentation.editor_mode == "always_visible"

    def commit(self) -> None:
        if self.session.access(self.element).editable and self._editor_active():
            self.editor.commit()

    def has_pending_input(self) -> bool:
        pending = getattr(self.editor, "has_uncommitted_input", None)
        return bool(self._editor_active() and self.session.access(self.element).editable and callable(pending) and pending())

    def reset_input(self) -> None:
        self._show_value(self.session.state(self.element), force=True)
        self._show_status(self.session.state(self.element), self.session.access(self.element))

    def blocks_submit(self) -> bool:
        return ((self._open or self.has_pending_input())
                and self.element.apply != "explicit" and self.session.access(self.element).editable
                and bool(self.editor.input_error()))

    def _on_test(self, payload: dict) -> None:
        editor = self.editor
        assert isinstance(editor, ServerConnectionEditor)
        # Ein anfänglich gesetzter Busy-Zustand muss vor einer sofortigen Antwort stehen.
        editor.set_busy("test")
        generation = self._action_generation
        if not self.session.run_element_action(
            self.element.id, "test", payload,
            lambda result: self._show_result(result.ok, result.message) if generation == self._action_generation else None
        ):
            editor.show_result(False, "Test ist derzeit nicht möglich")

    def _on_apply(self, payload: dict) -> None:
        editor = self.editor
        assert isinstance(editor, ServerConnectionEditor)
        editor.set_busy("apply")
        if not self.session.submit_explicit(self.element.id):
            editor.show_result(False, "Übernahme ist derzeit nicht möglich")

    def _show_result(self, ok: bool, message: str) -> None:
        try:
            self.editor.show_result(ok, message or ("Verbindung erfolgreich" if ok else "Verbindung fehlgeschlagen"))
        except RuntimeError:  # Ansicht wurde inzwischen geschlossen
            pass

    def action_changed(self) -> None:
        """Ergebnis der eigenen Übernahmeaktion."""
        if not isinstance(self.editor, ServerConnectionEditor):
            return
        state = self.session.action_state(self.element.id)
        if not state.busy and state.result is not None and self.session.access(self.element).editable:
            self._show_result(state.result.ok, state.result.message or ("Verbunden" if state.result.ok else "Fehlgeschlagen"))

    # -- Aktualisierung ----------------------------------------------------------------------
    def update_constraints(self) -> None:
        previous = self._switching
        self._switching = True
        try:
            self.editor.set_constraints(self.session.constraints(self.element))
        finally:
            self._switching = previous

    def update_choices(self) -> None:
        source = self.session.choices_source(self.element)
        if source is not None and self.element.datatype == "connection":
            options = self.session.options(source)
            if options is not None:
                self.editor.set_choices(options)
        elif self.session.constraints(self.element).choices is not None:
            self.editor.set_choices(self.session.constraints(self.element).choices)
        self._update_hotkeys()

    def _update_hotkeys(self) -> None:
        if isinstance(self.editor, HotkeyEditor):
            known = self.session.known_hotkeys(self.element)
            self.editor.set_known_conflicts(known)

    def refresh(self) -> None:
        state = self.session.state(self.element)
        self._show_value(state)
        self._update_hotkeys()
        self._show_status(state, self.session.access(self.element))

    @staticmethod
    def concealed(access: Access) -> bool:
        return access.locked or not access.visible

    def _show_value(self, state: ValueState, *, force: bool = False) -> None:
        previous = self._switching
        self._switching = True
        try:
            self._render_value(state, force=force)
        finally:
            self._switching = previous

    def _render_value(self, state: ValueState, *, force: bool) -> None:
        access = self.session.access(self.element)
        value = UNSET if self.concealed(access) else state.display
        if not self.concealed(access) and not state.available and isinstance(self.editor, StructureViewer):
            value = UNSET
        formatted = self.session.redactor.scrub_message(format_value(self.session, self.element, value))
        self._value.set_value_text("Gesperrt" if self.concealed(access) else formatted, self.element.title)
        if value is UNSET:
            # Unbekannter Wert (noch nicht geladen, nicht verfügbar): leer zeigen, nichts erfinden.
            if isinstance(self.editor, SoundSelectionWidget):
                self.editor.set_value(UNSET)
            elif callable(getattr(self.editor, "set_unknown", None)):
                if force or not self.editor.is_unknown():
                    self.editor.set_unknown()
            elif force or self.editor.value() is not None:
                try:
                    self.editor.set_value(None)
                except (TypeError, ValueError):
                    pass
            return
        if isinstance(self.editor, StructureViewer) and is_json_value(value):
            value = self.session.redactor.redact(value, strict=True)
        current = self.editor.value()
        shown = SecretValue(current) if isinstance(value, SecretValue) and isinstance(current, str) else current
        unknown = getattr(self.editor, "is_unknown", None)
        equal = state.equal if state.datatype in STRUCTURED_TYPES else same
        if not force and equal(shown, value) and not (callable(unknown) and unknown()):
            self._editor_problem = ""
            return
        try:
            self.editor.set_value(value)
            self._editor_problem = ""
        except (TypeError, ValueError):
            # Nie still umwandeln: Rohwert benennen, Editor leeren.
            self._editor_problem = f"Der gemeldete Wert ist mit diesem Editor nicht darstellbar: {formatted}"
            try:
                self.editor.set_value(None)
            except (TypeError, ValueError):
                pass

    def apply_access(self, access: Access) -> None:
        # Reihenfolge wichtig: Editoren ohne eigenen Lesemodus deaktivieren sich in set_read_only().
        self.editor.setEnabled(access.enabled and not access.locked)
        self.editor.set_read_only(not access.editable)
        if not access.editable:
            self.abort_edit()
            self._stop_editor_activity()
        self._update_presentation()
        self._show_value(self.session.state(self.element))
        self._show_status(self.session.state(self.element), access)

    def _show_status(self, state: ValueState, access: Access) -> None:
        concealed = self.concealed(access)
        status = Status.CLEAN if concealed else state.status
        pending = getattr(self.editor, "has_uncommitted_input", None)
        editor_invalid = self._editor_active() and bool(self.editor.input_error()) and (
            self._open or callable(pending) and pending())
        if not concealed and (self._editor_problem or editor_invalid) and status in (
            Status.CLEAN, Status.PENDING, Status.MODIFIED
        ):
            status = Status.INVALID
        symbol, text, role = STATUS_STYLE[status]
        parts = [f"{symbol} {text}".strip()]
        if status is Status.MODIFIED and state.in_flight:
            parts = ["● Geändert ⟳"]
        if access.locked:
            parts.append("🔒" if parts[0] else "🔒 Gesperrt")
        elif access.read_only:
            parts.append("🔒" if parts[0] else "🔒 Nur lesen")
        elif not access.enabled and status is not Status.UNAVAILABLE:
            parts.append("⊘ Deaktiviert" if not parts[0] else "⊘")
        if status is Status.CLEAN and not access.editable:
            role = "locked"
        text_chip = " ".join(p for p in parts if p)
        if self.presentation.status_display == "symbol":
            access_icon = "🔒" if access.locked or access.read_only else "⊘" if not access.enabled else ""
            chip = " ".join(part for part in (symbol, access_icon if access_icon != symbol else "") if part)
        else:
            chip = text_chip
        critical = status in (Status.INVALID, Status.REJECTED, Status.CONFLICT, Status.UNKNOWN, Status.UNAVAILABLE)
        self._chip.setVisible(self.presentation.show_status or critical or access.locked)
        self._chip.setText(chip)
        message, message_role = ("", "locked") if concealed else self._message_for(state, status, access)
        tooltip = "\n".join(t for t in (text_chip, message, *access.reasons) if t)
        self._chip.setToolTip(tooltip)
        self._chip.setAccessibleName(f"Status: {text_chip or 'unverändert'}")
        self._message.show_message(message, message_role)
        self._message.setVisible(bool(message) and (self.presentation.status_display == "text" or critical))
        self._role = role
        self._recolor()

    def _message_for(self, state: ValueState, status: Status, access: Access) -> tuple[str, str]:
        if self._editor_problem:
            return self._editor_problem, "error"
        pending = getattr(self.editor, "has_uncommitted_input", None)
        if (self._open or self._editor_active() and callable(pending) and pending()) and (error := self.editor.input_error()):
            return self.session.redactor.scrub_message(error), "error"
        if not self.editor.isHidden() and status is Status.INVALID and isinstance(self.editor, HotkeyEditor) and self.editor.conflict():
            return "", "error"  # der Editor benennt den Konflikt bereits
        if not self.editor.isHidden() and status is Status.REJECTED and isinstance(self.editor, ServerConnectionEditor) and self.editor.result_text():
            return "", "error"
        if status is Status.INVALID:
            prefix = "" if state.has_draft else "Gemeldeter Wert ist ungültig: "
            return prefix + state.local_error, "error"
        if status in (Status.REJECTED, Status.CONFLICT, Status.UNKNOWN):
            text = state.problem_message or (state.apply_info.message if state.apply_info else "") or "Ausgang unklar"
            if state.field_errors:
                text += "\n" + "\n".join(f"{key}: {error}" for key, error in state.field_errors.items())
            if status is Status.CONFLICT and state.baseline is not UNSET:
                text += f" – dort gilt jetzt: {format_value(self.session, self.element, state.baseline)}. Erneutes Übernehmen überschreibt."
            return text, "error" if status is Status.REJECTED else "warning"
        if status is Status.PENDING:
            when = (state.apply_info.when if state.apply_info else "") or state.effective_from or self.effect_text() or "später"
            return f"Wirksam: {when} · derzeit noch: {format_value(self.session, self.element, state.effective)}", "pending"
        if status is Status.UNAVAILABLE:
            return state.message or "Nicht verfügbar", "locked"
        if state.external_change and state.has_draft:
            return f"Extern geändert, dort gilt jetzt: {format_value(self.session, self.element, state.baseline)}", "warning"
        if status is Status.MODIFIED and self.element.apply == "explicit":
            return "Wird erst mit der eigenen Übernahmeaktion wirksam", "plain"
        if status is Status.MODIFIED and state.message:
            return state.message, "warning"
        metadata = [r for r in access.reasons if r.startswith("Nicht editierbar")]
        if metadata:
            return metadata[0], "warning"
        if state.apply_info and state.apply_info.status not in ("applied", "effective"):
            return state.apply_info.message or state.apply_info.status, "plain"
        return "", "plain"

    def effect_text(self) -> str:
        texts = {
            "immediate": "sofort",
            "next_activation": "ab der nächsten Aktivierung",
            "reconnect": "nach erneutem Verbinden",
            "restart": "nach Neustart",
        }
        effect = self.element.effect
        return texts.get(effect, effect)

    def bounds_text(self) -> str:
        c = self.session.constraints(self.element)
        if c.min is None and c.max is None:
            return ""
        low = "…" if c.min is None else format_number(c.min)
        high = "…" if c.max is None else format_number(c.max)
        return f"{low} bis {high} {c.unit}".strip()

    def _recolor(self) -> None:
        palette = theme.base_palette(self)
        css = theme.css(palette, self._role)
        bar = f"background: {css if self._role != 'border' else 'transparent'}; border: none;"
        chip = f"color: {css};"
        if self._bar.styleSheet() != bar:
            self._bar.setStyleSheet(bar)
        if self._chip.styleSheet() != chip:
            self._chip.setStyleSheet(chip)
        value = chip if self.presentation.colorize_value and self._role != "border" else ""
        if self._value.styleSheet() != value:
            self._value.setStyleSheet(value)

    # -- sonstiges ---------------------------------------------------------------------------
    def chip_text(self) -> str:
        return self._chip.text()

    def message_text(self) -> str:
        return self._message.text()

    def show_details(self) -> DetailPopup:
        if self._popup is not None:
            self._popup.close()
        popup = DetailPopup(self)
        self._popup = popup
        popup.destroyed.connect(lambda: self._forget_popup(popup))
        popup.adjustSize()
        position = self._info.mapToGlobal(self._info.rect().bottomRight())
        position.setX(position.x() - popup.width())
        screen = self.screen().availableGeometry()
        position.setX(max(screen.left(), min(position.x(), screen.right() - popup.width())))
        position.setY(max(screen.top(), min(position.y(), screen.bottom() - popup.height())))
        popup.move(position)
        popup.show()
        return popup

    def _forget_popup(self, popup) -> None:
        if self._popup is popup:
            self._popup = None

    def _stop_editor_activity(self) -> None:
        for dialog in self.editor.findChildren(QDialog):
            if dialog.isVisible():
                dialog.reject()
        stop = getattr(self.editor, "cancel_activity", None)
        if callable(stop):
            stop()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        # Qt kann hideEvent bereits während der Konstruktion zustellen, bevor die
        # Unterklassenattribute gesetzt sind (u. a. PySide6 6.12.0).
        if not hasattr(self, "_action_generation"):
            return
        self._action_generation += 1
        self._stop_editor_activity()
        if self._popup is not None:
            self._popup.close()

    def focus_editor(self) -> None:
        if self.editor.isHidden():
            target = self._value if self._value.isEnabled() else self._toggle
            (target if target.isVisible() and target.isEnabled() else self._info).setFocus()
            return
        self.editor.setFocus(Qt.FocusReason.OtherFocusReason)
        focus = QApplication.focusWidget()
        if focus is not self.editor and (focus is None or not self.editor.isAncestorOf(focus)):
            for child in self.editor.findChildren(QWidget):
                if child.isVisible() and child.isEnabled() and child.focusPolicy() & Qt.FocusPolicy.TabFocus:
                    child.setFocus(Qt.FocusReason.OtherFocusReason)
                    break


__all__ = ["DetailPopup", "STATUS_STYLE", "SettingRow", "format_value"]
