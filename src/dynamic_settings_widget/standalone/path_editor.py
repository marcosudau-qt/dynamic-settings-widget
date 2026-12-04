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

"""PathEditor – Pfadeingabe mit Auswahlknopf für Datei, Speicherort oder Ordner und optionaler Prüfung.

Autarke Einzeldatei: benötigt nur Python ≥ 3.11 und PySide6 (Essentials).

Beispiel::

    from path_editor import PathEditor

    log_dir = PathEditor(mode="directory", placeholder="Protokollordner")
    log_dir.configure(check="require")          # Ordner muss existieren, sonst input_error()
    log_dir.value_edited.connect(print)

    export = PathEditor(mode="save", filter="CSV (*.csv)")
    export.configure(check="warn", start_dir="C:/Daten")   # nur Hinweis, blockiert nichts

Modi: ``open`` (vorhandene Datei), ``save`` (neue oder vorhandene Datei in einem
vorhandenen Ordner), ``directory`` (Ordner). Der Knopf zeigt je Modus ein eigenes Symbol.
Die manuelle Eingabe bleibt immer möglich. Abbrechen im Dialog ändert nichts.

Prüfung (``check``): ``none`` (Standard), ``warn`` (Hinweis), ``require`` (``input_error()``
meldet das Problem). Geprüft werden nur lokale absolute Pfade: Netzwerkpfade
(``\\\\server\\…``, verbundene Netzlaufwerke), URLs und relative Pfade werden bewusst nicht
angefasst. Wechselmedien und unbekannte Laufwerke werden außerhalb des GUI-Threads geprüft.
Das Widget liest weder Dateiinhalte noch legt es Dateien an.

Optionen (``configure``): ``optional``, ``mode``, ``filter``, ``placeholder``, ``start_dir``, ``check``.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QToolButton, QVBoxLayout, QWidget

__all__ = ["PathEditor", "check_path"]

_ICONS = {
    "open": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 1.5h6l3 3v10h-9z" fill="none" '
    'stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M9.5 1.5v3h3" fill="none" '
    'stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M5.5 8.5h5M5.5 11h5" '
    'stroke="currentColor" stroke-width="1.2"/></svg>',
    "save": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 1.5h6l3 3v10h-9z" fill="none" '
    'stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M8 6v6M5.6 9.8 8 12.2l2.4-2.4" '
    'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "directory": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1.5 3.5h4.2l1.5 1.5h7.3v8.5h-13z" '
    'fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M1.5 6.5h13" '
    'stroke="currentColor" stroke-width="1.1"/></svg>',
}
_TITLES = {"open": "Datei auswählen", "save": "Speicherort wählen", "directory": "Ordner auswählen"}
_URL = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+://")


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


# -- Pfadprüfung (ohne Qt, auch einzeln nutzbar) ------------------------------------------
def _drive_type(path: str) -> int:
    """Windows-Laufwerkstyp (2 Wechselmedium, 3 Festplatte, 4 Netzwerk, 5 CD, 6 RAM); sonst 3."""
    if sys.platform != "win32":
        return 3
    import ctypes  # Standardbibliothek; nur unter Windows benötigt

    drive = os.path.splitdrive(path)[0]
    if not drive:
        return 3
    return int(ctypes.windll.kernel32.GetDriveTypeW(drive + "\\"))


def _classify(path: str) -> str:
    """``remote``, ``relative``, ``slow`` (außerhalb des GUI-Threads prüfen) oder ``local``."""
    if path.startswith(("\\\\", "//")) or _URL.match(path):
        return "remote"
    if not os.path.isabs(path):
        return "relative"
    kind = _drive_type(path)
    if kind == 4:
        return "remote"
    return "local" if kind in (3, 6) else "slow"


def check_path(path: str, mode: str) -> tuple[str, str]:
    """Prüft einen lokalen Pfad für ``mode`` und liefert ``(ergebnis, text)``.

    ``ergebnis``: ``ok``, ``problem``, ``skipped``. Es wird nichts angelegt oder geöffnet.
    """
    kind = _classify(path)
    if kind == "remote":
        return "skipped", "Netzwerk- oder Remote-Pfad – wird nicht lokal geprüft"
    if kind == "relative":
        return "skipped", "Relativer Pfad – wird nicht geprüft"
    if mode == "directory":
        if os.path.isdir(path):
            return "ok", "Ordner vorhanden"
        return "problem", "Das ist eine Datei, kein Ordner" if os.path.exists(path) else "Ordner nicht gefunden"
    if mode == "open":
        if os.path.isfile(path):
            return "ok", "Datei vorhanden"
        return "problem", "Das ist ein Ordner, keine Datei" if os.path.isdir(path) else "Datei nicht gefunden"
    # save: neue Datei in vorhandenem Ordner oder vorhandene Datei (wird beim Speichern ersetzt)
    if os.path.isdir(path):
        return "problem", "Das ist ein Ordner – bitte einen Dateinamen angeben"
    if os.path.isfile(path):
        return "ok", "Datei vorhanden – wird beim Speichern ersetzt"
    parent = os.path.dirname(path.rstrip("\\/")) or path
    if os.path.isdir(parent):
        return "ok", "Neue Datei im vorhandenen Ordner"
    return "problem", "Zielordner existiert nicht"


class _CheckRelay(QObject):
    """Bringt Ergebnisse aus dem Prüf-Thread in den GUI-Thread (Qt-Warteschlange)."""

    done = Signal(int, str, str)


class PathEditor(_ValueWidget):
    """Pfadeingabe mit Auswahldialog und optionaler lokaler Prüfung."""

    OPTIONS = ("optional", "mode", "filter", "placeholder", "start_dir", "check")
    #: Rückmeldung bei erfolgreicher Prüfung anzeigen
    SHOW_OK = True

    def __init__(
        self, parent: QWidget | None = None, *, mode: str = "open", filter: str = "", placeholder: str = ""
    ) -> None:
        super().__init__(parent)
        if mode not in _TITLES:
            raise ValueError(f"Unbekannter Modus {mode!r}")
        self._mode = mode
        self._filter = filter
        self._placeholder = placeholder
        self._start_dir = ""
        self._check = "none"
        self._null = False
        self._generation = 0
        self._result: tuple[str, str] = ("", "")
        self._pending = False
        self._relay = _CheckRelay(self)
        self._relay.done.connect(self._on_checked)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(4)
        self._edit = QLineEdit(self)
        self._edit.setMinimumWidth(80)
        self._edit.setClearButtonEnabled(False)
        self._edit.textEdited.connect(self._on_text)
        row.addWidget(self._edit, 1)
        self._button = QToolButton(self)
        self._button.clicked.connect(self._browse)
        row.addWidget(self._button)
        layout.addLayout(row)
        self._status = _StatusText(self)
        self._status.hide()
        layout.addWidget(self._status)
        self.setFocusProxy(self._edit)
        _SchemeFollower(self, self._update_icon)
        self._apply_options()

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    @property
    def browse_button(self) -> QToolButton:
        return self._button

    # -- Optionen -----------------------------------------------------------------------
    def _set_option(self, key: str, value: Any) -> None:
        if key == "mode" and value not in _TITLES:
            raise ValueError(f"Unbekannter Modus {value!r}")
        if key == "check" and value not in ("none", "warn", "require"):
            raise ValueError("check: 'none', 'warn' oder 'require' erwartet")
        if key in ("filter", "placeholder", "start_dir"):
            value = "" if value is None else str(value)
        super()._set_option(key, value)

    def _apply_options(self) -> None:
        title = _TITLES[self._mode]
        self._button.setToolTip(f"{title} …")
        self._button.setAccessibleName(title)
        self._edit.setPlaceholderText(self._placeholder)
        self._update_icon()
        self._start_check()

    def _update_icon(self) -> None:
        self._button.setIcon(_svg_icon(_ICONS[self._mode], self))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "_button"):
            self._update_icon()

    # -- Dialog -----------------------------------------------------------------------------
    def choose(self) -> str:
        """Öffnet den Auswahldialog und liefert den Pfad (leer bei Abbruch)."""
        title = _TITLES[self._mode]
        start = self._edit.text() or self._start_dir
        if self._mode == "directory":
            return QFileDialog.getExistingDirectory(self, title, start)
        if self._mode == "save":
            return QFileDialog.getSaveFileName(self, title, start, self._filter)[0]
        return QFileDialog.getOpenFileName(self, title, start, self._filter)[0]

    def _browse(self) -> None:
        if self._read_only:
            return
        visible = self.isVisible()
        path = self.choose()
        if path and not self._read_only and (not visible or self.isVisible()):
            self._edit.setText(path)
            self._on_text()

    # -- Wert ----------------------------------------------------------------------------
    def _on_text(self, *_: Any) -> None:
        self._null = False
        self._start_check()
        self._user_changed()

    def value(self) -> str | None:
        text = self._edit.text()
        if not text and (self._null or self._optional):
            return None
        return text

    def _apply_value(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ValueError("Pfad als Text erwartet")
        self._null = value is None
        if self._edit.text() != (value or ""):
            self._edit.setText(value or "")
        self._start_check()

    def _apply_read_only(self, read_only: bool) -> None:
        self._edit.setReadOnly(read_only)
        self._button.setEnabled(not read_only)
        if read_only:
            self.cancel_activity()
        elif self.isVisible() and self._pending:
            self._start_check()

    def cancel_activity(self) -> None:
        """Macht eine ausstehende Pfadprüfung ungültig, bis der Editor wieder sichtbar ist."""
        if self._pending:
            self._generation += 1

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.cancel_activity()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending and not self._read_only:
            self._start_check()

    # -- Prüfung ---------------------------------------------------------------------------
    def check_result(self) -> tuple[str, str]:
        """Letztes Prüfergebnis ``(ergebnis, text)``; ``("pending", …)`` während der Prüfung."""
        return ("pending", "Wird geprüft …") if self._pending else self._result

    def is_checking(self) -> bool:
        return self._pending

    def input_error(self) -> str:
        if self._check != "require":
            return ""
        if self._pending:
            return "Pfad wird noch geprüft"
        outcome, text = self._result
        return text if outcome == "problem" else ""

    def _start_check(self) -> None:
        self._generation += 1
        path = self._edit.text().strip()
        if self._check == "none" or not path:
            self._pending = False
            self._result = ("", "")
            self._show_result()
            return
        kind = _classify(path)
        if kind == "slow":
            self._pending = True
            self._show_result()
            generation, mode = self._generation, self._mode
            threading.Thread(target=self._check_in_thread, args=(generation, path, mode), daemon=True).start()
            return
        self._pending = False
        self._result = check_path(path, self._mode)
        self._show_result()

    def _check_in_thread(self, generation: int, path: str, mode: str) -> None:
        try:
            outcome, text = check_path(path, mode)
        except OSError as exc:  # pragma: no cover – Laufwerksfehler
            outcome, text = "problem", f"Nicht prüfbar: {exc.strerror or exc}"
        try:
            self._relay.done.emit(generation, outcome, text)
        except RuntimeError:  # Widget inzwischen gelöscht
            pass

    def _on_checked(self, generation: int, outcome: str, text: str) -> None:
        if generation != self._generation:
            return  # Ergebnis gehört zu einer älteren Eingabe
        self._pending = False
        self._result = (outcome, text)
        self._show_result()
        self._check_error()

    def _show_result(self) -> None:
        if self._pending:
            self._status.show_message("Wird geprüft …", "busy")
        else:
            outcome, text = self._result
            role = {"ok": "success", "skipped": "info", "problem": "error" if self._check == "require" else "warning"}.get(outcome, "plain")
            if outcome == "ok" and not self.SHOW_OK:
                text = ""
            self._status.show_message(text, role)
        self._status.setVisible(bool(self._status.text()))


def _demo() -> None:  # pragma: no cover – python path_editor.py
    from PySide6.QtWidgets import QApplication, QFormLayout

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    form = QFormLayout(host)
    editors = (
        ("Datei öffnen (warn)", PathEditor(mode="open", filter="Text (*.txt);;Alle Dateien (*)")),
        ("Speichern unter (require)", PathEditor(mode="save")),
        ("Ordner (require)", PathEditor(mode="directory")),
    )
    editors[0][1].configure(check="warn")
    editors[1][1].configure(check="require")
    editors[2][1].configure(check="require")
    for label, editor in editors:
        editor.value_edited.connect(lambda v, n=label, e=editor: print(n, v, e.input_error()))
        form.addRow(label, editor)
    host.resize(560, 200)
    host.show()
    app.exec()


if __name__ == "__main__":
    _demo()
