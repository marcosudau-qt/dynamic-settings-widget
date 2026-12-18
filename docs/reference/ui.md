# Referenz: Oberfläche

Die Module unter `dynamic_settings_widget.ui` rendern einen Elementbaum mit einem
`TypeRegistry`. Der Renderer kennt keine konkreten Element- oder Editortypen; er fragt
das Register. Öffentlich zugesichert sind die hier als **stabil** markierten Klassen.
`ui.row` und die Exporte aus `ui.builders` sind interne Bausteine: sie sind für eigene
Container und Elemente nützlich, ihr Aufbau kann sich aber innerhalb einer Nebenversion
ändern.

Quelle: [ui/](../../src/dynamic_settings_widget/ui) · Tests: `test_render.py`, `test_widgets.py`,
`test_presentation.py` · Leitfaden:
[Komponenten](../developer-guide/komponenten.md),
[Erweiterungspunkte](../developer-guide/erweiterung.md).

## Baukontext und Grundklassen

<!-- ref: dynamic_settings_widget.ui.base.BuildContext -->
### `BuildContext(view, element)`

Stufe: stabil · Quelle: [ui/base.py](../../src/dynamic_settings_widget/ui/base.py)

Alles, was eine Bauvorschrift über Element, Sitzung und Ansicht wissen muss. Wird von der
Ansicht erzeugt und an jede Factory übergeben.

| Mitglied | Bedeutung |
|---|---|
| `view` | `SettingsView`, die das Element baut |
| `element` | zu bauendes `Element` |
| `session` | zugehörige `SettingsSession` |
| `option(name, default=None)` | Elementoption mit Standardwert |

`option()` liest nur `element.options`; die Prüfung der Optionen hat bereits das Register
beim Laden übernommen.

<!-- ref: dynamic_settings_widget.ui.base.ContainerWidget -->
### `ContainerWidget`

Stufe: stabil · Quelle: [ui/base.py](../../src/dynamic_settings_widget/ui/base.py) · Tests:
`test_render.py`

Gerenderter Container. Die Ansicht fügt die Kinder einzeln hinzu und entfernt sie wieder;
der Container verwaltet nur Darstellung, keine Werte.

| Mitglied | Bedeutung |
|---|---|
| `add_child(element, widget)` | Kind aufnehmen |
| `remove_child(element_id, widget)` | Kind entfernen |
| `set_child_visible(element_id, widget, visible)` | Sichtbarkeit eines Kinds setzen |
| `reveal_child(element_id)` | Kind erreichbar machen (Register wechseln, aufklappen) |
| `update_badges()` | Änderungs- und Fehlermarken aktualisieren |

<!-- ref: dynamic_settings_widget.ui.base.ElementWidget -->
### `ElementWidget(context)`

Stufe: stabil · Quelle: [ui/base.py](../../src/dynamic_settings_widget/ui/base.py) · Tests:
`test_render.py`

Gerendertes Element. Unterklassen überschreiben `refresh()` und `apply_access()`, wenn sie
Sitzungszustand bzw. Bedienbarkeit darstellen. Andere `QWidget`-Builder werden von der
Ansicht bei Sperren lediglich deaktiviert.

| Mitglied | Bedeutung |
|---|---|
| `session`, `element`, `context` | Zugriff auf Sitzung, Element und Baukontext |
| `refresh()` | aktuellen Zustand aus der Sitzung übernehmen |
| `apply_access(access)` | Bedienbarkeit übernehmen; Sichtbarkeit steuert die Ansicht |
| `focus_editor()` | den eigentlichen Editor fokussieren |

<!-- ref: dynamic_settings_widget.ui.builders.default_registry -->
### `default_registry(*, resource_root=None)`

Stufe: stabil · Quelle: [ui/builders.py](../../src/dynamic_settings_widget/ui/builders.py) · Tests:
`test_render.py`, `test_widgets.py`

Neues `TypeRegistry` mit allen eingebauten Elementtypen, Editoren und Qt-Bauvorschriften.
`resource_root` ist die Basis für relative Soundpfade; ohne Angabe gelten sie als nicht
verfügbar. Eigene Typen werden anschließend mit `register_widget`,
`register_container` oder `register_element` ergänzt. Das Register ist nicht global – jede
Ansicht erhält ihres.

## Container und Seitennavigation

<!-- ref: dynamic_settings_widget.ui.containers.BoxContainer -->
### `BoxContainer(context)`

Stufe: stabil · Quelle: [ui/containers.py](../../src/dynamic_settings_widget/ui/containers.py) ·
Tests: `test_render.py`

