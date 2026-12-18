# Referenz: Kern (Qt-frei)

Laden, Elementbaum, Datentypen, Register, Diagnosen, Geheimwerte und Zustandsmodell.
Alle Klassen dieser Seite stammen aus `dynamic_settings_widget.core.*` und benötigen kein Qt.
Der übliche Importweg ist das Paket selbst (`from dynamic_settings_widget import …`); Typen mit
der Stufe **indirekt** sind nur über ihr Definitionsmodul erreichbar
([Stabilitätsstufen](index.md#stabilitätsstufen)).

Belege: Quelle je Abschnitt verlinkt; die genannten Tests stammen aus `tests/` und
prüfen das beschriebene Verhalten. Das maschinenlesbare Gegenstück ist
[api_inventory.json](api_inventory.json).

## Laden von Definitionen

<!-- ref: dynamic_settings_widget.core.loader.load_definitions -->
### `load_definitions(base, override=None, *, registry, use_env=True, environ=None)`

Stufe: stabil · Quelle: [core/loader.py](../../src/dynamic_settings_widget/core/loader.py) ·
Tests: `test_definitions.py`, `test_examples.py`

Lädt eine Basisdefinition (Format `dynamic-settings`) und wendet optional Overrides an.

| Parameter | Typ | Standard | Bedeutung |
|---|---|---|---|
| `base` | `str \| Path \| Mapping` | – | Pfad zu einer UTF-8-JSON-Datei oder bereits gelesene Daten |
| `override` | Quelle oder Folge von Quellen | `None` | ausdrückliche Overrides; ersetzt `DYNAMIC_SETTINGS_OVERRIDE` vollständig; spätere gewinnen |
| `registry` | `TypeRegistry` | – (Pflicht) | Typregister, meist `default_registry()` |
| `use_env` | `bool` | `True` | Umgebungsvariable `OVERRIDE_ENV` auswerten, wenn kein `override` übergeben ist |
| `environ` | `Mapping[str, str] \| None` | `None` | Ersatz für `os.environ` (Tests) |

Der Parameter `_validate_override` ist privat (Katalog-Lader) und kein Vertrag.

Rückgabe: `LoadResult`. Fehler: Eine ungültige **Basis** löst `DefinitionError` aus
(alle Diagnosen einer Datei gemeinsam). Ein ungültiger **Override** löst nichts aus:
`LoadResult.override_error` ist gesetzt, `tree` ist die unveränderte Basis, und die
Diagnosen enthalten zusätzlich `override-rejected`.

<!-- ref: dynamic_settings_widget.core.loader.LoadResult -->
### `LoadResult`

Stufe: stabil · Datenklasse · Quelle: [core/loader.py](../../src/dynamic_settings_widget/core/loader.py) ·
Tests: `test_definitions.py` (`test_bad_override_is_rejected_completely`)

| Feld | Typ | Bedeutung |
|---|---|---|
| `tree` | `SettingsTree` | stets vollständiger, gültiger Baum |
| `raw` | `dict` | wirksames Rohdokument (nach Overrides) |
| `base_source` | `str` | Name der Basisquelle (`<Daten>` für Mappings) |
| `override_sources` | `list[str]` | Namen der Override-Quellen |
| `override_applied` | `bool` | `True`, wenn alle Overrides angewendet wurden |
| `override_error` | `DefinitionError \| None` | Grund des vollständigen Rückfalls |
| `diagnostics` | `list[Diagnostic]` | Hinweise, Warnungen und Fehler |
| `errors` | Eigenschaft | nur die Diagnosen mit `Severity.ERROR` |

<!-- ref: dynamic_settings_widget.core.loader.OVERRIDE_ENV -->
### `OVERRIDE_ENV`

Stufe: stabil · Konstante `"DYNAMIC_SETTINGS_OVERRIDE"` · Quelle:
[core/loader.py](../../src/dynamic_settings_widget/core/loader.py) · Tests: `test_definitions.py`
(`test_override_via_environment_variable`)

Name der Umgebungsvariablen mit **einem** Override-Pfad. Wird nur gelesen, wenn
`load_definitions(..., override=None, use_env=True)` aufgerufen wird.

<!-- ref: dynamic_settings_widget.core.catalog.load_catalog_layout -->
### `load_catalog_layout(catalog, layout, override=None, *, registry, use_env=True)`

Stufe: stabil · Quelle: [core/catalog.py](../../src/dynamic_settings_widget/core/catalog.py) ·
Tests: `test_catalog_voice.py`

Setzt einen fachlichen Katalog (`dynamic-settings-catalog`) und ein Layout
(`dynamic-settings-layout`) zu einem kombinierten Dokument zusammen und lädt es über
`load_definitions`. Parameter `catalog`, `layout`, `override`, `registry` und `use_env` wie
bei `load_definitions`; `catalog` und `layout` dürfen Pfade oder Mappings sein.

Rückgabe: `LoadResult` (`base_source` ist die Layoutquelle; Katalogdiagnosen stehen vorn).
Fehler: `DefinitionError` bei ungültigem Katalog oder Layout, darunter die Codes
`catalog-field`, `catalog-id`, `catalog-type`, `catalog-binding`, `catalog-reference`,
`layout-node`, `layout-id`, `layout-widget`, `protected-field`. Overrides dürfen keine
Katalogbindung oder -aktion erneut anlegen und keine Auffanggruppe (`catch_all`)
einführen. Format: [Katalog und Layout](formate.md#katalog-und-layout).

<!-- ref: dynamic_settings_widget.core.catalog.catalog_from_description -->
### `catalog_from_description(adapter, description)`

Stufe: stabil · Quelle: [core/catalog.py](../../src/dynamic_settings_widget/core/catalog.py) ·
Tests: `test_catalog_voice.py`

Erzeugt aus `AdapterDescription` (`description`) des Adapters `adapter` eine statische
Katalog-Momentaufnahme als `dict`. Jeder Schlüssel wird ein `setting`-Eintrag;
`read_only` folgt `not KeyMeta.writable`, Verbindungsparameter (`connection`) sind immer
schreibgeschützt und `apply: manual`. Geheimstandards werden nie übernommen. Schlüssel,
die keine gültige ID sind (oder `root`, `auto.*`, `key.*` beginnen), werden stabil als
`key.<UTF-8-hex>` abgebildet.

## Diagnosen

<!-- ref: dynamic_settings_widget.core.diagnostics.Diagnostic -->
### `Diagnostic`

Stufe: stabil · unveränderliche Datenklasse · Quelle:
[core/diagnostics.py](../../src/dynamic_settings_widget/core/diagnostics.py) · Tests:
`test_definitions.py` (`test_all_errors_of_a_file_are_reported_together`)

| Feld | Typ | Bedeutung |
|---|---|---|
| `severity` | `Severity` | Schweregrad |
| `code` | `str` | stabiler Kurzcode, z. B. `unknown-field`, `override-rejected` |
| `message` | `str` | deutschsprachige Meldung |
| `source` | `str` | Datei oder Herkunft (`Sitzung`, `Adapter <name>`) |
| `location` | `str` | Layoutpfad, Element oder Operation |

`str(diagnostic)` liefert „Fehler [code] Quelle · Ort: Meldung“. Codes sind
Diagnosekennungen, aber kein versionierter Vertrag (siehe [offene Punkte](offene-punkte.md)).

<!-- ref: dynamic_settings_widget.core.diagnostics.Severity -->
### `Severity`

Stufe: stabil · `str`-Enum · Quelle: [core/diagnostics.py](../../src/dynamic_settings_widget/core/diagnostics.py)

`ERROR = "error"`, `WARNING = "warning"`, `INFO = "info"`.

<!-- ref: dynamic_settings_widget.core.diagnostics.DefinitionError -->
### `DefinitionError(diagnostics)`

Stufe: stabil · Ausnahme (`ValueError`) · Quelle:
[core/diagnostics.py](../../src/dynamic_settings_widget/core/diagnostics.py) · Tests:
`test_definitions.py`, `test_render.py` (`test_broken_definition_creates_no_dialog`)

Eine Definition oder ein Override ist nicht verwendbar. Das Attribut `diagnostics`
enthält alle `Diagnostic`-Einträge; der Ausnahmetext listet sie zeilenweise.

<!-- ref: dynamic_settings_widget.core.diagnostics.Diagnostics -->
### `Diagnostics(source="")` (indirekt)

Stufe: indirekt (`dynamic_settings_widget.core.diagnostics`) · Quelle:
[core/diagnostics.py](../../src/dynamic_settings_widget/core/diagnostics.py)

Sammler, damit alle Fehler einer Quelle gemeinsam gemeldet werden. Attribute `source`
und `items`; Methoden `error(code, message, location="")`,
`warning(code, message, location="")`, `info(code, message, location="")` (Duplikate
werden ignoriert), Eigenschaften `errors` und `has_errors`, sowie `raise_if_errors()`
(wirft `DefinitionError`). Öffentlich nur, weil interne Prüfhaken ihn erhalten; eigener
Code benötigt ihn normalerweise nicht.

## Elementbaum

<!-- ref: dynamic_settings_widget.core.model.SettingsTree -->
### `SettingsTree(root, *, title, adapters, default_adapter, presentation=None)`

Stufe: stabil · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py) ·
Tests: `test_definitions.py` (`test_canonical_paths_and_identity`)

Indizierter Elementbaum einer geladenen Definition; wird vom Parser erzeugt, nicht von
Anwendungen.

| Mitglied | Bedeutung |
|---|---|
| `root` | Wurzelelement (`id` `root`, Pfad `/`) |
| `title` | Dokumenttitel |
| `adapters` | deklarierte Adapternamen → Beschreibung |
| `default_adapter` | Standardadapter oder `None` |
| `presentation` | Darstellungsvorgaben des Dokuments (`dict`) |
| `by_id`, `by_path`, `by_binding` | Indizes ID → Element, Pfad → Element, `Binding` → Liste von Elementen |
| `reindex()` | Indizes und Sperren neu berechnen (nach Strukturänderungen, z. B. Auffanggruppen) |
| `compute_guards()` | vererbte Sperren (`Guard`) aller Elemente neu berechnen |
| `walk()` | alle Elemente in Baumreihenfolge |
| `find(reference)` | Element über Layoutpfad (`/a/b`) oder ID, sonst `None` |
| `settings()` | alle Elemente mit `bind` |

<!-- ref: dynamic_settings_widget.core.model.Element -->
### `Element`

Stufe: stabil (lesend) · Datenklasse · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py) ·
Tests: `test_definitions.py`

Ein Knoten des Baums. Anwendungen lesen Elemente (z. B. in eigenen Bauvorschriften über
`BuildContext.element`); Änderungen sind Aufgabe von Parser, Overrides und Sitzung.

| Feld | Bedeutung |
|---|---|
| `id`, `name`, `type`, `family` | Identität, Pfadsegment, Typname, Familie (`container`, `setting`, `action`, `info`, `custom`) |
| `label`, `description`, `help`, `order` | Anzeige und Sortierung |
| `visible`, `enabled`, `read_only` | `bool` oder Bedingung |
| `permission` | `ScopeRef` oder `None` |
| `options`, `presentation` | Darstellungsoptionen und -vorgaben |
| `children`, `parent` | Baumstruktur |
| `datatype`, `widget`, `bind`, `constraints`, `default` | Einstellung: Datentyp, Editor, `Binding`, `Constraints`, Definitionsstandard (`UNSET` = keiner) |
| `choices_from`, `apply`, `effect`, `actions` | `ChoicesSource`, Übernahmemodus (`manual`/`immediate`/`explicit`), Wirksamkeitstext, `{"test"/"apply": ActionRef}` |
| `action`, `confirm` | Aktionselement: `ActionRef` und Sicherheitsabfrage |
| `text`, `source` | Informationselement |
| `auth`, `catch_all` | `AuthSpec` bzw. `CatchAll` |
| `origin`, `note` | Herkunft `base`/`override`/`metadata` und Hinweis |
| `guards`, `base_guards` | berechnete bzw. aus der Basis mitgenommene Sperren |

Abgeleitet: `path` (Layoutpfad aus Namen), `title` (`label` oder `name`),
`is_container`, `is_setting`; Methoden `ancestors()`, `walk()`, `own_guards()`
(Sperren, die das Element selbst setzt), `content_guards()` (Sperre des geschützten
Inhalts einer `protected_group`) und `action_refs()` (`action` und `actions`).

<!-- ref: dynamic_settings_widget.core.model.Binding -->
### `Binding(adapter, key)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py)

Zuordnung zu einem Wert eines Adapters; `str()` ergibt `adapter:key`. Felder `adapter`, `key`.

<!-- ref: dynamic_settings_widget.core.model.ScopeRef -->
### `ScopeRef(adapter, scope)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py) ·
Tests: `test_session.py`, `test_http.py`

Berechtigung `scope` beim Adapter `adapter`; Schlüssel für `SettingsSession.auth()` und `lock()`.

<!-- ref: dynamic_settings_widget.core.model.ActionRef -->
### `ActionRef` (indirekt)

Stufe: indirekt (`dynamic_settings_widget.core.model`) · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py)

