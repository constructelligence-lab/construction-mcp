"""Rules an IT department sets and the user cannot loosen: what may be opened, which tools run, what is logged and
what is masked.

The machine-wide file is read from a place only an administrator can write. When it is there, it is the only policy:
``--policy`` and ``CONSTRUCTION_MCP_POLICY`` are ignored. Anything wrong with a policy stops the server, because a
rule that is silently skipped is worse than none.

This governs this program as installed. It is not a sandbox: someone who can install other software can run a copy
without it, so pair it with your AI app's own controls on which extensions and servers may run (docs/for-it.md).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

FILE = "policy.json"
REDACTIONS = ("email", "phone", "ssn", "ein", "bank", "card")
FIELDS: dict[str, type] = {
    "allow_max_edition": bool, "allow_company_code": bool, "allowed_folders": list, "blocked_files": list,
    "disabled_tools": list, "allowed_connections": list, "redact": list, "audit_log": str,
}


def machine_file() -> Path:
    if sys.platform == "darwin":
        return Path("/Library/Application Support/construction-mcp") / FILE
    if os.name == "nt":
        return Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "construction-mcp" / FILE
    return Path("/etc/construction-mcp") / FILE


def read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"policy {path}: cannot be read ({exc})") from None
    if not isinstance(value, dict):
        raise ValueError(f"policy {path}: must be a JSON object")
    for key, given in value.items():
        if key.startswith("_"):
            continue  # room for comments
        if key not in FIELDS:
            raise ValueError(f"policy {path}: unknown setting {key!r}. Known: {', '.join(FIELDS)}")
        if type(given) is not FIELDS[key] or FIELDS[key] is list and not all(isinstance(v, str) and v for v in given):
            raise ValueError(f"policy {path}: {key!r} has the wrong kind of value")
    for name in value.get("redact", []):
        if name not in REDACTIONS:
            raise ValueError(f"policy {path}: cannot redact {name!r}. Choose from: {', '.join(REDACTIONS)}")
    return value


def load(given: str = "") -> tuple[dict[str, Any], str]:
    """(rules, where they came from). ({}, "") when there is no policy."""
    machine = machine_file()
    if machine.exists():
        if given and Path(given).expanduser().resolve() != machine.resolve():
            print(f"construction-mcp: {machine} sets the policy; ignoring {given}", file=sys.stderr)
        if os.name != "nt" and os.geteuid() != 0 and os.access(machine, os.W_OK):
            print(f"construction-mcp: warning: this user can change {machine}; make it writable by administrators only", file=sys.stderr)
        return read(machine), str(machine)
    given = (given or "").strip()
    if not given or "${" in given:
        return {}, ""
    path = Path(given).expanduser().resolve()
    return read(path), str(path)
