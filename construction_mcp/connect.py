"""``--connect``: print what to paste into each AI app so it starts this server. It writes nothing."""

from __future__ import annotations

import json
import shlex
import shutil
import sys
from pathlib import Path

from . import __version__

# pinned to the release, so a later change to the repository never reaches an installed copy by itself
SOURCE = f"construction-mcp[plans] @ git+https://github.com/constructelligence-lab/construction-mcp@v{__version__}"
APPS = {"claude-desktop": "Claude Desktop", "claude-code": "Claude Code", "codex": "OpenAI Codex", "gemini": "Gemini CLI",
        "vscode": "VS Code", "cursor": "Cursor"}


def launch_command() -> list[str]:
    """How to start this copy again, spelled in full: apps opened from the desktop often have no PATH."""
    root = Path(__file__).resolve().parent.parent
    if (root / "server.py").is_file():
        return [sys.executable, str(root / "server.py")]
    if "/uv/" in sys.executable.replace("\\", "/"):  # a throwaway environment made by uvx
        return [shutil.which("uvx") or "uvx", "--from", SOURCE, "construction-mcp"]
    return [sys.executable, "-m", "construction_mcp"]


def _shell(parts: list[str]) -> str:
    if sys.platform == "win32":  # paths cannot hold a double quote there, so wrapping is enough
        return " ".join(f'"{part}"' if any(c in part for c in " &()") else part for part in parts)
    return shlex.join(parts)


def _desktop_file() -> str:
    if sys.platform == "darwin":
        return "~/Library/Application Support/Claude/claude_desktop_config.json"
    return r"%APPDATA%\Claude\claude_desktop_config.json" if sys.platform == "win32" else "~/.config/Claude/claude_desktop_config.json"


def instructions(app: str, command: list[str]) -> str:
    def block(path: str, key: str, extra: "dict | None" = None) -> str:
        entry = {**(extra or {}), "command": command[0], "args": command[1:]}
        return f"Add this to {path}, keeping anything already there:\n\n{json.dumps({key: {'construction': entry}}, indent=2)}"

    if app == "claude-code":
        return "Run:\n\n  " + _shell(["claude", "mcp", "add", "--transport", "stdio", "construction", "--", *command])
    if app == "codex":
        return "Run:\n\n  " + _shell(["codex", "mcp", "add", "construction", "--", *command])
    if app == "gemini":
        return block("~/.gemini/settings.json", "mcpServers")
    if app == "vscode":
        return (block("~/.copilot/mcp-config.json", "mcpServers", {"type": "stdio", "tools": ["*"]})
                + '\n\nAn older VS Code setup uses .vscode/mcp.json, with "servers" in place of "mcpServers" and no "tools".')
    if app == "cursor":
        return block("~/.cursor/mcp.json", "mcpServers")
    return ("Easier: install the .mcpb file from the latest release and pick the folder in its settings.\nOr:\n\n"
            + block(_desktop_file(), "mcpServers") + "\n\nThen quit Claude Desktop and open it again.")


def show(app: str, folders: list[str], edition: str, company: str) -> int:
    if app != "all" and app not in APPS:
        print(f"--connect takes one of: {', '.join(APPS)}, or nothing for all of them")
        return 2
    command = launch_command()
    for folder in folders:
        command += ["--folder", folder]
    if edition == "max":
        command += ["--edition", "max"]
    if company:
        command += ["--company", str(Path(company).expanduser().resolve())]
    if not folders:
        print("No --folder given, so the app will have the reference tools and calculators but none of your files.\n")
    for key in APPS if app == "all" else [app]:
        print(f"== {APPS[key]}\n{instructions(key, command)}\n")
    print("Nothing was changed. To check, ask the app: What needs my attention?")
    return 0
