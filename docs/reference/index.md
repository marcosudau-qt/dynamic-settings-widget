# Referenz

Dieser Katalog beschreibt die öffentliche Schnittstelle von Dynamic Settings Widget 2.0.0:
Klassen, Funktionen, Methoden, Parameter, Typen, Standardwerte, Rückgaben und Fehler sowie
die Datei- und Konfigurationsformate. Jede Aussage ist gegen `src/dynamic_settings_widget` und die
Tests geprüft; das maschinenlesbare Gegenstück ist
[api_inventory.json](api_inventory.json). Wie die Teile zusammenwirken, erklärt der
[Entwicklerleitfaden](../developer-guide/index.md); die Anwendungssicht steht im
[Benutzerhandbuch](../user-guide/index.md).

## Lesereihenfolge

| Thema | Kapitel |
|---|---|
| Laden, Elementbaum, Datentypen, Register, Zustände | [Kern](kern.md) |
| Adapter, Meldungen, Speicheradapter | [Adapter](adapter.md) |
| Sitzung, Entwürfe, Übernehmen, Rechte, Aktionen | [Sitzung](session.md) |
| Ansicht, Dialog, Container, Baukontext | [Oberfläche](ui.md) |
| Framework-Editoren und Bridge | [Widgets](widgets.md) |
| Autarke Einzeldateien | [Standalone-Widgets](standalone.md) |
| JSON-Schemas, Datentypen, Optionen, Bedingungen | [Formate](formate.md) |
| Nicht zugesagte Verträge und bekannte Lücken | [Offene Punkte](offene-punkte.md) |

## Stabilitätsstufen

| Stufe | Bedeutung |
|---|---|
| **stabil** | Teil der öffentlichen API; Änderungen nur mit Ankündigung und in einer neuen Hauptversion. |
| **indirekt** | Öffentlich erreichbarer Typ, der von öffentlicher API zurückgegeben oder erwartet wird, aber nicht im Hauptpaket exportiert ist. Import über sein Definitionsmodul; nur die dokumentierten Attribute gelten als Vertrag. |
| **subpackage** | Eigenes Unterpaket mit eigener Exportliste (`dynamic_settings_widget.adapters`, `standalone`, `ui`, `widgets`). Die Exportliste ist der Vertrag, nicht die Modulstruktur. |
| **standalone-file** | Autarke Einzeldatei; ihr `__all__` gilt beim Kopieren als Vertrag. |
| **intern** | Implementierungsdetail. Nützlich für Erweiterungen, aber ohne Zusage; kann sich innerhalb einer Nebenversion ändern. |

Private Namen (führender Unterstrich) sind nie API, auch wenn sie in einem öffentlichen
Modul stehen. Das gilt insbesondere für `_validate_override`, `_user_changed` und die
internen Helfer der Standalone-Dateien.

## Schnellstart

```python
from dynamic_settings_widget import SettingsDialog, SettingsSession, default_registry, load_definitions
from my_app.adapter import MyAdapter

registry = default_registry()
loaded = load_definitions("settings.json", registry=registry)
if loaded.errors:
    raise SystemExit("\n".join(str(item) for item in loaded.errors))

session = SettingsSession(loaded.tree, [MyAdapter("app")])
session.start()
try:
    SettingsDialog(session, registry, diagnostics=loaded.diagnostics).exec()
finally:
    session.close()
```

`SettingsSession` gehört in den GUI-Thread; `start()` und `close()` sind idempotent.
Näheres zu Lebenszyklus und Fehlerbehandlung: [Sitzung](session.md) und
[Datenfluss](../developer-guide/datenfluss.md).

## Pflege und Prüfung

Das Inventar und die Abdeckung erzeugt und prüft
[`tools/check_reference.py`](tools/check_reference.py) ausschließlich per AST und ohne
Laufzeitimport (optional `--runtime-check` mit PySide6):

```text
python docs/reference/tools/check_reference.py
```

