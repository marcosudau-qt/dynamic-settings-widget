# Zuständigkeiten

Die wichtigste Regel des Pakets: **Fachliche Wahrheit entsteht nicht im Widget.** Wer eine
Erweiterung schreibt, muss wissen, welche Schicht welche Entscheidung trifft. Die folgende
Tabelle ist verbindlich; sie erklärt auch, warum manche Prüfung scheinbar doppelt
existiert.

| Entscheidung | Zuständig | Nicht zuständig |
|---|---|---|
| Welche Elemente und Bindungen es gibt | Definition (Parser, Overrides, Katalog/Layout) | Sitzung, Adapter, Widget |
| Ob ein Name/Option/Typ gültig ist | `TypeRegistry` und Parser | Widget |
| Welcher Wert wirksam ist | Adapter (`ValueReport.effective`) | Sitzung, Widget |
| Welcher Wert angezeigt wird | Sitzung (`ValueState.display`) | Adapter, Widget |
| Ob ein Entwurf gültig ist | Sitzung (`validate`, Grenzen, Hotkeys) | Widget (nurSyntax) |
| Ob geschrieben werden darf | Adapter (Schreibrecht, Berechtigung) **und** Sitzung (Access) | Widget |
| Ob ein Element sichtbar/aktiv ist | Sitzung (`Access`, Bedingungen, Guards) | Widget |
| Ob ein Schreibvorgang erfolgreich war | Adapter (`WriteResult`) | Sitzung, Widget |
| Wie ein Wert dargestellt wird | Widget/Editor | Sitzung |
| Wie ein Fehler aussieht | Sitzung liefert Text, Widget zeigt ihn | Adapter (liefert nur Text) |
| Was ein Geheimwert ist | Sitzung/Redactor, Adapter meldet `SECRET_SET` | Widget (zeigt nur Marken) |

## Definition

Die Definition ist die einzige Quelle für Struktur, IDs, Pfade, Bindung, Datentyp,
Grenzen, Bedingungen und Darstellungsvorgaben. Sie wird beim Laden vollständig geprüft.
Ein Override darf keine Identität, Bindung, Berechtigung oder Auffanggruppe neu erfinden.
Die Definition kennt keine aktuellen Werte; `default` ist ein Standard, kein Ist-Wert.

## Sitzung

Die Sitzung ist die einzige Instanz, die Entwürfe, Übermittlungen, Zustände,
Berechtigungen und Access berechnet. Sie:

- prüft Entwürfe gegen die wirksamen Grenzen und Hotkey-Konflikte,
- entscheidet, ob ein Element bedienbar ist (Sichtbarkeit, Sperren, Adaptermeldungen),
- ruft Adapter in Hintergrundthreads auf und ordnet Antworten über Token, Epoche und
  Generation zu,
- redigiert alle Texte und Daten, bevor sie das Paket verlassen,
- meldet Änderungen über Signale.

Die Sitzung ersetzt **keine** Adapterprüfung. Sie kann nicht wissen, ob ein interner
Zustand des Dienstes einen Wert ablehnt.

## Adapter

Der Adapter ist die fachliche Grenze zum Dienst, zur Datei oder zum Gerät. Er:

- beschreibt, welche Parameter existieren und ob sie schreibbar sind,
- prüft Schreibrecht, Berechtigung, Grenzen und Revision **selbst**,
- beantwortet jede Änderung einzeln,
- meldet Geheimwerte nur als `SECRET_SET` oder `None`,
- meldet Kontextwechsel, Status und Metadatenänderungen.

Ein Adapter darf blockieren; er darf aber nicht davon ausgehen, dass die UI auf ihn
wartet. Er darf auch nicht davon ausgehen, dass die Sitzung seine Grenzen noch einmal
prüft – sie schneidet sie nur.

## Ansicht und Widgets

Die Ansicht entscheidet über Layout und Lebenszyklus der Widgets, nicht über Werte. Ein
Editor:

- liest und setzt einen typisierten Wert,
- meldet Benutzeränderungen über `value_edited`,
- meldet rein syntaktische Eingabeprobleme über `input_error`,
- respektiert `set_read_only` und `set_constraints`,
- kennt weder Adapter noch Sitzung.

Ein Container fügt Kinder nur dar; er speichert keine Werte. Ein eigenes Element darf
`context.session` lesen, muss aber alle Änderungen über die Sitzung anstoßen.

## Anwendung

Die Anwendung (Host) entscheidet über Fenster, Theme, Lebenszyklus der Sitzung und
Anwendungsaktionen. Sie registriert Anwendungsaktionen über
`SettingsSession.register_action()`; diese laufen im GUI-Thread. Sie darf die Sitzung
nicht aus einem Fremdthread bedienen und keine internen Zustände direkt verändern.

## Typische Fehlannahmen

- „Das Widget verhindert ungültige Werte.“ Nein: Es verhindert nur offensichtliche
  Syntaxfehler. Grenzen und Berechtigungen prüfen Sitzung und Adapter.
- „Die Sitzung kennt den wirksamen Wert.“ Nein: Sie kennt den zuletzt gemeldeten Stand.
  Wirksamkeit ist eine Aussage des Adapters.
- „Ein `APPLIED` bedeutet, dass der Wert sofort gilt.“ Nein: `PENDING` und
  `effective_from` sind eigene Zustände; `APPLIED` ist die Bestätigung des Schreibvorgangs.
- „Ein gesperrtes Widget schützt die Daten.“ Nein: Der Adapter muss Schreibrechte selbst
  prüfen; die UI-Sperre ist Komfort.
