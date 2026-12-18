# Referenz: Formate und Konfiguration

Dynamic Settings Widget liest JSON-Dokumente in vier Formaten, die alle mit `version: 1`
arbeiten. Dieses Kapitel ist der vollständige Namenskatalog; die erzählende Einführung
steht in [DEFINITIONSFORMAT.md](../DEFINITIONSFORMAT.md), [KATALOG_LAYOUT.md](../KATALOG_LAYOUT.md)
und [ERWEITERN.md](../ERWEITERN.md). Die vier Schemas liegen unter
[`src/dynamic_settings_widget/data/`](../../src/dynamic_settings_widget/data):

| Schema | Format | Zweck |
|---|---|---|
| `settings_definition.schema.json` | `dynamic-settings` | vollständige Definition |
| `settings_override.schema.json` | `dynamic-settings-override` | atomare Änderungsliste |
| `settings_catalog.schema.json` | `dynamic-settings-catalog` | fachlicher Katalog |
| `settings_layout.schema.json` | `dynamic-settings-layout` | Layout über einem Katalog |

Der Prüfer vergleicht die Schemafelder, Enum-Werte, Datentypen, Element- und Editornamen,
Optionen, Darstellungsfelder, Bedingungen und Override-Operationen mit den Konstanten und
Registrierungen im Code. Weicht eines ab, schlägt `check_reference.py` fehl.

## Datentypen

<!-- ref: shared:datatypes -->
Die zwölf eingebauten Datentypen sind fest im Code registriert. Ein eigener Editor kann
einen vorhandenen Datentyp verwenden; eine öffentliche Registry für **neue** Datentypen
gibt es nicht.

| Datentyp | Wert | Standardeditor | Zulässige Grenzen |
|---|---|---|---|
| `bool` | `true`/`false` | `checkbox` | keine |
| `int` | Ganzzahl, Betrag ≤ 2⁵³ | `int_spin` | `min`, `max`, `step`, `unit` |
| `float` | endliche Zahl | `float_spin` | `min`, `max`, `step`, `precision`, `unit` |
| `string` | Text | `text` | `min_length`, `max_length`, `pattern` |
| `secret` | verdeckter Text | `password` | `min_length`, `max_length`, `pattern` |
| `color` | `#RRGGBB`, optional `#AARRGGBB` | `color` | `alpha` |
| `font` | Schriftname | `font` | keine |
| `path` | lokaler oder externer Pfad | `path` | `min_length`, `max_length`, `pattern` |
| `hotkey` | eine Tastenkombination | `hotkey` | keine |
| `choice` | skalarer Auswahlwert | `dropdown` | `choices` |
| `multi_choice` | Liste eindeutiger skalarer Werte | `multi_choice` | `choices`, `min_items`, `max_items` |
| `connection` | Objekt `{address, endpoint}` | `server_connection` | keine |

`optional: true` erlaubt zusätzlich `null`. Der Wert `UNSET` ist davon getrennt und
bedeutet „noch nicht bekannt“.

### Grenzfelder

Die Datenklasse `Constraints` kennt die Felder `optional`, `min`, `max`, `step`,
`precision`, `unit`, `min_length`, `max_length`, `pattern`, `min_items`, `max_items`,
`alpha` und `choices`. Welche Felder ein Datentyp akzeptiert, steht in der Tabelle oben.
Lokale Definition und Adaptermetadaten werden geschnitten; es gilt die strengere Grenze.
Ein Widerspruch macht das Element schreibgeschützt und erzeugt eine Diagnose.

## Definitionsdokument

Ein Dokument hat die Felder `$schema`, `format`, `version`, `title`, `description`,
`adapters`, `default_adapter`, `presentation` und `root`. Pflicht sind `format`
(`dynamic-settings`), `version` (1) und `root`. Zusätzliche Felder mit Präfix `x-` sind
erlaubt. Maximale Verschachtelungstiefe: 40.

```json
{
  "$schema": "../../src/dynamic_settings_widget/data/settings_definition.schema.json",
  "format": "dynamic-settings",
  "version": 1,
  "title": "Beispiel",
  "adapters": {"app": "Anwendung"},
  "default_adapter": "app",
  "root": {
    "id": "root",
    "type": "vbox",
    "children": [
      {
        "id": "overlay.opacity",
        "type": "setting",
        "label": "Deckkraft",
        "datatype": "float",
        "bind": {"adapter": "app", "key": "overlay.opacity"},
        "min": 0,
        "max": 1,
        "step": 0.05
      }
    ]
  }
}
```

### Gemeinsame Elementfelder

Jedes Element kennt `id`, `name`, `type`, `label`, `description`, `help`, `order`,
`visible`, `enabled`, `read_only`, `permission`, `options`, `presentation` und `children`.
`id` ist dokumentweit eindeutig und stabil; `name` ist das Pfadsegment. Beide werden nicht
aus Anzeigenamen abgeleitet. Bedingungen verweisen auf `id`.

