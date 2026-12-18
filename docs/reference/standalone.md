# Referenz: Standalone-Widgets

Jede Datei unter `dynamic_settings_widget.standalone` ist vollständig eigenständig: nur
Python-Standardbibliothek und PySide6, keine Importe aus dem übrigen Paket. Zum Übernehmen
genügt das Kopieren **einer** Datei. Die Dateien kennen weder Definitionen noch Sitzung
oder Adapter; sie verwalten einen typisierten Wert und melden Änderungen. Was mit dem Wert
geschieht, entscheidet die Anwendung.

Quelle: [standalone/](../../src/dynamic_settings_widget/standalone) · Tests:
`test_standalone.py`, `test_widgets.py` · Übernahme und Beispiele:
[EINZELWIDGETS.md](../EINZELWIDGETS.md), [WIDGETS.md](../WIDGETS.md).

**Gemeinsamer Vertrag.** `value()`/`set_value()` lesen und setzen den nativen Wert; `None`
bedeutet „nicht gesetzt“, ein falscher Typ führt zu `ValueError`. `value_changed` meldet
jede Änderung, `value_edited` nur Benutzereingaben. `configure(**optionen)` setzt
Dateioptionen, `options()` liest sie. `set_optional(bool)` und `set_read_only(bool)`
steuern Pflichtwert und Schreibschutz. `input_error()` und `input_error_changed` melden
Eingabeprobleme, `commit()` schließt eine angefangene Eingabe ab. `set_choices()` gibt es
bei Auswahl-Editoren.

## Dateiübersicht

<!-- ref: dynamic_settings_widget.standalone.FILES -->
### `FILES`

Stufe: stabil · Konstante · Quelle:
[standalone/__init__.py](../../src/dynamic_settings_widget/standalone/__init__.py) · Tests:
`test_standalone.py`

Mapping Dateiname → Tupel der öffentlichen Klassen. Es umfasst die 26 Einzeldateien und
dient Übersicht und Isolationstest; die Dateien selbst kennen dieses Mapping nicht.

<!-- ref: dynamic_settings_widget.standalone.text_editor.TextEditor -->
### `TextEditor(parent: QWidget | None=None, *, multiline: bool=False, lines: int=4, placeholder: str='')`

Stufe: stabil · Quelle:
[standalone/text_editor.py](../../src/dynamic_settings_widget/standalone/text_editor.py) · Tests:
`test_standalone.py`

Ein- oder mehrzeiliger Text. Bei `optional` bedeutet ein leeres Feld `None`.
Mitglieder: `value()`, `set_value(value)`, `text()`, `line_edit()`, `configure(**options)`,
`options()`, `set_optional(optional)`, `set_read_only(read_only)`, `input_error()`,
`commit()`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.editable_label.EditableLabel -->
### `EditableLabel(parent: QWidget | None=None, *, placeholder: str='— leer —')`

Stufe: stabil · Quelle:
[standalone/editable_label.py](../../src/dynamic_settings_widget/standalone/editable_label.py) ·
Tests: `test_standalone.py`

Beschriftung, die bei Bedarf zum Eingabefeld wird. Eingabe oder Fokuswechsel bestätigt,
Escape verwirft. Mitglieder: `value()`, `set_value(value)`, `text()`, `line_edit()`,
`start_editing()`, `finish_editing(accept=True)`, `is_editing()`, `configure(**options)`,
`options()`, `set_optional(optional)`, `set_read_only(read_only)`, `input_error()`,
`commit()`, `editing_started`, `editing_finished`, `value_changed`, `value_edited`,
`input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.password_editor.PasswordEditor -->
### `PasswordEditor(parent: QWidget | None=None, *, revealable: bool=True, placeholder: str='')`

Stufe: stabil · Quelle:
[standalone/password_editor.py](../../src/dynamic_settings_widget/standalone/password_editor.py) ·
Tests: `test_standalone.py`, `test_widgets.py`

Verdeckte Eingabe. `STORED` kennzeichnet einen hinterlegten, unbekannten Wert; der
Klartext ist nie lesbar. Mitglieder: `value()`, `set_value(value)`, `text()`,
`line_edit()`, `hide_text()`, `configure(**options)`, `options()`,
`set_optional(optional)`, `set_read_only(read_only)`, `input_error()`, `commit()`,
`STORED`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.password_editor.STORED_SECRET -->
### `STORED_SECRET`

Stufe: stabil · Konstante (`PasswordEditor.STORED`) · Quelle:
[standalone/password_editor.py](../../src/dynamic_settings_widget/standalone/password_editor.py)

Marke für „beim Adapter ist ein Geheimwert hinterlegt, Inhalt unbekannt“. Im Framework
entspricht sie `SECRET_SET`.

<!-- ref: dynamic_settings_widget.standalone.int_spin_box.IntSpinBox -->
### `IntSpinBox(parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/int_spin_box.py](../../src/dynamic_settings_widget/standalone/int_spin_box.py) ·
Tests: `test_standalone.py`

