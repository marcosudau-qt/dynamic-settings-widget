# TestLab und Testserver

Das TestLab ist eine interaktive Vorführ- und Prüfoberfläche. Es verwendet ausschließlich
die echte Bibliothek (Lader, Sitzung, Renderer) mit einem In-Memory-Dummy und einem lokalen
HTTP-Testserver. Es spricht keine Hardware und keine externen Server an.

## Starten

| Weg | Befehl |
|---|---|
| installiertes Paket | `dynamic-settings-testlab` oder `python -m dynamic_settings_widget.testlab` |
| Quellstand unter Windows | `start_testlab.bat` (erwartet `.venv` im Projektordner) |

| Option | Wirkung |
|---|---|
| `--port 9000` | Port des lokalen Testservers (Standard 8765) |
| `--no-server` | Testserver nicht automatisch starten |
| `--theme system\|light\|dark` | Farbschema |
| `--style Fusion` | Qt-Stil (Standard: Stil des Systems) |
| `--profile structured` | generisches Offline-Profil für strukturierte Werte und Bindungsaktionen |
| `--profile voice-v2` | direkt mit dem Beispielprofil Voice STT V2 starten (siehe unten) |

Das TestLab startet den Testserver standardmäßig als eigenen Prozess und beendet ihn beim
Schließen. Läuft bereits ein Server auf dem Port, meldet das TestLab dies und verwendet
den laufenden.

## Bereiche

- **Basis / Override** (oben): Definition und Override wählen oder Datei öffnen, neu
  generieren, als Dialog öffnen. Enthalten sind auch fehlerhafte Beispiele.
  „Umgebungsvariable“ lädt `DYNAMIC_SETTINGS_OVERRIDE`.
- **Generierte Oberfläche**: Demo (Client/Server) oder Galerie aller Typen.
- **Einzelne Widgets**: die autarken Einzeldateien (`dynamic_settings_widget/standalone`)
  direkt instanziiert und über `configure()` eingestellt – ohne Definition, Sitzung oder
  Framework-Bridge –, mit Wertanzeige und „Nur lesen“ je Widget; dazu ActionButton,
  InfoLabel, StatusLabel, ServerConnectionEditor sowie eine ProtectedGroupBox mit
  AuthWidget (Dummy-Schlüssel wie unten).
- **Monitor** (unten): Ereignisse mit Filter, Werte als JSON, Diagnosen – geschwärzt.
- **Szenarien** (rechts): Verzögerung, Ablehnung, Störung, unklarer Ausgang, Konflikt,
  Teilfehler, Fremdänderung, Listenwechsel, ungültiger Wert, Entzug, externe Rolle;
  für HTTP zusätzlich 500er, Abbruch vor/nach Ausführung, unlesbare Antwort,
  Zeitüberschreitung, neuer Parameter, neue Serverinstanz. Unten die Dummy-Zugangsdaten.
- **Ansicht**: hell/dunkel/System, Fenstergrößen, Andockbereiche. Das Fenster öffnet
  höchstens mit 1440×900, auf kleineren Bildschirmen passend; der Monitor erhält höchstens
  ein Fünftel der Höhe, damit die generierte Oberfläche Platz hat.

## Vorschläge zum Ausprobieren

1. *Audio → Verstärkung* ändern, **Übernehmen**: „Ausstehend“. *Nächste Aktivierung
   simulieren*: wirksam.
2. Szenario *Schreiben → Unklarer Ausgang*, Wert übernehmen: „Unklar“ bzw. nach
   erneutem Lesen bestätigt.
3. *Server → Verwaltung*: falscher, dann richtiger Dummy-Schlüssel. Danach *Admin-Freigabe
   entziehen* oder im Schlüsselfeld tippen: sofort gesperrt.
4. *Server → Verbindung*: anderen Port testen (ändert nichts), dann *Übernehmen &
   Verbinden* – Fehler bleibt ohne Wirkung.
