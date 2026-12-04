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

"""InfoLabel – Hinweis-, Status- oder Ergebnisanzeige mit optionalem Rahmen.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from info_label import InfoLabel

    hint = InfoLabel("Änderungen wirken nach dem Neustart.", style="warning")
    hint.set_text("Gespeichert", "success")

Stile: ``plain`` (ohne Rahmen), ``info``, ``success``, ``warning``, ``error``, ``busy``.
Text wird nie als HTML ausgewertet. Farben folgen Hell/Dunkel-Wechseln.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

__all__ = ["InfoLabel"]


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


class InfoLabel(QFrame):
    """Hinweis-, Status- oder Ergebnisanzeige."""

    _ROLES = {"info": "info", "success": "success", "warning": "warning", "error": "error", "busy": "busy"}
    _style = "plain"  # Klassenwert: Ereignisse können schon während der Konstruktion eintreffen

    def __init__(self, text: str = "", parent: QWidget | None = None, *, style: str = "plain", word_wrap: bool = True) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        self._label = _StatusText(self)
        self._label.setWordWrap(word_wrap)
        layout.addWidget(self._label)
        self._style = style
        self._raw = text
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._scheme_changed)
        self._update()

    def set_text(self, text: str, style: str | None = None) -> None:
        self._raw = text
        if style is not None:
            self._style = style
        self._update()

    def text(self) -> str:
        return self._raw

    def style_name(self) -> str:
        return self._style

    def _update(self) -> None:
        boxed = self._style in self._ROLES
        self.layout().setContentsMargins(*((10, 6, 10, 6) if boxed else (0, 2, 0, 2)))
        self._label.show_message(self._raw, self._ROLES.get(self._style, "plain"))
        self._recolor()

    def _scheme_changed(self, *_: object) -> None:
        for delay in (0, 150):
            QTimer.singleShot(delay, self, self._recolor)

    def _recolor(self) -> None:
        sheet = ""
        if self._style in self._ROLES:
            role = "accent" if self._style == "info" else self._style
            sheet = f"InfoLabel {{ border: 1px solid {_role_color(self, role).name()}; border-radius: 4px; }}"
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._recolor()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self._recolor()


def _demo() -> None:  # pragma: no cover – python info_label.py
    from PySide6.QtWidgets import QApplication, QVBoxLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    for style in ("plain", "info", "success", "warning", "error", "busy"):
        layout.addWidget(InfoLabel(f"Stil {style}", style=style))
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
