# MIT License
#
# Copyright (c) 2026 marcosudau-vps
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""FontEditor – Auswahl einer installierten Schriftart mit Vorschau.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from font_editor import FontEditor

    font = FontEditor()                 # startet mit der Anwendungsschrift als Wert
    font.value()                        # z. B. "Segoe UI" – ohne Signal, nichts wird gespeichert
    font.value_edited.connect(print)    # erst eine Benutzerauswahl meldet sich

    inherited = FontEditor()
    inherited.configure(optional=True)  # None = „Systemstandard (Segoe UI)“, Vorschau in dieser Schrift
    inherited.set_value(None)

Standardschrift: ``default_family`` (z. B. aus einer Definition), sonst die
Anwendungsschrift, sonst die Systemschrift. Eine konfigurierte, aber nicht installierte
Schrift bleibt als „⚠ … (nicht installiert)“ gewählt; die Vorschau zeigt dann die
Ersatzschrift und sagt das. Optionen (``configure``): ``optional``, ``preview``,
``default_family``, ``inherit_text``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

__all__ = ["FontEditor"]


# ── Wertbasis ─ identisch in allen Editor-Dateien (bewusst kopiert, Test prüft Gleichheit) ──
def _same(a: Any, b: Any) -> bool:
    """Gleichheit ohne Pythons ``True == 1``-Vermischung."""
    if a is b:
        return True
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    try:
        return bool(a == b)
    except Exception:  # noqa: BLE001 – fremde Typen ohne Vergleich
        return False


class _ValueWidget(QWidget):
    """Gemeinsamer Vertrag aller Editoren.

    * ``value()`` / ``set_value(v)`` – ``None`` bedeutet „nicht gesetzt“; ein Wert falschen
      Typs löst ``ValueError`` aus und wird nie still umgewandelt.
    * ``value_changed(object)`` – jede Wertänderung, auch programmatisch.
    * ``value_edited(object)`` – nur Änderungen durch den Benutzer.
    * ``configure(**optionen)`` – Schlüssel aus ``OPTIONS``; unbekannte → ``TypeError``.
    * ``set_read_only(bool)``, ``input_error()`` / ``input_error_changed(str)``, ``commit()``.
    """

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)

    #: Schlüssel, die ``configure()`` annimmt.
    OPTIONS: tuple[str, ...] = ("optional",)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._optional = False
        self._read_only = False
        self._silent = 0
        self._last_error = ""

    # -- von Unterklassen bereitzustellen ------------------------------------------------
    def value(self) -> Any:
        raise NotImplementedError

    def _apply_value(self, value: Any) -> None:
        raise NotImplementedError

    def _apply_options(self) -> None:
        """Darstellung nach ``configure()`` nachführen."""

    def _apply_read_only(self, read_only: bool) -> None:
        self.setEnabled(not read_only)

    def input_error(self) -> str:
        """Grund, warum die aktuelle Eingabe keinen gültigen Wert ergibt (sonst leer)."""
        return ""

    def commit(self) -> None:
        """Schließt eine angefangene Eingabe ab."""

    # -- öffentliche Schnittstelle --------------------------------------------------------
    def set_value(self, value: Any) -> None:
        """Setzt den Wert programmatisch (ohne ``value_edited``)."""
        old = self.value()
        with self._programmatic():
            self._apply_value(value)
        new = self.value()
        if not _same(old, new):
            self.value_changed.emit(new)
        self._check_error()

    def configure(self, **options: Any) -> None:
        """Setzt mehrere Optionen auf einmal, z. B. ``configure(optional=True)``."""
        unknown = sorted(set(options) - set(self.OPTIONS))
        if unknown:
            raise TypeError(f"{type(self).__name__}: unbekannte Option(en) {', '.join(unknown)}")
        for key, value in options.items():
            self._set_option(key, value)
        with self._programmatic():
            self._apply_options()
        self._check_error()

    def options(self) -> dict[str, Any]:
        """Aktuelle Optionen."""
        return {key: getattr(self, f"_{key}") for key in self.OPTIONS}

    def _set_option(self, key: str, value: Any) -> None:
        if key == "optional":
            value = bool(value)
        setattr(self, f"_{key}", value)

    def set_optional(self, optional: bool) -> None:
        self.configure(optional=optional)

    def is_optional(self) -> bool:
        return self._optional

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = bool(read_only)
        self._apply_read_only(self._read_only)

    def is_read_only(self) -> bool:
        return self._read_only

    # -- Hilfen für Unterklassen ----------------------------------------------------------
    @contextmanager
    def _programmatic(self):
        self._silent += 1
        try:
            yield
        finally:
            self._silent -= 1

    def _user_changed(self, *_: Any) -> None:
        """Nach einer echten Benutzereingabe aufzurufen."""
        if self._silent:
            return
        value = self.value()
        self._check_error()
        self.value_changed.emit(value)
        self.value_edited.emit(value)

    def _check_error(self) -> None:
        error = self.input_error()
        if error != self._last_error:
            self._last_error = error
            self.input_error_changed.emit(error)
# ── Ende Wertbasis ──