Exitcode `0` bedeutet: Inventar aktuell, Schemas stimmen mit dem Code überein, jeder
öffentliche Eintrag und jede Exportliste ist dokumentiert, alle Formatnamen sind genannt,
und relative Links sowie JSON-Blöcke sind gültig. Der Prüfer zählt zusätzlich Mitglieder
und Parameter; ein Abschnitt, der nur den Klassennamen nennt, besteht die Prüfung nicht.
Das Skript ist im CI-Workflow angebunden; der Laufzeitabgleich wird dort mit
`--runtime-check` ausgeführt.

## Exportlisten

Die folgenden Listen sind aus den `__all__`-Deklarationen erzeugt. Ein Name kann in
mehreren Namespaces erscheinen; die Beschreibung steht beim Definitionsmodul.

<!-- exports: dynamic_settings_widget -->
**`dynamic_settings_widget`** (stable): Klassen: `ApplyInfo`, `ChangeDetails`, `OperationMeta`, `ValueSource`, `Access`, `ActionResult`, `AdapterDescription`, `AdapterError`, `AdapterUnavailable`, `AuthResult`, `AuthStatus`, `Binding`, `BoxContainer`, `BuildContext`, `ChoicesChanged`, `Constraints`, `ContainerWidget`, `ContextChanged`, `DefinitionError`, `Diagnostic`, `Element`, `ElementWidget`, `KeyMeta`, `LoadResult`, `LogEvent`, `MemoryAdapter`, `MemoryParameter`, `MetadataChanged`, `Option`, `OptionSpec`, `OutcomeUnknown`, `PermissionChanged`, `PermissionDenied`, `Presentation`, `Redactor`, `ScopeRef`, `SecretValue`, `SettingsAdapter`, `SettingsDialog`, `SettingsPanel`, `SettingsSession`, `SettingsTree`, `SettingsView`, `Severity`, `Status`, `StatusChanged`, `SubmissionReport`, `TypeRegistry`, `ValueEditor`, `ValueReport`, `ValueState`, `ValuesChanged`, `WriteRequest`, `WriteResult`, `WriteStatus`; Funktionen: `catalog_from_description`, `default_registry`, `load_catalog_layout`, `load_definitions`, `opt`; Konstanten: `OVERRIDE_ENV`, `SECRET_SET`, `UNSET`; Module: `adapters`, `core`, `session`, `standalone`, `ui`, `widgets`.

<!-- exports: dynamic_settings_widget.adapters -->
**`dynamic_settings_widget.adapters`** (subpackage): Klassen: `OperationMeta`, `ActionResult`, `AdapterDescription`, `AdapterError`, `AdapterEvent`, `AdapterUnavailable`, `AuthResult`, `ChoicesChanged`, `ContextChanged`, `KeyMeta`, `MemoryAdapter`, `MemoryParameter`, `MetadataChanged`, `OutcomeUnknown`, `PermissionChanged`, `PermissionDenied`, `SettingsAdapter`, `StatusChanged`, `ValuesChanged`.

<!-- exports: dynamic_settings_widget.standalone -->
**`dynamic_settings_widget.standalone`** (subpackage): Klassen: `ExactIntEditor`, `TypedListEditor`, `StringMapEditor`, `StructureViewer`, `ActionButton`, `AuthWidget`, `CheckBoxEditor`, `ChoiceButtonsEditor`, `ColorEditor`, `ConnectionInputError`, `DropdownEditor`, `EditableLabel`, `FloatSpinBox`, `FlowLayout`, `FontEditor`, `HotkeyEditor`, `InfoLabel`, `IntSpinBox`, `MultiChoiceEditor`, `PasswordEditor`, `PathEditor`, `ProtectedGroupBox`, `ServerConnectionEditor`, `SliderSpinBox`, `SoundSelectionWidget`, `StatusLabel`, `SwitchEditor`, `TextEditor`; Funktionen: `check_path`, `compose_url`; Konstanten: `FILES`, `STORED_SECRET`.

