# Widgets einzeln verwenden

Alle wiederverwendbaren Widgets sind **autarke Einzeldateien** in
[`src/dynamic_settings_widget/standalone/`](../src/dynamic_settings_widget/standalone) – kopierbar ohne
das übrige Paket. Übersicht, Kopieranleitung und je ein Minimalbeispiel:
[EINZELWIDGETS.md](EINZELWIDGETS.md). Lauffähige Beispiele: mit dem installierten Paket
[einzelne_widgets.py](../examples/einzelne_widgets.py), ganz ohne Paket
[einzelwidget_ohne_paket.py](../examples/einzelwidget_ohne_paket.py). Einführung:
[Benutzerhandbuch – Einzelne Widgets](user-guide/einzelwidgets.md).

Innerhalb des Frameworks stehen dieselben Klassen unter `dynamic_settings_widget.widgets` bereit.
Die Editoren sind dort um Framework-Typen ergänzt (`set_constraints(Constraints(...))`,
`Option`, `SECRET_SET`); bestehender Code bleibt damit unverändert lauffähig.

## Gemeinsame Schnittstelle der Editoren

| Methode / Signal | Bedeutung |
|---|---|
| `value()` / `set_value(v)` | Wert lesen/setzen; `None` = nicht gesetzt. Falscher Typ → `ValueError` |
| `value_changed(object)` | jede Wertänderung |
| `value_edited(object)` | nur Änderungen durch den Benutzer |
| `configure(**optionen)` | Optionen der Einzeldatei (z. B. `minimum`, `unit`, `inline_edit`) |
| `set_constraints(Constraints(...))` | nur `dynamic_settings_widget.widgets`: Framework-Grenzen → `configure()` |
| `set_choices([...])` | Auswahlwerte (Dropdown, ChoiceButtons, Mehrfachauswahl, Endpunkte) |
| `set_read_only(bool)` | schreibgeschützte Darstellung |
| `input_error()` / `input_error_changed(str)` | Grund, falls die Eingabe keinen gültigen Wert ergibt |
| `commit()` | angefangene Eingabe abschließen |

| Klasse | Wert | Besonderheiten |
|---|---|---|
| `TextEditor(multiline, lines, placeholder)` | `str` | ein- oder mehrzeilig |
| `EditableLabel(placeholder)` | `str` | Beschriftung; Doppelklick/F2/Stift öffnet das Feld, Eingabe übernimmt, Esc verwirft |
| `PasswordEditor(revealable, placeholder)` | `str`, `STORED` | verdeckt; hinterlegter Wert nur gekennzeichnet (im Framework `SECRET_SET`) |
| `IntSpinBox`, `FloatSpinBox` | `int` / `float` | Punkt und Komma als Dezimaltrennzeichen; `inline_edit` |
| `SliderSpinBox(integer=False)` | `int` / `float` | gefüllte Leiste, runder Griff, Klick springt; `value_position`, `inline_edit`; rastert, verändert aber nie einen gesetzten Wert |
| `HotkeyEditor(require_modifier, suggestions, conflict_policy)` | `str` | Icon-Knöpfe Aufnehmen/Vorschlag/Löschen, hervorgehobenes Feld während der Aufnahme |
| `CheckBoxEditor(text)`, `SwitchEditor(on_text, off_text)` | `bool` | dritter Zustand bei `None` |
| `DropdownEditor(placeholder)`, `ChoiceButtonsEditor` | Skalar | nicht mehr vorhandene Werte bleiben sichtbar |
| `MultiChoiceEditor(lines, max_lines)` | `list` | natürliche Höhe, keine eigene Scrollfläche (außer mit `max_lines`) |
| `ColorEditor` | `#RRGGBB` | Vorschau und Dialog, optional Alpha (`#AARRGGBB`) |
| `FontEditor(preview)` | Schriftname | zeigt die geltende Standardschrift; optional „Systemstandard (…)“ |
| `PathEditor(mode, filter, placeholder)` | `str` | Icon-Knopf je Modus; `check`: `none`/`warn`/`require`; öffnet und schreibt keine Dateien |
| `SoundSelectionWidget` | `str` oder `None` | Katalog aus lokalen Ordnern, Play/Stop und expliziter Refresh |
| `ServerConnectionEditor(schemes, endpoints, …)` | `{address, endpoint}` | `test_requested`, `apply_requested`, `set_busy()`, `show_result()` |

