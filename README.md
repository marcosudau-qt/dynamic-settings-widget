# Dynamic Settings Widget

Python-/PySide6-Bibliothek, die aus JSON-Definitionen vollständige
Einstellungsoberflächen erzeugt – mit verschachtelbaren Containern, einer
Widget-Bibliothek, austauschbaren Datenanbindungen (Adaptern), Berechtigungen und
sichtbaren Änderungszuständen. Jedes Widget ist zusätzlich als eigenständige
Einzeldatei ohne dieses Paket verwendbar.

*English summary: a PySide6 library that generates complete settings dialogs from
JSON definitions, with pluggable data adapters, permissions, visible change states
and a set of standalone, copy-and-use Qt widgets. Documentation is in German.*

> **Version 2.1.0** erweitert die ab 2.0.0 verfügbare öffentliche API um strukturierte Werte,
> exakte Ganzzahlen und bestätigte Folgezustände. Der Importname lautet
> `dynamic_settings_widget`, der Distributionsname bleibt `dynamic-settings-widget`.
> Der Wechsel von 1.2.0 ist im [Migrationshinweis](docs/MIGRATION_2.0.md) beschrieben.

## Funktionsumfang

- **Deklarative Oberflächen:** Register, Seiten, Gruppen, aufklappbare und geschützte
  Bereiche, Aktionen und Hinweise aus einer JSON-Definition – oder getrennt als
  fachlicher Katalog und Layout.
- **21 Editoren und Ansichten für 18 Datentypen:** Text, Passwort, Ganz-/Dezimalzahl, Slider,
  Schalter, Auswahl, Mehrfachauswahl, Farbe, Schrift, Pfad, Tastenkombination,
  Serververbindung und Soundauswahl. Dazu kommen geordnete typisierte Listen,
  Textzuordnungen, lesbare JSON-Strukturen und exakte Ganzzahlen.
- **Strenge Prüfung:** Definitionen, Grenzen und Werte werden streng geprüft, nie still
  angepasst; alle Fehler einer Datei werden gemeinsam gemeldet.
- **Overrides:** Definitionen anpassen, ergänzen, verschieben oder ausblenden, ohne sie zu
  ändern – ganz oder gar nicht, fachliche Vorgaben bleiben verbindlich.
- **Adapter:** Werte liegen dort, wo die Anwendung sie hält (Datei, Server, Objekt).
  Mitgeliefert ist ein `MemoryAdapter`; eigene Adapter laufen in Hintergrundthreads.
- **Sichtbare Zustände:** geändert, ausstehend, ungültig, abgelehnt, Konflikt, unklar,
  nicht verfügbar – erst die Antwort des Adapters gilt als Übernahme.
- **Rechte:** schreibgeschützte Werte, Berechtigungen und geschützte Bereiche mit
  Anmeldung oder externer Freigabe; Geheimwerte werden geschwärzt.
- **Autarke Einzelwidgets:** 26 Einzeldateien, die nur Python und PySide6 benötigen.
- **TestLab:** interaktive Vorführung aller Typen, Zustände und Fehlerfälle mit lokalem
  HTTP-Testserver.

![Generierte Einstellungen mit Grenzen, Auswahllisten, ausstehendem und schreibgeschütztem Wert](docs/assets/user-guide/zustaende_und_rechte.png)

## Voraussetzungen

- Python 3.11 oder neuer
- `PySide6-Essentials` ≥ 6.8 (wird mitinstalliert)
- optional für die Audiovorschau der Soundauswahl: Extra `audio` (`PySide6-Addons` ≥ 6.8)

Zur Laufzeit sind weder Internet noch Konto noch besondere Hardware nötig.

## Installation