<!-- exports: dynamic_settings_widget.ui -->
**`dynamic_settings_widget.ui`** (subpackage): Klassen: `ActionElement`, `BoxContainer`, `BuildContext`, `ContainerWidget`, `ElementWidget`, `InfoElement`, `SettingRow`, `SettingsDialog`, `SettingsPanel`, `SettingsView`, `SideTabBar`; Funktionen: `default_registry`.

<!-- exports: dynamic_settings_widget.widgets -->
**`dynamic_settings_widget.widgets`** (subpackage): Klassen: `ExactIntEditor`, `TypedListEditor`, `StringMapEditor`, `StructureViewer`, `ActionButton`, `AuthWidget`, `CheckBoxEditor`, `ChoiceButtonsEditor`, `ColorEditor`, `ConnectionInputError`, `DropdownEditor`, `EditableLabel`, `FloatSpinBox`, `FlowLayout`, `FontEditor`, `FrameworkEditor`, `HotkeyEditor`, `InfoLabel`, `IntSpinBox`, `MultiChoiceEditor`, `PasswordEditor`, `PathEditor`, `ProtectedGroupBox`, `ServerConnectionEditor`, `SliderSpinBox`, `SoundSelectionWidget`, `StatusLabel`, `SwitchEditor`, `TextEditor`, `ValueEditor`; Funktionen: `check_path`, `compose_url`, `has_modifier`, `normalize`.

<!-- exports: dynamic_settings_widget.standalone.action_button -->
**`dynamic_settings_widget.standalone.action_button`** (standalone-file): Klassen: `ActionButton`.

<!-- exports: dynamic_settings_widget.standalone.auth_widget -->
**`dynamic_settings_widget.standalone.auth_widget`** (standalone-file): Klassen: `AuthWidget`.

<!-- exports: dynamic_settings_widget.standalone.check_box_editor -->
**`dynamic_settings_widget.standalone.check_box_editor`** (standalone-file): Klassen: `CheckBoxEditor`.

<!-- exports: dynamic_settings_widget.standalone.choice_buttons_editor -->
**`dynamic_settings_widget.standalone.choice_buttons_editor`** (standalone-file): Klassen: `ChoiceButtonsEditor`, `FlowLayout`.

<!-- exports: dynamic_settings_widget.standalone.color_editor -->
**`dynamic_settings_widget.standalone.color_editor`** (standalone-file): Klassen: `ColorEditor`.

<!-- exports: dynamic_settings_widget.standalone.dropdown_editor -->
**`dynamic_settings_widget.standalone.dropdown_editor`** (standalone-file): Klassen: `DropdownEditor`.

<!-- exports: dynamic_settings_widget.standalone.editable_label -->
**`dynamic_settings_widget.standalone.editable_label`** (standalone-file): Klassen: `EditableLabel`.

<!-- exports: dynamic_settings_widget.standalone.float_spin_box -->
**`dynamic_settings_widget.standalone.float_spin_box`** (standalone-file): Klassen: `FloatSpinBox`.

<!-- exports: dynamic_settings_widget.standalone.font_editor -->
**`dynamic_settings_widget.standalone.font_editor`** (standalone-file): Klassen: `FontEditor`.

<!-- exports: dynamic_settings_widget.standalone.hotkey_editor -->
**`dynamic_settings_widget.standalone.hotkey_editor`** (standalone-file): Klassen: `HotkeyEditor`; Funktionen: `has_modifier`, `normalize`.

<!-- exports: dynamic_settings_widget.standalone.info_label -->
**`dynamic_settings_widget.standalone.info_label`** (standalone-file): Klassen: `InfoLabel`.

<!-- exports: dynamic_settings_widget.standalone.int_spin_box -->
**`dynamic_settings_widget.standalone.int_spin_box`** (standalone-file): Klassen: `IntSpinBox`; Konstanten: `MAX_SAFE_INT`.

<!-- exports: dynamic_settings_widget.standalone.multi_choice_editor -->
**`dynamic_settings_widget.standalone.multi_choice_editor`** (standalone-file): Klassen: `MultiChoiceEditor`.