5. *Zeitlimit* ändern, *Fremdänderung* auslösen, übernehmen: Konflikt.
6. *Neuen Parameter hinzufügen*: erscheint unter *Weitere Parameter*.
7. *Beispiel-Override*: verschobene Serverstandards bleiben gesperrt.
8. *Galerie (generiert) → Widgets*: neue Optionen – Inline-Spinbox, Slider mit Wert links,
   bearbeitbare Beschriftung, Pfadprüfung (Hinweis/Pflicht), lange Mehrfachauswahl mit
   `max_lines`, Schrift optional/Pflicht. *Auswahllisten ändern* lässt die dynamische
   Mehrfachauswahl wachsen.
9. *Client → Rückmeldung → Rückmeldung je Ereignis*: generische Machbarkeitsdemo – die
   Parameter folgen dem gewählten Effekt, die Töne kommen aus einer simulierten
   Ordnerliste. Es wird keine Hardware angesprochen und kein Dateisystem gelesen.

## Soundauswahl ausprobieren

Im Demo-Dialog unter **Client → Audio** steht ein Benachrichtigungston mit manueller
Vorschau. **Galerie (generiert) → Widgets → Sounds** und **Einzelne Widgets** zeigen
manuelle Vorschau, Auto-Play und eine fehlende Datei. Die mitgelieferten
WAV-Dateien sind synthetische, kurze Testtöne.

1. In „Manuelle Vorschau“ die beiden als „Signal“ benannten Dateien auswählen.
   Die Beschriftung unterscheidet den gebündelten Unterordner und die externe Quelle.
   Vorschau per Knopf starten und stoppen. Per Tastatur die Auswahlliste mit den
   Pfeiltasten bedienen und den fokussierten Vorschauknopf mit Leertaste auslösen.
2. „Kein Sound“ auswählen. Die Vorschau stoppt. In der Auto-Play-Zeile startet eine
   neue Benutzerauswahl mit installiertem Audioextra sofort die Vorschau.
3. **Ansicht → Soundkataloge neu einlesen** lädt die Quellen erneut. Die Referenz der
   fehlenden Datei bleibt sichtbar. Ein zusätzlicher Ordner kann vor dem Start über
   `APP_SOUND_PATHS` konfiguriert werden. Relative Ordner beziehen sich im TestLab auf
   den Paketordner `dynamic_settings_widget/testlab`.
4. Über **Ansicht** zwischen hell, dunkel und einer kleinen Fenstergröße wechseln.
   In „Einzelne Widgets“ sperrt „Nur lesen“ die Auswahl und beendet eine laufende Vorschau.
5. In einer Basisinstallation ohne Audioextra bleibt die Auswahl nutzbar. Der
   Vorschauknopf ist deaktiviert und die Zeile nennt die fehlende Qt-Komponente.

## HTTP-Testserver

`python -m dynamic_settings_widget.testlab.http_server --port 8765 [--quiet]`, gleichwertig
`dynamic-settings-testserver` bzw. im Quellstand `start_testserver.bat`.

Nur Standardbibliothek, Bindung ausschließlich an `127.0.0.1` (nicht umstellbar),
Daten nur im Speicher. Anfragen mit fremdem `Host` oder mit `Origin` werden
abgelehnt. Protokolliert werden nur Methode, Pfad und Status. Port 0 wählt einen
freien Port.

| Endpunkt | Zweck |
|---|---|
| `GET /api/v1/ping` | Erreichbarkeit |
| `GET /api/v1/metadata` | Parameterbeschreibung, externe Berechtigungen |
| `GET /api/v1/values` | Werte (Geheimwerte nur als „gesetzt“) |
| `PATCH /api/v1/values` | Änderungen mit `base_revision`, Einzelergebnisse |
| `GET /api/v1/lists/<name>` | Auswahlliste |
| `POST` / `DELETE /api/v1/auth` | Token holen / zurückgeben |
| `POST /api/v1/actions/<name>` | Aktion |
| `GET /api/v1/events?since=n` | Long Poll auf Änderungen |
| `POST /control` | Szenariosteuerung (nur Test) |

Das Protokoll dient ausschließlich dem TestLab und ist kein Vorschlag für produktive
Server. Der Adapter spricht nur mit `localhost`/`127.0.0.1`.

## Beispielprofil Voice STT V2 · Offline