Verweis auf eine Aktion. Felder `adapter` (`None` = Anwendungsaktion aus
`register_action`), `name`, `params` (feste Parameter) und `params_from`
(Parametername → Element-ID, deren angezeigter Wert übergeben wird).

`operation` und `setting` aktivieren optional eine Bindungsoperation und
benennen ihre Operations-ID sowie die Einstellung.

<!-- ref: dynamic_settings_widget.core.model.AuthSpec -->
### `AuthSpec` (indirekt)

Stufe: indirekt · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py)

Felder `scope` (`ScopeRef`), `mode` (`credentials`/`external`), `locked_display`
(`disabled`/`hidden`/`read_only`) und `fields` (Tupel von `AuthField`, Standard ein
geheimes Feld `key`).

<!-- ref: dynamic_settings_widget.core.model.AuthField -->
### `AuthField` (indirekt)

Stufe: indirekt · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py)

Eingabefeld der Authentifizierung: `name`, `label`, `secret` (Standard `True`).

<!-- ref: dynamic_settings_widget.core.model.Guard -->
### `Guard` (indirekt)

Stufe: indirekt · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py) ·
Tests: `test_definitions.py` (`test_moving_out_of_protection_keeps_the_lock`)

Ein einzelner Sperrgrund: `kind` (`scope`, `enabled`, `read_only`), `payload`
(`ScopeRef` bzw. Bedingung), `owner` (ID des setzenden Elements) und `display`
(Sperrdarstellung). Sperren werden vereinigt, nie ersetzt.