<!-- exports: dynamic_settings_widget.standalone.password_editor -->
**`dynamic_settings_widget.standalone.password_editor`** (standalone-file): Klassen: `PasswordEditor`; Konstanten: `STORED_SECRET`.

<!-- exports: dynamic_settings_widget.standalone.path_editor -->
**`dynamic_settings_widget.standalone.path_editor`** (standalone-file): Klassen: `PathEditor`; Funktionen: `check_path`.

<!-- exports: dynamic_settings_widget.standalone.protected_group_box -->
**`dynamic_settings_widget.standalone.protected_group_box`** (standalone-file): Klassen: `ProtectedGroupBox`.

<!-- exports: dynamic_settings_widget.standalone.server_connection_editor -->
**`dynamic_settings_widget.standalone.server_connection_editor`** (standalone-file): Klassen: `ConnectionInputError`, `ServerConnectionEditor`; Funktionen: `compose_url`.

<!-- exports: dynamic_settings_widget.standalone.slider_spin_box -->
**`dynamic_settings_widget.standalone.slider_spin_box`** (standalone-file): Klassen: `SliderSpinBox`.

<!-- exports: dynamic_settings_widget.standalone.sound_selection_widget -->
**`dynamic_settings_widget.standalone.sound_selection_widget`** (standalone-file): Klassen: `SoundSelectionWidget`.

<!-- exports: dynamic_settings_widget.standalone.status_label -->
**`dynamic_settings_widget.standalone.status_label`** (standalone-file): Klassen: `StatusLabel`.

<!-- exports: dynamic_settings_widget.standalone.switch_editor -->
**`dynamic_settings_widget.standalone.switch_editor`** (standalone-file): Klassen: `SwitchEditor`.

<!-- exports: dynamic_settings_widget.standalone.text_editor -->
**`dynamic_settings_widget.standalone.text_editor`** (standalone-file): Klassen: `TextEditor`.

<!-- exports: dynamic_settings_widget.core.parser -->
**`dynamic_settings_widget.core.parser`** (internal): Konstanten: `FORMAT`, `FORMAT_VERSION`, `UNSET`, `load_json`, `parse_document`.

<!-- exports: dynamic_settings_widget.ui.row -->
**`dynamic_settings_widget.ui.row`** (internal): Klassen: `SettingRow`; Konstanten: `DetailPopup`, `STATUS_STYLE`, `format_value`.

<!-- exports: dynamic_settings_widget.widgets.base -->
**`dynamic_settings_widget.widgets.base`** (internal): Klassen: `StatusLabel`, `ValueEditor`; Konstanten: `guard_wheel`.

<!-- exports: dynamic_settings_widget.widgets.bridge -->
**`dynamic_settings_widget.widgets.bridge`** (internal): Klassen: `CheckBoxEditor`, `ChoiceButtonsEditor`, `ColorEditor`, `DropdownEditor`, `EditableLabel`, `FloatSpinBox`, `FontEditor`, `FrameworkEditor`, `HotkeyEditor`, `IntSpinBox`, `MultiChoiceEditor`, `PasswordEditor`, `PathEditor`, `ServerConnectionEditor`, `SliderSpinBox`, `SoundSelectionWidget`, `SwitchEditor`, `TextEditor`.

<!-- exports: dynamic_settings_widget.standalone.exact_int_editor -->
**`dynamic_settings_widget.standalone.exact_int_editor`** (standalone-file): `ExactIntEditor`.

<!-- exports: dynamic_settings_widget.standalone.typed_list_editor -->
**`dynamic_settings_widget.standalone.typed_list_editor`** (standalone-file): `TypedListEditor`.

<!-- exports: dynamic_settings_widget.standalone.string_map_editor -->
**`dynamic_settings_widget.standalone.string_map_editor`** (standalone-file): `StringMapEditor`.

<!-- exports: dynamic_settings_widget.standalone.structure_viewer -->
**`dynamic_settings_widget.standalone.structure_viewer`** (standalone-file): `StructureViewer`.