Im Projektordner (Windows, PowerShell):

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install .
```

Mit Audiovorschau: `.venv\Scripts\python -m pip install ".[audio]"`. Aus einer lokalen
Wheel-Datei: `pip install dynamic_settings_widget-<version>-py3-none-any.whl`. Die veröffentlichte Version lässt sich mit
`pip install dynamic-settings-widget` oder `pip install "dynamic-settings-widget[audio]"` installieren. Details: [Installation](docs/user-guide/installation.md).

## Schnellstart

```python
from PySide6.QtWidgets import QApplication
from dynamic_settings_widget import (
    KeyMeta, MemoryAdapter, MemoryParameter, SettingsDialog, SettingsSession,
    default_registry, load_definitions,
)

DEFINITION = {
    "format": "dynamic-settings", "version": 1, "title": "Meine Einstellungen",
    "adapters": {"app": "Anwendung"}, "default_adapter": "app",
    "root": {"type": "page", "children": [
        {"id": "name", "type": "setting", "label": "Name", "datatype": "string", "bind": "name"},
        {"id": "volume", "type": "setting", "label": "Lautstärke", "datatype": "int",
         "widget": "slider_spin", "bind": "volume", "min": 0, "max": 100, "unit": "%"},
    ]},
}

app = QApplication([])
registry = default_registry()
loaded = load_definitions(DEFINITION, registry=registry)
adapter = MemoryAdapter("app", {
    "name": MemoryParameter(KeyMeta("string", writable=True), "Demo"),
    "volume": MemoryParameter(KeyMeta("int", writable=True), 40),
})
session = SettingsSession(loaded.tree, [adapter])
session.start()
SettingsDialog(session, registry, diagnostics=loaded.diagnostics).exec()
session.close()
```

Schritt für Schritt erklärt im [Schnellstart](docs/user-guide/schnellstart.md). Für
eingebettete Oberflächen gibt es `SettingsPanel` (mit Suche und Übernahmeleiste) und
`SettingsView` (nur die generierte Ansicht).

Ein Widget einzeln – als kopierte Einzeldatei, ohne dieses Paket:

```python
from slider_spin_box import SliderSpinBox   # nur diese eine Datei kopiert

