# Referenz: Widgets und Editoren

Die Widgets gibt es in zwei Schichten:

1. **Autarke Einzeldateien** unter `dynamic_settings_widget.standalone` – je eine Datei ohne
   Importe aus dem übrigen Paket, direkt in fremde Projekte kopierbar. Sie sind in
   [Standalone-Widgets](standalone.md) dokumentiert.
2. **Framework-Bridge** unter `dynamic_settings_widget.widgets` – dünne Unterklassen, die
   `Constraints`, `Option` und `SECRET_SET` an der Grenze übersetzen. Die fachliche
   Prüfung bleibt in der Sitzung.

Quelle: [widgets/](../../src/dynamic_settings_widget/widgets) · Tests: `test_widgets.py`,
`test_standalone.py`, `test_render.py` · Vertrag:
[Editorvertrag 1.0](../EDITOR_VERTRAG.md) · Leitfaden:
[Erweiterungspunkte](../developer-guide/erweiterung.md).

## Basisklasse

<!-- ref: dynamic_settings_widget.widgets.base.ValueEditor -->
### `ValueEditor(parent=None)`

Stufe: stabil · `QWidget` · Quelle:
[widgets/base.py](../../src/dynamic_settings_widget/widgets/base.py) · Tests: `test_widgets.py`,
`test_render.py`

Optionale Implementierungshilfe für den Editorvertrag. Eigene Editoren müssen nicht davon
erben; das Framework prüft den Vertrag strukturell. Unterklassen implementieren `value()`
und `_apply_value()` und rufen bei Benutzereingaben `_user_changed()` auf.

| Mitglied | Bedeutung |
|---|---|
| `value()` / `set_value(value)` | nativen Wert lesen bzw. programmatisch setzen |
| `value_changed` / `value_edited` | Wertänderung bzw. ausschließlich Benutzeränderung |
| `constraints()` / `set_constraints(constraints)` | wirksame Grenzen lesen bzw. übernehmen |
| `set_choices(choices)` | dynamische `Option`-Folge übernehmen |
| `set_read_only(read_only)` / `is_read_only()` | Schreibschutz |
| `input_error()` / `input_error_changed` | Eingabefehler und dessen Signal |
| `commit()` | angefangene Texteingabe abschließen |

`set_value()` löst `value_changed`, aber nie `value_edited` aus. `set_read_only()` sperrt
alle mutierenden UI-Wege; programmatisches Setzen bleibt möglich. `input_error()` liefert
den leeren Text, wenn die Eingabe darstellbar ist.

## Bridge

<!-- ref: dynamic_settings_widget.widgets.bridge.FrameworkEditor -->
### `FrameworkEditor`

Stufe: intern (`dynamic_settings_widget.widgets.bridge`) · Mischklasse · Quelle:
[widgets/bridge.py](../../src/dynamic_settings_widget/widgets/bridge.py)

Mischklasse für die Einzelwidgets: ergänzt `set_constraints(constraints)` und
`constraints()` sowie `set_choices(choices)` mit Framework-Typen. `CONSTRAINT_OPTIONS`
nennt die Grenzfelder, die das jeweilige Widget über `configure()` versteht. Die
Einzeldatei bleibt unverändert; die Bridge übersetzt nur.

Die folgenden Klassen sind alle **intern** (`dynamic_settings_widget.widgets.bridge`), werden
aber über `dynamic_settings_widget.widgets` exportiert. Jede ist eine Unterklasse der gleichnamigen
Einzeldatei und ergänzt ausschließlich die Framework-Übersetzung.

<!-- ref: dynamic_settings_widget.widgets.bridge.TextEditor -->
### `TextEditor` (Bridge)

Stufe: intern · Datentyp `string`. Ein- oder mehrzeilig; Optionen `placeholder`,
`multiline`, `lines`. `commit()` schließt eine offene Texteingabe ab, `set_value()` nimmt
`None` für „nicht gesetzt“.

