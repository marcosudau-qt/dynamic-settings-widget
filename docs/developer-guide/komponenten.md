# Komponenten

Das Paket ist in fünf Schichten geteilt. Jede Schicht hat eine klare Aufgabe und darf nur
in eine Richtung abhängig sein; die Kernschichten kennen kein Qt. Die folgende Übersicht
nennt die öffentlichen Einstiegspunkte und die interne Umsetzung.

| Schicht | Paket | Aufgabe | Qt |
|---|---|---|---|
| Formate | `core.parser`, `core.overrides`, `core.catalog`, `core.loader` | JSON lesen, prüfen, Overrides anwenden, Baum bauen | nein |
| Modell | `core.model`, `core.datatypes`, `core.conditions`, `core.presentation`, `core.state`, `core.registry`, `core.common`, `core.diagnostics` | Elemente, Typen, Grenzen, Bedingungen, Zustände, Register, Geheimwerte | nein |
| Sitzung | `session`, `adapters` | Werte und Entwürfe, Schreiben, Rechte, Aktionen, Adapteraufrufe | `QObject`/Signale |
| Oberfläche | `ui` | Baum rendern, Zeilen, Container, Dialog | ja |
| Widgets | `widgets`, `standalone` | Editoren und Einzelkomponenten | ja |

## Formate und Modell

`load_definitions()` liest eine Basis und wendet Overrides an. Der Parser erzeugt einen
`SettingsTree` mit indizierten Elementen (`by_id`, `by_path`, `by_binding`). Jedes Element
kennt seinen Pfad, seine Familie und seine Bindungen. `load_catalog_layout()` setzt
Katalog und Layout vor demselben Parser zusammen.

`TypeRegistry` ist der einzige Ort, an dem Elementtypen und Editoren registriert sind. Der
Parser akzeptiert nur registrierte Namen; es gibt keine dynamischen Importe aus JSON.
`default_registry()` liefert die eingebauten Typen samt Qt-Bauvorschriften. Ein leeres
Register ist möglich und wird für reine Formatprüfungen genutzt.

`core.common` enthält die Marken `UNSET` und `SECRET_SET`, die Geheimwertkapsel
`SecretValue` und den `Redactor`. Diese Typen sind bewusst klein und Qt-frei, damit
Sitzung, Adapter und Tests dieselbe Semantik teilen.

## Sitzung

`SettingsSession` ist ein `QObject`, lebt im GUI-Thread und hält:

- je Bindung einen `ValueState` (Entwurf, Übermittlung, wirksam, Revision, Sequenz),
- je `ScopeRef` einen `AuthState`,
- je Adapter einen `AdapterRunner` mit begrenzter Nebenläufigkeit,
- die aktuelle `Access`-Berechnung, Diagnosen und das Ereignisprotokoll.

Die Sitzung ruft Adapter nur über ihre Runner auf. Ergebnisse und Adaptermeldungen werden
über Qt-Signale in den GUI-Thread zurückgeholt (`QueuedConnection`). Damit gibt es genau
einen Mutationspfad für UI-nahe Zustände.

## Adapter

`SettingsAdapter` ist die Schnittstelle zur Außenwelt. Sie beschreibt Parameter
(`describe`), liest (`read`), schreibt (`write`), liefert Auswahllisten (`choices`), führt
Aktionen aus (`invoke`) und verwaltet Berechtigungen (`authenticate`, `revoke`). Alle
Operationen außer `start`/`close` laufen in Hintergrundthreads und dürfen blockieren.
`MemoryAdapter` ist die Referenzimplementierung und prüft Schreibrecht, Grenzen und
Revision selbst.

## Oberfläche

`SettingsView` baut den Baum über das Register. Für jedes Element entsteht ein Widget:
`SettingRow` für Werte, `ActionElement` für Aktionen, `InfoElement` für Informationen,
Container für Strukturen. Die Ansicht verbindet Sitzungssignale mit den Widgets und
berechnet die Darstellung (`Presentation`). `SettingsPanel` ergänzt Suche,
Diagnosehinweis und Übernahmeleiste; `SettingsDialog` rahmt das Panel.

Die Ansicht kennt keine konkreten Elementtypen. Ein eigener Container oder ein eigenes
Element wird allein durch Registrierung sichtbar.

## Widgets

`standalone/` enthält 22 autarke Dateien. Jede Datei ist vollständig und importiert keine
andere Projektdatei. `widgets/bridge.py` verbindet sie mit dem Framework: Es übersetzt
`Constraints` in `configure()`-Aufrufe, reicht `Option`-Objekte weiter und bildet
`SECRET_SET`/`SecretValue` auf das Passwortfeld ab. `widgets/base.py` stellt `ValueEditor`
als optionale Basis bereit; `widgets/theme.py` liefert Farben für Renderer-Teile.

## TestLab

`dynamic_settings_widget.testlab` ist eine Anwendung, kein Bibliotheksmodul. Sie nutzt die
öffentliche API, um Definitionen, Zustände und Editoren interaktiv zu zeigen. Sie wird
deshalb im Inventar als Anwendung geführt und ist nicht von der Stabilitätszusage erfasst.
Einzelheiten: [TestLab-Abgrenzung](testlab.md).
