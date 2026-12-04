# Offene Punkte und nicht zugesagte Verträge

Dieses Kapitel sammelt bewusst offene oder nur teilweise belegte Zusagen. Es ist kein
Mängelbericht im Sinne eines Fehlers, sondern die Grenze zwischen dem, was 2.0.0 zusichert,
und dem, was Adapter, Host oder eine spätere Version festlegen müssen.

## Freigabe und Versionierung

- Lizenz: **MIT** (Entscheidung des Auftraggebers vom 04.12.2026, siehe
  [`LICENSE`](../../LICENSE)). Version **2.0.0** ist der lokal qualifizierte
  Releasekandidat. Eine Veröffentlichung auf PyPI oder GitHub ist noch nicht erfolgt.
- Der öffentliche Importname ist ab 2.0.0 `dynamic_settings_widget`; der
  Distributionsname bleibt `dynamic-settings-widget`. Die Umstellung von 1.2.0
  einschließlich der Auswirkungen auf den VoiceSTT-Client beschreibt
  [`MIGRATION_2.0.md`](../MIGRATION_2.0.md).
- Die Stabilitätsstufen in der [Referenz](index.md#stabilitätsstufen) beschreiben die
  Absicht, nicht eine bereits veröffentlichte Semver-Politik. Bis zur ersten
  Veröffentlichung kann sich die Einordnung einzelner interner Namen ändern.
- Diagnosecodes (`unknown-field`, `override-rejected`, …) sind stabil lesbare
  Kennungen, aber **kein** versionierter Vertrag. Anwendungen sollten auf
  `Severity`/`Diagnostic` reagieren, nicht auf einzelne Codes matchen.

## Adaptervertrag

- `ValueReport.revision` und `sequence` sind optional. Ohne `revision` kann die Sitzung
  keinen Konflikt gegen den Adapter erkennen; ohne `sequence` werden überholende
  Meldungen nur über die Abrufepoche aussortiert. Ein Adapter, der beides nicht liefert,
  bleibt funktionsfähig, büßt aber Genauigkeit ein.
- `AdapterDescription.complete=False` bedeutet „die Liste ist möglicherweise unvollständig“.
  Nicht aufgeführte Schlüssel gelten dann als unbekannt, nicht als nicht vorhanden. Die
  Sitzung kann sie weder als verfügbar noch als endgültig fehlend melden.
- `max_concurrency` begrenzt die gleichzeitigen Aufrufe je Adapter, garantiert aber keine
  Reihenfolge und keine Fairness. Ein dauerhaft blockierender Aufruf belegt einen
  Arbeitsthread; nach `operation_timeout` gilt der Ausgang als unklar, der Thread läuft
  aber weiter.
- `authenticate()` und `revoke()` sind Best-Effort. Eine verspätete Freigabe wird
  zurückgegeben, wenn der Adapter `revoke()` unterstützt; schlägt das fehl, bleibt nur die
  Protokollmeldung. Die Sitzung kann eine externe Berechtigung nicht erzwingen.
- Ein Adapter, der Klartext-Geheimnisse zurückliefert, wird von der Sitzung maskiert. Das
  ist eine Schutzschicht, keine Erlaubnis: Der Vertrag verlangt `SECRET_SET` oder `None`.
- Für `connection` sind genau `address` und `endpoint` vorgesehen. Weitere Felder sind
  kein Vertrag und werden von den eingebauten Editoren nicht dargestellt.

## Sitzung und Zustand

- `submit()` liefert den `SubmissionReport` sofort zurück und schreibt ihn während der
  Übermittlung fort. Wer auf das Endergebnis warten will, verbindet
  `submission_finished` und prüft `finished`. Ein blockierendes Warten im GUI-Thread ist
  kein vorgesehener Gebrauch.
- `PENDING` heißt „vom Adapter angenommen, noch nicht wirksam“. Die Sitzung rät nicht,
  wann die Wirksamkeit eintritt; das muss der Adapter über einen neuen `ValueReport`
  melden. `effective_from` ist ein Hinweis, keine Zusage.
- Bei `UNKNOWN` liest die Sitzung neu. Entspricht der gelesene Wert dem Wunsch, gilt er
  als bestätigt; andernfalls bleibt der Zustand sichtbar unklar. Ein automatisches
  Wiederholen des Schreibvorgangs gibt es bewusst nicht.
- `apply: immediate` entprellt nur (`immediate_delay`) und ersetzt keine fachliche
  Bestätigung. Bei laufender Übermittlung wird der neueste Entwurf vorgemerkt und nur
  gesendet, wenn er noch unverändert ist.
- `Access` ist ein berechneter Schnappschuss. Die Sitzung aktualisiert ihn bei relevanten
  Änderungen und meldet `access_changed`; ein direktes Verändern der zurückgegebenen
  Datenklasse hat keine Wirkung.

## Darstellung und Widgets

- Oberflächentexte sind deutsch. Es gibt keine Übersetzungsschicht und keine
  Sprachumschaltung.
- Die Einzeldateien enthalten bewusst kopierte kleine Hilfsblöcke. Änderungen daran sind
  in allen betroffenen Dateien gleich vorzunehmen; `test_copied_blocks_are_identical`
  meldet Abweichungen. Das ist der Preis für echte Dateiautarkie.
- `HotkeyEditor` prüft nur bekannte Belegungen (andere Einstellungen, `reserved`,
  Adapterliste). Es gibt keine systemweite Registrierung und keine Garantie, dass eine
  Kombination im Betriebssystem frei ist. Die Windows-Taste wird vom System häufig
  abgefangen.
- `pattern` wird als Python-Regularausdruck ausgewertet. Definitionen und
  Adaptermetadaten gelten als vertrauenswürdig; es gibt keinen Schutz vor absichtlich
  langsamen Mustern.
- Ganzzahlen außerhalb ±2⁵³ werden abgelehnt, nicht gerundet. Das gilt auch für Werte,
  die ein Adapter meldet.
- Die Pfadprüfung (`check`) prüft lokale absolute Pfade. Netzlaufwerke werden unter
  Windows am Laufwerkstyp erkannt; unter anderen Systemen gelten eingehängte Netzpfade
  als lokal. Die Prüfung ersetzt keine Rechteprüfung.
- Ein sehr kurzer Geheimwert (1–2 Zeichen) kann nicht sinnvoll in Freitext ersetzt werden.
  Enthält eine Adaptermeldung ihn irgendwo, wird die **ganze** Meldung ausgeblendet.
  Sicherheit geht hier vor Lesbarkeit.
- `ValueEditor` ist eine Hilfe, kein Zwang. Das Framework prüft den Editorvertrag
  strukturell; ein Editor, der nur zufällig gleichnamige Methoden besitzt, kann die
  Prüfung bestehen, ohne die Semantik zu erfüllen. Die Verantwortung bleibt beim
  Erweiterungsautor.

## Dokumentation und Prüfung

- `api_inventory.json` ist generiert. Es darf nicht von Hand gepflegt werden; nach jeder
  Änderung an `src/` oder am Generator mit `--write-inventory` neu erzeugen.
- Der Abdeckungscheck belegt, dass jeder Eintrag, jedes Mitglied und jeder Parameter
  **genannt** ist. Er kann nicht belegen, dass eine Beschreibung fachlich richtig ist.
  Deshalb bleiben Quellenverweise und Tests je Abschnitt erforderlich.
- Der optionale `--runtime-check` importiert das Paket mit PySide6 und vergleicht die
  Exportlisten zur Laufzeit. Er ist im CI-Workflow angebunden und wird zusammen mit der
  statischen Prüfung ausgeführt.
- Die VoiceSTT-/Bridge-Integration ist private historische Referenz und **kein**
  allgemeines API-Versprechen. Die autarken Editoren und die Bridge sind unabhängig von
  ihr; ein Host kann sie ohne diese Integration verwenden.
- Das TestLab (`dynamic_settings_widget.testlab`) ist eine Anwendung zur Erprobung, keine
  Bibliotheks-API. Seine Module werden im Inventar als Anwendung geführt und nicht als
  stabile Schnittstelle zugesagt.