<!-- ref: dynamic_settings_widget.widgets.bridge.EditableLabel -->
### `EditableLabel` (Bridge)

Stufe: intern · Datentyp `string`. Beschriftung, die bei Aktivierung zum Eingabefeld wird.
`has_uncommitted_input` meldet eine noch nicht bestätigte Bearbeitung; `commit()` schließt
sie ab.

<!-- ref: dynamic_settings_widget.widgets.bridge.PasswordEditor -->
### `PasswordEditor` (Bridge)

Stufe: intern · Datentyp `secret`. `STORED` entspricht `SECRET_SET` und kennzeichnet einen
hinterlegten, unbekannten Wert. `set_value(value)` übersetzt `SECRET_SET`/`SecretValue` in
die Darstellung der Einzeldatei; `cancel_activity()` beendet eine offene Aufdeckung.

<!-- ref: dynamic_settings_widget.widgets.bridge.IntSpinBox -->
### `IntSpinBox(*args, **kwargs)` (Bridge)

Stufe: intern · Datentyp `int`. `CONSTRAINT_OPTIONS` bildet `min`, `max`, `step`, `unit`
und `inline_edit` auf `configure()` ab. `commit()`, `input_error()` und `set_value()`
sichern die exakte Ganzzahlbehandlung bis ±2⁵³.

`set_constraints(constraints)` übernimmt die fachlichen Grenzen und schützt Qt vor nicht darstellbaren Bereichen.

<!-- ref: dynamic_settings_widget.widgets.bridge.FloatSpinBox -->
### `FloatSpinBox(*args, **kwargs)` (Bridge)

Stufe: intern · Datentyp `float`. Wie `IntSpinBox`, zusätzlich `precision`.
`CONSTRAINT_OPTIONS` enthält die übersetzten Grenzfelder; `commit()`, `input_error()` und
`set_value()` behandeln Dezimaltrennzeichen und ungültige Eingaben.

`set_constraints(constraints)` übernimmt die fachlichen Grenzen und schützt Qt vor nicht darstellbaren Bereichen.

<!-- ref: dynamic_settings_widget.widgets.bridge.SliderSpinBox -->
### `SliderSpinBox(*args, **kwargs)` (Bridge)

Stufe: intern · Datentypen `int`, `float`. `CONSTRAINT_OPTIONS` ergänzt
`value_position`. `commit()`, `input_error()` und `set_value()` halten Slider und
Spinbox synchron, ohne einen gesetzten Wert zu verändern.

`set_constraints(constraints)` übernimmt die fachlichen Grenzen und schützt Qt vor nicht darstellbaren Bereichen.

<!-- ref: dynamic_settings_widget.widgets.bridge.HotkeyEditor -->
### `HotkeyEditor` (Bridge)

Stufe: intern · Datentyp `hotkey`. Übersetzt `suggestions`, `reserved` und
`conflict_policy`; `cancel_activity()` beendet eine laufende Aufnahme. Die Konfliktprüfung
gegen andere Einstellungen macht die Sitzung.

<!-- ref: dynamic_settings_widget.widgets.bridge.CheckBoxEditor -->
### `CheckBoxEditor` (Bridge)

Stufe: intern · Datentyp `bool`. Option `text`; dritter Zustand für `None`, wenn
`optional` gilt.

<!-- ref: dynamic_settings_widget.widgets.bridge.SwitchEditor -->
### `SwitchEditor` (Bridge)

Stufe: intern · Datentyp `bool`. Optionen `on_text`, `off_text`; dritter Zustand für
`None`, wenn `optional` gilt.

<!-- ref: dynamic_settings_widget.widgets.bridge.DropdownEditor -->
### `DropdownEditor` (Bridge)

Stufe: intern · Datentyp `choice`. Option `placeholder`; `set_choices()` reicht die
`Option`-Objekte weiter. Nicht mehr vorhandene Werte bleiben sichtbar.

<!-- ref: dynamic_settings_widget.widgets.bridge.ChoiceButtonsEditor -->
### `ChoiceButtonsEditor` (Bridge)

