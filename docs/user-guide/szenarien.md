# Typische Szenarien

Die meisten Szenarien lassen sich direkt mit
[`examples/zustaende_und_rechte.py`](../../examples/zustaende_und_rechte.py) ausprobieren.
Die Schaltflächen rechts im Beispiel simulieren, was eine Anwendung oder ein Server tun würde.

![Beispiel „Zustände und Rechte“: generierte Einstellungen mit Grenzen, Auswahlliste, Mehrfachauswahl, Muster, ausstehendem und schreibgeschütztem Wert](../assets/user-guide/zustaende_und_rechte.png)

## Werte und Grenzen

Jede Einstellung hat einen **Datentyp** (`bool`, `int`, `float`, `string`, `secret`, `color`,
`font`, `path`, `hotkey`, `choice`, `multi_choice`, `connection`) und optional ein
**Widget** und **Grenzen**:

```json
{ "id": "audio.gain", "type": "setting", "label": "Verstärkung", "datatype": "float",
  "widget": "slider_spin", "bind": "audio.gain", "min": -20, "max": 20, "step": 0.5, "precision": 1, "unit": "dB" }
```

- Werte werden strikt geprüft und nie still umgewandelt oder gekappt: `5.0` ist keine
  Ganzzahl, `1` kein Wahrheitswert.
- Grenzen aus der Definition und aus den Adaptermetadaten (`KeyMeta.constraints`) gelten
  gemeinsam; maßgeblich ist jeweils die strengere.
- Eine Eingabe außerhalb der Grenzen wird als ungültig markiert und nicht übernommen.
  Meldet ein Adapter einen Wert außerhalb der Grenzen, wird er unverändert angezeigt und
  ebenfalls als ungültig markiert.
- `optional: true` erlaubt „nicht gesetzt“; leerer Text ist dagegen ein Wert
  (mit `min_length: 1` verboten). Für Text gibt es `pattern` als regulären Ausdruck.

