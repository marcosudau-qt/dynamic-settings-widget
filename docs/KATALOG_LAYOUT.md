# Fachlicher Katalog und Layout

DSW verarbeitet Katalog und Layout über denselben Parser, Override-Lader und Renderer wie die kombinierte Definition. Beide Formate beginnen mit `version: 1`.

| Quelle | Inhalt |
| --- | --- |
| `dynamic-settings-catalog` | `entries` ordnet stabilen fachlichen IDs jeweils `setting`, `action` oder `info` zu. Bindungen, Datentyp, Grenzen, Standardwerte, fachliche Beschreibung, Berechtigung und Wirksamkeit stehen am Eintrag. Diese IDs werden auch in fachlichen Aktionsparametern (`params_from`) und Informationsquellen (`source.action_result`) verwendet. Eine Bindungsoperation
verwendet `action.setting` als fachliche ID. |
| `dynamic-settings-layout` | `root` enthält Container und Referenzknoten mit eigener `id` sowie `ref` auf die fachliche ID. Platzierung, Anzeigename, Editorwahl, Darstellungsoptionen und UI-Bedingungen verwenden Layout-IDs. |

```python
from pathlib import Path
from dynamic_settings_widget import default_registry, load_catalog_layout

data = Path("src/dynamic_settings_widget/data")
definition = load_catalog_layout(
    data / "example_catalog.json", data / "example_layout.json",
    registry=default_registry(), use_env=False,
)
# definition.tree und definition.diagnostics an die übliche Session/Ansicht übergeben
```

[Beispielkatalog](../src/dynamic_settings_widget/data/example_catalog.json) · [Beispiellayout](../src/dynamic_settings_widget/data/example_layout.json) · [Katalogschema](../src/dynamic_settings_widget/data/settings_catalog.schema.json) · [Layoutschema](../src/dynamic_settings_widget/data/settings_layout.schema.json)

Die Eingaben können UTF-8-Dateien oder Python-Mappings sein. `catalog_from_description(adapter_name, description)` erstellt ein Mapping aus `AdapterDescription` und `KeyMeta`. Konfliktträchtige oder ungültige Schlüssel werden stabil als `key.` mit UTF-8-Hexkodierung abgebildet. Verbindungsparameter aus bloßen Metadaten sind schreibgeschützt. Ein Host ergänzt eine ausdrücklich konfigurierte Übernahmeaktion, wenn er sie editierbar anbietet.

Der Lader liefert einen `LoadResult` mit kombiniertem DSW-v1-Dokument (`raw`), Elementbaum und Diagnosen. Fehlende oder wiederholte Referenzen, doppelte fachliche Bindungen und widersprüchliche Layout- oder Editorangaben werden diagnostiziert. Für eine referenzierte Aktion müssen ihre fachlichen Parameterquellen im Layout platziert sein. Dasselbe gilt für eine Aktion, auf die eine Informationszeile verweist.

Ein Layout darf eine vorhandene fachliche Bindung, Berechtigung, Option mit fachlicher Wirkung oder Grenze nicht ersetzen. Overrides gelten auf dem zusammengesetzten Dokument und adressieren Layout-IDs beziehungsweise Pfade. Hinzugefügte Elemente dürfen keine Katalogbindung oder Katalogaktion erneut anlegen. Die tatsächlichen Adaptermetadaten gelten zusätzlich und bleiben maßgeblich.
Das Layout kann für einen `int`-Eintrag `exact_int` wählen. Bei einer gebundenen
Aktion löst der Lader die fachliche Ziel-ID in die platzierte Layout-ID auf.
Fähigkeiten und Operationsrechte kommen aus den Adaptermetadaten. Definition und Metadaten können Standards enthalten. Aktuelle Werte und Revisionen stammen aus Adaptermeldungen und der Session.
