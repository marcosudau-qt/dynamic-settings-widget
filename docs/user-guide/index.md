# Benutzerhandbuch

Dieses Handbuch richtet sich an Python-Entwicklerinnen und -Entwickler, die in einer
PySide6-Anwendung Einstellungsoberflächen aus JSON erzeugen oder einzelne Widgets der
Bibliothek verwenden möchten. Es erklärt Installation, typische Nutzung und
Fehlersuche anhand lauffähiger Beispiele.

Vollständige Klassen-, Methoden- und Formatbeschreibungen stehen in der
[Referenz](../reference/index.md). Aufbau, Datenfluss und Erweiterungspunkte erklärt der
[Entwicklerleitfaden](../developer-guide/index.md).

## Kapitel

1. [Installation](installation.md) – Voraussetzungen, lokale Installation, optionales Audioextra
2. [Schnellstart](schnellstart.md) – der erste Einstellungsdialog in wenigen Minuten
3. [Integration in eine Anwendung](integration.md) – Dialog, eingebettetes Panel,
   JSON-Dateien, Overrides, Katalog und Layout, Adapter
4. [Typische Szenarien](szenarien.md) – Werte und Grenzen, Auswahllisten, Zustände,
   Rechte, Aktionen, Serververbindung, Soundauswahl, eigene Typen
5. [Einzelne Widgets](einzelwidgets.md) – Widgets mit installiertem Paket oder als
   kopierte Einzeldatei
6. [Fehlersuche](fehlersuche.md) – häufige Meldungen und ihre Ursachen

Weiterführende Seiten im Ordner `docs/`:

- [Definitionsformat und Overrides](../DEFINITIONSFORMAT.md)
- [Katalog und Layout](../KATALOG_LAYOUT.md)
- [Autarke Einzelwidgets – Übersicht und Minimalbeispiele](../EINZELWIDGETS.md)
- [Widgets einzeln verwenden – Optionen und Soundauswahl](../WIDGETS.md)
- [TestLab und HTTP-Testserver](../TESTLAB.md)
- [Eigene Adapter und eigene Typen](../ERWEITERN.md)

## Beispiele

Alle Beispiele liegen im Ordner [`examples/`](../../examples) des Repositorys. Sie
benötigen nur die Bibliothek, keine Netzwerkverbindung und keine Hardware.

| Datei | Zeigt |
|---|---|
| [`minimaler_dialog.py`](../../examples/minimaler_dialog.py) | kleinste vollständige Verwendung: Definition, Speicheradapter, Dialog |
| [`definition_aus_datei.py`](../../examples/definition_aus_datei.py) | Definition aus JSON-Datei, optional mit Override-Datei |
| [`eingebettetes_panel.py`](../../examples/eingebettetes_panel.py) | `SettingsPanel` und `SettingsView` in einem eigenen Hauptfenster |
| [`zustaende_und_rechte.py`](../../examples/zustaende_und_rechte.py) | Grenzen, Auswahllisten, Zustände, Konflikte, Rechte, Aktionen |
| [`katalog_layout.py`](../../examples/katalog_layout.py) | fachlicher Katalog und getrenntes Layout |
| [`verbindung_und_sound.py`](../../examples/verbindung_und_sound.py) | Serververbindung mit Test/Übernehmen und Soundauswahl |
| [`eigener_adapter.py`](../../examples/eigener_adapter.py) | eigener Adapter, der Werte in einer JSON-Datei speichert |
| [`eigener_typ.py`](../../examples/eigener_typ.py) | eigenes Widget und eigener Container |
| [`einzelne_widgets.py`](../../examples/einzelne_widgets.py) | einzelne Widgets mit installiertem Paket |
| [`einzelwidget_ohne_paket.py`](../../examples/einzelwidget_ohne_paket.py) | autarke Einzeldateien ganz ohne installiertes Paket |

Aufruf aus dem Projektordner, z. B. `python examples/minimaler_dialog.py`.