Gemeinsame Grundlage für Container, die ihren Inhalt untereinander anordnen. Eigene
Container leiten davon ab und ergänzen Layout und Rahmen.

| Mitglied | Bedeutung |
|---|---|
| `content`, `content_layout` | Inhaltswidget und dessen Layout |
| `add_child(element, widget)` | Kind in den Inhalt aufnehmen |
| `remove_child(element_id, widget)` | Kind entfernen |

<!-- ref: dynamic_settings_widget.ui.containers.SideTabBar -->
### `SideTabBar` (intern)

Stufe: intern (`dynamic_settings_widget.ui.containers`) · Quelle:
[ui/containers.py](../../src/dynamic_settings_widget/ui/containers.py)

Seitliche Register mit waagerechtem Text für `tabs` mit `position: left` oder `right`.
`MAX_WIDTH` begrenzt die Breite. Kein eigener Erweiterungspunkt; eigene Navigationsformen
gehören in einen eigenen Container.

## Ansicht und Dialog

<!-- ref: dynamic_settings_widget.ui.view.SettingsView -->
### `SettingsView(session, registry, parent=None)`

Stufe: stabil · Quelle: [ui/view.py](../../src/dynamic_settings_widget/ui/view.py) · Tests:
`test_render.py`, `test_presentation.py`

Rendert den Elementbaum. Die Ansicht baut jedes Element über das Register, verbindet
Sitzungssignale und hält die Widgetzuordnung. Sie kennt keine fachlichen Typen.

| Mitglied | Bedeutung |
|---|---|
| `session`, `registry`, `root_widget` | Sitzung, Register und Wurzelwidget |
| `widgets` | Element-ID → gerendertes Widget |
| `edit_coordinator` | steuert exklusive Bearbeitung je Bereich |
| `presentation_for(element)` | aufgelöste `Presentation` einer Zeile |
| `set_presentation_mode(mode)` | alle Zeilen in einen Darstellungsmodus zwingen (`None`: Definition) |
| `navigate_to(reference)` | Element per ID oder Layoutpfad zeigen, Register/Gruppen öffnen |
| `commit_editors()` | angefangene Texteingaben abschließen; liefert IDs mit Problemen |
| `badge(element)` | Registermarke: `⚠` bei Problemen, `●` bei Änderungen |
| `confirm(text)` | Rückfrage für gefährliche Aktionen |
| `element_built` | Signal nach dem Bau eines Elements |

`set_presentation_mode()` ist für den Vergleich der drei Modi gedacht (siehe TestLab) und
ändert nur die Darstellung, nie Werte. `navigate_to()` liefert `False`, wenn die Referenz
unbekannt oder nicht erreichbar ist.

`has_pending_input()` erfasst offene Editoreingaben. `pending_input_changed`
meldet einen Wechsel, damit die Übernahmeleiste darauf reagieren kann.

<!-- ref: dynamic_settings_widget.ui.dialog.SettingsPanel -->
### `SettingsPanel(session, registry, parent=None, *, diagnostics=None)`

Stufe: stabil · Quelle: [ui/dialog.py](../../src/dynamic_settings_widget/ui/dialog.py) · Tests:
`test_render.py`

Ansicht mit Suche, Diagnosehinweis und Übernahmeleiste; auch als eingebettetes Widget
verwendbar. `diagnostics` sind zusätzliche Diagnosen aus dem Ladevorgang.

| Mitglied | Bedeutung |
|---|---|
| `session`, `view` | Sitzung und gerenderte Ansicht |
| `search`, `banner`, `status` | Suche, Diagnosehinweis und Statuszeile |
| `apply_button`, `ok_button`, `cancel_button`, `reload_button` | Bedienleiste |
| `apply()` | `session.submit()` ausführen und Bericht anzeigen |
| `accept()` | übernehmen und schließen, sobald alle Adapter bestätigt haben |
| `reject()` | Entwürfe verwerfen und schließen |
| `confirm_discard(text)` | Rückfrage vor dem Verwerfen |
| `accepted` / `rejected` | Signale nach Abschluss |

`accept()` schließt nur nach vollständig erfolgreicher Antwort. `reject()` verwirft lokale
Entwürfe, macht bereits übermittelte Änderungen aber nicht rückgängig. `confirm_discard()`
wird auch von `apply: explicit` genutzt.

<!-- ref: dynamic_settings_widget.ui.dialog.SettingsDialog -->
### `SettingsDialog(session, registry, parent=None, *, diagnostics=None)`

Stufe: stabil · Quelle: [ui/dialog.py](../../src/dynamic_settings_widget/ui/dialog.py) · Tests:
`test_render.py`

