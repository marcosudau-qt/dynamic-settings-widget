# Schnellstart

Ziel: ein vollständiger Einstellungsdialog mit zwei Einstellungen, deren Werte im
Arbeitsspeicher liegen. Voraussetzung ist eine [Installation](installation.md).

## 1. Programm anlegen

Speichere den folgenden Code als `schnellstart.py`:

```python
from PySide6.QtWidgets import QApplication

from dynamic_settings_widget import (
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    SettingsDialog,
    SettingsSession,
    default_registry,
    load_definitions,
)

# 1. Was angezeigt wird: die Definition (hier als Python-Dict, ebenso als JSON-Datei möglich)
DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Meine Einstellungen",
    "adapters": {"app": "Anwendung"},
    "default_adapter": "app",
    "root": {
        "type": "page",
        "children": [
            {"id": "name", "type": "setting", "label": "Name", "datatype": "string", "bind": "name"},
            {
                "id": "volume",
                "type": "setting",
                "label": "Lautstärke",
                "datatype": "int",
                "widget": "slider_spin",
                "bind": "volume",
                "min": 0,
                "max": 100,
                "unit": "%",
            },
        ],
    },
}

app = QApplication([])
registry = default_registry()
loaded = load_definitions(DEFINITION, registry=registry)

# 2. Woher die Werte kommen: ein Adapter (hier im Arbeitsspeicher)
adapter = MemoryAdapter(
    "app",
    {
        "name": MemoryParameter(KeyMeta("string", writable=True), "Demo"),
        "volume": MemoryParameter(KeyMeta("int", writable=True), 40),
    },
)

# 3. Die Sitzung verbindet Definition und Adapter; der Dialog zeigt sie an
session = SettingsSession(loaded.tree, [adapter])
session.start()
SettingsDialog(session, registry, diagnostics=loaded.diagnostics).exec()
session.close()

print("Gespeichert:", {key: p.value for key, p in adapter.parameters.items()})
```

## 2. Starten

```powershell
python schnellstart.py
```

Es öffnet sich ein Dialog mit Suchfeld, den beiden Einstellungen und den Schaltflächen
**Neu laden**, **OK**, **Abbrechen** und **Übernehmen**.

## 3. Ausprobieren

1. Den Namen ändern: Die Zeile wird als geändert markiert, **Übernehmen** wird aktiv.
2. **Übernehmen** klicken: Der Entwurf geht an den Adapter. Erst nach dessen Antwort gilt
   der Wert als übernommen.
3. Die Lautstärke ändern und **Abbrechen** klicken: Der nicht übernommene Entwurf wird
   verworfen, bereits Übernommenes bleibt.
4. Nach dem Schließen gibt das Programm die gespeicherten Werte aus.

## Was ist passiert?

| Baustein | Aufgabe |
|---|---|
| Definition | beschreibt Struktur, Beschriftungen, Datentypen und Grenzen. Format: [Definitionsformat](../DEFINITIONSFORMAT.md) |
| `default_registry()` | kennt alle eingebauten Elemente und Widgets; eigene können ergänzt werden |
| `load_definitions()` | prüft die Definition streng und meldet alle Fehler gemeinsam |
| Adapter | liest und schreibt die tatsächlichen Werte und prüft Schreibrechte selbst |
| `SettingsSession` | verwaltet Entwürfe, Übernahme, Zustände und Berechtigungen – unabhängig von der Oberfläche |
| `SettingsDialog` | die erzeugte Oberfläche; ebenso einbettbar als `SettingsPanel` oder `SettingsView` |

Wichtig: `KeyMeta(..., writable=True)` ist nötig, damit ein Wert bearbeitbar ist. Ohne diese
Angabe zeigt die Oberfläche den Wert schreibgeschützt an.

Ein gleichwertiges Programm liegt als [`examples/minimaler_dialog.py`](../../examples/minimaler_dialog.py)
im Repository. Weiter mit der [Integration in eine Anwendung](integration.md).
