# Integration in eine Anwendung

Eine Integration besteht immer aus denselben vier Schritten:

1. **Register** erzeugen: `registry = default_registry()` (optional mit eigenen Typen).
2. **Definition laden**: `load_definitions(...)` oder `load_catalog_layout(...)`.
3. **Sitzung** mit den Adaptern der Anwendung starten: `SettingsSession(loaded.tree, [adapter])`
   und `session.start()`.
4. **Oberfläche** anzeigen: `SettingsDialog`, `SettingsPanel` oder `SettingsView`.

Die Signaturen aller genannten Klassen und Funktionen stehen in der
[Referenz](../reference/index.md).

## Oberfläche wählen

| Klasse | Enthält | Typische Verwendung |
|---|---|---|
| `SettingsDialog` | `SettingsPanel` in einem `QDialog` | eigenes Einstellungsfenster, modal mit `exec()` |
| `SettingsPanel` | Suchfeld, Diagnosehinweis, generierte Ansicht, Leiste mit Neu laden/OK/Abbrechen/Übernehmen | als Seite in einem eigenen Fenster; meldet `accepted`/`rejected` |
| `SettingsView` | nur die generierte Ansicht | volle Kontrolle; Übernehmen steuert die Anwendung mit `session.submit()` |

Beispiel mit beiden eingebetteten Varianten:
[`examples/eingebettetes_panel.py`](../../examples/eingebettetes_panel.py).

```python
panel = SettingsPanel(session, registry, diagnostics=loaded.diagnostics)
main_window.setCentralWidget(panel)
```

### Lebensdauer der Sitzung

Das Schließen eines Dialogs oder Panels beendet die Sitzung **nicht**: Laufende
Übermittlungen werden weiter korrekt zugeordnet. Die Anwendung ruft `session.close()`
auf, wenn sie die Sitzung nicht mehr braucht – zum Beispiel beim Schließen des
Hauptfensters oder, wie in den Beispielen, über `dialog.finished`.

## Definition als JSON-Datei

Statt eines Python-Dicts kann `load_definitions()` einen Dateipfad erhalten. Die Datei wird
als UTF-8 streng gelesen; doppelte Schlüssel und unbekannte Felder sind Fehler.

```python
loaded = load_definitions(Path("einstellungen.json"), registry=registry)
```

Ein `"$schema"`-Eintrag in der Datei erlaubt Editoren die Prüfung gegen die mitgelieferten
JSON-Schemata in `dynamic_settings_widget/data/`. Beispiel:
[`examples/daten/einstellungen.json`](../../examples/daten/einstellungen.json), geladen von
[`examples/definition_aus_datei.py`](../../examples/definition_aus_datei.py).

Eine fehlerhafte Basisdefinition löst `DefinitionError` aus und erzeugt nie einen
teilweisen Dialog. `loaded.diagnostics` enthält zusätzlich Hinweise und Warnungen, die
`SettingsDialog`/`SettingsPanel` oben als Hinweis anzeigen, wenn sie übergeben werden.

## Overrides

Ein Override passt eine Definition an, ohne sie zu ändern: Beschriftungen und
Grenzen verschärfen, Elemente ergänzen, verschieben oder ausblenden.

```python
loaded = load_definitions(Path("einstellungen.json"), Path("override.json"), registry=registry)
if loaded.override_error:
    print("Override verworfen:", loaded.override_error)
```

- Ohne ausdrückliches Override-Argument wird die Umgebungsvariable
  `DYNAMIC_SETTINGS_OVERRIDE` ausgewertet. `use_env=False` schaltet das ab.
- Ein Override wirkt ganz oder gar nicht: Bei einem Fehler gilt die unveränderte Basis,
  `loaded.override_error` nennt den Grund und der Dialog zeigt einen Hinweis.
- Fachlich verbindliche Angaben (Bindung, Datentyp, Berechtigung …) lassen sich nicht
  überschreiben, Grenzen nur verschärfen.

