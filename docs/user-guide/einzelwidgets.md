# Einzelne Widgets

Alle Editoren und Hilfswidgets lassen sich auch ohne Definition, Sitzung oder Adapter
verwenden – auf zwei Wegen:

| Weg | Import | Voraussetzung |
|---|---|---|
| mit installiertem Paket | `from dynamic_settings_widget.widgets import SliderSpinBox` | Installation dieses Pakets; zusätzlich `set_constraints(Constraints(...))` |
| als kopierte Einzeldatei | `from slider_spin_box import SliderSpinBox` | nur Python ≥ 3.11 und PySide6 (`PySide6-Essentials` genügt) |

![Einzelne Widgets: Slider mit Werteingabe, Schalter, Tastenkombination, Serververbindung und Soundauswahl](../assets/user-guide/einzelne_widgets.png)

## Ohne Paketinstallation

Jedes Widget ist eine vollständige Datei in `src/dynamic_settings_widget/standalone/`. Sie
importiert keine andere Projektdatei.

1. Datei kopieren, z. B. `slider_spin_box.py` → `mein_projekt/ui/slider_spin_box.py`.
2. Sicherstellen, dass PySide6 installiert ist.
3. Importieren: `from ui.slider_spin_box import SliderSpinBox`.

```python
from PySide6.QtWidgets import QApplication
from slider_spin_box import SliderSpinBox   # nur diese eine Datei kopiert

app = QApplication([])
gain = SliderSpinBox()
gain.configure(minimum=-20, maximum=20, step=0.5, precision=1, unit="dB")
gain.set_value(1.5)
gain.value_edited.connect(print)            # nur Benutzereingaben
gain.show()
app.exec()
```

Jede Datei hat eine kleine Demo: `python slider_spin_box.py`.

Das Beispiel [`examples/einzelwidget_ohne_paket.py`](../../examples/einzelwidget_ohne_paket.py)
lädt mehrere Einzeldateien aus einem Ordner und verweigert dabei jeden Import von
`dynamic_settings_widget` – ein Nachweis, dass die Dateien wirklich eigenständig sind:

```powershell
python examples/einzelwidget_ohne_paket.py C:\pfad\zu\kopierten\dateien
```

## Mit installiertem Paket

Unter `dynamic_settings_widget.widgets` stehen dieselben Klassen zur Verfügung, ergänzt um die
Framework-Typen (`Constraints`, `Option`, `SECRET_SET`). Beispiel:
[`examples/einzelne_widgets.py`](../../examples/einzelne_widgets.py).

## Gemeinsame Bedienung

- `value()` / `set_value(v)` – Wert lesen und setzen; `None` bedeutet „nicht gesetzt“.
  Ein falscher Typ löst `ValueError` aus.
- `value_changed` – jede Änderung, auch programmatisch; `value_edited` – nur
  Benutzereingaben.
- `configure(...)` – Optionen wie `minimum`, `unit`, `placeholder`.
- `set_read_only(True)` – schreibgeschützte Darstellung.

Eine Eingabe im Widget ist keine Speicherung: Was mit `value_edited` geschieht,
entscheidet die Anwendung.

## Weiterführend

- [Autarke Einzelwidgets](../EINZELWIDGETS.md) – Übersicht aller 22 Dateien,
  Abhängigkeiten und je ein Minimalbeispiel
- [Widgets einzeln verwenden](../WIDGETS.md) – Werte, Besonderheiten und alle Optionen der
  Soundauswahl
- [Referenz](../reference/index.md) – vollständige Signaturen und Signale