Welche Widgets und Grenzen zu welchem Datentyp passen, steht im
[Definitionsformat](../DEFINITIONSFORMAT.md#einstellungen).

## Auswahllisten

- **Feste Auswahl:** `"choices": ["de", "en"]` oder `[{"value": "de", "label": "Deutsch"}]`.
- **Vom Adapter geliefert:** `"choices_from": "devices"`. Ändert der Adapter die Liste
  (`MemoryAdapter.set_choices`), aktualisiert sich die Oberfläche. Ein gewählter Wert, der
  nicht mehr in der Liste steht, bleibt sichtbar und wird als ungültig markiert.
- **Mehrfachauswahl:** Datentyp `multi_choice` mit `min_items`/`max_items`.

## Zustände einer Einstellung

| Zustand | Bedeutung | Auslöser im Beispiel |
|---|---|---|
| geändert | Entwurf liegt vor, noch nicht übermittelt | Wert bearbeiten |
| wird übernommen | Übermittlung an den Adapter läuft | **Übernehmen** |
| ausstehend | Adapter hat angenommen, wirksam erst später (z. B. nächste Aktivierung) | *Puffer* ändern, übernehmen; danach *Ausstehendes wirksam machen* |
| ungültig | Eingabe oder gemeldeter Wert verletzt Grenzen | *Verstärkung* über 12 dB, *Kürzel* in Kleinbuchstaben |
| abgelehnt | Adapter hat den Wert fachlich abgelehnt | – (eigener Adapter: `WriteStatus.REJECTED`) |
| Konflikt | Wert wurde zwischenzeitlich anderweitig geändert | *Verstärkung* bearbeiten, *Fremdänderung*, dann übernehmen |
| unklar | Ausgang der Übermittlung unbekannt (z. B. Zeitüberschreitung) | – (TestLab-Szenario *Unklarer Ausgang*) |
| nicht verfügbar | Adapter bietet den Wert nicht an oder ist nicht erreichbar | – |

Eine bestätigte Eingabe ist noch keine Speicherung: Erst die Antwort des Adapters
entscheidet. `effect` in der Definition (`next_activation`, `restart` …) ist reine
Information für die Anzeige.

## Rechte und geschützte Bereiche

- **Schreibschutz durch den Adapter:** Ohne `KeyMeta(writable=True)` ist ein Wert nur
  lesbar (im Beispiel *Version*).
- **Berechtigung:** `KeyMeta(permission="admin")` bzw. `"permission"` in der Definition
  sperrt die Einstellung, bis die Berechtigung vorliegt.
- **Geschützter Bereich:** Ein Container `protected_group` mit `auth`-Angabe zeigt eine
  Anmeldung (`mode: "credentials"`) oder wartet auf eine vom Adapter gemeldete Freigabe
  (`mode: "external"`). Im Beispiel gibt der Schlüssel `demo` den Bereich *Verwaltung* frei;
  *Freigabe entziehen* sperrt ihn sofort wieder.

Zugangsdaten gehören nie in Definitionen oder Overrides. Eingegebene Geheimwerte werden
als `SecretValue` übergeben und in Protokollen geschwärzt.

## Aktionen und Rückmeldungen

Ein Element `action` löst eine Adapteraktion aus, optional mit Rückfrage (`confirm`) und mit
Werten anderer Einstellungen als Parameter (`params_from`). Ein Element `info` kann das
Ergebnis anzeigen (`"source": {"action_result": "<id der Aktion>"}`). Liefert die Aktion
`ActionResult(False, "…")`, erscheint die Meldung als Fehler; die übrigen Einstellungen
bleiben unberührt.

Aktionen ohne Adapter registriert die Anwendung mit `session.register_action(name, handler)`.

## Serververbindung

Der Datentyp `connection` mit dem Widget `server_connection` bearbeitet Adresse und
Endpunkt. **Testen** und **Übernehmen** sind getrennte Aktionen des Adapters: Testen ändert
nichts, erst Übernehmen wechselt das Ziel. Eine Verbindung wird nicht mit **OK**
gespeichert.

![Beispiel „Verbindung und Sound“ ohne installiertes Audioextra](../assets/user-guide/verbindung_und_sound.png)

Ausprobieren: [`examples/verbindung_und_sound.py`](../../examples/verbindung_und_sound.py).
Adressen mit „fail“ scheitern dort absichtlich; es wird keine Netzwerkverbindung aufgebaut.

## Soundauswahl und Audioextra

Das Widget `sound_selection` (Datentyp `string`) zeigt einen Katalog lokaler Sounddateien
aus gebündelten und zusätzlichen Ordnern. Gespeichert wird eine Referenz wie
`bundled:feedback/Signal.wav`, die beim Verschieben der Anwendung gültig bleibt.

- Relative Ordner werden gegen die Ressourcenbasis der Anwendung aufgelöst:
  `default_registry(resource_root=...)`.
- Die Vorschau braucht das Extra `audio` (siehe [Installation](installation.md#optionales-audioextra)).
  Ohne es nennt die Zeile die fehlende Komponente, wie im Bild oben.
- Eine später fehlende Datei bleibt ausgewählt und wird als nicht verfügbar angezeigt.

Alle Optionen und Hinweise für PyInstaller: [Soundauswahl](../WIDGETS.md#soundauswahl).

## Eigene Widgets und Container

Eigene Editoren und Container werden im Register angemeldet, ohne den Renderer zu ändern:

```python
registry.register_widget("dial", lambda ctx: DialEditor(), datatypes={"int"}, options={})
registry.register_container("card", CardContainer, options={})
```

Vollständiges Beispiel: [`examples/eigener_typ.py`](../../examples/eigener_typ.py).
Vertrag und Regeln: [Eigene Adapter und eigene Typen](../ERWEITERN.md) und
[Editorvertrag](../EDITOR_VERTRAG.md).

## TestLab und HTTP-Testserver

Das TestLab führt alle eingebauten Typen, Zustände und Fehlerfälle interaktiv vor – mit einem
In-Memory-Dummy und einem lokalen HTTP-Testserver, der nur an `127.0.0.1` bindet.

```powershell
python -m dynamic_settings_widget.testlab
```

Bereiche, Szenarien und Startoptionen: [TestLab und Testserver](../TESTLAB.md). Das
HTTP-Protokoll des Testservers dient nur dem TestLab und ist kein Vorschlag für produktive
Server.
