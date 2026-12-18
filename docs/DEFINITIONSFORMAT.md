# Definitionsformat (Version 1)

UTF-8-JSON, streng gelesen: doppelte Schlüssel, `NaN`/`Infinity` und unbekannte
Felder sind Fehler. Alle Fehler einer Datei werden gemeinsam gemeldet; eine
fehlerhafte Basis ergibt nie einen teilweisen Dialog. Eigene Zusatzangaben sind
in Feldern mit dem Präfix `x-` erlaubt.

## Dokument

```json
{
  "format": "dynamic-settings",
  "version": 1,
  "title": "Einstellungen",
  "adapters": { "app": "Anwendung", "server": "Server" },
  "default_adapter": "app",
  "root": { "type": "tabs", "children": [] }
}
```

`adapters` deklariert alle verwendbaren Adapternamen. `root` ist ein beliebiger
Container mit der festen ID `root` und dem Pfad `/`.

## Elemente: Identität, Position, Bindung

| Feld | Bedeutung |
|---|---|
| `id` | **Pflicht.** Dauerhafte, dokumentweit eindeutige Identität. `auto.*` ist reserviert. |
| `name` | Segment des Layoutpfads; Standard: letzter Punktabschnitt der `id`. Unter Geschwistern eindeutig. |
| `type` | Elementtyp (siehe unten) |
| `label`, `description`, `help` | Anzeigename, Hinweistext, Tooltip |
| `order` | Sortierwert; ohne Angabe gilt (Listenindex + 1) · 10 |
| `visible`, `enabled`, `read_only` | `true`/`false` oder eine Bedingung |
| `permission` | `{adapter, scope}`: ohne diese Berechtigung gesperrt |
| `options` | typabhängige Darstellungsoptionen |
| `children` | untergeordnete Elemente (nur Container) |

Der Layoutpfad ergibt sich aus den Namen, z. B.
`/client/general/hotkeys/primary_key`, und ist unabhängig von Anzeigenamen.
Identität (`id`), Position (Pfad) und Datenbindung (`bind`) sind getrennt:
Verschieben ändert weder Wert noch Adapterzuordnung.

`enabled`, `read_only`, `permission` und geschützte Container wirken auf alle
Nachfahren. Sperrgründe werden vereinigt, nie ersetzt.

## Elementtypen

| Typ | Zweck | Optionen |
|---|---|---|
| `tabs` | Register; Kinder müssen Container sein | `position`: `top`, `bottom`, `left`, `right` |
| `page` | Seite, nur in `tabs` (bzw. Typen mit `hosts_pages`) oder als Wurzel | `scroll`, `spacing` |
| `group` | beschriftete Gruppe | `spacing` |
| `protected_group` | Gruppe mit Authentifizierung, Feld `auth` | `spacing` |
| `collapsible` | aufklappbare Gruppe | `expanded`, `spacing` |
| `hbox` | nebeneinander (bei Platzmangel untereinander) | `spacing` |
| `vbox` | untereinander | `spacing` |
| `setting` | Einstellung | je Widget |
| `action` | Schaltfläche mit Aktion | `button`, `show_result`, `primary` |
| `info` | Text, Hinweis, Status, Ergebnis | `style`: `plain`, `info`, `success`, `warning`, `error`; `word_wrap` |
| `auth` | Authentifizierungsbereich als eigenes Element | – |

Eigene Typen siehe [ERWEITERN.md](ERWEITERN.md).

## Einstellungen

```json
{
  "id": "audio.gain",
  "type": "setting",
  "label": "Verstärkung",
  "datatype": "float",
  "widget": "slider_spin",
  "bind": { "adapter": "app", "key": "audio.gain" },
  "min": -20, "max": 20, "step": 0.5, "precision": 1, "unit": "dB",
  "default": 0,
  "effect": "next_activation"
}
```

`bind` darf kurz als Text geschrieben werden (dann gilt `default_adapter`).

