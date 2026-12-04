"""Deklarative Bedingungen – reine Daten, keine Ausdrücke, kein ``eval``.

Formen::

    true | false
    {"all": [..]}  {"any": [..]}  {"not": {..}}
    {"setting": "<element-id>", "<operator>": <vergleich>, "of": "draft|requested|effective"}
    {"permission": {"adapter": "a", "scope": "s"}}
    {"adapter": "a", "status": "online|offline|unknown"}

Vergleiche mit nicht verfügbaren Werten sind immer falsch.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any, Protocol

from .common import SECRET_SET, UNSET, SecretValue
from .datatypes import same

Condition = bool | dict[str, Any]


class ConditionEnvironment(Protocol):
    def condition_value(self, element_id: str, of: str) -> Any: ...

    def permission_granted(self, adapter: str, scope: str) -> bool: ...

    def adapter_status_name(self, adapter: str) -> str: ...


def _ordered(compare: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    def check(value: Any, expected: Any) -> bool:
        if isinstance(value, bool) or isinstance(expected, bool):
            return False
        try:
            return bool(compare(value, expected))
        except TypeError:
            return False

    return check


OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "equals": same,
    "not_equals": lambda v, e: not same(v, e),
    "in": lambda v, e: any(same(v, x) for x in e),
    "not_in": lambda v, e: not any(same(v, x) for x in e),
    "gt": _ordered(lambda v, e: v > e),
    "gte": _ordered(lambda v, e: v >= e),
    "lt": _ordered(lambda v, e: v < e),
    "lte": _ordered(lambda v, e: v <= e),
    "contains": lambda v, e: isinstance(v, list) and any(same(x, e) for x in v),
    "truthy": lambda v, e: bool(v) is e,
    "is_set": lambda v, e: (v is not None) is e,
}

STATUS_NAMES = ("unknown", "online", "offline")
VALUE_SOURCES = ("draft", "requested", "effective")


def check_condition(raw: Any) -> list[str]:
    """Prüft die Form einer Bedingung; liefert Fehlermeldungen."""
    if isinstance(raw, bool):
        return []
    if not isinstance(raw, dict) or not raw:
        return [f"Bedingung muss true, false oder ein Objekt sein, ist aber {raw!r}"]
    keys = set(raw)
    for group in ("all", "any"):
        if group in raw:
            if keys != {group} or not isinstance(raw[group], list) or not raw[group]:
                return [f"„{group}“ erwartet als einziges Feld eine nicht leere Liste"]
            return [error for item in raw[group] for error in check_condition(item)]
    if "not" in raw:
        return ["„not“ muss allein stehen"] if keys != {"not"} else check_condition(raw["not"])
    if "setting" in raw:
        if not isinstance(raw["setting"], str) or raw["setting"].startswith("/"):
            return ["„setting“ erwartet eine Element-ID (keinen Layoutpfad)"]
        ops = keys - {"setting", "of"}
        if len(ops) != 1 or not ops <= OPERATORS.keys():
            return [f"Genau ein Operator erwartet ({', '.join(OPERATORS)}), gefunden: {sorted(ops) or 'keiner'}"]
        if raw.get("of", "draft") not in VALUE_SOURCES:
            return [f"„of“ muss eines von {', '.join(VALUE_SOURCES)} sein"]
        op = next(iter(ops))
        if op in ("in", "not_in") and not isinstance(raw[op], list):
            return [f"Operator „{op}“ erwartet eine Liste"]
        if op in ("truthy", "is_set") and not isinstance(raw[op], bool):
            return [f"Operator „{op}“ erwartet true oder false"]
        return []
    if "permission" in raw:
        ref = raw["permission"]
        if (
            keys != {"permission"}
            or not isinstance(ref, dict)
            or set(ref) != {"adapter", "scope"}
            or not all(isinstance(v, str) for v in ref.values())
        ):
            return ["„permission“ erwartet {adapter, scope}"]
        return []
    if "adapter" in raw:
        if keys != {"adapter", "status"} or not isinstance(raw["adapter"], str) or raw["status"] not in STATUS_NAMES:
            return [f"Adapterbedingung erwartet adapter und status ({', '.join(STATUS_NAMES)})"]
        return []
    return [f"Unbekannte Bedingung mit Feldern {sorted(keys)}"]


def walk(raw: Any) -> Iterator[dict[str, Any]]:
    """Alle elementaren Bedingungen (Blätter)."""
    if not isinstance(raw, dict):
        return
    for group in ("all", "any"):
        if group in raw:
            for item in raw[group]:
                yield from walk(item)
            return
    if "not" in raw:
        yield from walk(raw["not"])
        return
    yield raw


def mentions_permission(raw: Any) -> bool:
    return any("permission" in leaf for leaf in walk(raw))


def evaluate(raw: Condition, env: ConditionEnvironment) -> bool:
    if isinstance(raw, bool):
        return raw
    if "all" in raw:
        return all(evaluate(item, env) for item in raw["all"])
    if "any" in raw:
        return any(evaluate(item, env) for item in raw["any"])
    if "not" in raw:
        return not evaluate(raw["not"], env)
    if "permission" in raw:
        return env.permission_granted(raw["permission"]["adapter"], raw["permission"]["scope"])
    if "adapter" in raw:
        return env.adapter_status_name(raw["adapter"]) == raw["status"]
    value = env.condition_value(raw["setting"], raw.get("of", "draft"))
    if value is UNSET:
        return False
    op = next(k for k in raw if k in OPERATORS)
    if (isinstance(value, SecretValue) or value is SECRET_SET) and op not in ("truthy", "is_set"):
        return False
    return OPERATORS[op](value, raw[op])
