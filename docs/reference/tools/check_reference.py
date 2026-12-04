#!/usr/bin/env python3
"""Referenzinventar und Abdeckungsprüfung für Dynamic Settings Widget.

Das Skript liest ``src/dynamic_settings_widget`` ausschließlich per AST (kein Import, kein
Qt) sowie die vier JSON-Schemas und erzeugt daraus ein deterministisches,
maschinenlesbares Inventar der öffentlichen Schnittstelle und der Formate. Es
prüft anschließend:

1. **Inventar aktuell** – ``docs/reference/api_inventory.json`` entspricht exakt
   dem aus den Quellen erzeugten Inventar.
2. **Schema ↔ Code** – Datentypen, Dokumentfelder, Elementfelder, Optionen,
   Darstellung, Bedingungen und Override-Operationen der Schemas stimmen mit
   den Konstanten und Registrierungen im Code überein; jede registrierte Option
   wird vom Code tatsächlich gelesen.
3. **Referenzabdeckung** – jeder öffentliche Eintrag besitzt in
   ``docs/reference/*.md`` einen Abschnitt ``<!-- ref: <qualname> -->``, der alle
   öffentlichen Mitglieder und Parameter nennt; jede Exportliste hat einen
   Abschnitt ``<!-- exports: <namespace> -->``, der alle Namen nennt.
4. **Formatabdeckung** – ``docs/reference/formate.md`` nennt jeden Datentyp,
   Element-, Editor- und Optionsnamen, jede Grenze, jedes Darstellungsfeld,
   jeden Bedingungsoperator, jede Override-Operation und jede Schemadatei.
5. **Dokumenthygiene** – relative Links existieren, ```json-Blöcke sind gültig,
   und die geprüften Dokumente enthalten keine lokalen/privaten Pfade.

Exitcodes: ``0`` alles erfüllt · ``1`` Lücken, Abweichungen oder Drift ·
``2`` Bedienungs- oder Lesefehler.

Aufruf (Python ≥ 3.11, nur Standardbibliothek)::

    python docs/reference/tools/check_reference.py            # prüfen
    python docs/reference/tools/check_reference.py --write-inventory
    python docs/reference/tools/check_reference.py --report coverage.json
    python docs/reference/tools/check_reference.py --runtime-check   # zusätzlich mit PySide6
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

INVENTORY_VERSION = 1
PACKAGE = "dynamic_settings_widget"

#: Öffentliche Unterpakete mit eigener Exportliste (``__all__``).
PUBLIC_SUBPACKAGES = (
    "dynamic_settings_widget.adapters",
    "dynamic_settings_widget.standalone",
    "dynamic_settings_widget.ui",
    "dynamic_settings_widget.widgets",
)
#: Anwendung, keine Bibliotheks-API (wird nicht vom Paket importiert).
APPLICATION_PACKAGES = ("dynamic_settings_widget.testlab",)

#: Öffentlich erreichbare Typen, die von öffentlicher API zurückgegeben oder
#: erwartet werden, aber in keiner Exportliste stehen. Sie werden dokumentiert
#: und als „indirekt“ gekennzeichnet (Importpfad über das Definitionsmodul).
INDIRECT = {
    "dynamic_settings_widget.adapters.base.AdapterEvent": "Basisklasse der Adaptermeldungen; nur in dynamic_settings_widget.adapters exportiert",
    "dynamic_settings_widget.core.diagnostics.Diagnostics": "Sammler in Override-Prüfungen (_validate_override)",
    "dynamic_settings_widget.core.model.ActionRef": "Element.action / Element.actions",
    "dynamic_settings_widget.core.model.AuthField": "AuthSpec.fields",
    "dynamic_settings_widget.core.model.AuthSpec": "Element.auth",
    "dynamic_settings_widget.core.model.CatchAll": "Element.catch_all",
    "dynamic_settings_widget.core.model.ChoicesSource": "SettingsSession.choices_source / options",
    "dynamic_settings_widget.core.model.Guard": "Element.guards",
    "dynamic_settings_widget.core.registry.ElementType": "TypeRegistry.elements / add_element",
    "dynamic_settings_widget.core.registry.WidgetType": "TypeRegistry.widgets / add_widget",
    "dynamic_settings_widget.session.ActionState": "SettingsSession.action_state",
    "dynamic_settings_widget.session.AuthState": "SettingsSession.auth",
}

#: Exportlisten, die Implementierungsmodule führen. Ihre Namen werden genannt und
#: eingeordnet, aber nicht als eigenständige API zugesichert.
INTERNAL_ALL_MODULES = (
    "dynamic_settings_widget.core.parser",
    "dynamic_settings_widget.ui.row",
    "dynamic_settings_widget.widgets.base",
    "dynamic_settings_widget.widgets.bridge",
)

SCHEMA_FILES = (
    "settings_definition.schema.json",
    "settings_override.schema.json",
    "settings_catalog.schema.json",
    "settings_layout.schema.json",
)

QT_OVERRIDE = re.compile(r"^[a-z]+[A-Z]")
PRIVATE_PATH = re.compile(
    r"[A-Za-z]:[\\/]|/home/|/Users/|LokaleProjekte|GithubRepos|arbeitsdateien|private_referenz|release_workspace",
)
LINK = re.compile(r"\]\(([^)#\s]+)")
JSON_BLOCK = re.compile(r"```json\n(.*?)```", re.S)
MARKER = re.compile(r"<!--\s*(ref|exports):\s*([^\s>]+)\s*-->")


class ToolError(Exception):
    """Bedienungs- oder Lesefehler (Exitcode 2)."""


# ════════════════════════════════════════════════════════════════════ Quellmodell
class Module:
    def __init__(self, name: str, path: Path, root: Path) -> None:
        self.name = name
        self.path = path
        self.rel = path.relative_to(root).as_posix()
        self.is_package = path.name == "__init__.py"
        try:
            self.tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            raise ToolError(f"{self.rel}: nicht lesbar ({exc})") from exc
        self.defs: dict[str, ast.AST] = {}
        self.imports: dict[str, tuple[str, str | None]] = {}  # lokal → (Modul, Name | None=Modul)
        self.import_targets: list[str] = []
        self.all_kind = "none"
        self.all_names: list[str] | None = None
        self._scan()

    @property
    def package(self) -> str:
        return self.name if self.is_package else self.name.rpartition(".")[0]

    def _resolve_relative(self, level: int, module: str | None) -> str:
        base = self.package.split(".")
        if level > 1:
            base = base[: len(base) - (level - 1)]
        return ".".join([*base, module] if module else base)

    def _scan(self) -> None:
        for stmt in self._runtime_statements(self.tree.body):
            if isinstance(stmt, ast.ImportFrom):
                target = self._resolve_relative(stmt.level, stmt.module) if stmt.level else (stmt.module or "")
                self.import_targets.append(target)
                for alias in stmt.names:
                    local = alias.asname or alias.name
                    self.imports[local] = (target, alias.name)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    self.import_targets.append(alias.name)
                    self.imports[alias.asname or alias.name.split(".")[0]] = (alias.name, None)
            elif isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                self.defs[stmt.name] = stmt
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                for target in targets:
                    for name in _target_names(target):
                        if name == "__all__":
                            self._read_all(stmt.value)
                        else:
                            self.defs[name] = stmt

    @staticmethod
    def _runtime_statements(body: list[ast.stmt]) -> Iterator[ast.stmt]:
        for stmt in body:
            if isinstance(stmt, ast.If):
                if "TYPE_CHECKING" in ast.unparse(stmt.test):
                    yield from Module._runtime_statements(stmt.orelse)
                    continue
                yield from Module._runtime_statements(stmt.body)
                yield from Module._runtime_statements(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                yield from Module._runtime_statements(stmt.body)
            else:
                yield stmt

    def _read_all(self, value: ast.AST | None) -> None:
        if isinstance(value, (ast.List, ast.Tuple)) and all(
            isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts
        ):
            self.all_kind = "literal"
            self.all_names = [e.value for e in value.elts]  # type: ignore[union-attr]
        elif isinstance(value, ast.ListComp) and "dir()" in ast.unparse(value):
            self.all_kind = "dir-comprehension"
        else:
            self.all_kind = "dynamic"


def _target_names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for e in target.elts for n in _target_names(e)]
    return []


class Source:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.src = root / "src"
        package_dir = self.src / PACKAGE
        if not package_dir.is_dir():
            raise ToolError(f"Paketordner fehlt: {package_dir}")
        self.modules: dict[str, Module] = {}
        for path in sorted(package_dir.rglob("*.py")):
            parts = path.relative_to(self.src).with_suffix("").parts
            name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
            self.modules[name] = Module(name, path, root)

    # -- Namensauflösung ---------------------------------------------------------------
    def resolve(self, module: str, name: str, depth: int = 0) -> tuple[str, str]:
        """Liefert (Definitionsmodul, Name) bzw. ("module", Modulname)."""
        if depth > 20:
            raise ToolError(f"Zyklische Auflösung bei {module}.{name}")
        mod = self.modules.get(module)
        if mod is None:
            return (module, name)
        if name in mod.defs:
            return (module, name)
        if name in mod.imports:
            target, original = mod.imports[name]
            if original is None:
                return ("module", target)
            if f"{target}.{original}" in self.modules:
                return ("module", f"{target}.{original}")
            if target in self.modules:
                return self.resolve(target, original, depth + 1)
            return (target, original)
        if f"{module}.{name}" in self.modules:
            return ("module", f"{module}.{name}")
        return (module, name)

    def import_closure(self, start: str) -> set[str]:
        seen: set[str] = set()
        queue = [start]
        while queue:
            name = queue.pop()
            if name in seen or name not in self.modules:
                continue
            seen.add(name)
            parts = name.split(".")
            queue.extend(".".join(parts[:i]) for i in range(1, len(parts)))
            mod = self.modules[name]
            for target in mod.import_targets:
                queue.append(target)
            for local, (target, original) in mod.imports.items():
                if original is not None and f"{target}.{original}" in self.modules:
                    queue.append(f"{target}.{original}")
        return seen

    def exports(self, namespace: str) -> dict[str, str]:
        """Exportierte Namen → qualifiziertes Ziel (``module:<name>`` für Module)."""
        mod = self.modules[namespace]
        if mod.all_kind == "literal":
            names = list(mod.all_names or [])
        elif mod.all_kind == "dir-comprehension":
            bound = {n for n in mod.imports if not n.startswith("_")}
            bound |= {n for n in mod.defs if not n.startswith("_")}
            closure = self.import_closure(namespace)
            prefix = namespace + "."
            bound |= {m[len(prefix):].split(".")[0] for m in closure if m.startswith(prefix)}
            names = sorted(bound)
        else:
            raise ToolError(f"{namespace}: keine auswertbare Exportliste ({mod.all_kind})")
        out: dict[str, str] = {}
        for name in names:
            where, what = self.resolve(namespace, name)
            out[name] = f"module:{what}" if where == "module" else f"{where}.{what}"
        return dict(sorted(out.items()))


# ════════════════════════════════════════════════════════════════════ Einträge
def _first_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else None
    return doc.strip().splitlines()[0] if doc else ""


def _params(args: ast.arguments) -> list[str]:
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    for extra in (args.vararg, args.kwarg):
        if extra is not None:
            names.append(extra.arg)
    return [n for n in names if n not in ("self", "cls") and not n.startswith("_")]


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    returns = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"({ast.unparse(node.args)}){returns}"


def _decorators(node: ast.AST) -> list[str]:
    return [ast.unparse(d) for d in getattr(node, "decorator_list", [])]


def _function_entry(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, Any]:
    kind = "method"
    decorators = _decorators(node)
    if "property" in decorators:
        kind = "property"
    elif "classmethod" in decorators:
        kind = "classmethod"
    elif "staticmethod" in decorators:
        kind = "staticmethod"
    return {"kind": kind, "signature": _signature(node), "params": _params(node.args), "line": node.lineno,
            "doc": _first_line(node)}


def _short(value: ast.AST | None) -> str:
    if value is None:
        return ""
    text = ast.unparse(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _own_members(cls: ast.ClassDef) -> tuple[dict[str, dict[str, Any]], list[str], dict[str, Any] | None]:
    members: dict[str, dict[str, Any]] = {}
    qt: list[str] = []
    init: dict[str, Any] | None = None
    for stmt in cls.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name == "__init__":
                init = _function_entry(stmt)
                for sub in ast.walk(stmt):
                    targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target] if isinstance(sub, ast.AnnAssign) else []
                    for target in targets:
                        if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                                and target.value.id == "self" and not target.attr.startswith("_")
                                and target.attr not in members):
                            members[target.attr] = {"kind": "attribute", "line": sub.lineno}
                continue
            if stmt.name.startswith("_"):
                continue
            if QT_OVERRIDE.match(stmt.name):
                qt.append(stmt.name)
                continue
            members[stmt.name] = _function_entry(stmt)
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for name in (n for t in targets for n in _target_names(t)):
                if name.startswith("_"):
                    continue
                value = stmt.value
                if isinstance(value, ast.Call) and ast.unparse(value.func) == "Signal":
                    members[name] = {"kind": "signal", "args": [ast.unparse(a) for a in value.args], "line": stmt.lineno}
                elif isinstance(stmt, ast.AnnAssign):
                    members[name] = {"kind": "field", "type": ast.unparse(stmt.annotation),
                                     "default": _short(value), "line": stmt.lineno}
                else:
                    members[name] = {"kind": "attribute", "value": _short(value), "line": stmt.lineno}
    return members, sorted(qt), init


def _class_entry(source: Source, module: str, cls: ast.ClassDef, seen: frozenset[str] = frozenset()) -> dict[str, Any]:
    members, qt, init = _own_members(cls)
    inherited: dict[str, str] = {}
    mod = source.modules[module]
    for base in cls.bases:
        if isinstance(base, ast.Name) and base.id.startswith("_") and base.id not in seen:
            node = mod.defs.get(base.id)
            if isinstance(node, ast.ClassDef):
                parent = _class_entry(source, module, node, seen | {cls.name})
                for name, info in parent["members"].items():
                    if name not in members:
                        members[name] = dict(info, via=info.get("via", base.id))
                        inherited[name] = info.get("via", base.id)
                qt = sorted(set(qt) | set(parent["qt_overrides"]))
                if init is None and parent.get("init") is not None:
                    init = dict(parent["init"], via=parent["init"].get("via", base.id))
    decorators = _decorators(cls)
    bases = [ast.unparse(b) for b in cls.bases]
    kind = "class"
    if any("Enum" in b for b in bases):
        kind = "enum"
    elif any(d.startswith("dataclass") for d in decorators):
        kind = "dataclass"
    elif any(b in ("Exception", "ValueError") or b.endswith("Error") for b in bases):
        kind = "exception"
    elif any(b == "Protocol" for b in bases):
        kind = "protocol"
    return {
        "kind": kind,
        "bases": bases,
        "decorators": decorators,
        "doc": _first_line(cls),
        "line": cls.lineno,
        "init": init,
        "members": dict(sorted(members.items())),
        "qt_overrides": qt,
    }


def _entry(source: Source, qualname: str, tier: str) -> dict[str, Any]:
    module, _, name = qualname.rpartition(".")
    mod = source.modules.get(module)
    if mod is None or name not in mod.defs:
        raise ToolError(f"Definition nicht gefunden: {qualname}")
    node = mod.defs[name]
    if isinstance(node, ast.ClassDef):
        entry = _class_entry(source, module, node)
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        entry = dict(_function_entry(node), kind="function")
    else:
        value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
        annotation = ast.unparse(node.annotation) if isinstance(node, ast.AnnAssign) else ""
        entry = {"kind": "constant", "value": _short(value), "type": annotation, "line": node.lineno}
    entry.update(module=module, file=mod.rel, tier=tier)
    return entry


# ════════════════════════════════════════════════════════════════════ Formate
class _Lit:
    """Kleiner, sicherer Auswerter für Literale und Registerbausteine."""

    def __init__(self, env: dict[str, Any]) -> None:
        self.env = env

    def __call__(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, (ast.Tuple, ast.List)):
            return [self(e) for e in node.elts]
        if isinstance(node, ast.Set):
            return sorted({self(e) for e in node.elts}, key=str)
        if isinstance(node, ast.Dict):
            out: dict[str, Any] = {}
            for key, value in zip(node.keys, node.values):
                if key is None:
                    out.update(self(value))
                else:
                    out[self(key)] = self(value)
            return out
        if isinstance(node, ast.Name):
            if node.id in self.env:
                return self.env[node.id]
            if node.id in ("str", "int", "float", "bool", "list", "dict"):
                return node.id
            raise ToolError(f"Unbekannter Name im Register: {node.id}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return sorted(set(self(node.left)) | set(self(node.right)), key=str)
        if isinstance(node, ast.Lambda):
            return "<validate>"
        if isinstance(node, ast.Call):
            func = ast.unparse(node.func)
            if func == "opt":
                spec: dict[str, Any] = {"types": [self(a) for a in node.args]}
                for kw in node.keywords:
                    if kw.arg == "values":
                        spec["values"] = self(kw.value)
                    elif kw.arg == "validate":
                        spec["validated"] = True
                return spec
            if func in ("frozenset", "set", "tuple", "list"):
                return sorted(set(self(node.args[0])), key=str) if node.args else []
            if func == "ElementType":
                fields = ("name", "family", "fields", "required", "options", "children", "hosts_pages", "builder")
                data: dict[str, Any] = {"fields": [], "required": [], "options": None, "children": "none",
                                        "hosts_pages": False}
                for key, arg in zip(fields, node.args):
                    data[key] = self(arg)
                for kw in node.keywords:
                    data[kw.arg] = self(kw.value)  # type: ignore[index]
                return data
        raise ToolError(f"Nicht auswertbarer Registerausdruck: {ast.unparse(node)[:60]}")


def _module_env(mod: Module) -> dict[str, Any]:
    env: dict[str, Any] = {}
    lit = _Lit(env)
    for stmt in mod.tree.body:
        if isinstance(stmt, ast.Assign):
            try:
                value = lit(stmt.value)
            except ToolError:
                continue
            for target in stmt.targets:
                names = _target_names(target)
                if len(names) == 1 and isinstance(target, ast.Name):
                    env[names[0]] = value
                elif isinstance(value, list) and len(value) == len(names):
                    env.update(zip(names, value))
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            try:
                env[stmt.target.id] = lit(stmt.value)
            except ToolError:
                continue
    return env


def _builtin_registry(source: Source) -> tuple[dict[str, Any], dict[str, Any]]:
    mod = source.modules["dynamic_settings_widget.core.registry"]
    env = _module_env(mod)
    func = mod.defs.get("builtin_types")
    if not isinstance(func, ast.FunctionDef):
        raise ToolError("core/registry.py: builtin_types() fehlt")
    local = dict(env)
    lit = _Lit(local)
    elements: dict[str, Any] = {}
    widgets: dict[str, Any] = {}
    for stmt in func.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            if ast.unparse(stmt.value) != "TypeRegistry()":  # das Register selbst ist kein Literal
                local[stmt.targets[0].id] = lit(stmt.value)
        elif isinstance(stmt, ast.For):
            items = lit(stmt.iter)
            if isinstance(stmt.target, ast.Name):
                for item in items:
                    name = item.pop("name")
                    elements[name] = {k: v for k, v in sorted(item.items()) if k != "builder"}
            else:
                for name, datatypes, options in items:
                    widgets[name] = {"datatypes": sorted(datatypes), "options": options}
    return dict(sorted(elements.items())), dict(sorted(widgets.items()))


def _dataclass_fields(mod: Module, name: str) -> dict[str, str]:
    node = mod.defs[name]
    assert isinstance(node, ast.ClassDef)
    return {s.target.id: _short(s.value) for s in node.body
            if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and not s.target.id.startswith("_")}


def _dict_keys(mod: Module, name: str) -> list[str]:
    node = mod.defs[name]
    value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
    if not isinstance(value, ast.Dict):
        raise ToolError(f"{mod.rel}: {name} ist kein Dict-Literal")
    return [k.value for k in value.keys if isinstance(k, ast.Constant)]  # type: ignore[union-attr]


def _literal_sets_in_call(mod: Module, function: str, callee: str) -> list[list[str]]:
    node = mod.defs[function]
    found = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and ast.unparse(sub.func) == callee:
            for arg in sub.args:
                if isinstance(arg, ast.Set):
                    found.append(sorted(e.value for e in arg.elts if isinstance(e, ast.Constant)))
    return found


def _override_top_fields(mod: Module) -> list[str]:
    node = mod.defs["apply_override"]
    for sub in ast.walk(node):
        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Sub) and isinstance(sub.right, ast.Set):
            return sorted(e.value for e in sub.right.elts if isinstance(e, ast.Constant))
    raise ToolError("core/overrides.py: Feldliste in apply_override nicht gefunden")


def _consumed_options(source: Source) -> tuple[set[str], bool]:
    """Optionsnamen, die der Code tatsächlich liest; ``True``, wenn Sound alle Optionen weiterreicht."""
    readers = ("option", "get", "_keep", "keep", "_configured")
    names: set[str] = set()
    spread = False
    for name, mod in source.modules.items():
        if name.startswith(APPLICATION_PACKAGES) or name == "dynamic_settings_widget.core.registry":
            continue
        tuples: dict[str, list[str]] = {}  # lokale Namenstupel wie number = ("inline_edit",)
        for sub in ast.walk(mod.tree):
            if isinstance(sub, ast.Assign) and len(sub.targets) == 1:
                pairs = [(sub.targets[0], sub.value)]
                if isinstance(sub.targets[0], ast.Tuple) and isinstance(sub.value, ast.Tuple):
                    pairs = list(zip(sub.targets[0].elts, sub.value.elts))
                for target, value in pairs:
                    if isinstance(target, ast.Name) and isinstance(value, ast.Tuple):
                        tuples[target.id] = [e.value for e in value.elts
                                             if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        for sub in ast.walk(mod.tree):
            if isinstance(sub, ast.Call):
                func = sub.func.attr if isinstance(sub.func, ast.Attribute) else ast.unparse(sub.func)
                if func in readers:
                    names.update(a.value for a in sub.args if isinstance(a, ast.Constant) and isinstance(a.value, str))
                    for arg in sub.args:
                        if isinstance(arg, ast.Starred) and isinstance(arg.value, ast.Name):
                            names.update(tuples.get(arg.value.id, []))
            elif isinstance(sub, ast.Subscript) and "options" in ast.unparse(sub.value):
                if isinstance(sub.slice, ast.Constant) and isinstance(sub.slice.value, str):
                    names.add(sub.slice.value)
            elif isinstance(sub, ast.Dict) and None in sub.keys and name.endswith("ui.builders"):
                spread = spread or any("element.options" in ast.unparse(v) for k, v in zip(sub.keys, sub.values) if k is None)
    return names, spread


def _schema_summary(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"{path.name}: nicht lesbar ({exc})") from exc
    return {
        "id": data.get("$id"),
        "dialect": data.get("$schema"),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "required": sorted(data.get("required", [])),
        "properties": sorted(data.get("properties", {})),
        "pattern_properties": sorted(data.get("patternProperties", {})),
        "defs": sorted(data.get("$defs", {})),
    }


def build_formats(source: Source) -> dict[str, Any]:
    m = source.modules
    datatypes_mod = m["dynamic_settings_widget.core.datatypes"]
    env = _module_env(datatypes_mod)
    presentation = m["dynamic_settings_widget.core.presentation"]
    p_env = _module_env(presentation)
    conditions = _module_env(m["dynamic_settings_widget.core.conditions"])
    overrides = m["dynamic_settings_widget.core.overrides"]
    o_env = _module_env(overrides)
    parser = _module_env(m["dynamic_settings_widget.core.parser"])
    catalog = m["dynamic_settings_widget.core.catalog"]
    elements, widgets = _builtin_registry(source)
    catalog_sets = _literal_sets_in_call(catalog, "_check_catalog", "_fields")
    layout_sets = _literal_sets_in_call(catalog, "load_catalog_layout", "_fields")
    schemas_dir = source.src / PACKAGE / "data"
    return {
        "datatypes": dict(sorted(env["DEFAULT_WIDGETS"].items())),
        "constraint_fields": _dataclass_fields(datatypes_mod, "Constraints"),
        "constraints_by_datatype": {k: sorted(v) for k, v in sorted(env["APPLICABLE"].items())},
        "max_safe_int": "2**53",
        "element_types": elements,
        "widgets": widgets,
        "presentation": {
            "fields": _dataclass_fields(presentation, "Presentation"),
            "enums": {k: list(v) for k, v in sorted(p_env["ENUMS"].items())},
            "maps": list(p_env["MAPS"]),
        },
        "conditions": {
            "operators": _dict_keys(m["dynamic_settings_widget.core.conditions"], "OPERATORS"),
            "status_names": list(conditions["STATUS_NAMES"]),
            "value_sources": list(conditions["VALUE_SOURCES"]),
        },
        "override": {
            "format": o_env["OVERRIDE_FORMAT"],
            "operations": {k: {"required": sorted(v[0]), "optional": sorted(v[1])}
                           for k, v in o_env["_OPERATIONS"].items()},
            "protected_fields": sorted(o_env["_PROTECTED_FIELDS"]),
            "protected_options": sorted(o_env["_PROTECTED_OPTIONS"]),
            "document_fields": _override_top_fields(overrides),
        },
        "definition": {
            "format": parser["FORMAT"],
            "version": parser["FORMAT_VERSION"],
            "max_depth": parser["MAX_DEPTH"],
            "document_fields": sorted(parser["_DOC_FIELDS"]),
            "common_element_fields": sorted(parser["_COMMON_FIELDS"]),
            "override_env": _module_env(m["dynamic_settings_widget.core.loader"])["OVERRIDE_ENV"],
        },
        "catalog": {
            "format": _module_env(catalog)["CATALOG_FORMAT"],
            "document_fields": catalog_sets[0] if catalog_sets else [],
        },
        "layout": {
            "format": _module_env(catalog)["LAYOUT_FORMAT"],
            "document_fields": layout_sets[0] if layout_sets else [],
        },
        "schemas": {name: _schema_summary(schemas_dir / name) for name in SCHEMA_FILES},
    }


# ════════════════════════════════════════════════════════════════════ Inventar
def _tests_mentioning(root: Path, names: Iterable[str]) -> dict[str, list[str]]:
    texts = {p.name: p.read_text(encoding="utf-8") for p in sorted((root / "tests").glob("*.py"))}
    out = {}
    for name in names:
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        out[name] = [file for file, text in texts.items() if pattern.search(text)]
    return out


def build_inventory(root: Path) -> dict[str, Any]:
    source = Source(root)
    init = source.modules[PACKAGE]
    version = _module_env(init).get("__version__", "")
    namespaces: dict[str, Any] = {}
    tiers: dict[str, str] = {}

    def add_namespace(name: str, tier: str) -> None:
        exports = source.exports(name)
        namespaces[name] = {"tier": tier, "all": source.modules[name].all_kind,
                            "file": source.modules[name].rel, "exports": exports}
        if tier == "internal":
            return
        for target in exports.values():
            if not target.startswith("module:") and target.startswith(PACKAGE + "."):
                tiers.setdefault(target, tier)

    add_namespace(PACKAGE, "stable")
    for name in PUBLIC_SUBPACKAGES:
        add_namespace(name, "subpackage")
    for name in sorted(source.modules):
        mod = source.modules[name]
        if name.startswith("dynamic_settings_widget.standalone.") and mod.all_kind == "literal":
            add_namespace(name, "standalone-file")
    for name in INTERNAL_ALL_MODULES:
        add_namespace(name, "internal")
    for qualname in INDIRECT:
        tiers.setdefault(qualname, "indirect")

    entries = {q: _entry(source, q, tiers[q]) for q in sorted(tiers)}
    for qualname, entry in entries.items():
        entry["exported_as"] = sorted(f"{ns}.{n}" for ns, data in namespaces.items()
                                      for n, t in data["exports"].items() if t == qualname)
        if qualname in INDIRECT:
            entry["indirect_reason"] = INDIRECT[qualname]
    names = sorted({q.rpartition(".")[2] for q in entries})
    mentions = _tests_mentioning(root, names)
    for qualname, entry in entries.items():
        entry["tests"] = mentions[qualname.rpartition(".")[2]]

    files = sorted(p for p in (source.src / PACKAGE).rglob("*") if p.is_file() and p.suffix in (".py", ".json")
                   and "__pycache__" not in p.parts)
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    application = sorted(n for n in source.modules if n.startswith(APPLICATION_PACKAGES))
    implementation = sorted(
        n for n in source.modules
        if n not in namespaces and not n.startswith(APPLICATION_PACKAGES)
    )
    return {
        "inventory_version": INVENTORY_VERSION,
        "package": PACKAGE,
        "version": version,
        "generator": "docs/reference/tools/check_reference.py",
        "namespaces": namespaces,
        "entries": entries,
        "implementation_modules": implementation,
        "application_modules": application,
        "formats": build_formats(source),
        "sources": hashes,
    }


def dump(inventory: dict[str, Any]) -> str:
    return json.dumps(inventory, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


# ════════════════════════════════════════════════════════════════════ Prüfungen
class Report:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def add(self, check: str, ok: bool, detail: str) -> None:
        self.checks.append({"check": check, "ok": ok, "detail": detail})

    @property
    def failures(self) -> list[dict[str, Any]]:
        return [c for c in self.checks if not c["ok"]]


def check_schemas(inv: dict[str, Any], root: Path, report: Report) -> None:
    f = inv["formats"]
    data = root / "src" / PACKAGE / "data"
    schema = {name: json.loads((data / name).read_text(encoding="utf-8")) for name in SCHEMA_FILES}
    definition, override = schema["settings_definition.schema.json"], schema["settings_override.schema.json"]
    catalog, layout = schema["settings_catalog.schema.json"], schema["settings_layout.schema.json"]
    D = definition["$defs"]

    def same(check: str, schema_values: Iterable[Any], code_values: Iterable[Any]) -> None:
        a, b = sorted(set(schema_values), key=str), sorted(set(code_values), key=str)
        report.add(check, a == b, "übereinstimmend" if a == b else
                   f"nur Schema: {sorted(set(a) - set(b), key=str)} · nur Code: {sorted(set(b) - set(a), key=str)}")

    datatypes = list(f["datatypes"])
    same("schema/definition: datatype", D["elementBody"]["properties"]["datatype"]["enum"], datatypes)
    entry = catalog["properties"]["entries"]["additionalProperties"]["oneOf"][0]["properties"]
    same("schema/catalog: datatype", entry["datatype"]["enum"], datatypes)
    same("schema/definition: apply", D["elementBody"]["properties"]["apply"]["enum"], ["manual", "immediate", "explicit"])
    same("schema/catalog: apply", entry["apply"]["enum"], ["manual", "immediate", "explicit"])
    same("schema/definition: Dokumentfelder", definition["properties"], f["definition"]["document_fields"])
    same("schema/override: Dokumentfelder", override["properties"], f["override"]["document_fields"])
    same("schema/catalog: Dokumentfelder", catalog["properties"], f["catalog"]["document_fields"])
    same("schema/layout: Dokumentfelder", layout["properties"], f["layout"]["document_fields"])
    element_fields = set(f["definition"]["common_element_fields"])
    for spec in f["element_types"].values():
        element_fields |= set(spec["fields"])
    same("schema/definition: Elementfelder", D["elementBody"]["properties"], element_fields)
    same("schema/definition: Editor-Beispiele", D["elementBody"]["properties"]["widget"].get("examples", []), f["widgets"])

    registered: dict[str, Any] = {}
    sound = set()
    for owner in (*f["element_types"].values(), *f["widgets"].values()):
        for name, spec in (owner.get("options") or {}).items():
            registered.setdefault(name, spec)
    sound = set(f["widgets"]["sound_selection"]["options"])
    plain = {n for n in registered if n not in sound or any(
        n in (o.get("options") or {}) for k, o in {**f["element_types"], **f["widgets"]}.items() if k != "sound_selection")}
    same("schema/definition: Optionen", D["options"]["properties"], plain)
    same("schema/definition: Soundoptionen", D["soundOptions"]["properties"], sound)
    same("schema/layout: Optionen", layout["$defs"]["options"]["properties"], plain)
    for name, prop in D["options"]["properties"].items():
        values = registered.get(name, {}).get("values")
        if values is not None:
            same(f"schema/definition: Optionswerte {name}", prop.get("enum", []), values)

    pres = f["presentation"]
    for label, sch in (("definition", definition), ("layout", layout), ("override", override)):
        props = sch["$defs"]["presentation"]["properties"]
        same(f"schema/{label}: presentation", props, [*pres["fields"], *pres["maps"]])
        for key, values in pres["enums"].items():
            same(f"schema/{label}: presentation.{key}", props[key]["enum"], values)
    same("schema/definition: settingPresentation", D["settingPresentation"]["properties"], pres["fields"])
    same("schema/override: presentationPatch", override["$defs"]["presentationPatch"]["properties"],
         [*pres["fields"], *pres["maps"]])

    cond = f["conditions"]
    for label, sch in (("definition", definition), ("layout", layout)):
        variants = sch["$defs"]["condition"]["oneOf"]
        leaf = next(v for v in variants if "setting" in v.get("properties", {}))
        status = next(v for v in variants if "status" in v.get("properties", {}))
        same(f"schema/{label}: Bedingungsoperatoren", set(leaf["properties"]) - {"setting", "of"}, cond["operators"])
        same(f"schema/{label}: Bedingung of", leaf["properties"]["of"]["enum"], cond["value_sources"])
        same(f"schema/{label}: Adapterstatus", status["properties"]["status"]["enum"], cond["status_names"])

    ops: dict[str, set[str]] = {}
    for variant in override["properties"]["operations"]["items"]["oneOf"]:
        op = variant["properties"]["op"]
        for name in op.get("enum", [op.get("const")]):
            ops[name] = set(variant["properties"]) - {"op"}
    same("schema/override: Operationen", ops, f["override"]["operations"])
    for name, spec in f["override"]["operations"].items():
        if name in ops:
            same(f"schema/override: Felder {name}", ops[name], [*spec["required"], *spec["optional"]])

    consumed, spread = _consumed_options(Source(root))
    unused = sorted(n for n in registered if n not in consumed and not (spread and n in sound))
    report.add("code: registrierte Optionen werden gelesen", not unused,
               "alle gelesen" if not unused else f"nicht gelesen: {unused}")


def _sections(paths: Iterable[Path]) -> tuple[dict[str, list[tuple[str, str]]], dict[str, str]]:
    """Marker → [(Datei, Abschnittstext)] sowie Exportabschnitte."""
    refs: dict[str, list[tuple[str, str]]] = {}
    exports: dict[str, str] = {}
    for path in paths:
        text = path.read_text(encoding="utf-8")
        marks = list(MARKER.finditer(text))
        for index, mark in enumerate(marks):
            end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
            body = text[mark.end():end]
            if mark.group(1) == "ref":
                refs.setdefault(mark.group(2), []).append((path.name, body))
            else:
                exports[mark.group(2)] = exports.get(mark.group(2), "") + body
    return refs, exports


def _mentioned(name: str, text: str) -> bool:
    return re.search(rf"`(?:[A-Za-z_][\w.]*\.)?{re.escape(name)}\b", text) is not None


def check_coverage(inv: dict[str, Any], root: Path, report: Report) -> dict[str, Any]:
    reference = root / "docs" / "reference"
    files = sorted(reference.glob("*.md"))
    refs, exports = _sections(files)
    coverage: dict[str, Any] = {"entries": 0, "entries_documented": 0, "members": 0, "members_documented": 0,
                                "params": 0, "params_documented": 0, "exports": 0, "exports_documented": 0,
                                "gaps": []}
    gaps: list[str] = coverage["gaps"]

    for ns, data in inv["namespaces"].items():
        body = exports.get(ns)
        for name in data["exports"]:
            coverage["exports"] += 1
            if body is not None and _mentioned(name, body):
                coverage["exports_documented"] += 1
            else:
                gaps.append(f"Export nicht dokumentiert: {ns}.{name}")

    shared = {k[len("shared:"):]: "\n".join(b for _, b in v) for k, v in refs.items() if k.startswith("shared:")}
    for qualname, entry in inv["entries"].items():
        coverage["entries"] += 1
        sections = refs.get(qualname)
        if not sections:
            gaps.append(f"Eintrag ohne Abschnitt: {qualname}")
            continue
        if len(sections) > 1:
            gaps.append(f"Eintrag mehrfach dokumentiert: {qualname} ({', '.join(f for f, _ in sections)})")
        coverage["entries_documented"] += 1
        body = sections[0][1]
        params = list(entry.get("params", []))
        if entry.get("init"):
            params += entry["init"]["params"]
        for member, info in entry.get("members", {}).items():
            coverage["members"] += 1
            text = body + "\n" + shared.get(info.get("via", ""), "")
            if _mentioned(member, text):
                coverage["members_documented"] += 1
            else:
                gaps.append(f"Mitglied nicht dokumentiert: {qualname}.{member}")
            if info.get("kind") in ("method", "classmethod", "staticmethod") and not info.get("via"):
                for param in info.get("params", []):
                    coverage["params"] += 1
                    if re.search(rf"\b{re.escape(param)}\b", body):
                        coverage["params_documented"] += 1
                    else:
                        gaps.append(f"Parameter nicht dokumentiert: {qualname}.{member}({param})")
        init_via = (entry.get("init") or {}).get("via", "")
        for param in params:
            coverage["params"] += 1
            if re.search(rf"\b{re.escape(param)}\b", body + "\n" + shared.get(init_via, "")):
                coverage["params_documented"] += 1
            else:
                gaps.append(f"Parameter nicht dokumentiert: {qualname}({param})")
        if entry["tier"] == "indirect" and "indirekt" not in body.lower():
            gaps.append(f"Indirekter Typ nicht als „indirekt“ gekennzeichnet: {qualname}")

    known = set(inv["entries"]) | {f"shared:{n}" for n in shared}
    for marker in refs:
        if marker not in known:
            gaps.append(f"Abschnitt ohne Inventareintrag (veraltet?): {marker}")
    for ns in exports:
        if ns not in inv["namespaces"]:
            gaps.append(f"Exportabschnitt ohne Namespace (veraltet?): {ns}")

    report.add("referenz: Exporte", coverage["exports"] == coverage["exports_documented"],
               f"{coverage['exports_documented']}/{coverage['exports']}")
    report.add("referenz: Einträge", coverage["entries"] == coverage["entries_documented"],
               f"{coverage['entries_documented']}/{coverage['entries']}")
    report.add("referenz: Mitglieder", coverage["members"] == coverage["members_documented"],
               f"{coverage['members_documented']}/{coverage['members']}")
    report.add("referenz: Parameter", coverage["params"] == coverage["params_documented"],
               f"{coverage['params_documented']}/{coverage['params']}")
    report.add("referenz: Struktur", not [g for g in gaps if "veraltet" in g or "mehrfach" in g or "indirekt" in g],
               "Marker eindeutig und aktuell")
    return coverage


def check_formats_doc(inv: dict[str, Any], root: Path, report: Report) -> list[str]:
    path = root / "docs" / "reference" / "formate.md"
    if not path.exists():
        report.add("formate: Dokument", False, "docs/reference/formate.md fehlt")
        return ["formate.md fehlt"]
    text = path.read_text(encoding="utf-8")
    f = inv["formats"]
    names: set[str] = set(f["datatypes"]) | set(f["constraint_fields"]) | set(f["element_types"]) | set(f["widgets"])
    for owner in (*f["element_types"].values(), *f["widgets"].values()):
        names |= set(owner.get("options") or {})
    names |= set(f["presentation"]["fields"]) | set(f["presentation"]["maps"])
    for values in f["presentation"]["enums"].values():
        names |= set(values)
    names |= set(f["conditions"]["operators"]) | set(f["conditions"]["status_names"]) | set(f["conditions"]["value_sources"])
    names |= set(f["override"]["operations"]) | set(f["override"]["protected_fields"]) | set(f["override"]["protected_options"])
    names |= set(f["definition"]["document_fields"]) | set(f["definition"]["common_element_fields"])
    names |= set(f["catalog"]["document_fields"]) | set(f["layout"]["document_fields"])
    names |= {f["definition"]["format"], f["override"]["format"], f["catalog"]["format"], f["layout"]["format"],
              f["definition"]["override_env"], *SCHEMA_FILES}
    missing = sorted(n for n in names if f"`{n}`" not in text and f"`{n}" not in text)
    report.add("formate: Abdeckung", not missing, f"{len(names) - len(missing)}/{len(names)}"
               + (f" · fehlend: {missing}" if missing else ""))
    return [f"Formatname nicht dokumentiert: {n}" for n in missing]


def check_hygiene(root: Path, report: Report) -> list[str]:
    docs = root / "docs"
    paths = sorted([*(docs / "developer-guide").rglob("*.md"), *(docs / "reference").rglob("*.md")])
    paths += [docs / n for n in ("ARCHITEKTUR.md", "DEFINITIONSFORMAT.md", "EDITOR_VERTRAG.md", "ERWEITERN.md",
                                 "KATALOG_LAYOUT.md", "TYPENKATALOG.md") if (docs / n).exists()]
    problems: list[str] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        for target in LINK.findall(text):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not (path.parent / target).exists():
                problems.append(f"{rel}: Link ohne Ziel {target}")
        for number, block in enumerate(JSON_BLOCK.findall(text), start=1):
            try:
                json.loads(block)
            except ValueError as exc:
                problems.append(f"{rel}: JSON-Block {number} ungültig ({exc})")
        for line_no, line in enumerate(text.splitlines(), start=1):
            if PRIVATE_PATH.search(line):
                problems.append(f"{rel}:{line_no}: lokaler/privater Pfad")
    report.add("dokumente: Links, JSON, private Pfade", not problems, f"{len(paths)} Dateien"
               + (f" · {len(problems)} Problem(e)" if problems else ""))
    return problems


def runtime_check(inv: dict[str, Any], root: Path, report: Report) -> None:
    sys.path.insert(0, str(root / "src"))
    try:
        import importlib

        for ns, data in inv["namespaces"].items():
            module = importlib.import_module(ns)
            actual = sorted(getattr(module, "__all__", []))
            expected = sorted(data["exports"])
            report.add(f"laufzeit: {ns}.__all__", actual == expected,
                       "übereinstimmend" if actual == expected else
                       f"nur Laufzeit: {sorted(set(actual) - set(expected))} · nur AST: {sorted(set(expected) - set(actual))}")
    except ImportError as exc:
        raise ToolError(f"Laufzeitprüfung nicht möglich: {exc}") from exc
    finally:
        sys.path.pop(0)


# ════════════════════════════════════════════════════════════════════ Ablauf
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3],
                        help="Projektwurzel (Standard: aus dem Skriptpfad abgeleitet)")
    parser.add_argument("--write-inventory", action="store_true", help="Inventar neu schreiben und dann prüfen")
    parser.add_argument("--report", type=Path, help="Prüfbericht als JSON schreiben")
    parser.add_argument("--runtime-check", action="store_true",
                        help="zusätzlich Exportlisten zur Laufzeit vergleichen (benötigt PySide6)")
    parser.add_argument("--quiet", action="store_true", help="nur Zusammenfassung und Fehler ausgeben")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / "docs" / "reference" / "api_inventory.json"
    try:
        inventory = build_inventory(root)
        text = dump(inventory)
        if args.write_inventory:
            target.write_text(text, encoding="utf-8", newline="\n")
        report = Report()
        if not target.exists():
            report.add("inventar: aktuell", False, "docs/reference/api_inventory.json fehlt (--write-inventory)")
        else:
            current = target.read_text(encoding="utf-8")
            drift = current != text
            detail = "identisch" if not drift else "abweichend – Quellen oder Generator geändert (--write-inventory)"
            if drift:
                try:
                    old = json.loads(current)
                    changed = sorted(k for k in set(old) | set(inventory) if old.get(k) != inventory.get(k))
                    detail += f"; betroffene Schlüssel: {changed}"
                except ValueError:
                    detail += "; Datei ist kein gültiges JSON"
            report.add("inventar: aktuell", not drift, detail)
        check_schemas(inventory, root, report)
        coverage = check_coverage(inventory, root, report)
        gaps = list(coverage["gaps"])
        gaps += check_formats_doc(inventory, root, report)
        gaps += check_hygiene(root, report)
        if args.runtime_check:
            runtime_check(inventory, root, report)
    except ToolError as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 2
    except (KeyError, StopIteration) as exc:
        print(f"FEHLER: Struktur nicht wie erwartet ({exc!r})", file=sys.stderr)
        return 2

    for check in report.checks:
        if not args.quiet or not check["ok"]:
            print(f"{'OK  ' if check['ok'] else 'FAIL'} {check['check']}: {check['detail']}")
    for gap in gaps:
        print(f"  - {gap}")
    entries = inventory["entries"]
    print(
        f"Zusammenfassung: {len(inventory['namespaces'])} Namespaces, {len(entries)} Einträge, "
        f"{coverage['members']} Mitglieder, {coverage['params']} Parameter, "
        f"{len(report.failures)} fehlgeschlagene Prüfung(en), {len(gaps)} Lücke(n)"
    )
    if args.report:
        args.report.write_text(json.dumps({"checks": report.checks, "coverage": coverage, "gaps": gaps},
                                          ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if report.failures or gaps else 0


if __name__ == "__main__":
    sys.exit(main())