| Datentyp | JSON-Wert | Widgets (Standard zuerst) | Grenzen |
|---|---|---|---|
| `bool` | true/false | `checkbox`, `switch` | – |
| `int` | exakte Ganzzahl | `int_spin`, `slider_spin` | `min`, `max`, `step`, `unit` |
| `float` | endliche Zahl | `float_spin`, `slider_spin` | `min`, `max`, `step`, `precision`, `unit` |
| `string` | Text | `text`, `editable_label`, `sound_selection` | `min_length`, `max_length`, `pattern` |
| `secret` | Text (nie lesbar) | `password` | `min_length`, `max_length`, `pattern` |
| `color` | `#RRGGBB`, mit `alpha` auch `#AARRGGBB` | `color` | `alpha` |
| `font` | Name der Schriftart | `font` | – |
| `path` | Text | `path` | `min_length`, `max_length`, `pattern` |
| `hotkey` | z. B. `Ctrl+Alt+K` | `hotkey` | – |
| `choice` | Text, Zahl oder bool | `dropdown`, `choice_buttons` | `choices` |
| `multi_choice` | Liste davon | `multi_choice` | `choices`, `min_items`, `max_items` |
| `connection` | `{address, endpoint}` | `server_connection` | – |

Weitere Felder:

- `optional: true` erlaubt „nicht gesetzt“ (`null`). Ohne `optional` ist ein Wert
  erforderlich; leerer Text ist ein Wert – mit `min_length: 1` wird er verboten.
- `choices`: Liste von Werten oder `{value, label, description}`.
- `choices_from`: vom Adapter gelieferte Liste, `"name"` oder `{adapter, list}`.
- `apply`: `manual` (Übernehmen/OK), `immediate` (sofort, entprellt),
  `explicit` (nur über `actions.apply`, Standard bei `connection`).
- `effect`: `immediate`, `next_activation`, `reconnect`, `restart` oder freier
  Text. Reine Information – maßgeblich ist die Antwort des Adapters.
- `actions`: `{test, apply}` für Verbindungen.
- `default`: Definitionsstandard (nicht für `secret`).

Werte werden strikt geprüft und nie still umgewandelt oder gekappt: `5.0` ist
keine Ganzzahl, `1` kein Wahrheitswert. Meldet ein Adapter einen Wert außerhalb
der Grenzen, wird er unverändert angezeigt und als ungültig markiert.

### Widget-Optionen

| Widget | Optionen |
|---|---|
| `text` | `multiline`, `lines`, `placeholder` |
| `editable_label` | `placeholder` – Text als Beschriftung, Doppelklick/F2/Stift öffnet das Eingabefeld |
| `password` | `revealable`, `placeholder` |
| `int_spin`, `float_spin` | `inline_edit` – kompakte Wertanzeige, Klick/Eingabe/F2 öffnet die Spinbox |
| `slider_spin` | `inline_edit`, `value_position` (`right` Standard, `left`) |
| `hotkey` | `require_modifier`, `suggestions`, `reserved` (`{Kombination: Beschreibung}`), `conflicts_from` (wie `choices_from`), `conflict_policy` (`error`/`warn`) |
| `checkbox` | `text` |
| `switch` | `on_text`, `off_text` |
| `dropdown` | `placeholder` |
| `multi_choice` | `lines` (Mindesthöhe in Zeilen), `max_lines` (Höhenbegrenzung; ohne Angabe wächst die Liste mit den Optionen) |
| `font` | `preview`, `inherit_text` (Text für „keine eigene Auswahl“, Standard „Systemstandard“) |
| `path` | `mode` (`open`/`save`/`directory`), `filter`, `placeholder`, `start_dir`, `check` (`none`/`warn`/`require`) |
| `server_connection` | `schemes`, `default_scheme`, `endpoints`, `allow_path`, `placeholder` |

Hinweise zu einzelnen Optionen:

