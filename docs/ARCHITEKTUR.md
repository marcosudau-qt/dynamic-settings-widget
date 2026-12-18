# Architektur

```text
JSON ─► core (Parser, Overrides, Baum) ─► SettingsSession ◄─► Adapter (Hintergrundthreads)
                                              ▲
                                              ▼
                       ui (Renderer, Zeile, Container, Dialog) ─► widgets (Bridge) ─► standalone
```

`standalone/` enthält die autarken Einzeldatei-Widgets (nur Standardbibliothek und
PySide6, keine Importe untereinander). `widgets/` ist die dünne Framework-Schicht darüber:
`bridge.py` übersetzt `Constraints`, `Option` und `SECRET_SET` an der Grenze, `base.py`
stellt `ValueEditor` für eigene Editoren bereit, `theme.py` Farben für Renderer-Teile.

## Wesentliche Entscheidungen

| Entscheidung | Begründung |
|---|---|
| Verschachteltes JSON mit verpflichtender `id`, abgeleitetem Pfad und eigener Bindung | Hierarchie bleibt lesbar; Verschieben ändert weder Identität noch Daten |
| Bedingungen verweisen auf IDs | unabhängig von der Layoutposition |
| Overrides als Operationsliste, atomar | deterministisch, einzeln diagnostizierbar, nie halb angewendet |
| Sperren als vereinigte Liste einzelner „Guards“ je Element | Overrides können Sperren nur ergänzen; alle Gründe sind benennbar |
| Adapter blockierend, Ausführung in Daemon-Threads der Sitzung | einfach zu schreiben, kein Qt-Wissen nötig, Schließen wartet nie |
| Qt-Signale mit `QueuedConnection` als einziger Rückweg | UI-Änderungen ausschließlich im GUI-Thread |
| Zustandsmodell ohne Qt mit Token, Epoche, Revision, Sequenz | verspätete Antworten überschreiben nichts Neueres und sind direkt testbar |
| Optimistische Konflikterkennung statt verteilter Transaktion | Teilergebnisse mehrerer Adapter werden ehrlich einzeln gemeldet |
| Sitzung überdauert Dialog | Abbrechen/Schließen macht laufende Übermittlungen nicht „ungeschehen“ |
| Spinboxen auf `QDoubleSpinBox` (auch Ganzzahl) | exakt bis ±2⁵³ statt 32 Bit, einheitliche Logik |
| Laufzeitabhängigkeit nur `PySide6-Essentials` | klein, frei, lokal |
| Widgets als autarke Einzeldateien, Framework-Anbindung per Unterklasse | Übernahme in fremde Projekte durch Kopieren einer Datei; keine zweite Implementierung |
| Kleine Hilfen je Datei kopiert (markierte Blöcke, Gleichheitstest) | Autarkie ohne gemeinsames Hilfsmodul; Test verhindert Auseinanderlaufen |
| Unbekannte Werte leer darstellen | keine erfundenen Daten vor dem Laden oder ohne Verbindung |

## Übernahme und Konflikte

1. **Übernehmen/OK** prüft alle bedienbaren Entwürfe. Ist einer ungültig, wird nichts
   übermittelt und zur Stelle gesprungen.
2. Pro Adapter geht ein Paket hinaus; jede Änderung wird einzeln beantwortet.
3. Entwürfe nicht bedienbarer (gesperrter, ausgeblendeter) Elemente werden
   zurückgehalten und benannt.
4. Wer während einer Übermittlung weiter bearbeitet, behält seinen neueren Entwurf.
   Ein erneutes „Übernehmen“ wird vorgemerkt und nur mit genau diesem Wert gesendet.
5. `CONFLICT`: Der fremde Wert bleibt stehen und wird angezeigt; erneutes Übernehmen
   überschreibt bewusst.
6. `UNKNOWN`: Es wird neu gelesen. Entspricht der Stand dem Wunsch, ist er bestätigt,
   sonst bleibt „Unklar“ sichtbar.
7. **OK** schließt nur nach vollständig erfolgreicher Antwort, **Abbrechen** verwirft
   Entwürfe, nicht bereits Übermitteltes.
8. `apply: explicit` (Verbindungen) ist unabhängig; OK fragt vor dem Verwerfen nach.

## Berechtigungen

Je `(Adapter, Berechtigung)` gibt es einen Zustand mit Generationszähler. Sperren,
Schlüsseländerung, Entzug und Kontextwechsel erhöhen ihn; Antworten älterer
Generationen werden verworfen und eine dabei erteilte Freigabe zurückgegeben.
Berechtigungen mit Zugangsdaten werden nie durch bloße Meldungen erteilt.

## Geheimnisse

