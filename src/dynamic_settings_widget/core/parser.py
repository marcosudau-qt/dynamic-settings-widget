"""Strikte Auswertung der JSON-Definition zu einem :class:`SettingsTree`."""

from __future__ import annotations

import json
import math
from decimal import Decimal, InvalidOperation
import re
from pathlib import Path
from typing import Any

from . import conditions
from .common import UNSET
from .datatypes import (
    CONSTRAINT_FIELDS,
    DATATYPES,
    DEFAULT_WIDGETS,
    check_constraints,
    editor_representation_error,
    validate_value,
)
from .diagnostics import DefinitionError, Diagnostics
from .model import (
    ROOT_ID,
    ActionRef,
    AuthField,
    AuthSpec,
    Binding,
    CatchAll,
    ChoicesSource,
    Element,
    ScopeRef,
    SettingsTree,
    sort_children,
)
from .registry import ElementType, TypeRegistry
from .presentation import check_presentation, resolve_presentation

FORMAT = "dynamic-settings"
FORMAT_VERSION = 1
MAX_DEPTH = 40

ID_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*")
NAME_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-]*")

_DOC_FIELDS = {"$schema", "format", "version", "title", "description", "adapters", "default_adapter", "root", "presentation"}
_COMMON_FIELDS = {
    "id", "name", "type", "label", "description", "help", "order",
    "visible", "enabled", "read_only", "permission", "options", "children", "presentation",
}  # fmt: skip


def load_json(path: str | Path) -> Any:
    """Liest JSON strikt (keine doppelten Schlüssel, kein NaN/Infinity)."""
    source = str(path)
    diag = Diagnostics(source)

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in items:
            if key in out:
                raise ValueError(f"Schlüssel „{key}“ ist doppelt vorhanden")
            out[key] = value
        return out

    def constant(name: str) -> Any:
        raise ValueError(f"{name} ist kein gültiger JSON-Wert")

    def number(token: str) -> float:
        value = float(token)
        try:
            representable = math.isfinite(value) and Decimal(token) == Decimal(repr(value))
        except InvalidOperation:
            representable = False
        if not representable:
            raise ValueError("Dezimalzahl liegt außerhalb der darstellbaren Präzision")
        return value

    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    except OSError as exc:
        diag.error("file", f"Datei kann nicht gelesen werden: {exc.strerror or exc}")
    except UnicodeDecodeError:
        diag.error("file", "Datei ist nicht UTF-8-kodiert")
    except json.JSONDecodeError as exc:
        diag.error("json", f"Kein gültiges JSON: {exc.msg}", f"Zeile {exc.lineno}, Spalte {exc.colno}")
    except RecursionError:
        diag.error("json", "JSON ist zu tief verschachtelt")
    except ValueError as exc:
        diag.error("json", f"Kein gültiges JSON: {exc}")
    raise DefinitionError(diag.items)


def check_header(raw: Any, expected: str, diag: Diagnostics) -> bool:
    if not isinstance(raw, dict):
        diag.error("format", "Die Datei muss ein JSON-Objekt enthalten")
        return False
    if raw.get("format") != expected:
        diag.error("format", f"„format“ muss {expected!r} sein, ist aber {raw.get('format')!r}")
        return False
    version = raw.get("version")
    if version != FORMAT_VERSION or isinstance(version, bool):
        diag.error("version", f"Formatversion {version!r} wird nicht unterstützt (erwartet {FORMAT_VERSION})")
        return False
    return True


def default_name(element_id: str) -> str:
    return element_id.rsplit(".", 1)[-1]