- **`multi_choice`**: Die Liste zeigt standardmäßig alle Optionen ohne eigene Scrollfläche
  und passt ihre Höhe an, wenn sich die Optionen ändern. `lines` war früher die feste
  Höhe und ist jetzt die Mindesthöhe – bestehende Definitionen bleiben gültig. Für sehr
  lange Listen begrenzt `max_lines` die Höhe; erst dann scrollt die Liste selbst.
- **`path` mit `check`**: `warn` zeigt einen Hinweis, `require` macht ein Problem zum
  Eingabefehler, der die Übernahme blockiert. Geprüft werden nur lokale absolute Pfade
  (`open`: Datei vorhanden, `directory`: Ordner vorhanden, `save`: Elternordner vorhanden,
  kein Ordner). Netzwerkpfade, URLs und relative Pfade werden nicht geprüft. Ein Override
  darf `check` nur verschärfen (`none` < `warn` < `require`). Die Prüfung ersetzt keine
  Prüfung im Adapter.
- **`font`**: Ohne eigene Auswahl zeigt der Editor die geltende Standardschrift – den
  `default` der Definition, sonst die Anwendungsschrift. Bei `optional` heißt der Eintrag
  „Systemstandard (Schriftname)“ (Text über `inherit_text`). Nicht installierte Schriften
  bleiben gewählt und werden gekennzeichnet.
- **`editable_label`** ist eine kompakte Alternative zu `text` für kurze Namen; der Wert
  gilt erst nach Bestätigung im Feld (Eingabe oder Fokuswechsel) als Entwurf.

### Strukturierte Werte und Editorgrenzen

| Datentyp | JSON-Wert | Standardeditor | Strukturgrenzen |
|---|---|---|---|
| `string_list` | geordnete Liste aus Texten | `typed_list` | `items`, `min_items`, `max_items`, `unique_items` |
| `int_list` | geordnete Liste aus exakten Ganzzahlen | `typed_list` | dieselben Listenfelder |
| `float_list` | geordnete Liste aus endlichen Zahlen | `typed_list` | dieselben Listenfelder |
| `string_map` | Objekt mit Textschlüsseln und Textwerten | `string_map` | `keys`, `values`, `min_items`, `max_items` |
| `object` | JSON-Objekt | `structure_view` (lesend) | `properties`, `required`, `additional_properties`, `min_items`, `max_items` |
| `object_list` | geordnete Liste aus JSON-Objekten | `structure_view` (lesend) | dieselben Listenfelder |

`items`, `keys` und `values` übernehmen den Typ aus dem umgebenden Datentyp.
Einträge in `properties` benötigen ein `datatype` für `bool`, `int`, `float`,
`string` oder einen der strukturierten Typen. Die zugehörigen Grenzen verwenden
dieselben Feldnamen wie oben, zum Beispiel `min`, `max`, `min_length`, `pattern`
oder `optional` für einzelne Objekteigenschaften. `required` benennt Felder, die
vorhanden sein müssen. `additional_properties: false` beschränkt das Objekt auf
die deklarierten Eigenschaften. `min_items` und `max_items` zählen bei Objekten
Felder. Namen unbekannter oder unpassender Grenzen führen zu einer Diagnose.
Zusätzliche Adaptergrenzen gelten gemeinsam mit den lokalen Grenzen.
Overrides können verschachtelte Regeln hinzufügen. Für bereits definierte
`items`, `keys`, `values` und `properties` verlangt der Schutzvergleich dieselbe
verschachtelte Regel. Die Anzahlgrenzen und übrigen Strukturfelder können
innerhalb der erlaubten Vergleichsregeln verschärft werden.

```json
{
  "id": "intervals", "type": "setting", "datatype": "float_list",
  "bind": "intervals", "min_items": 1, "items": {"min": 0.0, "max": 60.0},
  "default": [0.125, 1.5, 0.125]
}
```

