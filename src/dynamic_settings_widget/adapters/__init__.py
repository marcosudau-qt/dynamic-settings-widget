"""Anbindung beliebiger Datenquellen."""

from .base import (
    ActionResult,
    AdapterDescription,
    AdapterError,
    AdapterEvent,
    AdapterUnavailable,
    AuthResult,
    ChoicesChanged,
    ContextChanged,
    KeyMeta,
    MetadataChanged,
    OutcomeUnknown,
    PermissionChanged,
    PermissionDenied,
    SettingsAdapter,
    StatusChanged,
    ValuesChanged,
)
from .memory import MemoryAdapter, MemoryParameter

__all__ = [
    "ActionResult",
    "AdapterDescription",
    "AdapterError",
    "AdapterEvent",
    "AdapterUnavailable",
    "AuthResult",
    "ChoicesChanged",
    "ContextChanged",
    "KeyMeta",
    "MemoryAdapter",
    "MemoryParameter",
    "MetadataChanged",
    "OutcomeUnknown",
    "PermissionChanged",
    "PermissionDenied",
    "SettingsAdapter",
    "StatusChanged",
    "ValuesChanged",
]
