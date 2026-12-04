# Mitwirken

Danke für das Interesse an `dynamic-settings-widget`. Dieses Dokument beschreibt,
wie Änderungen vorbereitet, geprüft und eingereicht werden.

> **Lizenz:** Das Projekt steht unter der MIT-Lizenz (siehe [`LICENSE`](LICENSE)).
> Beiträge gelten als unter dieser Lizenz eingereicht.

## Entwicklungsumgebung

Voraussetzung ist Python 3.11 oder neuer. Unter Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

Für die Audiovorschau des `SoundSelectionWidget` zusätzlich das Extra `audio`
installieren (`".[dev,audio]"`). Alle übrigen Funktionen benötigen nur
`PySide6-Essentials`.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Die Tests laufen offscreen und benötigen weder Netzwerk noch Anzeige, Audiogerät
oder Konto. Neue Tests müssen ebenso ohne reale Geräte, globale Hotkeys und
externe Dienste auskommen und dürfen nur temporäre Verzeichnisse beschreiben.

## Grundsätze für Änderungen

- **Autarke Einzeldateien:** Jede Datei unter `src/dynamic_settings_widget/standalone/`
  darf nur die Standardbibliothek und PySide6 importieren und niemals Code aus dem
  Paket `dynamic_settings_widget`. Sie muss als kopierte Einzeldatei lauffähig bleiben.
- **Keine neuen Laufzeitabhängigkeiten** ohne vorherige Abstimmung. Die
  Basisinstallation benötigt ausschließlich `PySide6-Essentials`; QtMultimedia
  bleibt optional (Extra `audio`).
- **Öffentliche API und JSON-Format** (Schemata unter `src/dynamic_settings_widget/data/`)
  nur abwärtskompatibel ändern oder die Änderung im Änderungsprotokoll als
  inkompatibel kennzeichnen.
- **Paketdaten:** Neue Ressourcen im Paket müssen in
  `[tool.setuptools.package-data]` der `pyproject.toml` eingetragen werden; sonst
  fehlen sie im Wheel. `MANIFEST.in` steuert nur das Quellarchiv.
- **Zeilenenden:** Das Repository nimmt keine Zeilenendenumwandlung vor
  (`.gitattributes`). Bestehende Dateien nicht neu normalisieren.
- **Sprache:** Bezeichner, Paketmetadaten und Commit-Betreff auf Englisch,
  ausführliche Dokumentation auf Deutsch.
- **Keine Geheimnisse und keine personenbezogenen Daten** in Code, Tests,
  Beispielen oder Protokollen. Zugangsdaten im TestLab sind ausschließlich
  Dummy-Werte.

## Paket bauen und prüfen

```powershell
.venv\Scripts\python -m pip install build twine
.venv\Scripts\python -m build
.venv\Scripts\python -m twine check --strict dist/*
```

Das Wheel muss alle JSON-Ressourcen, `py.typed` und die drei WAV-Dateien des
TestLabs enthalten.

## Änderungen einreichen

1. Kleine, thematisch abgegrenzte Commits mit aussagekräftiger Nachricht.
2. Vor dem Einreichen `python -m pytest` und `git diff --check` ausführen.
3. Nutzerrelevante Änderungen im aktuellen Eintrag von `CHANGELOG.md` ergänzen.
4. Sicherheitslücken nicht öffentlich melden, sondern wie in
   [SECURITY.md](SECURITY.md) beschrieben.
