"""Deklarative Darstellung und Auflösung entlang des Layoutbaums."""

from dataclasses import dataclass, fields

from .datatypes import DATATYPES

MODES = ("always_visible", "inline", "expandable")


@dataclass(frozen=True)
class Presentation:
    editor_mode: str = "always_visible"
    exclusive_editing: bool = True
    exclusive_scope: str = "dialog"
    show_edit_button: bool = True
    edit_on_value_click: bool = True
    show_description: str = "always"
    show_status: bool = True
    status_display: str = "text"
    colorize_value: bool = False


ENUMS = {
    "editor_mode": MODES,
    "exclusive_scope": ("dialog", "page", "group"),
    "show_description": ("always", "on_edit", "never"),
    "status_display": ("symbol", "text"),
}
MAPS = ("by_datatype", "by_widget")


def check_presentation(raw, registry, diag, where, *, setting=False):
    if not isinstance(raw, dict):
        diag.error("presentation", "„presentation“ muss ein Objekt sein", where)
        return {}
    valid = {}
    for key, value in raw.items():
        if key in MAPS and not setting:
            names = DATATYPES if key == "by_datatype" else registry.widgets
            if not isinstance(value, dict):
                diag.error("presentation", f"„{key}“ muss ein Objekt sein", where)
                continue
            valid[key] = {}
            for name, mode in value.items():
                if name not in names or mode not in MODES:
                    diag.error("presentation", f"Ungültige Typregel {key}.{name}: {mode!r}", where)
                else:
                    valid[key][name] = mode
        elif key in ENUMS and value in ENUMS[key]:
            valid[key] = value
        elif key in {f.name for f in fields(Presentation)} - ENUMS.keys() and type(value) is bool:
            valid[key] = value
        else:
            diag.error("presentation", f"Unzulässige Darstellungsoption {key}: {value!r}", where)
    return valid


def resolve_presentation(tree, element, *, document=None):
    levels = [tree.presentation if document is None else document, *(
        node.presentation for node in reversed(list(element.ancestors()))
    ), element.presentation]
    resolved = {}
    for level in levels:
        resolved.update((key, value) for key, value in level.items() if key not in MAPS)
        for key, name in zip(MAPS, (element.datatype, element.widget)):
            if name in level.get(key, {}):
                resolved["editor_mode"] = level[key][name]
    return Presentation(**resolved)
