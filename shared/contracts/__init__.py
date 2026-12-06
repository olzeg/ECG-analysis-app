"""Wspólne kontrakty komunikacji backend <-> moduły analityczne."""

from shared.contracts.module_contract import (
    MODULE_QUEUES,
    MODULE_TASK_NAMES,
    ModuleError,
    ModuleName,
    ModuleRequest,
    ModuleResponse,
    RequestMetadata,
)

__all__ = [
    "MODULE_QUEUES",
    "MODULE_TASK_NAMES",
    "ModuleError",
    "ModuleName",
    "ModuleRequest",
    "ModuleResponse",
    "RequestMetadata",
]
