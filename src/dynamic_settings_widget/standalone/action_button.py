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

"""ActionButton – Schaltfläche mit Busy-Zustand und sichtbarer Rückmeldung.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from action_button import ActionButton

    button = ActionButton("Mikrofon testen")
    def run():
        button.set_busy(True)                    # verhindert Doppelauslösung
        ...                                      # Arbeit (z. B. in einem Thread)
        button.set_busy(False)
        button.show_result(True, "Pegel in Ordnung")
    button.triggered.connect(run)

``set_allowed(False)`` sperrt die Aktion (z. B. fehlende Berechtigung). Die Rückmeldung
trägt ein Symbol (✔/✖/⟳), nicht nur eine Farbe.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

__all__ = ["ActionButton"]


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


class ActionButton(QWidget):
    """Schaltfläche mit Busy-Zustand und Ergebnisanzeige."""

    triggered = Signal()

    def __init__(
        self, text: str = "Ausführen", parent: QWidget | None = None, *, show_result: bool = True, primary: bool = False
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._allowed = True
        self._busy = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._button = QPushButton(text.replace("&", "&&"), self)
        self._button.setAutoDefault(False)
        if primary:
            font = self._button.font()
            font.setBold(True)
            self._button.setFont(font)
        self._button.clicked.connect(self._on_clicked)
        self._result = _StatusText(self)
        self._result.setVisible(show_result)
        layout.addWidget(self._button)
        layout.addWidget(self._result, 1)
        if not show_result:
            layout.addStretch(1)
        self.setFocusProxy(self._button)

    @property
    def button(self) -> QPushButton:
        return self._button

    def _on_clicked(self) -> None:
        if not self._busy and self._allowed:
            self.triggered.emit()

    def set_busy(self, busy: bool, message: str = "Läuft …") -> None:
        self._busy = busy
        if busy:
            self._result.show_message(message, "busy")
        self._button.setEnabled(self._allowed and not busy)

    def is_busy(self) -> bool:
        return self._busy

    def set_allowed(self, allowed: bool) -> None:
        self._allowed = allowed
        self._button.setEnabled(allowed and not self._busy)

    def show_result(self, ok: bool, message: str) -> None:
        self._result.show_message(message or ("Erledigt" if ok else "Fehlgeschlagen"), "success" if ok else "error")

    def clear_result(self) -> None:
        self._result.show_message("")

    def result_text(self) -> str:
        return self._result.text()


def _demo() -> None:  # pragma: no cover – python action_button.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    button = ActionButton("Test starten")

    def run() -> None:
        button.set_busy(True)
        QTimer.singleShot(800, lambda: (button.set_busy(False), button.show_result(True, "Fertig")))

    button.triggered.connect(run)
    button.show()
    app.exec()


if __name__ == "__main__":
    _demo()