Ganzzahlen mit Grenzen, Schrittweite und Einheit. Werte außerhalb ±2⁵³ werden abgelehnt.
Mitglieder: `value()`, `set_value(value)`, `configure(**options)`, `options()`,
`set_range(minimum, maximum)`, `set_step(step)`, `set_unit(unit)`,
`set_precision(precision)`, `set_optional(optional)`, `set_read_only(read_only)`,
`minimum()`, `maximum()`, `step()`, `unit()`, `precision()`, `bounds()`, `integer`,
`display_text()`, `start_inline_edit()`, `is_inline_editing()`, `spin_box()`,
`input_error()`, `commit()`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.int_spin_box.MAX_SAFE_INT -->
### `MAX_SAFE_INT`

Stufe: stabil · Konstante (`2**53`) · Quelle:
[standalone/int_spin_box.py](../../src/dynamic_settings_widget/standalone/int_spin_box.py)

Obergrenze exakt darstellbarer Ganzzahlen; größere Beträge lehnt der Editor ab.

<!-- ref: dynamic_settings_widget.standalone.float_spin_box.FloatSpinBox -->
### `FloatSpinBox(parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/float_spin_box.py](../../src/dynamic_settings_widget/standalone/float_spin_box.py) ·
Tests: `test_standalone.py`

Dezimalzahlen mit Präzision, Grenzen, Schrittweite und Einheit. Punkt und Komma werden als
Dezimaltrennzeichen akzeptiert. Mitglieder: `value()`, `set_value(value)`,
`configure(**options)`, `options()`, `set_range(minimum, maximum)`, `set_step(step)`,
`set_unit(unit)`, `set_precision(precision)`, `set_optional(optional)`,
`set_read_only(read_only)`, `minimum()`, `maximum()`, `step()`, `unit()`, `precision()`,
`bounds()`, `display_text()`, `start_inline_edit()`, `is_inline_editing()`, `spin_box()`,
`input_error()`, `commit()`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `integer`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.slider_spin_box.SliderSpinBox -->
### `SliderSpinBox(parent: QWidget | None=None, *, integer: bool=False)`

Stufe: stabil · Quelle:
[standalone/slider_spin_box.py](../../src/dynamic_settings_widget/standalone/slider_spin_box.py) ·
Tests: `test_standalone.py`