class Parser:
    def __init__(self, registry: TypeRegistry, diag: Diagnostics) -> None:
        self.registry = registry
        self.diag = diag
        self.adapters: dict[str, str] = {}
        self.default_adapter: str | None = None
        self.ids: dict[str, str] = {}

    # -- Dokument -----------------------------------------------------------------
    def document(self, raw: Any) -> SettingsTree | None:
        if not check_header(raw, FORMAT, self.diag):
            return None
        for key in raw.keys() - _DOC_FIELDS:
            if not key.startswith("x-"):
                self.diag.error("unknown-field", f"Unbekanntes Feld „{key}“ im Dokument")
        adapters = raw.get("adapters", {})
        if not isinstance(adapters, dict) or not all(isinstance(v, str) for v in adapters.values()):
            self.diag.error("adapters", "„adapters“ muss Adapternamen auf Beschreibungen abbilden")
            adapters = {}
        self.adapters = dict(adapters)
        default = raw.get("default_adapter")
        if default is not None and (not isinstance(default, str) or default not in self.adapters):
            self.diag.error("adapter", f"„default_adapter“ {default!r} ist nicht unter „adapters“ deklariert")
            default = None
        self.default_adapter = default
        title = raw.get("title", "Einstellungen")
        if not isinstance(title, str):
            self.diag.error("title", "„title“ muss Text sein")
            title = "Einstellungen"
        root_raw = raw.get("root")
        if not isinstance(root_raw, dict):
            self.diag.error("root", "„root“ muss ein Containerelement sein")
            return None
        root = self.element({"id": ROOT_ID, **root_raw}, None, "/", 0)
        if root is None:
            return None
        if root.id != ROOT_ID:
            self.diag.error("root", f"Das Wurzelelement trägt immer die ID {ROOT_ID!r}")
        if root.family != "container":
            self.diag.error("root", "Das Wurzelelement muss ein Container sein", "/")
        presentation = check_presentation(raw.get("presentation", {}), self.registry, self.diag, "/")
        tree = SettingsTree(root, title=title, adapters=self.adapters, default_adapter=self.default_adapter,
                            presentation=presentation)
        self.check_references(tree)
        return tree

    # -- Element ------------------------------------------------------------------
    def element(self, raw: Any, parent: Element | None, where: str, depth: int) -> Element | None:
        err = self.diag.error
        if depth > MAX_DEPTH:
            err("depth", f"Verschachtelung tiefer als {MAX_DEPTH} Ebenen", where)
            return None
        if not isinstance(raw, dict):
            err("element", f"Element muss ein Objekt sein, ist aber {raw!r}", where)
            return None
        element_id = raw.get("id")
        if not isinstance(element_id, str) or not ID_PATTERN.fullmatch(element_id):
            err("id", f"Ungültige oder fehlende „id“: {element_id!r}", where)
            return None
        name = raw.get("name", default_name(element_id))
        if parent is not None:
            where = (parent.path.rstrip("/") + "/" + str(name)) if isinstance(name, str) else where
        if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
            err("name", f"Ungültiger Pfadname {name!r} (erlaubt: Buchstaben, Ziffern, _ und -)", where)
            return None
        if element_id.startswith("auto."):
            err("id", "IDs mit „auto.“ sind für Metadatenelemente reserviert", where)
        if element_id in self.ids:
            err("duplicate-id", f"Die ID „{element_id}“ wird bereits unter {self.ids[element_id]} verwendet", where)
            return None
        self.ids[element_id] = where

        type_name = raw.get("type")
        etype = self.registry.elements.get(type_name) if isinstance(type_name, str) else None
        if etype is None:
            known = ", ".join(sorted(self.registry.elements))
            err("unknown-type", f"Unbekannter Elementtyp {type_name!r}. Bekannt: {known}", where)
            return None
        for key in raw.keys() - _COMMON_FIELDS - etype.fields:
            if not key.startswith("x-"):
                err("unknown-field", f"Feld „{key}“ ist für Typ {etype.name!r} nicht bekannt", where)
        for key in sorted(etype.required - raw.keys()):
            err("missing-field", f"Pflichtfeld „{key}“ fehlt", where)
        if parent is not None:
            ptype = self.registry.elements[parent.type]
            if etype.name == "page" and not ptype.hosts_pages:
                err("hierarchy", f"„page“ ist innerhalb von {parent.type!r} nicht zulässig (nur in Tab-Containern)", where)
            if ptype.children == "containers" and etype.family != "container":
                err("hierarchy", f"{parent.type!r} darf nur Container enthalten, nicht {etype.name!r}", where)

        element = Element(id=element_id, name=name, type=etype.name, family=etype.family, parent=parent)
        if "presentation" in raw:
            if element.is_setting or element.is_container:
                element.presentation = check_presentation(
                    raw["presentation"], self.registry, self.diag, where, setting=element.is_setting
                )
            else:
                err("presentation", "„presentation“ ist nur für Einstellungen und Container zulässig", where)
        for key in ("label", "description", "help"):
            value = raw.get(key, "")
            if isinstance(value, str):
                setattr(element, key, value)
            else:
                err("text", f"„{key}“ muss Text sein", where)
        order = raw.get("order")
        if order is not None:
            if isinstance(order, (int, float)) and not isinstance(order, bool):
                element.order = order
            else:
                err("order", "„order“ muss eine Zahl sein", where)
        for key, default in (("visible", True), ("enabled", True), ("read_only", False)):
            value = raw.get(key, default)
            problems = conditions.check_condition(value)
            for problem in problems:
                err("condition", f"„{key}“: {problem}", where)
            setattr(element, key, default if problems else value)
        if "permission" in raw:
            element.permission = self.scope(raw["permission"], "permission", where)
        self.options(element, raw.get("options", {}), etype, where)
        self.family_fields(element, raw, etype, where)

        children = raw.get("children", [])
        if not isinstance(children, list):
            err("children", "„children“ muss eine Liste sein", where)
            children = []
        if children and etype.children == "none":
            err("hierarchy", f"{etype.name!r} darf keine untergeordneten Elemente enthalten", where)
            children = []
        names: dict[str, str] = {}
        for index, child_raw in enumerate(children):
            child = self.element(child_raw, element, f"{where.rstrip('/')}/[{index}]", depth + 1)
            if child is None:
                continue
            if child.name in names:
                err("path-conflict", f"Layoutpfad {child.path} wird von „{names[child.name]}“ und „{child.id}“ belegt", where)
            names.setdefault(child.name, child.id)
            element.children.append(child)
        sort_children(element)
        return element

    # -- Teilstrukturen -------------------------------------------------------------
    def options(self, element: Element, raw: Any, etype: ElementType, where: str) -> None:
        if not isinstance(raw, dict):
            self.diag.error("options", "„options“ muss ein Objekt sein", where)
            return
        element.options = dict(raw)
        if etype.family != "setting":
            self.check_options(raw, etype.options, etype.name, where)

    def check_options(self, raw: dict[str, Any], specs: Any, owner: str, where: str) -> None:
        if specs is None:
            return
        for key, value in raw.items():
            if key not in specs:
                known = ", ".join(sorted(specs)) or "keine"
                self.diag.error("unknown-option", f"Option „{key}“ ist für {owner!r} unbekannt (bekannt: {known})", where)
            elif problem := specs[key].check(value):
                self.diag.error("option", f"Option „{key}“ {problem}, ist aber {value!r}", where)

    def adapter(self, raw: Any, what: str, where: str) -> str | None:
        if raw is None:
            if self.default_adapter is None:
                self.diag.error("adapter", f"{what}: kein Adapter angegeben und kein „default_adapter“ gesetzt", where)
            return self.default_adapter
        if not isinstance(raw, str) or raw not in self.adapters:
            known = ", ".join(sorted(self.adapters)) or "keine"
            self.diag.error("adapter", f"{what}: Adapter {raw!r} ist nicht deklariert (bekannt: {known})", where)
            return None
        return raw

    def only(self, raw: Any, allowed: set[str], what: str, where: str) -> bool:
        if not isinstance(raw, dict):
            self.diag.error("structure", f"{what} muss ein Objekt sein", where)
            return False
        extra = raw.keys() - allowed
        if extra:
            self.diag.error("unknown-field", f"{what}: unbekannte Felder {', '.join(sorted(extra))}", where)
        return True

    def scope(self, raw: Any, what: str, where: str) -> ScopeRef | None:
        if not self.only(raw, {"adapter", "scope"}, f"„{what}“", where):
            return None
        adapter = self.adapter(raw.get("adapter"), f"„{what}“", where)
        name = raw.get("scope")
        if not isinstance(name, str) or not name:
            self.diag.error("scope", f"„{what}“ benötigt „scope“", where)
            return None
        return ScopeRef(adapter, name) if adapter else None

    def action_ref(self, raw: Any, what: str, where: str) -> ActionRef | None:
        if isinstance(raw, str):
            raw = {"name": raw}
        if not self.only(raw, {"adapter", "name", "params", "params_from", "operation", "setting"}, what, where):
            return None
        operation, setting = raw.get("operation"), raw.get("setting")
        bound = "operation" in raw or "setting" in raw
        if bound and (
            not isinstance(operation, str) or not ID_PATTERN.fullmatch(operation)
            or operation.lower() == "set" or not isinstance(setting, str) or not ID_PATTERN.fullmatch(setting)
            or "name" in raw or "adapter" in raw
        ):
            self.diag.error("action", f"{what}: operation und setting benötigen IDs; Adapter und Name folgen der Bindung", where)
            return None
        name = operation if bound else raw.get("name")
        if not isinstance(name, str) or not name:
            self.diag.error("action", f"{what} benötigt „name“", where)
            return None
        adapter = raw.get("adapter")
        if adapter is not None:
            adapter = self.adapter(adapter, what, where)
            if adapter is None:
                return None
        params, params_from = raw.get("params", {}), raw.get("params_from", {})
        if not isinstance(params, dict) or not isinstance(params_from, dict) or not all(
            isinstance(v, str) for v in params_from.values()
        ):
            self.diag.error("action", f"{what}: params muss ein Objekt, params_from eine Zuordnung zu IDs sein", where)
            return None
        if any(re.search(r"passw|secret|token|credential|api[_-]?key", key, re.I) for key in params):
            self.diag.error("credentials", f"{what}: Zugangsdaten gehören nicht in Definitionen", where)
        if bound and (params.keys() | params_from.keys()) & {"key", "base_revision", "operation"}:
            self.diag.error("action", f"{what}: key, base_revision und operation stammen aus der Bindung", where)
        return ActionRef(adapter, name, dict(params), dict(params_from), operation, setting)

    def auth(self, raw: Any, where: str) -> AuthSpec | None:
        allowed = {"adapter", "scope", "mode", "locked_display", "fields"}
        if not self.only(raw, allowed, "„auth“", where):
            return None
        scope = self.scope({k: raw[k] for k in ("adapter", "scope") if k in raw}, "auth", where)
        mode = raw.get("mode", "credentials")
        if mode not in ("credentials", "external"):
            self.diag.error("auth", f"„mode“ muss credentials oder external sein, ist aber {mode!r}", where)
        display = raw.get("locked_display", "disabled")
        if display not in ("disabled", "hidden", "read_only"):
            self.diag.error("auth", f"„locked_display“ muss disabled, hidden oder read_only sein, ist aber {display!r}", where)
        fields: list[AuthField] = []
        raw_fields = raw.get("fields", [{"name": "key", "label": "Schlüssel"}])
        if not isinstance(raw_fields, list) or not raw_fields:
            self.diag.error("auth", "„fields“ muss eine nicht leere Liste sein", where)
            raw_fields = []
        for item in raw_fields:
            if not self.only(item, {"name", "label", "secret"}, "Authentifizierungsfeld", where):
                continue
            name, label, secret = item.get("name"), item.get("label", item.get("name")), item.get("secret", True)
            if not isinstance(name, str) or not name or not isinstance(label, str) or not isinstance(secret, bool):
                self.diag.error("auth", "Authentifizierungsfeld benötigt name (Text), label (Text), secret (bool)", where)
                continue
            fields.append(AuthField(name, label, secret))
        if len({f.name for f in fields}) != len(fields):
            self.diag.error("auth", "Feldnamen der Authentifizierung müssen eindeutig sein", where)
        if scope is None or not fields:
            return None
        return AuthSpec(scope, mode, display, tuple(fields))

    def binding(self, raw: Any, where: str) -> Binding | None:
        if isinstance(raw, str):
            raw = {"key": raw}
        if not self.only(raw, {"adapter", "key"}, "„bind“", where):
            return None
        adapter = self.adapter(raw.get("adapter"), "„bind“", where)
        key = raw.get("key")
        if not isinstance(key, str) or not key:
            self.diag.error("binding", "„bind“ benötigt „key“ (Text)", where)
            return None
        return Binding(adapter, key) if adapter else None

    def choices_source(self, raw: Any, what: str, where: str) -> ChoicesSource | None:
        if isinstance(raw, str):
            raw = {"list": raw}
        if not self.only(raw, {"adapter", "list"}, f"„{what}“", where):
            return None
        adapter = self.adapter(raw.get("adapter"), f"„{what}“", where)
        name = raw.get("list")
        if not isinstance(name, str) or not name:
            self.diag.error("choices", f"„{what}“ benötigt „list“", where)
            return None
        return ChoicesSource(adapter, name) if adapter else None

    # -- familienspezifische Felder ---------------------------------------------------
    def family_fields(self, element: Element, raw: dict[str, Any], etype: ElementType, where: str) -> None:
        if "auth" in etype.fields and "auth" in raw:
            element.auth = self.auth(raw["auth"], where)
        if "catch_all" in raw and "catch_all" in etype.fields:
            spec = raw["catch_all"]
            if self.only(spec, {"adapter", "include"}, "„catch_all“", where):
                adapter = self.adapter(spec.get("adapter"), "„catch_all“", where)
                include = spec.get("include", ["*"])
                if not isinstance(include, list) or not include or not all(isinstance(i, str) for i in include):
                    self.diag.error("catch-all", "„include“ muss eine Liste von Schlüsselmustern sein", where)
                elif adapter:
                    element.catch_all = CatchAll(adapter, tuple(include))
        if etype.family == "setting":
            self.setting(element, raw, where)
        if "action" in etype.fields and "action" in raw:
            element.action = self.action_ref(raw["action"], "„action“", where)
            confirm = raw.get("confirm", "")
            if isinstance(confirm, str):
                element.confirm = confirm
            else:
                self.diag.error("action", "„confirm“ muss Text sein", where)
        if "text" in etype.fields:
            text = raw.get("text", "")
            if isinstance(text, str):
                element.text = text
            else:
                self.diag.error("text", "„text“ muss Text sein", where)
            if "source" in raw:
                element.source = self.info_source(element, raw["source"], where)

    def info_source(self, element: Element, raw: Any, where: str) -> dict[str, Any] | None:
        if not isinstance(raw, dict) or len(raw) != 1:
            self.diag.error("source", "„source“ erwartet genau eines von value, adapter_status, action_result", where)
            return None
        kind, value = next(iter(raw.items()))
        if kind == "value":
            element.bind = self.binding(value, where)
            return {"value": True} if element.bind else None
        if kind == "adapter_status":
            return raw if self.adapter(value, "„adapter_status“", where) else None
        if kind == "action_result" and isinstance(value, str):
            return raw
        self.diag.error("source", f"Unbekannte Informationsquelle {kind!r}", where)
        return None

    def setting(self, element: Element, raw: dict[str, Any], where: str) -> None:
        err = self.diag.error
        if "bind" in raw:
            element.bind = self.binding(raw["bind"], where)
        datatype = raw.get("datatype")
        if "datatype" not in raw:
            return
        if not isinstance(datatype, str) or datatype not in DATATYPES:
            err("datatype", f"Unbekannter Datentyp {datatype!r}. Bekannt: {', '.join(sorted(DATATYPES))}", where)
            return
        element.datatype = datatype
        widget = raw.get("widget", DEFAULT_WIDGETS[datatype])
        wtype = self.registry.widgets.get(widget) if isinstance(widget, str) else None
        if wtype is None:
            err("widget", f"Unbekanntes Widget {widget!r}. Bekannt: {', '.join(sorted(self.registry.widgets))}", where)
        else:
            element.widget = widget
            if datatype not in wtype.datatypes:
                err(
                    "incompatible",
                    f"Widget {widget!r} unterstützt Datentyp {datatype!r} nicht "
                    f"(unterstützt: {', '.join(sorted(wtype.datatypes))})",
                    where,
                )
            self.check_options(element.options, wtype.options, widget, where)
        constraints, problems = check_constraints(datatype, {k: raw[k] for k in CONSTRAINT_FIELDS & raw.keys()})
        for problem in problems:
            err("constraint", problem, where)
        element.constraints = constraints
        if "choices_from" in raw:
            if datatype not in ("choice", "multi_choice", "connection"):
                err("choices", f"„choices_from“ ist für Datentyp {datatype!r} nicht zulässig", where)
            else:
                element.choices_from = self.choices_source(raw["choices_from"], "choices_from", where)
        if widget == "slider_spin" and (constraints.min is None or constraints.max is None):
            self.diag.warning("slider", "„slider_spin“ ohne min und max zeigt nur die Spinbox", where)
        if "default" in raw:
            default = raw["default"]
            if datatype == "secret":
                err("credentials", "Geheimwerte dürfen keinen Standardwert in der Definition haben", where)
            else:
                check = constraints.merged(choices=None) if element.choices_from else constraints
                problem = validate_value(datatype, check, default)
                if problem:
                    err("default", f"Standardwert {default!r} ist ungültig: {problem}", where)
                else:
                    element.default = default
        if not problems and (error := editor_representation_error(widget, datatype, constraints, element.default)):
            self.diag.warning("representation", f"Nicht editierbar: {error}", where)
        apply = raw.get("apply", "explicit" if datatype == "connection" else "manual")
        if apply not in ("manual", "immediate", "explicit"):
            err("apply", f"„apply“ muss manual, immediate oder explicit sein, ist aber {apply!r}", where)
            apply = "manual"
        element.apply = apply
        effect = raw.get("effect", "")
        if isinstance(effect, str):
            element.effect = effect
        else:
            err("effect", "„effect“ muss Text sein", where)
        actions = raw.get("actions", {})
        if self.only(actions, {"test", "apply"}, "„actions“", where):
            for name, ref in actions.items():
                parsed = self.action_ref(ref, f"„actions.{name}“", where)
                if parsed and parsed.operation is not None:
                    err("action", "Bindungsoperationen benötigen ein eigenes Aktionselement", where)
                elif parsed:
                    element.actions[name] = parsed
        if apply == "explicit" and "apply" not in element.actions:
            err("apply", "„apply: explicit“ benötigt „actions.apply“", where)
        self.widget_references(element, where)

    def widget_references(self, element: Element, where: str) -> None:
        """Prüft Verweise und Listen innerhalb der Widget-Optionen."""
        options = element.options
        if element.widget == "hotkey":
            if "conflicts_from" in options:
                options["conflicts_from"] = self.choices_source(options["conflicts_from"], "conflicts_from", where)
            if not all(isinstance(s, str) for s in options.get("suggestions", []) or []):
                self.diag.error("option", "„suggestions“ muss eine Liste von Tastenkombinationen sein", where)
            reserved = options.get("reserved", {})
            if isinstance(reserved, dict) and not all(isinstance(v, str) for v in reserved.values()):
                self.diag.error("option", "„reserved“ bildet Tastenkombinationen auf Beschreibungen ab", where)
        if element.widget == "server_connection":
            from .datatypes import parse_options

            _, problem = parse_options(options.get("endpoints", []))
            if problem:
                self.diag.error("option", f"„endpoints“: {problem}", where)
            schemes = options.get("schemes", ["http", "https"])
            if not isinstance(schemes, list) or not schemes or not all(
                isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9+.\-]*", s) for s in schemes
            ):
                self.diag.error("option", "„schemes“ muss eine nicht leere Liste von URL-Schemata sein", where)
            elif options.get("default_scheme", schemes[0]) not in schemes:
                self.diag.error("option", "„default_scheme“ muss in „schemes“ enthalten sein", where)

    # -- Querverweise ---------------------------------------------------------------
    def check_references(self, tree: SettingsTree) -> None:
        err = self.diag.error
        for element in tree.walk():
            where = element.path
            if element.is_setting:
                presentation = resolve_presentation(tree, element)
                if (presentation.editor_mode != "always_visible" and
                        not (presentation.show_edit_button or presentation.edit_on_value_click)):
                    err("presentation", "Kompakte Zeile benötigt Editierschaltfläche oder Wertaktivierung", where)
            for field_name in ("visible", "enabled", "read_only"):
                for leaf in conditions.walk(getattr(element, field_name)):
                    if "setting" in leaf:
                        target = tree.by_id.get(leaf["setting"])
                        if target is None or target.bind is None:
                            err("reference", f"„{field_name}“ verweist auf unbekannte Einstellung „{leaf['setting']}“", where)
                    adapter = leaf.get("adapter") or leaf.get("permission", {}).get("adapter")
                    if adapter is not None and adapter not in tree.adapters:
                        err("reference", f"„{field_name}“ verweist auf unbekannten Adapter „{adapter}“", where)
            for ref in element.action_refs():
                if ref.operation is not None:
                    target = tree.by_id.get(ref.setting)
                    if target is None or not target.is_setting or target.bind is None:
                        err("reference", f"Operation verweist auf unbekannte Einstellung „{ref.setting}“", where)
                for param, target_id in ref.params_from.items():
                    target = tree.by_id.get(target_id)
                    if target is None or target.bind is None:
                        err("reference", f"Parameter „{param}“ verweist auf unbekannte Einstellung „{target_id}“", where)
            if element.source and "action_result" in element.source:
                target = tree.by_id.get(element.source["action_result"])
                if target is None or target.action is None:
                    err("reference", f"„action_result“ verweist auf unbekannte Aktion „{element.source['action_result']}“", where)
            if element.datatype in ("choice", "multi_choice"):
                if element.constraints.choices is None and element.choices_from is None:
                    self.diag.info("choices", "Keine „choices“/„choices_from“; Optionen müssen vom Adapter kommen", where)
        for binding, elements in tree.by_binding.items():
            types = {e.datatype for e in elements if e.datatype}
            if len(types) > 1:
                ids = ", ".join(e.id for e in elements)
                err("binding", f"Bindung {binding} wird mit verschiedenen Datentypen verwendet ({ids})", elements[0].path)


def parse_document(raw: Any, registry: TypeRegistry, source: str = "") -> tuple[SettingsTree, Diagnostics]:
    """Wertet eine Definition aus; bei Fehlern entsteht kein (teilweiser) Baum."""
    diag = Diagnostics(source)
    tree = Parser(registry, diag).document(raw)
    diag.raise_if_errors()
    assert tree is not None
    return tree, diag


__all__ = ["FORMAT", "FORMAT_VERSION", "UNSET", "load_json", "parse_document"]
