"""Eigener Adapter: Werte in einer JSON-Datei.

Adaptermethoden laufen in Hintergrundthreads und dürfen blockieren.
"""

from __future__ import annotations

import json
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from dynamic_settings_widget import (
    AdapterDescription,
    AdapterError,
    KeyMeta,
    SettingsAdapter,
    SettingsDialog,
    SettingsSession,
    ValueReport,
    WriteRequest,
    WriteResult,
    WriteStatus,
    default_registry,
    load_definitions,
)


class JsonFileAdapter(SettingsAdapter):
    max_concurrency = 1

    def __init__(self, name: str, path: Path, keys: dict[str, KeyMeta]) -> None:
        super().__init__(name)
        self._path = path
        self._keys = keys
        self._lock = threading.Lock()
        self._revisions = dict.fromkeys(keys, 1)

    def _load(self) -> dict:
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise AdapterError(f"Einstellungsdatei nicht lesbar: {exc}") from exc

    def _report(self, key: str, data: dict) -> ValueReport:
        return ValueReport(key, effective=data.get(key, self._keys[key].default), revision=self._revisions[key])

    def describe(self) -> AdapterDescription:
        return AdapterDescription(self._keys, complete=True)

    def read(self, keys: Sequence[str]) -> list[ValueReport]:
        with self._lock:
            data = self._load()
            return [self._report(key, data) for key in keys]

    def write(self, changes: Sequence[WriteRequest]) -> list[WriteResult]:
        with self._lock:
            data = self._load()
            results = []
            for change in changes:
                meta = self._keys.get(change.key)
                if meta is None or not meta.writable:  # Schreibrechte prüft immer der Adapter selbst
                    results.append(WriteResult(change.key, WriteStatus.DENIED, "Nicht beschreibbar"))
                elif change.base_revision not in (None, self._revisions[change.key]):
                    results.append(
                        WriteResult(change.key, WriteStatus.CONFLICT, "Zwischenzeitlich geändert", self._report(change.key, data))
                    )
                else:
                    data[change.key] = change.value
                    self._revisions[change.key] += 1
                    results.append(WriteResult(change.key, WriteStatus.APPLIED, "", self._report(change.key, data)))
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self._path)
            return results


DEFINITION = {
    "format": "dynamic-settings",
    "version": 1,
    "title": "Dateiadapter",
    "adapters": {"file": "Einstellungsdatei"},
    "default_adapter": "file",
    "root": {
        "type": "page",
        "children": [
            {"id": "autosave", "type": "setting", "label": "Automatisch speichern", "datatype": "bool", "widget": "switch", "bind": "autosave"},
            {
                "id": "interval",
                "type": "setting",
                "label": "Intervall",
                "datatype": "int",
                "bind": "interval",
                "min": 1,
                "max": 60,
                "unit": "min",
                "visible": {"setting": "autosave", "equals": True},
            },
        ],
    },
}


def build(path: Path) -> SettingsDialog:
    registry = default_registry()
    loaded = load_definitions(DEFINITION, registry=registry)
    adapter = JsonFileAdapter(
        "file",
        path,
        {"autosave": KeyMeta("bool", writable=True, default=True), "interval": KeyMeta("int", writable=True, default=5)},
    )
    session = SettingsSession(loaded.tree, [adapter])
    session.start()
    dialog = SettingsDialog(session, registry)
    dialog.finished.connect(lambda _: session.close())
    session.setParent(dialog)
    return dialog


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    target = Path(tempfile.gettempdir()) / "dynamic_settings_widget_beispiel.json"
    print(f"Einstellungsdatei: {target}")
    build(target).exec()