Spinbox (oder kompakte Wertanzeige) und Slider, in beide Richtungen synchron. Der Slider
rastert, verändert aber nie einen gesetzten Wert. Mitglieder: `value()`, `set_value(value)`,
`configure(**options)`, `options()`, `set_range(minimum, maximum)`, `set_step(step)`,
`set_unit(unit)`, `set_precision(precision)`, `set_optional(optional)`,
`set_read_only(read_only)`, `minimum()`, `maximum()`, `step()`, `unit()`, `precision()`,
`bounds()`, `integer`, `display_text()`, `start_inline_edit()`, `is_inline_editing()`,
`spin_box()`, `slider()`, `input_error()`, `commit()`, `value_changed`, `value_edited`,
`input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.hotkey_editor.HotkeyEditor -->
### `HotkeyEditor(parent: QWidget | None=None, *, require_modifier: bool=True, suggestions: Iterable[str]=(), conflict_policy: str='error')`

Stufe: stabil · Quelle:
[standalone/hotkey_editor.py](../../src/dynamic_settings_widget/standalone/hotkey_editor.py) ·
Tests: `test_standalone.py`, `test_widgets.py`

Nimmt eine einzelne Tastenkombination direkt auf. `conflict_policy` ist `error` oder
`warn`; geprüft wird gegen bekannte Belegungen, nicht systemweit. Mitglieder:
`value()`, `set_value(value)`, `configure(**options)`, `options()`, `start_capture()`,
`stop_capture()`, `is_capturing()`, `suggest()`, `conflict(sequence=None)`,
`set_known_conflicts(known)`, `add_conflict_checker(checker)`, `set_optional(optional)`,
`set_read_only(read_only)`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_optional`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.hotkey_editor.normalize -->
### `normalize(sequence)`

Stufe: stabil · Funktion · Quelle:
[standalone/hotkey_editor.py](../../src/dynamic_settings_widget/standalone/hotkey_editor.py) ·
Tests: `test_standalone.py`

Kanonische Schreibweise einer einzelnen Tastenkombination. Wirft `ValueError`, wenn die
Eingabe keine gültige Kombination ist.

<!-- ref: dynamic_settings_widget.standalone.hotkey_editor.has_modifier -->
### `has_modifier(sequence)`

Stufe: stabil · Funktion · Quelle:
[standalone/hotkey_editor.py](../../src/dynamic_settings_widget/standalone/hotkey_editor.py)

`True`, wenn die Kombination Strg, Alt oder Win enthält; Umschalt allein zählt nicht.

<!-- ref: dynamic_settings_widget.standalone.check_box_editor.CheckBoxEditor -->
### `CheckBoxEditor(parent: QWidget | None=None, *, text: str='')`

Stufe: stabil · Quelle:
[standalone/check_box_editor.py](../../src/dynamic_settings_widget/standalone/check_box_editor.py) ·
Tests: `test_standalone.py`

Wahrheitswert als Checkbox mit drittem Zustand für `None`. Mitglieder: `value()`,
`set_value(value)`, `configure(**options)`, `options()`, `check_box()`,
`set_optional(optional)`, `set_read_only(read_only)`, `is_optional()`, `input_error()`,
`commit()`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.switch_editor.SwitchEditor -->
### `SwitchEditor(parent: QWidget | None=None, *, on_text: str='Ein', off_text: str='Aus')`

Stufe: stabil · Quelle:
[standalone/switch_editor.py](../../src/dynamic_settings_widget/standalone/switch_editor.py) ·
Tests: `test_standalone.py`

Wahrheitswert als Umschalter mit Zustandstext. Mitglieder: `value()`, `set_value(value)`,
`configure(**options)`, `options()`, `button()`, `set_optional(optional)`,
`set_read_only(read_only)`, `is_optional()`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.dropdown_editor.DropdownEditor -->
### `DropdownEditor(parent: QWidget | None=None, *, placeholder: str='Bitte auswählen')`

Stufe: stabil · Quelle:
[standalone/dropdown_editor.py](../../src/dynamic_settings_widget/standalone/dropdown_editor.py) ·
Tests: `test_standalone.py`

Auswahl aus beschrifteten Werten. Nicht mehr vorhandene Werte bleiben sichtbar.
Mitglieder: `value()`, `set_value(value)`, `set_choices(choices)`, `choices()`,
`configure(**options)`, `options()`, `combo_box()`, `set_optional(optional)`,
`set_read_only(read_only)`, `is_optional()`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.choice_buttons_editor.ChoiceButtonsEditor -->
### `ChoiceButtonsEditor(parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/choice_buttons_editor.py](../../src/dynamic_settings_widget/standalone/choice_buttons_editor.py) ·
Tests: `test_standalone.py`

