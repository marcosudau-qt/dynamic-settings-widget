# Fehler- und Threading-Modell

Das Paket trennt strikt zwischen dem GUI-Thread und den Arbeitsthreads der Adapter. Diese
Trennung ist die Grundlage dafür, dass ein langsamer Dienst die Oberfläche nicht einfriert
und dass späte Antworten keinen neueren Zustand überschreiben.

## Threads

| Akteur | Thread | Darf blockieren |
|---|---|---|
| `SettingsSession` und alle öffentlichen Methoden | GUI-Thread | nein |
| `SettingsAdapter.start()` / `close()` | GUI-Thread | nein |
| `describe()`, `read()`, `write()`, `choices()`, `invoke()`, `authenticate()`, `revoke()` | Arbeitsthread des `AdapterRunner` | ja |
| `emit()` | beliebig | nein (nur Signal) |
| `SettingsView`, Editoren, Dialoge | GUI-Thread | nein |

`AdapterRunner` begrenzt die gleichzeitigen Aufrufe je Adapter auf `max_concurrency`
(Standard 4). Die Reihenfolge ist nicht garantiert. Ein Aufruf, der dauerhaft hängt,
belegt einen Thread; nach `operation_timeout` (Standard 30 s) gilt der Ausgang als
`UNKNOWN`, der Thread läuft aber weiter. Das Paket kann einen blockierenden Adapter nicht
gewaltsam beenden.

## Rückweg in den GUI-Thread

Ergebnisse und Adaptermeldungen werden über private Qt-Signale mit
`Qt.ConnectionType.QueuedConnection` zugestellt. Damit gilt:

- kein Widget wird aus einem Arbeitsthread berührt,
- die Sitzung mutiert Zustände nur im GUI-Thread,
- eine Meldung nach `close()` wird verworfen,
- ein bereits zerstörtes Qt-Objekt führt nicht zu einem Absturz (die Zustellung wird
  abgefangen).

## Zuordnung und späte Antworten

Jeder Aufruf erhält eine Operations-ID. Zusätzlich schützen:

- **Token** je Schreibvorgang: Ein Ergebnis zu einem älteren Entwurf wird verworfen.
- **Epoche** je Lesevorgang: Eine Antwort auf einen älteren Abruf überschreibt keinen
  neueren Stand.
- **Revision** je Schlüssel: Der Adapter erkennt Konflikte; die Sitzung sendet
  `base_revision` mit.
- **Sequenz** je `ValueReport`: Überholende Meldungen werden aussortiert.
- **Generation** je Berechtigung: Eine verspätete Freigabe wird zurückgegeben.

Ein verspätetes Ergebnis wird protokolliert (`late`) und ändert keinen sichtbaren Zustand.

## Ausnahmen und ihre Bedeutung

### Beim Lesen und Beschreiben

| Ausnahme | Bedeutung | Reaktion der Sitzung |
|---|---|---|
| `AdapterUnavailable` | Gegenstelle nicht erreichbar, Operation sicher nicht ausgeführt | Status `offline`, Werte ggf. nicht verfügbar |
| `OutcomeUnknown` | Ausgang unklar | Status `offline`, späterer Abruf klärt |
| `PermissionDenied` | Adapter verweigert | Status `offline`, Freigabe ggf. entzogen |
| `AdapterError` | fachlicher Fehler | Diagnose/Protokoll |
| unerwartete Ausnahme | Programmier- oder Fremdfehler | als Adapterfehler protokolliert, nicht als Erfolg |

### Beim Schreiben

| Ausnahme | `WriteStatus` | Bedeutung |
|---|---|---|
| `AdapterUnavailable` | `FAILED` | sicher nicht ausgeführt, Entwurf bleibt |
| `PermissionDenied` | `DENIED` | keine Berechtigung, Bereich wird gesperrt |
| `OutcomeUnknown` | `UNKNOWN` | Ausgang unklar, wird nachgelesen |
| sonstiger `AdapterError` | `REJECTED` | fachlich abgelehnt |
| keine Antwort / Zeitüberschreitung | `UNKNOWN` | wie oben |
| unerwartete Ausnahme | `UNKNOWN` | sicherheitshalber unklar |