Gemeinsamer Einstellungsdialog um ein `SettingsPanel`. `accept()` und `reject()` delegieren
an das Panel; `panel` ist öffentlich lesbar. Der Dialog besitzt keine eigene Zustandslogik,
damit dieselbe Sitzung auch in einem eingebetteten Panel oder einer eigenen Ansicht leben
kann.

## Zeile und eingebaute Elemente

<!-- ref: dynamic_settings_widget.ui.row.SettingRow -->
### `SettingRow(context)` (intern)

Stufe: intern (`dynamic_settings_widget.ui.row`) · Quelle:
[ui/row.py](../../src/dynamic_settings_widget/ui/row.py) · Tests: `test_render.py`,
`test_presentation.py`, `test_widgets.py`

Einheitliche Zeile für alle Editortypen; im schmalen Fenster zweizeilig. Die Zeile zeigt
Beschriftung, Wert, Status und Details und schaltet zwischen den drei
Darstellungsmodi um. Sie ist kein API-Versprechen, wird aber von eigenen Containern
mitgenutzt.

| Mitglied | Bedeutung |
|---|---|
| `editor`, `presentation` | aktueller Editor und aufgelöste Darstellung |
| `LABEL_WIDTH`, `CHIP_WIDTH` | Breitenvorgaben |
| `refresh()` | Zustand, Status und Wertanzeige aktualisieren |
| `set_presentation(presentation)` | Darstellung übernehmen |
| `open_editor()` / `end_edit(*, restore_focus=False)` | Editor öffnen bzw. beenden |
| `abort_edit()` / `cancel_edit()` | Bearbeitung ohne bzw. mit Wiederherstellung beenden |
| `commit()` | angefangene Eingabe abschließen |
| `can_finish_edit()` / `blocks_submit()` | offene Bearbeitung beenden können bzw. Übernahme blockieren |
| `is_editing`, `is_stacked()` | Bearbeitungs- und Schmalmodus |
| `focus_editor()` | Editor fokussieren |
| `show_details()` | `DetailPopup` öffnen |
| `update_choices()`, `update_constraints()`, `update_description()` | Sitzungsdaten nachziehen |
| `chip_text()`, `bounds_text()`, `effect_text()`, `message_text()` | Anzeigetexte |
| `apply_access(access)` | Bedienbarkeit und Sperrhinweis übernehmen |
| `concealed(access)` | Inhalt bei Sperre verbergen? |
| `action_changed()` | Ergebnis der eigenen Übernahmeaktion |

`has_pending_input()` prüft lokal offene Eingaben. `reset_input()` stellt den
bereits bestätigten oder in der Session vorbereiteten Wert wieder dar.

<!-- ref: dynamic_settings_widget.ui.builders.ActionElement -->
### `ActionElement(context)`

Stufe: intern (`dynamic_settings_widget.ui.builders`, exportiert als `ui.ActionElement`) · Quelle:
[ui/builders.py](../../src/dynamic_settings_widget/ui/builders.py) · Tests: `test_render.py`

Aktionselement mit Busy-Zustand, Rückmeldung und optionaler Sicherheitsabfrage. `widget`
ist die sichtbare Schaltfläche; `refresh()`, `action_changed()`, `focus_editor()` und
`apply_access(access)` ziehen Zustand und Ergebnis nach und sperren sie. Die eigentliche
Ausführung liegt bei `SettingsSession.trigger()`.

<!-- ref: dynamic_settings_widget.ui.builders.InfoElement -->
### `InfoElement(context)`

Stufe: intern (`dynamic_settings_widget.ui.builders`, exportiert als `ui.InfoElement`) · Quelle:
[ui/builders.py](../../src/dynamic_settings_widget/ui/builders.py) · Tests: `test_render.py`

Statischer Text oder dynamische Anzeige (Wert, Adapterstatus, Aktionsergebnis). `refresh()`
holt die Quelle aus der Sitzung, `apply_access(access)` übernimmt die Bedienbarkeit. Das
sichtbare Widget steht in `widget`.

## Interne Exporte der Zeilen- und Ansichtsmodule

Diese Namen stehen in `__all__` ihrer Implementierungsmodule, sind aber **keine**
zugesicherte API. Sie werden hier genannt, damit die Exportlisten vollständig und
einordenbar sind.

`dynamic_settings_widget.ui.row`: `SettingRow` (siehe oben), `DetailPopup` (Detailfenster einer
Zeile), `STATUS_STYLE` (Zuordnung Status → Darstellung) und `format_value` (Wertanzeige
ohne Seiteneffekt).