Stufe: intern · Datentyp `choice`. Exklusive Auswahl über Schaltflächen;
`set_choices()` übernimmt die Optionen.

<!-- ref: dynamic_settings_widget.widgets.bridge.MultiChoiceEditor -->
### `MultiChoiceEditor` (Bridge)

Stufe: intern · Datentyp `multi_choice`. Optionen `lines`, `max_lines`;
`set_choices()` übernimmt die Optionsliste.

<!-- ref: dynamic_settings_widget.widgets.bridge.ColorEditor -->
### `ColorEditor` (Bridge)

Stufe: intern · Datentyp `color`. `CONSTRAINT_OPTIONS` bildet `alpha` ab; Wertformat
`#RRGGBB` bzw. `#AARRGGBB`.

<!-- ref: dynamic_settings_widget.widgets.bridge.FontEditor -->
### `FontEditor` (Bridge)

Stufe: intern · Datentyp `font`. Optionen `preview`, `inherit_text`; die Standardschrift
bleibt sichtbar.

<!-- ref: dynamic_settings_widget.widgets.bridge.PathEditor -->
### `PathEditor` (Bridge)

Stufe: intern · Datentyp `path`. Übersetzt `mode`, `filter`, `placeholder`, `start_dir`
und `check`. Die Prüfung öffnet und schreibt keine Dateien.

<!-- ref: dynamic_settings_widget.widgets.bridge.SoundSelectionWidget -->
### `SoundSelectionWidget` (Bridge)

Stufe: intern · Datentyp `string`. `configure(**options)` reicht alle Soundoptionen weiter,
`set_value()` und `value()` bilden die Referenz (`bundled:…`, `external:…`, `None`) ab.
Die Framework-Grenzen bestimmen `allow_none`.

<!-- ref: dynamic_settings_widget.widgets.bridge.ServerConnectionEditor -->
### `ServerConnectionEditor` (Bridge)

Stufe: intern · Datentyp `connection`. Übersetzt `schemes`, `default_scheme`,
`endpoints`, `allow_path` und `placeholder`; `cancel_activity()` beendet eine laufende
Prüfung. `test_requested` und `apply_requested` bleiben Signale der Einzeldatei.

## Interne Exporte der Widget-Basismodule

Keine zugesicherte API, aber in den Exportlisten der Implementierungsmodule enthalten:

`dynamic_settings_widget.widgets.base`: `ValueEditor` (siehe oben), `StatusLabel` (Basis der
Statuszeile) und `guard_wheel` (verhindert unbeabsichtigtes Ändern per Mausrad).
`dynamic_settings_widget.widgets.bridge`: die oben genannten Bridge-Klassen; ihre Namen sind mit
den Einzeldateien identisch.

<!-- ref: dynamic_settings_widget.widgets.bridge.ExactIntEditor -->
### `ExactIntEditor` (Bridge)

Verwendet die gleichnamige autarke Einzeldatei.
`CONSTRAINT_OPTIONS` übersetzt die anwendbaren Framework-Grenzen.

<!-- ref: dynamic_settings_widget.widgets.bridge.TypedListEditor -->
### `TypedListEditor` (Bridge)

Verwendet die gleichnamige autarke Einzeldatei.
`CONSTRAINT_OPTIONS` übersetzt die anwendbaren Framework-Grenzen.

<!-- ref: dynamic_settings_widget.widgets.bridge.StringMapEditor -->
### `StringMapEditor` (Bridge)

Verwendet die gleichnamige autarke Einzeldatei.
`CONSTRAINT_OPTIONS` übersetzt die anwendbaren Framework-Grenzen.

<!-- ref: dynamic_settings_widget.widgets.bridge.StructureViewer -->
### `StructureViewer` (Bridge)

Verwendet die gleichnamige autarke Einzeldatei.
Die Bridge reicht die Einstellung für optionale Werte an die Leseansicht weiter.
