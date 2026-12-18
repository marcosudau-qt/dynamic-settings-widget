"""Autarke Einzeldatei-Widgets.

Jede Datei in diesem Ordner ist für sich vollständig: Sie benötigt nur die
Python-Standardbibliothek und PySide6 und importiert keine andere Datei des
Projekts. Zum Übernehmen in ein anderes Projekt genügt es, die eine Datei zu
kopieren (siehe docs/EINZELWIDGETS.md).

Dieses Paket-``__init__`` dient nur der Bequemlichkeit innerhalb des Frameworks;
die Dateien selbst wissen nichts voneinander.
"""

from .action_button import ActionButton
from .auth_widget import AuthWidget
from .check_box_editor import CheckBoxEditor
from .choice_buttons_editor import ChoiceButtonsEditor, FlowLayout
from .color_editor import ColorEditor
from .dropdown_editor import DropdownEditor
from .editable_label import EditableLabel
from .float_spin_box import FloatSpinBox
from .font_editor import FontEditor
from .hotkey_editor import HotkeyEditor
from .info_label import InfoLabel
from .int_spin_box import IntSpinBox
from .multi_choice_editor import MultiChoiceEditor
from .password_editor import STORED_SECRET, PasswordEditor
from .path_editor import PathEditor, check_path
from .protected_group_box import ProtectedGroupBox
from .server_connection_editor import ConnectionInputError, ServerConnectionEditor, compose_url
from .slider_spin_box import SliderSpinBox
from .sound_selection_widget import SoundSelectionWidget
from .status_label import StatusLabel
from .switch_editor import SwitchEditor
from .text_editor import TextEditor

from .exact_int_editor import ExactIntEditor
from .typed_list_editor import TypedListEditor
from .string_map_editor import StringMapEditor
from .structure_viewer import StructureViewer

#: Datei → öffentliche Klasse(n); Grundlage für Übersicht und Isolationstests.
FILES: dict[str, tuple[str, ...]] = {
    "exact_int_editor.py": ("ExactIntEditor",),
    "typed_list_editor.py": ("TypedListEditor",),
    "string_map_editor.py": ("StringMapEditor",),
    "structure_viewer.py": ("StructureViewer",),
    "text_editor.py": ("TextEditor",),
    "password_editor.py": ("PasswordEditor",),
    "int_spin_box.py": ("IntSpinBox",),
    "float_spin_box.py": ("FloatSpinBox",),
    "slider_spin_box.py": ("SliderSpinBox",),
    "hotkey_editor.py": ("HotkeyEditor",),
    "check_box_editor.py": ("CheckBoxEditor",),
    "switch_editor.py": ("SwitchEditor",),
    "dropdown_editor.py": ("DropdownEditor",),
    "choice_buttons_editor.py": ("ChoiceButtonsEditor", "FlowLayout"),
    "multi_choice_editor.py": ("MultiChoiceEditor",),
    "color_editor.py": ("ColorEditor",),
    "font_editor.py": ("FontEditor",),
    "path_editor.py": ("PathEditor",),
    "server_connection_editor.py": ("ServerConnectionEditor",),
    "editable_label.py": ("EditableLabel",),
    "sound_selection_widget.py": ("SoundSelectionWidget",),
    "action_button.py": ("ActionButton",),
    "info_label.py": ("InfoLabel",),
    "status_label.py": ("StatusLabel",),
    "auth_widget.py": ("AuthWidget",),
    "protected_group_box.py": ("ProtectedGroupBox",),
}

__all__ = [
    "ExactIntEditor", "TypedListEditor", "StringMapEditor", "StructureViewer",
    "ActionButton", "AuthWidget", "CheckBoxEditor", "ChoiceButtonsEditor", "ColorEditor", "ConnectionInputError",
    "DropdownEditor", "EditableLabel", "FILES", "FloatSpinBox", "FlowLayout", "FontEditor", "HotkeyEditor", "InfoLabel",
    "IntSpinBox", "MultiChoiceEditor", "PasswordEditor", "PathEditor", "ProtectedGroupBox", "STORED_SECRET",
    "ServerConnectionEditor", "SliderSpinBox", "SoundSelectionWidget", "StatusLabel", "SwitchEditor", "TextEditor",
    "check_path", "compose_url",
]  # fmt: skip
