"""Typregister: eingebaute und eigene Elementtypen bzw. Widgets.

Definitionen verweisen ausschließlich über registrierte Namen auf Typen. Es gibt
keine dynamischen Importe und keine Ausführung von Code aus JSON.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from .datatypes import DATATYPES

FAMILIES = ("container", "setting", "action", "info", "custom")


@dataclass(frozen=True)
class OptionSpec:
    """Beschreibt ein Feld unter ``options``."""

    types: tuple[type, ...]
    values: tuple[Any, ...] | None = None
    validate: Callable[[Any], str | None] | None = None

    def check(self, value: Any) -> str | None:
        if isinstance(value, bool) and bool not in self.types:
            return f"erwartet {self._names()}"
        if not isinstance(value, self.types):
            return f"erwartet {self._names()}"
        if self.values is not None and value not in self.values:
            return f"erwartet eines von {', '.join(map(repr, self.values))}"
        return self.validate(value) if self.validate else None

    def _names(self) -> str:
        names = {str: "Text", int: "Ganzzahl", float: "Zahl", bool: "true/false", list: "Liste", dict: "Objekt"}
        return " oder ".join(names.get(t, t.__name__) for t in self.types)


def opt(
    *types: type,
    values: Iterable[Any] | None = None,
    validate: Callable[[Any], str | None] | None = None,
) -> OptionSpec:
    return OptionSpec(types, tuple(values) if values is not None else None, validate)


TEXT, INT, BOOL, LIST, OBJ = opt(str), opt(int), opt(bool), opt(list), opt(dict)


def _is_path(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


_EXTENSION = re.compile(r"\.?[^\s./\\:\x00]+")
_SOUND_OPTIONS = {
    "bundled_path": opt(str, validate=lambda v: None if _is_path(v) else "erwartet einen nicht leeren Pfad"),
    "resource_root": opt(str, validate=lambda v: None if _is_path(v) and Path(v).is_absolute()
                         else "erwartet einen absoluten Pfad"),
    "additional_paths": opt(list, validate=lambda v: None if all(map(_is_path, v)) else "erwartet Pfade als Text"),
    "env_variable": opt(str, validate=lambda v: None if _is_path(v) and "=" not in v
                        else "erwartet einen Umgebungsvariablennamen"),
    "auto_play": BOOL,
    "show_play_button": BOOL,
    "allow_none": BOOL,
    "recursive": BOOL,
    "volume": opt(int, float, validate=lambda v: None if 0 <= v <= 1 else "erwartet eine Zahl zwischen 0 und 1"),
    "extensions": opt(list, validate=lambda v: None if v and all(
        isinstance(ext, str) and _EXTENSION.fullmatch(ext) for ext in v
    ) else "erwartet eine nicht leere Liste von Dateiendungen"),
}


@dataclass(frozen=True)
class ElementType:
    name: str
    family: str
    fields: frozenset[str] = frozenset()
    required: frozenset[str] = frozenset()
    options: Mapping[str, OptionSpec] | None = None  # None: beliebige Optionen
    children: str = "none"  # none | any | containers
    hosts_pages: bool = False
    builder: Callable[..., Any] | None = None


@dataclass(frozen=True)
class WidgetType:
    name: str
    datatypes: frozenset[str]
    options: Mapping[str, OptionSpec] | None = None
    factory: Callable[..., Any] | None = None


class TypeRegistry:
    """Erweiterbares Verzeichnis aller in Definitionen verwendbaren Typen."""

    def __init__(self) -> None:
        self.elements: dict[str, ElementType] = {}
        self.widgets: dict[str, WidgetType] = {}

    # -- allgemeine Registrierung -------------------------------------------------
    def add_element(self, element_type: ElementType, *, replace: bool = False) -> None:
        if element_type.family not in FAMILIES:
            raise ValueError(f"Unbekannte Familie {element_type.family!r}")
        if element_type.name in self.elements and not replace:
            raise ValueError(f"Elementtyp {element_type.name!r} ist bereits registriert")
        self.elements[element_type.name] = element_type

    def add_widget(self, widget_type: WidgetType, *, replace: bool = False) -> None:
        unknown = widget_type.datatypes - DATATYPES
        if unknown:
            raise ValueError(f"Unbekannte Datentypen: {sorted(unknown)}")
        if widget_type.name in self.widgets and not replace:
            raise ValueError(f"Widget {widget_type.name!r} ist bereits registriert")
        self.widgets[widget_type.name] = widget_type

    # -- bequeme Erweiterungspunkte -----------------------------------------------
    def register_container(
        self,
        name: str,
        builder: Callable[..., Any],
        *,
        options: Mapping[str, OptionSpec] | None = None,
        hosts_pages: bool = False,
    ) -> None:
        """Registriert einen eigenen Containertyp; ``builder(context)`` liefert ein ``ContainerWidget``."""
        self.add_element(
            ElementType(
                name,
                "container",
                fields=frozenset({"catch_all"}),
                options=options,
                children="any",
                hosts_pages=hosts_pages,
                builder=builder,
            )
        )

    def register_element(
        self, name: str, builder: Callable[..., Any], *, options: Mapping[str, OptionSpec] | None = None
    ) -> None:
        """Registriert ein eigenes Inhaltselement; ``builder(context)`` liefert ein ``QWidget``."""
        self.add_element(ElementType(name, "custom", options=options, builder=builder))

    def register_widget(
        self,
        name: str,
        factory: Callable[..., Any],
        *,
        datatypes: Iterable[str],
        options: Mapping[str, OptionSpec] | None = None,
    ) -> None:
        """Registriert einen eigenen Editor; ``factory(context)`` liefert einen ``ValueEditor``."""
        self.add_widget(WidgetType(name, frozenset(datatypes), options, factory))


_SETTING_FIELDS = frozenset(
    {
        "datatype", "widget", "bind", "default", "choices_from", "apply", "effect", "actions",
        "optional", "min", "max", "step", "precision", "unit", "min_length", "max_length", "pattern",
        "min_items", "max_items", "alpha", "choices", "items", "keys", "values", "properties", "required",
        "additional_properties", "unique_items",
    }
)  # fmt: skip

_COMMON_CONTAINER = frozenset({"catch_all"})


def builtin_types() -> TypeRegistry:
    """Register mit allen eingebauten Typen, noch ohne Qt-Bauvorschriften."""
    reg = TypeRegistry()
    box = {"spacing": INT}
    for element_type in (
        ElementType(
            "tabs",
            "container",
            options={"position": opt(str, values=("top", "bottom", "left", "right"))},
            children="containers",
            hosts_pages=True,
        ),
        ElementType("page", "container", _COMMON_CONTAINER, options={"scroll": BOOL, **box}, children="any"),
        ElementType("group", "container", _COMMON_CONTAINER, options=box, children="any"),
        ElementType(
            "protected_group",
            "container",
            _COMMON_CONTAINER | {"auth"},
            required=frozenset({"auth"}),
            options=box,
            children="any",
        ),
        ElementType("collapsible", "container", _COMMON_CONTAINER, options={"expanded": BOOL, **box}, children="any"),
        ElementType("hbox", "container", _COMMON_CONTAINER, options=box, children="any"),
        ElementType("vbox", "container", _COMMON_CONTAINER, options=box, children="any"),
        ElementType("setting", "setting", _SETTING_FIELDS, required=frozenset({"datatype", "bind"})),
        ElementType(
            "action",
            "action",
            frozenset({"action", "confirm"}),
            required=frozenset({"action"}),
            options={"button": TEXT, "show_result": BOOL, "primary": BOOL},
        ),
        ElementType(
            "info",
            "info",
            frozenset({"text", "source"}),
            options={"style": opt(str, values=("plain", "info", "success", "warning", "error")), "word_wrap": BOOL},
        ),
        ElementType("auth", "custom", frozenset({"auth"}), required=frozenset({"auth"}), options={}),
    ):
        reg.add_element(element_type)

    num = frozenset({"int", "float"})
    for name, datatypes, options in (
        ("text", {"string"}, {"placeholder": TEXT, "multiline": BOOL, "lines": INT}),
        ("editable_label", {"string"}, {"placeholder": TEXT}),
        ("sound_selection", {"string"}, _SOUND_OPTIONS),
        ("password", {"secret"}, {"placeholder": TEXT, "revealable": BOOL}),
        ("int_spin", {"int"}, {"inline_edit": BOOL}),
        ("exact_int", {"int"}, {}),
        ("typed_list", {"string_list", "int_list", "float_list"}, {}),
        ("string_map", {"string_map"}, {}),
        ("structure_view", {"object", "object_list"}, {}),
        ("float_spin", {"float"}, {"inline_edit": BOOL}),
        ("slider_spin", num, {"inline_edit": BOOL, "value_position": opt(str, values=("right", "left"))}),
        (
            "hotkey",
            {"hotkey"},
            {
                "require_modifier": BOOL,
                "suggestions": LIST,
                "reserved": OBJ,
                "conflicts_from": opt(str, dict),
                "conflict_policy": opt(str, values=("error", "warn")),
            },
        ),
        ("checkbox", {"bool"}, {"text": TEXT}),
        ("switch", {"bool"}, {"on_text": TEXT, "off_text": TEXT}),
        ("dropdown", {"choice"}, {"placeholder": TEXT}),
        ("choice_buttons", {"choice"}, {}),
        ("multi_choice", {"multi_choice"}, {"lines": INT, "max_lines": INT}),
        ("color", {"color"}, {}),
        ("font", {"font"}, {"preview": TEXT, "inherit_text": TEXT}),
        (
            "path",
            {"path"},
            {
                "mode": opt(str, values=("open", "save", "directory")),
                "filter": TEXT,
                "placeholder": TEXT,
                "start_dir": TEXT,
                "check": opt(str, values=("none", "warn", "require")),
            },
        ),
        (
            "server_connection",
            {"connection"},
            {"schemes": LIST, "default_scheme": TEXT, "endpoints": LIST, "allow_path": BOOL, "placeholder": TEXT},
        ),
    ):
        reg.add_widget(WidgetType(name, frozenset(datatypes), options))
    return reg
