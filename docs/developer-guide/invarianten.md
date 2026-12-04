# Invarianten

Diese Regeln gelten unabhängig von der konkreten Definition oder Erweiterung. Wer eine
davon verletzt, erzeugt keinen „Sonderfall“, sondern einen Fehler, der sich an anderer
Stelle zeigt. Die Liste ist bewusst knapp und prüfbar.

## Struktur

1. **IDs sind eindeutig und stabil.** Eine `id` existiert genau einmal im Dokument; sie
   ändert sich nicht, wenn ein Element verschoben oder umbenannt wird. Der Pfad wird aus
   `name` abgeleitet und ist keine Identität.
2. **Bindungen sind eindeutig.** Zwei Elemente dürfen nicht dieselbe `(adapter, key)`-
   Bindung mit unterschiedlichem Datentyp oder unterschiedlichen Grenzen beanspruchen.
   Katalog und Layout werden vor dem Bau geprüft.
3. **Bedingungen verweisen nur auf vorhandene IDs.** Eine Bedingung auf ein fehlendes
   Element ist ein Ladefehler, kein stilles `False`.
4. **Overrides sind atomar.** Entweder alle Operationen werden angewendet oder keine. Ein
   ungültiger Override lässt die Basis unverändert und wird diagnostiziert.
5. **Sperren werden vereinigt, nie ersetzt.** `Guard`-Einträge addieren sich entlang des
   Baums. Ein Override kann eine Sperre ergänzen, aber nicht aufheben.

## Werte

6. **`UNSET`, `None` und `SECRET_SET` sind drei verschiedene Dinge.** `UNSET` = nicht
   bekannt, `None` = typisiert nicht gesetzt (nur bei `optional`), `SECRET_SET` = beim
   Adapter hinterlegt, Inhalt unbekannt. Niemals durcheinander ersetzen.
7. **Der angezeigte Wert ist eine Ableitung.** `display` = Entwurf → Übermittlung →
   `baseline`; `baseline` = bestätigter Wunsch, sonst wirksamer Wert. Kein Widget hält
   einen zweiten autoritativen Wert.
8. **Geheimwerte verlassen die Sitzung nie im Klartext.** Anzeige, Tooltip, Details,
   Diagnose, Protokoll und Aktionsdaten sind redigiert. `SecretValue.reveal()` ist der
   einzige bewusste Zugriff.
9. **Grenzen werden geschnitten, nicht ersetzt.** Es gilt die strengere Kombination aus
   Definition, Adaptermetadaten und Auswahlliste. Ein Widerspruch macht das Element
   schreibgeschützt und erzeugt eine Diagnose.

## Schreiben

10. **Es gibt genau einen Schreibpfad.** `SettingsSession` sammelt Entwürfe und ruft
    `SettingsAdapter.write()` auf. Ein Widget, Container oder Element darf niemals selbst
    schreiben.
11. **Jede Änderung wird einzeln beantwortet.** `write()` liefert je `WriteRequest` ein
    `WriteResult`. Ein fehlendes Ergebnis bedeutet `UNKNOWN`, nicht Erfolg.
12. **`DENIED` entzieht die Freigabe.** Eine verweigerte Berechtigung bleibt nicht als
    „vielleicht“ stehen; die Sitzung sperrt den Bereich und verlangt eine erneute Prüfung.
13. **`UNKNOWN` wird nachgelesen, nicht wiederholt.** Ein unklarer Ausgang wird durch
    einen neuen `read()` geklärt. Ein automatisches erneutes Schreiben gibt es nicht.
14. **`PENDING` ist nicht `APPLIED`.** Angenommen heißt noch nicht wirksam. Die
    Wirksamkeit kommt ausschließlich aus einer neuen Adaptermeldung.

## Bedienbarkeit

15. **`Access.editable` ist die Summe aller Gründe.** Sichtbarkeit, Aktivierung,
    Schreibschutz und Sperren werden vereinigt; ein einzelnes `False` genügt. Die
    Begründungen bleiben lesbar.
16. **Der Adapter entscheidet über Schreibrecht.** `KeyMeta.writable` und
    `permission` sind maßgeblich. Eine UI-Sperre ist Komfort, keine Sicherheitsgrenze.
17. **Berechtigungen sind generationsgebunden.** Antworten älterer Generationen werden
    verworfen; eine dabei erteilte Freigabe wird zurückgegeben. Bloße Meldungen erteilen
    nur extern verwaltete Berechtigungen.

## Threads und Qt

18. **Die Sitzung lebt im GUI-Thread.** Öffentliche Methoden und Signale werden dort
    benutzt. Adapteroperationen laufen in den Runnern der Sitzung.
19. **Qt-Signale sind der einzige Rückweg.** Ergebnisse und Adaptermeldungen werden über
    `QueuedConnection` zugestellt; kein Hintergrundthread berührt Widgets.
20. **`start()`/`close()` blockieren nicht.** Ein Adapter, der das nicht einhält, blockiert
    den GUI-Thread; das Paket kann das nicht verhindern.
21. **Späte Antworten ändern nichts.** Token, Epoche, Revision und Sequenz schützen vor
    veralteten Ergebnissen. Ein verspätetes Ergebnis wird protokolliert und verworfen.

## Einzelwidgets

22. **Eine Einzeldatei bleibt eigenständig.** Sie importiert keine andere Projektdatei und
    benötigt nur Standardbibliothek und PySide6 (QtMultimedia optional für Vorschau).
23. **Der Framework-Wrapper ist dünn.** `widgets/` übersetzt Typen, implementiert aber
    keine zweite Fachlogik. Eine Änderung am Verhalten gehört in die Einzeldatei.
24. **Kopierte Hilfsblöcke bleiben identisch.** Der Test `test_copied_blocks_are_identical`
    erzwingt die Gleichheit; eine Änderung wird in allen betroffenen Dateien zugleich
    vorgenommen.

## Dokumentation

25. **Das Inventar ist generiert.** `api_inventory.json` wird aus dem AST erzeugt und nie
    von Hand bearbeitet. Nach Quelländerungen: `--write-inventory`, dann prüfen.
26. **Jede Referenzaussage hat eine Quelle.** Abschnitte nennen Datei und Tests. Wo ein
    Vertrag nicht belegt ist, steht das in [Offene Punkte](../reference/offene-punkte.md)
    und wird nicht als Zusage formuliert.
