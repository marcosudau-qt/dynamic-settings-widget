# Autarke Einzelwidgets – eine Datei kopieren, fertig

Jedes wiederverwendbare Widget liegt als **eine vollständige Python-Datei** in
[`src/dynamic_settings_widget/standalone/`](../src/dynamic_settings_widget/standalone). Eine Datei setzt
nur die Python-Standardbibliothek (≥ 3.11) und PySide6 (Essentials genügt) voraus. Sie
importiert keine andere Projektdatei und kennt weder Definitionen noch Sitzung oder
Adapter. Symbole kommen aus Qt oder eingebetteten SVGs, Farben aus der Palette.
Für den Soundkatalog werden die von der Anwendung angegebenen Ordner eingelesen.

Das Framework verwendet **genau diese Dateien**: `dynamic_settings_widget.widgets.SliderSpinBox`
ist eine schlanke Unterklasse von `standalone/slider_spin_box.py:SliderSpinBox`, die nur
Framework-Typen übersetzt (siehe [Abgrenzung](#abgrenzung-widget-oder-orchestrierung)).
Es gibt keine zweite Implementierung.

## In ein fremdes Projekt übernehmen

1. Die gewünschte Datei kopieren, z. B. `slider_spin_box.py` → `mein_projekt/ui/slider_spin_box.py`.
2. Sicherstellen, dass `PySide6` (oder `PySide6-Essentials`) installiert ist.
3. Importieren und benutzen: `from ui.slider_spin_box import SliderSpinBox`.

Mehr ist nicht nötig – insbesondere kein installiertes `dynamic_settings_widget`. Zum schnellen
Ansehen hat jede Datei eine kleine Demo: `python slider_spin_box.py`.

Ein lauffähiges Beispiel, das mehrere Einzeldateien aus einem Ordner lädt und jeden Import
von `dynamic_settings_widget` verweigert: [einzelwidget_ohne_paket.py](../examples/einzelwidget_ohne_paket.py).
Eine Einführung mit beiden Wegen (Einzeldatei und installiertes Paket) steht im
[Benutzerhandbuch](user-guide/einzelwidgets.md).

Was in mehreren Dateien gebraucht wird (Wertbasis, Statustext, Symbol-Hilfe, Mausrad-Schutz,
Auswahloptionen, Zahlenkern), steht bewusst als kleiner, markierter Block in jeder Datei.
Ein Test stellt sicher, dass diese Kopien identisch bleiben. Wer eine Datei anpasst, ändert
nur diese Datei.

## Übersicht

| Widget | Einzeldatei | Import | Konfiguration (`configure`) | Abhängigkeiten | Framework-Typ |
|---|---|---|---|---|---|
| TextEditor | `text_editor.py` | `from text_editor import TextEditor` | `optional`, `placeholder`; Konstruktor `multiline`, `lines` | stdlib, PySide6 | `text` |
| EditableLabel | `editable_label.py` | `from editable_label import EditableLabel` | `optional`, `placeholder`, `commit_on_focus_out` | stdlib, PySide6 (inkl. QtSvg) | `editable_label` |
| PasswordEditor | `password_editor.py` | `from password_editor import PasswordEditor` | `optional`, `placeholder`, `revealable` | stdlib, PySide6 (inkl. QtSvg) | `password` |
| IntSpinBox | `int_spin_box.py` | `from int_spin_box import IntSpinBox` | `optional`, `minimum`, `maximum`, `step`, `unit`, `inline_edit` | stdlib, PySide6 | `int_spin` |
| FloatSpinBox | `float_spin_box.py` | `from float_spin_box import FloatSpinBox` | wie IntSpinBox, zusätzlich `precision` | stdlib, PySide6 | `float_spin` |
| SliderSpinBox | `slider_spin_box.py` | `from slider_spin_box import SliderSpinBox` | wie FloatSpinBox, zusätzlich `value_position`; Konstruktor `integer` | stdlib, PySide6 | `slider_spin` |
| HotkeyEditor | `hotkey_editor.py` | `from hotkey_editor import HotkeyEditor` | `optional`, `require_modifier`, `suggestions`, `conflict_policy` | stdlib, PySide6 (inkl. QtSvg) | `hotkey` |
| CheckBoxEditor | `check_box_editor.py` | `from check_box_editor import CheckBoxEditor` | `optional`, `text` | stdlib, PySide6 | `checkbox` |
| SwitchEditor | `switch_editor.py` | `from switch_editor import SwitchEditor` | `optional`, `on_text`, `off_text` | stdlib, PySide6 | `switch` |
| DropdownEditor | `dropdown_editor.py` | `from dropdown_editor import DropdownEditor` | `optional`, `placeholder`; `set_choices()` | stdlib, PySide6 | `dropdown` |
| ChoiceButtonsEditor (+ FlowLayout) | `choice_buttons_editor.py` | `from choice_buttons_editor import ChoiceButtonsEditor, FlowLayout` | `optional`; `set_choices()` | stdlib, PySide6 | `choice_buttons` |
| MultiChoiceEditor | `multi_choice_editor.py` | `from multi_choice_editor import MultiChoiceEditor` | `optional`, `lines`, `max_lines`; `set_choices()` | stdlib, PySide6 | `multi_choice` |
| ColorEditor | `color_editor.py` | `from color_editor import ColorEditor` | `optional`, `alpha` | stdlib, PySide6 | `color` |
| FontEditor | `font_editor.py` | `from font_editor import FontEditor` | `optional`, `preview`, `default_family`, `inherit_text` | stdlib, PySide6 | `font` |
| PathEditor (+ `check_path`) | `path_editor.py` | `from path_editor import PathEditor` | `optional`, `mode`, `filter`, `placeholder`, `start_dir`, `check` | stdlib (os, threading, ctypes unter Windows), PySide6 (inkl. QtSvg) | `path` |
| SoundSelectionWidget | `sound_selection_widget.py` | `from sound_selection_widget import SoundSelectionWidget` | Ressourcenbasis, Quellen, Auswahl und Vorschau | stdlib, PySide6-Essentials, QtMultimedia für Vorschau | `sound_selection` |
| ServerConnectionEditor (+ `compose_url`) | `server_connection_editor.py` | `from server_connection_editor import ServerConnectionEditor, compose_url` | `optional`; Konstruktor `schemes`, `default_scheme`, `endpoints`, `allow_path`, `placeholder` | stdlib (ipaddress, urllib), PySide6 | `server_connection` |
| ExactIntEditor | `exact_int_editor.py` | `from exact_int_editor import ExactIntEditor` | `minimum`, `maximum`, `optional`, `unit` | stdlib, PySide6 | `exact_int` |
| TypedListEditor | `typed_list_editor.py` | `from typed_list_editor import TypedListEditor` | Konstruktor `item_type` mit `string`, `int`, `float`, Eintragsgrenzen, Anzahl, Eindeutigkeit | stdlib, PySide6 | `typed_list` |
| StringMapEditor | `string_map_editor.py` | `from string_map_editor import StringMapEditor` | `min_items`, `max_items`, `optional` | stdlib, PySide6 | `string_map` |
| StructureViewer | `structure_viewer.py` | `from structure_viewer import StructureViewer` | Konstruktor `object_list`, immer lesend | stdlib, PySide6 | `structure_view` |
| ActionButton | `action_button.py` | `from action_button import ActionButton` | Konstruktor `show_result`, `primary` | stdlib, PySide6 | Element `action` |
| InfoLabel | `info_label.py` | `from info_label import InfoLabel` | Konstruktor `style`, `word_wrap` | stdlib, PySide6 | Element `info` |
| StatusLabel | `status_label.py` | `from status_label import StatusLabel` | – | stdlib, PySide6 | Statuszeilen |
| AuthWidget | `auth_widget.py` | `from auth_widget import AuthWidget` | Konstruktor `fields` | stdlib, PySide6 (inkl. QtSvg) | Element `auth` |
| ProtectedGroupBox | `protected_group_box.py` | `from protected_group_box import ProtectedGroupBox` | Konstruktor `locked_display` (`disabled`/`hidden`/`none`) | stdlib, PySide6 | Container `protected_group` |

QtSvg (für die eingebetteten Symbole) ist Bestandteil von PySide6-Essentials.

## Gemeinsamer Vertrag der Editoren

| Methode / Signal | Bedeutung |
|---|---|
| `value()` / `set_value(v)` | Wert lesen/setzen. `None` = nicht gesetzt. Falscher Typ → `ValueError`, nie stille Umwandlung. Werte außerhalb der Grenzen werden nicht gekappt. |
| `value_changed(object)` | jede Wertänderung, auch programmatisch |
| `value_edited(object)` | **nur** Benutzereingaben – genau einmal je Änderung |
| `configure(**optionen)` / `options()` | Optionen setzen/lesen; unbekannte Schlüssel → `TypeError` |
| `set_optional(bool)`, `set_read_only(bool)` | „nicht gesetzt“ erlauben; schreibgeschützt (programmatisch bleibt möglich) |
| `input_error()` / `input_error_changed(str)` | Grund, falls die Eingabe keinen gültigen Wert ergibt |
| `commit()` | angefangene Eingabe abschließen |
| `set_choices(liste)` | Auswahl-Editoren: Skalare, `(wert, beschriftung[, beschreibung])`, Dicts oder Objekte mit `value`/`label` |

Eine bestätigte Eingabe im Widget ist **keine** Speicherung: Was mit `value_edited`
geschieht, entscheidet die Anwendung (im Framework: ein Entwurf, der erst mit
„Übernehmen“ an den Adapter geht und erst nach dessen Antwort als übernommen gilt).

## Minimalbeispiele

Jedes Beispiel benötigt nur die eine genannte Datei und eine `QApplication`
(`app = QApplication([])`). Die Beispiele werden automatisch in einem leeren Ordner mit
genau dieser Datei ausgeführt (`tests/test_standalone.py`).

```python
from text_editor import TextEditor
name = TextEditor(placeholder="Name")
name.set_value("Anna")
name.value_edited.connect(print)
```

```python
from editable_label import EditableLabel
label = EditableLabel(placeholder="Profilname")
label.set_value("Büro")
label.value_edited.connect(print)   # erst nach Eingabe/Fokuswechsel, Esc verwirft
```

```python
from password_editor import PasswordEditor
key = PasswordEditor(placeholder="API-Schlüssel")
key.set_value(PasswordEditor.STORED)   # hinterlegt, Inhalt unbekannt
assert key.value() is PasswordEditor.STORED
```

```python
from int_spin_box import IntSpinBox
delay = IntSpinBox()
delay.configure(minimum=0, maximum=5000, step=50, unit="ms", inline_edit=True)
delay.set_value(250)
```

```python
from float_spin_box import FloatSpinBox
threshold = FloatSpinBox()
threshold.configure(minimum=0, maximum=1, step=0.05, precision=2)
threshold.set_value(0.6)
```

```python
from slider_spin_box import SliderSpinBox
gain = SliderSpinBox()
gain.configure(minimum=-20, maximum=20, step=0.5, precision=1, unit="dB", value_position="right")
gain.set_value(1.5)
gain.value_edited.connect(print)
```

```python
from hotkey_editor import HotkeyEditor
hotkey = HotkeyEditor()
hotkey.configure(optional=True)
hotkey.set_known_conflicts({"Ctrl+Alt+Space": "Andere Funktion"})
hotkey.set_value("Ctrl+Alt+K")
```

```python
from check_box_editor import CheckBoxEditor
box = CheckBoxEditor(text="Beim Start öffnen")
box.set_value(True)
```

```python
from switch_editor import SwitchEditor
switch = SwitchEditor(on_text="Aktiv", off_text="Inaktiv")
switch.set_value(False)
```

```python
from dropdown_editor import DropdownEditor
language = DropdownEditor()
language.set_choices([("de", "Deutsch"), ("en", "Englisch")])
language.set_value("de")
```

```python
from choice_buttons_editor import ChoiceButtonsEditor
level = ChoiceButtonsEditor()
level.set_choices([("off", "Aus"), ("standard", "Standard"), ("high", "Stark")])
level.set_value("standard")
```

```python
from multi_choice_editor import MultiChoiceEditor
words = MultiChoiceEditor()
words.set_choices(["Hey Computer", "OK Rechner", "Hallo Assistent"])
words.set_value(["Hey Computer"])
words.configure(max_lines=10)   # nur für sehr lange Listen
```

```python
from color_editor import ColorEditor
color = ColorEditor()
color.configure(alpha=True)
color.set_value("#8033AA77")
```

```python
from font_editor import FontEditor
font = FontEditor()
assert font.value() == font.default_family()   # sinnvolle Standardschrift, ohne Signal
font.configure(optional=True)
font.set_value(None)                           # „Systemstandard (…)“
```

```python
from path_editor import PathEditor
folder = PathEditor(mode="directory", placeholder="Protokollordner")
folder.configure(check="require")
folder.set_value("")
```

```python
from sound_selection_widget import SoundSelectionWidget

sounds = SoundSelectionWidget(bundled_path="assets/sounds", auto_play=False)
sounds.set_value("bundled:feedback/Signal.wav")
sounds.value_edited.connect(print)
sounds.set_constraints(optional=True)
```

Der relative Pfad bezieht sich hier auf den Ordner der kopierten Datei. Liegt sie
in einem UI-Unterordner der Anwendung, übergib deren absoluten Ressourcenordner als
`resource_root`, beispielsweise `Path(__file__).resolve().parent` aus dem Einstiegsskript
der Anwendung. `refresh_sounds()` liest den Katalog erneut. [Optionen und Vorschau](WIDGETS.md#soundauswahl)

```python
from server_connection_editor import ServerConnectionEditor, compose_url
server = ServerConnectionEditor(endpoints=["/api/v1", "/api/v2"])
server.set_value({"address": "localhost:8765", "endpoint": "/api/v1"})
server.test_requested.connect(lambda payload: server.show_result(True, "erreichbar"))
assert compose_url("example.org", "/api") == "http://example.org/api"
```

```python
from action_button import ActionButton
run = ActionButton("Test starten")
run.triggered.connect(lambda: run.show_result(True, "Fertig"))
```

```python
from info_label import InfoLabel
hint = InfoLabel("Wirkt nach dem Neustart.", style="warning")
```

```python
from status_label import StatusLabel
status = StatusLabel()
status.show_message("Gespeichert", "success")
```

```python
from auth_widget import AuthWidget
auth = AuthWidget([("key", "Schlüssel", True)])
auth.auth_requested.connect(lambda credentials: auth.set_state("failed", "nur Beispiel"))
```

```python
from protected_group_box import ProtectedGroupBox
from PySide6.QtWidgets import QCheckBox
box = ProtectedGroupBox("Serverstandards")
box.add_widget(QCheckBox("Wartungsmodus"))
box.set_summary("1 Einstellung")
box.set_locked(False)   # erst nach eigener, bestätigter Prüfung
```

Eine `ProtectedGroupBox` ist nur Darstellung. Schreibrechte müssen zusätzlich dort geprüft
werden, wo Daten tatsächlich geändert werden (im Framework: Sitzung und Adapter).

```python
from exact_int_editor import ExactIntEditor
counter = ExactIntEditor()
counter.configure(minimum=-(2**63), maximum=2**63 - 1, unit="ms")
counter.set_value(2**63 - 1)
```

```python
from typed_list_editor import TypedListEditor
intervals = TypedListEditor(item_type="float")
intervals.configure(minimum=0, maximum=60, max_items=8)
intervals.set_value([0.125, 1.5, 0.125])
```

```python
from string_map_editor import StringMapEditor
aliases = StringMapEditor()
aliases.configure(optional=True)
aliases.set_value({"kurz": "Beispiel"})
```

```python
from structure_viewer import StructureViewer
status = StructureViewer(object_list=True)
status.set_value([{"name": "Eingaben", "fertig": True}])
```

Änderungen in den neuen Eingabefeldern werden lokal abgeschlossen. Ungültige
Zahlentexte, doppelte Map-Schlüssel und unvollständige Tabellenzeilen bleiben
korrigierbar. `set_unknown()` zeigt einen unbekannten Wert, `set_value(None)`
einen Nullwert. Das Leeren der Tabelle erzeugt `[]` oder `{}`.

## Abgrenzung: Widget oder Orchestrierung

| Autarke Widgets (Einzeldateien) | Orchestrierung (frameworkgebunden) |
|---|---|
| alle Editoren, EditableLabel, ActionButton, InfoLabel, StatusLabel, AuthWidget, ProtectedGroupBox, FlowLayout | `SettingRow`, Container (`tabs`, `page`, `group`, `protected_group`, `collapsible`, `hbox`, `vbox`), `AuthPanel`, `ActionElement`, `InfoElement`, `SettingsView`/`Panel`/`Dialog`, Detailbereich, Sitzung, Adapter, Zustandsmodell |
| kennen nur Werte, Optionen und Signale | binden Werte an Adapter, prüfen fachlich, verwalten Entwürfe, Berechtigungen, Sperren |

Die Brücke [`widgets/bridge.py`](../src/dynamic_settings_widget/widgets/bridge.py) übersetzt an der
Grenze `Constraints` → `configure()`, `Option` → Auswahl und `SECRET_SET`/`SecretValue` ↔
Passwortfeld. Fachliche Prüfungen (Grenzen, Muster, Pflichtangaben, Berechtigungen) liegen
weiterhin in der Sitzung – nicht doppelt in jedem Widget.
