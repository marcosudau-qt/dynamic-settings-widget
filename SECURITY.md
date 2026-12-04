# Sicherheitsrichtlinie

## Unterstützte Versionen

Bisher gibt es keine öffentliche Veröffentlichung. Sicherheitskorrekturen werden
für die jeweils neueste veröffentlichte Version bereitgestellt; diese Tabelle wird
mit der ersten Veröffentlichung ergänzt.

| Version | Unterstützt |
|---|---|
| noch keine öffentliche Version | – |

## Schwachstellen melden

Bitte Sicherheitslücken **nicht** in öffentlichen Issues, Diskussionen oder Pull
Requests beschreiben.

Ein vertraulicher Meldeweg wird vor der ersten öffentlichen Veröffentlichung
festgelegt und hier eingetragen. Bis dahin bitte zunächst ohne technische Details
um einen vertraulichen Kontakt bitten.

Hilfreich für eine Meldung sind:

- betroffene Version und Python-/PySide6-Version,
- betroffene Komponente (z. B. Definitionslader, Override, Sitzung, TestLab),
- minimale Schritte oder Definitionsdatei zur Reproduktion,
- erwartetes und beobachtetes Verhalten.

## Sicherheitsrelevante Eigenschaften und Grenzen

- **Definitionen und Overrides sind Konfiguration, kein Code.** Der Lader
  validiert JSON-Definitionen und die per `DYNAMIC_SETTINGS_OVERRIDE` angegebene
  Override-Datei; er führt keinen Code aus ihnen aus. Wer diese Dateien oder die
  Umgebungsvariable kontrollieren kann, bestimmt aber die angezeigte Oberfläche.
  Hostanwendungen sollten sie nur aus vertrauenswürdigen Orten laden.
- **Geheimwerte** (Datentyp `secret`) werden in Berichten und Protokollen der
  Bibliothek geschwärzt. Speicherung und Übertragung der Werte verantwortet der
  Adapter der Hostanwendung.
- **Berechtigungen** in Definitionen (z. B. `protected_group`) steuern die
  Bedienbarkeit der Oberfläche. Die eigentliche Autorisierung muss der Adapter
  bzw. das Backend der Hostanwendung durchsetzen.
- **TestLab und HTTP-Testserver** sind Demonstrations- und Testwerkzeuge, nicht für
  den Produktivbetrieb bestimmt. Der Testserver bindet ausschließlich an
  `127.0.0.1`, weist fremde `Host`- bzw. gesetzte `Origin`-Header ab und arbeitet
  mit Dummy-Zugangsdaten im Arbeitsspeicher. Der Test-Adapter verbindet sich nur
  mit `localhost` bzw. `127.0.0.1`.
