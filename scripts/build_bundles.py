#!/usr/bin/env python3
"""Build the two one-click Claude Desktop bundles into dist/.

    construction-mcp-<version>.mcpb       offline: read-only, no network code inside
    construction-mcp-max-<version>.mcpb   creates files, reads Procore, Autodesk and other APIs

With --company DIR the company kit is packed inside, so staff install one file and get the firm's rules, prompts,
tables, connections and tools:

    python3 scripts/build_bundles.py --company ~/acme-kit

A bundle is a zip with a manifest. It uses the "uv" server type, so Claude Desktop sets up Python and the
dependencies; the user installs nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import __version__, connections, kit as company  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.prompts import PROMPTS  # noqa: E402

DEPENDENCIES = ["pypdf>=6.0,<7", "pypdfium2>=4.30,<6", "pillow>=11,<13"]
FIXED_TIME = (2020, 1, 1, 0, 0, 0)  # the same source builds the same bytes

SETTINGS = {
    "project_folders": {"type": "directory", "title": "Project folders", "multiple": True, "required": False,
                        "description": "Folders with your schedules, pay applications, specs and contracts. The server can open nothing else. Pick a project folder, not your whole home folder."},
}
CONNECTORS = {
    "PROCORE_CLIENT_ID": ("procore_client_id", "Procore client ID", False),
    "PROCORE_CLIENT_SECRET": ("procore_client_secret", "Procore client secret", True),
    "PROCORE_COMPANY_ID": ("procore_company_id", "Procore company ID", False),
    "PROCORE_ENVIRONMENT": ("procore_environment", "Procore environment (production or sandbox)", False),
    "APS_CLIENT_ID": ("aps_client_id", "Autodesk (APS) client ID", False),
    "APS_CLIENT_SECRET": ("aps_client_secret", "Autodesk (APS) client secret", True),
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def manifest(edition: str, kit: "dict | None" = None) -> dict:
    full = edition == "max"
    config = dict(SETTINGS)
    env = {}
    if full:
        for variable, (key, title, secret) in CONNECTORS.items():
            config[key] = {"type": "string", "title": title, "description": "Optional. See docs/connectors.md.", "required": False, "sensitive": secret, "default": ""}
            env[variable] = "${user_config.%s}" % key
        # settings boxes for the other built-in connections and the company's own
        connections.use((kit or {}).get("connections"))
        for name, spec in connections.registry().items():
            for variable in connections.variables(spec):
                key = variable.lower()
                secret = bool(re.search(r"TOKEN|SECRET|KEY|PASSWORD", variable))
                config.setdefault(key, {"type": "string", "title": f"{spec.get('title', name)}: {variable}", "description": "Optional. See docs/connectors.md.", "required": False, "sensitive": secret, "default": ""})
                env[variable] = "${user_config.%s}" % key
    tools = build(edition, kit)[0]
    firm = (kit or {}).get("name") or ""
    extra = ["--company", "${__dirname}/company"] if kit else []
    return {
        "manifest_version": "0.4",
        "name": ("construction-mcp-max" if full else "construction-mcp") + (f"-{slug(firm)}" if firm else ""),
        "display_name": ("Construction MCP Max" if full else "Construction MCP (offline)") + (f" for {firm}" if firm else ""),
        "version": __version__,
        "description": ("For contractors: schedules, pay apps, bids, specs, contracts and takeoff, plus file creation and read-only Procore, Autodesk and other connections."
                        if full else "For contractors: check schedules, pay apps, bids, specs and contracts on your own computer. Read-only, nothing leaves it."),
        "author": {"name": "Constructelligence", "url": "https://constructelligence.co"},
        "repository": {"type": "git", "url": "https://github.com/constructelligence-lab/construction-mcp"},
        "license": "MIT",
        "keywords": ["construction", "contractor", "schedule", "primavera", "pay application", "bid leveling", "submittals"],
        "server": {
            "type": "uv",
            "entry_point": "server.py",
            "mcp_config": {
                "command": "uv",
                "args": ["run", "--directory", "${__dirname}", "server.py", "--edition", edition, "--folder", "${user_config.project_folders}", *extra],
                "env": env,
            },
        },
        "tools": [{"name": t["name"], "description": t["description"][:200]} for t in tools],
        "prompts": [{"name": p["name"], "description": p["description"], "arguments": [a["name"] for a in p["arguments"]], "text": p["description"]} for p in PROMPTS + (kit or {}).get("prompts", [])],
        "user_config": config,
        "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"python": ">=3.10"}},
    }


def pyproject() -> str:
    listed = ", ".join(f'"{d}"' for d in DEPENDENCIES)
    return f'[project]\nname = "construction-mcp-bundle"\nversion = "{__version__}"\nrequires-python = ">=3.10"\ndependencies = [{listed}]\n'


def kit_files(folder: Path, edition: str) -> list[Path]:
    """Only the files a kit is made of: nothing hidden, no stray notes or .env."""
    wanted = [folder / "company.json", folder / "prompts.json", *sorted((folder / "company-data").glob("*.csv"))]
    if edition == "max":
        wanted += [folder / "connections.json", *sorted((folder / "tools").glob("*.py"))]
    return [p for p in wanted if p.is_file() and not p.is_symlink() and not p.name.startswith(".")]


def lock() -> bytes:
    """The exact library versions, with hashes, that every install of this release will get."""
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "pyproject.toml").write_text(pyproject(), encoding="utf-8")
        subprocess.run(["uv", "lock", "--quiet", "--directory", folder], check=True)
        return Path(folder, "uv.lock").read_bytes()


def make(edition: str, out: Path, kit_dir: "Path | None" = None, locked: "bytes | None" = None) -> Path:
    kit = company.load(str(kit_dir), edition) if kit_dir else None
    firm = f"-{slug(kit['name'] or kit_dir.name)}" if kit else ""
    target = out / f"construction-mcp-{'max-' if edition == 'max' else ''}{__version__}{firm}.mcpb"
    entries = {"manifest.json": json.dumps(manifest(edition, kit), indent=2).encode(), "pyproject.toml": pyproject().encode()}
    if locked:
        entries["uv.lock"] = locked
        document = manifest(edition, kit)
        document["server"]["mcp_config"]["args"].insert(1, "--frozen")  # install what was locked, nothing newer
        entries["manifest.json"] = json.dumps(document, indent=2).encode()
    for path in kit_files(kit_dir, edition) if kit_dir else []:
        entries["company/" + path.relative_to(kit_dir).as_posix()] = path.read_bytes()
    for name in ("server.py", "LICENSE", "NOTICE.md", "README.md", "SECURITY.md"):
        entries[name] = (ROOT / name).read_bytes()
    for path in sorted((ROOT / "construction_mcp").rglob("*")):
        if (path.suffix not in (".py", ".csv", ".md") and path.name not in ("presets.json", "dashboard.html")) or "__pycache__" in path.parts:
            continue
        if edition == "offline" and path.name in ("connectors.py", "connections.py", "presets.json"):
            continue
        entries[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the .mcpb bundles into dist/")
    parser.add_argument("--company", type=lambda text: Path(text).expanduser().resolve(), help="a company kit folder to pack inside")
    args = parser.parse_args()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    locked = lock()
    for edition in ("offline", "max"):
        path = make(edition, out, args.company, locked)
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")
