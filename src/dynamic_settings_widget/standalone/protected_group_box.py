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

"""ProtectedGroupBox – beschriftete Gruppe, deren Inhalt bis zur Freigabe gesperrt ist.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Enthält keine
Prüf- oder Serverlogik: Die Anwendung entscheidet, wann ``set_locked(False)`` gilt.

Beispiel (zusammen mit der ebenfalls einzeln kopierbaren ``auth_widget.py``)::

    from protected_group_box import ProtectedGroupBox
    from auth_widget import AuthWidget

    box = ProtectedGroupBox("Serverstandards")            # Standard: Inhalt sichtbar, ausgegraut
    auth = AuthWidget()
    box.set_header_widget(auth)                            # Kopfbereich bleibt bedienbar
    box.add_widget(QCheckBox("Rauschunterdrückung"))
    auth.auth_requested.connect(lambda c: box.set_locked(not my_check(c)))
    auth.credentials_edited.connect(lambda: box.set_locked(True, "Eingabe geändert"))

Darstellung gesperrter Inhalte (``locked_display``): ``disabled`` (sichtbar, ausgegraut,
nicht bedienbar – Standard), ``hidden`` (verborgen, der Hinweis sagt, was folgt) oder
``none`` (die Anwendung sperrt die Inhalte selbst, z. B. einzeln mit eigenen Gründen).
Der Titel trägt 🔒/🔓, ein Hinweis unter dem Kopfbereich sagt, was gesperrt ist. Die
Sperre ist nur Darstellung – Schreibrechte müssen zusätzlich dort geprüft werden, wo
Daten tatsächlich geändert werden.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QFrame, QGroupBox, QLabel, QVBoxLayout, QWidget

__all__ = ["ProtectedGroupBox"]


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


class ProtectedGroupBox(QGroupBox):
    """Gruppe mit Kopfbereich (z. B. Authentifizierung) und sperrbarem Inhalt."""

    lock_changed = Signal(bool)

    DISPLAYS = ("disabled", "hidden", "none")

    def __init__(self, title: str = "", parent: QWidget | None = None, *, locked_display: str = "disabled") -> None:
        super().__init__(parent)
        if locked_display not in self.DISPLAYS:
            raise ValueError(f"locked_display: eines von {self.DISPLAYS} erwartet")
        self._title = title
        self._display = locked_display
        self._locked = True
        self._reason = ""
        self._summary = ""
        self._custom_hint: str | None = None
        outer = QVBoxLayout(self)
        outer.setSpacing(6)
        self._description = QLabel(self)
        self._description.setWordWrap(True)
        self._description.setTextFormat(Qt.TextFormat.PlainText)
        self._description.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self._description.hide()
        outer.addWidget(self._description)
        self._header = QVBoxLayout()
        self._header.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._header)
        self._hint = _StatusText(self)
        outer.addWidget(self._hint)
        self._line = QFrame(self)
        self._line.setFrameShape(QFrame.Shape.HLine)
        self._line.setFrameShadow(QFrame.Shadow.Sunken)
        outer.addWidget(self._line)
        self._content = QWidget(self)
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(8)
        outer.addWidget(self._content)
        self._apply()

    # -- Aufbau ---------------------------------------------------------------------------
    def set_header_widget(self, widget: QWidget) -> None:
        """Bereich über dem Inhalt (z. B. ``AuthWidget``); er wird nie mitgesperrt."""
        while self._header.count():
            item = self._header.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        self._header.addWidget(widget)

    def set_description(self, text: str) -> None:
        self._description.setText(text)
        self._description.setVisible(bool(text))

    def content(self) -> QWidget:
        """Container des gesperrten Inhalts (eigene Layouts möglich)."""
        return self._content

    def add_widget(self, widget: QWidget) -> None:
        self._content_layout.addWidget(widget)

    def set_content_widget(self, widget: QWidget) -> None:
        """Ersetzt den Inhaltscontainer durch ein eigenes Widget."""
        layout = self.layout()
        index = layout.indexOf(self._content)
        layout.removeWidget(self._content)
        self._content.setParent(None)
        self._content = widget
        layout.insertWidget(index, widget)
        self._apply()

    # -- Sperre ---------------------------------------------------------------------------
    def set_locked(self, locked: bool, reason: str = "") -> None:
        """Sperrt oder entsperrt den Inhalt; ``reason`` erscheint im Hinweis."""
        changed = bool(locked) != self._locked
        self._locked = bool(locked)
        self._reason = reason
        self._apply()
        if changed:
            self.lock_changed.emit(self._locked)

    def is_locked(self) -> bool:
        return self._locked

    def set_locked_display(self, display: str) -> None:
        if display not in self.DISPLAYS:
            raise ValueError(f"locked_display: eines von {self.DISPLAYS} erwartet")
        self._display = display
        self._apply()

    def locked_display(self) -> str:
        return self._display

    def set_locked_hint(self, text: str | None) -> None:
        """Eigener Hinweistext im gesperrten Zustand (``None``: automatisch aus ``set_summary``)."""
        self._custom_hint = text
        self._apply()

    def set_summary(self, text: str) -> None:
        """Beschreibt den gesperrten Inhalt, z. B. „4 Einstellungen, 1 Aktion“."""
        self._summary = text
        self._apply()

    def set_group_title(self, title: str) -> None:
        self._title = title
        self._apply()

    def group_title(self) -> str:
        return self._title

    def hint_text(self) -> str:
        return self._hint.text()

    def _apply(self) -> None:
        self.setTitle(("🔒 " if self._locked else "🔓 ") + self._title.replace("&", "&&"))
        manage = self._display != "none"
        if manage:
            self._content.setEnabled(not self._locked or self._display != "disabled")
            self._content.setVisible(not (self._locked and self._display == "hidden"))
        what = self._summary or "Der Inhalt"
        if self._locked:
            if self._custom_hint is not None:
                text = self._custom_hint
            elif self._display == "hidden":
                text = f"{what} wird nach der Freigabe angezeigt."
            else:
                text = f"{what} – sichtbar, bis zur Freigabe gesperrt."
            if self._reason:
                text = f"{text} ({self._reason})"
            self._hint.show_message(text, "locked")
        else:
            self._hint.show_message("")
        self._hint.setVisible(bool(self._hint.text()))


def _demo() -> None:  # pragma: no cover – python protected_group_box.py
    from PySide6.QtWidgets import QApplication, QCheckBox, QHBoxLayout, QLineEdit, QPushButton

    app = QApplication.instance() or QApplication([])
    box = ProtectedGroupBox("Serverstandards")
    header = QWidget()
    row = QHBoxLayout(header)
    row.setContentsMargins(0, 0, 0, 0)
    key = QLineEdit()
    key.setEchoMode(QLineEdit.EchoMode.Password)
    unlock = QPushButton("Freischalten")
    row.addWidget(key, 1)
    row.addWidget(unlock)
    box.set_header_widget(header)
    box.set_summary("2 Einstellungen")
    box.add_widget(QCheckBox("Rauschunterdrückung"))
    box.add_widget(QCheckBox("Wartungsmodus"))
    unlock.clicked.connect(lambda: box.set_locked(key.text() != "demo", "" if key.text() == "demo" else "Schlüssel falsch"))
    key.textEdited.connect(lambda: box.set_locked(True))
    box.show()
    app.exec()


if __name__ == "__main__":
    _demo()
