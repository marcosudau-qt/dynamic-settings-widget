"""Framework-Anbindung der autarken Einzeldatei-Widgets.

Die Klassen hier sind schlanke Unterklassen der Dateien in ``dynamic_settings_widget/standalone``
– dieselbe Implementierung, keine zweite. Sie übersetzen ausschließlich an der Grenze
zwischen Framework und Widget:

* ``Constraints`` → ``configure(...)`` des Widgets (``min`` → ``minimum`` usw.),
* ``Option`` → Auswahlliste (das Widget liest ``value``/``label``/``description``),
* ``SECRET_SET`` / ``SecretValue`` ↔ Passwortfeld.

Fachliche Prüfungen (Grenzen, Muster, Pflichtangaben, Berechtigungen) bleiben in
Sitzung und Zustandsmodell; die Widgets melden nur Eingabefehler, die sie selbst
erkennen (z. B. unvollständige Farbe).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import QEvent, Qt

from ..core.common import SECRET_SET, UNSET, SecretValue
from ..core.datatypes import Constraints, Option, editor_representation_error
from ..standalone.exact_int_editor import ExactIntEditor as _ExactIntEditor
from ..standalone.typed_list_editor import TypedListEditor as _TypedListEditor
from ..standalone.string_map_editor import StringMapEditor as _StringMapEditor
from ..standalone.structure_viewer import StructureViewer as _StructureViewer
from ..standalone import check_box_editor as _check_box
from ..standalone import choice_buttons_editor as _choice_buttons
from ..standalone import color_editor as _color
from ..standalone import dropdown_editor as _dropdown
from ..standalone import editable_label as _editable_label
from ..standalone import float_spin_box as _float_spin
from ..standalone import font_editor as _font
from ..standalone import hotkey_editor as _hotkey
from ..standalone import int_spin_box as _int_spin
from ..standalone import multi_choice_editor as _multi_choice
from ..standalone import password_editor as _password
from ..standalone import path_editor as _path
from ..standalone import server_connection_editor as _connection
from ..standalone import slider_spin_box as _slider
from ..standalone import sound_selection_widget as _sound
from ..standalone import switch_editor as _switch
from ..standalone import text_editor as _text


class FrameworkEditor:
    """Mischklasse: ``set_constraints()``/``constraints()``/``set_choices()`` mit Framework-Typen.

    ``CONSTRAINT_OPTIONS`` ordnet Felder von ``Constraints`` den ``configure``-Schlüsseln des
    Widgets zu; ``optional`` gilt immer.
    """

    CONSTRAINT_OPTIONS: dict[str, str] = {}

    def set_constraints(self, constraints: Constraints) -> None:
        self._framework_constraints = constraints
        options: dict[str, Any] = {"optional": constraints.optional}
        for field, key in self.CONSTRAINT_OPTIONS.items():
            options[key] = getattr(constraints, field)
        self.configure(**options)  # type: ignore[attr-defined]
        if constraints.choices is not None:
            self.set_choices(constraints.choices)

    def constraints(self) -> Constraints:
        current = getattr(self, "_framework_constraints", None)
        return current if current is not None else Constraints(optional=self.is_optional())  # type: ignore[attr-defined]

    def set_choices(self, choices: Iterable[Any]) -> None:
        options = [Option.parse(c) for c in choices]
        self._framework_constraints = self.constraints().merged(choices=tuple(options))
        apply = getattr(super(), "set_choices", None)
        if apply is not None:
            apply(options)


_NUMBER_OPTIONS = {"min": "minimum", "max": "maximum", "step": "step", "precision": "precision", "unit": "unit"}


class TextEditor(FrameworkEditor, _text.TextEditor):
    """Text (``text``)."""


class PasswordEditor(FrameworkEditor, _password.PasswordEditor):
    """Geheimwert (``password``); ``SECRET_SET`` kennzeichnet einen hinterlegten Wert."""

    STORED = SECRET_SET

    def set_value(self, value: Any) -> None:
        super().set_value(value.reveal() if isinstance(value, SecretValue) else value)

    cancel_activity = _password.PasswordEditor.hide_text


class _NumberBridge(FrameworkEditor):
    CONSTRAINT_OPTIONS = _NUMBER_OPTIONS

    def __init__(self, *args, **kwargs):
        self._unfinished = None
        super().__init__(*args, **kwargs)
        self.spin_box.lineEdit().textEdited.connect(self._check_number_text)
        self.spin_box.installEventFilter(self)

    def set_constraints(self, constraints: Constraints) -> None:
        datatype = "int" if self.integer else "float"
        widget = "int_spin" if self.integer else "float_spin"
        if editor_representation_error(widget, datatype, constraints):
            # Die Session sperrt den Editor und zeigt die echten Grenzen in den Details.
            super().set_constraints(Constraints(optional=constraints.optional, unit=constraints.unit))
            self._framework_constraints = constraints
        else:
            super().set_constraints(constraints)

    def set_value(self, value):
        limit = 2**53 if self.integer else 10**15
        if type(value) in (int, float) and abs(value) > limit:
            raise ValueError("Zahl außerhalb des darstellbaren Bereichs")
        self._unfinished = None
        super().set_value(value)

    def _check_number_text(self, text):
        self._unfinished = None if self.spin_box.hasAcceptableInput() or self.spin_box.is_null() else text
        self._check_error()

    def input_error(self) -> str:
        return "Zahleneingabe ist unvollständig" if self._unfinished is not None else super().input_error()

    def commit(self):
        if not self.is_read_only() and not self.input_error():
            super().commit()

    def eventFilter(self, obj, event):
        spin = getattr(self, "_spin", None)
        if obj is spin and self._unfinished is not None:
            if event.type() == QEvent.Type.FocusIn:
                spin.lineEdit().setText(self._unfinished)
            elif event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return True
        return super().eventFilter(obj, event)


class IntSpinBox(_NumberBridge, _int_spin.IntSpinBox):
    """Ganzzahl (``int_spin``)."""



class FloatSpinBox(_NumberBridge, _float_spin.FloatSpinBox):
    """Dezimalzahl (``float_spin``)."""



class SliderSpinBox(_NumberBridge, _slider.SliderSpinBox):
    """Zahl mit Slider (``slider_spin``)."""


class HotkeyEditor(FrameworkEditor, _hotkey.HotkeyEditor):
    """Tastenkombination (``hotkey``)."""

    cancel_activity = _hotkey.HotkeyEditor.stop_capture


class CheckBoxEditor(FrameworkEditor, _check_box.CheckBoxEditor):
    """Wahrheitswert (``checkbox``)."""


class SwitchEditor(FrameworkEditor, _switch.SwitchEditor):
    """Wahrheitswert (``switch``)."""


class DropdownEditor(FrameworkEditor, _dropdown.DropdownEditor):
    """Auswahl (``dropdown``)."""


class ChoiceButtonsEditor(FrameworkEditor, _choice_buttons.ChoiceButtonsEditor):
    """Auswahl (``choice_buttons``)."""


class MultiChoiceEditor(FrameworkEditor, _multi_choice.MultiChoiceEditor):
    """Mehrfachauswahl (``multi_choice``)."""


class ColorEditor(FrameworkEditor, _color.ColorEditor):
    """Farbe (``color``)."""

    CONSTRAINT_OPTIONS = {"alpha": "alpha"}


class FontEditor(FrameworkEditor, _font.FontEditor):
    """Schriftart (``font``)."""


class PathEditor(FrameworkEditor, _path.PathEditor):
    """Pfad (``path``)."""


class ServerConnectionEditor(FrameworkEditor, _connection.ServerConnectionEditor):
    """Verbindung (``server_connection``); Endpunkte kommen als Auswahl."""

    def cancel_activity(self) -> None:
        self._busy_value = None
        if self._busy:
            self._result.show_message("")
        self.set_busy("")


class EditableLabel(FrameworkEditor, _editable_label.EditableLabel):
    """Text als direkt bearbeitbare Beschriftung (``editable_label``)."""

    has_uncommitted_input = _editable_label.EditableLabel.is_editing


class SoundSelectionWidget(FrameworkEditor, _sound.SoundSelectionWidget):
    """Lokale Soundreferenz mit separater Darstellung für unbekannte Werte."""

    _default_root = None
    _initial_value = _sound._UNSELECTED

    def configure(self, **options: Any) -> None:
        constraints = getattr(self, "_framework_constraints", None)
        if constraints is not None:
            options["optional"] = constraints.optional
        super().configure(**options)

    def value(self) -> Any:
        return UNSET if self._current is _sound._UNSELECTED else super().value()

    def set_value(self, value: Any) -> None:
        if value is UNSET:
            self._set_current(_sound._UNSELECTED)
        else:
            super().set_value(value)


__all__ = [
    "CheckBoxEditor", "ChoiceButtonsEditor", "ColorEditor", "DropdownEditor", "EditableLabel", "FloatSpinBox",
    "FontEditor", "FrameworkEditor", "HotkeyEditor", "IntSpinBox", "MultiChoiceEditor", "PasswordEditor", "PathEditor",
    "ServerConnectionEditor", "SliderSpinBox", "SoundSelectionWidget", "SwitchEditor", "TextEditor",
]  # fmt: skip


class ExactIntEditor(FrameworkEditor, _ExactIntEditor):
    """Exakte Ganzzahl (exact_int)."""

    CONSTRAINT_OPTIONS = {"min": "minimum", "max": "maximum", "unit": "unit"}


class TypedListEditor(FrameworkEditor, _TypedListEditor):
    """Geordnete typisierte Liste (typed_list)."""

    CONSTRAINT_OPTIONS = {"min_items": "min_items", "max_items": "max_items", "unique_items": "unique_items"}


class StringMapEditor(FrameworkEditor, _StringMapEditor):
    """Textzuordnung (string_map)."""

    CONSTRAINT_OPTIONS = {"min_items": "min_items", "max_items": "max_items"}


class StructureViewer(FrameworkEditor, _StructureViewer):
    """Schreibgeschützte JSON-Struktur (structure_view)."""
