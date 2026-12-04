# Migration von 1.2.0 auf 2.0.0

Diese Anleitung richtet sich an Anwendungen, die `dynamic-settings-widget` bisher als
internen Stand 1.2.0 eingebunden haben – insbesondere an den VoiceSTT-Client. **Der
VoiceSTT-Client wird in diesem Release nicht geändert.** Die Umstellung dort ist ein
separater Auftrag.

## Kurzfassung

| Punkt | 1.2.0 (intern) | 2.0.0 |
|---|---|---|
| Distributionsname | `dynamic-settings-widget` | **unverändert** `dynamic-settings-widget` |
| Importname | `dynamic_settings` | **`dynamic_settings_widget`** |
| Version | 1.2.0 | 2.0.0 |
| Lizenz | keine | MIT, Copyright (c) 2026 marcosudau-vps |
| Wheel-Datei | `dynamic_settings_widget-1.2.0-py3-none-any.whl` | `dynamic_settings_widget-2.0.0-py3-none-any.whl` |
| Einstiegspunkte | `dynamic_settings.testlab...` | `dynamic_settings_widget.testlab...` |
| Format-IDs der JSON-Dokumente | `dynamic-settings`, `dynamic-settings-override`, `dynamic-settings-catalog`, `dynamic-settings-layout` | **unverändert** |
| Konfigurations-/Override-Umgebungsvariable | `DYNAMIC_SETTINGS_OVERRIDE` | **unverändert** |

Die Umbenennung ist ein bewusster Import-API-Bruch. Sie behebt die Kollision mit der
fremden PyPI-Distribution `dynamic-settings` 0.1.0, die ebenfalls ein Top-Level-Paket
`dynamic_settings` installiert. Es gibt **kein** Alias-Paket `dynamic_settings`: Ein
solches Paket würde die fremde Distribution überschreiben und die Kollision nur
verdecken.

## 1. Abhängigkeit und Pin

1. Die Distribution bleibt `dynamic-settings-widget`. Ein bestehender Pin auf
   `dynamic-settings-widget==1.2.0` muss auf `==2.0.0` geändert werden.
2. Wenn die Anwendung aus einer lokalen Wheel-Datei oder einem Hash-Pin installiert,
   müssen Dateiname und SHA-256-Wert ersetzt werden:
   - Datei: `dynamic_settings_widget-2.0.0-py3-none-any.whl`
   - SHA-256: siehe `SHA256SUMS.txt` der finalen Releaseakte; die Datei wird beim
     Build erzeugt und ist nicht Teil dieses Quellbaums.
3. Alte 1.2.0-Wheels bleiben unverändert und können für einen Rollback weiter
   verwendet werden. Sie dürfen nicht neu gebaut werden.
4. `PySide6-Essentials>=6.8` bleibt die Laufzeitabhängigkeit. 2.0.0 wurde mit
   PySide6 6.8.3, 6.9.3, 6.10.3, 6.11.3, 6.12.0 und 6.12.1 unter Python 3.12.10
   geprüft; die vollständige Suite lief mit 6.8.3, 6.12.0 und 6.12.1.

## 2. Importe

Alle Importe des Pakets ändern sich. Beispiele:

```python
# vorher
from dynamic_settings import SettingsDialog, SettingsSession
from dynamic_settings.adapters import MemoryAdapter
from dynamic_settings.standalone import SliderSpinBox
from dynamic_settings.testlab import app

# nachher
from dynamic_settings_widget import SettingsDialog, SettingsSession
from dynamic_settings_widget.adapters import MemoryAdapter
from dynamic_settings_widget.standalone import SliderSpinBox
from dynamic_settings_widget.testlab import app
```

Auch indirekte Importe müssen angepasst werden:

- `dynamic_settings.core.*`, `dynamic_settings.ui.*`, `dynamic_settings.widgets.*`,
  `dynamic_settings.adapters.*`, `dynamic_settings.testlab.*`
