"""Dateikatalog, Qt-Signale, optionale Vorschau und Framework-Vertrag."""

from __future__ import annotations

import json
import os
import threading
from enum import IntEnum
from pathlib import Path

import jsonschema
import pytest
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QWidget

from dynamic_settings_widget import UNSET, DefinitionError, SettingsView, default_registry, load_definitions
from dynamic_settings_widget.standalone import sound_selection_widget as sound
from dynamic_settings_widget.widgets import SoundSelectionWidget as FrameworkSound

from conftest import GatedAdapter, document, param, pump, setting, wait_until
from test_definitions import PACKAGE, override


def file_at(folder, name):
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch()
    return file


def entries(widget):
    box = widget.combo_box
    return [(box.itemData(index), box.itemText(index)) for index in range(box.count())]


def ready(widget):
    wait_until(lambda: widget._scan_job is None, message="Katalogsuche nicht beendet")


def test_sources_dedup_sort_recursion_unicode_and_refresh(tmp_path, monkeypatch):
    root = tmp_path / "Host Ü"
    bundled = root / "assets"
    external = root / "extra"
    other = tmp_path / "env pfad é"
    file_at(bundled, "top.WAV")
    nested = file_at(bundled, "tief/Klang.wav")
    file_at(external, "Klang.wav")
    file_at(other, "äther.MP3")
    file_at(other, "dummy.txt")
    (root / "leer").mkdir()
    monkeypatch.setenv("SMOKE_SOUNDS", os.pathsep.join(("", '"extra"', f"'{other}'", "   ", str(bundled))))
    monkeypatch.chdir(tmp_path)
    widget = sound.SoundSelectionWidget(
        resource_root=root, bundled_path="assets", additional_paths=[external, "leer", "fehlt"],
        env_variable="SMOKE_SOUNDS",
    )
    widget.set_value("bundled:tief/Klang.wav")
    changed, edited = QSignalSpy(widget.value_changed), QSignalSpy(widget.value_edited)
    ready(widget)
    rows = entries(widget)
    assert [value for value, _ in rows] == [
        None, "bundled:tief/Klang.wav", f"external:{(external / 'Klang.wav').resolve().as_posix()}",
        "bundled:top.WAV", f"external:{(other / 'äther.MP3').resolve().as_posix()}",
    ]
    assert rows[1][1] != rows[2][1] and "Suchpfade" in widget._status.text()
    assert widget.combo_box.currentText() == rows[1][1]
    widget.refresh_sounds()
    ready(widget)
    assert entries(widget) == rows
    assert widget.value() == "bundled:tief/Klang.wav" and changed.count() == edited.count() == 0
    widget.configure(recursive=False, extensions=["WAV"])
    ready(widget)
    assert "nicht verfügbar" in widget.combo_box.currentText()
    assert widget.value() == "bundled:tief/Klang.wav" and not widget.play()
    assert widget.input_error() == ""  # Gespeicherte Referenz ist syntaktisch gültig.
    widget.configure(recursive=True)
    nested.unlink()
    widget.refresh_sounds()
    ready(widget)
    assert "nicht verfügbar" in widget.combo_box.currentText() and not widget.play_button.isEnabled()
    assert changed.count() == edited.count() == 0


def test_bundled_references_relocate_and_outside_references_never_play(tmp_path):
    a, b = tmp_path / "erstes Bundle", tmp_path / "zweites Bundle"
    for root in (a, b):
        file_at(root, "audio/tief/Grüße.wav")
    outside = file_at(tmp_path, "außerhalb.wav")
    escaped = b / "audio" / "escape.wav"
    escaped.symlink_to(outside)
    (b / "audio" / "loop").symlink_to(b / "audio", target_is_directory=True)
    widget = sound.SoundSelectionWidget(resource_root=a, bundled_path="audio")
    widget.show()
    value = "bundled:tief/Grüße.wav"
    widget.set_value(value)
    ready(widget)
    for root in (a, b):
        widget.configure(resource_root=root)
        ready(widget)
        selected = widget._catalog.rows[widget._catalog.index(value)][1]
        assert selected.path == (root / "audio/tief/Grüße.wav").resolve()
        assert widget.value() == value and "nicht verfügbar" not in widget.combo_box.currentText()
    assert [value for value, _ in entries(widget)] == [None, "bundled:tief/Grüße.wav"]
    for unresolved in (f"external:{outside.as_posix()}", "bundled:../außerhalb.wav", "bundled:/außerhalb.wav",
                       "bundled:C:/außerhalb.wav", "bundled:tief/../escape.wav", "bundled:escape.wav",
                       "https://example.invalid/audio.wav", "external:außerhalb.wav"):
        widget.set_value(unresolved)
        assert widget.value() == unresolved and not widget.play()
        assert "nicht verfügbar" in widget.combo_box.currentText()
    widget.configure(bundled_path=(a / "audio").resolve(), resource_root=None)
    ready(widget)
    assert value in dict(entries(widget))


