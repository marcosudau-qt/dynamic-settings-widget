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

"""HotkeyEditor – nimmt eine Tastenkombination direkt auf; Vorschlag, Löschen und Konfliktprüfung.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from hotkey_editor import HotkeyEditor

    hotkey = HotkeyEditor(require_modifier=True)
    hotkey.set_known_conflicts({"Ctrl+Alt+Space": "Andere Funktion"})
    hotkey.add_conflict_checker(lambda seq: "Systemkürzel" if seq == "Ctrl+Alt+Del" else None)
    hotkey.set_value("Ctrl+Alt+K")
    hotkey.value_edited.connect(print)      # nach Aufnahme, Vorschlag oder Löschen

Bedienung: ● nimmt auf (Feld wird hervorgehoben, Esc bricht ab), ✦ schlägt eine
Kombination ohne bekannten Konflikt vor, ✕ löscht (nur bei ``optional``). Alle Knöpfe
haben Tooltips und zugängliche Namen und sind per Tastatur erreichbar.

Es wird **keine** globale Tastenkombination registriert. „Kein bekannter Konflikt“ ist
ausdrücklich keine Garantie für systemweite Verfügbarkeit. Werte haben die portable
Schreibweise von Qt (``Ctrl+Alt+K``). Optionen (``configure``): ``optional``,
``require_modifier``, ``suggestions``, ``conflict_policy`` (``error``/``warn``).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QKeyCombination, QObject, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFocusEvent, QGuiApplication, QIcon, QKeyEvent, QKeySequence, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton, QVBoxLayout, QWidget

__all__ = ["HotkeyEditor", "normalize", "has_modifier"]

ConflictChecker = Callable[[str], "str | None"]

_MODIFIER_KEYS = {
    Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr,
    Qt.Key.Key_CapsLock, Qt.Key.Key_NumLock, Qt.Key.Key_ScrollLock, Qt.Key.Key_unknown,
}  # fmt: skip

_DEFAULT_SUGGESTIONS = [
    f"{modifiers}+{key}"
    for modifiers in ("Ctrl+Alt", "Ctrl+Shift", "Alt+Shift", "Ctrl+Alt+Shift")
    for key in ("Space", "F9", "F10", "F11", "R", "T", "K", "D", "H", "1")  # ohne AltGr-Zeichen
] + ["F9", "F10", "F8", "F7"]

_ICONS = {
    "record": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2" fill="none" '
    'stroke="currentColor" stroke-width="1.3"/><circle cx="8" cy="8" r="3.4" fill="#d93025"/></svg>',
    "stop": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2" fill="none" '
    'stroke="currentColor" stroke-width="1.3"/><rect x="5.3" y="5.3" width="5.4" height="5.4" rx="0.8" '
    'fill="currentColor"/></svg>',
    "suggest": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M8 1.5l1.5 4.2 4.3 1.5-4.3 1.5L8 '
    '12.9 6.5 8.7 2.2 7.2l4.3-1.5z" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>'
    '<path d="M13 11.2l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6z" fill="currentColor"/></svg>',
    "clear": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round"/></svg>',
}


def normalize(sequence: str) -> str:
    """Kanonische Schreibweise einer einzelnen Tastenkombination; ``ValueError`` wenn ungültig."""
    parsed = QKeySequence.fromString(sequence, QKeySequence.SequenceFormat.PortableText)
    text = parsed.toString(QKeySequence.SequenceFormat.PortableText)
    if parsed.count() != 1 or not text or parsed[0].key() in (Qt.Key.Key_unknown, Qt.Key(0)):
        raise ValueError(f"„{sequence}“ ist keine gültige Tastenkombination")
    return text


def has_modifier(sequence: str) -> bool:
    """Enthält die Kombination Strg, Alt oder Win (Umschalt allein zählt nicht)?"""
    modifiers = QKeySequence(sequence)[0].keyboardModifiers()
    strong = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier
    return bool(modifiers & strong)


def _is_function_key(sequence: str) -> bool:
    return Qt.Key.Key_F1 <= QKeySequence(sequence)[0].key() <= Qt.Key.Key_F35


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


class _CaptureField(QLineEdit):
    """Schreibgeschütztes Feld, das im Aufnahmemodus Tasten entgegennimmt."""

    captured = Signal(str)
    preview = Signal(str)
    cancelled = Signal()
    capturing = False

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMinimumWidth(80)

    def event(self, event: QEvent) -> bool:
        if self.capturing:
            if event.type() == QEvent.Type.ShortcutOverride:
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyPress:  # auch Tab, das sonst den Fokus wechselt
                self.keyPressEvent(event)
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self.capturing:
            super().keyPressEvent(event)
            return
        event.accept()
        if event.isAutoRepeat():
            return
        key = event.key()
        modifiers = event.modifiers()
        if key == Qt.Key.Key_Escape and modifiers == Qt.KeyboardModifier.NoModifier:
            self.cancelled.emit()
            return
        if key in _MODIFIER_KEYS:
            names = [
                name
                for name, flag, own in (
                    ("Ctrl", Qt.KeyboardModifier.ControlModifier, Qt.Key.Key_Control),
                    ("Alt", Qt.KeyboardModifier.AltModifier, Qt.Key.Key_Alt),
                    ("Shift", Qt.KeyboardModifier.ShiftModifier, Qt.Key.Key_Shift),
                    ("Meta", Qt.KeyboardModifier.MetaModifier, Qt.Key.Key_Meta),
                )
                # Je nach Plattform enthält das Ereignis die gerade gedrückte Taste selbst noch nicht.
                if modifiers & flag or key == own
            ]
            self.preview.emit("+".join(names) + "+ …" if names else "…")
            return
        # Umschaltzeichen (Shift+1 → „!“) auf die eigentliche Taste zurückführen.
        native = event.nativeVirtualKey()
        if sys.platform == "win32" and (0x30 <= native <= 0x39 or 0x41 <= native <= 0x5A):
            key = native
        if key == Qt.Key.Key_Backtab:
            key = Qt.Key.Key_Tab
        modifiers &= ~Qt.KeyboardModifier.GroupSwitchModifier
        combination = QKeyCombination(modifiers, Qt.Key(key))
        self.captured.emit(QKeySequence(combination).toString(QKeySequence.SequenceFormat.PortableText))

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self.capturing:
            self.cancelled.emit()


class HotkeyEditor(_ValueWidget):
    """Nimmt eine Tastenkombination direkt auf.

    ``set_known_conflicts`` und ``add_conflict_checker`` binden bekannte Belegungen der
    Anwendung an; der Vorschlag nennt nur Kombinationen ohne bekannten Konflikt.
    """

    OPTIONS = ("optional", "require_modifier", "suggestions", "conflict_policy")

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        require_modifier: bool = True,
        suggestions: Iterable[str] = (),
        conflict_policy: str = "error",
    ) -> None:
        super().__init__(parent)
        self._sequence: str | None = None
        self._require_modifier = require_modifier
        self._suggestions: list[str] = []
        self._suggestion_index = 0
        self._conflict_policy = "error"
        self._known: dict[str, str] = {}
        self._checkers: list[ConflictChecker] = []
        self._error = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        bar = QHBoxLayout()
        bar.setSpacing(2)
        self._field = _CaptureField(self)
        self._field.captured.connect(self._on_captured)
        self._field.preview.connect(self._field.setText)
        self._field.cancelled.connect(self.stop_capture)
        self._field.setAccessibleName("Tastenkombination")
        bar.addWidget(self._field, 1)
        self._record = self._tool_button(checkable=True)
        self._record.clicked.connect(self._on_record)
        self._suggest = self._tool_button()
        self._suggest.clicked.connect(lambda: self.suggest())
        self._clear = self._tool_button()
        self._clear.clicked.connect(self._on_clear)
        for button, text in (
            (self._suggest, "Kombination ohne bekannten Konflikt vorschlagen (keine systemweite Garantie)"),
            (self._clear, "Belegung löschen"),
        ):
            button.setToolTip(text)
            button.setAccessibleName(text.split(" (")[0])
        for button in (self._record, self._suggest, self._clear):
            bar.addWidget(button)
        layout.addLayout(bar)
        self._status = _StatusText(self)
        self._status.hide()
        layout.addWidget(self._status)
        self.setFocusProxy(self._record)
        _SchemeFollower(self, lambda: self._set_capture_look(self.is_capturing()))
        self.configure(suggestions=suggestions, conflict_policy=conflict_policy)
        self._set_capture_look(False)

    def _tool_button(self, *, checkable: bool = False) -> QToolButton:
        button = QToolButton(self)
        button.setCheckable(checkable)
        button.setAutoRaise(True)
        button.setIconSize(QSize(16, 16))
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return button

    # -- Optionen -----------------------------------------------------------------------
    def _set_option(self, key: str, value: Any) -> None:
        if key == "suggestions":
            value = [normalize(s) for s in value] or [normalize(s) for s in _DEFAULT_SUGGESTIONS]
        if key == "conflict_policy" and value not in ("error", "warn"):
            raise ValueError("conflict_policy: 'error' oder 'warn' erwartet")
        if key == "require_modifier":
            value = bool(value)
        super()._set_option(key, value)

    def _apply_options(self) -> None:
        self._refresh()

    def _update_icons(self) -> None:
        self._record.setIcon(_svg_icon(_ICONS["stop" if self.is_capturing() else "record"], self))
        self._suggest.setIcon(_svg_icon(_ICONS["suggest"], self))
        self._clear.setIcon(_svg_icon(_ICONS["clear"], self))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "_clear"):
            self._update_icons()
            self._set_capture_look(self.is_capturing())

    # -- Konflikte ---------------------------------------------------------------------
    def set_known_conflicts(self, known: Mapping[str, str]) -> None:
        """Bekannte Belegungen: Kombination → Beschreibung."""
        self._known = {}
        for sequence, owner in known.items():
            try:
                self._known[normalize(sequence).casefold()] = owner
            except ValueError:
                self._known[sequence.casefold()] = owner
        self._refresh_status()

    def add_conflict_checker(self, checker: ConflictChecker) -> None:
        """Zusätzliche Prüfung der Anwendung; liefert eine Beschreibung oder ``None``."""
        self._checkers.append(checker)
        self._refresh_status()

    def conflict(self, sequence: str | None = None) -> str | None:
        """Beschreibung der bekannten Belegung (oder ``None``)."""
        sequence = self._sequence if sequence is None else sequence
        if not sequence:
            return None
        if owner := self._known.get(normalize(sequence).casefold()):
            return owner
        for checker in self._checkers:
            if owner := checker(sequence):
                return owner
        return None

    # -- Wert ------------------------------------------------------------------------------
    def value(self) -> str | None:
        return self._sequence

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ValueError("Tastenkombination als Text erwartet")
        self._sequence = normalize(value) if value else None
        self._error = ""
        self._stop_capture()
        self._refresh()

    def _apply_read_only(self, read_only: bool) -> None:
        self.stop_capture()
        for button in (self._record, self._suggest):
            button.setEnabled(not read_only)
        self._refresh()

    def input_error(self) -> str:
        return self._error

    # -- Aufnahme -----------------------------------------------------------------------------
    def is_capturing(self) -> bool:
        return self._field.capturing

    def start_capture(self) -> None:
        """Wartet auf die nächste Tastenkombination (Esc oder Fokusverlust bricht ab)."""
        if self._read_only:
            return
        self._field.capturing = True
        self._record.setChecked(True)
        self._field.setText("Tasten drücken … (Esc bricht ab)")
        self._set_capture_look(True)
        self._field.setFocus(Qt.FocusReason.OtherFocusReason)
        self._refresh_status()

    def stop_capture(self) -> None:
        self._stop_capture()
        self._refresh()

    def _stop_capture(self) -> None:
        self._field.capturing = False
        self._record.setChecked(False)
        self._set_capture_look(False)

    def _set_capture_look(self, capturing: bool) -> None:
        text = "Aufnahme abbrechen (Esc)" if capturing else "Tastenkombination aufnehmen"
        self._record.setToolTip(text)
        self._record.setAccessibleName(text)
        if capturing:
            accent = self.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight).name()
            sheet = f"QLineEdit {{ border: 2px solid {accent}; border-radius: 3px; padding: 1px 3px; }}"
        else:
            sheet = ""
        if self._field.styleSheet() != sheet:
            self._field.setStyleSheet(sheet)
        self._update_icons()

    def _on_record(self, checked: bool) -> None:
        if checked:
            self.start_capture()
        else:
            self.stop_capture()

    def _on_captured(self, sequence: str) -> None:
        try:
            sequence = normalize(sequence)
        except ValueError:
            return
        if self._require_modifier and not has_modifier(sequence) and not _is_function_key(sequence):
            self._field.setText(f"{sequence} – bitte mit Strg, Alt oder Win kombinieren")
            self._status.show_message("Einzelne Tasten sind nicht zulässig (außer Funktionstasten).", "warning")
            self._status.show()
            return
        self._stop_capture()
        self._take(sequence)
        self._record.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_clear(self) -> None:
        self.stop_capture()
        if self._optional and self._sequence is not None and not self._read_only:
            self._take(None)

    def suggest(self) -> str | None:
        """Übernimmt den nächsten Vorschlag ohne bekannten Konflikt (als Benutzeraktion)."""
        self.stop_capture()
        if self._read_only:
            return None
        for _ in range(len(self._suggestions)):
            candidate = self._suggestions[self._suggestion_index % len(self._suggestions)]
            self._suggestion_index += 1
            if candidate != self._sequence and self.conflict(candidate) is None:
                self._take(candidate)
                return candidate
        self._status.show_message("Kein Vorschlag ohne bekannten Konflikt gefunden.", "warning")
        self._status.show()
        return None

    def _take(self, sequence: str | None) -> None:
        changed = sequence != self._sequence
        self._sequence = sequence
        self._refresh()
        if changed:
            self._user_changed()

    # -- Darstellung ---------------------------------------------------------------------------
    def _refresh(self) -> None:
        if not self._field.capturing:
            native = QKeySequence(self._sequence).toString(QKeySequence.SequenceFormat.NativeText) if self._sequence else ""
            self._field.setText(native)
            self._field.setPlaceholderText("Nicht belegt")
        self._clear.setVisible(self._optional)
        self._clear.setEnabled(not self._read_only and self._sequence is not None)
        self._refresh_status()

    def _refresh_status(self) -> None:
        owner = self.conflict()
        if self._field.capturing:
            self._status.show_message("Aufnahme läuft – gewünschte Tastenkombination drücken", "busy")
        elif owner:
            role = "error" if self._conflict_policy == "error" else "warning"
            self._status.show_message(f"Konflikt: bereits belegt durch „{owner}“", role)
        elif self._sequence and not self._read_only:
            self._status.show_message("Kein bekannter Konflikt (keine systemweite Garantie)", "plain")
        else:
            self._status.show_message("")
        self._status.setVisible(bool(self._status.text()))


def _demo() -> None:  # pragma: no cover – python hotkey_editor.py
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    hotkey = HotkeyEditor()
    hotkey.configure(optional=True)
    hotkey.set_known_conflicts({"Ctrl+Alt+Space": "Andere Funktion"})
    hotkey.set_value("Ctrl+Alt+K")
    hotkey.value_edited.connect(print)
    hotkey.resize(360, 60)
    hotkey.show()
    app.exec()


if __name__ == "__main__":
    _demo()
