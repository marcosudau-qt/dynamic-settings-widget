# Typenkatalog – Dynamic Settings Widget

Stand 27.11.2026. Abgeglichen mit `core/datatypes.py`, `core/registry.py`, `ui/builders.py` und `standalone/`.

## 1. Schnellübersicht

12 eingebaute Datentypen, 17 Editor-Typen, 7 Container-Typen und 4 weitere deklarative Elementtypen (11 eingebaute Elementtypen insgesamt). Die 17 Editoren und 5 weiteren UI-Komponenten ergeben 22 autarke Einzeldateien. Benutzerdefinierte Erweiterungen kommen hinzu. Bei fehlendem `widget` wird der Standardeditor des Datentyps verwendet. [Autarke Einzeldateien](EINZELWIDGETS.md)

| Datentyp | Wert | Standardeditor | Alternative |
|---|---|---|---|
| bool | true/false | checkbox | switch |
| int | exakte Ganzzahl | int_spin | slider_spin, exact_int |
| float | endliche Zahl | float_spin | slider_spin |
| string | Text | text | editable_label, sound_selection |
| secret | verdeckter Text | password | – |
| color | #RRGGBB, optional #AARRGGBB | color | – |
| font | Schriftname | font | – |
| path | Pfad | path | – |
| hotkey | einzelne Tastenkombination | hotkey | – |
| choice | skalarer Auswahlwert | dropdown | choice_buttons |
| multi_choice | Liste eindeutiger skalarer Werte | multi_choice | – |
| connection | Objekt mit address und endpoint | server_connection | – |

`optional: true` erlaubt null; UNSET ist intern davon getrennt. Der Datentypenkatalog ist in dieser Fassung fest eingebaut; eigene Widgets können vorhandene Datentypen verwenden, eine öffentliche Datentyp-Registry für neue beliebige Typen existiert nicht.

## 2. Editor-Katalog

| JSON-Widget | Python-Klasse (dynamic_settings_widget.widgets) / Einzeldatei | Eigenschaften / Optionen |
|---|---|---|
| text | TextEditor / `text_editor.py` | multiline, lines, placeholder |
| editable_label | EditableLabel / `editable_label.py` | placeholder; Bestätigung per Eingabe/Fokuswechsel, Esc verwirft |
| password | PasswordEditor / `password_editor.py` | revealable, placeholder; SecretValue/SECRET_SET |
| int_spin | IntSpinBox / `int_spin_box.py` | min, max, step, unit; inline_edit |
| float_spin | FloatSpinBox / `float_spin_box.py` | min, max, step, precision, unit; inline_edit |
| slider_spin | SliderSpinBox / `slider_spin_box.py` | Integer/Float; min, max, step, precision (Float), unit; inline_edit, value_position (right/left) |
| hotkey | HotkeyEditor / `hotkey_editor.py` | require_modifier, suggestions, reserved, conflicts_from, conflict_policy; Icon-Knöpfe Aufnahme, Vorschlag, Löschen |
| checkbox | CheckBoxEditor | text; bool |
| switch | SwitchEditor | on_text, off_text; bool |
| dropdown | DropdownEditor | placeholder; choices/choices_from |
| choice_buttons | ChoiceButtonsEditor | choices/choices_from |
| multi_choice | MultiChoiceEditor / `multi_choice_editor.py` | lines (Mindesthöhe), max_lines (Begrenzung), choices/choices_from, min_items, max_items; natürliche Höhe |
| color | ColorEditor | alpha; Farbvorschau |
| font | FontEditor / `font_editor.py` | preview, inherit_text; Standardschrift aus default/Anwendung/System |
| path | PathEditor / `path_editor.py` | mode (open/save/directory), filter, placeholder, start_dir, check (none/warn/require) |
| sound_selection | SoundSelectionWidget / `sound_selection_widget.py` | String-Referenz, lokale Quellen, optionales Play/Stop, `auto_play`, `volume` und `refresh_sounds()` |
| server_connection | ServerConnectionEditor | schemes, default_scheme, endpoints, allow_path, placeholder; actions.test/actions.apply |

Gemeinsame API: `value()`, `set_value(v)`, `value_changed`, `value_edited`, `set_constraints()`, `set_choices()`, `set_read_only()`, `input_error()`, `commit()`. Siehe [WIDGETS.md](WIDGETS.md). Editoroptionen stehen unter `options`, allgemeine Constraints direkt an der Einstellung. Hotkey-Konfliktprüfung ist keine globale OS-Registrierung.

