"""Darstellungs-Overrides: gezielte Operationen auf einer Kopie der Basisdefinition.

Ein Override wird vollständig oder gar nicht angewendet. Fachliche Grenzen,
Bindungen und Berechtigungen der Basis können nur verschärft werden.
"""

from __future__ import annotations

import copy
from typing import Any

from . import conditions
from .datatypes import CONSTRAINT_FIELDS, weakened
from .diagnostics import Diagnostics
from .model import Element, Guard, SettingsTree, add_guards
from .parser import check_header, default_name, parse_document
from .registry import TypeRegistry

OVERRIDE_FORMAT = "dynamic-settings-override"

_OPERATIONS: dict[str, tuple[set[str], set[str]]] = {
    # op: (Pflichtfelder, optionale Felder)
    "update": ({"target", "set"}, set()),
    "add": ({"parent", "element"}, {"before", "after", "index"}),
    "move": ({"target"}, {"parent", "before", "after", "index", "name"}),
    "hide": ({"target"}, set()),
    "show": ({"target"}, set()),
}

#: Diese Felder bestimmen Bedeutung, Datenfluss oder Schutz und sind unveränderlich.
_PROTECTED_FIELDS = {
    "id", "children", "bind", "datatype", "auth", "permission", "action", "actions",
    "catch_all", "choices_from", "source",
}  # fmt: skip

#: Fachliche Regeln innerhalb von ``options`` (erlaubte Protokolle, Konfliktprüfung …).
_PROTECTED_OPTIONS = {
    "schemes", "default_scheme", "endpoints", "allow_path", "conflict_policy",
    "require_modifier", "reserved", "conflicts_from", "revealable",
}
#: Pfadprüfung darf per Override nur verschärft werden (none < warn < require).
_CHECK_RANK = {"none": 0, "warn": 1, "require": 2}


