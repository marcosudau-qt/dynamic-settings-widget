# Installation

## Voraussetzungen

| Komponente | Anforderung |
|---|---|
| Python | 3.11 oder neuer |
| Qt-Bindung | `PySide6-Essentials` ≥ 6.8 (wird automatisch installiert) |
| Optional: Audiovorschau | Extra `audio` → `PySide6-Addons` ≥ 6.8 (QtMultimedia) |
| Betriebssystem | jedes von PySide6 unterstützte System; Beispiele und Befehle hier für Windows/PowerShell |

Zur Laufzeit sind weder Internet noch Konto noch besondere Hardware nötig.

> **Hinweis zum Veröffentlichungsstand:** Die Bibliothek ist derzeit **nicht** auf PyPI
> veröffentlicht. Installiert wird aus einem lokalen Quellstand oder aus einer lokal
> vorliegenden Wheel-Datei. Sobald ein Release freigegeben ist, wird hier der
> Installationsbefehl aus PyPI ergänzt.

## Virtuelle Umgebung anlegen

Im Projektordner (Windows, PowerShell):

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\Activate.ps1
```

Unter Linux/macOS entsprechend `python3 -m venv .venv` und `source .venv/bin/activate`.
Die folgenden Befehle gehen von einer aktivierten Umgebung aus.

## Bibliothek installieren

Aus dem Quellstand (Ordner mit `pyproject.toml`):

```powershell
python -m pip install .
```

Aus einer lokalen Wheel-Datei (Dateiname je nach Version):

```powershell
python -m pip install .\dynamic_settings_widget-<version>-py3-none-any.whl
```

Die Distribution heißt `dynamic-settings-widget`, das importierte Paket `dynamic_settings_widget`:

```powershell
python -c "import dynamic_settings_widget; print(dynamic_settings_widget.__version__)"
```

Die Umstellung von 1.2.0 (Importname, Pins, Client-Smoke-Tests) beschreibt
[`MIGRATION_2.0.md`](../MIGRATION_2.0.md).

## Optionales Audioextra

Die Soundauswahl (`SoundSelectionWidget`, Widget `sound_selection`) funktioniert mit der
Basisinstallation. Nur die **Vorschau** (Play-Knopf) braucht QtMultimedia aus
`PySide6-Addons`:

```powershell
python -m pip install ".[audio]"
```

Bei Installation aus einer Wheel-Datei entsprechend
`python -m pip install ".\dynamic_settings_widget-<version>-py3-none-any.whl[audio]"`.

Ohne das Extra bleibt die Auswahl bedienbar; der Vorschauknopf ist deaktiviert und die
Zeile nennt die fehlende Komponente. Welche Formate tatsächlich abspielbar sind, hängt
vom Qt-Multimedia-Backend, den Codecs und einem vorhandenen Audiogerät ab.

## Entwicklung und Tests

Für Arbeiten am Projekt selbst (Tests, Beispiele aus dem Quellbaum):

```powershell
python -m pip install -e ".[dev]"
```

```powershell
python -m pytest
```

Die Tests laufen offscreen und benötigen weder Netz noch Anzeige.

## Installierte Programme

Die Installation legt zwei Startbefehle an:

| Befehl | Zweck |
|---|---|
| `dynamic-settings-testlab` | TestLab: interaktive Vorführ- und Prüfoberfläche (siehe [TestLab](../TESTLAB.md)) |
| `dynamic-settings-testserver` | lokaler HTTP-Testserver nur für das TestLab |

Gleichwertig: `python -m dynamic_settings_widget.testlab` und
`python -m dynamic_settings_widget.testlab.http_server`. Im Quellstand starten
`start_testlab.bat` und `start_testserver.bat` dieselben Programme aus `.venv`.

## Einzelwidgets ganz ohne Installation

Jedes Widget aus `src/dynamic_settings_widget/standalone/` ist eine eigenständige Datei, die nur
Python und PySide6 benötigt. Sie kann ohne Installation dieses Pakets in ein eigenes
Projekt kopiert werden – siehe [Einzelne Widgets](einzelwidgets.md).

Weiter mit dem [Schnellstart](schnellstart.md).