<!-- ref: dynamic_settings_widget.core.model.ChoicesSource -->
### `ChoicesSource` (indirekt)

Stufe: indirekt · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py)

Vom Adapter gelieferte Auswahlliste: `adapter`, `list_name`. Rückgabetyp von
`SettingsSession.choices_source()` und Schlüssel für `SettingsSession.options()`.

<!-- ref: dynamic_settings_widget.core.model.CatchAll -->
### `CatchAll` (indirekt)

Stufe: indirekt · Quelle: [core/model.py](../../src/dynamic_settings_widget/core/model.py) ·
Tests: `test_session.py` (`test_catch_all_follows_server_metadata`)

Auffanggruppe: `adapter`, `include` (Muster mit `*`, `?`, `[…]`, Standard `("*",)`);
`matches(binding)` prüft, ob ein `Binding` dazugehört.

## Datentypen und Grenzen

<!-- ref: dynamic_settings_widget.core.datatypes.Constraints -->
### `Constraints`

Stufe: stabil · unveränderliche Datenklasse · Quelle:
[core/datatypes.py](../../src/dynamic_settings_widget/core/datatypes.py) · Tests: `test_core.py`
(`test_intersection_takes_the_stricter_bound_and_detects_contradictions`)

Fachliche Grenzen eines Werts. Felder (alle optional): `optional` (`False`), `min`,
`max`, `step`, `precision`, `unit` (`""`), `min_length`, `max_length`, `pattern`,
`min_items`, `max_items`, `alpha` (`False`), `choices` (Tupel von `Option` oder `None`).
Welche Felder zu welchem Datentyp passen, steht in [Formate](formate.md#datentypen).
`merged(**changes)` liefert eine Kopie mit geänderten Feldern. Die Sitzung schneidet
lokale und Adaptergrenzen; es gilt stets die strengere (`SettingsSession.constraints()`).

`items` begrenzt Listeneinträge, `keys` und `values` begrenzen Map-Einträge.
`properties` typisiert einzelne Objekteigenschaften. `required` verlangt
Feldnamen und `additional_properties` steuert zusätzliche Felder.
`unique_items` verlangt eindeutige Listeneinträge.

<!-- ref: dynamic_settings_widget.core.datatypes.Option -->
### `Option(value, label, description="", available=True, unavailable_reason="")`

Stufe: stabil · unveränderliche Datenklasse · Quelle:
[core/datatypes.py](../../src/dynamic_settings_widget/core/datatypes.py) · Tests: `test_core.py`,
`test_catalog_voice.py`

Ein auswählbarer Wert. Felder `value` (Text, Zahl oder Wahrheitswert), `label`,
`description`, `available`, `unavailable_reason`. Die Klassenmethode
`Option.parse(raw)` akzeptiert eine `Option`, einen Skalar oder ein Objekt
`{value, label, description, available, unavailable_reason}` und wirft `ValueError` bei
ungültigen Angaben.

## Gemeinsame Marken und Geheimwerte

<!-- ref: dynamic_settings_widget.core.common.UNSET -->
### `UNSET`

Stufe: stabil · Singleton · Quelle: [core/common.py](../../src/dynamic_settings_widget/core/common.py) ·
Tests: `test_core.py` (`test_unavailable_and_loading`)

„Kein Wert bekannt“ – getrennt von `None` („nicht gesetzt“, ein gültiger Wert bei
`optional`). Falsy, `repr` `<UNSET>`, übersteht `copy`/`deepcopy` als dasselbe Objekt.
Vergleiche immer mit `is UNSET`.

<!-- ref: dynamic_settings_widget.core.common.SECRET_SET -->
### `SECRET_SET`

Stufe: stabil · Singleton · Quelle: [core/common.py](../../src/dynamic_settings_widget/core/common.py) ·
Tests: `test_session.py`, `test_widgets.py`

Marke „beim Adapter ist ein Geheimwert hinterlegt, Inhalt unbekannt“. Adapter melden für
`secret`-Parameter `SECRET_SET` oder `None`, nie Klartext.

<!-- ref: dynamic_settings_widget.core.common.SecretValue -->
### `SecretValue(text)`

Stufe: stabil · Quelle: [core/common.py](../../src/dynamic_settings_widget/core/common.py) ·
Tests: `test_core.py` (`test_secret_value_does_not_leak`)

Kapselt einen Geheimtext `text` (`TypeError` bei Nicht-Text). Nur `reveal()` liefert den
Klartext; `repr`/`str` zeigen `<SecretValue •••>`. Vergleich in konstanter Zeit,
`bool()`/`len()` wie der Text, Pickle wird verweigert (`TypeError`).

<!-- ref: dynamic_settings_widget.core.common.Redactor -->
### `Redactor()`

Stufe: stabil · Quelle: [core/common.py](../../src/dynamic_settings_widget/core/common.py) ·
Tests: `test_core.py`, `test_korrekturlauf.py`, `test_report_redaction.py`

Entfernt bekannte Geheimwerte aus Texten und Strukturen (threadsicher). Jede Sitzung
besitzt einen eigenen (`SettingsSession.redactor`).

| Methode | Verhalten |
|---|---|
| `register(secret)` | merkt sich Text oder `SecretValue` samt JSON-, `repr`- und URL-Kodierungen; Varianten ab 3 Zeichen werden ersetzt, kürzere gesondert behandelt |
| `scrub_text(text)` | ersetzt bekannte Geheimtexte durch `•••`; ein kurzer Geheimwert (1–2 Zeichen) als eigenes Wort ersetzt die ganze Meldung |
| `scrub_message(text, fallback=WITHHELD)` | für Freitext von außen: enthält er einen kurzen Geheimwert an beliebiger Stelle, wird `fallback` geliefert, sonst wie `scrub_text` |
| `redact(obj, *, strict=False)` | JSON-taugliche Kopie; sensible Feldnamen (Passwort, Token, Schlüssel …) werden geschwärzt, `SecretValue` → `•••`, `SECRET_SET` → `<gesetzt>`, `UNSET` → `None`; `strict` behandelt Texte wie `scrub_message` |

## Typregister

<!-- ref: dynamic_settings_widget.core.registry.TypeRegistry -->
### `TypeRegistry()`

Stufe: stabil · Quelle: [core/registry.py](../../src/dynamic_settings_widget/core/registry.py) ·
Tests: `test_definitions.py` (`test_custom_types_only_need_registration`), `test_render.py`

Verzeichnis aller in Definitionen verwendbaren Typen. Definitionen verweisen nur über
registrierte Namen; es gibt keine dynamischen Importe. Ein leeres Register kennt keine
Typen; `default_registry()` liefert alle eingebauten samt Qt-Bauvorschriften.

| Mitglied | Bedeutung |
|---|---|
| `elements`, `widgets` | `dict` Name → `ElementType` bzw. `WidgetType` |
| `register_widget(name, factory, *, datatypes, options=None)` | eigener Editor; `factory(context)` liefert ein `QWidget` nach dem [Editorvertrag](../EDITOR_VERTRAG.md); `datatypes` nur aus den eingebauten Datentypen |
| `register_container(name, builder, *, options=None, hosts_pages=False)` | eigener Container; `builder(context)` liefert ein `ContainerWidget`; `hosts_pages=True` erlaubt `page`-Kinder |
| `register_element(name, builder, *, options=None)` | eigenes Inhaltselement (Familie `custom`); `builder(context)` liefert ein `QWidget` |
| `add_element(element_type, *, replace=False)` | Low-Level-Registrierung eines `ElementType` |
| `add_widget(widget_type, *, replace=False)` | Low-Level-Registrierung eines `WidgetType` |

`options=None` erlaubt beliebige Optionen; ein Mapping Name → `OptionSpec` aktiviert die
Prüfung. Fehler: `ValueError` bei doppeltem Namen (ohne `replace=True`), unbekannter
Familie oder unbekanntem Datentyp.

<!-- ref: dynamic_settings_widget.core.registry.OptionSpec -->
### `OptionSpec(types, values=None, validate=None)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/registry.py](../../src/dynamic_settings_widget/core/registry.py)

Beschreibt ein Feld unter `options`: erlaubte `types`, optional erlaubte `values` und
eine Prüffunktion `validate(value) -> str | None`. `check(value)` liefert die
Fehlermeldung oder `None`; `bool` gilt nur als passend, wenn `bool` in `types` steht.
Normalerweise über `opt()` erzeugt.

<!-- ref: dynamic_settings_widget.core.registry.opt -->
### `opt(*types, values=None, validate=None)`

Stufe: stabil · Quelle: [core/registry.py](../../src/dynamic_settings_widget/core/registry.py)

Kurzform für `OptionSpec(types, tuple(values), validate)`, z. B.
`opt(str, values=("top", "bottom"))` oder `opt(bool)`.

<!-- ref: dynamic_settings_widget.core.registry.ElementType -->
### `ElementType` (indirekt)

Stufe: indirekt (`dynamic_settings_widget.core.registry`) · Quelle: [core/registry.py](../../src/dynamic_settings_widget/core/registry.py)

Registereintrag eines Elementtyps: `name`, `family`, zusätzliche `fields`, Pflichtfelder
`required`, `options` (Mapping oder `None`), `children` (`none`, `any`, `containers`),
`hosts_pages` und `builder` (Qt-Bauvorschrift oder `None` im Qt-freien Register).

<!-- ref: dynamic_settings_widget.core.registry.WidgetType -->
### `WidgetType` (indirekt)

Stufe: indirekt · Quelle: [core/registry.py](../../src/dynamic_settings_widget/core/registry.py)

Registereintrag eines Editors: `name`, unterstützte `datatypes`, `options` und `factory`.

## Darstellung

<!-- ref: dynamic_settings_widget.core.presentation.Presentation -->
### `Presentation`

Stufe: stabil · unveränderliche Datenklasse · Quelle:
[core/presentation.py](../../src/dynamic_settings_widget/core/presentation.py) · Tests: `test_presentation.py`

Aufgelöste Zeilendarstellung einer Einstellung (Ergebnis von `SettingsView.presentation_for()`).

| Feld | Standard | Werte |
|---|---|---|
| `editor_mode` | `always_visible` | `always_visible`, `inline`, `expandable` |
| `exclusive_editing` | `True` | höchstens ein offener kompakter Editor je Bereich |
| `exclusive_scope` | `dialog` | `dialog`, `page`, `group` |
| `show_edit_button` | `True` | Stift-Schaltfläche |
| `edit_on_value_click` | `True` | Klick auf den Wert öffnet den Editor |
| `show_description` | `always` | `always`, `on_edit`, `never` |
| `show_status` | `True` | optionale Statusanzeige |
| `status_display` | `text` | `text`, `symbol` |
| `colorize_value` | `False` | Wertanzeige nach Status einfärben |

## Zustandsmodell

<!-- ref: dynamic_settings_widget.core.state.Status -->
### `Status`

Stufe: stabil · `str`-Enum · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py) ·
Tests: `test_core.py`, `test_render.py` (`test_row_shows_every_state_with_text`)

