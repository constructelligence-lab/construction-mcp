"""A company kit: one folder that makes the server the company's own without changing its code.

    company.json       name, house instructions for the assistant, tools to switch off
    prompts.json       the company's own slash-command workflows
    company-data/      the company's tables, replacing the built-in ones
    connections.json   its other APIs (max edition)
    tools/*.py         its own tools (max edition)

The user points at it with --company. It is trusted like the program itself (its tools are Python that runs with
the user's rights), so it may not sit inside a project folder, where documents from other people arrive.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from . import files

EMPTY: dict[str, Any] = {"name": "", "instructions": "", "disable": [], "prompts": [], "data": None, "connections": {}, "tools": [], "handlers": {}}


def _read(path: Path, kind: type) -> Any:
    if not path.is_file():
        return kind()
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from None
    if not isinstance(value, kind):
        raise ValueError(f"{path.name} must hold a JSON {'object' if kind is dict else 'list'}")
    return value


def _prompt(spec: dict[str, Any]) -> dict[str, Any]:
    if not spec.get("name") or not spec.get("text"):
        raise ValueError("every prompt in prompts.json needs a 'name' and a 'text'")
    arguments = [{"name": a["name"], "description": a.get("description", ""), "required": bool(a.get("required", True))} for a in spec.get("arguments") or []]

    def render(values: dict[str, str], text: str = spec["text"]) -> str:
        for a in arguments:
            text = text.replace("{" + a["name"] + "}", values.get(a["name"]) or "(not given)")
        return text

    title = spec.get("title") or spec["name"].replace("_", " ").capitalize()
    return {"name": spec["name"], "title": title, "description": spec.get("description") or title, "arguments": arguments, "render": render}


def _module(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"company_tools_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = {t["name"] for t in getattr(module, "TOOLS", [])}
    if not names or names != set(getattr(module, "HANDLERS", {})):
        raise ValueError(f"tools/{path.name} needs TOOLS and HANDLERS with the same names")
    return module


def load(folder: str, edition: str, code_allowed: bool = True) -> dict[str, Any]:
    folder = (folder or "").strip()
    if not folder or "${" in folder:
        return dict(EMPTY)
    base = Path(folder).expanduser().resolve()
    if not base.is_dir():
        raise ValueError(f"company kit: no folder at {base}")
    if any(base == root or root in base.parents or base in root.parents for root in files.roots()):
        raise ValueError("company kit: keep it outside the project folders, so a file saved or received there can never become code or settings")
    info = _read(base / "company.json", dict)
    kit: dict[str, Any] = {
        "name": str(info.get("name") or ""), "instructions": str(info.get("instructions") or ""),
        "disable": [str(n) for n in info.get("disable") or []],
        "prompts": [_prompt(p) for p in _read(base / "prompts.json", list)],
        "data": base / "company-data" if (base / "company-data").is_dir() else None,
        "connections": {}, "tools": [], "handlers": {},
    }
    code = sorted((base / "tools").glob("*.py"))
    if code and not code_allowed:
        print("construction-mcp: company policy does not allow kit code; the kit's tools are not loaded", file=sys.stderr)
        code = []
    if edition != "max":
        if code or (base / "connections.json").is_file():
            print("construction-mcp: the offline edition ignores the kit's connections and tools", file=sys.stderr)
        return kit
    kit["connections"] = _read(base / "connections.json", dict)
    for path in code:
        module = _module(path)
        kit["tools"] += module.TOOLS
        kit["handlers"].update(module.HANDLERS)
    return kit
