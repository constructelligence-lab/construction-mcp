"""What each edition offers.

offline (default)  reads only, no network: reference data, calculators, and analysis of files in the folder you choose
max                everything above, plus creating new files and the read-only Procore and Autodesk connectors
"""

from __future__ import annotations

from typing import Any

from . import documents, drawings, estimating, money, records, registers, schedule_tools, template, tools

EDITIONS = ("offline", "max")
_MODULES = (tools, estimating, schedule_tools, money, template, documents, drawings, registers, records)


def build(edition: str = "offline") -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    if edition not in EDITIONS:
        raise ValueError(f"edition must be one of {', '.join(EDITIONS)}")
    listed: list[dict[str, Any]] = []
    handlers: dict[str, Any] = {}
    for module in _MODULES:
        listed += module.TOOLS
        handlers.update(module.HANDLERS)
    if edition == "max":
        for module in _MODULES:
            listed += getattr(module, "WRITE_TOOLS", [])
            handlers.update(getattr(module, "WRITE_HANDLERS", {}))
        try:
            from . import connectors  # left out of the offline bundle
        except ImportError:
            pass
        else:
            listed += connectors.TOOLS
            handlers.update(connectors.HANDLERS)
    return listed, handlers, tools.RESOURCES + records.RESOURCES


TOOLS, HANDLERS, RESOURCES = build("offline")