Anzeigestatus eines gebundenen Werts: `LOADING`, `CLEAN`, `MODIFIED`, `SUBMITTING`,
`PENDING`, `INVALID`, `REJECTED`, `CONFLICT`, `UNKNOWN`, `UNAVAILABLE` (Werte jeweils
kleingeschrieben). Ableitung siehe `ValueState.status`.

<!-- ref: dynamic_settings_widget.core.state.WriteStatus -->
### `WriteStatus`

Stufe: stabil · `str`-Enum · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py) ·
Tests: `test_session.py`, `test_http.py`

Antwort eines Adapters je Schreibwunsch: `APPLIED` (wirksam), `PENDING` (angenommen,
noch nicht wirksam), `REJECTED` (abgelehnt), `DENIED` (Berechtigung fehlt – die Sitzung
sperrt den Bereich), `CONFLICT` (Revision veraltet), `FAILED` (sicher nicht ausgeführt),
`UNKNOWN` (Ausgang unklar – die Sitzung liest neu).

<!-- ref: dynamic_settings_widget.core.state.ValueReport -->
### `ValueReport(key, effective=UNSET, requested=UNSET, default=UNSET, revision=None, available=True, message="", effective_from="", sequence=None)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py) ·
Tests: `test_core.py` (`test_old_push_is_discarded_by_sequence`)

