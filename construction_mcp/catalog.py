"""What each edition offers.

offline (default)  reads only, no network: reference data, calculators, and analysis of files in the folder you choose
max                everything above, plus creating new files and read-only connections to Procore, Autodesk and other APIs
"""

from __future__ import annotations

from typing import Any

from . import costs, dashboard, documents, drawings, estimating, money, overview, records, registers, schedule_tools, status, template, tools

EDITIONS = ("offline", "max")
_MODULES = (overview, tools, estimating, schedule_tools, money, template, documents, drawings, registers, costs, records, status)


def build(edition: str = "offline", kit: dict[str, Any] | None = None, rules: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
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
    rules = rules or {}
    tools.company_folder((kit or {}).get("data"))
    if kit:
        # the company's own tools replace any of the same name; "disable" switches tools off
        gone = {t["name"] for t in kit["tools"]} | set(kit["disable"])
        listed = [t for t in listed if t["name"] not in gone] + [t for t in kit["tools"] if t["name"] not in kit["disable"]]
        handlers = {name: h for name, h in {**handlers, **kit["handlers"]}.items() if name not in kit["disable"]}
    # company policy has the last word, over the kit too
    banned = set(rules.get("disabled_tools", []))
    if rules.get("redact"):
        banned |= {"view_page", "drawing_overlay"}  # pictures of pages cannot be masked
    allowed = rules.get("allowed_connections")
    if allowed is not None:
        for service in ("procore", "autodesk"):
            if service not in allowed:
                banned |= {f"{service}_list", f"{service}_get"}
        if not set(allowed) - {"procore", "autodesk"}:
            banned |= {"api_list", "api_get", "api_download"}
    listed = [t for t in listed if t["name"] not in banned]
    handlers = {name: h for name, h in handlers.items() if name not in banned}
    return listed, handlers, tools.RESOURCES + records.RESOURCES + [dashboard.RESOURCE]


TOOLS, HANDLERS, RESOURCES = build("offline")
