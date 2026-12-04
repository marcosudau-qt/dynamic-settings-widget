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

"""Autarke Sound-Auswahl und lokale Vorschau (Standardbibliothek und PySide6).

Relative Quellen beziehen sich auf den übergebenen absoluten resource_root,
sonst auf den Ordner dieser kopierten Datei. Die Auswahl funktioniert mit
PySide6-Essentials. Wiedergabe benötigt zusätzlich QtMultimedia.
"""

from __future__ import annotations

import os
import re
import stat
import threading
from collections import Counter
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue
from typing import Any

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPalette, QPixmap
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QToolButton, QWidget

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
except (ImportError, OSError):
    QAudioOutput = QMediaPlayer = None

__all__ = ["SoundSelectionWidget"]

_UNSELECTED = object()
_FILTER = re.compile(r"\.?[^\s./\\:\x00]+")
_NO_AUDIO = "Vorschau benötigt QtMultimedia (PySide6-Addons)."
_DEFAULTS = {
    "bundled_path": None, "resource_root": None, "additional_paths": (), "env_variable": None,
    "auto_play": False, "show_play_button": True, "allow_none": True, "recursive": True,
    "volume": 0.8, "extensions": (".wav", ".mp3", ".ogg"),
}
_SOURCE_OPTIONS = ("bundled_path", "resource_root", "additional_paths", "env_variable", "recursive", "extensions")


def _option(name: str, value: Any) -> Any:
    if name in ("bundled_path", "resource_root"):
        if value is None:
            return None
        value = _path_text(value)
        if name == "resource_root" and not Path(value).is_absolute():
            raise ValueError("resource_root muss ein absoluter Pfad sein")
    elif name == "env_variable":
        if value is not None and (not isinstance(value, str) or not value.strip() or "=" in value or "\0" in value):
            raise ValueError("env_variable erwartet einen Umgebungsvariablennamen")
    elif name == "additional_paths":
        if not isinstance(value, (list, tuple)):
            raise ValueError("additional_paths erwartet eine Liste von Pfaden")
        value = tuple(_path_text(path) for path in value)
    elif name == "extensions":
        if not isinstance(value, (list, tuple)) or not value or not all(
            isinstance(ext, str) and _FILTER.fullmatch(ext) for ext in value
        ):
            raise ValueError("extensions erwartet eine nicht leere Liste von Dateiendungen")
        value = tuple("." + ext.lstrip(".").casefold() for ext in value)
    elif name == "volume":
        if type(value) not in (int, float) or not 0 <= value <= 1:
            raise ValueError("volume muss zwischen 0 und 1 liegen")
        value = float(value)
    elif type(value) is not bool:
        raise ValueError(f"{name} erwartet true/false")
    return value


def _path_text(value: Any) -> str:
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Ein nicht leerer Pfad wird erwartet")
    return value


def _source_path(value: str, root: Path | None) -> Path | None:
    path = Path(value)
    if path.is_absolute():
        return path
    # Auch laufwerksrelative Pfade (C:ordner, \ordner) würden unter Windows vom CWD abhängen.
    return root / path if root is not None and not path.anchor else None


def _environment_paths(name: str | None) -> list[str]:
    paths = []
    for part in os.environ.get(name, "").split(os.pathsep) if name else ():
        part = part.strip()
        if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
            part = part[1:-1]
        if part.strip():
            paths.append(part)
    return paths


def _reference_key(value: str) -> str:
    if value.startswith("external:"):
        path = Path(value.removeprefix("external:"))
        if path.is_absolute():
            return "external:" + os.path.normcase(os.path.normpath(path))
    return value


def _valid_reference(value: str) -> bool:
    scheme, _, path = value.partition(":")
    if not path or "\0" in path:
        return False
    if scheme == "bundled":
        return not (":" in path or "\\" in path or set(path.split("/")) & {"", ".", ".."})
    return scheme == "external" and Path(path).is_absolute()


def _preview_icon(palette: QPalette, stop: bool, scale: float) -> QIcon:
    shape = QPainterPath()
    if stop:
        shape.addRect(3.0, 3.0, 10.0, 10.0)
    else:
        shape.moveTo(4.0, 2.0)
        shape.lineTo(13.0, 8.0)
        shape.lineTo(4.0, 14.0)
        shape.closeSubpath()
    icon = QIcon()
    for group, mode in ((QPalette.ColorGroup.Active, QIcon.Mode.Normal),
                        (QPalette.ColorGroup.Disabled, QIcon.Mode.Disabled)):
        pixmap = QPixmap(round(16 * scale), round(16 * scale))
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(shape, palette.color(group, QPalette.ColorRole.ButtonText))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