Ausprobieren: `python examples/definition_aus_datei.py --override` mit
[`examples/daten/override.json`](../../examples/daten/override.json). Alle Operationen
beschreibt das [Definitionsformat](../DEFINITIONSFORMAT.md#overrides).

## Katalog und Layout

Statt einer kombinierten Definition können die fachlichen Einträge (Bindung, Datentyp,
Grenzen) in einem **Katalog** und ihre Anordnung in einem **Layout** getrennt gepflegt
werden. Beide werden zu einer normalen Definition zusammengesetzt; Sitzung und Oberfläche
bleiben gleich.

```python
loaded = load_catalog_layout(Path("katalog.json"), Path("layout.json"), registry=registry)
```

Beispiel mit den mitgelieferten Beispieldaten:
[`examples/katalog_layout.py`](../../examples/katalog_layout.py). Format und Regeln:
[Katalog und Layout](../KATALOG_LAYOUT.md).

## Adapter

Ein Adapter verbindet die Oberfläche mit dem tatsächlichen Speicherort der Werte
(Datei, Datenbank, Server, Anwendungsobjekt). Die Definition deklariert die
Adapternamen unter `adapters`; jede Einstellung bindet mit `bind` an einen Schlüssel.

### MemoryAdapter

`MemoryAdapter` hält Werte im Arbeitsspeicher und eignet sich für Prototypen, Tests und
Anwendungen, die ihre Werte selbst laden und speichern.

```python
adapter = MemoryAdapter(
    "app",
    {"volume": MemoryParameter(KeyMeta("int", writable=True, constraints={"min": 0, "max": 100}), 40)},
    choices={"devices": ["Mikrofon A", "Mikrofon B"]},   # für choices_from
    actions={"check": lambda params: ActionResult(True, "OK")},
)
```

- `KeyMeta.writable` muss ausdrücklich `True` sein, sonst ist der Wert schreibgeschützt.
- `KeyMeta.constraints` gilt **zusätzlich** zur Definition; es gilt stets die strengere Grenze.
- `KeyMeta.permission` verlangt eine Berechtigung, die der Adapter selbst prüft.
- Die Anwendung kann Werte, Listen und Berechtigungen ändern (`set_value`, `set_choices`,
  `set_permission`) und ausstehende Werte aktivieren (`activate`); die Oberfläche
  aktualisiert sich selbst.

### Eigener Adapter

Für eigene Speicherorte wird von `SettingsAdapter` abgeleitet und mindestens
`describe()`, `read()` und `write()` implementiert. Adaptermethoden laufen in
Hintergrundthreads und dürfen blockieren; die Oberfläche bleibt bedienbar.

Vollständiges Beispiel mit Speicherung in einer JSON-Datei und Konflikterkennung:
[`examples/eigener_adapter.py`](../../examples/eigener_adapter.py). Regeln und Ereignisse
beschreibt [Eigene Adapter und eigene Typen](../ERWEITERN.md); den vollständigen Vertrag
die [Referenz](../reference/index.md).

Schreibrechte prüft immer der Adapter selbst. Sperren in der Oberfläche sind nur
Komfort und ersetzen keine Prüfung an der Stelle, an der Daten tatsächlich geändert werden.

## Ressourcen der Anwendung

Für die Soundauswahl in generierten Oberflächen legt die Anwendung ihre Ressourcenbasis
fest, damit relative Ordner unabhängig vom Arbeitsverzeichnis gefunden werden:

```python
registry = default_registry(resource_root=Path(__file__).resolve().parent)
```

Details und Hinweise für PyInstaller: [Soundauswahl](../WIDGETS.md#soundauswahl).

## Darstellung

Die Oberfläche folgt Palette und Stil der `QApplication` (hell/dunkel, Qt-Stil). Optionen
zur Zeilendarstellung (z. B. Editor immer sichtbar, inline oder aufklappbar) beschreibt das
[Definitionsformat](../DEFINITIONSFORMAT.md#zeilendarstellung-ab-dsw-120).
