"""What each edition offers.

offline (default)  reads only, no network: reference data, calculators, and analysis of files in the folder you choose
max                everything above, plus creating new files and read-only connections to Procore, Autodesk and other APIs
"""

from __future__ import annotations

from typing import Any

from . import dashboard, documents, drawings, estimating, money, overview, records, registers, schedule_tools, template, tools

EDITIONS = ("offline", "max")
_MODULES = (overview, tools, estimating, schedule_tools, money, template, documents, drawings, registers, records)


def build(edition: str = "offline", kit: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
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
            from . import connections, connectors  # left out of the offline bundle
        except ImportError:
            pass
        else:
            listed += connectors.TOOLS + connections.TOOLS
            handlers.update(connectors.HANDLERS)
            handlers.update(connections.HANDLERS)
            connections.use((kit or {}).get("connections"))
    tools.company_folder((kit or {}).get("data"))
    if kit:
        # the company's own tools replace any of the same name; "disable" switches tools off
        gone = {t["name"] for t in kit["tools"]} | set(kit["disable"])
        listed = [t for t in listed if t["name"] not in gone] + [t for t in kit["tools"] if t["name"] not in kit["disable"]]
        handlers = {name: h for name, h in {**handlers, **kit["handlers"]}.items() if name not in kit["disable"]}
    return listed, handlers, tools.RESOURCES + records.RESOURCES + [dashboard.RESOURCE]


TOOLS, HANDLERS, RESOURCES = build("offline")