`compose_url()` setzt Adresse und Endpunkt auch ohne Widget zusammen und wirft bei
fehlerhaften Eingaben `ConnectionInputError` mit verständlichem Text. `check_path(pfad, modus)`
prüft einen lokalen Pfad ohne Widget.

## Soundauswahl

`SoundSelectionWidget` bietet die Optionen im Konstruktor und in `configure()` an.

| Option | Standard und Bedeutung |
|---|---|
| `bundled_path` | Ohne Vorgabe keine gebündelte Quelle. Ein absoluter Ordner wird direkt verwendet. |
| `resource_root` | Absoluter Ressourcenordner des Hosts. In der Einzeldatei gilt sonst deren Ordner. Der Framework-Host kann den Pfad am Editor oder mit `default_registry(resource_root=...)` setzen. |
| `additional_paths` | Leere Liste zusätzlicher Ordner. |
| `env_variable` | Ohne Vorgabe keine Umgebungsvariable. Beispiel `APP_SOUND_PATHS`. Pfade mit `os.pathsep` trennen (`;` auf Windows), leere Einträge werden übersprungen. Umschließende einfache oder doppelte Anführungszeichen sind erlaubt. |
| `auto_play` | `false`. Bei `true` startet eine geänderte Benutzerauswahl die Vorschau der neuen Datei. |
| `show_play_button` | `true`. Blendet den Play-/Stop-Knopf ein. |
| `allow_none` | Standalone `true`. Steuert „Kein Sound“ mit Wert `None`. Im Framework gelten die effektiven `Constraints.optional`. |
| `recursive` | `true`. Sucht in Unterordnern. |
| `volume` | `0.8`. Zahl von 0 bis 1 für die Vorschau. |
| `extensions` | `[".wav", ".mp3", ".ogg"]`. Groß-/Kleinschreibung und der führende Punkt sind beliebig. |

Relative gebündelte **und** externe Ordner werden gegen `resource_root` aufgelöst.
Im Framework werden sie ohne Ressourcenbasis als nicht verfügbar gemeldet. Prozess-CWD
und Pfad der JSON-Datei spielen bei der Auflösung keine Rolle. Pfade aus der
Umgebungsvariable werden wörtlich gelesen. Die rekursive Suche überspringt
Dateisystemwurzeln, Dateisymlinks und verlinkte Unterordner einschließlich Windows-Junctions.
Träge oder nicht erreichbare Suchpfade werden in höchstens zwei Hintergrundthreads
abgefragt. Eine Dateisystemoperation kann bis zum Timeout des Betriebssystems warten.
Die GUI bleibt bedienbar. Während des Ladens ist die Soundauswahl deaktiviert.

Der Katalog sortiert nach Anzeigename und Referenz, zeigt gleichnamige Dateien mit
Quellenangabe und führt denselben aufgelösten Pfad nur einmal auf. Die gebündelte
Quelle hat dabei Vorrang. Werte wie `bundled:feedback/Signal.wav` bleiben beim
Verschieben oder Entpacken der Anwendung gleich. Ein externer Wert enthält den
absoluten Pfad, z. B. `external:C:/MeineSounds/Signal.wav`. Nur Treffer des
aktuellen Katalogs können vorgespielt werden. Eine später fehlende Datei bleibt
ausgewählt und der Editor zeigt ihre Nichtverfügbarkeit an. `input_error()`
meldet eine falsche Referenzsyntax oder einen fehlenden Pflichtwert. Die
Verfügbarkeit der Datei ist eine eigene Statusmeldung, damit ein Refresh keine
Übernahme auslöst.

