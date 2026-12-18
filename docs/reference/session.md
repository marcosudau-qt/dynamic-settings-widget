# Referenz: Sitzung

`SettingsSession` verbindet einen geladenen Elementbaum mit den angebundenen Adaptern. Sie
lebt im GUI-Thread, ist unabhängig von sichtbaren Widgets und überdauert das Schließen eines
Dialogs: Laufende Übermittlungen bleiben ihrem Element zugeordnet, späte Antworten werden
verworfen. Die Sitzung ist die einzige Stelle, die Entwürfe, Zustände, Berechtigungen und
Schreibvorgänge verwaltet – Editoren und Ansicht lesen sie nur.

Quelle: [session.py](../../src/dynamic_settings_widget/session.py) · Tests: `test_session.py`,
`test_render.py`, `test_http.py`, `test_korrekturlauf.py`, `test_catalog_voice.py` ·
Leitfaden: [Datenfluss und Lifecycle](../developer-guide/datenfluss.md),
[Fehler und Threading](../developer-guide/fehler-threading.md).

**Thread-Regel.** Alle öffentlichen Methoden und Signale gehören in den GUI-Thread. Adapter
werden ausschließlich über die Threads der Sitzung aufgerufen; `SettingsSession` selbst
erzeugt keine Threads. Ein Aufruf aus einem Fremdthread ist kein Vertrag.

## Einstieg

<!-- ref: dynamic_settings_widget.session.SettingsSession -->
### `SettingsSession(tree, adapters, *, operation_timeout=30.0, immediate_delay=0.3, parent=None)`

Stufe: stabil · `QObject` · Tests: `test_session.py`, `test_render.py`