@dataclass(frozen=True)
class _Sound:
    reference: str
    path: Path
    source: Path
    root: Path


@dataclass(frozen=True)
class _Catalog:
    rows: tuple[tuple[str, _Sound], ...]
    indices: dict[str, int]
    unavailable: int = 0

    def index(self, value: object) -> int | None:
        return self.indices.get(_reference_key(value)) if isinstance(value, str) else None


_EMPTY = _Catalog((), {})


def _walk(root: Path, recursive: bool, extensions: tuple[str, ...], cancelled: threading.Event):
    pending = [root]
    while pending and not cancelled.is_set():
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if cancelled.is_set():
                        return
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if recursive and not (
                                getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                                & stat.FILE_ATTRIBUTE_REPARSE_POINT
                            ):
                                pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.casefold() in extensions:
                            yield Path(entry.path)
                    except OSError:
                        yield None
        except OSError:
            yield None


def _scan(options: dict[str, Any], cancelled: threading.Event) -> _Catalog:
    root = Path(options["resource_root"]) if options["resource_root"] else None
    sources = [(False, path) for path in (*options["additional_paths"], *_environment_paths(options["env_variable"]))]
    if options["bundled_path"] is not None:
        sources.insert(0, (True, options["bundled_path"]))
    sounds: dict[Path, _Sound] = {}
    scanned: set[Path] = set()
    unavailable = 0
    for bundled, raw in sources:
        if cancelled.is_set():
            return _EMPTY
        source = _source_path(raw, root)
        if source is None:
            unavailable += 1
            continue
        try:
            directory = source.resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            unavailable += 1
            continue
        if options["recursive"] and directory.parent == directory:
            unavailable += 1
            continue
        if directory in scanned:
            continue
        scanned.add(directory)
        for path in _walk(directory, options["recursive"], options["extensions"], cancelled):
            if path is None:
                unavailable += 1
                continue
            try:
                actual = path.resolve(strict=True)
            except (OSError, ValueError, RuntimeError):
                unavailable += 1
                continue
            if actual != path or not actual.is_relative_to(directory):
                continue
            if bundled:
                relative = path.relative_to(directory).as_posix()
                if ":" in relative or "\\" in relative:
                    continue
                reference = f"bundled:{relative}"
            else:
                reference = f"external:{actual.as_posix()}"
            sounds.setdefault(actual, _Sound(reference, path, source, directory))
    ordered = sorted(sounds.values(), key=lambda s: (s.path.stem.casefold(), s.reference.casefold(), s.reference))
    counts = Counter(sound.path.stem.casefold() for sound in ordered)
    rows = tuple(
        (sound.path.stem if counts[sound.path.stem.casefold()] == 1 else
         f"{sound.path.stem} — {sound.reference}", sound)
        for sound in ordered
    )
    return _Catalog(rows, {_reference_key(sound.reference): i for i, (_, sound) in enumerate(rows)}, unavailable)


def _preview_path(sound: _Sound) -> Path | None:
    """Erneute Prüfung außerhalb des GUI-Threads, falls sich ein Pfad inzwischen geändert hat."""
    try:
        if (sound.source.resolve(strict=True) == sound.root
                and sound.path.resolve(strict=True) == sound.path
                and sound.path.is_file()):
            return sound.path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


# Maximal zwei Dateisystemabfragen, auch wenn mehrere Editoren gleichzeitig aufgebaut werden.
# Daemon-Threads enthalten keine Qt-Objekte und halten den Prozess bei blockiertem I/O nicht offen.
_JOBS: SimpleQueue = SimpleQueue()
_workers_started = False


def _worker() -> None:
    while True:
        future, function, args = _JOBS.get()
        if future.set_running_or_notify_cancel():
            try:
                future.set_result(function(*args))
            except Exception as exc:
                future.set_exception(exc)
        del future, function, args


def _submit(function, *args) -> Future:
    global _workers_started
    if not _workers_started:
        _workers_started = True  # Aufruf ausschließlich aus dem Qt-GUI-Thread
        for index in range(2):
            threading.Thread(target=_worker, name=f"sound-files-{index}", daemon=True).start()
    future = Future()
    _JOBS.put((future, function, args))
    return future


