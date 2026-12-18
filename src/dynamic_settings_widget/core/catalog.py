"""Datei- und Mapping-Vertrag für fachliche Kataloge und Layouts."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from .common import UNSET
from .datatypes import CONSTRAINT_FIELDS, check_constraints
from .diagnostics import Diagnostics
from .loader import LoadResult, Source, _read, load_definitions
from .overrides import _PROTECTED_OPTIONS
from .parser import FORMAT, ID_PATTERN, MAX_DEPTH, check_header, parse_document
from .registry import TypeRegistry

if TYPE_CHECKING:
    from ..adapters.base import AdapterDescription

CATALOG_FORMAT = "dynamic-settings-catalog"
LAYOUT_FORMAT = "dynamic-settings-layout"

_FACT_FIELDS = {
    "setting": CONSTRAINT_FIELDS | {"datatype", "bind", "default", "choices_from", "apply", "effect", "actions"},
    "action": {"action", "confirm"},
    "info": {"text", "source"},
}
_BINDING_OPTIONS = _PROTECTED_OPTIONS | {"check"}
_LAYOUT_FIELDS = {"id", "name", "label", "help", "order", "options", "visible", "enabled", "presentation"}


def catalog_from_description(adapter: str, description: AdapterDescription) -> dict:
    """Statische Katalogmomentaufnahme aus normalisierten Adaptermetadaten."""
    entries = {}
    for key, meta in description.keys.items():
        _, errors = check_constraints(meta.datatype, dict(meta.constraints))
        if errors:
            diag = Diagnostics(f"Adapter {adapter}")
            for error in errors:
                diag.error("constraint", error, key)
            diag.raise_if_errors()
        entry = {
            "type": "setting", "datatype": meta.datatype, "label": meta.label, "description": meta.description,
            "bind": {"adapter": adapter, "key": key}, "read_only": not meta.writable, "effect": meta.effect,
            **{name: deepcopy(value) for name, value in meta.constraints.items() if name in CONSTRAINT_FIELDS},
        }
        if meta.permission:
            entry["permission"] = {"adapter": adapter, "scope": meta.permission}
        if meta.choices_list:
            entry["choices_from"] = {"adapter": adapter, "list": meta.choices_list}
        if meta.default is not UNSET and meta.datatype != "secret":
            entry["default"] = deepcopy(meta.default)
        if meta.datatype == "connection":
            entry.update(apply="manual", read_only=True)
        fact_id = key if ID_PATTERN.fullmatch(key) and key != "root" and not key.startswith(("auto.", "key.")) else (
            "key." + key.encode("utf-8").hex()
        )
        entries[fact_id] = entry
    return {"format": CATALOG_FORMAT, "version": 1, "adapters": {adapter: adapter}, "entries": entries}


def _fields(raw, allowed, diag, where):
    for key in raw.keys() - allowed:
        diag.error("catalog-field", f"Feld {key!r} ist hier nicht zulässig", where)


def _as_document(catalog, root, layout=None):
    document = {"format": FORMAT, "version": 1, "root": root}
    for name in ("adapters", "default_adapter"):
        if name in catalog:
            document[name] = catalog[name]
    for name in ("title", "description", "presentation"):
        if layout is not None and name in layout:
            document[name] = layout[name]
    return document


def _check_catalog(raw, registry, source):
    diag = Diagnostics(source)
    check_header(raw, CATALOG_FORMAT, diag)
    diag.raise_if_errors()
    _fields(raw, {"format", "version", "$schema", "adapters", "default_adapter", "entries"}, diag, "/")
    entries = raw.get("entries")
    if not isinstance(entries, dict):
        diag.error("catalog", "„entries“ muss ein Objekt mit fachlichen IDs sein")
        diag.raise_if_errors()
    children = []
    for index, (key, entry) in enumerate(entries.items()):
        if not isinstance(key, str) or not ID_PATTERN.fullmatch(key) or key == "root":
            diag.error("catalog-id", f"Ungültige fachliche ID {key!r}")
            continue
        kind = entry.get("type") if isinstance(entry, dict) else None
        if not isinstance(kind, str) or kind not in _FACT_FIELDS:
            diag.error("catalog-type", "Erwartet setting, action oder info", key)
            continue
        allowed = _FACT_FIELDS[kind] | {"type", "label", "description", "permission", "read_only", "options"}
        _fields(entry, allowed, diag, key)
        if "read_only" in entry and type(entry["read_only"]) is not bool:
            diag.error("catalog-field", "„read_only“ muss boolesch sein", key)
        if isinstance(entry.get("options"), dict):
            _fields(entry["options"], _BINDING_OPTIONS, diag, key)
        children.append({**entry, "id": key, "name": f"entry_{index}"})
    diag.raise_if_errors()
    tree, parsed = parse_document(_as_document(raw, {"type": "vbox", "children": children}), registry, source)
    for binding, owners in tree.by_binding.items():
        if sum(owner.is_setting for owner in owners) > 1:
            diag.error("catalog-binding", f"Mehrere fachliche Einstellungen für {binding}")
    diag.raise_if_errors()
    # Die Wahl des tatsächlich gerenderten Editors erfolgt erst im Layout.
    return entries, tree, [item for item in parsed.items if item.code != "representation"]


def _compose(layout, entries, registry, diag):
    references = {}
    materialized = []

    def resolve(node, where, depth):
        if not isinstance(node, dict) or depth > MAX_DEPTH:
            diag.error("layout-node", "Ungültiger oder zu tief verschachtelter Layoutknoten", where)
            return {}
        if "ref" in node:
            ref = node["ref"]
            if not isinstance(ref, str) or ref not in entries:
                diag.error("catalog-reference", f"Unbekannte fachliche ID {ref!r}", where)
                return {}
            if ref in references:
                diag.error("catalog-reference", f"Mehrfachreferenz auf {ref!r}", where)
            layout_id = node.get("id")
            if not isinstance(layout_id, str):
                diag.error("layout-id", "Referenz benötigt eine eigene Layout-ID", where)
            references[ref] = layout_id
            entry = entries[ref]
            _fields(node, _LAYOUT_FIELDS | {"ref", "widget"}, diag, where)
            if "widget" in node and entry["type"] != "setting":
                diag.error("layout-widget", "Editorwahl ist nur für Einstellungen zulässig", where)
            visual = node.get("options", {})
            if isinstance(visual, dict) and (protected := visual.keys() & _BINDING_OPTIONS):
                diag.error("protected-field", f"Fachliche Optionen im Layout: {', '.join(sorted(protected))}", where)
            merged = deepcopy(entry)
            merged.update({key: val for key, val in node.items() if key not in ("ref", "options")})
            if "options" in node:
                merged["options"] = {**entry.get("options", {}), **visual} if isinstance(visual, dict) else visual
            materialized.append(merged)
            return merged
        kind = node.get("type")
        element_type = registry.elements.get(kind) if isinstance(kind, str) else None
        if element_type is None or element_type.family not in ("container", "custom"):
            diag.error("layout-node", f"{kind!r} benötigt einen Katalogverweis oder einen registrierten Container", where)
            return {}
        _fields(node, (_LAYOUT_FIELDS | {"type", "children", "description", "auth", "read_only", "permission"}
                       | set(element_type.fields)) - {"catch_all"}, diag, where)
        merged = dict(node)
        if "children" in node:
            if isinstance(node["children"], list):
                merged["children"] = [resolve(child, f"{where}/{i}", depth + 1)
                                      for i, child in enumerate(node["children"])]
            else:
                diag.error("layout-node", "„children“ muss eine Liste sein", where)
        return merged

    root = resolve(layout.get("root"), "/root", 0)
    diag.raise_if_errors()

    def layout_id(ref):
        if ref not in references:
            diag.error("catalog-reference", f"Die fachliche Referenz {ref!r} benötigt eine Platzierung im Layout")
        return references.get(ref, ref)

    for node in materialized:
        source = node.get("source", {})
        if "action_result" in source:
            source["action_result"] = layout_id(source["action_result"])
        for action in [node.get("action"), *node.get("actions", {}).values()]:
            if isinstance(action, dict):
                if "params_from" in action:
                    action["params_from"] = {key: layout_id(value) for key, value in action["params_from"].items()}
                if "operation" in action:
                    action["setting"] = layout_id(action["setting"])
    diag.raise_if_errors()
    return root


def load_catalog_layout(
    catalog: Source, layout: Source, override=None, *, registry: TypeRegistry, use_env: bool = True,
) -> LoadResult:
    """Lädt zwei unabhängige Quellen in ein kombiniertes DSW-v1-Dokument samt Diagnosen."""
    raw_catalog, catalog_name = _read(catalog)
    entries, facts, catalog_diagnostics = _check_catalog(raw_catalog, registry, catalog_name)
    raw_layout, layout_name = _read(layout)
    diag = Diagnostics(layout_name)
    check_header(raw_layout, LAYOUT_FORMAT, diag)
    diag.raise_if_errors()
    _fields(raw_layout, {"$schema", "format", "version", "title", "description", "presentation", "root"}, diag, "/")
    root = _compose(raw_layout, entries, registry, diag)
    known_actions = {(ref.adapter, ref.name) for node in facts.walk() for ref in node.action_refs()}

    def validate_override(tree, diagnostics):
        for node in tree.walk():
            if node.origin != "override":
                continue
            if node.bind in facts.by_binding or any(
                (ref.adapter, ref.name) in known_actions for ref in node.action_refs()
            ):
                diagnostics.error("catalog-binding", "Katalogbindung oder -aktion kann nicht erneut angelegt werden", node.path)
            if node.catch_all:
                diagnostics.error("catalog-binding", "Auffanggruppen sind in Kataloglayouts nicht zulässig", node.path)

    result = load_definitions(_as_document(raw_catalog, root, raw_layout), override, registry=registry,
                              use_env=use_env, _validate_override=validate_override)
    result.base_source = layout_name
    result.diagnostics[:0] = catalog_diagnostics
    return result
