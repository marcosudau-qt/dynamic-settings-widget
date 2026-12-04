"""Farben passend zur aktuellen hellen oder dunklen Qt-Palette."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QWidget

_LIGHT = {
    "accent": "#1f6feb",
    "muted": "#5f6773",
    "border": "#c9ced6",
    "modified": "#8a5a00",
    "busy": "#1f5fbf",
    "pending": "#6a3fb5",
    "success": "#1a7a37",
    "warning": "#8a5a00",
    "error": "#b3261e",
    "locked": "#5f6773",
}
_DARK = {
    "accent": "#5aa2ff",
    "muted": "#a3abb8",
    "border": "#4a505b",
    "modified": "#f0b44c",
    "busy": "#7db4ff",
    "pending": "#c3a3ff",
    "success": "#6fd08c",
    "warning": "#f0b44c",
    "error": "#ff8f87",
    "locked": "#a3abb8",
}


def is_dark(palette: QPalette) -> bool:
    return palette.color(QPalette.ColorRole.Window).lightness() < 128


def color(palette: QPalette, role: str) -> QColor:
    return QColor((_DARK if is_dark(palette) else _LIGHT)[role])


class _ThemeNotifier(QObject):
    """Meldet Farbschemawechsel, nachdem Qt alle Paletten aktualisiert hat."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._later)

    def _later(self, *_: object) -> None:
        # Je nach Stil werden Paletten verzögert aktualisiert; deshalb zweimal abgleichen.
        for delay in (0, 150):
            QTimer.singleShot(delay, self.changed)


_notifier: _ThemeNotifier | None = None


def notifier() -> _ThemeNotifier:
    global _notifier
    if _notifier is None:
        _notifier = _ThemeNotifier()
    return _notifier


def base_palette(widget: QWidget) -> QPalette:
    """Ausdrücklich gesetzte Palette des Fensters, sonst die der Anwendung.

    Die eigene Palette eignet sich nicht, da Stylesheets sie verändern.
    """
    window = widget.window()
    return window.palette() if window.testAttribute(Qt.WidgetAttribute.WA_SetPalette) else QGuiApplication.palette()


class ThemedMixin:
    """Ruft ``_recolor()`` bei jedem Wechsel von Palette, Schema oder Fenster auf.

    In ``__init__`` ist ``_follow_theme()`` aufzurufen, sobald das Widget fertig ist.
    """

    _theme_ready = False

    def _follow_theme(self) -> None:
        self._theme_ready = True
        notifier().changed.connect(self._recolor)
        self._recolor()

    def _recolor(self) -> None:
        raise NotImplementedError

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if self._theme_ready and event.type() == QEvent.Type.PaletteChange:
            self._recolor()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        if self._theme_ready:
            self._recolor()


def css(palette: QPalette, role: str) -> str:
    return color(palette, role).name()
