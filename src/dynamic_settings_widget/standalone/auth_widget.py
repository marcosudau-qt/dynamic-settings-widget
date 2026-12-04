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

"""AuthWidget – Eingabe von Zugangsdaten, Prüfaktion und sichtbarer Sperrstatus.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials). Enthält keine
Prüflogik: Die Anwendung prüft die Zugangsdaten selbst und meldet das Ergebnis zurück.

Beispiel::

    from auth_widget import AuthWidget

    auth = AuthWidget([("user", "Benutzer", False), ("key", "Schlüssel", True)])
    def check(credentials: dict[str, str]) -> None:
        auth.set_state("checking")
        ok = my_server_check(credentials)          # eigene Prüfung, z. B. in einem Thread
        auth.set_state("granted" if ok else "failed", "" if ok else "Schlüssel abgelehnt")
    auth.auth_requested.connect(check)
    auth.credentials_edited.connect(lambda: auth.set_state("locked"))   # Freigabe aufheben
    auth.lock_requested.connect(lambda: auth.set_state("locked", "Manuell gesperrt"))

Felder: ``(name, beschriftung, geheim)``, ``{"name", "label", "secret"}`` oder Objekte mit
diesen Attributen. Geheimfelder sind verdeckt und werden nach dem Absenden geleert; das
Widget speichert nichts. Zustände: ``locked``, ``checking``, ``granted``, ``failed``.
Bei einem einzelnen Feld stehen Feld, Knopf und Status in einer Zeile (kompakt).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget

__all__ = ["AuthWidget"]

_EYE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1 8s2.6-5 7-5 7 5 7 5-2.6 5-7 5-7-5-7-5z" '
    'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>'
    '<circle cx="8" cy="8" r="2.2" fill="currentColor"/></svg>'
)


# ── Symbole ─ identisch in allen Dateien mit eingebetteten Symbolen (bewusst kopiert) ──
def _svg_icon(svg: str, widget: QWidget, size: int = 16) -> QIcon:
    """Färbt ein eingebettetes SVG (``currentColor``) mit der Palette ein, auch für „deaktiviert“."""
    icon = QIcon()
    ratio = max(1.0, widget.devicePixelRatioF())
    palette = widget.palette()
    for mode, group in ((QIcon.Mode.Normal, QPalette.ColorGroup.Active), (QIcon.Mode.Disabled, QPalette.ColorGroup.Disabled)):
        color = palette.color(group, QPalette.ColorRole.ButtonText).name()
        renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))
        pixmap = QPixmap(int(size * ratio), int(size * ratio))
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap, mode)
    return icon


class _SchemeFollower(QObject):
    """Ruft ``callback`` nach einem Wechsel des Farbschemas erneut auf.

    Paletten werden je nach Stil verzögert aktualisiert, deshalb zweimal (sofort und nach
    150 ms). Als Kindobjekt mit gebundener Methode verbunden: Nach dem Löschen des Widgets
    wird nichts mehr aufgerufen.
    """

    def __init__(self, parent: QWidget, callback) -> None:
        super().__init__(parent)
        self._callback = callback
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._changed)

    def _changed(self, *_: object) -> None:
        for delay in (0, 150):
            QTimer.singleShot(delay, self, self._callback)
# ── Ende Symbole ──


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


class _SecretField(QWidget):
    """Verdecktes Eingabefeld mit Knopf zum bewussten Sichtbarmachen."""

    edited = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._edit = QLineEdit(self)
        self._edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._edit.setMinimumWidth(80)
        self._edit.textEdited.connect(self.edited)
        self._reveal = QToolButton(self)
        self._reveal.setCheckable(True)
        self._reveal.setAutoRaise(True)
        self._reveal.toggled.connect(self._on_reveal)
        layout.addWidget(self._edit, 1)
        layout.addWidget(self._reveal)
        self.setFocusProxy(self._edit)
        _SchemeFollower(self, lambda: self._on_reveal(self._reveal.isChecked()))
        self._on_reveal(False)

    def _on_reveal(self, visible: bool) -> None:
        self._edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        text = "Eingabe verbergen" if visible else "Eingabe anzeigen"
        self._reveal.setToolTip(text)
        self._reveal.setAccessibleName(text)
        self._reveal.setIcon(_svg_icon(_EYE, self))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_reveal"):
            self._reveal.setIcon(_svg_icon(_EYE, self))

    def text(self) -> str:
        return self._edit.text()

    def clear(self) -> None:
        self._edit.clear()
        self._reveal.setChecked(False)

    def line_edit(self) -> QLineEdit:
        return self._edit


def _parse_field(raw: Any) -> tuple[str, str, bool]:
    if isinstance(raw, dict):
        return str(raw["name"]), str(raw.get("label", raw["name"])), bool(raw.get("secret", True))
    if isinstance(raw, (tuple, list)):
        name = str(raw[0])
        return name, str(raw[1]) if len(raw) > 1 else name, bool(raw[2]) if len(raw) > 2 else True
    return str(raw.name), str(getattr(raw, "label", raw.name)), bool(getattr(raw, "secret", True))


class AuthWidget(QWidget):
    """Verdeckte Zugangsdaten, Prüfaktion und Sperrstatus.

    Signale: ``auth_requested(dict)`` (alle Felder ausgefüllt), ``lock_requested()``,
    ``credentials_edited()`` (jede Eingabe – eine bestehende Freigabe ist aufzuheben).
    """

    auth_requested = Signal(dict)
    lock_requested = Signal()
    credentials_edited = Signal()

    STATES = ("locked", "checking", "granted", "failed")

    def __init__(self, fields: Iterable[Any] = (("key", "Schlüssel", True),), parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "locked"
        self._allowed = True
        self._inputs: dict[str, _SecretField | QLineEdit] = {}
        specs = [_parse_field(f) for f in fields]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for row, (name, label_text, secret) in enumerate(specs):
            label = QLabel(label_text, self)
            if secret:
                editor: _SecretField | QLineEdit = _SecretField(self)
                editor.edited.connect(self.credentials_edited)
                line = editor.line_edit()
            else:
                editor = QLineEdit(self)
                editor.textEdited.connect(lambda *_: self.credentials_edited.emit())
                line = editor
            line.setAccessibleName(label_text)
            line.returnPressed.connect(self.request)
            label.setBuddy(line)
            grid.addWidget(label, row, 0)
            grid.addWidget(editor, row, 1)
            self._inputs[name] = editor
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self._unlock = QPushButton("Freischalten", self)
        self._lock = QPushButton("Sperren", self)
        self._unlock.clicked.connect(self.request)
        self._lock.clicked.connect(self.lock_requested)
        for button in (self._unlock, self._lock):
            button.setAutoDefault(False)
        self._status = _StatusText(self)
        self._status.setMinimumWidth(1)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        actions.addWidget(self._unlock)
        actions.addWidget(self._lock)
        if len(specs) == 1:
            # Kompakt: Feld, Knöpfe und Status in einer Zeile.
            grid.addLayout(actions, 0, 2)
            grid.addWidget(self._status, 0, 3)
            grid.setColumnStretch(3, 1)
            grid.setColumnStretch(1, 2)
        else:
            actions.addWidget(self._status, 1)
            layout.addLayout(actions)
        self.set_state("locked", "")

    def credentials(self) -> dict[str, str]:
        """Aktuelle Eingaben (Klartext – nicht protokollieren)."""
        return {name: editor.text() for name, editor in self._inputs.items()}

    def input(self, name: str) -> _SecretField | QLineEdit:
        return self._inputs[name]

    def clear(self) -> None:
        for editor in self._inputs.values():
            editor.clear()
        self._refresh()

    def request(self) -> None:
        """Prüfung anfordern (Knopf oder Eingabetaste)."""
        if not self._unlock.isEnabled():
            return
        credentials = self.credentials()
        if not all(credentials.values()):
            self._status.show_message("Bitte alle Felder ausfüllen", "warning")
            return
        for editor in self._inputs.values():
            if isinstance(editor, _SecretField):
                editor.clear()
        self.auth_requested.emit(credentials)

    def set_state(self, state: str, message: str = "") -> None:
        """``locked``, ``checking``, ``granted`` oder ``failed``, optional mit Erläuterung."""
        if state not in self.STATES:
            raise ValueError(f"Unbekannter Zustand {state!r}")
        self._state = state
        defaults = {"locked": "Gesperrt", "checking": "Wird geprüft …", "granted": "Freigeschaltet", "failed": "Fehlgeschlagen"}
        role = {"locked": "locked", "checking": "busy", "granted": "success", "failed": "error"}[state]
        text = defaults[state]
        if message and message != text:
            text = message if state == "checking" else f"{text} – {message}"
        self._status.show_message(text, role)
        self._refresh()

    def state(self) -> str:
        return self._state

    def status_text(self) -> str:
        return self._status.text()

    def set_allowed(self, allowed: bool) -> None:
        """Sperrt den Bereich selbst (z. B. innerhalb eines noch gesperrten äußeren Bereichs)."""
        self._allowed = allowed
        self._refresh()

    def _refresh(self) -> None:
        for editor in self._inputs.values():
            editor.setEnabled(self._allowed)
        self._unlock.setEnabled(self._allowed and self._state in ("locked", "failed"))
        self._lock.setVisible(self._state in ("granted", "checking"))
        self._lock.setEnabled(self._allowed)
        self._lock.setText("Abbrechen" if self._state == "checking" else "Sperren")


def _demo() -> None:  # pragma: no cover – python auth_widget.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    auth = AuthWidget()

    def check(credentials: dict[str, str]) -> None:
        auth.set_state("checking")
        ok = credentials.get("key") == "demo"  # nur Beispiel
        QTimer.singleShot(400, lambda: auth.set_state("granted" if ok else "failed", "" if ok else "Schlüssel abgelehnt"))

    auth.auth_requested.connect(check)
    auth.credentials_edited.connect(lambda: auth.state() == "granted" and auth.set_state("locked", "Eingabe geändert"))
    auth.lock_requested.connect(lambda: auth.set_state("locked", "Manuell gesperrt"))
    auth.resize(520, 40)
    auth.show()
    app.exec()


if __name__ == "__main__":
    _demo()