Exklusive Auswahl über Schaltflächen. Mitglieder: `value()`, `set_value(value)`,
`set_choices(choices)`, `choices()`, `buttons()`, `configure(**options)`, `options()`,
`set_optional(optional)`, `set_read_only(read_only)`, `is_optional()`, `input_error()`,
`commit()`, `value_changed`, `value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.choice_buttons_editor.FlowLayout -->
### `FlowLayout(parent: QWidget | None=None, spacing: int=6)`

Stufe: stabil · Quelle:
[standalone/choice_buttons_editor.py](../../src/dynamic_settings_widget/standalone/choice_buttons_editor.py) ·
Tests: `test_standalone.py`

Ordnet Elemente nebeneinander an und bricht bei Platzmangel um. `count()` liefert die
Anzahl der verwalteten Elemente.

<!-- ref: dynamic_settings_widget.standalone.multi_choice_editor.MultiChoiceEditor -->
### `MultiChoiceEditor(parent: QWidget | None=None, *, lines: int=1, max_lines: int | None=None)`

Stufe: stabil · Quelle:
[standalone/multi_choice_editor.py](../../src/dynamic_settings_widget/standalone/multi_choice_editor.py) ·
Tests: `test_standalone.py`

Liste mehrerer auswählbarer Werte mit natürlicher Höhe. Mitglieder: `value()`,
`set_value(value)`, `set_choices(choices)`, `choices()`, `configure(**options)`,
`options()`, `list_widget()`, `visible_rows()`, `set_optional(optional)`,
`set_read_only(read_only)`, `is_optional()`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.color_editor.ColorEditor -->
### `ColorEditor(parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/color_editor.py](../../src/dynamic_settings_widget/standalone/color_editor.py) ·
Tests: `test_standalone.py`

Farbwert mit Vorschau und Auswahldialog. Format `#RRGGBB`, mit `alpha=True`
`#AARRGGBB`. Mitglieder: `value()`, `set_value(value)`, `configure(**options)`,
`options()`, `choose(current)`, `line_edit()`, `set_optional(optional)`,
`set_read_only(read_only)`, `is_optional()`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.font_editor.FontEditor -->
### `FontEditor(parent: QWidget | None=None, *, preview: str='AaBb 123 äöü')`

Stufe: stabil · Quelle:
[standalone/font_editor.py](../../src/dynamic_settings_widget/standalone/font_editor.py) ·
Tests: `test_standalone.py`

Auswahl installierter Schriftarten mit Vorschau und sichtbarer Standardschrift.
Mitglieder: `value()`, `set_value(value)`, `configure(**options)`, `options()`,
`combo_box()`, `families()`, `default_family()`, `shown_family()`,
`is_installed(family)`, `set_optional(optional)`, `set_read_only(read_only)`,
`is_optional()`, `input_error()`, `commit()`, `value_changed`, `value_edited`,
`input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.path_editor.PathEditor -->
### `PathEditor(parent: QWidget | None=None, *, mode: str='open', filter: str='', placeholder: str='')`

Stufe: stabil · Quelle:
[standalone/path_editor.py](../../src/dynamic_settings_widget/standalone/path_editor.py) ·
Tests: `test_standalone.py`

Pfadeingabe mit Auswahldialog und optionaler lokaler Prüfung (`check`: `none`, `warn`,
`require`). Öffnet und schreibt keine Dateien. Mitglieder: `value()`, `set_value(value)`,
`configure(**options)`, `options()`, `choose()`, `line_edit()`, `browse_button()`,
`check_result()`, `is_checking()`, `cancel_activity()`, `set_optional(optional)`,
`set_read_only(read_only)`, `is_optional()`, `input_error()`, `commit()`, `value_changed`,
`value_edited`, `input_error_changed`, `SHOW_OK`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.path_editor.check_path -->
### `check_path(path, mode)`

Stufe: stabil · Funktion · Quelle:
[standalone/path_editor.py](../../src/dynamic_settings_widget/standalone/path_editor.py)

Prüft einen lokalen Pfad für `mode` und liefert `(ergebnis, text)`. Das Ergebnis ist eine
der Stufen aus `SHOW_OK`; die Prüfung ist nur ein Hinweis, keine Sicherheitsgrenze.

<!-- ref: dynamic_settings_widget.standalone.sound_selection_widget.SoundSelectionWidget -->
### `SoundSelectionWidget(parent: QWidget | None=None, **options: Any)`

Stufe: stabil · Quelle:
[standalone/sound_selection_widget.py](../../src/dynamic_settings_widget/standalone/sound_selection_widget.py) ·
Tests: `test_standalone.py`, `test_sound_selection.py`

Wählt eine lokale Soundreferenz (`bundled:…`, `external:…` oder `None`) und spielt sie auf
ausdrückliche Anforderung vor. Mitglieder: `value()`, `set_value(value)`,
`configure(**options)`, `options()`, `set_constraints(*, optional)`,
`set_optional(optional)`, `set_read_only(read_only)`, `is_optional()`, `input_error()`,
`commit()`, `refresh_sounds()`, `play()`, `stop()`, `combo_box`, `play_button`,
`value_changed`, `value_edited`, `input_error_changed`.

Optionen und Vorschauverhalten: [WIDGETS.md](../WIDGETS.md#soundauswahl).

Weitere Mitglieder: `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.server_connection_editor.ServerConnectionEditor -->
### `ServerConnectionEditor(parent: QWidget | None=None, *, schemes: Iterable[str]=('http', 'https'), default_scheme: str | None=None, endpoints: Iterable[Any]=(), allow_path: bool=False, placeholder: str='server.example:8080')`