Vom Adapter gemeldeter Stand eines Schlüssels `key`: wirksamer Wert `effective`,
angeforderter, noch nicht wirksamer Wert `requested`, Adapterstandard `default`,
`revision` (zählt angenommene Schreibvorgänge; Konflikterkennung), `available`,
Freitext `message`, Wirksamkeitszeitpunkt `effective_from` und `sequence` (wächst bei
jeder Zustandsänderung; ordnet sich überholende Meldungen). `UNSET` heißt „nicht
gemeldet“.

`requested_source`, `effective_source` und `apply_info` melden Quellen und
Anwendungszustand. Mit `authoritative` ersetzen auch `UNSET`-Felder den
früheren Zustand.

<!-- ref: dynamic_settings_widget.core.state.ValueSource -->
### ValueSource

`kind` benennt die Herkunftsart. `label` ist eine optionale Anzeige für die
Quellschicht, `reference` eine Referenz des Adapters.

<!-- ref: dynamic_settings_widget.core.state.ApplyInfo -->
### ApplyInfo

`status` benennt den Anwendungszustand. `message` erklärt ihn und `when`
beschreibt optional den Wirksamkeitszeitpunkt.

<!-- ref: dynamic_settings_widget.core.state.ChangeDetails -->
### ChangeDetails

