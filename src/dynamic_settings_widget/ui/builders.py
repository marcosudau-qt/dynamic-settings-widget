"""Bauvorschriften der eingebauten Typen und das Standardregister."""

from __future__ import annotations

from dataclasses import replace
from os import PathLike
from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from ..core.common import UNSET
from ..core.registry import TypeRegistry, builtin_types
from ..session import Access
from ..widgets import (
    ActionButton,
    CheckBoxEditor,
    ChoiceButtonsEditor,
    ColorEditor,
    DropdownEditor,
    EditableLabel,
    ExactIntEditor,
    TypedListEditor,
    StringMapEditor,
    StructureViewer,
    FloatSpinBox,
    FontEditor,
    HotkeyEditor,
    InfoLabel,
    IntSpinBox,
    MultiChoiceEditor,
    PasswordEditor,
    PathEditor,
    ServerConnectionEditor,
    SliderSpinBox,
    SoundSelectionWidget,
    SwitchEditor,
    TextEditor,
)
from .base import BuildContext, ElementWidget
from .containers import (
    AuthPanel,
    CollapsibleContainer,
    GroupContainer,
    HBoxContainer,
    PageContainer,
    ProtectedGroupContainer,
    TabsContainer,
    VBoxContainer,
    description_label,
)
from .row import SettingRow, details_text, format_value