Stufe: stabil · Quelle:
[standalone/server_connection_editor.py](../../src/dynamic_settings_widget/standalone/server_connection_editor.py) ·
Tests: `test_standalone.py`, `test_http.py`

Allgemeines Verbindungswidget für `{address, endpoint}`. Mitglieder: `value()`,
`set_value(value)`, `configure(**options)`, `options()`, `set_choices(choices)`,
`choices()`, `url()`, `commit()`, `set_busy(kind, message="")`, `show_result(ok, message)`,
`result_text()`, `set_optional(optional)`, `set_read_only(read_only)`, `is_optional()`,
`input_error()`, `test_requested`, `apply_requested`, `value_changed`, `value_edited`,
`input_error_changed`.

Weitere Mitglieder: `OPTIONS`, `is_read_only`.

<!-- ref: dynamic_settings_widget.standalone.server_connection_editor.compose_url -->
### `compose_url(address, endpoint, *, schemes=("http", "https"), default_scheme=None, allow_path=False)`

Stufe: stabil · Funktion · Quelle:
[standalone/server_connection_editor.py](../../src/dynamic_settings_widget/standalone/server_connection_editor.py) ·
Tests: `test_http.py`

Setzt Adresse und Endpunkt zu einer URL zusammen. `schemes` begrenzt erlaubte Schemata,
`default_scheme` setzt das Schema ohne Angabe, `allow_path` erlaubt einen Pfad in der
Adresse. Wirft `ConnectionInputError` mit verständlichem Text, wenn die Eingabe ungültig
ist.

<!-- ref: dynamic_settings_widget.standalone.server_connection_editor.ConnectionInputError -->
### `ConnectionInputError`

Stufe: stabil · Ausnahme (`ValueError`) · Quelle:
[standalone/server_connection_editor.py](../../src/dynamic_settings_widget/standalone/server_connection_editor.py)

Beschreibt eine fehlerhafte Verbindungseingabe (Schema, Adresse, Port oder Pfad).

<!-- ref: dynamic_settings_widget.standalone.action_button.ActionButton -->
### `ActionButton(text: str='Ausführen', parent: QWidget | None=None, *, show_result: bool=True, primary: bool=False)`

Stufe: stabil · Quelle:
[standalone/action_button.py](../../src/dynamic_settings_widget/standalone/action_button.py) ·
Tests: `test_standalone.py`