def test_busy_scans_allow_qt_events_and_ignore_stale_results_and_close(tmp_path, monkeypatch):
    real_scan = sound._scan
    entered, release, heartbeat = threading.Event(), threading.Event(), []
    first = file_at(tmp_path, "alt/alt.wav")
    file_at(tmp_path, "neu/neu.wav")

    def blocked_scan(options, cancelled):
        if options["bundled_path"] == str(first.parent):
            entered.set()
            release.wait(10)
            return real_scan(options, threading.Event())  # absichtlich nicht kooperativ
        return real_scan(options, cancelled)

    monkeypatch.setattr(sound, "_scan", blocked_scan)
    widget = sound.SoundSelectionWidget(bundled_path=first.parent)
    widget.show()
    stale = widget._scan_job
    try:
        wait_until(entered.is_set)
        QTimer.singleShot(0, lambda: heartbeat.append(True))
        wait_until(lambda: heartbeat)
        assert not stale.done()
        widget.configure(bundled_path=tmp_path / "neu")
        ready(widget)
        assert dict(entries(widget)) == {None: "Kein Sound", "bundled:neu.wav": "neu"}
        widget.refresh_sounds()
        widget.close()
        assert widget._scan_job is None and not widget._poll.isActive()
    finally:
        release.set()
    wait_until(stale.done)
    pump()
    assert "bundled:alt.wav" not in dict(entries(widget))


class FakePlayer(QObject):
    class PlaybackState(IntEnum):
        StoppedState = 0
        PlayingState = 1

    class MediaStatus(IntEnum):
        NoMedia = 0
        EndOfMedia = 1
        InvalidMedia = 2

    playbackStateChanged = Signal(object)
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.state = self.PlaybackState.StoppedState
        self.status = self.MediaStatus.NoMedia
        self.audio = None
        self.calls = []
        self.play_called = False

    def setAudioOutput(self, audio):
        self.audio = audio

    def audioOutput(self):
        return self.audio

    def setSource(self, url):
        self.calls.append(url)

    def playbackState(self):
        return self.state

    def mediaStatus(self):
        return self.status

    def errorString(self):
        return ""

    def play(self):
        self.play_called = True  # erst Backend-Rückmeldung bestätigt den Start

    def started(self):
        self.state = self.PlaybackState.PlayingState
        self.playbackStateChanged.emit(self.state)

    def stop(self):
        self.state = self.PlaybackState.StoppedState
        self.playbackStateChanged.emit(self.state)


class FakeAudio(QObject):
    available = True

    def device(self):
        return self

    def isNull(self):
        return not self.available

    def setVolume(self, volume):
        self.volume = volume


@pytest.fixture
def backend(monkeypatch):
    players = []

    class Player(FakePlayer):
        def __init__(self, parent):
            super().__init__(parent)
            players.append(self)

    monkeypatch.setattr(sound, "QMediaPlayer", Player)
    monkeypatch.setattr(sound, "QAudioOutput", FakeAudio)
    return players


def test_qt_signals_manual_auto_stop_volume_and_late_callbacks(tmp_path, backend):
    first = file_at(tmp_path, "first.wav")
    second = file_at(tmp_path, "second.wav")
    widget = sound.SoundSelectionWidget(bundled_path=tmp_path, volume=0.27)
    changed, edited = QSignalSpy(widget.value_changed), QSignalSpy(widget.value_edited)
    widget.show()
    widget.set_value("bundled:first.wav")
    ready(widget)
    assert edited.count() == 0 and changed.count() == 1 and backend == []
    assert not widget.play_button.icon().isNull()
    QTest.keyClick(widget.play_button, Qt.Key.Key_Space)
    wait_until(lambda: len(backend) == 1)
    current = backend[0]
    assert current.play_called and current.playbackState() is FakePlayer.PlaybackState.StoppedState
    assert Path(current.calls[0].toLocalFile()) == first.resolve()
    assert current.audioOutput().volume == 0.27
    current.started()
    assert widget.play_button.accessibleName() == "Vorschau stoppen"
    QTest.keyClick(widget.play_button, Qt.Key.Key_Space)
    assert current.playbackState() is FakePlayer.PlaybackState.StoppedState
    assert current.calls[-1].isEmpty() and current.audioOutput() is None
    current.errorOccurred.emit(1, "verspäteter Fehler")
    assert "verspätet" not in widget._status.text()
    QTest.keyClick(widget.combo_box, Qt.Key.Key_Down)
    assert edited.at(0) == ["bundled:second.wav"] and len(backend) == 1
    widget.configure(auto_play=True)
    widget.set_value("bundled:first.wav")
    assert edited.count() == 1 and len(backend) == 1
    QTest.keyClick(widget.combo_box, Qt.Key.Key_Down)
    wait_until(lambda: len(backend) == 2)
    current = backend[1]
    assert Path(current.calls[0].toLocalFile()) == second.resolve() and current.play_called
    current.started()
    assert edited.count() == 2 and changed.count() == 4
    QTest.keyClick(widget.combo_box, Qt.Key.Key_Home)
    assert widget.value() is None and edited.at(2) == [None] and widget._player is None
    widget.configure(show_play_button=False)
    assert widget.play_button.isHidden()
    assert len(backend) == 2