### Elementtypen

| Typ | Familie | Pflichtfelder | Kinder | Zweck |
|---|---|---|---|---|
| `setting` | setting | `bind`, `datatype` | keine | gebundener Wert |
| `action` | action | `action` | keine | registrierte Aktion |
| `info` | info | – | keine | Text, Wert, Status oder Ergebnis |
| `auth` | custom | `auth` | keine | Authentifizierung |
| `tabs` | container | – | Container | Register; `page`-Kinder erlaubt |
| `page` | container | – | beliebig | Registerseite |
| `group` | container | – | beliebig | beschriftete Gruppe |
| `protected_group` | container | `auth` | beliebig | Gruppe mit vererbter Sperre |
| `collapsible` | container | – | beliebig | ein-/ausklappbar |
| `hbox` | container | – | beliebig | waagerecht, umbrechend |
| `vbox` | container | – | beliebig | senkrecht |

### Einstellungen

`setting` verbindet `bind` (`{adapter, key}`) mit `datatype` und optional `widget`,
`default`, `apply`, `effect`, `choices_from` und `actions`. `apply` ist `manual`,
`immediate` oder `explicit`. `effect` beschreibt den Wirksamkeitszeitpunkt als Text; die
tatsächliche Wirksamkeit meldet der Adapter. `actions` enthält `test` und/oder `apply` als
Aktionsreferenz. Alle Grenzfelder aus der Datentyp-Tabelle stehen direkt am Element.

## Editor-Optionen

Optionen stehen unter `options` und werden vom Register geprüft. Ein unbekannter Name oder
falscher Typ ist ein Ladefehler. Die folgende Tabelle nennt jeden registrierten Namen.

| Editor | Datentyp | Optionen |
|---|---|---|
| `text` | `string` | `placeholder`, `multiline`, `lines` |
| `editable_label` | `string` | `placeholder` |
| `password` | `secret` | `placeholder`, `revealable` |
| `int_spin` | `int` | `inline_edit` |
| `float_spin` | `float` | `inline_edit` |
| `slider_spin` | `int`, `float` | `inline_edit`, `value_position` (`right`, `left`) |
| `hotkey` | `hotkey` | `require_modifier`, `suggestions`, `reserved`, `conflicts_from`, `conflict_policy` (`error`, `warn`) |
| `checkbox` | `bool` | `text` |
| `switch` | `bool` | `on_text`, `off_text` |
| `dropdown` | `choice` | `placeholder` |
| `choice_buttons` | `choice` | – |
| `multi_choice` | `multi_choice` | `lines`, `max_lines` |
| `color` | `color` | – (Alpha über `alpha` der Grenzen) |
| `font` | `font` | `preview`, `inherit_text` |
| `path` | `path` | `mode` (`open`, `save`, `directory`), `filter`, `placeholder`, `start_dir`, `check` (`none`, `warn`, `require`) |
| `sound_selection` | `string` | `bundled_path`, `resource_root`, `additional_paths`, `env_variable`, `auto_play`, `show_play_button`, `allow_none`, `recursive`, `volume`, `extensions` |
| `server_connection` | `connection` | `schemes`, `default_scheme`, `endpoints`, `allow_path`, `placeholder` |

Container- und Informationselemente haben eigene Optionen:

| Element | Optionen |
|---|---|
| `tabs` | `position` (`top`, `bottom`, `left`, `right`) |
| `page` | `scroll`, `spacing` |
| `group`, `hbox`, `vbox`, `protected_group` | `spacing` |
| `collapsible` | `expanded`, `spacing` |
| `action` | `button`, `show_result`, `primary` |
| `info` | `style` (`plain`, `info`, `success`, `warning`, `error`), `word_wrap` |

