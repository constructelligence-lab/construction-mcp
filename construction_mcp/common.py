"""Small pieces shared by the tool modules."""

from __future__ import annotations

from datetime import date
from typing import Any

from .protocol import ToolError

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
# creates a new file; never replaces or deletes one
WRITES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


def tool(name: str, title: str, description: str, properties: dict[str, Any], required: list[str], annotations: dict[str, bool] = READ_ONLY) -> dict[str, Any]:
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required, "additionalProperties": False},
        "annotations": annotations,
    }


def iso_date(args: dict[str, Any], key: str, required: bool = True) -> date | None:
    value = args.get(key)
    if not value:
        if required:
            raise ToolError(f"'{key}' is required")
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ToolError(f"'{key}' must be an ISO date such as 2026-03-02") from None


def holidays(args: dict[str, Any]) -> frozenset:
    raw = args.get("holidays") or []
    if not isinstance(raw, list):
        raise ToolError("'holidays' must be a list of ISO dates")
    return frozenset(iso_date({"holidays": d}, "holidays") for d in raw)