class ActionElement(ElementWidget):
    """Aktionselement mit Busy-Zustand, Rückmeldung und optionaler Sicherheitsabfrage."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(2)
        self.widget = ActionButton(
            context.option("button") or self.element.title,
            self,
            show_result=context.option("show_result", True),
            primary=context.option("primary", False),
        )
        self.widget.button.setToolTip(self.element.help)
        self.widget.triggered.connect(self._trigger)
        layout.addWidget(self.widget)
        layout.addWidget(description_label(self.element.description, self))

    def _trigger(self) -> None:
        if self.element.confirm and not self.context.view.confirm(self.element.confirm):
            return
        ref = self.element.action
        if ref is not None and ref.operation is not None:
            for source_id in ref.params_from.values():
                row = self.context.view.widgets.get(source_id)
                if isinstance(row, SettingRow):
                    row.commit()
                    if row.has_pending_input() and row.editor.input_error():
                        row.focus_editor()
                        return
        self.session.trigger(self.element.id)

    def action_changed(self) -> None:
        access = self.session.access(self.element)
        if access.locked or not access.visible:
            return
        state = self.session.action_state(self.element.id)
        self.widget.set_busy(state.busy)
        if not state.busy and state.result is not None:
            text = state.result.message
            if state.result.details:
                text = "\n".join(part for part in (text, details_text(state.result.details)) if part)
            self.widget.show_result(state.result.ok, text)

    def apply_access(self, access: Access) -> None:
        self.widget.set_allowed(access.editable)
        self.widget.button.setToolTip("\n".join(access.reasons) or self.element.help)
        if access.locked or not access.visible:
            self.widget.set_busy(False)
            self.widget.clear_result()

    def focus_editor(self) -> None:
        self.widget.button.setFocus()


class InfoElement(ElementWidget):
    """Statischer Text oder dynamische Anzeige (Wert, Adapterstatus, Aktionsergebnis)."""

    def __init__(self, context: BuildContext) -> None:
        super().__init__(context)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        self.widget = InfoLabel(
            self.element.text or self.element.label,
            self,
            style=context.option("style", "plain"),
            word_wrap=context.option("word_wrap", True),
        )
        layout.addWidget(self.widget)
        self.refresh()

    def _prefix(self) -> str:
        return f"{self.element.label}: " if self.element.label else ""

    def refresh(self) -> None:
        source: dict[str, Any] | None = self.element.source
        if not source:
            if self.element.label and self.element.text:
                self.widget.set_text(f"{self.element.label}: {self.element.text}")
            return
        if SettingRow.concealed(self.session.access(self.element)):
            self.widget.set_text(self._prefix() + "Gesperrt", "warning")
            return
        if "value" in source:
            state = self.session.state(self.element)
            text = format_value(self.session, self.element, state.baseline) if state.available else "nicht verfügbar"
            self.widget.set_text(self._prefix() + (text if state.baseline is not UNSET or not state.available else "…"))
        elif "adapter_status" in source:
            status, message = self.session.adapter_status(source["adapter_status"])
            label, style = {
                "online": ("Verbunden", "success"),
                "offline": ("Nicht verbunden", "error"),
                "unknown": ("Unbekannt", "info"),
            }[status]
            self.widget.set_text(f"{self._prefix()}{label}{f' – {message}' if message else ''}", style)
        elif "action_result" in source:
            if SettingRow.concealed(self.session.access(source["action_result"])):
                self.widget.set_text(self._prefix() + "Gesperrt", "warning")
                return
            state = self.session.action_state(source["action_result"])
            if state.busy:
                self.widget.set_text(f"{self._prefix()}Läuft …", "busy")
            elif state.result is None:
                self.widget.set_text(f"{self._prefix()}{self.element.text or 'Noch nicht ausgeführt'}", "info")
            else:
                text = state.result.message or ("Erfolgreich" if state.result.ok else "Fehlgeschlagen")
                self.widget.set_text(self._prefix() + text, "success" if state.result.ok else "error")

    def apply_access(self, access: Access) -> None:
        self.refresh()


def _configured(editor: Any, context: BuildContext, *names: str) -> Any:
    """Übergibt Darstellungsoptionen aus ``options`` an ``configure()`` des Widgets."""
    options = {name: context.element.options[name] for name in names if name in context.element.options}
    if options:
        editor.configure(**options)
    return editor


def _font_editor(context: BuildContext) -> FontEditor:
    editor = FontEditor(**_keep(context, "preview"))
    default = context.element.default
    if isinstance(default, str) and default:
        editor.configure(default_family=default)  # Definitionsstandard als sichtbare Standardschrift
    return _configured(editor, context, "inherit_text")


def _keep(context: BuildContext, *names: str) -> dict[str, Any]:
    return {name: context.element.options[name] for name in names if name in context.element.options}


def _sound_editor(context: BuildContext, resource_root: str | PathLike[str] | None) -> SoundSelectionWidget:
    options = {"resource_root": resource_root, **context.element.options}
    options["allow_none"] = context.element.constraints.optional
    return SoundSelectionWidget(**options)


def _widget_factories(resource_root: str | PathLike[str] | None) -> dict[str, Any]:
    keep, number = _keep, ("inline_edit",)
    return {
        "text": lambda c: TextEditor(**keep(c, "multiline", "lines", "placeholder")),
        "editable_label": lambda c: EditableLabel(**keep(c, "placeholder")),
        "sound_selection": lambda c: _sound_editor(c, resource_root),
        "password": lambda c: PasswordEditor(**keep(c, "revealable", "placeholder")),
        "exact_int": lambda c: ExactIntEditor(),
        "typed_list": lambda c: TypedListEditor(item_type=c.element.datatype.removesuffix("_list")),
        "string_map": lambda c: StringMapEditor(),
        "structure_view": lambda c: StructureViewer(object_list=c.element.datatype == "object_list"),
        "int_spin": lambda c: _configured(IntSpinBox(), c, *number),
        "float_spin": lambda c: _configured(FloatSpinBox(), c, *number),
        "slider_spin": lambda c: _configured(
            SliderSpinBox(integer=c.element.datatype == "int"), c, *number, "value_position"
        ),
        "hotkey": lambda c: HotkeyEditor(**keep(c, "require_modifier", "suggestions", "conflict_policy")),
        "checkbox": lambda c: CheckBoxEditor(**keep(c, "text")),
        "switch": lambda c: SwitchEditor(**keep(c, "on_text", "off_text")),
        "dropdown": lambda c: DropdownEditor(**keep(c, "placeholder")),
        "choice_buttons": lambda c: ChoiceButtonsEditor(),
        "multi_choice": lambda c: MultiChoiceEditor(**keep(c, "lines", "max_lines")),
        "color": lambda c: ColorEditor(),
        "font": _font_editor,
        "path": lambda c: _configured(PathEditor(**keep(c, "mode", "filter", "placeholder")), c, "start_dir", "check"),
        "server_connection": lambda c: ServerConnectionEditor(
            **keep(c, "schemes", "default_scheme", "endpoints", "allow_path", "placeholder")
        ),
    }


_ELEMENT_BUILDERS = {
    "tabs": TabsContainer,
    "page": PageContainer,
    "group": GroupContainer,
    "protected_group": ProtectedGroupContainer,
    "collapsible": CollapsibleContainer,
    "hbox": HBoxContainer,
    "vbox": VBoxContainer,
    "setting": SettingRow,
    "action": ActionElement,
    "info": InfoElement,
    "auth": AuthPanel,
}


def default_registry(*, resource_root: str | PathLike[str] | None = None) -> TypeRegistry:
    """Neues Register mit allen eingebauten Typen; eigene Typen können ergänzt werden."""
    registry = builtin_types()
    for name, builder in _ELEMENT_BUILDERS.items():
        registry.add_element(replace(registry.elements[name], builder=builder), replace=True)
    for name, factory in _widget_factories(resource_root).items():
        registry.add_widget(replace(registry.widgets[name], factory=factory), replace=True)
    return registry
