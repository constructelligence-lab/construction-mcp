"""``server_status``: what this server is allowed to do, so a user or IT can ask instead of guessing."""

from __future__ import annotations

from typing import Any

from . import __version__, files
from .common import tool

STATE: dict[str, Any] = {"edition": "offline", "rules": {}, "source": "", "logging": False}


def server_status(args: dict[str, Any]) -> dict[str, Any]:
    rules = STATE["rules"]
    return {
        "version": __version__, "edition": STATE["edition"],
        "network": "read-only calls to connected services" if STATE["edition"] == "max" else "none",
        "can_create_files": STATE["edition"] == "max",
        "folders": [str(r) for r in files.roots()],
        "company_policy": STATE["source"] or "none",
        "blocked_files": rules.get("blocked_files", []),
        "disabled_tools": rules.get("disabled_tools", []),
        "allowed_connections": rules.get("allowed_connections", "any"),
        "masked_in_results": rules.get("redact", []),
        "audit_log": "on" if STATE["logging"] else "off",
    }


TOOLS = [tool("server_status", "What this server may do", "The edition, the folders it can open, whether it uses the network, and any company policy: blocked files, switched-off tools, masking and audit logging. Use when asked what you can access or why something is blocked.", {}, [])]
HANDLERS = {"server_status": server_status}