`apply_info` ergänzt den Anwendungszustand. `field_errors` ordnet Meldungen
Feld-IDs zu. `affected_keys` nennt betroffene Bindungen desselben Adapters.
`reports` enthält deren bestätigte Folgeberichte.

<!-- ref: dynamic_settings_widget.core.state.WriteRequest -->
### `WriteRequest(key, value, base_revision=None)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py)

Ein Schreibwunsch an `SettingsAdapter.write()`: Schlüssel `key`, neuer Wert `value`
(bei `secret` eine `SecretValue`) und die Revision `base_revision`, auf der der Entwurf
beruht. Weicht sie ab, soll der Adapter `CONFLICT` melden.

<!-- ref: dynamic_settings_widget.core.state.WriteResult -->
### `WriteResult(key, status, message="", report=None)`

Stufe: stabil · unveränderliche Datenklasse · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py)

Antwort je `WriteRequest`: `key`, `status` (`WriteStatus`), Begründung `message` und
optional der neue Stand `report` (`ValueReport`). Fehlt ein Ergebnis, wertet die Sitzung
den Schlüssel als `UNKNOWN`.

`details` liefert zusätzliche Anwendungs- und Ergebnisinformationen.
Beim erweiterten Vertrag bestätigt `report` den geschriebenen Hauptwert.