def test_missing_addons_preview_errors_and_read_only_cleanup(tmp_path, monkeypatch, backend):
    track = file_at(tmp_path, "demo.wav")
    widget = sound.SoundSelectionWidget(bundled_path=tmp_path)
    widget.show()
    widget.set_value("bundled:demo.wav")
    ready(widget)
    player_type = sound.QMediaPlayer
    monkeypatch.setattr(sound, "QMediaPlayer", None)
    widget.configure(volume=0.31)
    assert "QtMultimedia" in widget._status.text() and not widget.play_button.isEnabled()
    assert not widget.play() and widget.combo_box.isEnabled() and backend == []
    monkeypatch.setattr(sound, "QMediaPlayer", player_type)
    monkeypatch.setattr(FakeAudio, "available", False)
    assert widget.play()
    wait_until(lambda: "Kein Audiogerät" in widget._status.text())
    assert not backend[0].play_called
    monkeypatch.setattr(FakeAudio, "available", True)
    assert widget.play()
    wait_until(lambda: len(backend) == 2)
    backend[1].status = FakePlayer.MediaStatus.InvalidMedia
    backend[1].mediaStatusChanged.emit(backend[1].status)
    assert "Codec" in widget._status.text() and widget._player is None
    assert widget.play()
    wait_until(lambda: len(backend) == 3)
    active = backend[2]
    active.started()
    widget.set_read_only(True)
    assert not widget.play() and not widget.combo_box.isEnabled() and not widget.play_button.isEnabled()
    assert active.playbackState() == FakePlayer.PlaybackState.StoppedState and active.audioOutput() is None
    widget.set_read_only(False)
    track.unlink()
    assert widget.play()  # Katalog noch alt, der tatsächliche Pfad wird erneut geprüft.
    wait_until(lambda: "Sounddatei nicht verfügbar" in widget._status.text())
    assert len(backend) == 3 and widget.value() == "bundled:demo.wav"


