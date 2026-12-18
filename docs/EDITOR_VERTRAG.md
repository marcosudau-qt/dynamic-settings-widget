# Öffentlicher Editorvertrag 1.0

Gültig ab Dynamic Settings Widget 1.2.0. Version 2.1.0 ergänzt Editoren unter demselben Vertrag. **MUST**, **SHOULD** und **MAY** bezeichnen verbindliche Anforderungen, Empfehlungen und optionale Fähigkeiten. Inkompatible Änderungen erfordern eine neue Hauptversion des Vertrags. `register_widget(name, factory, datatypes=…, options=…)` bleibt der Einstieg. Die Factory erhält einen `BuildContext` und MUST eine neue `QWidget`-Instanz mit dem folgenden Vertrag liefern. `ValueEditor` ist eine optionale Implementierungshilfe. JSON referenziert registrierte Namen.

| Schnittstelle | Verbindliche Semantik |
| --- | --- |
| `value()` | MUST den nativen typisierten Wert ohne Seiteneffekt liefern. Veränderliche Werte MUST defensiv kopiert werden. |
| `set_value(value)` | MUST programmatisch setzen. Typfehler werden als `ValueError` oder `TypeError` gemeldet. Bereits vorhandene Werte außerhalb der Grenzen bleiben unverändert erhalten. Die Methode emittiert kein `value_edited`. |
| `value_changed = Signal(object)` | MUST eine tatsächliche Wertänderung melden, auch bei programmatischem Setzen. |
| `value_edited = Signal(object)` | MUST ausschließlich eine logische Benutzeränderung melden, höchstens einmal pro Änderung. |
| `set_constraints(Constraints)`, `constraints()` | MUST Grenzen übernehmen und abfragen können. Grenzänderungen veranlassen keine Wertkorrektur. |
| `set_choices(Iterable[Option])` | MUST dynamische Optionen übernehmen, soweit der Editor Auswahl unterstützt. Unbekannte oder nicht verfügbare bestehende Werte bleiben erkennbar. Ein Freitexteditor MAY die Optionen ignorieren. |
| `set_read_only(bool)`, `is_read_only()` | MUST alle mutierenden UI-Wege sperren, einschließlich Tastatur, Maus, Sammelaktionen und offener Dialoge. Programmatisches Setzen bleibt möglich. Der Adapter entscheidet weiterhin über Schreibzugriff. |
| `input_error() -> str`, `input_error_changed = Signal(str)` | MUST syntaktische oder darstellungsbezogene Eingabeprobleme melden. Die leere Zeichenkette bezeichnet eine darstellbare Eingabe. Fachliche Grenzen, Berechtigungen und Konflikte werden von Session und Adapter geprüft. |
| `commit()` | MUST die Eingabe synchron, lokal, nicht blockierend und idempotent fertigstellen. Eine dabei erstmals abgeschlossene Benutzeränderung MAY `value_edited` emittieren. Unvollständige Eingabe bleibt korrigierbar. Submit und Persistenz gehören zur Session beziehungsweise zum Adapter. |

## Werte, Lebenszyklus und Modi

- `None` bezeichnet einen typisierten, nicht gesetzten Wert. `UNSET` ist der unbekannte Wert der Session. Die Zeile zeigt dafür einen Platzhalter und übergibt gewöhnlichen Editoren einen leeren Zustand. `SECRET_SET` kennzeichnet einen gespeicherten Geheimwert. Neue Geheimwerte werden in der Session als `SecretValue` gehalten. Vertrauliche Werte MUST in Platzhaltern, Status, Tooltips, Details, Diagnosen und Protokollen maskiert sein.
- Dieselbe Instanz bleibt beim Wechsel zwischen `always_visible`, `inline` und `expandable` bestehen. Editor und Kinder MUST mit Elternwechsel, `setEnabled()`, Ausblenden, erneuter Anzeige und Qt-Dispose umgehen können. Sie SHOULD einen Fokusproxy oder eine sinnvolle Tab-Reihenfolge sowie native Größenhinweise für schmale und breite Zeilen bieten.
- Programmatisches Setzen, Constraints, Auswahlaktualisierung und reine Darstellungswechsel MUST ohne Benutzeränderung, Vorschau, Aktionsaufruf oder Backend-Write auskommen. Temporäre Aktivitäten SHOULD beim Ausblenden enden. Offene Dialoge, Aufnahmen, Tonvorschau und asynchrone Ergebnisse MUST bei Zugriffsverlust oder Dispose beendet oder als veraltet ignoriert werden. Ein parameterloses `cancel_activity()` MAY der Zeile dafür einen synchronen, idempotenten Abbruch anbieten. Dabei bleibt der Wert erhalten.
- Werte, Revisionen, Entwürfe und Übermittlungsstatus gehören der `SettingsSession`. Der Editor MUST von Dialogklasse, Host und Adapter unabhängig sein. Aktionssignale und lokale Rückmeldungen wie beim Verbindungstest oder der Soundvorschau sind optionale Spezialfähigkeiten.

## Registrierung und Bridge

```python
from dynamic_settings_widget import default_registry
from eigener_typ import register_editors

registry = default_registry()
register_editors(registry)
```

[eigener_typ.py](../examples/eigener_typ.py) registriert einen Drehregler auf Basis von `ValueEditor` und einen unabhängigen `QLineEdit`-Editor. Die Tests führen beide in allen drei Modi aus. Eine fehlerhafte Factory meldet den registrierten Typ, die Element-ID und fehlende Vertragsmitglieder.

Die [Bridge](../src/dynamic_settings_widget/widgets/bridge.py) übersetzt `Constraints` in die `configure()`-Parameter der Einzelwidgets und reicht `Option`-Objekte an auswählende Widgets weiter. Beim Passwortfeld übersetzt sie die Geheimwertmarken. Die 26 [autarken Komponenten](EINZELWIDGETS.md) bleiben separat kopierbare Einzeldateien mit Standardbibliothek und PySide6. QtMultimedia ist für die Soundvorschau optional.

Die zusätzlichen Text- und Tabelleneditoren schließen Eingaben beim Fokuswechsel,
mit Eingabe oder mit `commit()` ab. Ein ungültiger Entwurf bleibt im Editor und
meldet einen Eingabefehler. Die zuletzt gültige typisierte Eingabe bleibt über
`value()` abrufbar. Die Session blockiert eine Übernahme bei unfertigen,
ungültigen Eingaben. Optional signalisieren `has_uncommitted_input()` und
`input_pending_changed(bool)` einen noch offenen Abschluss. `set_unknown()` und
`is_unknown()` erlauben den neuen Editoren eine eigene Darstellung für `UNSET`.
Sie empfangen `None` weiterhin über `set_value(None)`.

Ein **Editor** repräsentiert einen typisierten, gebundenen Wert. Eine **Action** löst einen registrierten Vorgang bewusst aus. Ein **Custom-Element** kann eigene Inhalte wie eine Pegelanzeige oder Seite rendern. Es erhält seinen eigenen Builder und implementiert bei Bedarf die entsprechende Access-Behandlung.
