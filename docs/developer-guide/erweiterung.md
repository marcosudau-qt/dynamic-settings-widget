# Erweiterungspunkte

Es gibt fünf Erweiterungspunkte: Adapter, Editoren, Container, Elemente und Aktionen.
Alle werden registriert oder übergeben; es gibt keine dynamischen Importe aus JSON und
keine globalen Singletons.

## Adapter

`SettingsAdapter` ableiten und nur die benötigten Methoden überschreiben. Ein minimaler
Adapter hält Werte im Speicher und meldet sie als `ValueReport`.

```python
from dynamic_settings_widget import (
    ActionResult, AdapterDescription, KeyMeta, SettingsAdapter, ValueReport, WriteResult, WriteStatus,
)


class MeinAdapter(SettingsAdapter):
    def __init__(self) -> None:
        super().__init__("app")
        self._werte = {"overlay.opacity": 0.8}
        self._revision = {"overlay.opacity": 1}

    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            keys={
                "overlay.opacity": KeyMeta(
                    "float", label="Deckkraft", writable=True,
                    constraints={"min": 0.0, "max": 1.0},
                )
            },
            complete=True,
        )

    def read(self, keys):
        return [ValueReport(k, effective=self._werte[k], revision=self._revision[k]) for k in keys]

    def write(self, changes):
        results = []
        for change in changes:
            if change.base_revision not in (None, self._revision[change.key]):
                results.append(WriteResult(change.key, WriteStatus.CONFLICT, "Revision veraltet"))
                continue
            self._werte[change.key] = change.value
            self._revision[change.key] += 1
            results.append(WriteResult(change.key, WriteStatus.APPLIED, "Gespeichert"))
        return results
```

Regeln:

- `KeyMeta.writable` muss ausdrücklich `True` sein; aus der Existenz folgt kein Schreibrecht.
- `write()` prüft Schreibrecht, Grenzen und `base_revision` selbst und beantwortet **jede**
  Änderung aus `changes` einzeln.
- Fehler werden als Ausnahmen gemeldet: `AdapterUnavailable` nur, wenn die Operation sicher
  nicht ausgeführt wurde; `OutcomeUnknown` bei unklarem Ausgang; `PermissionDenied` bei
  verweigerter Berechtigung; sonst `AdapterError`.
- Geheimwerte nie zurückliefern: `SECRET_SET` bzw. `None` melden, Zugangsdaten nur über
  `SecretValue` annehmen.
- `ContextChanged` melden, wenn Server oder Instanz wechseln. Danach dürfen keine
  Meldungen des alten Kontexts folgen.
- `start()`/`close()` laufen im GUI-Thread und dürfen nicht blockieren.

Vollständiges Beispiel: [`examples/eigener_adapter.py`](../../examples/eigener_adapter.py).
Referenz: [Adapter](../reference/adapter.md).

## Editoren, Container und Elemente

Registrieren genügt; der Renderer bleibt unverändert:

```python
from dynamic_settings_widget import default_registry, opt

registry = default_registry()
registry.register_widget("dial", lambda context: DialEditor(), datatypes={"int"}, options={"notches": opt(bool)})
registry.register_container("card", CardContainer, options={})
registry.register_element("chart", ChartElement)
```

### Editor

Zwei Wege führen zum Ziel:

1. **`ValueEditor` ableiten.** `value()` und `_apply_value()` implementieren, bei
   Benutzereingaben `_user_changed()` aufrufen. Optional `_apply_constraints`,
   `_apply_choices`, `_apply_read_only` und `input_error`.
2. **Strukturell erfüllen.** Ein beliebiges `QWidget` mit den Mitgliedern aus dem
   [Editorvertrag](../EDITOR_VERTRAG.md) liefern. Das Framework prüft strukturell, nicht
   per `isinstance`.

In beiden Fällen gilt: `None` und falsche Typen (`ValueError`) behandeln, `value_edited`
nur bei echten Benutzereingaben, `set_value()` ohne `value_edited`, `set_read_only()`
sperrt alle mutierenden Wege. Ein eigener Editor darf `constraints()` und `input_error()`
nicht weglassen.

Für ein autarkes Widget nach dem Muster von `standalone/` schreibt man die Datei
eigenständig und bildet für das Framework eine kleine Unterklasse mit `FrameworkEditor`,
die `Constraints` auf `configure()` abbildet. So bleibt die Datei kopierbar.

### Container

`ContainerWidget` oder `BoxContainer` ableiten. Kinder kommen über `add_child()`,
verschwinden über `remove_child()`. `reveal_child()` macht versteckte Kinder erreichbar
(Register wechseln, aufklappen). Mit `hosts_pages=True` sind `page`-Kinder erlaubt.
Ein Container speichert keine Werte.

### Element und Seite

Ein eigenes Element gibt ein `QWidget` zurück. Wer `ElementWidget` ableitet, erhält
`refresh()` und `apply_access()`; andere Widgets werden bei Sperren deaktiviert. Über
`context.session` stehen Werte, Aktionen und Ereignisse bereit. Eigene Seiten sind
normale Container mit `page`-Kindern; es gibt keine fertige Verlaufs- oder Sonderseite.

### Optionen

`options=None` erlaubt beliebige Optionen. Ein Mapping Name → `OptionSpec` aktiviert die
Prüfung; `opt(str, values=("top", "bottom"))` oder `opt(bool)` sind die Kurzformen. Ein
unbekannter Optionsname oder falscher Typ ist ein Ladefehler, kein stiller Standard.

## Aktionen

Anwendungsaktionen ohne Adapter laufen im GUI-Thread:

```python
from dynamic_settings_widget import ActionResult

session.register_action("open_logs", lambda params: ActionResult(True, "Geöffnet"))
```

Adapteraktionen werden über `ActionRef` an `invoke()` des Adapters gegeben. `params_from`
setzt Parameter aus dem Entwurf des genannten Elements zusammen. Aktionsergebnisse werden
angezeigt und protokolliert; strukturierte `data` gelten als externe Daten und werden
streng redigiert. Eine Aktion darf den gebundenen Wert nicht direkt ändern – dafür ist
`submit_explicit()` bzw. ein Schreibvorgang vorgesehen.

## Was Erweiterungen nicht dürfen

- Werte an der Sitzung vorbei schreiben.
- `ValueState`, `Access` oder `AuthState` direkt verändern.
- Adapter aus dem GUI-Thread blockierend aufrufen.
- Geheimwerte in Labels, Tooltips, Logs oder `data` kopieren.
- Eine zweite Kopie fachlicher Prüfungen im Widget pflegen.
- Sich auf interne Namen aus `ui.row`, `widgets.base` oder `widgets.bridge` als stabile
  API verlassen.