def test_preview_icons_follow_widget_palette_and_disabled_role():
    widget = sound.SoundSelectionWidget()
    palette = widget.palette()
    palette.setColor(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText, QColor("#f7f7f7"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#8a8a8a"))
    widget.setPalette(palette)
    icon = widget.play_button.icon()
    assert icon.pixmap(QSize(16, 16), QIcon.Mode.Normal).toImage().pixelColor(6, 8).name() == "#f7f7f7"
    assert icon.pixmap(QSize(16, 16), QIcon.Mode.Disabled).toImage().pixelColor(6, 8).name() == "#8a8a8a"
    palette.setColor(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText, QColor("#1c1c1c"))
    widget.setPalette(palette)
    reprised = widget.play_button.icon().pixmap(QSize(16, 16)).toImage()
    assert reprised.pixelColor(6, 8).name() == "#1c1c1c"


def test_parent_disable_close_and_destroy_discard_pending_play(tmp_path, backend, app, monkeypatch):
    file_at(tmp_path, "demo.wav")
    parent = QWidget()
    widget = sound.SoundSelectionWidget(parent, bundled_path=tmp_path)
    widget.set_value("bundled:demo.wav")
    parent.show()
    ready(widget)
    assert widget.play()
    wait_until(lambda: len(backend) == 1)
    active = backend[0]
    active.started()
    parent.setEnabled(False)
    assert widget._player is None and not widget.play()
    assert active.playbackState() == FakePlayer.PlaybackState.StoppedState and active.calls[-1] == QUrl()
    parent.setEnabled(True)
    actual = sound._preview_path
    entered, release = threading.Event(), threading.Event()

    def delayed(path):
        entered.set()
        release.wait(10)
        return actual(path)

    monkeypatch.setattr(sound, "_preview_path", delayed)
    assert widget.play()
    job = widget._preview_job
    try:
        wait_until(entered.is_set)
        widget.close()
        widget.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    finally:
        release.set()
    wait_until(job.done)
    pump()
    assert len(backend) == 1


def test_rechecks_symlink_target_at_preview_and_end_of_media(tmp_path, backend):
    root = tmp_path / "root"
    track = file_at(root, "demo.wav")
    outside = file_at(tmp_path, "extern.wav")
    widget = sound.SoundSelectionWidget(bundled_path=root)
    widget.set_value("bundled:demo.wav")
    widget.show()
    ready(widget)
    assert widget.play()
    wait_until(lambda: len(backend) == 1)
    player = backend[0]
    player.started()
    player.status = FakePlayer.MediaStatus.EndOfMedia
    player.mediaStatusChanged.emit(player.status)
    assert widget._player is None and player.calls[-1].isEmpty() and widget.play_button.isEnabled()
    track.unlink()
    track.symlink_to(outside)
    assert widget.play()
    wait_until(lambda: "Sounddatei nicht verfügbar" in widget._status.text())
    assert len(backend) == 1


@pytest.mark.parametrize("options", [
    {"volume": -0.01}, {"volume": True}, {"volume": 1.01}, {"volume": "0.8"},
    {"extensions": []}, {"extensions": [".", 8]}, {"extensions": ["../mp3"]},
    {"additional_paths": ["ok", 8]}, {"additional_paths": ["  "]},
    {"resource_root": "relative"}, {"env_variable": "A=B"},
    {"auto_play": "true"}, {"show_play_button": 1}, {"allow_none": 1}, {"recursive": "true"},
])
def test_parser_and_schema_reject_invalid_sound_options(options, registry):
    raw = document(setting("sound", "string", widget="sound_selection", options=options))
    with pytest.raises(DefinitionError):
        load_definitions(raw, registry=registry, use_env=False)
    schema = json.loads((PACKAGE / "data/settings_definition.schema.json").read_text(encoding="utf-8"))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(raw, schema)


def test_framework_none_unset_constraints_and_apply(tmp_path, make_session, backend):
    file_at(tmp_path, "assets/Start.wav")
    options = {"bundled_path": "assets", "allow_none": True, "auto_play": True, "volume": 0.13}
    raw = document(setting("notification", "string", widget="sound_selection", optional=True, options=options))
    registry = default_registry(resource_root=tmp_path)
    adapter = GatedAdapter("mem", {"notification": param("string", None, constraints={"optional": True})})
    gate = adapter.hold("read")
    session = make_session(raw, adapter, start=False)
    view = SettingsView(session, registry)
    view.show()
    widget = view.widgets["notification"].editor
    assert isinstance(widget, FrameworkSound) and isinstance(widget, sound.SoundSelectionWidget)
    ready(widget)
    assert widget.value() is session.value("notification") is UNSET
    assert widget.combo_box.currentIndex() == -1
    changes = QSignalSpy(widget.value_edited)
    session.start()
    gate.set()
    wait_until(lambda: widget.value() is None)
    assert widget.combo_box.currentText() == "Kein Sound" and changes.count() == 0 and backend == []
    QTest.keyClick(widget.combo_box, Qt.Key.Key_Down)
    wait_until(lambda: len(backend) == 1)
    assert session.state("notification").draft == "bundled:Start.wav" and changes.count() == 1
    assert adapter.count("write") == 0
    submission = session.submit()
    wait_until(lambda: submission.finished)
    assert session.state("notification").effective == "bundled:Start.wav"
    assert len(backend) == 1 and changes.count() == 1 and adapter.count("write") == 1
    widget.refresh_sounds()
    ready(widget)
    assert widget.value() == "bundled:Start.wav" and len(backend) == 1 and adapter.count("write") == 1


def test_overrides_merge_sound_options_and_cannot_enable_none_for_required(tmp_path, make_session, registry):
    file_at(tmp_path, "Start.wav")
    base = document(setting("sound", "string", widget="sound_selection",
                            options={"resource_root": str(tmp_path), "bundled_path": ".", "auto_play": False}))
    patch = {"op": "update", "target": "sound", "set": {"options": {"volume": 0, "allow_none": True}}}
    loaded = load_definitions(base, override(patch), registry=registry, use_env=False)
    assert loaded.override_error is None and loaded.tree.by_id["sound"].options["auto_play"] is False
    assert loaded.tree.by_id["sound"].options["volume"] == 0
    invalid = load_definitions(
        base, override({**patch, "set": {"options": {"volume": 2}}}), registry=registry, use_env=False,
    )
    assert invalid.override_error is not None and "volume" not in invalid.tree.by_id["sound"].options
    adapter = GatedAdapter("mem", {"sound": param("string", "bundled:Start.wav")})
    session = make_session(base, adapter, override=override(patch))
    view = SettingsView(session, default_registry())
    widget = view.widgets["sound"].editor
    ready(widget)
    assert not widget.is_optional() and entries(widget) == [("bundled:Start.wav", "Start")]
    assert not session.edit("sound", None) or session.state("sound").local_error