Erzeugt die Sitzung für einen Baum. `tree` ist ein `SettingsTree` aus
[`load_definitions`](kern.md#laden-von-definitionen) oder `load_catalog_layout`;
`adapters` ist eine Folge von `SettingsAdapter` oder ein Mapping Name → Adapter. Fehlt ein
in der Definition deklarierter Adapter, bleibt er „nicht angebunden“ und seine Elemente
sind nicht bedienbar. `operation_timeout` ist die Sekundenfrist je Adapteraufruf,
`immediate_delay` die Entprellzeit für `apply: immediate`. `parent` ist der Qt-Elternknoten.

Beim Aufbau werden Zustände angelegt, deklarierte Adapter geprüft, Sperren und
Berechtigungen aus dem Baum übernommen und Grenzen sowie Bedienbarkeit berechnet.
`start()` ruft danach `describe()`, `read()` und die Auswahllisten ab.

**API-Übersicht.** Die folgenden Mitglieder bilden den gesamten Vertrag; die
Unterabschnitte erklären Semantik und Sonderfälle.

| Bereich | Mitglieder |
|---|---|
| Lebenszyklus | `start()`, `close()`, `reload(adapter=None)`, `busy`, `dirty`, `tree`, `adapters`, `redactor`, `operation_timeout`, `immediate_delay` |
| Werte | `element(element_id)`, `state(element)`, `value(element_id)`, `values()`, `edit(element_id, value, input_error="")`, `discard(element_id)`, `discard_all()`, `drafts(apply=None)`, `constraints(element)`, `validate(element, value)`, `condition_value(element_id, of)`, `hotkey_conflict(element, sequence)`, `known_hotkeys(element)` |
| Übernehmen | `submit()`, `submit_explicit(element_id)`, `submission_finished` |
| Aktionen | `register_action(name, handler)`, `trigger(element_id)`, `run_element_action(element_id, name, params, done)`, `action_state(element_id)`, `action_changed` |
| Rechte | `auth(scope)`, `authenticate(element_id, credentials)`, `lock(scope, reason="Gesperrt")`, `permission_granted(adapter, scope)`, `auth_area_access(element)`, `auth_changed` |
| Zugriff/Diagnose | `access(element)`, `adapter_status(adapter)`, `adapter_status_name(adapter)`, `diagnostics`, `log(kind, target, message, data=None, external=False)`, `choices_source(element)`, `options(source)` |
| Signale | `state_changed`, `access_changed`, `choices_changed`, `constraints_changed`, `structure_changed`, `adapter_status_changed`, `diagnostics_changed`, `busy_changed`, `event_logged` |


| Mitglied | Bedeutung |
|---|---|
| `tree`, `adapters` | Elementbaum und angebundene Adapter (Name → Instanz) |
| `redactor` | sitzungseigener `Redactor` für alle Meldungen und Protokolle |
| `operation_timeout`, `immediate_delay` | konfigurierte Fristen in Sekunden |
| `start()` / `close()` | Adapter starten bzw. Sitzung sofort beenden |
| `reload(adapter=None)` | Metadaten, Werte und Auswahllisten erneut abrufen; Entwürfe bleiben |
| `busy` | `True`, solange Schreiben, Prüfung oder Aktion läuft |
| `dirty` | `True`, solange mindestens ein Entwurf offen ist |

`start()` ist idempotent. `close()` meldet alle Adapter ab, stoppt Zeitgeber und verwirft
spätere Antworten; es wartet nicht auf blockierende Adapter. Nach `close()` ändern
eintreffende Ergebnisse keinen Zustand mehr.

`operations(element)` liefert angebotene Fähigkeiten zur sichtbaren Bindung.
`draft_discarded(element_id)` meldet eine lokale Verwerfung an Editoren, auch
wenn eine Eingabe noch keinen gültigen Session-Entwurf ergeben hat.

## Werte, Entwürfe und Validierung

| Mitglied | Bedeutung |
|---|---|
| `element(element_id)` | Element per ID; unbekannte ID → `KeyError` |
| `state(element)` | `ValueState` der Bindung (Element oder ID) |
| `value(element_id)` | angezeigter Wert: Entwurf vor Wunsch vor wirksam |
| `values()` | geschwärzte Übersicht je Bindung für Roh-JSON-Ansichten |
| `edit(element_id, value, *, input_error="")` | Entwurf setzen; `False`, wenn nicht bedienbar |
| `discard(element_id)` / `discard_all()` | einzelnen bzw. alle offenen Entwürfe verwerfen |
| `drafts(*, apply=None)` | Elemente mit offenem Entwurf, optional nach Übernahmemodus |
| `constraints(element)` | wirksame Grenzen (Definition ∩ Adapter ∩ Auswahl) |
| `validate(element, value)` | Fehlertext oder `None`; prüft Grenzen und Hotkey-Konflikte |
| `condition_value(element_id, of)` | Wert für Bedingungen (`draft`, `requested`, `effective`) |
| `hotkey_conflict(element, sequence)` | belegter Besitzer oder `None` |
| `known_hotkeys(element)` | alle bekannten Belegungen (normalisiert → Besitzer) |

`edit()` kapselt neue Geheimtexte sofort in `SecretValue` und registriert sie beim
Redactor. Ein leerer Geheimtext verwirft den Entwurf („unverändert lassen“). Nicht
bedienbare Elemente werden mit einer Protokollmeldung abgelehnt. Bei
`apply: immediate` startet nach `immediate_delay` eine Übermittlung, sofern der Entwurf
gültig ist; ein laufender Schreibvorgang hält den neuesten Entwurf zurück und sendet ihn
erst danach.

`discard_all()` ist der Weg für „Abbrechen“: Es verwirft nur lokale, noch nicht
übermittelte Entwürfe. Beim Verwerfen einer offenen Bearbeitung stellt die Ansicht den
Stand beim Öffnen wieder her, ohne eine Übermittlung auszulösen.

## Übernehmen

<!-- ref: dynamic_settings_widget.session.SubmissionReport -->
### `SubmissionReport`

Stufe: stabil · Datenklasse · Tests: `test_session.py`

Ergebnis eines „Übernehmen“. Das Objekt wird während der Übermittlung fortgeschrieben und
mit `finished=True` über `submission_finished` gemeldet.

| Feld / Mitglied | Bedeutung |
|---|---|
| `results` | Element-ID → `WriteResult` je beantworteter Änderung |
| `invalid` | Elemente mit ungültiger Eingabe (nichts wird übermittelt) |
| `withheld` | Elemente mit Entwurf, die derzeit nicht bedienbar sind |
| `finished` | `True`, wenn alle offenen Antworten eingetroffen sind |
| `ok` | keine ungültigen, zurückgehaltenen oder fehlgeschlagenen Ergebnisse |
| `failed`, `first_problem` | fehlgeschlagene Elemente bzw. erstes Problem |
| `count(*statuses)` | Anzahl Ergebnisse mit einem der `WriteStatus`-Werte |
| `summary()` | deutschsprachige Kurzfassung für die Oberfläche |

| Mitglied | Bedeutung |
|---|---|
| `submit()` | alle Entwürfe mit `apply` ≠ `explicit` übermitteln; liefert den Bericht |
| `submit_explicit(element_id)` | Element mit eigener Übernahmeaktion (z. B. Verbinden) ausführen |

`submit()` prüft zuerst alle bedienbaren Entwürfe. Ist einer ungültig, wird **nichts**
gesendet und der Bericht enthält `invalid`. Pro Adapter geht ein Paket mit
`WriteRequest`-Objekten hinaus; jede Änderung wird einzeln beantwortet. Fehlt ein
Ergebnis, gilt der Schlüssel als `UNKNOWN` und wird neu gelesen. `DENIED` entzieht die
betroffene Freigabe. `PENDING` bleibt als angenommen, aber noch nicht wirksam sichtbar.
Vorgemerkte neuere Entwürfe werden nach der Antwort gesendet, wenn sie noch dem
vorgemerkten Wert entsprechen.

`submit_explicit()` verlangt eine Übernahmeaktion (`actions.apply`) am Element, einen
gültigen Wert und ein bedienbares Element. Ein bewusstes erneutes Verbinden mit
unverändertem Wert ist erlaubt. Das Ergebnis wird wie ein Schreibvorgang verbucht.

## Aktionen

| Mitglied | Bedeutung |
|---|---|
| `register_action(name, handler)` | Anwendungsaktion im GUI-Thread registrieren |
| `trigger(element_id)` | Aktion eines Aktionselements auslösen |
| `run_element_action(element_id, name, params, done)` | benannte Elementaktion (`test`, `apply`) ausführen |
| `action_state(element_id)` | `ActionState` mit `busy`, `result`, `finished_at` |
| `action_changed` | Signal nach Zustands- oder Ergebnisänderung (Element-ID) |

Anwendungsaktionen (`ActionRef.adapter is None`) ruft die Sitzung direkt im GUI-Thread auf;
Adapteraktionen laufen über den Adapter im Hintergrund. `params_from` setzt Parameter aus
dem Entwurf des genannten Elements zusammen, `extra` überschreibt sie. Aktionsergebnisse
werden geschwärzt; strukturierte `data` gelten als Daten von außen und werden streng
redigiert. Fehlt eine registrierte Anwendungsaktion, meldet das Ergebnis einen Fehler,
statt still zu bleiben.

## Berechtigungen und Authentifizierung

<!-- ref: dynamic_settings_widget.session.AuthStatus -->
### `AuthStatus`

Stufe: stabil · `str`-Enum · Tests: `test_session.py`, `test_korrekturlauf.py`

Zustand einer Berechtigung: `LOCKED` (gesperrt), `CHECKING` (Prüfung läuft), `GRANTED`
(freigegeben), `FAILED` (Prüfung fehlgeschlagen).

<!-- ref: dynamic_settings_widget.session.AuthState -->
### `AuthState` (indirekt)

Stufe: indirekt (`dynamic_settings_widget.session`) · Datenklasse · Quelle:
[session.py](../../src/dynamic_settings_widget/session.py)

Zustand je `ScopeRef`: `status` (`AuthStatus`), `message`, `generation` (Generationzähler
gegen späte Antworten) und `external` (`True`, wenn der Adapter die Berechtigung von außen
verwaltet; dann darf eine bloße Meldung sie erteilen). Über Zugangsdaten verwaltete
Berechtigungen bleiben immer intern.

| Mitglied | Bedeutung |
|---|---|
| `auth(scope)` | `AuthState` einer Berechtigung |
| `authenticate(element_id, credentials)` | Zugangsdaten prüfen; Freigabe erst nach Bestätigung |
| `lock(scope, reason="Gesperrt")` | Sperren bzw. abmelden; laufende Prüfungen werden gegenstandslos |
| `permission_granted(adapter, scope)` | ist die Berechtigung freigegeben? |
| `auth_area_access(element)` | Bedienbarkeit des Auth-Bereichs ohne dessen eigene Sperre |
| `auth_changed` | Signal `(adapter, scope)` nach jeder Änderung |

`authenticate()` akzeptiert nur Elemente mit `auth.mode == "credentials"` und bedienbarem
Auth-Bereich. Werte werden als `SecretValue` gekapselt und registriert; jede Prüfung erhöht
die Generation. Antworten älterer Generationen werden verworfen und eine dabei erteilte
Freigabe wird über `revoke()` zurückgegeben. Nur `AuthResult.granted is True` gibt frei.
`ContextChanged` entzieht alle Freigaben des Adapters.

## Bedienbarkeit, Status und Diagnose

<!-- ref: dynamic_settings_widget.session.Access -->
### `Access`

Stufe: stabil · unveränderliche Datenklasse · Tests: `test_session.py`, `test_render.py`

Berechnete Bedienbarkeit eines Elements: `visible`, `enabled`, `read_only`, `locked` und
`reasons` (Tupel lesbarer Begründungen). `editable` ist nur `True`, wenn das Element
sichtbar, aktiviert, nicht schreibgeschützt und nicht gesperrt ist.

| Mitglied | Bedeutung |
|---|---|
| `access(element)` | gecachtes `Access` (Element oder ID) |
| `adapter_status(adapter)` | `(status, message)` mit `unknown`, `online` oder `offline` |
| `adapter_status_name(adapter)` | nur der Statusname |
| `diagnostics` | gesammelte `Diagnostic`-Einträge von Sitzung und Adaptern |
| `log(kind, target, message, data=None, *, external=False)` | redigierten Eintrag protokollieren |
| `choices_source(element)` | `ChoicesSource` oder `None` |
| `options(source)` | zuletzt geladene `Option`-Folge oder `None` |

Sperren werden aus `Guard`-Einträgen vereinigt: fehlende Berechtigung, Bedingungen für
`enabled`/`read_only` und Schreibschutz durch Adaptermetadaten. Fehlt ein Wert noch oder
ist er nicht verfügbar, ist das Element deaktiviert; ein Datentyp- oder Grenzkonflikt
macht es schreibgeschützt. Die Begründungen sind für Tooltips und Diagnosen gedacht.
`log(..., external=True)` behandelt Freitext und Daten als Angaben von außen und wendet
die strengere Redaktion an.

## Signale

| Signal | Parameter | Auslöser |
|---|---|---|
| `state_changed` | Element-ID | Wert-, Entwurfs-, Problem- oder Statusänderung |
| `access_changed` | Element-ID | Bedienbarkeit hat sich geändert |
| `choices_changed` | Element-ID | neue Auswahlliste für das Element |
| `constraints_changed` | Element-ID | wirksame Grenzen haben sich geändert |
| `structure_changed` | Container-ID | Auffanggruppe wurde neu befüllt |
| `auth_changed` | Adapter, Berechtigung | Auth-Zustand geändert |
| `adapter_status_changed` | Adapter | Verbindungszustand geändert |
| `action_changed` | Element-ID | Aktion gestartet oder beendet |
| `submission_finished` | `SubmissionReport` | Übernahme vollständig beantwortet |
| `diagnostics_changed` | – | neue oder entfernte Diagnose |
| `busy_changed` | `bool` | Beschäftigt-Zustand gewechselt |
| `event_logged` | `LogEvent` | neuer Protokolleintrag |

<!-- ref: dynamic_settings_widget.session.LogEvent -->
### `LogEvent`

Stufe: stabil · Datenklasse · Tests: `test_report_redaction.py`

Bereits geschwärzter Protokolleintrag: `time`, `kind` (z. B. `read`, `edit`, `submit`,
`result`, `auth`, `context`), `target`, `message` und optionale `data`. Die Sitzung gibt
niemals ungeschwärzte Geheimwerte oder private Pfade in `event_logged` aus.

<!-- ref: dynamic_settings_widget.session.ActionState -->
### `ActionState` (indirekt)

Stufe: indirekt (`dynamic_settings_widget.session`) · Datenklasse · Quelle:
[session.py](../../src/dynamic_settings_widget/session.py)

Zustand einer Elementaktion: `busy`, letztes `result` (`ActionResult`) und `finished_at`.
Nur gelesen; verändert wird er ausschließlich durch die Sitzung.