Das Profil bildet die Einstellungen einer konkreten Sprachanwendung als Katalog und Layout
nach und zeigt, wie eine größere Anwendung die Bibliothek nutzen kann. Es ist eine
Vorführung, kein Bestandteil der öffentlichen Programmierschnittstelle.

```powershell
python -m dynamic_settings_widget.testlab --profile voice-v2
```

Im Quellstand ohne aktivierte Umgebung: `.\.venv\Scripts\python.exe -m dynamic_settings_widget.testlab --profile voice-v2`. Das Profil startet ohne HTTP-Testserver. Es ist auch unter **Basis → Voice STT V2 (Offline)** auswählbar. Haupttabs liegen links, Untertabs oben. Unter **Ansicht → Editor-Darstellung** lassen sich A (immer sichtbar), B (inline), C (aufklappbar) und die gewählte Mischdefinition in derselben Ansicht vergleichen.

- **Verbindung** · Serverzeile aufklappen. Für ein simuliertes Problem `fail.local` und `/ws/v2` testen. Die separate Übernahmeschaltfläche bestätigt das Ziel im Arbeitsspeicher.
- **Session** · Wartezeit bearbeiten, den Haken klicken und **Übernehmen**. **Ausstehendes wirksam machen** im Szenariobereich simuliert die nächste Aktivierung. Die Szenarien **Ablehnen** und **Konflikt** erzeugen die entsprechenden Zustände. Zeiteingaben verwenden Sekunden mit bis zu drei Nachkommastellen.
- **Feedback** · Töne aktivieren und übernehmen. Sound-Cues sind direkt auswählbar. Mit dem Audioextra kann die manuelle Vorschau einen gebündelten Testton abspielen.
- **Administration** · Mit `dummy-local` freigeben. Final- und Realtime-Engine filtern jeweils ihre eigenen Modelle. Ein gemeinsames Modell sperrt die separate Realtime-Auswahl. Die Kroko-Aktion wechselt den simulierten Lizenzstatus. **Berechtigungen entziehen** sperrt alle Untertabs.

Katalog und Layout enthalten die Standardwerte der nachgebildeten Anwendung. Im Profil sind Verbindung, Hardware, Aktionen und Verfügbarkeiten simuliert. Einstellungen und Aktionen wirken im Arbeitsspeicher. [Katalog und Layout](KATALOG_LAYOUT.md)


## Beispielprofil Strukturierte Einstellungen

```powershell
python -m dynamic_settings_widget.testlab --profile structured
```

Das Profil lässt sich auch über **Basis → Strukturierte Einstellungen (Offline)**
öffnen. Seine paketierten JSON-Dateien enthalten einen fachlichen Katalog und
ein getrenntes Layout. Ein eigener Speicheradapter stellt alle Daten bereit.

1. Suchpfade umsortieren und doppelte Einträge stehen lassen. Die Stichproben
   und der Zähler zeigen Ganzzahlen über 2⁵³. Am Zähler kann 9223372036854775807
   eingegeben und übernommen werden.
2. In Aliaszuordnungen einen doppelten Schlüssel versuchen. Der Entwurf bleibt
   sichtbar und Übernehmen meldet den Fehler. Nach der Korrektur schreibt
   Übernehmen per SET. Leeren und Nicht setzen erzeugen unterschiedliche Werte.
3. **Aliase auf Gruppenvorgabe zurücksetzen** startet RESET. Die Gruppenvorgabe
   hat eine eigene Herkunft in den Details. Die Statusübersicht zeigt die
   bestätigte Folgeänderung. Mit der externen Rolle **operator** wird UNDO
   bedienbar. Nach Entzug ist es gesperrt. Einzelentfernung ist als unverfügbare
   Fähigkeit sichtbar.
4. Zeitabstände ändern, übernehmen und **Ausstehendes wirksam machen** klicken.
   Angeforderte und wirksame Werte sind vorher getrennt sichtbar. Die Szenarien
   Konflikt und unklarer Ausgang lassen sich über **Schreiben** auslösen.
5. Die vier neuen Einzeldateien im Reiter **Einzelne Widgets** verwenden. Dort
   laufen sie ohne Bridge, Katalog und Adapter.

Die automatische Prüfung läuft offscreen. Sie deckt Funktionsverhalten und
Moduswechsel ab.
