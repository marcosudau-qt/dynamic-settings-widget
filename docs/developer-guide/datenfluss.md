# Datenfluss und Lifecycle

Der Ablauf ist in zwei Schleifen geteilt: eine **Ladeschleife** (Definition → Sitzung →
Adapter) und eine **Bearbeitungsschleife** (Entwurf → Übernehmen → Antwort → neuer
Zustand). Die Ansicht beobachtet beide, greift aber nie direkt in Adapter oder Werte ein.

## Lebenszyklus

```mermaid
sequenceDiagram
    participant Host
    participant Loader as load_definitions
    participant Session as SettingsSession
    participant Adapter
    participant View as SettingsView
    Host->>Loader: Definition + Registry
    Loader-->>Host: LoadResult (tree, diagnostics)
    Host->>Session: SettingsSession(tree, adapters)
    Host->>Session: start()
    Session->>Adapter: start() (GUI-Thread)
    Session->>Adapter: describe()
    Adapter-->>Session: AdapterDescription
    Session->>Adapter: read(keys)
    Adapter-->>Session: ValueReports
    Session->>Adapter: choices(list_name)
    Adapter-->>Session: Options
    Host->>View: SettingsDialog(session, registry)
    View->>Session: Zustände und Access lesen
    Host->>Session: close()
```

### 1. Laden

`load_definitions()` liest die Basis, wendet Overrides an und baut den Baum. Fehler in der
Basis lösen `DefinitionError` aus; ein fehlerhafter Override führt zum vollständigen
Rückfall auf die Basis und setzt `LoadResult.override_error`. Die Diagnosen gehören zum
Ladevorgang und werden der Sitzung bzw. dem Dialog zusätzlich übergeben. Nach dem Laden
ist der Baum unveränderlich, abgesehen von Auffanggruppen, die die Sitzung aus
Adaptermetadaten ergänzt.

### 2. Aufbau

Der Konstruktor von `SettingsSession` legt für jede Bindung einen `ValueState` an,
übernimmt Sperren und Berechtigungen aus dem Baum und berechnet Grenzen und Access. Fehlt
ein deklarierter Adapter, wird das als Diagnose gemeldet; die betroffenen Elemente sind
nicht bedienbar. `start()` ist idempotent und ruft je Adapter `start()`, `describe()`,
`read()` und die benötigten Auswahllisten auf.

### 3. Anzeige

Die Ansicht baut den Baum über das Register. Sie liest `state()`, `access()`,
`constraints()` und `options()` und verbindet die Signale. Ein Element erscheint erst,
wenn sein Widget gebaut ist; Werte können vorher `UNSET` sein und werden als Platzhalter
gezeigt. Die Ansicht schreibt nie in den Baum.

### 4. Bearbeiten

Eine Benutzereingabe führt über den Editor zu `SettingsSession.edit()`. Die Sitzung:

1. prüft `access(element).editable`,
2. kapselt Geheimwerte und registriert sie beim Redactor,
3. setzt den Entwurf und validiert ihn,
4. meldet `state_changed` und ggf. `access_changed`,
5. startet bei `apply: immediate` einen entprellten Schreibvorgang.

Ein laufender Schreibvorgang wird nicht unterbrochen. Ein neuerer Entwurf bleibt stehen
und wird nach der Antwort gesendet, wenn er noch dem vorgemerkten Wert entspricht.

### 5. Übernehmen

`submit()` sammelt alle Entwürfe mit `apply` ≠ `explicit`. Ungültige Entwürfe verhindern
die gesamte Übernahme. Nicht bedienbare Entwürfe werden zurückgehalten und benannt. Pro
Adapter geht **ein** Paket mit `WriteRequest`-Objekten hinaus; der Adapter beantwortet
jede Änderung mit einem `WriteResult`.

Die Antwort wird über Token und Revision zugeordnet. Ein verspätetes Ergebnis wird
verworfen. `DENIED` entzieht die betroffene Freigabe, `UNKNOWN` löst ein erneutes Lesen
aus. Der `SubmissionReport` wird fortgeschrieben und mit `submission_finished` als
vollständig gemeldet.

`apply: explicit` ist ein eigener Weg: `submit_explicit()` ruft die Übernahmeaktion des
Elements auf (z. B. „Verbinden“) und verbucht deren `ActionResult` als Schreibresultat.
Ein bewusstes erneutes Verbinden mit unverändertem Wert ist erlaubt.

### 6. Schließen

`close()` meldet Adapter ab, stoppt Zeitgeber und verwirft späte Antworten. Es wartet
nicht auf blockierende Adapter. Die Sitzung kann danach nicht wieder gestartet werden;
für einen neuen Dialog wird eine neue Sitzung erzeugt oder dieselbe Sitzung weiter
verwendet, solange sie nicht geschlossen ist.

## Adaptermeldungen

Adapter dürfen jederzeit `emit()` aufrufen. Die Sitzung stellt die Meldung über eine
Qt-Warteschlange in den GUI-Thread:

| Meldung | Wirkung |
|---|---|
| `ValuesChanged` | Werte übernehmen, Geheimwerte registrieren, Access neu berechnen |
| `ChoicesChanged` | betroffene Auswahlliste neu laden |
| `PermissionChanged` | externe Berechtigung erteilen/entziehen |
| `StatusChanged` | Adapterstatus und Bedingungen aktualisieren |
| `ContextChanged` | Freigaben entziehen, Werte verfallen lassen, neu laden |
| `MetadataChanged` | Beschreibung und Werte neu abrufen |

Veraltete Meldungen werden über `sequence` bzw. die Abrufepoche verworfen. Ein
Kontextwechsel macht laufende Übermittlungen `UNKNOWN` und lässt Entwürfe als „zu prüfen“
stehen.

## Abbruch und Wiederherstellung

„Abbrechen“ verwirft lokale Entwürfe, nicht bereits übermittelte Änderungen. Eine offene
Bearbeitung kann die Ansicht auf den Stand beim Öffnen zurückstellen, ohne eine
Übermittlung auszulösen. Ein `ContextChanged` ist kein Abbruch: Entwürfe bleiben erhalten,
aber Berechtigungen und bekannte Werte werden zurückgesetzt.
