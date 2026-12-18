"""Elementbaum: Identität, Layoutposition und Datenbindung sind getrennt."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

from .common import UNSET
from .conditions import Condition
from .datatypes import Constraints

ROOT_ID = "root"


@dataclass(frozen=True)
class Binding:
    """Zuordnung zu einem Wert eines Adapters – unabhängig von der Layoutposition."""

    adapter: str
    key: str

    def __str__(self) -> str:
        return f"{self.adapter}:{self.key}"


@dataclass(frozen=True)
class ScopeRef:
    """Berechtigung ``scope`` beim Adapter ``adapter``."""

    adapter: str
    scope: str

    def __str__(self) -> str:
        return f"{self.adapter}:{self.scope}"


@dataclass(frozen=True)
class ActionRef:
    """Adapteraktion oder – ohne Adapter – eine in der Anwendung registrierte Aktion."""

    adapter: str | None
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    params_from: dict[str, str] = field(default_factory=dict)
    operation: str | None = None
    setting: str | None = None


@dataclass(frozen=True)
class AuthField:
    name: str
    label: str
    secret: bool = True


@dataclass(frozen=True)
class AuthSpec:
    scope: ScopeRef
    mode: str = "credentials"  # credentials | external
    locked_display: str = "disabled"  # disabled | hidden | read_only
    fields: tuple[AuthField, ...] = (AuthField("key", "Schlüssel"),)


@dataclass(frozen=True)
class Guard:
    """Ein einzelner Sperrgrund. Sperren werden vereinigt, nie ersetzt."""

    kind: str  # scope | enabled | read_only
    payload: Any  # ScopeRef bzw. Bedingung
    owner: str
    display: str = "disabled"


@dataclass(frozen=True)
class ChoicesSource:
    adapter: str
    list_name: str


@dataclass(frozen=True)
class CatchAll:
    """Auffanggruppe für Adapterparameter ohne eigene lokale Darstellung."""

    adapter: str
    include: tuple[str, ...] = ("*",)

    def matches(self, binding: Binding) -> bool:
        return binding.adapter == self.adapter and any(fnmatchcase(binding.key, p) for p in self.include)


@dataclass(eq=False)
class Element:
    id: str
    name: str
    type: str
    family: str
    label: str = ""
    description: str = ""
    help: str = ""
    order: float | None = None
    visible: Condition = True
    enabled: Condition = True
    read_only: Condition = False
    permission: ScopeRef | None = None
    options: dict[str, Any] = field(default_factory=dict)
    children: list["Element"] = field(default_factory=list)
    parent: "Element | None" = None
    # Einstellung
    datatype: str = ""
    widget: str = ""
    bind: Binding | None = None
    constraints: Constraints = field(default_factory=Constraints)
    default: Any = UNSET
    choices_from: ChoicesSource | None = None
    apply: str = "manual"  # manual | immediate | explicit
    effect: str = ""
    actions: dict[str, ActionRef] = field(default_factory=dict)
    # Aktion / Information / Schutz / Auffanggruppe
    action: ActionRef | None = None
    confirm: str = ""
    text: str = ""
    source: dict[str, Any] | None = None
    auth: AuthSpec | None = None
    catch_all: CatchAll | None = None
    # Herkunft und Sperren (vom Baum berechnet)
    origin: str = "base"  # base | override | metadata
    note: str = ""
    guards: list[Guard] = field(default_factory=list)
    base_guards: list[Guard] = field(default_factory=list)
    presentation: dict[str, Any] = field(default_factory=dict)

    @property
    def path(self) -> str:
        parts: list[str] = []
        node: Element | None = self
        while node is not None and node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return "/" + "/".join(reversed(parts))

    @property
    def title(self) -> str:
        return self.label or self.name

    @property
    def is_container(self) -> bool:
        return self.family == "container"

    @property
    def is_setting(self) -> bool:
        return self.family == "setting"

    def ancestors(self) -> Iterator["Element"]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def walk(self) -> Iterator["Element"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def own_guards(self) -> list[Guard]:
        """Sperren, die dieses Element für sich und seine Nachfahren setzt."""
        out: list[Guard] = []
        if self.permission is not None:
            out.append(Guard("scope", self.permission, self.id))
        if self.enabled is not True:
            out.append(Guard("enabled", self.enabled, self.id))
        if self.read_only is not False:
            out.append(Guard("read_only", self.read_only, self.id))
        return out

    def content_guards(self) -> list[Guard]:
        """Sperre des geschützten Inhalts (gilt nicht für den Authentifizierungsbereich selbst)."""
        if self.type == "protected_group" and self.auth is not None:
            return [Guard("scope", self.auth.scope, self.id, self.auth.locked_display)]
        return []

    def action_refs(self) -> list[ActionRef]:
        return ([self.action] if self.action else []) + list(self.actions.values())


def sort_children(element: Element) -> None:
    """Stabile Reihenfolge: ``order`` oder, falls nicht angegeben, (Listenindex + 1) · 10."""
    indexed = list(enumerate(element.children))
    indexed.sort(key=lambda pair: (pair[1].order if pair[1].order is not None else (pair[0] + 1) * 10, pair[0]))
    element.children = [child for _, child in indexed]


def add_guards(target: list[Guard], extra: Iterable[Guard]) -> None:
    for guard in extra:
        if guard not in target:
            target.append(guard)


class SettingsTree:
    """Indizierter Elementbaum einer geladenen Definition."""

    def __init__(self, root: Element, *, title: str, adapters: dict[str, str], default_adapter: str | None,
                 presentation: dict[str, Any] | None = None) -> None:
        self.root = root
        self.title = title
        self.adapters = adapters
        self.default_adapter = default_adapter
        self.presentation = {} if presentation is None else presentation
        self.by_id: dict[str, Element] = {}
        self.by_path: dict[str, Element] = {}
        self.by_binding: dict[Binding, list[Element]] = {}
        self.reindex()

    def reindex(self) -> None:
        self.by_id.clear()
        self.by_path.clear()
        self.by_binding.clear()
        for element in self.root.walk():
            self.by_id[element.id] = element
            self.by_path[element.path] = element
            if element.bind is not None:
                self.by_binding.setdefault(element.bind, []).append(element)
        self.compute_guards()

    def compute_guards(self) -> None:
        def visit(element: Element, inherited: list[Guard]) -> None:
            guards = list(inherited)
            add_guards(guards, element.own_guards())
            add_guards(guards, element.base_guards)
            element.guards = guards
            below = list(guards)
            add_guards(below, element.content_guards())
            for child in element.children:
                visit(child, below)

        visit(self.root, [])

    def walk(self) -> Iterator[Element]:
        return self.root.walk()

    def find(self, reference: str) -> Element | None:
        """Sucht über Layoutpfad (``/a/b``) oder Identität."""
        return self.by_path.get(reference) if reference.startswith("/") else self.by_id.get(reference)

    def settings(self) -> Iterator[Element]:
        return (e for e in self.walk() if e.bind is not None)