Für eine explizite Vorschau `play()` aufrufen oder den Knopf drücken. `play()`
liefert `True`, sobald die Anfrage angenommen ist. Der Knopf bietet während
Laden und Wiedergabe die Stopp-Funktion an. `stop()` bricht Anfrage und Wiedergabe ab.
Wertwechsel, Refresh, Sperre, Schreibschutz und Ausblenden beenden die Vorschau.
`set_value()` löst bei Wertänderung `value_changed` aus. `value_edited` und
Auto-Play reagieren nur auf eine geänderte Benutzerauswahl. Standalone ist
`set_constraints(optional=True)` ein Kurzweg für `configure(allow_none=True)`.

Die Vorschau verwendet `QMediaPlayer` und `QAudioOutput` aus QtMultimedia.
`pip install ".[audio]"` installiert PySide6-Addons mit passender Qt-/Shiboken-Version.
Mit PySide6-Essentials bleibt die Soundauswahl aktiv, während der deaktivierte
Vorschauknopf auf die fehlende Komponente hinweist. Eine generierte Oberfläche mit
Soundauswahl zeigt [verbindung_und_sound.py](../examples/verbindung_und_sound.py). Welche Dateien abspielbar sind,
hängt vom Qt-Backend, den verfügbaren Codecs und einem Audiogerät ab.

### PyInstaller und Ressourcen

Im Einstiegsskript liegt der Ressourcenordner neben der Datei. Verwende
`Path(__file__).resolve().parent` als `resource_root`. Im Onefile-Bundle zeigt
dieser Pfad in das jeweilige Extraktionsverzeichnis. Die Host-Anwendung liefert ihre
eigenen Dateien mit und gibt das passende Ziel relativ zum Bundle-Root an.

```powershell
python -m pip install ".[audio]" pyinstaller
python -m PyInstaller --onefile --add-data "assets/sounds:assets/sounds" sound_app.py
```

In einer Spec ist die entsprechende Regel `datas=[('assets/sounds', 'assets/sounds')]`
für `Analysis`. Baue für Vorschau mit installiertem Audioextra. Der PyInstaller-Hook
für `PySide6.QtMultimedia` erfasst die Qt-Multimedia-Bibliotheken und Plugins.
Der gespeicherte Wert bleibt z. B. `bundled:feedback/Signal.wav`.

Falls auf Windows fremde native Bibliotheken im `PATH` stehen, starte den Build
mit der absoluten `python.exe` des Build-Environments und einem `PATH` nur mit
`%SystemRoot%\System32` und `%SystemRoot%`. Eine ICU-DLL aus einem fremden
PATH-Eintrag kann sonst den Import von QtCore im gebauten Programm verhindern.
[PyInstaller-Ressourcen und Spec-Dateien](https://pyinstaller.org/en/stable/spec-files.html#adding-data-files)

## Weitere Widgets

- `ActionButton(text)` – `triggered`, `set_busy()`, `show_result(ok, text)`, `set_allowed()`
- `InfoLabel(text, style)` – `set_text(text, style)`
- `AuthWidget(fields)` – `auth_requested(dict)`, `lock_requested`,
  `credentials_edited`, `set_state("locked" | "checking" | "granted" | "failed", text)`.
  Nach dem Absenden werden Geheimfelder geleert. Bei `credentials_edited` muss die
  Anwendung eine bestehende Freigabe aufheben (im Dialog geschieht das automatisch).
  Ein einzelnes Feld steht kompakt mit Knopf und Status in einer Zeile.
- `ProtectedGroupBox(title, locked_display)` – Gruppe mit Kopfbereich
  (`set_header_widget`), sperrbarem Inhalt (`add_widget`, `set_locked`) und Hinweis, was
  gesperrt ist (`set_summary`). Nur Darstellung – keine Prüf- oder Serverlogik.
- `StatusLabel` – `show_message(text, role)` mit Symbol und Farbe
- `FlowLayout` – umbrechendes Layout (in `choice_buttons_editor.py`)

`HotkeyEditor` registriert nichts global. „Kein bekannter Konflikt“ ist keine
Garantie systemweiter Verfügbarkeit.

Der [Editorvertrag 1.0](EDITOR_VERTRAG.md) definiert die öffentliche Schnittstelle für eingebaute und eigene Editoren einschließlich Lebenszyklus und Darstellungswechsel.