Schaltfläche mit Busy-Zustand und Ergebnisanzeige. Mitglieder: `triggered`, `set_busy(busy, message="Läuft …")`,
`is_busy()`, `set_allowed(allowed)`, `show_result(ok, message)`, `clear_result()`,
`result_text()`, `button()`.

<!-- ref: dynamic_settings_widget.standalone.info_label.InfoLabel -->
### `InfoLabel(text: str='', parent: QWidget | None=None, *, style: str='plain', word_wrap: bool=True)`

Stufe: stabil · Quelle:
[standalone/info_label.py](../../src/dynamic_settings_widget/standalone/info_label.py) · Tests:
`test_standalone.py`

Hinweis-, Status- oder Ergebnisanzeige. `style` ist `plain`, `info`, `success`, `warning`
oder `error`. Mitglieder: `set_text(text, style=None)`, `text()`, `style_name()`.

<!-- ref: dynamic_settings_widget.standalone.status_label.StatusLabel -->
### `StatusLabel(parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/status_label.py](../../src/dynamic_settings_widget/standalone/status_label.py) ·
Tests: `test_standalone.py`

Öffentliche Statusanzeige mit Symbol und Farbe. Mitglieder:
`show_message(text, role="plain")`, `role()`, `SYMBOLS`.

<!-- ref: dynamic_settings_widget.standalone.auth_widget.AuthWidget -->
### `AuthWidget(fields: Iterable[Any]=(('key', 'Schlüssel', True),), parent: QWidget | None=None)`

Stufe: stabil · Quelle:
[standalone/auth_widget.py](../../src/dynamic_settings_widget/standalone/auth_widget.py) · Tests:
`test_standalone.py`, `test_widgets.py`

Verdeckte Zugangsdaten, Prüfaktion und Sperrstatus. `fields` sind
`(name, label, secret)`-Tupel. Mitglieder: `credentials()`, `input(name)`, `request()`,
`clear()`, `set_state(state, message="")`, `state()`, `status_text()`,
`set_allowed(allowed)`, `auth_requested`, `lock_requested`, `credentials_edited`,
`STATES`. Nach dem Absenden werden Geheimfelder geleert; `set_state` kennt `locked`,
`checking`, `granted` und `failed`.

<!-- ref: dynamic_settings_widget.standalone.protected_group_box.ProtectedGroupBox -->
### `ProtectedGroupBox(title: str='', parent: QWidget | None=None, *, locked_display: str='disabled')`

Stufe: stabil · Quelle:
[standalone/protected_group_box.py](../../src/dynamic_settings_widget/standalone/protected_group_box.py) ·
Tests: `test_standalone.py`

Gruppe mit Kopfbereich und sperrbarem Inhalt. `locked_display` ist `disabled`, `hidden`
oder `none`. Mitglieder: `add_widget(widget)`, `content()`, `group_title()`,
`set_group_title(title)`, `set_description(text)`, `set_header_widget(widget)`,
`set_content_widget(widget)`, `set_summary(text)`, `set_locked(locked, reason="")`,
`is_locked()`, `set_locked_display(display)`, `locked_display()`,
`set_locked_hint(text)`, `hint_text()`, `lock_changed`, `DISPLAYS`.

Die Gruppe ist nur Darstellung. Schreibrechte müssen dort geprüft werden, wo Daten
tatsächlich geändert werden.

<!-- ref: dynamic_settings_widget.standalone.exact_int_editor.ExactIntEditor -->
### `ExactIntEditor(parent=None)`

Dezimale Texteingabe. `line_edit` und `unit_label` sind die Qt-Felder.

`value()` und `set_value(value)` lesen oder setzen typisierte Werte.
`value_changed` meldet Änderungen. `value_edited` kommt nur von der
Benutzereingabe. `configure(**options)`, `options()`, `set_constraints(**options)`
und `constraints()` konfigurieren oder lesen lokale Grenzen.
`set_optional(optional)` und `is_optional()` steuern Nullwerte.
`set_read_only(read_only)` und `is_read_only()` steuern den Zugriff.
`set_choices(choices)` akzeptiert eine Auswahlliste gemäß dem Editorvertrag.
`set_unknown()` und `is_unknown()` führen den unbekannten Zustand.
`commit()` schließt angefangene Eingaben ab. `has_uncommitted_input()`,
`input_pending_changed`, `input_error()` und `input_error_changed` melden
offene Eingaben und Fehler. Die Strukturansicht bleibt immer lesend.

