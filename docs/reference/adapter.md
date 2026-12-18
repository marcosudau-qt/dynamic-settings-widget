# Referenz: Adapter

Adapter verbinden die Sitzung mit einer Datenquelle (Dienst, Datei, Gerät, Speicher).
Quelle: [adapters/base.py](../../src/dynamic_settings_widget/adapters/base.py),
[adapters/memory.py](../../src/dynamic_settings_widget/adapters/memory.py). Leitfaden mit
Beispielen: [ERWEITERN.md](../ERWEITERN.md); Thread- und Fehlermodell:
[Entwicklerleitfaden](../developer-guide/fehler-threading.md).

**Thread-Regel.** `start()` und `close()` laufen im GUI-Thread und dürfen nicht
blockieren. Alle Operationen (`describe`, `read`, `write`, `choices`, `invoke`,
`authenticate`, `revoke`) ruft die Sitzung in Hintergrundthreads auf; sie dürfen
blockieren oder ein `concurrent.futures.Future` zurückgeben. `emit()` darf aus jedem
Thread aufgerufen werden. Adapter benötigen kein Qt.

## Basisklasse

<!-- ref: dynamic_settings_widget.adapters.base.SettingsAdapter -->
### `SettingsAdapter(name)`

Stufe: stabil · Tests: `test_session.py`, `test_http.py`, `test_korrekturlauf.py`

Basisklasse aller Anbindungen; nur benötigte Methoden überschreiben. `name` muss dem
Adapternamen der Definition (`adapters`) entsprechen.

| Mitglied | Aufruf | Standardverhalten | Vertrag |
|---|---|---|---|
| `name` | – | Konstruktorargument | Adaptername |
| `max_concurrency` | Klassenattribut | `4` | Höchstzahl gleichzeitiger Aufrufe durch die Sitzung |
| `start()` | GUI-Thread | nichts | Sitzungsstart; nicht blockieren |
| `close()` | GUI-Thread | nichts | Sitzungsende; nicht blockieren |
| `describe()` | Hintergrund | leere `AdapterDescription` | verbindliche Metadaten |
| `read(keys)` | Hintergrund | wirft `AdapterError` | je Schlüssel aus `keys` ein `ValueReport`; unbekannte mit `available=False` |
| `write(changes)` | Hintergrund | wirft `AdapterError` | prüft Schreibrecht, Grenzen und `base_revision` **selbst** und beantwortet jede Änderung aus `changes` einzeln mit `WriteResult` |
| `choices(list_name)` | Hintergrund | wirft `AdapterError` | Auswahlliste `list_name` als Folge von `Option` |
| `invoke(action, params)` | Hintergrund | wirft `AdapterError` | Aktion `action` mit Parametern `params`; liefert `ActionResult` |
| `authenticate(scope, credentials)` | Hintergrund | `AuthResult(False, …)` | prüft Zugangsdaten `credentials` (Werte sind `SecretValue`) für `scope` |
| `revoke(scope)` | Hintergrund | nichts | gibt eine erteilte Berechtigung zurück |
| `subscribe(listener)` | beliebig | Liste der Empfänger | registriert `listener(event)`; liefert eine Abmeldefunktion |
| `emit(event)` | beliebig | ruft alle Empfänger auf | unaufgeforderte Meldung (`AdapterEvent`) |

Ausnahmen aus Operationen wertet die Sitzung so aus: `AdapterUnavailable` → Schreiben
`FAILED` (sicher nicht ausgeführt), `PermissionDenied` → `DENIED` und Sperre,
`OutcomeUnknown` und unerwartete Ausnahmen → `UNKNOWN` mit erneutem Lesen, sonstiger
`AdapterError` → `REJECTED`. Überschreitet eine Operation `operation_timeout`, gilt sie
als `OutcomeUnknown`; eine spätere Antwort wird nur noch zum Nachlesen genutzt.
Ausnahmetexte werden vor Anzeige und Protokoll geschwärzt.

## Ausnahmen

<!-- ref: dynamic_settings_widget.adapters.base.AdapterError -->
### `AdapterError`

Stufe: stabil · Ausnahme · Tests: `test_http.py`

Operation ist mit verständlicher Meldung gescheitert. Beim Schreiben: `REJECTED`.

<!-- ref: dynamic_settings_widget.adapters.base.AdapterUnavailable -->
### `AdapterUnavailable`

Stufe: stabil · Ausnahme (`AdapterError`) · Tests: `test_session.py`, `test_korrekturlauf.py`

Gegenstelle nicht erreichbar, die Operation wurde **sicher nicht** ausgeführt. Beim
Schreiben: `FAILED`; der Entwurf bleibt erhalten.

<!-- ref: dynamic_settings_widget.adapters.base.PermissionDenied -->
### `PermissionDenied`

Stufe: stabil · Ausnahme (`AdapterError`) · Tests: `test_http.py`

Der Adapter verweigert die Operation. Beim Schreiben: `DENIED`; die Sitzung sperrt den
betroffenen Bereich wieder.

<!-- ref: dynamic_settings_widget.adapters.base.OutcomeUnknown -->
### `OutcomeUnknown`