# ── Mausrad-Schutz ─ identisch in allen Dateien mit Rad-empfindlichen Feldern (bewusst kopiert) ──
class _WheelGuard(QObject):
    """Verhindert versehentliche Wertänderungen beim Scrollen einer Seite (nur mit Fokus)."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(obj, QWidget) and not obj.hasFocus():
            event.ignore()
            return True
        return False


def _guard_wheel(widget: QWidget) -> None:
    guard = widget.findChild(_WheelGuard, "_wheel_guard")
    if guard is None:
        guard = _WheelGuard(widget)
        guard.setObjectName("_wheel_guard")
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.installEventFilter(guard)
# ── Ende Mausrad-Schutz ──


def _application_family() -> str:
    family = QGuiApplication.font().family()
    return family or QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()


class FontEditor(_ValueWidget):
    """Auswahl installierter Schriftarten mit Vorschau und sichtbarer Standardschrift."""

    OPTIONS = ("optional", "preview", "default_family", "inherit_text")

    def __init__(self, parent: QWidget | None = None, *, preview: str = "AaBb 123 äöü") -> None:
        super().__init__(parent)
        self._preview_text = preview
        self._default_family: str | None = None
        self._inherit_text = "Systemstandard"
        self._families = [f for f in QFontDatabase.families() if not f.startswith("@")]
        self._current: str | None = self.default_family()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._combo = QComboBox(self)
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._combo.setMinimumContentsLength(12)
        _guard_wheel(self._combo)
        self._combo.activated.connect(self._on_activated)
        self._preview = QLabel(preview, self)
        self._preview.setMinimumWidth(1)
        self._preview.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._combo, 1)
        layout.addWidget(self._preview, 1)
        self.setFocusProxy(self._combo)
        self._apply_options()

    # -- öffentliche Hilfen -------------------------------------------------------------
    @property
    def combo_box(self) -> QComboBox:
        return self._combo

    def families(self) -> list[str]:
        return list(self._families)

    def is_installed(self, family: str) -> bool:
        return family in self._families

    def default_family(self) -> str:
        """Die Schrift, die ohne ausdrückliche Auswahl gilt."""
        return self._default_family or _application_family()

    def shown_family(self) -> str:
        """Tatsächlich angezeigte Schrift: Auswahl oder Standard."""
        return self._current or self.default_family()

    # -- Wert ----------------------------------------------------------------------------
    def value(self) -> str | None:
        return self._current

    def _set_option(self, key: str, value: Any) -> None:
        if key in ("default_family",) and value is not None and not isinstance(value, str):
            raise ValueError("default_family: Name einer Schriftart oder None erwartet")
        if key in ("preview", "inherit_text") and not isinstance(value, str):
            raise ValueError(f"{key}: Text erwartet")
        if key == "default_family":
            value = value or None
        if key == "preview":
            key = "preview_text"
        super()._set_option(key, value)

    def options(self) -> dict[str, Any]:
        return {"optional": self._optional, "preview": self._preview_text, "default_family": self._default_family,
                "inherit_text": self._inherit_text}  # fmt: skip

    def _on_activated(self, index: int) -> None:
        chosen = self._combo.itemData(index) or None
        if chosen == self._current:
            return
        self._current = chosen
        self._show_preview()
        self._user_changed()

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ValueError("Name einer Schriftart erwartet")
        self._current = value or None
        self._rebuild()

    def _apply_options(self) -> None:
        self._preview.setText(self._preview_text)
        self._rebuild()

    def _rebuild(self) -> None:
        self._combo.clear()
        default = self.default_family()
        if self._optional:
            self._combo.addItem(f"{self._inherit_text} ({default})", "")
            self._combo.setItemData(0, f"Keine eigene Auswahl – es gilt {default}", Qt.ItemDataRole.ToolTipRole)
        for family in self._families:
            self._combo.addItem(family, family)
        if self._current and self._current not in self._families:
            self._combo.insertItem(0, f"⚠ {self._current} (nicht installiert)", self._current)
        if self._current or self._optional:
            self._combo.setCurrentIndex(self._combo.findData(self._current or ""))
            self._combo.setPlaceholderText("")
        else:
            # Kein Wert bei Pflichtangabe: nichts vortäuschen, aber den geltenden Standard nennen.
            self._combo.setCurrentIndex(-1)
            self._combo.setPlaceholderText(f"Nicht gesetzt – Standard: {default}")
        self._show_preview()

    def _show_preview(self) -> None:
        family = self.shown_family()
        font = QFont(self.font())
        font.setFamilies([family])
        font.setPointSizeF(max(self.font().pointSizeF(), 9.0))
        self._preview.setFont(font)
        installed = self.is_installed(family) or family == _application_family()
        hint = "" if installed else f"„{family}“ ist nicht installiert – die Vorschau zeigt die Ersatzschrift."
        self._preview.setToolTip(hint or f"Vorschau in {family}")
        self._preview.setAccessibleName(f"Vorschau: {family}")


def _demo() -> None:  # pragma: no cover – python font_editor.py
    from PySide6.QtWidgets import QApplication, QFormLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    form = QFormLayout(host)
    required, inherited = FontEditor(), FontEditor()
    inherited.configure(optional=True)
    inherited.set_value(None)
    for label, editor in (("Schrift", required), ("Schrift (optional)", inherited)):
        editor.value_edited.connect(lambda v, n=label: print(n, v))
        form.addRow(label, editor)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