### Additive Typen und Registrierungen

| Datentyp | Registrierter Editor | Darstellung |
|---|---|---|
| `string_list`, `int_list`, `float_list` | `typed_list` | Geordnete Liste mit Hinzufügen, Bearbeiten, Entfernen und Verschieben |
| `string_map` | `string_map` | Textschlüssel und Textwert je Zeile, eindeutige Schlüssel |
| `object`, `object_list` | `structure_view` | Kopierbare, schreibgeschützte JSON-Ansicht |
| `int` | `exact_int` | Dezimale Texteingabe für exakte Ganzzahlen, auch signed 64 Bit |

`int_spin` bleibt die Standardwahl für `int`. Die zulässigen Fachwerte und die
Darstellungsgrenzen der konkreten Editorwahl werden getrennt geprüft.
Die neuen Regeln und Zahlenbereiche stehen im [Definitionsformat](DEFINITIONSFORMAT.md).

## 3. Container und andere Elemente

| JSON-Typ | Klasse | Einsatz |
|---|---|---|
| tabs | TabsContainer | position: top/bottom/left/right |
| page | PageContainer | scroll, spacing; Registerseite |
| group | GroupContainer | beschriftete Gruppe |
| protected_group | ProtectedGroupContainer | auth, spacing; vererbbare Sperre |
| collapsible | CollapsibleContainer | expanded, spacing |
| hbox | HBoxContainer | horizontal, bei Platzmangel umbrochen |
| vbox | VBoxContainer | vertikal |
| setting | SettingRow | gebundener Wert mit Status, Details, Editor |
| action | ActionElement / ActionButton | registrierte Aktion, Rückmeldung, optional confirm |
| info | InfoElement / InfoLabel | Text, Wert, Adapterstatus, Aktionsergebnis |
| auth | AuthPanel / AuthWidget | Authentifizierung außerhalb einer Protected Groupbox |

Weitere einzeln nutzbare Bausteine (je eigene Datei): StatusLabel, ActionButton, InfoLabel, AuthWidget, ProtectedGroupBox; FlowLayout in `choice_buttons_editor.py`. Erweiterung über register_widget, register_container, register_element. Eigene Seiten lassen sich damit bereitstellen (z. B. Transkriptverlauf); es gibt keine fertige Voice-STT-Verlaufsseite.

## 4. Zustände, Bindungen und Optionen

- Datenelement: `id` stabil; `name` Pfadsegment; `bind` Adapter/Schlüssel; `datatype` und optional `widget`.
- Layoutpfade unabhängig von Anzeigenamen. Override-Operationen update, add, move, hide, show; mehrere Overrides atomar, per DYNAMIC_SETTINGS_OVERRIDE oder explizitem Parameter.
- Bedingungen: all, any, not; equals, not_equals, in, not_in, gt, gte, lt, lte, contains, truthy, is_set; Zugriff auf draft/requested/effective, Adapterstatus, Berechtigung.
- Apply-Modi: manual, immediate, explicit; effect beschreibt Wirksamkeitszeitpunkt, tatsächliche Wirksamkeit kommt vom Adapter.
- Status: loading, clean, modified, submitting, pending, invalid, rejected, conflict, unknown, unavailable. Gesperrt/read-only zusätzlich als Access-Zustand.
- WriteStatus: APPLIED, PENDING, REJECTED, DENIED, CONFLICT, FAILED, UNKNOWN.
- Auth-Modi credentials/external; locked_display disabled/hidden/read_only.
- Adapter liefert Metadaten, dynamische Optionen, Werte und Aktionen; catch_all kann zusätzliche Parameter generieren.
- Nur explizit als writable deklarierte Parameter sind bearbeitbar.

## 5. Minimales Beispiel

```json
{
  "id": "overlay.opacity",
  "type": "setting",
  "label": "Deckkraft",
  "datatype": "float",
  "widget": "slider_spin",
  "bind": {"adapter": "app", "key": "overlay.opacity"},
  "min": 0, "max": 1, "step": 0.05, "precision": 2
}
```

Das Beispiel ist ein Elementfragment, kein vollständiges Dokument. Vollständiges Schema und Beispiele: [DEFINITIONSFORMAT.md](DEFINITIONSFORMAT.md), [ERWEITERN.md](ERWEITERN.md), [TestLab](TESTLAB.md). Die verbindlichen Signaturen und Formate stehen in der [Referenz](reference/index.md)..