Stufe: stabil · Ausnahme (`AdapterError`) · Tests: `test_session.py`, `test_http.py`

Unklar, ob die Operation ausgeführt wurde (z. B. Zeitüberschreitung). Beim Schreiben:
`UNKNOWN`, anschließend liest die Sitzung den Wert neu.

## Datentypen des Vertrags

<!-- ref: dynamic_settings_widget.adapters.base.KeyMeta -->
### `KeyMeta(datatype, label="", description="", writable=False, permission=None, constraints={}, choices_list=None, default=UNSET, effect="")`

Stufe: stabil · unveränderliche Datenklasse · Tests: `test_session.py`, `test_catalog_voice.py`

Verbindliche Metadaten eines Parameters.

| Feld | Bedeutung |
|---|---|
| `datatype` | Datentyp ([Formate](formate.md#datentypen)) |
| `label`, `description`, `effect` | Beschriftung, Erläuterung, Wirksamkeitshinweis |
| `writable` | muss **ausdrücklich** `True` sein; aus der Existenz folgt kein Schreibrecht |
| `permission` | Berechtigung (`scope`), die zum Schreiben nötig ist |
| `constraints` | Grenzen mit den Feldnamen des Definitionsformats (`min`, `max`, `choices` …) |
| `choices_list` | Name einer Auswahlliste für `choices()` |
| `default` | Adapterstandard (`UNSET` = keiner; bei `secret` nie Klartext) |

Die Sitzung schneidet `constraints` mit den Grenzen der Definition; meldet der Adapter
einen anderen Datentyp als die Definition, wird die Bindung schreibgeschützt und eine
Diagnose erzeugt.

`operations` enthält optional die angebotenen Fähigkeiten je Schlüssel.

<!-- ref: dynamic_settings_widget.adapters.base.OperationMeta -->
### OperationMeta

`action` benennt das aufzurufende Adapterverfahren. `available` und `reason`
beschreiben seine Verfügbarkeit. `required_params` enthält benötigte
Eingaben. `requires_revision` verlangt die bestätigte Basisrevision.
`permission` bindet die Fähigkeit an einen Scope. `mutating` markiert eine
Mutation, die eine beschreibbare Bindung voraussetzt.

<!-- ref: dynamic_settings_widget.adapters.base.AdapterDescription -->
### `AdapterDescription(keys={}, permissions={}, complete=False)`

Stufe: stabil · unveränderliche Datenklasse · Tests: `test_session.py`, `test_catalog_voice.py`

Ergebnis von `describe()`: `keys` (Schlüssel → `KeyMeta`), `permissions` (aktuell
bekannte Berechtigungen für `mode: external`) und `complete` (`True`: nicht aufgeführte
Schlüssel existieren nicht, die Sitzung meldet sie als nicht verfügbar).

<!-- ref: dynamic_settings_widget.adapters.base.ActionResult -->
### `ActionResult(ok, message="", data=None)`

Stufe: stabil · unveränderliche Datenklasse · Tests: `test_session.py`, `test_render.py`

Ergebnis einer Aktion: Erfolg `ok`, Meldung `message` (wird geschwärzt angezeigt) und
beliebige Zusatzdaten `data` (werden geschwärzt protokolliert).

`details` liefert optionale Feldfehler, betroffene Schlüssel und bestätigte
Folgewerte. `status` enthält optional die Ergebnisart aus `WriteStatus`.

<!-- ref: dynamic_settings_widget.adapters.base.AuthResult -->
### `AuthResult(granted, message="")`

Stufe: stabil · unveränderliche Datenklasse · Tests: `test_korrekturlauf.py`

Ergebnis von `authenticate()`. Nur `granted is True` gibt frei; alles andere gilt als
abgelehnt. `message` wird mit `Redactor.scrub_message` angezeigt.

## Meldungen (Ereignisse)

Adapter melden Änderungen jederzeit mit `emit(event)`. Die Sitzung stellt jede Meldung
über eine Qt-Warteschlange in den GUI-Thread zu.

<!-- ref: dynamic_settings_widget.adapters.base.AdapterEvent -->
### `AdapterEvent` (indirekt im Hauptpaket)

Stufe: indirekt – nur aus `dynamic_settings_widget.adapters` exportiert, nicht aus
`dynamic_settings_widget` · Quelle: [adapters/base.py](../../src/dynamic_settings_widget/adapters/base.py)

Basisklasse aller Meldungen; Typ des Parameters von `emit()` und der Empfänger von
`subscribe()`. Unbekannte Unterklassen ignoriert die Sitzung.

<!-- ref: dynamic_settings_widget.adapters.base.ValuesChanged -->
### `ValuesChanged(reports)`

Stufe: stabil · Tests: `test_session.py`, `test_report_redaction.py`

Neue Stände (`reports`: Tupel von `ValueReport`). Veraltete Meldungen (kleinere
`sequence` bzw. alte Abrufepoche) werden verworfen; Änderungen während eines Entwurfs
markieren `external_change`.

<!-- ref: dynamic_settings_widget.adapters.base.ChoicesChanged -->
### `ChoicesChanged(list_name)`

Stufe: stabil · Tests: `test_korrekturlauf.py`

Die Auswahlliste `list_name` ist neu abzurufen.

<!-- ref: dynamic_settings_widget.adapters.base.PermissionChanged -->
### `PermissionChanged(scope, granted, reason="")`

Stufe: stabil · Tests: `test_session.py`, `test_korrekturlauf.py`

Berechtigung `scope` erteilt oder entzogen (`granted`), mit Begründung `reason`.
Erteilen wirkt nur bei extern verwalteten Bereichen (`mode: external`); Entziehen wirkt
immer und macht laufende Prüfungen gegenstandslos.

<!-- ref: dynamic_settings_widget.adapters.base.StatusChanged -->
### `StatusChanged(status, message="")`

Stufe: stabil · Tests: `test_session.py`

Verbindungszustand `status` (`unknown`, `online`, `offline`) mit Erläuterung `message`;
Grundlage der Bedingung `adapter_status` und von `SettingsSession.adapter_status()`.

<!-- ref: dynamic_settings_widget.adapters.base.ContextChanged -->
### `ContextChanged(reason="")`

Stufe: stabil · Tests: `test_session.py`, `test_korrekturlauf.py`

Der maßgebliche Verbindungskontext hat gewechselt (anderer Server, neue Instanz).
Bekannte Werte verfallen, laufende Übermittlungen werden `UNKNOWN`, Berechtigungen
werden zurückgesetzt; Entwürfe bleiben erhalten. `reason` erscheint im Protokoll.

<!-- ref: dynamic_settings_widget.adapters.base.MetadataChanged -->
### `MetadataChanged()`

Stufe: stabil · Tests: `test_session.py`, `test_render.py`

Beschreibung und Werte sind neu abzurufen (z. B. neue Schlüssel für eine Auffanggruppe).

## Speicheradapter

<!-- ref: dynamic_settings_widget.adapters.memory.MemoryAdapter -->
### `MemoryAdapter(name, parameters=None, *, choices=None, actions=None, check_credentials=None, complete=True)`

Stufe: stabil · Tests: `conftest.py`, `test_session.py`, `test_examples.py`

Thread-sichere Referenzimplementierung, die Werte im Speicher hält. Sie prüft
Schreibrecht, Berechtigung, Grenzen und Revision selbst – die Sperren der Oberfläche
sind nur Komfort.

| Parameter | Bedeutung |
|---|---|
| `name` | Adaptername |
| `parameters` | Schlüssel → `MemoryParameter` |
| `choices` | Listenname → Optionen (Skalar, `Option` oder Objekt, siehe `Option.parse`) |
| `actions` | Aktionsname → `handler(params) -> ActionResult` |
| `check_credentials` | `check(scope, credentials) -> bool`; fehlt sie, wird jede Prüfung abgelehnt |
| `complete` | wird als `AdapterDescription.complete` gemeldet |

Attribute: `parameters`, `lists` (Listenname → `Option`-Liste), `actions`, `complete`
und `lock` (`threading.RLock`, auch für eigene Änderungen nutzbar).

Vertragsmethoden: `describe()`, `read(keys)`, `write(changes)`, `choices(list_name)`,
`invoke(action, params)`, `authenticate(scope, credentials)`, `revoke(scope)`.
`write` beantwortet unbekannte Schlüssel mit `REJECTED`, fehlendes Schreibrecht oder
fehlende Berechtigung mit `DENIED`, Grenzverletzungen mit `REJECTED`, abweichende
`base_revision` mit `CONFLICT` und bei `deferred` mit `PENDING`.

Verwaltung durch die Anwendung (aus beliebigem Thread):

| Methode | Wirkung |
|---|---|
| `set_value(key, value)` | Fremdänderung: setzt den Wert, erhöht Revision und meldet `ValuesChanged` |
| `set_choices(list_name, options)` | ersetzt eine Auswahlliste und meldet `ChoicesChanged` |
| `set_permission(scope, granted, reason="")` | setzt eine extern verwaltete Berechtigung und meldet `PermissionChanged` |
| `has_permission(scope)` | erteilt (geprüft oder extern)? |
| `activate(keys=None)` | macht angenommene, ausstehende Werte (`deferred`) wirksam; liefert die geänderten Schlüssel |
| `report(key)` | aktueller `ValueReport` eines Schlüssels; Hilfsmethode der Implementierung (Geheimwerte als `SECRET_SET`), kein eigenständiger Vertrag |

<!-- ref: dynamic_settings_widget.adapters.memory.MemoryParameter -->
### `MemoryParameter(meta, value, requested=UNSET, revision=1, deferred=False, effective_from="")`

Stufe: stabil · Datenklasse · Tests: `conftest.py`

Ein Parameter des `MemoryAdapter`: Metadaten `meta` (`KeyMeta`), wirksamer Wert
`value`, angeforderter Wert `requested`, `revision`, `deferred` (Änderungen werden erst
mit `activate()` wirksam und bis dahin als `PENDING` gemeldet) und Hinweis
`effective_from`.