gain = SliderSpinBox()
gain.configure(minimum=-20, maximum=20, step=0.5, precision=1, unit="dB")
gain.set_value(1.5)
gain.value_edited.connect(print)
```

## Beispiele

Lauffähige Beispiele in [`examples/`](examples), Aufruf z. B. mit
`python examples/minimaler_dialog.py`:

| Beispiel | Thema |
|---|---|
| [`minimaler_dialog.py`](examples/minimaler_dialog.py) | kleinste vollständige Verwendung |
| [`definition_aus_datei.py`](examples/definition_aus_datei.py) | JSON-Datei und Override (`--override`) |
| [`eingebettetes_panel.py`](examples/eingebettetes_panel.py) | `SettingsPanel` und `SettingsView` im eigenen Fenster |
| [`zustaende_und_rechte.py`](examples/zustaende_und_rechte.py) | Grenzen, Auswahllisten, Zustände, Konflikte, Rechte, Aktionen |
| [`katalog_layout.py`](examples/katalog_layout.py) | fachlicher Katalog und getrenntes Layout |
| [`verbindung_und_sound.py`](examples/verbindung_und_sound.py) | Serververbindung und Soundauswahl |
| [`eigener_adapter.py`](examples/eigener_adapter.py) | eigener Adapter mit JSON-Datei |
| [`eigener_typ.py`](examples/eigener_typ.py) | eigenes Widget und eigener Container |
| [`einzelne_widgets.py`](examples/einzelne_widgets.py) | Widgets mit installiertem Paket |
| [`einzelwidget_ohne_paket.py`](examples/einzelwidget_ohne_paket.py) | Einzeldateien ganz ohne Paket |

Das TestLab startet mit `python -m dynamic_settings_widget.testlab` bzw. `dynamic-settings-testlab`
(siehe [TestLab](docs/TESTLAB.md)). Das Offline-Profil `--profile structured` zeigt
Katalog und Layout für strukturierte Werte, exakte Zahlen, RESET und UNDO mit
eigenem In-Memory-Adapter.

## Grenzen

- Die Bibliothek erzeugt Oberflächen und verwaltet Übernahmen; **Speichern** ist Aufgabe
  des Adapters der Anwendung. Schreibrechte prüft immer der Adapter selbst.
- Oberflächensperren sind Komfort, keine Sicherheitsgrenze.
- `HotkeyEditor` bearbeitet nur Werte und registriert keine globalen Tastenkombinationen.
- Die Audiovorschau hängt von QtMultimedia, Codecs und einem Audiogerät ab.
- Der HTTP-Testserver und sein Protokoll dienen nur dem TestLab (nur `127.0.0.1`) und
  sind kein Vorschlag für produktive Server.
- Oberflächentexte der Bibliothek sind deutsch.

Weitere bekannte Grenzen: [Architektur](docs/ARCHITEKTUR.md#bekannte-grenzen).

## Dokumentation

- [Benutzerhandbuch](docs/user-guide/index.md) – Installation, Schnellstart, Integration,
  Szenarien, Einzelwidgets, Fehlersuche
- [Referenz](docs/reference/index.md) – öffentliche Klassen, Funktionen, Signale und Formate
- [Entwicklerleitfaden](docs/developer-guide/index.md) – Aufbau, Datenfluss, Erweiterungspunkte
- [Definitionsformat und Overrides](docs/DEFINITIONSFORMAT.md) ·
  [Katalog und Layout](docs/KATALOG_LAYOUT.md) · [Typenkatalog](docs/TYPENKATALOG.md)
- [Autarke Einzelwidgets](docs/EINZELWIDGETS.md) · [Widgets einzeln verwenden](docs/WIDGETS.md)
- [Eigene Adapter und Typen](docs/ERWEITERN.md) · [Editorvertrag](docs/EDITOR_VERTRAG.md) ·
  [Architektur](docs/ARCHITEKTUR.md)
- [TestLab und Testserver](docs/TESTLAB.md)
- [Migration von 1.2.0 auf 2.0.0](docs/MIGRATION_2.0.md)
- JSON-Schemata: [Definition](src/dynamic_settings_widget/data/settings_definition.schema.json),
  [Override](src/dynamic_settings_widget/data/settings_override.schema.json),
  [Katalog](src/dynamic_settings_widget/data/settings_catalog.schema.json),
  [Layout](src/dynamic_settings_widget/data/settings_layout.schema.json)

## Projektaufbau

```text
src/dynamic_settings_widget/
├── core/        Definitionen, Validierung, Overrides, Zustandsmodell (ohne Qt)
├── adapters/    Adaptervertrag, Thread-Ausführung, Speicheradapter
├── session.py   Sitzung: Übernahme, Konflikte, Berechtigungen, Bedienbarkeit
├── standalone/  autarke Einzeldatei-Widgets (je Datei ein Widget, nur stdlib + PySide6)
├── widgets/     Framework-Anbindung der Einzeldateien (Bridge), ValueEditor, Farben
├── ui/          Renderer, Container, Einstellungszeile, Dialog
├── data/        JSON-Schemata und Beispieldaten
└── testlab/     TestLab, Dummy, HTTP-Testserver und -adapter, Definitionen
tests/           automatisierte Tests
examples/        lauffähige Beispiele
docs/            Dokumentation
```

## Tests

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
```

```powershell
.venv\Scripts\python -m pytest
```

Die Tests laufen offscreen und benötigen weder Netz noch Anzeige.

## Lizenz

Dieses Projekt steht unter der MIT-Lizenz. Der vollständige Text steht in
[`LICENSE`](LICENSE); Copyright (c) 2026 marcosudau-vps.

Die 26 autarken Einzeldateien unter `src/dynamic_settings_widget/standalone/`
enthalten denselben MIT-Hinweis im Dateikopf. Wird eine dieser Dateien kopiert,
muss der Kopf einschließlich Copyright-, Erlaubnis- und Haftungstext mitgeführt
werden. PySide6/Qt ist eine separate Abhängigkeit und steht nicht unter dieser
Projektlizenz; beim Einfrieren oder Weitergeben von Qt-Bibliotheken sind die
dortigen Lizenzpflichten zu beachten.
