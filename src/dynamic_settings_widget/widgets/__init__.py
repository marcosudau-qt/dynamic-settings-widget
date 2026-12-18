"""Widgets des Frameworks.

Die eigentlichen Implementierungen sind die autarken Einzeldateien in
``dynamic_settings_widget/standalone`` (je Datei ein Widget, nur Standardbibliothek und
PySide6). Hier stehen dieselben Klassen unter ihren bisherigen Namen bereit; die
Editoren sind um die Framework-Typen (``Constraints``, ``Option``, ``SECRET_SET``)
ergänzt – siehe :mod:`dynamic_settings_widget.widgets.bridge`.

``ValueEditor`` ist die Basisklasse für eigene Editoren (Erweiterungsvertrag).
"""

from ..standalone.action_button import ActionButton
from ..standalone.auth_widget import AuthWidget
from ..standalone.choice_buttons_editor import FlowLayout
from ..standalone.hotkey_editor import has_modifier, normalize
from ..standalone.info_label import InfoLabel
from ..standalone.path_editor import check_path
from ..standalone.protected_group_box import ProtectedGroupBox
from ..standalone.server_connection_editor import ConnectionInputError, compose_url
from ..standalone.status_label import StatusLabel
from .base import ValueEditor
from .bridge import (
    ExactIntEditor,
    TypedListEditor,
    StringMapEditor,
    StructureViewer,
    CheckBoxEditor,
    ChoiceButtonsEditor,
    ColorEditor,
    DropdownEditor,
    EditableLabel,
    FloatSpinBox,
    FontEditor,
    FrameworkEditor,
    HotkeyEditor,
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

__all__ = [
    "ExactIntEditor", "TypedListEditor", "StringMapEditor", "StructureViewer",
    "ActionButton",
    "AuthWidget",
    "CheckBoxEditor",
    "ChoiceButtonsEditor",
    "ColorEditor",
    "ConnectionInputError",
    "DropdownEditor",
    "EditableLabel",
    "FloatSpinBox",
    "FlowLayout",
    "FontEditor",
    "FrameworkEditor",
    "HotkeyEditor",
    "InfoLabel",
    "IntSpinBox",
    "MultiChoiceEditor",
    "PasswordEditor",
    "PathEditor",
    "ProtectedGroupBox",
    "ServerConnectionEditor",
    "SliderSpinBox",
    "SoundSelectionWidget",
    "StatusLabel",
    "SwitchEditor",
    "TextEditor",
    "ValueEditor",
    "check_path",
    "compose_url",
    "has_modifier",
    "normalize",
]
