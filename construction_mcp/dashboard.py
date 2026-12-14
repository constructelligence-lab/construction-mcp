"""One page showing what needs attention. It is shown inside the chat by apps that support MCP Apps, and
``--report`` saves the same page as a file that opens in any browser."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PAGE = Path(__file__).with_name("dashboard.html")
URI = "ui://construction/overview"
MARK = "/*REPORT_DATA*/null"


def page(data: dict[str, Any] | None = None) -> str:
    text = PAGE.read_text(encoding="utf-8")
    if data is None:
        return text
    # "<" is escaped so that nothing read from a file can close the script element
    return text.replace(MARK, json.dumps(data, default=str).replace("<", "\\u003c"), 1)


RESOURCE = {
    "uri": URI, "name": "project_overview_view", "title": "What needs attention", "description": "Interactive view of project_overview results",
    "mimeType": "text/html;profile=mcp-app", "_meta": {"ui": {"prefersBorder": True}}, "read": page,
}