Geheimwerte werden früh in `SecretValue` gekapselt (kein Klartext in `repr`, Pickle,
JSON). Alle Ereignisse gehen durch den `Redactor`, der sensible Feldnamen schwärzt und
jeden bekannt gewordenen Geheimtext ab 3 Zeichen (auch URL-/JSON-kodiert) in beliebigen
Texten durch `•••` ersetzt. Kürzere Geheimtexte (1–2 Zeichen) lassen sich nicht
sinnvoll einzeln ersetzen: Enthält Freitext eines Adapters (Fehler-, Auth-, Status-,
Aktions- und Schreibantworten, Wertmeldungen, Kontext- und Berechtigungsgründe) einen
davon an beliebiger Stelle, wird die **ganze Meldung** durch einen generischen Text
ersetzt; in eigenen Protokolltexten der Sitzung gilt das bei einem Vorkommen als
eigenes Wort. Vom Adapter gelieferte Aktionsdaten werden ebenso streng behandelt.

Optionale Adapterdetails bleiben an bestehende Request-Tokens, Kontexte, Revisionen
und Sequenzen gebunden. Bestätigte Folgewerte laufen über denselben Zustandspfad
wie `ValuesChanged`. Gebundene Aktionen verwenden die aktuelle Metadatenfreigabe
und die bestätigte Basisrevision. Die Ausführung und Rechteprüfung liegen beim Adapter.

## Öffentliche Schnittstellen

- Laden: `load_definitions`, `LoadResult`, `DefinitionError`, `Diagnostic`, `OVERRIDE_ENV`
- Register: `default_registry`, `TypeRegistry.register_widget/_container/_element`, `opt`
- Sitzung: `SettingsSession` (`start`, `close`, `reload`, `edit`, `discard`,
  `discard_all`, `submit`, `submit_explicit`, `trigger`, `authenticate`, `lock`,
  `register_action`, `state`, `access`, `value`, `values`; Signale `state_changed`,
  `access_changed`, `submission_finished`, `event_logged` …)
- Oberfläche: `SettingsDialog`, `SettingsPanel`, `SettingsView`
- Adapter: `SettingsAdapter`, `MemoryAdapter`, Ergebnis-, Ereignis- und Fehlerklassen
- Erweiterung: `ValueEditor`, `ElementWidget`, `ContainerWidget`, `BoxContainer`, `BuildContext`

## Bekannte Grenzen

- Oberflächentexte sind deutsch; es gibt keine Übersetzungsschicht.
- `int_spin` und der Integer-Modus von `slider_spin` sind auf ±2⁵³ beschränkt.
  Der Datentyp `int` und `exact_int` arbeiten mit exakten Python-Ganzzahlen.
  Die Session sperrt Qt-Zahleneditoren bei unpassenden Werten oder Grenzen.
- `object` und `object_list` haben eine eingebaute Leseansicht. Die Validierung
  unterstützt die unter [Definitionsformat](DEFINITIONSFORMAT.md) genannten Strukturgrenzen.
- Hotkeys: eine einzelne Kombination; die Windows-Taste fängt das Betriebssystem meist ab.
- Konflikte werden gegen bekannte Belegungen geprüft, nicht systemweit.
- Farben folgen der Qt-Palette; ein anwendungsweites Stylesheet mit eigenen
  Hintergrundfarben verändert die Palette nicht und kann die Kontraste beeinflussen.
- `pattern` wird als Python-Regex ausgewertet; Definitionen und Adaptermetadaten gelten
  insoweit als vertrauenswürdig (kein Schutz vor absichtlich langsamen Mustern).
- Ein Adapter, der dauerhaft hängt, belegt seine Arbeitsthreads; nach der
  Zeitüberschreitung gilt der Ausgang als unklar.
- `values()` zeigt Werte normaler Textparameter; Geheimnisse müssen als `secret`
  beschrieben sein (zusätzlich greift die Namenserkennung).
- Der Datentyp `connection` trägt genau `address` und `endpoint`.
- Ist ein sehr kurzer Geheimwert (1–2 Zeichen) registriert, werden Adaptermeldungen, die
  diese Zeichenfolge irgendwo enthalten, vollständig ausgeblendet – bei einem einzelnen
  Buchstaben betrifft das viele Meldungen. Sicherheit geht hier vor Lesbarkeit.
- Die Pfadprüfung (`check`) prüft nur lokale absolute Pfade; Netzlaufwerke werden unter
  Windows am Laufwerkstyp erkannt, unter anderen Systemen gelten eingehängte Netzpfade
  als lokal.
- Die Einzeldateien enthalten bewusst kleine identische Hilfsblöcke; Änderungen daran
  sind in allen Dateien gleich vorzunehmen (der Test `test_copied_blocks_are_identical`
  meldet Abweichungen).