class _SoundModel(QAbstractListModel):
    """Modell-Reset in konstanter Zeit, keine einzelnen Qt-Items pro Audiodatei."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.catalog = _EMPTY
        self.header: list[tuple[str, str | None]] = []

    def reset(self, catalog: _Catalog, header: list[tuple[str, str | None]]) -> None:
        self.beginResetModel()
        self.catalog, self.header = catalog, header
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.header) + len(self.catalog.rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        row = index.row()
        if not index.isValid() or not 0 <= row < self.rowCount():
            return None
        if row < len(self.header):
            label, reference = self.header[row]
        else:
            label, sound = self.catalog.rows[row - len(self.header)]
            reference = sound.reference
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return label
        if role in (Qt.ItemDataRole.UserRole, Qt.ItemDataRole.ToolTipRole):
            return reference
        return None


class SoundSelectionWidget(QWidget):
    """Wählt eine lokale Soundreferenz und spielt sie auf ausdrückliche Anforderung vor.

    Konstruktoroptionen und configure(): bundled_path, resource_root, additional_paths,
    env_variable, auto_play, show_play_button, allow_none (Alias optional), recursive,
    volume und extensions. value_edited wird nur nach geänderter Benutzerauswahl gesendet.
    """

    value_changed = Signal(object)
    value_edited = Signal(object)
    input_error_changed = Signal(str)
    _default_root = Path(__file__).parent
    _initial_value = None

    def __init__(self, parent: QWidget | None = None, **options: Any) -> None:
        super().__init__(parent)
        self._options = {**_DEFAULTS, "resource_root": self._default_root}
        self._current: object = self._initial_value
        self._read_only = False
        self._closed = False
        self._catalog = _EMPTY
        self._catalog_error = ""
        self._last_error = ""
        self._play_error = ""
        self._scan_job: Future | None = None
        self._scan_cancel = threading.Event()
        self._cancel_on_destroy = [self._scan_cancel]
        self._preview_job: Future | None = None
        self._player = None
        self._starting = False

        self.combo_box = QComboBox(self)
        self.combo_box.setAccessibleName("Soundauswahl")
        self.combo_box.setPlaceholderText("Sound auswählen")
        self.combo_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_box.setMinimumContentsLength(12)
        self.combo_box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.combo_box.installEventFilter(self)
        self._model = _SoundModel(self.combo_box)
        self.combo_box.setModel(self._model)
        self.combo_box.activated.connect(self._selected)
        self.setFocusProxy(self.combo_box)

        self.play_button = QToolButton(self)
        self.play_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.play_button.clicked.connect(self._toggle_preview)
        self._status = QLabel(self)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        self._status.setMinimumWidth(1)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(4)
        layout.setVerticalSpacing(2)
        layout.addWidget(self.combo_box, 0, 0)
        layout.addWidget(self.play_button, 0, 1)
        layout.addWidget(self._status, 1, 0, 1, 2)
        layout.setColumnStretch(0, 1)

        self._poll = QTimer(self, interval=25)
        self._poll.timeout.connect(self._completed_jobs)
        self._start_timeout = QTimer(self, interval=8000, singleShot=True)
        self._start_timeout.timeout.connect(self._preview_timeout)
        cancel_on_destroy = self._cancel_on_destroy
        self.destroyed.connect(lambda: cancel_on_destroy[0].set())
        self.configure(**options)
        if self._scan_job is None:
            self.refresh_sounds()

    def configure(self, **options: Any) -> None:
        """Ändert Optionen atomar. Quellenänderungen starten eine Hintergrundsuche."""
        if "optional" in options:
            options["allow_none"] = options.pop("optional")
        unknown = options.keys() - _DEFAULTS.keys()
        if unknown:
            raise TypeError(f"Unbekannte Soundoption(en): {', '.join(sorted(unknown))}")
        updated = {**self._options, **{key: _option(key, value) for key, value in options.items()}}
        if updated == self._options:
            return
        rescan = any(updated[key] != self._options[key] for key in _SOURCE_OPTIONS)
        self._options = updated
        if self._player is not None and self._player.audioOutput() is not None:
            self._player.audioOutput().setVolume(updated["volume"])
        if rescan:
            self.refresh_sounds()
        else:
            self._rebuild()

    def options(self) -> dict[str, Any]:
        return dict(self._options)

    def set_constraints(self, *, optional: bool) -> None:
        """Legt fest, ob die explizite Auswahl „Kein Sound“ erlaubt ist."""
        self.configure(allow_none=optional)

    def set_optional(self, optional: bool) -> None:
        self.configure(allow_none=optional)

    def is_optional(self) -> bool:
        return self._options["allow_none"]

    def value(self) -> str | None:
        return self._current if isinstance(self._current, str) else None

    def set_value(self, value: str | None) -> None:
        """Wert ohne Benutzersignal oder Vorschau setzen, auch wenn die Datei fehlt."""
        if value is not None and not isinstance(value, str):
            raise ValueError("Soundreferenz als Text oder None erwartet")
        self._set_current(value)

    def _set_current(self, value: object) -> None:
        if self._current == value:
            return
        self.stop()
        self._current = value
        self._play_error = ""
        self._rebuild()
        self.value_changed.emit(self.value())

    def _selected(self, row: int) -> None:
        if not self._editable() or self._scan_job is not None or not 0 <= row < self.combo_box.count():
            self._rebuild()
            return
        reference = self.combo_box.itemData(row)
        if reference == self._current or (reference is None and not self.is_optional()):
            return
        if reference is not None and self._catalog.index(reference) is None:
            return
        self._set_current(reference)
        self.value_edited.emit(reference)
        if self._options["auto_play"] and self._current == reference and self._editable():
            self.play()

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = bool(read_only)
        if self._read_only:
            self.stop()
        self._update_ui()

    def is_read_only(self) -> bool:
        return self._read_only

    def input_error(self) -> str:
        if self._current is None and not self.is_optional():
            return "Ein Sound ist erforderlich."
        if isinstance(self._current, str) and not _valid_reference(self._current):
            return "Ungültige Soundreferenz."
        return ""

    def commit(self) -> None:
        """Die nicht editierbare Auswahlliste übernimmt bestätigte Auswahlen sofort."""

    def refresh_sounds(self) -> None:
        """Liest die konfigurierten Quellen erneut. Der gewählte Wert bleibt erhalten."""
        if self._closed:
            return
        self._cancel_scan()
        self.stop()
        self._play_error = self._catalog_error = ""
        self._scan_cancel = threading.Event()
        self._cancel_on_destroy[0] = self._scan_cancel
        self._scan_job = _submit(_scan, self.options(), self._scan_cancel)
        self._poll.start()
        self._rebuild()

    def _cancel_scan(self) -> None:
        self._scan_cancel.set()
        if self._scan_job is not None:
            self._scan_job.cancel()
            self._scan_job = None

    def _completed_jobs(self) -> None:
        if self._scan_job is not None and self._scan_job.done():
            job, self._scan_job = self._scan_job, None
            try:
                self._catalog = job.result()
            except Exception:
                self._catalog = _EMPTY
                self._catalog_error = "Soundkatalog konnte nicht gelesen werden."
            self._rebuild()
        if self._preview_job is not None and self._preview_job.done():
            job, self._preview_job = self._preview_job, None
            try:
                path = job.result()
            except Exception:
                path = None
            if path is None:
                self._play_error = "Sounddatei nicht verfügbar. Bitte Katalog aktualisieren."
                self._update_ui()
            elif self._editable() and self.isVisible():
                self._start_player(path)
        if self._scan_job is None and self._preview_job is None:
            self._poll.stop()

    def _rebuild(self) -> None:
        header = [("Kein Sound", None)] if self.is_optional() else []
        current = self._catalog.index(self._current)
        if current is not None:
            index = current + len(header)
        elif isinstance(self._current, str):
            index = len(header)
            text = "Suche läuft …" if self._scan_job is not None else "nicht verfügbar"
            header.append((f"{self._current} ({text})", self._current))
        else:
            index = 0 if self._current is None and header else -1
        self._model.reset(self._catalog, header)
        self.combo_box.setCurrentIndex(index)
        self._update_ui()
        error = self.input_error()
        if error != self._last_error:
            self._last_error = error
            self.input_error_changed.emit(error)

    def _editable(self) -> bool:
        return not self._closed and not self._read_only and self.isEnabled()

    def _preview_active(self) -> bool:
        return self._preview_job is not None or self._starting or (
            self._player is not None and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )

    def _update_ui(self) -> None:
        active = self._preview_active()
        self.combo_box.setEnabled(self._editable() and self._scan_job is None)
        self.play_button.setVisible(self._options["show_play_button"])
        previewable = self._scan_job is None and self._catalog.index(self._current) is not None
        self.play_button.setEnabled(self._editable() and QMediaPlayer is not None and (active or previewable))
        text = "Vorschau stoppen" if active else "Vorschau abspielen"
        self.play_button.setAccessibleName(text)
        self.play_button.setToolTip(_NO_AUDIO if QMediaPlayer is None else text)
        self.play_button.setIcon(_preview_icon(self.palette(), active, self.devicePixelRatioF()))
        issues = []
        current_issue = (self._play_error or self._catalog_error
                         or ("Soundkatalog wird geladen …" if self._scan_job is not None else self.input_error()))
        if current_issue:
            issues.append(current_issue)
        elif isinstance(self._current, str) and not previewable:
            issues.append("Der ausgewählte Sound ist im Katalog nicht verfügbar.")
        elif not self._catalog.rows:
            issues.append("Keine Sounds gefunden.")
        if self._scan_job is None and self._catalog.unavailable:
            issues.append(f"Einige Suchpfade sind nicht verfügbar ({self._catalog.unavailable}).")
        if QMediaPlayer is None and (self._options["show_play_button"] or self._options["auto_play"]):
            issues.append(_NO_AUDIO)
        self._status.setText(" ".join(issues))
        self._status.setVisible(bool(issues))

    def play(self) -> bool:
        """Fordert die Vorschau an. True bestätigt nur den Auftrag, nicht die Wiedergabe."""
        if not self._editable() or not self.isVisible() or self._scan_job is not None:
            return False
        index = self._catalog.index(self._current)
        if QMediaPlayer is None or index is None:
            return False
        if self._preview_active():
            return True
        self.stop()
        self._play_error = ""
        self._preview_job = _submit(_preview_path, self._catalog.rows[index][1])
        self._poll.start()
        self._update_ui()
        return True

    def _toggle_preview(self) -> None:
        if self._preview_active():
            self.stop()
        else:
            self.play()

    def _start_player(self, path: Path) -> None:
        try:
            player = self._player = QMediaPlayer(self)
            audio = QAudioOutput(player)
            if audio.device().isNull():
                self._fail_preview("Kein Audiogerät für die Vorschau verfügbar.")
                return
            audio.setVolume(self._options["volume"])
            player.setAudioOutput(audio)
            player.playbackStateChanged.connect(self._player_changed)
            player.mediaStatusChanged.connect(self._player_changed)
            player.errorOccurred.connect(self._player_error)
            self._starting = True
            self._start_timeout.start()
            player.setSource(QUrl.fromLocalFile(os.fspath(path)))
            if self._player is player:  # setSource kann den Fehler bereits synchron melden
                player.play()
        except (OSError, RuntimeError):
            self._fail_preview("Die Audiovorschau konnte nicht gestartet werden.")
        self._update_ui()

    def _player_changed(self, _state) -> None:
        player = self.sender()
        if player is not self._player:
            return
        status = player.mediaStatus()
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._fail_preview(player.errorString() or "Sounddatei oder Codec wird nicht unterstützt.")
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.stop()
        else:
            if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._starting = False
                self._start_timeout.stop()
            self._update_ui()

    def _player_error(self, _error, text: str) -> None:
        if self.sender() is self._player:
            self._fail_preview(text or "Sounddatei, Codec oder Audiogerät ist nicht verfügbar.")

    def _preview_timeout(self) -> None:
        self._fail_preview("Audiovorschau konnte nicht rechtzeitig gestartet werden.")

    def _fail_preview(self, message: str) -> None:
        self._play_error = message
        self.stop()

    def stop(self) -> None:
        """Bricht eine angeforderte oder laufende Vorschau ab und gibt das Audiogerät frei."""
        if self._preview_job is not None:
            self._preview_job.cancel()
            self._preview_job = None
        self._start_timeout.stop()
        self._starting = False
        player, self._player = self._player, None
        if player is not None:
            player.stop()
            player.setSource(QUrl())
            player.setAudioOutput(None)
            player.deleteLater()
        self._update_ui()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "combo_box", None) and event.type() == QEvent.Type.Wheel and not self.combo_box.hasFocus():
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if hasattr(self, "_start_timeout"):
            if event.type() == QEvent.Type.EnabledChange:
                if not self.isEnabled():
                    self.stop()
                else:
                    self._update_ui()
            elif event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
                self._update_ui()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if hasattr(self, "_start_timeout"):
            self.stop()

    def closeEvent(self, event) -> None:
        self._closed = True
        self._cancel_scan()
        self.stop()
        self._poll.stop()
        super().closeEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._closed:
            self._closed = False
            self.refresh_sounds()


if __name__ == "__main__":
    import sys

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    sounds = SoundSelectionWidget(bundled_path=sys.argv[1] if len(sys.argv) > 1 else None)
    sounds.value_edited.connect(print)
    sounds.setWindowTitle("Soundauswahl")
    sounds.show()
    sys.exit(app.exec())
