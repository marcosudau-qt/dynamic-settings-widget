"""Datentypen, Wertegrenzen und strikte Validierung.

Datentyp (was ist der Wert?) und Widget (wie wird er bearbeitet?) sind getrennt.
Werte werden nie stillschweigend umgewandelt oder auf Grenzen gekappt.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields, replace
from typing import Any

from .common import SECRET_SET, UNSET, SecretValue

#: Größter in Qt-Spinboxen exakt darstellbarer Ganzzahlbetrag.
MAX_SAFE_INT = 2**53

DEFAULT_WIDGETS: dict[str, str] = {
    "bool": "checkbox",
    "int": "int_spin",
    "float": "float_spin",
    "string": "text",
    "secret": "password",
    "color": "color",
    "font": "font",
    "path": "path",
    "hotkey": "hotkey",
    "choice": "dropdown",
    "multi_choice": "multi_choice",
    "connection": "server_connection",
}
DATATYPES = frozenset(DEFAULT_WIDGETS)

#: Metadaten-Datentyp → lokal zulässige, gleich strenge oder strengere Datentypen.
_COMPATIBLE: dict[str, frozenset[str]] = {
    "string": frozenset({"string", "secret", "color", "font", "path", "hotkey", "choice"}),
    "int": frozenset({"int", "choice"}),
    "float": frozenset({"float", "choice"}),
    "bool": frozenset({"bool", "choice"}),
}

_TEXT_TYPES = frozenset({"string", "secret", "font", "path", "hotkey"})
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_COLOR_ALPHA = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _not_finite(value: Any) -> bool:
    return isinstance(value, float) and not math.isfinite(value)


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) and not _not_finite(value)


@dataclass(frozen=True)
class Option:
    """Ein auswählbarer, beschrifteter Wert."""

    value: Any
    label: str
    description: str = ""
    available: bool = True
    unavailable_reason: str = ""

    @classmethod
    def parse(cls, raw: Any) -> "Option":
        """Akzeptiert einen Skalar oder ``{"value", "label", "description"}``."""
        if isinstance(raw, Option):
            if type(raw.available) is not bool or not isinstance(raw.unavailable_reason, str):
                raise ValueError("Auswahloption: available muss boolesch und unavailable_reason Text sein")
            return raw
        available, reason = True, ""
        if isinstance(raw, dict):
            if set(raw) - {"value", "label", "description", "available", "unavailable_reason"} or "value" not in raw:
                raise ValueError("Auswahloption: erwartet value, label, description, available, unavailable_reason")
            value = raw["value"]
            label = raw.get("label", str(value))
            description = raw.get("description", "")
            available = raw.get("available", True)
            reason = raw.get("unavailable_reason", "")
        else:
            value, label, description = raw, str(raw), ""
        if not _is_scalar(value):
            raise ValueError(f"Auswahlwert {value!r} muss Text, Zahl oder Wahrheitswert sein")
        if not isinstance(label, str) or not isinstance(description, str):
            raise ValueError(f"Auswahloption {value!r}: label/description müssen Text sein")
        if type(available) is not bool or not isinstance(reason, str):
            raise ValueError("Auswahloption: available muss boolesch und unavailable_reason Text sein")
        return cls(value, label, description, available, reason)


@dataclass(frozen=True)
class Constraints:
    """Fachliche Grenzen eines Werts."""

    optional: bool = False
    min: float | int | None = None
    max: float | int | None = None
    step: float | int | None = None
    precision: int | None = None
    unit: str = ""
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    min_items: int | None = None
    max_items: int | None = None
    alpha: bool = False
    choices: tuple[Option, ...] | None = None

    def merged(self, **changes: Any) -> "Constraints":
        return replace(self, **changes)


CONSTRAINT_FIELDS = frozenset(f.name for f in fields(Constraints))

#: Welche Grenzen zu welchem Datentyp passen (``optional`` passt immer).
APPLICABLE: dict[str, frozenset[str]] = {
    "bool": frozenset(),
    "int": frozenset({"min", "max", "step", "unit"}),
    "float": frozenset({"min", "max", "step", "unit", "precision"}),
    "string": frozenset({"min_length", "max_length", "pattern"}),
    "secret": frozenset({"min_length", "max_length", "pattern"}),
    "path": frozenset({"min_length", "max_length", "pattern"}),
    "font": frozenset(),
    "hotkey": frozenset(),
    "color": frozenset({"alpha"}),
    "choice": frozenset({"choices"}),
    "multi_choice": frozenset({"choices", "min_items", "max_items"}),
    "connection": frozenset(),
}

_RANGES = (("min", "max"), ("min_length", "max_length"), ("min_items", "max_items"))


def same(a: Any, b: Any) -> bool:
    """Gleichheit ohne Pythons ``True == 1``-Vermischung."""
    if a is b:
        return True
    if a is UNSET or b is UNSET or isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return bool(a == b)


def values_equal(datatype: str, a: Any, b: Any) -> bool:
    if datatype == "color" and isinstance(a, str) and isinstance(b, str):
        return a.casefold() == b.casefold()
    if datatype == "multi_choice" and isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(any(same(x, y) for y in b) for x in a)
    return same(a, b)


def format_number(value: float | int) -> str:
    return str(value) if isinstance(value, int) else f"{value:.12g}"


def validate_value(datatype: str, constraints: Constraints, value: Any) -> str | None:
    """Prüft strikt; liefert eine Fehlermeldung oder ``None``."""
    c = constraints
    if value is UNSET:
        return "Kein Wert vorhanden"
    if value is None:
        return None if c.optional else "Ein Wert ist erforderlich"

    if datatype == "bool":
        return None if isinstance(value, bool) else "Wahrheitswert (true/false) erwartet"

    if datatype in ("int", "float"):
        if datatype == "int" and (not isinstance(value, int) or isinstance(value, bool)):
            return "Ganzzahl erwartet"
        if datatype == "float" and not _is_number(value):
            return "Zahl erwartet"
        if _not_finite(value):
            return "Endliche Zahl erwartet"
        if datatype == "int" and abs(value) > MAX_SAFE_INT:
            return "Ganzzahl außerhalb des darstellbaren Bereichs (±2^53)"
        if c.min is not None and value < c.min:
            return f"Wert {format_number(value)} unterschreitet das Minimum {format_number(c.min)}"
        if c.max is not None and value > c.max:
            return f"Wert {format_number(value)} überschreitet das Maximum {format_number(c.max)}"
        return None

    if datatype in _TEXT_TYPES:
        if value is SECRET_SET:
            return None if datatype == "secret" else "Text erwartet"
        if datatype == "secret" and isinstance(value, SecretValue):
            value = value.reveal()
        if not isinstance(value, str):
            return "Text erwartet"
        if c.min_length is not None and len(value) < c.min_length:
            return "Eingabe erforderlich" if c.min_length == 1 else f"Mindestens {c.min_length} Zeichen erforderlich"
        if c.max_length is not None and len(value) > c.max_length:
            return f"Höchstens {c.max_length} Zeichen erlaubt"
        if c.pattern is not None and re.fullmatch(c.pattern, value) is None:
            return "Eingabe entspricht nicht dem erlaubten Format"
        if datatype == "hotkey" and not value:
            return "Eine Tastenkombination ist erforderlich"
        return None

    if datatype == "color":
        if isinstance(value, str) and (_COLOR_ALPHA if c.alpha else _COLOR).fullmatch(value):
            return None
        return "Farbe im Format #RRGGBB" + (" oder #AARRGGBB" if c.alpha else "") + " erwartet"

    if datatype == "choice":
        if not _is_scalar(value):
            return "Skalarer Auswahlwert erwartet"
        if c.choices is not None and not any(same(value, o.value) for o in c.choices):
            return f"{value!r} ist keine erlaubte Auswahl"
        return None

    if datatype == "multi_choice":
        if not isinstance(value, list):
            return "Liste erwartet"
        seen: list[Any] = []
        for item in value:
            if not _is_scalar(item):
                return "Liste skalarer Werte erwartet"
            if any(same(item, s) for s in seen):
                return f"{item!r} ist mehrfach enthalten"
            seen.append(item)
            if c.choices is not None and not any(same(item, o.value) for o in c.choices):
                return f"{item!r} ist keine erlaubte Auswahl"
        if c.min_items is not None and len(value) < c.min_items:
            return f"Mindestens {c.min_items} auswählen"
        if c.max_items is not None and len(value) > c.max_items:
            return f"Höchstens {c.max_items} auswählen"
        return None

    if datatype == "connection":
        if (
            isinstance(value, dict)
            and set(value) == {"address", "endpoint"}
            and all(isinstance(v, str) for v in value.values())
        ):
            return None
        return "Verbindung mit address und endpoint erwartet"

    return f"Unbekannter Datentyp {datatype!r}"


def parse_options(raw: Any) -> tuple[tuple[Option, ...], str | None]:
    """Liest eine Optionsliste; liefert Optionen und ggf. eine Fehlermeldung."""
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return (), "„choices“ muss eine Liste sein"
    options: list[Option] = []
    for item in raw:
        try:
            option = Option.parse(item)
        except ValueError as exc:
            return (), str(exc)
        if any(same(option.value, o.value) for o in options):
            return (), f"Auswahlwert {option.value!r} ist mehrfach vorhanden"
        options.append(option)
    return tuple(options), None


def validate_selection_change(datatype: str, constraints: Constraints, value: Any, previous: Any) -> str | None:
    """Prüft eine neue Auswahl und lässt bisherige, veraltete Listeneinträge stehen."""
    choices = constraints.choices
    if choices is None or value is None or datatype not in ("choice", "multi_choice"):
        return validate_value(datatype, constraints, value)
    if datatype == "multi_choice" and isinstance(previous, list):
        choices += tuple(Option(item, str(item), available=False) for item in previous
                         if _is_scalar(item) and not any(same(item, option.value) for option in choices))
    error = validate_value(datatype, constraints.merged(choices=choices), value)
    if error:
        return error
    selected = value if datatype == "multi_choice" else [value]
    retained = previous if datatype == "multi_choice" and isinstance(previous, list) else [previous]
    for item in selected:
        option = next(option for option in choices if same(item, option.value))
        if not option.available and not any(same(item, before) for before in retained):
            return option.unavailable_reason or "Auswahlwert ist derzeit nicht verfügbar"
    return None


def _check_field(datatype: str, name: str, value: Any) -> str | None:
    """Liefert die verletzte Erwartung oder ``None``."""
    if name in ("optional", "alpha"):
        return None if isinstance(value, bool) else "true oder false"
    if name in ("min", "max", "step"):
        if datatype == "int":
            if not isinstance(value, int) or isinstance(value, bool) or abs(value) > MAX_SAFE_INT:
                return "eine Ganzzahl (±2^53)"
        elif not _is_number(value) or _not_finite(value):
            return "eine endliche Zahl"
        return "größer als 0" if name == "step" and value <= 0 else None
    if name == "precision":
        ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 12
        return None if ok else "eine Ganzzahl von 0 bis 12"
    if name in ("min_length", "max_length", "min_items", "max_items"):
        ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
        return None if ok else "eine Ganzzahl ab 0"
    if not isinstance(value, str):
        return "Text"
    if name == "pattern":
        try:
            re.compile(value)
        except re.error as exc:
            return f"ein gültiger regulärer Ausdruck ({exc})"
    return None


def check_constraints(datatype: str, raw: dict[str, Any]) -> tuple[Constraints, list[str]]:
    """Liest Grenzen aus Rohdaten; liefert sie zusammen mit Fehlermeldungen."""
    errors: list[str] = []
    values: dict[str, Any] = {}
    allowed = APPLICABLE.get(datatype, frozenset()) | {"optional"}
    for name in sorted(CONSTRAINT_FIELDS & raw.keys()):
        value = raw[name]
        if value is None:
            continue
        if name not in allowed:
            errors.append(f"„{name}“ ist für Datentyp {datatype!r} nicht zulässig")
        elif name == "choices":
            values[name], problem = parse_options(value)
            if problem:
                errors.append(problem)
        elif expected := _check_field(datatype, name, value):
            errors.append(f"„{name}“ muss {expected} sein, ist aber {value!r}")
        else:
            values[name] = value
    result = Constraints(**values)
    for low, high in _RANGES:
        a, b = getattr(result, low), getattr(result, high)
        if a is not None and b is not None and a > b:
            errors.append(f"„{low}“ ({a}) ist größer als „{high}“ ({b})")
    return result, errors


def datatype_compatible(local: str, remote: str) -> bool:
    """Darf ein lokal als ``local`` beschriebener Wert einen ``remote``-Parameter darstellen?"""
    return local == remote or local in _COMPATIBLE.get(remote, ())


def _tighter(a: Any, b: Any, pick: Callable[[Any, Any], Any]) -> Any:
    return b if a is None else a if b is None else pick(a, b)


def intersect(local: Constraints, trusted: Constraints) -> tuple[Constraints, str | None]:
    """Schnittmenge aus lokalen und verbindlichen Grenzen – es gilt stets die strengere.

    Darstellungsangaben (Einheit, Schrittweite, Präzision) gewinnen lokal.
    """
    choices = local.choices
    if trusted.choices is not None:
        if choices is None:
            choices = trusted.choices
        else:
            choices = tuple(
                replace(o, available=False, unavailable_reason=t.unavailable_reason or o.unavailable_reason)
                if not t.available else o
                for o in choices for t in trusted.choices if same(o.value, t.value)
            )
            if not choices:
                return local, "Lokale und vom Adapter erlaubte Auswahlwerte überschneiden sich nicht"
    pattern = local.pattern
    if trusted.pattern is not None and pattern != trusted.pattern:
        pattern = trusted.pattern if pattern is None else f"(?=(?:{trusted.pattern})\\Z)(?:{pattern})"
    result = Constraints(
        optional=local.optional and trusted.optional,
        min=_tighter(local.min, trusted.min, max),
        max=_tighter(local.max, trusted.max, min),
        step=local.step if local.step is not None else trusted.step,
        precision=local.precision if local.precision is not None else trusted.precision,
        unit=local.unit or trusted.unit,
        min_length=_tighter(local.min_length, trusted.min_length, max),
        max_length=_tighter(local.max_length, trusted.max_length, min),
        pattern=pattern,
        min_items=_tighter(local.min_items, trusted.min_items, max),
        max_items=_tighter(local.max_items, trusted.max_items, min),
        alpha=local.alpha and trusted.alpha,
        choices=choices,
    )
    for low, high in _RANGES:
        a, b = getattr(result, low), getattr(result, high)
        if a is not None and b is not None and a > b:
            return local, f"Lokale und vom Adapter gelieferte Grenzen ({low}/{high}) schließen sich aus"
    return result, None


def weakened(base: Constraints, changed: Constraints) -> list[str]:
    """Nennt alle Grenzen, die ``changed`` gegenüber ``base`` lockert."""
    out: list[str] = []
    if changed.optional and not base.optional:
        out.append("optional")
    if changed.alpha and not base.alpha:
        out.append("alpha")
    for low, high in _RANGES:
        a, b = getattr(base, low), getattr(changed, low)
        if a is not None and (b is None or b < a):
            out.append(low)
        a, b = getattr(base, high), getattr(changed, high)
        if a is not None and (b is None or b > a):
            out.append(high)
    if base.pattern is not None and changed.pattern != base.pattern:
        out.append("pattern")
    if base.choices is not None and (
        changed.choices is None
        or any(not any(same(o.value, b.value) and (b.available or not o.available) for b in base.choices)
               for o in changed.choices)
    ):
        out.append("choices")
    return out
