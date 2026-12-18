# Änderungsprotokoll

Alle nennenswerten Änderungen an `dynamic-settings-widget` werden hier festgehalten.
Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [2.1.0] - unveröffentlicht

- Die Bibliothek prüft erweiterte Schreibbestätigungen anhand des gemeldeten wirksamen oder
  angeforderten Werts. Fehlt die Bestätigung, bleibt der Entwurf erhalten und
  die Session liest den Stand zurück. Bestätigte verzögerte Änderungen werden
  als ausstehend gemeldet.

### Neu

- Geordnete Text-, Ganzzahl- und Zahlenlisten, Textzuordnungen, JSON-Objekte und
  Objektlisten mit strukturierten Grenzen. Vier kopierbare Einzeldateien
  für Listen, Maps, lesbare JSON-Strukturen und exakte Ganzzahlen.
- Optionale Operationsmetadaten und deklarative Bindungsaktionen über den bestehenden
  Adapteraufruf. Optionale Quellen, Anwendungszustände, Feldfehler und bestätigte
  Folgewerte in Meldungen und Ergebnissen.
- Exakte Python-Ganzzahlen mit `exact_int`, einschließlich signed 64 Bit. Die
  bestehenden Qt-Zahleneditoren behalten ihre Darstellungsgrenzen.
- Offline-TestLab `--profile structured` mit Katalog, Layout und RAM-Adapter.

## [2.0.0] – 2026-12-04

- Release: GitHub-Ziel `marcosudau-qt/dynamic-settings-widget`. Der manuelle Workflow qualifiziert den festgelegten Default-Branch-Commit samt Wheel und sdist vor der Tag-Erzeugung. Dry Run ohne Tag/Upload; Freigabe an Version und Commit gebunden.

Bewusster Import-API-Bruch gegenüber dem internen Stand 1.2.0. Der
Distributionsname bleibt `dynamic-settings-widget`.

### Geändert

- **Importname:** Das Python-Paket heißt jetzt `dynamic_settings_widget` statt
  `dynamic_settings`. Alle Importe, Einstiegspunkte, Beispiele, Tests, Werkzeuge
  und die Dokumentation wurden umgestellt. Grund ist die Namenskollision mit der
  fremden PyPI-Distribution `dynamic-settings`, die ebenfalls
  `dynamic_settings` importiert. Ein Kompatibilitäts-Alias wird bewusst nicht
  ausgeliefert. Migrationshinweis: [`docs/MIGRATION_2.0.md`](docs/MIGRATION_2.0.md).
- Version 2.0.0 in `pyproject.toml` und `__version__`.
- Lizenz: MIT, Copyright (c) 2026 marcosudau-vps (PEP 639: `license = "MIT"`,
  `license-files = ["LICENSE"]`). Die Uploadsperre `Private :: Do Not Upload`
  entfällt; der Release-Guard prüft weiterhin Lizenz, Version, Tag, Commit und
  Freigabe.
- Alle 22 autarken Einzeldateien tragen den vollständigen MIT-Hinweis im
  Dateikopf.

### Behoben

- **Qt-Lebenszyklus (DSW-RV01):** `SettingRow.hideEvent` und die
  `eventFilter`-Implementierungen der Zahlen-Editoren tolerieren jetzt
  Qt-Ereignisse, die während der Widget-Konstruktion zugestellt werden. Unter
  Windows/PySide6 6.12.0 konnte ein solches Ereignis vor der Initialisierung der
  Python-Attribute einen nativen Zugriffsschutzfehler (0xC0000005) auslösen.

### Paketierung und Prüfung

- `MANIFEST.in` nimmt `scripts/` in das Quellarchiv auf, damit die vollständige
  Testsuite aus dem entpackten sdist läuft.
- Der Referenzcheck ist im CI-Workflow angebunden; der aktive Release-Workflow
  liegt als `.github/workflows/release.yml` vor, bleibt aber manuell und
  standardmäßig im Dry-Run.
- `.gitattributes` lässt `git diff --check` CR an Zeilenenden korrekt ignorieren,
  ohne die versionierten Bytes zu verändern.

Frühere Vorbereitungsnotizen (Paketmetadaten, `.gitignore`, Uploadsperre) sind in
den Eintrag 1.2.0 eingegangen und werden hier nicht als eigene Version geführt.

## [1.2.0] – qualifizierter Ausgangsstand

Interner Stand, mit dem die Bibliothek im VoiceSTT-Client qualifiziert wurde.
Nicht auf PyPI veröffentlicht.

- Deklarative Einstellungsoberflächen aus JSON-Definitionen mit Containern
  (`tabs`, `page`, `group`, `protected_group`, `collapsible`, `hbox`, `vbox`),
  Einstellungen, Aktionen, Infozeilen und Authentifizierungsfeld.
- 17 Editoren für 12 Datentypen (`string`, `secret`, `int`, `float`, `bool`,
  `choice`, `multi_choice`, `hotkey`, `color`, `font`, `path`, `connection`).
- 22 autarke Einzeldatei-Widgets unter `dynamic_settings_widget/standalone/`, die nur die
  Standardbibliothek und PySide6 verwenden.
- Overrides über `DYNAMIC_SETTINGS_OVERRIDE`, Diagnosen, Sitzungen mit Übernahme,
  Konflikterkennung und Berechtigungen; vier JSON-Schemata (Definition, Override,
  Katalog, Layout).
- Soundauswahl mit optionaler Vorschau über das Extra `audio` (PySide6-Addons).
- TestLab (`dynamic-settings-testlab`) mit lokalem HTTP-Testserver
  (`dynamic-settings-testserver`, nur `127.0.0.1`) und Offline-Profil `voice-v2`.
- Laufzeitvoraussetzungen: Python ≥ 3.11, `PySide6-Essentials` ≥ 6.8.