class _OverrideError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class _Document:
    """Arbeitskopie der Rohdefinition mit Adressierung über ID oder Pfad."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = copy.deepcopy(raw)
        self.raw["root"].setdefault("id", "root")
        self.index()

    def index(self) -> None:
        self.parents: dict[str, dict[str, Any] | None] = {}
        self.nodes: dict[str, dict[str, Any]] = {}
        self.paths: dict[str, str] = {}

        def visit(node: dict[str, Any], parent: dict[str, Any] | None, path: str) -> None:
            self.nodes[node["id"]] = node
            self.parents[node["id"]] = parent
            self.paths[path or "/"] = node["id"]
            for child in node.get("children", []):
                visit(child, node, f"{path}/{child.get('name', default_name(child['id']))}")

        visit(self.raw["root"], None, "")

    def resolve(self, reference: Any, what: str) -> dict[str, Any]:
        if not isinstance(reference, str) or not reference:
            raise _OverrideError("reference", f"„{what}“ muss eine ID oder ein Layoutpfad sein")
        element_id = self.paths.get(reference.rstrip("/") or "/") if reference.startswith("/") else reference
        if element_id is None or element_id not in self.nodes:
            raise _OverrideError("reference", f"„{what}“ {reference!r} existiert nicht")
        return self.nodes[element_id]

    def path_of(self, node: dict[str, Any]) -> str:
        return next(p for p, i in self.paths.items() if i == node["id"])


def _merge_patch(target: dict[str, Any], patch: dict[str, Any]) -> None:
    """JSON Merge Patch (RFC 7396): ``null`` entfernt, Objekte werden vertieft zusammengeführt."""
    for key, value in patch.items():
        if value is None:
            target.pop(key, None)
        elif isinstance(value, dict) and key in ("options", "presentation", "by_datatype", "by_widget"):
            if not isinstance(target.get(key), dict):
                target[key] = {}
            _merge_patch(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def _materialize_order(parent: dict[str, Any]) -> list[dict[str, Any]]:
    """Überführt ``order``-Angaben in die Listenreihenfolge (vor gezieltem Einfügen)."""
    children = parent.setdefault("children", [])
    keyed = [(c.get("order") if c.get("order") is not None else (i + 1) * 10, i, c) for i, c in enumerate(children)]
    keyed.sort(key=lambda item: item[:2])
    children[:] = [c for _, _, c in keyed]
    for child in children:
        child.pop("order", None)
    return children


def _insert(doc: _Document, parent: dict[str, Any], node: dict[str, Any], op: dict[str, Any]) -> None:
    anchors = [k for k in ("before", "after", "index") if k in op]
    if len(anchors) > 1:
        raise _OverrideError("position", "Nur eines von before, after, index ist erlaubt")
    if not anchors:
        parent.setdefault("children", []).append(node)
        return
    children = _materialize_order(parent)
    node.pop("order", None)
    if anchors == ["index"]:
        index = op["index"]
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index <= len(children):
            raise _OverrideError("position", f"„index“ muss zwischen 0 und {len(children)} liegen")
        children.insert(index, node)
        return
    anchor = doc.resolve(op[anchors[0]], anchors[0])
    for position, child in enumerate(children):
        if child is anchor:
            children.insert(position + (anchors[0] == "after"), node)
            return
    raise _OverrideError("position", f"„{anchors[0]}“ {op[anchors[0]]!r} liegt nicht im Zielcontainer")


def _apply(doc: _Document, op: Any, base: SettingsTree) -> None:
    if not isinstance(op, dict) or op.get("op") not in _OPERATIONS:
        name = op.get("op") if isinstance(op, dict) else op
        raise _OverrideError("operation", f"Unbekannte Operation {name!r} (bekannt: {', '.join(_OPERATIONS)})")
    kind = op["op"]
    required, optional = _OPERATIONS[kind]
    fields = {k for k in op if not k.startswith("x-")} - {"op"}
    if missing := required - fields:
        raise _OverrideError("operation", f"„{kind}“ benötigt {', '.join(sorted(missing))}")
    if extra := fields - required - optional:
        raise _OverrideError("operation", f"„{kind}“ kennt die Felder {', '.join(sorted(extra))} nicht")

    if kind == "add":
        parent = doc.resolve(op["parent"], "parent")
        node = copy.deepcopy(op["element"])
        pending = [node]
        new_ids: set[str] = set()
        while pending:
            item = pending.pop()
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise _OverrideError("element", "Jedes neue Element benötigt eine „id“")
            if item["id"] in doc.nodes or item["id"] in new_ids:
                raise _OverrideError("duplicate-id", f"Die ID „{item['id']}“ ist bereits vergeben")
            new_ids.add(item["id"])
            children = item.get("children", [])
            if not isinstance(children, list):
                raise _OverrideError("element", "„children“ muss eine Liste sein")
            pending.extend(children)
        _insert(doc, parent, node, op)
        doc.index()
        return

    node = doc.resolve(op["target"], "target")
    if kind == "update":
        patch = op["set"]
        if not isinstance(patch, dict) or not patch:
            raise _OverrideError("operation", "„set“ muss ein nicht leeres Objekt sein")
        if node["id"] in base.by_id and (locked := _PROTECTED_FIELDS & patch.keys()):
            raise _OverrideError(
                "protected-field",
                f"{', '.join(sorted(locked))} von „{node['id']}“ ist fachlich verbindlich und nicht überschreibbar",
            )
        before = copy.deepcopy(node.get("options", {}))
        _merge_patch(node, patch)
        if node["id"] in base.by_id:
            after = node.get("options", {})
            for name in sorted(_PROTECTED_OPTIONS):
                if isinstance(after, dict) and before.get(name) != after.get(name):
                    raise _OverrideError(
                        "protected-field", f"Option „{name}“ von „{node['id']}“ ist fachlich verbindlich und nicht überschreibbar"
                    )
            if isinstance(after, dict):
                was, now = before.get("check", "none"), after.get("check", "none")
                if isinstance(now, str) and isinstance(was, str) and _CHECK_RANK.get(now, 0) < _CHECK_RANK.get(was, 0):
                    raise _OverrideError(
                        "protected-field", f"Pfadprüfung „{was}“ von „{node['id']}“ kann nur verschärft werden, nicht zu „{now}“"
                    )
    elif kind in ("hide", "show"):
        if kind == "show":
            base_element = base.by_id.get(node["id"])
            if base_element and conditions.mentions_permission(base_element.visible):
                raise _OverrideError("protected-field", "Die Sichtbarkeit hängt in der Basis von einer Berechtigung ab")
            node.pop("visible", None)
        else:
            node["visible"] = False
    elif kind == "move":
        old_parent = doc.parents[node["id"]]
        if old_parent is None:
            raise _OverrideError("hierarchy", "Das Wurzelelement kann nicht verschoben werden")
        parent = doc.resolve(op["parent"], "parent") if "parent" in op else old_parent
        ancestor: dict[str, Any] | None = parent
        while ancestor is not None:
            if ancestor is node:
                raise _OverrideError("hierarchy", "Ein Element kann nicht in sich selbst verschoben werden")
            ancestor = doc.parents[ancestor["id"]]
        old_parent["children"] = [c for c in old_parent["children"] if c is not node]
        if "name" in op:
            node["name"] = op["name"]
        _insert(doc, parent, node, op)
    doc.index()


def _check_not_weakened(base: SettingsTree, merged: SettingsTree, registry: TypeRegistry, diag: Diagnostics) -> None:
    err = diag.error
    base_actions: dict[tuple[str | None, str], list[Guard]] = {}
    for element in base.walk():
        for ref in element.action_refs():
            add_guards(base_actions.setdefault((ref.adapter, ref.name), []), element.guards)
    catch_alls = [e for e in base.walk() if e.catch_all]

    for element in merged.walk():
        origin = base.by_id.get(element.id)
        if origin is None:
            element.origin = "override"
            _inherit_guards(element, base, base_actions, catch_alls)
            _check_new_element(element, base, err)
            continue
        # Alle Sperren der Basisposition gelten weiter, auch nach Verschieben.
        element.base_guards = list(origin.guards)
        if element.type != origin.type:
            both_plain = origin.is_container and element.is_container and "protected_group" not in (origin.type, element.type)
            if not both_plain:
                err("protected-field", f"Typwechsel {origin.type!r} → {element.type!r} ist nicht zulässig", element.path)
        if conditions.mentions_permission(origin.visible) and element.visible not in (origin.visible, False):
            err("protected-field", "Eine an Berechtigungen gebundene Sichtbarkeit ist nicht überschreibbar", element.path)
        if origin.confirm and not element.confirm:
            err("protected-field", "Eine Sicherheitsabfrage („confirm“) darf nicht entfernt werden", element.path)
        if origin.apply != element.apply and "explicit" in (origin.apply, element.apply):
            err("protected-field", "Die Übernahmepolitik „explicit“ ist nicht überschreibbar", element.path)
        for name, neutral in (("enabled", True), ("read_only", False)):
            if getattr(origin, name) != neutral and getattr(origin, name) != getattr(element, name):
                diag.info("base-guard", f"„{name}“ der Basis gilt zusätzlich weiter", element.path)
        if origin.bind is not None and origin.is_setting:
            loosened = weakened(origin.constraints, element.constraints)
            if loosened:
                err(
                    "weakened",
                    f"Fachliche Grenzen dürfen nur verschärft werden ({', '.join(loosened)})",
                    element.path,
                )
    merged.compute_guards()


def _inherit_guards(
    element: Element,
    base: SettingsTree,
    base_actions: dict[tuple[str | None, str], list[Guard]],
    catch_alls: list[Element],
) -> None:
    """Neue Elemente erben alle Sperren, die die Basis für Bindung bzw. Aktion festlegt."""
    if element.bind is not None:
        owners = base.by_binding.get(element.bind)
        if owners:
            for owner in owners:
                add_guards(element.base_guards, owner.guards)
        else:
            for container in catch_alls:
                if container.catch_all.matches(element.bind):
                    add_guards(element.base_guards, container.guards)
                    add_guards(element.base_guards, container.content_guards())
    for ref in element.action_refs():
        add_guards(element.base_guards, base_actions.get((ref.adapter, ref.name), []))


def _check_new_element(element: Element, base: SettingsTree, err: Any) -> None:
    if element.catch_all and any(e.catch_all and e.catch_all.adapter == element.catch_all.adapter for e in base.walk()):
        err("protected-field", "Für diesen Adapter legt die Basis bereits eine Auffanggruppe fest", element.path)
    if not element.is_setting or element.bind is None:
        return
    for owner in base.by_binding.get(element.bind, []):
        if not owner.is_setting:
            continue
        loosened = weakened(owner.constraints, element.constraints)
        if loosened:
            err(
                "weakened",
                f"Weitere Darstellung von {element.bind} darf die Grenzen von „{owner.id}“ nicht lockern "
                f"({', '.join(loosened)})",
                element.path,
            )


def _inherit_constraints(doc: _Document, base: SettingsTree) -> None:
    """Fehlende Grenzen neuer Darstellungen werden aus der Basis ergänzt."""
    raw_by_id = {}

    def visit(node: dict[str, Any]) -> None:
        raw_by_id[node["id"]] = node
        for child in node.get("children", []):
            visit(child)

    visit(doc.raw["root"])
    base_raw_by_binding: dict[Any, dict[str, Any]] = {}
    for binding, owners in base.by_binding.items():
        for owner in owners:
            if owner.is_setting and owner.id in raw_by_id:
                base_raw_by_binding.setdefault((binding.adapter, binding.key), raw_by_id[owner.id])
    for node_id, node in raw_by_id.items():
        if node_id in base.by_id or node.get("type") != "setting":
            continue
        bind = node.get("bind")
        if isinstance(bind, str):
            bind = {"key": bind}
        if not isinstance(bind, dict):
            continue
        owner_raw = base_raw_by_binding.get((bind.get("adapter", base.default_adapter), bind.get("key")))
        if owner_raw is None:
            continue
        inherit = (CONSTRAINT_FIELDS | {"choices_from", "effect"}) - {"optional"}
        for name in inherit & owner_raw.keys():
            node.setdefault(name, copy.deepcopy(owner_raw[name]))
        if "optional" in owner_raw:
            node.setdefault("optional", owner_raw["optional"])


def apply_override(
    base_raw: dict[str, Any], override: Any, base: SettingsTree, registry: TypeRegistry, source: str
) -> tuple[dict[str, Any], SettingsTree, Diagnostics]:
    """Wendet einen Override an; wirft bei jedem Fehler, ohne etwas zu verändern."""
    diag = Diagnostics(source)
    if not check_header(override, OVERRIDE_FORMAT, diag):
        diag.raise_if_errors()
    for key in override.keys() - {"$schema", "format", "version", "description", "operations"}:
        if not key.startswith("x-"):
            diag.error("unknown-field", f"Unbekanntes Feld „{key}“ im Override")
    operations = override.get("operations")
    if not isinstance(operations, list):
        diag.error("operations", "„operations“ muss eine Liste sein")
        diag.raise_if_errors()
    doc = _Document(base_raw)
    for number, op in enumerate(operations, start=1):
        try:
            _apply(doc, op, base)
        except _OverrideError as exc:
            diag.error(exc.code, str(exc), f"Operation {number}")
    diag.raise_if_errors()
    _inherit_constraints(doc, base)
    merged, parsed = parse_document(doc.raw, registry, source)
    diag.items.extend(i for i in parsed.items if i not in diag.items)
    _check_not_weakened(base, merged, registry, diag)
    diag.raise_if_errors()
    return doc.raw, merged, diag