<!-- ref: dynamic_settings_widget.core.state.ValueState -->
### `ValueState`

Stufe: stabil (lesend) · Datenklasse · Quelle: [core/state.py](../../src/dynamic_settings_widget/core/state.py) ·
Tests: `test_core.py` (`test_newer_draft_survives_every_late_result`, `test_stale_token_is_ignored`)

Zustand einer Bindung, gehalten von der Sitzung (`SettingsSession.state()`). Anwendungen
lesen ihn; die verändernden Methoden ruft nur die Sitzung auf.

| Feld | Bedeutung |
|---|---|
| `datatype` | Datentyp der Bindung |
| `draft`, `submitted` | lokaler Entwurf bzw. laufende Übermittlung (`UNSET` = keiner) |
| `requested`, `effective`, `server_default` | angeforderter, wirksamer Wert, Adapterstandard |
| `revision`, `sequence` | zuletzt bekannte Revision und Sequenz |
| `available`, `message`, `effective_from` | Verfügbarkeit, Hinweistext, Wirksamkeitszeitpunkt |
| `problem`, `problem_message` | `REJECTED`, `CONFLICT` oder `UNKNOWN` samt Grund |
| `local_error`, `input_error` | Validierungsfehler bzw. vom Editor gemeldeter Eingabefehler |
| `external_change` | während eines Entwurfs von außen geändert |
| `token`, `epoch` | Übermittlungstoken und Abrufepoche (Schutz vor verspäteten Antworten) |
| `updated_at` | Zeitpunkt der letzten Meldung |

Abgeleitete Eigenschaften: `baseline` (bestätigter Wunsch, sonst wirksamer Wert),
`display` (Entwurf → Übermittlung → `baseline`), `has_draft`, `in_flight`, `pending`,
`known` und `status`. `status` wird in dieser Reihenfolge bestimmt: `UNAVAILABLE` →
`INVALID` (Entwurf mit Fehler) → `problem` (bei Entwurf oder `UNKNOWN`) → `MODIFIED` →
`SUBMITTING` → `LOADING` → `INVALID` (gemeldeter Wert ungültig) → `PENDING` → `CLEAN`.

Methoden der Sitzung (kein Anwendungsvertrag): `equal(a, b)`, `edit(value)`,
`discard()`, `begin_submit(token)`, `finish_submit(token, result)` (`False` bei
veraltetem Token), `report(report, *, epoch=None)` (`False` bei veralteter Meldung),
`invalidate_in_flight(message)` und `reset_context()`.

`requested_source`, `effective_source`, `apply_info`, `field_errors` und
`affected_keys` halten die zuletzt übernommenen Zusatzinformationen der Bindung.
