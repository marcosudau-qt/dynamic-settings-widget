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

"""StatusLabel – Statustext mit Symbol und rollenabhängiger Farbe.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Die Datei
kann allein in ein anderes Projekt kopiert werden; weitere Dateien, Ressourcen oder
Pakete sind nicht nötig.

Beispiel::

    from status_label import StatusLabel

    label = StatusLabel()
    label.show_message("Gespeichert", "success")   # ✔ grün bzw. hellgrün im Dunkelmodus
    label.show_message("Verbindung fehlt", "error")

Rollen: ``plain``, ``info``, ``success``, ``warning``, ``error``, ``busy``, ``locked``.
Die Bedeutung steht immer auch als Symbol im Text, nie nur als Farbe. Die Farbe folgt
einem Wechsel zwischen hellem und dunklem Farbschema zur Laufzeit.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QLabel, QWidget

__all__ = ["StatusLabel"]


# ── Statustext ─ identisch in allen Dateien mit Statusanzeige (bewusst kopiert, Test prüft Gleichheit) ──
_ROLE_COLORS = {
    # Rolle: (hell, dunkel) – Kontrast ≥ 4,5:1 auf Standardhintergründen
    "accent": ("#1f6feb", "#5aa2ff"),
    "muted": ("#5f6773", "#a3abb8"),
    "success": ("#1a7a37", "#6fd08c"),
    "warning": ("#8a5a00", "#f0b44c"),
    "error": ("#b3261e", "#ff8f87"),
    "busy": ("#1f5fbf", "#7db4ff"),
    "locked": ("#5f6773", "#a3abb8"),
}
_ROLE_SYMBOLS = {"success": "✔", "error": "✖", "warning": "⚠", "busy": "⟳", "info": "ℹ", "locked": "🔒", "plain": ""}


def _base_palette(widget: QWidget) -> QPalette:
    """Ausdrücklich gesetzte Fensterpalette, sonst die der Anwendung (Stylesheets verfälschen die eigene)."""
    window = widget.window()
    return window.palette() if window.testAttribute(Qt.WidgetAttribute.WA_SetPalette) else QGuiApplication.palette()


def _role_color(widget: QWidget, role: str) -> QColor:
    light, dark = _ROLE_COLORS.get(role, _ROLE_COLORS["muted"])
    return QColor(dark if _base_palette(widget).color(QPalette.ColorRole.Window).lightness() < 128 else light)


class _StatusText(QLabel):
    """Einzeiliger oder umbrechender Statustext: ``show_message(text, role)``."""

    _role = "plain"  # Klassenwert: Qt kann Ereignisse schon während der Konstruktion liefern

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._role = "plain"
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._scheme_changed)

    def _scheme_changed(self, *_: object) -> None:
        # Paletten werden je nach Stil verzögert aktualisiert; deshalb zweimal abgleichen.
        for delay in (0, 150):
            QTimer.singleShot(delay, self, self._recolor)

    def show_message(self, text: str, role: str = "plain") -> None:
        symbol = _ROLE_SYMBOLS.get(role, "")
        self.setText(f"{symbol} {text}".strip() if text else "")
        self._role = role
        self._recolor()

    def role(self) -> str:
        return self._role

    def _recolor(self) -> None:
        sheet = ""
        if self._role not in ("plain", ""):
            sheet = f"color: {_role_color(self, 'accent' if self._role == 'info' else self._role).name()};"
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._recolor()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self._recolor()
# ── Ende Statustext ──


class StatusLabel(_StatusText):
    """Öffentliche Statusanzeige.

    * ``show_message(text, role)`` – Text mit Symbol; leerer Text leert die Anzeige.
    * ``role()`` – zuletzt gesetzte Rolle.
    * ``SYMBOLS`` – Symbol je Rolle (nur lesen).
    """

    SYMBOLS = dict(_ROLE_SYMBOLS)


def _demo() -> None:  # pragma: no cover – nur zum Ausprobieren: python status_label.py
    from PySide6.QtWidgets import QApplication, QVBoxLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    for role in ("plain", "info", "success", "warning", "error", "busy", "locked"):
        label = StatusLabel()
        label.show_message(f"Rolle {role}", role)
        layout.addWidget(label)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
