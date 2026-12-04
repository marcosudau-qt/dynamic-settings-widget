"""Grundbausteine: UNSET-Marke, Geheimwerte und Redaktion."""

from __future__ import annotations

import hmac
import json
import re
import threading
from collections.abc import Mapping
from enum import Enum
from typing import Any
from urllib.parse import quote, quote_plus

REDACTED = "•••"


class _Unset:
    """Eindeutige Marke für „kein Wert bekannt“ (``None`` ist ein gültiger Wert)."""

    _instance: "_Unset | None" = None

    def __new__(cls) -> "_Unset":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "<UNSET>"

    def __copy__(self) -> "_Unset":
        return self

    def __deepcopy__(self, memo: dict) -> "_Unset":
        return self


UNSET = _Unset()


class SecretValue:
    """Kapselt einen Geheimwert, sodass er nicht versehentlich ausgegeben wird.

    Nur :meth:`reveal` liefert den Klartext; ``repr``/``str``/``format`` nicht.
    """

    __slots__ = ("__text",)

    def __init__(self, text: str) -> None:
        if not isinstance(text, str):
            raise TypeError("SecretValue erwartet Text")
        self.__text = text

    def reveal(self) -> str:
        return self.__text

    def __bool__(self) -> bool:
        return bool(self.__text)

    def __len__(self) -> int:
        return len(self.__text)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SecretValue):
            return NotImplemented
        return hmac.compare_digest(self.__text.encode(), other.__text.encode())

    def __hash__(self) -> int:
        return hash(("SecretValue", self.__text))

    def __repr__(self) -> str:
        return f"<SecretValue {REDACTED}>"

    __str__ = __repr__

    def __reduce__(self):  # kein Pickle → keine versehentliche Speicherung
        raise TypeError("SecretValue ist nicht serialisierbar")

    def __copy__(self) -> "SecretValue":
        return self

    def __deepcopy__(self, memo: dict) -> "SecretValue":
        return self


class _SecretStored:
    """Marke: Beim Adapter ist ein Geheimwert hinterlegt, sein Inhalt ist unbekannt."""

    def __repr__(self) -> str:
        return "<gesetzt>"

    def __copy__(self) -> "_SecretStored":
        return self

    def __deepcopy__(self, memo: dict) -> "_SecretStored":
        return self


SECRET_SET = _SecretStored()


#: Ersatz für eine Meldung, die einen kurzen Geheimwert enthalten könnte.
WITHHELD = "Meldung ausgeblendet – sie könnte Zugangsdaten enthalten"


class Redactor:
    """Entfernt bekannte Geheimwerte aus Texten und Strukturen.

    Schutz auf drei Wegen:

    * sensible Feldnamen werden unabhängig vom Inhalt geschwärzt;
    * jeder der Sitzung bekannt gewordene Geheimtext ab ``_MIN_LENGTH`` Zeichen wird in
      beliebigen Texten ersetzt (auch URL-/JSON-kodiert);
    * kürzere Geheimtexte (1–2 Zeichen) lassen sich nicht sinnvoll einzeln ersetzen, ohne
      den Text unlesbar zu machen. Enthält ein Text einen davon, wird stattdessen die
      **ganze Meldung** durch einen generischen Text ersetzt: bei Freitext von außen
      (:meth:`scrub_message`, z. B. Adapterantworten) schon bei jedem Vorkommen, sonst
      (:meth:`scrub_text`) bei einem Vorkommen als eigenständiges Wort.
    """

    _SENSITIVE_NAME = re.compile(
        r"passw(or[dt])?|passphrase|secret|geheim|token|credential|zugangsdaten"
        r"|api[_-]?key|admin[_-]?key|access[_-]?key|auth[_-]?key|authorization",
        re.IGNORECASE,
    )
    _MIN_LENGTH = 3

    def __init__(self) -> None:
        self._needles: set[str] = set()
        self._short: set[str] = set()
        self._lock = threading.Lock()

    def register(self, secret: SecretValue | str) -> None:
        text = secret.reveal() if isinstance(secret, SecretValue) else secret
        if not text:
            return
        variants = {
            text,
            json.dumps(text)[1:-1],
            json.dumps(text, ensure_ascii=False)[1:-1],
            repr(text)[1:-1],
            quote(text, safe=""),
            quote_plus(text),
        }
        with self._lock:
            for variant in variants:
                if len(variant) >= self._MIN_LENGTH:
                    self._needles.add(variant)
                elif variant:
                    self._short.add(variant.casefold())

    def _contains_short(self, text: str, *, anywhere: bool) -> bool:
        with self._lock:
            shorts = list(self._short)
        if not shorts or not text:
            return False
        folded = text.casefold()
        for short in shorts:
            if anywhere:
                if short in folded:
                    return True
            elif re.search(rf"(?<!\w){re.escape(short)}(?!\w)", folded):
                return True
        return False

    def scrub_text(self, text: str) -> str:
        """Ersetzt bekannte Geheimtexte; ein kurzer Geheimwert als eigenes Wort verbirgt die ganze Meldung."""
        with self._lock:
            needles = sorted(self._needles, key=len, reverse=True)
        for needle in needles:
            if needle in text:
                text = text.replace(needle, REDACTED)
        if self._contains_short(text, anywhere=False):
            return WITHHELD
        return text

    def scrub_message(self, text: str, fallback: str = WITHHELD) -> str:
        """Für Freitext von außen (Adapterantworten, Fehlertexte): enthält er einen kurzen
        Geheimwert an beliebiger Stelle, wird er vollständig durch ``fallback`` ersetzt."""
        if self._contains_short(text, anywhere=True):
            return fallback
        return self.scrub_text(text)

    def redact(self, obj: Any, *, strict: bool = False) -> Any:
        """Liefert eine JSON-taugliche, geschwärzte Kopie.

        ``strict`` für Daten von außen (z. B. Aktionsergebnisse eines Adapters): Texte werden
        wie mit :meth:`scrub_message` behandelt.
        """
        scrub = self.scrub_message if strict else self.scrub_text
        if isinstance(obj, SecretValue):
            return REDACTED
        if obj is SECRET_SET:
            return "<gesetzt>"
        if obj is UNSET:
            return None
        if isinstance(obj, Enum):
            return self.redact(obj.value, strict=strict)
        if isinstance(obj, Mapping):
            out: dict[str, Any] = {}
            for key, value in obj.items():
                name = scrub(str(key))
                sensitive = self._SENSITIVE_NAME.search(name) and isinstance(value, (str, SecretValue, bytes, list))
                out[name] = REDACTED if sensitive else self.redact(value, strict=strict)
            return out
        if isinstance(obj, (list, tuple, set, frozenset)):
            return [self.redact(item, strict=strict) for item in obj]
        if isinstance(obj, str):
            return scrub(obj)
        if obj is None or isinstance(obj, (bool, int, float)):
            return obj
        return scrub(repr(obj))
