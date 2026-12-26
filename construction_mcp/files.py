"""The only door to the user's files.

Nothing is readable or writable until the user names a folder (``--folder`` or ``CONSTRUCTION_MCP_FOLDER``).
Every path is resolved, symlinks included, and must land inside one of those folders. Hidden files and folders
(``.env``, ``.ssh``, ``.git``) are never opened, and the whole home folder or drive cannot be chosen. Writing only
ever creates a new file: an existing one is never replaced, and the firm's ``company-data`` tables cannot be
written at all.
"""

from __future__ import annotations

import difflib
import fnmatch
import os
import sys
from pathlib import Path
from typing import Any, Iterable

from . import audit
from .protocol import ToolError

MAX_BYTES = 50 * 1024 * 1024
MAX_LISTED = 500

_roots: list[Path] = []
_allowed: list[Path] = []  # company policy: project folders must be inside one of these, when any are given
_limited = False
_blocked: list[str] = []


def restrict(allowed_folders: "list[str] | None" = None, blocked_files: "list[str] | None" = None) -> None:
    """Apply a company policy. ``None`` for folders means any; an empty list means none."""
    global _limited
    _limited = allowed_folders is not None
    _allowed[:] = [Path(os.path.expandvars(f)).expanduser().resolve() for f in allowed_folders or []]
    _blocked[:] = [p.replace("\\", "/").lower().strip("/") for p in blocked_files or []]


def blocked(path: Path) -> bool:
    """A pattern matches a file or folder name, or a few of them in a row: ``*payroll*``, ``HR``, ``legal/*``.

    The whole resolved path is tried, so choosing a blocked folder as the project folder does not get round it.
    """
    if not _blocked:
        return False
    parts = [p.lower() for p in path.parts if p != path.anchor]
    tried = ("/".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1))
    return any(fnmatch.fnmatchcase(text, pattern) for text in tried for pattern in _blocked)


HOW_TO_ENABLE = (
    "File access is off. Ask the user to choose a project folder: in Claude Desktop, the extension's 'Project folders' "
    "setting; otherwise start the server with --folder /path/to/project (or set CONSTRUCTION_MCP_FOLDER)."
)


def configure(folders: Iterable[str]) -> list[Path]:
    """Set the allowed folders. Blank values and unfilled ``${...}`` placeholders are ignored."""
    _roots.clear()
    for text in folders:
        text = (text or "").strip()
        if not text or "${" in text:
            continue
        path = Path(text).expanduser().resolve()
        home = Path.home().resolve()
        if path == home or path in home.parents or path == Path(path.anchor):
            print(f"construction-mcp: refusing {path}: choose a project folder, not your home folder or a drive", file=sys.stderr)
            continue
        if _limited and not any(path == a or a in path.parents for a in _allowed):
            print(f"construction-mcp: refusing {path}: company policy does not allow this folder", file=sys.stderr)
            continue
        if path.is_dir() and path not in _roots:
            _roots.append(path)
    return list(_roots)


def roots() -> list[Path]:
    return list(_roots)


def _inside(path: Path) -> bool:
    """Within an allowed folder and not hidden. ``path`` must already be resolved."""
    for root in _roots:
        if path == root:
            return not blocked(path)
        if root in path.parents:
            return not any(part.startswith(".") for part in path.relative_to(root).parts) and not blocked(path)
    return False


def resolve(name: str) -> Path:
    """Turn a user-supplied path (absolute, or relative to an allowed folder) into a safe absolute path."""
    if not _roots:
        raise ToolError(HOW_TO_ENABLE)
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ToolError("give a file path")
    raw = Path(name.strip()).expanduser()
    candidates = [raw] if raw.is_absolute() else [root / raw for root in _roots]
    chosen = next((c for c in candidates if c.exists()), candidates[0]).resolve()
    if not _inside(chosen):
        raise ToolError(f"{name!r} is hidden, blocked by company policy or outside the allowed folders: {', '.join(map(str, _roots))}")
    return chosen


EXPORT_HINTS = {
    ".mpp": " In Microsoft Project use File > Save As > XML.",
    ".xls": " Open it in Excel and use Save As > Excel Workbook (.xlsx), so its layout can be kept.",
    ".doc": " Open it in Word and save as .docx or PDF.",
    ".dwg": " Plot it to PDF.",
    ".pages": " Export it as .docx or PDF.",
    ".numbers": " Export it as .xlsx.",
}


def _near(name: str) -> str:
    """Suggest the file the user probably meant."""
    seen: dict[str, str] = {}
    for root in _roots:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for found in names:
                if not found.startswith(".") and len(seen) < 3000 and _inside((Path(folder) / found).resolve()):
                    seen.setdefault(found.lower(), (Path(folder) / found).relative_to(root).as_posix())
    close = difflib.get_close_matches(Path(name).name.lower(), list(seen), n=3, cutoff=0.6)
    return f" Did you mean {', '.join(repr(seen[c]) for c in close)}?" if close else ""


def existing(name: str, suffixes: tuple[str, ...] = ()) -> Path:
    path = resolve(name)
    if not path.is_file():
        raise ToolError(f"no file at {name!r}.{_near(name)} Use list_files to see what is in the project folder")
    if suffixes and path.suffix.lower() not in suffixes:
        raise ToolError(f"{path.name}: expected a {' or '.join(suffixes)} file.{EXPORT_HINTS.get(path.suffix.lower(), '')}")
    if path.stat().st_size > MAX_BYTES:
        raise ToolError(f"{path.name} is over the {MAX_BYTES // (1024 * 1024)} MB limit")
    audit.opened(path)
    return path


def read_bytes(name: str, suffixes: tuple[str, ...] = ()) -> bytes:
    return existing(name, suffixes).read_bytes()


def decode(data: bytes) -> str:
    """Text exports come in UTF-8, UTF-16 or Windows-1252 (P6 and older Excel CSVs)."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def read_text(name: str, suffixes: tuple[str, ...] = ()) -> str:
    return decode(read_bytes(name, suffixes))


def write_new(name: str, data: bytes, suffix: str) -> str:
    """Create a new file. If the name is taken, add -2, -3 and so on rather than replace anything."""
    path = resolve(name)
    if path.suffix.lower() != suffix:
        path = path.with_name(path.name + suffix)
    if "company-data" in (part.lower() for part in path.parts):
        raise ToolError("company-data holds the firm's own tables; only a person may change it")
    if not path.parent.is_dir():
        raise ToolError(f"the folder {path.parent} does not exist")
    for n in range(1, 100):
        target = path if n == 1 else path.with_name(f"{path.stem}-{n}{path.suffix}")
        if not _inside(target.resolve()):
            raise ToolError("that name points outside the allowed folders")
        try:
            with target.open("xb") as handle:
                handle.write(data)
            audit.opened(target)
            return str(target)
        except FileExistsError:
            continue
    raise ToolError(f"too many files named like {path.name}")


def list_files(args: dict[str, Any]) -> dict[str, Any]:
    if not _roots:
        raise ToolError(HOW_TO_ENABLE)
    contains = str(args.get("contains") or "").lower()
    found, truncated = [], False
    for root in _roots:
        for folder, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(names):
                path = Path(folder) / name
                if name.startswith(".") or (contains and contains not in str(path.relative_to(root)).lower()):
                    continue
                if not _inside(path.resolve()):
                    continue
                if len(found) >= MAX_LISTED:
                    truncated = True
                    break
                found.append({"path": str(path), "size_kb": round(path.stat().st_size / 1024, 1)})
            if truncated:
                break
    return {"folders": [str(r) for r in _roots], "files": found, "truncated": truncated}
