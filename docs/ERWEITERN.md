# Eigene Adapter und eigene Typen

## Adapter

`SettingsAdapter` ableiten und nur Benötigtes überschreiben. Die Sitzung ruft alle
Operationen in Hintergrundthreads auf (höchstens `max_concurrency` gleichzeitig);
sie dürfen blockieren oder ein `concurrent.futures.Future` liefern. Vollständiges
Beispiel: [eigener_adapter.py](../examples/eigener_adapter.py). Weitere Vorlagen:
`MemoryAdapter` und [http_adapter.py](../src/dynamic_settings_widget/testlab/http_adapter.py).

| Methode | Aufgabe |
|---|---|
| `describe()` | `AdapterDescription(keys, permissions, complete)` mit `KeyMeta` je Parameter |
| `read(keys)` | Liste von `ValueReport` |
| `write(changes)` | je `WriteRequest` genau ein `WriteResult` |
| `choices(name)` | Auswahlliste (`Option`) |
| `invoke(action, params)` | `ActionResult(ok, message, data)` |
| `authenticate(scope, credentials)` | `AuthResult(granted, message)`; Werte sind `SecretValue` → `.reveal()` |
| `revoke(scope)` | Freigabe zurückgeben |
| `start()` / `close()` | Lebenszyklus im GUI-Thread, nicht blockierend |
| `emit(event)` | Meldung aus jedem Thread |

### Regeln

1. **Schreibrechte selbst prüfen.** UI-Sperren sind Komfort, keine Sicherheitsgrenze.
2. `KeyMeta.writable` muss ausdrücklich `True` sein.
3. `WriteStatus`: `APPLIED`, `PENDING` (angenommen, noch nicht wirksam), `REJECTED`,
   `DENIED` (keine Berechtigung – die Sitzung sperrt den Bereich), `CONFLICT`,
   `FAILED` (sicher nicht ausgeführt), `UNKNOWN`.
4. Fehler werden als Ausnahmen gemeldet: `AdapterUnavailable` nur, wenn die
   Operation **sicher nicht** ausgeführt wurde, sonst `OutcomeUnknown`. Nach einem
   unklaren Ausgang liest die Sitzung den tatsächlichen Stand.
5. `ValueReport.revision` zählt angenommene Schreibvorgänge (Konflikterkennung über
   `WriteRequest.base_revision`), `sequence` jede Zustandsänderung (Reihenfolge
   überholender Meldungen). Beide sind optional; das Wirksamwerden ändert die
   Revision nicht.
6. Geheimwerte nie zurückliefern, sondern `SECRET_SET` bzw. `None` melden.
   Liefert ein Adapter dennoch Klartext, maskiert ihn die Sitzung. Zugangsdaten auch nie
   in Meldungstexte (Fehler, Auth-, Status-, Aktionsantworten) schreiben: Lange Werte
   ersetzt die Sitzung durch `•••`; enthält ein Text einen bekannten Geheimwert mit nur
   1–2 Zeichen, ersetzt sie die **ganze** Meldung durch einen generischen Text.
   Strukturierte Fehlercodes statt freier Texte sind vorzuziehen.
   Bei einem Lese-, Schreib- oder Werteereignis-Batch registriert die Sitzung
   zuerst alle neu gelieferten Geheimwerte aus Reports. Das umfasst unzulässige
   Geheimstandards, die vor der Zustandsübernahme verworfen werden. Anschließend
   bereinigt sie die Meldungen des Batches.
7. Wechselt Server oder Instanz, `ContextChanged` melden: Freigaben verfallen, Werte
   werden neu geladen, Entwürfe bleiben als „zu prüfen“ erhalten. Danach dürfen keine
   Meldungen des alten Kontexts mehr folgen.
8. Ein Parameter ohne gemeldeten Wert gilt als „wird geladen“ und ist nicht
   bearbeitbar; reine Schreibparameter melden `effective=None`.

Meldungen: `ValuesChanged`, `ChoicesChanged`, `PermissionChanged`,
`StatusChanged`, `ContextChanged`, `MetadataChanged`.

Anwendungsaktionen ohne Adapter (z. B. Fenster öffnen) laufen im GUI-Thread:

```python
session.register_action("open_logs", lambda params: ActionResult(True, "Geöffnet"))
```

## Eigene Widgets, Container, Elemente und Seiten

Registrieren genügt; der Renderer bleibt unverändert. JSON verweist nur auf
registrierte Namen – es gibt keine dynamischen Importe. Beispiele:
[eigener_typ.py](../examples/eigener_typ.py) und
[extensions.py](../src/dynamic_settings_widget/testlab/extensions.py).

```python
registry = default_registry()
registry.register_widget("dial", lambda c: DialEditor(), datatypes={"int"}, options={"notches": opt(bool)})
registry.register_container("card", CardContainer, options={})
registry.register_element("chart", ChartElement)
```

**Widget:** Zwei Wege führen zum Ziel.

- `ValueEditor` ableiten (Framework-Basisklasse), `value()` und `_apply_value()`
  implementieren, bei Benutzereingaben `_user_changed()` aufrufen; optional
  `_apply_constraints`, `_apply_choices`, `_apply_read_only`, `input_error`.
- Oder ein autarkes Widget nach dem Muster der Dateien in
  [`standalone/`](../src/dynamic_settings_widget/standalone) schreiben (eigene Wertbasis,
  `configure()`) und für das Framework eine kleine Unterklasse mit
  `FrameworkEditor` bilden, die `Constraints` auf `configure()` abbildet – so wie
  [`widgets/bridge.py`](../src/dynamic_settings_widget/widgets/bridge.py). Siehe
  [EINZELWIDGETS.md](EINZELWIDGETS.md).

In beiden Fällen gilt der Editor-Vertrag (`value_changed`, `value_edited`,
`input_error_changed`, `set_constraints`, `set_choices`, `set_read_only`, `commit`):
`None` und falsche Typen (`ValueError`) müssen behandelt werden, `value_edited` nur bei
echten Benutzereingaben. Das Framework prüft den Vertrag strukturell, nicht über
`isinstance`.

**Container:** `BoxContainer` (oder `ContainerWidget`) ableiten; Kinder kommen über
`add_child()`. `reveal_child()` macht versteckte Kinder erreichbar. Mit
`hosts_pages=True` sind `page`-Kinder erlaubt.

**Element/Seite:** beliebiges `QWidget` zurückgeben. Wer `ElementWidget` ableitet,
erhält `refresh()` und `apply_access()`; andere Widgets werden bei Sperren
deaktiviert. Über `context.session` stehen Werte, Aktionen und Ereignisse bereit.

`options=None` erlaubt beliebige Optionen, ein Verzeichnis aktiviert die Prüfung.

Eigene Editoren können den [Editorvertrag 1.0](EDITOR_VERTRAG.md) mit `ValueEditor` oder strukturell als unabhängiges `QWidget` erfüllen. Beide Varianten verwenden alle drei Darstellungsmodi.