`conflicts_from` verweist auf eine Auswahlliste, `reserved` ist ein Mapping
Kombination → Besitzer. `sound_selection` löst relative Pfade gegen `resource_root` auf;
Einzelheiten: [WIDGETS.md](../WIDGETS.md#soundauswahl).

## Darstellung

`presentation` ist auf Dokument-, Container- und Elementebene erlaubt. Die aufgelöste
Form ist `Presentation`. Felder und Werte:

| Feld | Standard | Werte |
|---|---|---|
| `editor_mode` | `always_visible` | `always_visible`, `inline`, `expandable` |
| `exclusive_editing` | `true` | `bool` |
| `exclusive_scope` | `dialog` | `dialog`, `page`, `group` |
| `show_edit_button` | `true` | `bool` |
| `edit_on_value_click` | `true` | `bool` |
| `show_description` | `always` | `always`, `on_edit`, `never` |
| `show_status` | `true` | `bool` |
| `status_display` | `text` | `text`, `symbol` |
| `colorize_value` | `false` | `bool` |

Zusätzlich kennt das Dokument `by_datatype` und `by_widget` als Zuordnungen
Datentyp/Editor → Darstellungsvorgaben. Ein Element überschreibt Dokument und Container.

## Bedingungen

Eine Bedingung ist entweder ein Wahrheitswert, ein Vergleich oder eine Verknüpfung. Die
Operatoren sind `equals`, `not_equals`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`,
`contains`, `truthy` und `is_set`. `all`, `any` und `not` verknüpfen Teilbedingungen.

Eine Wertbedingung nennt `setting` (ID) und `of` mit `draft`, `requested` oder
`effective`. Die Statusbedingung `adapter_status` kennt `unknown`, `online` und `offline`.
Eine Berechtigungsbedingung prüft `permission`. Bedingungen werden bei jeder
Zustandsänderung neu ausgewertet; sie ändern nie Werte, nur Sichtbarkeit, Aktivierung und
Schreibschutz.

## Overrides

Ein Override-Dokument hat `$schema`, `format` (`dynamic-settings-override`), `version`,
`description` und `operations`. Die Operationen werden atomar angewendet: Ist eine
ungültig, bleibt die Basis vollständig erhalten und `LoadResult.override_error` nennt den
Grund.

| Operation | Pflichtfelder | Optional |
|---|---|---|
| `update` | `target`, `set` | – |
| `add` | `parent`, `element` | `before`, `after`, `index` |
| `move` | `target` | `parent`, `before`, `after`, `index`, `name` |
| `hide` | `target` | – |
| `show` | `target` | – |

`target` ist eine ID oder ein Layoutpfad. Geschützte Felder dürfen Overrides nicht
ersetzen: `id`, `bind`, `datatype`, `permission`, `children`, `catch_all`, `auth`,
`action`, `actions`, `choices_from` und `source`. Ebenso geschützt sind die Optionen
`schemes`, `default_scheme`, `endpoints`, `allow_path`, `require_modifier`, `reserved`,
`conflicts_from`, `conflict_policy` und `revealable`. Eine Auffanggruppe (`catch_all`) darf
nicht neu eingeführt und eine Katalogbindung nicht erneut angelegt werden.

Der Pfad zur Override-Datei kann über die Umgebungsvariable `DYNAMIC_SETTINGS_OVERRIDE`
gesetzt werden. Ein ausdrücklich übergebenes `override` ersetzt die Variable vollständig.

## Katalog und Layout

`dynamic-settings-catalog` hat `$schema`, `format`, `version`, `adapters`,
`default_adapter` und `entries`. Jeder Eintrag hat eine stabile fachliche `id` und ist
`setting`, `action` oder `info`; Bindungen, Datentyp, Grenzen, Standard, Beschreibung,
Berechtigung und Wirksamkeit stehen am Eintrag.

`dynamic-settings-layout` hat `$schema`, `format`, `version`, `title`, `description`,
`presentation` und `root`. Der Baum enthält Container und Referenzknoten mit eigener `id`
und `ref` auf die fachliche ID. `load_catalog_layout()` setzt beide zusammen und liefert
ein `LoadResult`, dessen `tree` wie eine Definition verwendbar ist.

```json
{
  "format": "dynamic-settings-layout",
  "version": 1,
  "root": {
    "id": "root",
    "type": "page",
    "children": [
      {"id": "layout.opacity", "type": "setting", "ref": "overlay.opacity"}
    ]
  }
}
```

## Schema- und Code-Abgleich

Der Prüfer kontrolliert unter anderem: Datentyp-Enums in Definitions- und Katalogschema,
`apply`-Werte, Dokumentfelder aller vier Schemas, gemeinsame Elementfelder, Editor-Beispiele,
Optionsnamen und -werte, Darstellungsfelder und -Enums, Bedingungsoperatoren, Wertquellen,
Adapterstatus, Override-Operationen und deren Felder sowie die tatsächliche Verwendung jeder
registrierten Option im Code. Jede Abweichung ist ein Befund, keine stillschweigende
Toleranz.

## Strukturwerte und Bindungsaktionen

`string_list`, `int_list` und `float_list` verwenden `typed_list`.
`string_map` ist Datentyp und Standardeditor für Textzuordnungen.
`object` und `object_list` verwenden `structure_view`. `exact_int` bearbeitet
`int` mit exakter Darstellung. `items`, `keys`, `values`, `properties`,
`required`, `additional_properties` und `unique_items` sind die zusätzlichen
Strukturgrenzen. `action.operation` und `action.setting` binden eine Aktion
an Adaptermetadaten und eine Einstellung.

Details und Beispiele stehen im [Definitionsformat](../DEFINITIONSFORMAT.md).