Duplikate in geordneten Listen sind erlaubt, solange `unique_items` fehlt oder
`false` ist. `multi_choice` bleibt eine Auswahlmenge. In `float_list` behält ein
ganzzahliger JSON-Eintrag seinen Typ. `1.0` bleibt Float und `1` bleibt Int.
`null` erfordert `optional: true`, leere Container sind eigene Werte.
`UNSET` bezeichnet einen unbekannten Zustand zur Laufzeit. Numerische JSON-Tokens
mit Nachkommastelle oder Exponent müssen in der kürzesten Python-Float-Darstellung
denselben Dezimalwert ergeben. Nichtendliche, unterlaufende und übergenaue Eingaben
werden diagnostiziert.

Wähle für exakte große Zahlen `exact_int`. Kombiniere `"datatype": "int"` mit `"widget": "exact_int"`.
Der Standard `int_spin` und der Integer-Slider behalten ±2⁵³. Die bestehenden
Qt-Dezimaleditoren arbeiten bis ±10¹⁵ mit ihrer konfigurierten Anzeigepräzision
oder der von `step` abgeleiteten Stellenzahl. Bei unpassenden Werten oder Grenzen
sperrt die Session die Bearbeitung und zeigt eine Diagnose. Der bestätigte
Adapterwert bleibt erhalten.

## Bedingungen

Reine Daten, keine Ausdrücke:

```json
{
  "all": [
    { "setting": "feedback.led", "equals": true },
    { "any": [
      { "setting": "feedback.brightness", "gt": 0 },
      { "not": { "adapter": "server", "status": "offline" } }
    ] },
    { "permission": { "adapter": "server", "scope": "admin" } }
  ]
}
```

