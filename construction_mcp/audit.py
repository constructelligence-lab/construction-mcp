"""One line per tool call in a file: who, when, which tool, which files it opened, and how it ended. Never contents.

Each line carries a hash of itself and of the line before, so editing or removing a line breaks the chain and
``--verify-audit`` says where. That is evidence of tampering, not prevention: someone who can write the file can
rebuild it, or cut lines off its end. Ship it to your log system if that matters.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import platform
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_call = threading.local()
START = "0" * 64
NAMED = ("path", "paths", "certificates", "folder", "old_path", "new_path", "previous_path", "current_path", "out_path", "save_as",
         "connection", "resource", "project_id")


def begin() -> None:
    _call.opened = []


def opened(path: Path) -> None:
    seen = getattr(_call, "opened", None)
    if seen is not None and str(path) not in seen:
        seen.append(str(path))


def _who() -> str:
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return str(getattr(os, "getuid", lambda: "?")())


def _digest(entry: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class Log:
    def __init__(self, path: str, version: str):
        self.path = Path(path.replace("{user}", _who())).expanduser()
        self.version = version
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.check()

    def check(self) -> None:
        """Raise OSError if the log cannot be written, so that nothing runs unrecorded."""
        with self.path.open("ab"):
            pass

    def write(self, tool: str, arguments: dict[str, Any], outcome: str, client: str = "", detail: str = "") -> None:
        entry = {
            "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "user": _who(), "host": platform.node(),
            "version": self.version, "client": client, "tool": tool, "outcome": outcome,
            "asked": {k: str(arguments[k])[:300] for k in NAMED if k in arguments},
            "opened": getattr(_call, "opened", [])[:200],
        }
        if detail:
            entry["detail"] = detail[:200]
        with _lock, self.path.open("a+b") as handle:
            _hold(handle)  # several apps may each run a server that writes to the same file
            try:
                entry["previous"] = _last(handle)
                entry["hash"] = _digest(entry)
                handle.write((json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))
                handle.flush()
            finally:
                _release(handle)


def _hold(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _release(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _last(handle: Any) -> str:
    """The hash on the last line; the start value for an empty file."""
    end = handle.seek(0, os.SEEK_END)
    if not end:
        return START
    handle.seek(max(0, end - 200_000))
    line = handle.read().rstrip(b"\n").rsplit(b"\n", 1)[-1]
    try:
        return str(json.loads(line)["hash"])
    except (ValueError, KeyError, TypeError):
        return "broken"


def verify(path: str) -> tuple[bool, str]:
    previous, count = START, 0
    with Path(path).expanduser().open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            try:
                entry = json.loads(line)
                stated = entry.pop("hash")
                if entry["previous"] != previous:
                    return False, f"line {number}: does not follow the line before it (a line was removed, added or moved)"
                if _digest(entry) != stated:
                    return False, f"line {number}: was changed after it was written"
            except (ValueError, KeyError, TypeError, AttributeError):
                return False, f"line {number}: is not an audit entry"
            previous, count = stated, count + 1
    return True, f"{count} entries, chain intact"