- dynamische Importe über Zeichenketten, z. B.
  `importlib.import_module("dynamic_settings...")`
- `Entry-Points` und Startbefehle in eigenen Paketen, die auf
  `dynamic_settings...:main` zeigen
- Test- und Werkzeugskripte, die `dynamic_settings.__file__` oder
  `importlib.resources.files("dynamic_settings")` verwenden

`from dynamic_settings import ...` darf nach der Umstellung nicht mehr verwendet
werden; ein Shimming ist nicht vorgesehen.

## 3. Ressourcen und Pfade

- Ressourcen werden weiterhin über den Paketpfad geladen. Aus
  `dynamic_settings.__file__` wird `dynamic_settings_widget.__file__`, aus
  `importlib.resources.files("dynamic_settings")` wird
  `importlib.resources.files("dynamic_settings_widget")`.
- Unterpakete entsprechend: `dynamic_settings_widget.data`,
  `dynamic_settings_widget.testlab`, `dynamic_settings_widget.standalone`.
- Relative Ressourcenpfade (z. B. `data/settings_definition.schema.json`,
  `testlab/assets/sounds`) und ihre Bytes bleiben unverändert.
- `PYTHONPATH=src` funktioniert weiterhin, sofern auf `src/dynamic_settings_widget`
  gezeigt wird.

## 4. Öffentliche API und Formate

- Die öffentlichen Klassen, Funktionen und Signaturen bleiben unverändert; nur der
  Modulpräfix ändert sich.
- Die JSON-Format-IDs (`dynamic-settings`, `dynamic-settings-override`,
  `dynamic-settings-catalog`, `dynamic-settings-layout`), das Feld `version: 1` und
  alle Dokument-/Konfigurationsschlüssel bleiben unverändert. Sie sind **nicht** Teil
  der Importumstellung.
- Die Umgebungsvariable `DYNAMIC_SETTINGS_OVERRIDE` bleibt unverändert.
- `dynamic-settings-testlab` und `dynamic-settings-testserver` bleiben als
  Kommandozeilennamen erhalten; nur ihre Ziele zeigen auf das neue Paket.

## 5. Einzeldateien

Die 22 autarken Dateien unter `dynamic_settings_widget/standalone/` bleiben als
Einzeldateien kopierbar. Sie importieren das Paket nicht. Neu ist der vollständige
MIT-Hinweis im Dateikopf: Beim Kopieren muss dieser Kopf mitgeführt werden.

## 6. Smoke-Aufgaben für die Client-Umstellung

Nach dem Pin-Wechsel im Client:

1. Frische venv, `pip install dynamic-settings-widget==2.0.0` (oder lokale Wheel-Datei
   mit Hash), danach `python -c "import dynamic_settings_widget; print(dynamic_settings_widget.__version__)"`.
2. Sicherstellen, dass `import dynamic_settings` nirgends mehr im Client vorkommt
   (auch nicht in dynamischen Importen, Entry-Points oder Tests).
3. Client starten, Einstellungsdialog öffnen, Werte laden, ändern, übernehmen und
   schließen; geschützte Bereiche und Soundauswahl prüfen.
4. Die vom Client verwendeten JSON-Definitionen unverändert laden; Format-IDs nicht
   umbenennen.
5. TestLab starten (`dynamic-settings-testlab`) und die genutzten Szenarien öffnen.
6. Bei Paketierung (PyInstaller o. ä.) den neuen Paketpfad und die Ressourcen
   aufnehmen; die Qt-/PySide6-Lizenzhinweise bleiben davon unberührt.
7. Rollback: alten 1.2.0-Pin und das alte Wheel unverändert wiederverwenden.

## 7. Nicht Teil dieser Migration

- Keine Änderung am VoiceSTT-Client in diesem Release.
- Keine Änderung der JSON-Formate oder Konfigurationsschlüssel.
- Keine Veröffentlichung, kein Push und kein Tag ohne ausdrückliche Freigabe.
