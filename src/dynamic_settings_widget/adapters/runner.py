"""Kleiner Threadpool mit Daemon-Threads.

``ThreadPoolExecutor`` wartet beim Programmende auf hängende Aufrufe; ein
Einstellungsdialog muss sich dagegen jederzeit sofort schließen lassen.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

Done = Callable[[Any, BaseException | None], None]


class AdapterRunner:
    def __init__(self, name: str, workers: int) -> None:
        self._queue: queue.SimpleQueue[tuple[Callable[[], Any], Done] | None] = queue.SimpleQueue()
        self._workers = max(1, workers)
        self._name = name
        self._threads: list[threading.Thread] = []
        self._closed = threading.Event()

    def submit(self, call: Callable[[], Any], done: Done) -> None:
        if self._closed.is_set():
            return
        if len(self._threads) < self._workers:
            thread = threading.Thread(target=self._run, name=f"adapter-{self._name}", daemon=True)
            self._threads.append(thread)
            thread.start()
        self._queue.put((call, done))

    def close(self) -> None:
        self._closed.set()
        for _ in self._threads:
            self._queue.put(None)

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None or self._closed.is_set():
                return
            call, done = item
            try:
                result = call()
            except BaseException as exc:  # noqa: BLE001 – Fehler gehen vollständig an die Sitzung
                done(None, exc)
                continue
            if isinstance(result, Future):
                result.add_done_callback(lambda f, d=done: self._resolve(f, d))
            else:
                done(result, None)

    @staticmethod
    def _resolve(future: "Future[Any]", done: Done) -> None:
        if future.cancelled():
            done(None, RuntimeError("Operation abgebrochen"))
        elif (exc := future.exception()) is not None:
            done(None, exc)
        else:
            done(future.result(), None)