<!-- ref: dynamic_settings_widget.standalone.typed_list_editor.TypedListEditor -->
### `TypedListEditor(parent=None, *, item_type="string")`

Geordnete typisierte Eingaben. `item_type` bestimmt den Typ. `up_button` und `down_button` ändern die Reihenfolge.
`table` enthält die Eingabezellen, `add_button`, `remove_button`, `empty_button` und
`null_button` ändern Zeilen oder den Leerzustand.


`value()` und `set_value(value)` lesen oder setzen typisierte Werte.
`value_changed` meldet Änderungen. `value_edited` kommt nur von der
Benutzereingabe. `configure(**options)`, `options()`, `set_constraints(**options)`
und `constraints()` konfigurieren oder lesen lokale Grenzen.
`set_optional(optional)` und `is_optional()` steuern Nullwerte.
`set_read_only(read_only)` und `is_read_only()` steuern den Zugriff.
`set_choices(choices)` akzeptiert eine Auswahlliste gemäß dem Editorvertrag.
`set_unknown()` und `is_unknown()` führen den unbekannten Zustand.
`commit()` schließt angefangene Eingaben ab. `has_uncommitted_input()`,
`input_pending_changed`, `input_error()` und `input_error_changed` melden
offene Eingaben und Fehler. Die Strukturansicht bleibt immer lesend.

<!-- ref: dynamic_settings_widget.standalone.string_map_editor.StringMapEditor -->
### `StringMapEditor(parent=None)`

Textzuordnungen mit eindeutigem Schlüssel je Zeile.
`table` enthält die Eingabezellen, `add_button`, `remove_button`, `empty_button` und
`null_button` ändern Zeilen oder den Leerzustand.


`value()` und `set_value(value)` lesen oder setzen typisierte Werte.
`value_changed` meldet Änderungen. `value_edited` kommt nur von der
Benutzereingabe. `configure(**options)`, `options()`, `set_constraints(**options)`
und `constraints()` konfigurieren oder lesen lokale Grenzen.
`set_optional(optional)` und `is_optional()` steuern Nullwerte.
`set_read_only(read_only)` und `is_read_only()` steuern den Zugriff.
`set_choices(choices)` akzeptiert eine Auswahlliste gemäß dem Editorvertrag.
`set_unknown()` und `is_unknown()` führen den unbekannten Zustand.
`commit()` schließt angefangene Eingaben ab. `has_uncommitted_input()`,
`input_pending_changed`, `input_error()` und `input_error_changed` melden
offene Eingaben und Fehler. Die Strukturansicht bleibt immer lesend.

<!-- ref: dynamic_settings_widget.standalone.structure_viewer.StructureViewer -->
### `StructureViewer(parent=None, *, object_list=False)`

Durchgängig lesende JSON-Darstellung in `text_view`. `object_list` wählt eine Liste aus Objekten.

`value()` und `set_value(value)` lesen oder setzen typisierte Werte.
`value_changed` meldet Änderungen. `value_edited` kommt nur von der
Benutzereingabe. `configure(**options)`, `options()`, `set_constraints(**options)`
und `constraints()` konfigurieren oder lesen lokale Grenzen.
`set_optional(optional)` und `is_optional()` steuern Nullwerte.
`set_read_only(read_only)` und `is_read_only()` steuern den Zugriff.
`set_choices(choices)` akzeptiert eine Auswahlliste gemäß dem Editorvertrag.
`set_unknown()` und `is_unknown()` führen den unbekannten Zustand.
`commit()` schließt angefangene Eingaben ab. `has_uncommitted_input()`,
`input_pending_changed`, `input_error()` und `input_error_changed` melden
offene Eingaben und Fehler. Die Strukturansicht bleibt immer lesend.