Operatoren: `equals`, `not_equals`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`,
`contains`, `truthy`, `is_set`. `of` wählt die Wertquelle: `draft` (Standard),
`requested`, `effective`. `setting` ist immer eine Element-ID, damit Verschieben
keine Bedingung bricht. Vergleiche mit nicht verfügbaren Werten sind falsch
(`not` kehrt auch das um). Geheimwerte lassen nur `truthy` und `is_set` zu.

## Aktionen und Informationen

Ein Aktionselement kann eine benannte Adapterfähigkeit an eine Einstellung binden.

```json
{
  "id": "reset_aliases", "type": "action", "label": "Aliase zurücksetzen",
  "action": {"operation": "reset", "setting": "aliases"}
}
```

`setting` verweist auf eine Einstellungs-ID und `operation` auf einen Eintrag in
`KeyMeta.operations`. Adapter und Invoke-Name kommen aus dieser Bindung und ihren
Metadaten. `params` und `params_from` liefern zusätzliche Eingaben. `key`,
`operation` und bei Revisionspflicht `base_revision` werden von der Session gesetzt.
SET bleibt bei `write`. Eine Aktion kann per `enabled`, `read_only`, `permission`
und den bestehenden Gruppenregeln weiter eingeschränkt werden.

```json
{
  "id": "audio.test",
  "type": "action",
  "label": "Mikrofon testen",
  "confirm": "Test starten?",
  "action": { "adapter": "app", "name": "mic_test", "params": { "seconds": 2 }, "params_from": { "gain": "audio.gain" } }
}
```

Ohne `adapter` ist es eine in der Anwendung mit `session.register_action()`
registrierte Aktion (`"action": "open_logs"`). `params_from` übergibt angezeigte
Werte anderer Einstellungen.

`info` zeigt `text` oder genau eine `source`: `{"value": <bind>}`,
`{"adapter_status": "name"}` oder `{"action_result": "<action-id>"}`.

## Geschützte Bereiche

```json
{
  "id": "admin",
  "type": "protected_group",
  "label": "Serverstandards",
  "auth": {
    "adapter": "server",
    "scope": "admin",
    "mode": "credentials",
    "locked_display": "disabled",
    "fields": [ { "name": "user", "label": "Benutzer", "secret": false }, { "name": "key", "label": "Schlüssel" } ]
  },
  "children": []
}
```

- `mode`: `credentials` (Eingabe und Prüfung) oder `external` (Adapter meldet die
  Berechtigung).
- `locked_display`: `disabled`, `hidden` oder `read_only`.

Zugangsdaten gehören nie in Definitionen oder Overrides; Parameter mit
entsprechenden Namen und Standardwerte für `secret` werden abgelehnt.

## Metadaten und Auffanggruppe

Adapter dürfen verbindliche Metadaten liefern. Es gilt stets die strengere
Grenze; nicht vom Adapter als beschreibbar gemeldete Parameter sind
schreibgeschützt. Unverträgliche Typen werden nicht editierbar dargestellt.

Ein Container mit `"catch_all": {"adapter": "server", "include": ["extra.*"]}`
nimmt Parameter ohne eigene Darstellung auf. `include` verwendet die Muster
`*`, `?`, `[…]`.

## Beispiel für Soundauswahl

```json
{
  "id": "notification_sound",
  "type": "setting",
  "label": "Benachrichtigungston",
  "datatype": "string",
  "widget": "sound_selection",
  "bind": { "adapter": "app", "key": "notification_sound" },
  "optional": true,
  "options": {
    "bundled_path": "assets/sounds",
    "additional_paths": ["assets/extra_sounds"],
    "env_variable": "APP_SOUND_PATHS",
    "auto_play": false,
    "show_play_button": true,
    "recursive": true,
    "volume": 0.8,
    "extensions": [".wav", ".mp3", ".ogg"]
  }
}
```

Der Host setzt für relative Ordner `default_registry(resource_root=...)` oder
`options.resource_root`. Der explizite Pfad in `options` hat Vorrang. `optional`
und die Adapter-Constraints bestimmen, ob „Kein Sound“ auswählbar ist. `allow_none`
ist als boolesche Option zulässig und hat in JSON keine Wirkung auf diese Regel.
Ein gespeichertes `null` bedeutet explizit „Kein Sound“. Ein unbekannter Adapterwert
bleibt intern `UNSET`. `options` kann in Overrides zusammengeführt werden. Der
Parser validiert anschließend alle Soundoptionen am vollständigen Element, einschließlich
Typen, Dateiendungen und der Lautstärke von 0 bis 1. [Alle Soundoptionen](WIDGETS.md#soundauswahl)

## Overrides

Pfad per Umgebungsvariable `DYNAMIC_SETTINGS_OVERRIDE` oder als Argument von
`load_definitions()`. Ein ausdrückliches Argument (auch Liste) ersetzt die
Umgebungsvariable. Vorrang: Basis < Override 1 < Override 2 …; innerhalb einer
Datei wirken die Operationen der Reihe nach, spätere gewinnen.

```json
{
  "format": "dynamic-settings-override",
  "version": 1,
  "operations": [
    { "op": "update", "target": "audio.gain", "set": { "label": "Pegel", "max": 10 } },
    { "op": "add", "parent": "/client/general", "element": { "id": "x.hint", "type": "info", "text": "Neu" }, "before": "client.clipboard" },
    { "op": "move", "target": "ui.language", "parent": "/client/appearance", "index": 0 },
    { "op": "hide", "target": "/client/diagnostics" },
    { "op": "show", "target": "client.history" }
  ]
}
```

`target`, `parent`, `before`, `after` sind ID oder Layoutpfad. `update`
überschreibt Felder; `null` entfernt ein Feld, `options` wird zusammengeführt.
Umordnen ist `move` ohne `parent`.

Ein Override wirkt **ganz oder gar nicht**: Jeder Fehler verwirft alle Overrides,
es gilt die unveränderte Basis, und `LoadResult.override_error` sowie der Hinweis
im Dialog nennen die Gründe.

Nicht abschwächbar sind:

- `bind`, `datatype`, `auth`, `permission`, `action(s)`, `catch_all`,
  `choices_from`, `source` und das Entfernen von `confirm`;
- Grenzen (`min`, `max`, `choices`, `pattern`, `optional` …) – nur verschärfbar;
- Protokoll- und Konfliktregeln in `options`;
- `enabled`/`read_only` der Basis – sie gelten zusätzlich weiter;
- Sperren: Ein verschobenes Element behält alle Sperren seiner ursprünglichen
  Position, eine zusätzliche Darstellung derselben Bindung oder Aktion erbt sie.
## Zeilendarstellung ab DSW 1.2.0 (unverändert in 2.0.0)

`presentation` steht neben `options` am Dokument, an Containern oder an Einstellungen. Die Standarddarstellung `always_visible` zeigt den Editor ständig. Bei `inline` ersetzt der geöffnete Editor die Wertanzeige. Bei `expandable` erscheint er darunter. Eingeklappte Editoren belegen keinen Platz.

```json
{
  "presentation": {
    "editor_mode": "inline",
    "by_datatype": {"bool": "always_visible"},
    "by_widget": {"dropdown": "always_visible", "multi_choice": "expandable"},
    "exclusive_editing": true,
    "exclusive_scope": "page",
    "show_edit_button": true,
    "edit_on_value_click": true,
    "show_description": "on_edit",
    "show_status": true,
    "status_display": "symbol",
    "colorize_value": true
  }
}
```

Jedes Feld wird einzeln aufgelöst. Für den Modus gilt eingebauter Standard → Dokument → äußere Container → innere Container → Einstellung. Auf jeder Ebene gewinnen passende `by_datatype`-Regeln über den allgemeinen Modus und `by_widget`-Regeln über passende Datentypregeln. Typmaps sind am Dokument und an Containern erlaubt. Im obigen Beispiel zeigt die Dokumentregel für `bool` Checkboxen direkt an. Ein innerer Container mit `editor_mode: "expandable"` macht sie aufklappbar. Ein weiteres `by_widget: {"checkbox": "inline"}` am selben Container macht den Standardeditor für `bool` inline. Eine einzelne Einstellung kann den Modus erneut festlegen.

Standardmäßig gilt Exklusivität in einer `SettingsView` (`dialog`). `page` verwendet die nächste übergeordnete Seite. `group` verwendet die nächste `group`, `protected_group` oder `collapsible`, mit Rückfall auf Seite und Ansicht. Bei gemischten Regeln reicht der zutreffende Scope einer der beiden Zeilen aus. Dauerhaft sichtbare Editoren bleiben offen.

Kompakte Zeilen benötigen mindestens eine Aktivierung über Stift oder Wert. Enter und F2 wirken beim Fokus auf der jeweiligen Aktivierungsfläche. Der Haken beendet die lokale Eingabe. Escape verwirft die offene Bearbeitung einschließlich unvollständiger Eingabe und stellt den vorherigen lokalen Entwurf wieder her, sofern er nicht inzwischen übermittelt oder anderweitig geändert wurde. Die bestehende Immediate-Übermittlung kann schon während der Bearbeitung starten.

`show_description` akzeptiert `always`, `on_edit` und `never`. `on_edit` zeigt Hinweise am offenen temporären oder fokussierten dauerhaft sichtbaren Editor. `status_display` akzeptiert `text` (bisherige Darstellung) und `symbol`. `show_status: false` blendet optionale Statusanzeigen aus. Kritische Zustände und Details bleiben erreichbar. Werte können entsprechend dem Theme eingefärbt werden.

Overrides führen `presentation` feldweise und Typmaps schlüsselweise zusammen. `null` entfernt eine lokale Vorgabe. Beim Verschieben gelten die Darstellungsregeln am Zielort und die fachlichen Sperren der Basis. Zusammengesetzte Dokumente verwenden dieselben Regeln. [Katalog und Layout](KATALOG_LAYOUT.md)

Auswahloptionen akzeptieren zusätzlich `available` (Standard `true`) und `unavailable_reason` (Text). Gesperrte Optionen sind für neue Auswahlen deaktiviert. Ausgewählte, inzwischen nicht verfügbare oder unbekannte Mehrfachwerte bleiben sichtbar und können abgewählt werden. Beim Aktualisieren der Liste bleibt der Wert erhalten.
