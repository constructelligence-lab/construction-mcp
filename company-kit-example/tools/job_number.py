"""An example of your own tool. Change it to your firm's rule, or delete this file.

A tool file needs two things: TOOLS (what the assistant sees) and HANDLERS (what runs).
Raise ToolError for bad input so the assistant can correct itself.
"""

import re

from construction_mcp.protocol import ToolError

TOOLS = [{
    "name": "check_job_number",
    "title": "Check a job number",
    "description": "Check a job number against Example Builders' format (YY-NNN, e.g. 26-014) and give its year.",
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    "inputSchema": {"type": "object", "properties": {"job_number": {"type": "string"}}, "required": ["job_number"], "additionalProperties": False},
}]


def check_job_number(args):
    text = str(args.get("job_number") or "").strip()
    match = re.fullmatch(r"(\d\d)-(\d{3})", text)
    if not match:
        raise ToolError(f"{text!r} is not a job number: use YY-NNN, for example 26-014")
    return {"job_number": text, "year": 2000 + int(match.group(1)), "sequence": int(match.group(2))}


HANDLERS = {"check_job_number": check_job_number}
