"""Dynamic Settings Widget – deklarative Einstellungsoberflächen für PySide6.

Typische Verwendung::

    registry = default_registry()
    loaded = load_definitions("settings.json", registry=registry)
    session = SettingsSession(loaded.tree, [MyAdapter("app")])
    session.start()
    SettingsDialog(session, registry, diagnostics=loaded.diagnostics).exec()
    session.close()
"""

from .adapters import (
    ActionResult,
    AdapterDescription,
    AdapterError,
    AdapterUnavailable,
    AuthResult,
    ChoicesChanged,
    ContextChanged,
    KeyMeta,
    MemoryAdapter,
    MemoryParameter,
    MetadataChanged,
    OperationMeta,
    OutcomeUnknown,
    PermissionChanged,
    PermissionDenied,
    SettingsAdapter,
    StatusChanged,
    ValuesChanged,
)
from .core.common import SECRET_SET, UNSET, Redactor, SecretValue
from .core.catalog import catalog_from_description, load_catalog_layout
from .core.datatypes import Constraints, Option
from .core.diagnostics import DefinitionError, Diagnostic, Severity
from .core.loader import OVERRIDE_ENV, LoadResult, load_definitions
from .core.model import Binding, Element, ScopeRef, SettingsTree
from .core.presentation import Presentation
from .core.registry import OptionSpec, TypeRegistry, opt
from .core.state import (
    ApplyInfo, ChangeDetails, Status, ValueReport, ValueSource, ValueState, WriteRequest, WriteResult, WriteStatus,
)
from .session import Access, AuthStatus, LogEvent, SettingsSession, SubmissionReport
from .ui import (
    BoxContainer,
    BuildContext,
    ContainerWidget,
    ElementWidget,
    SettingsDialog,
    SettingsPanel,
    SettingsView,
    default_registry,
)
from .widgets import ValueEditor

__version__ = "2.1.0"

__all__ = [name for name in dir() if not name.startswith("_")]