`FAILED` ist die einzige Schreibantwort, die sicher „nicht ausgeführt“ bedeutet. Wer
`FAILED` als „abgelehnt“ behandelt, verliert den Entwurf zu Unrecht.

## Timeouts

`operation_timeout` gilt je Aufruf. Nach Ablauf:

1. wird die Operation aus der aktiven Liste entfernt,
2. das Ergebnis `OutcomeUnknown` erzeugt,
3. bei Schreiben der Schlüssel als `UNKNOWN` gemeldet und neu gelesen,
4. eine später eintreffende Antwort nur noch für `late`-Aktionen (z. B. Rückgabe einer
   Freigabe) verwendet.

Ein Timeout ist kein Beweis, dass die Operation nicht ausgeführt wurde. Deshalb wird nie
automatisch wiederholt.

## Redaktion

Alle Texte und strukturierten Daten durchlaufen den `Redactor`:

- Lange bekannte Geheimwerte (ab 3 Zeichen) werden in beliebigen Texten durch `•••`
  ersetzt, einschließlich URL- und JSON-Kodierung.
- Enthält ein Freitext einen sehr kurzen Geheimwert (1–2 Zeichen), wird die **ganze**
  Meldung durch einen generischen Text ersetzt.
- Sensible Feldnamen (Passwort, Token, Schlüssel …) werden in strukturierten Daten
  geschwärzt.
- `SecretValue` wird als `•••`, `SECRET_SET` als `<gesetzt>`, `UNSET` als `None`
  dargestellt.
- Adapterdaten in Aktionsergebnissen gelten als extern und werden strenger behandelt.

Redaktion ist eine Schutzschicht, keine Erlaubnis, Geheimnisse weiterzugeben. Adapter
sollen strukturierte Fehlercodes statt freier Texte liefern und Geheimwerte nur als
`SECRET_SET` melden.

## Diagnosen und Protokoll

`Diagnostics` sammelt Meldungen je Quelle. Die Sitzung führt getrennte Diagnosen für sich
und je Adapter; `diagnostics` führt sie zusammen. Ein `Diagnostic` hat `severity`, `code`,
`message`, `source` und `location`. Codes sind lesbare Kennungen, kein versionierter
Vertrag.

`event_logged` liefert bereits redigierte `LogEvent`-Objekte. Das Protokoll ist für
Monitor und Fehlersuche gedacht, nicht als dauerhaftes Audit-Log. Es kann jederzeit durch
einen eigenen Empfänger weitergeleitet werden; die Sitzung schreibt standardmäßig nur auf
`logging.getLogger("dynamic_settings_widget")` mit `DEBUG`.

## Fehlersuche in der Praxis

1. **Wert bleibt „wird geladen“:** Adapter liefert keinen `ValueReport` für den Schlüssel
   oder `describe()` ist unvollständig. `complete` prüfen.
2. **Element ist gesperrt:** `access(element).reasons` lesen. Häufig fehlt eine
   Berechtigung oder der Adapter meldet `writable=False`.
3. **Schreiben kommt nie an:** `submit()` prüft zuerst alle Entwürfe. Ein ungültiger
   Entwurf verhindert die gesamte Übermittlung; `SubmissionReport.invalid` nennt ihn.
4. **Wert springt zurück:** Der Adapter meldet einen älteren Stand, oder die Revision
   passt nicht. `sequence`/`revision` prüfen.
5. **Konflikt trotz freiem Wert:** Der Adapter erkennt nur bekannte Belegungen. Hotkeys
   sind nicht systemweit geprüft.
6. **GUI friert ein:** Ein Adapter blockiert im GUI-Thread (`start`/`close`) oder ein
   Aufruf wurde nicht über die Sitzung gemacht.
