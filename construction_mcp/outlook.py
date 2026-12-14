"""Outlook ``.msg`` files, which is what dragging an email out of classic Outlook gives you.

A .msg is a compound file (Microsoft's MS-CFB: a small filesystem inside one file) holding one stream per
message property (MS-OXMSG). Only what a reader needs is pulled out: who, when, subject, body, attachments.
"""

from __future__ import annotations

import codecs
import re
import struct
from datetime import datetime, timedelta
from html import unescape

from .protocol import ToolError

MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
END = 0xFFFFFFFA  # this value and above mark free and end-of-chain sectors
NOBODY = 0xFFFFFFFF


class _Compound:
    def __init__(self, data: bytes):
        if data[:8] != MAGIC:
            raise ToolError("this is not a readable Outlook .msg file")
        self.data = data
        shift, mini_shift = struct.unpack_from("<HH", data, 30)
        if shift not in (9, 12) or mini_shift != 6:
            raise ToolError("this .msg file is damaged")
        self.size = 1 << shift
        (fat_count, first_dir, _, self.cutoff, first_mini, _, difat, difat_count) = struct.unpack_from("<8I", data, 44)
        sectors = list(struct.unpack_from("<109I", data, 76))
        for _ in range(min(difat_count, len(data) // self.size)):
            if difat >= END:
                break
            block = self._ints(self._sector(difat))
            sectors += block[:-1]
            difat = block[-1]
        self.fat: list[int] = []
        for number in sectors[:min(fat_count, len(data) // self.size)]:
            self.fat += self._ints(self._sector(number))
        # directory entries: (name, type, left, right, child, first sector, size)
        self.entries = []
        directory = self._chain(first_dir)
        for at in range(0, len(directory) - 127, 128):
            length = struct.unpack_from("<H", directory, at + 64)[0]
            name = directory[at:at + max(0, min(length, 64) - 2)].decode("utf-16-le", errors="replace")
            left, right, child = struct.unpack_from("<3I", directory, at + 68)
            start, size = struct.unpack_from("<II", directory, at + 116)
            self.entries.append((name, directory[at + 66], left, right, child, start, size))
        if not self.entries:
            raise ToolError("this .msg file is damaged")
        self.mini = self._chain(self.entries[0][5])
        self.mini_fat = self._ints(self._chain(first_mini))

    @staticmethod
    def _ints(block: bytes) -> list[int]:
        return list(struct.unpack(f"<{len(block) // 4}I", block[:len(block) // 4 * 4]))

    def _sector(self, number: int) -> bytes:
        block = self.data[(number + 1) * self.size:(number + 2) * self.size]
        if len(block) < self.size:  # the last sector of some writers is short
            block = block.ljust(self.size, b"\0")
            if (number + 1) * self.size >= len(self.data):
                raise ToolError("this .msg file is cut short")
        return block

    def _chain(self, start: int) -> bytes:
        out, seen = [], set()
        while start < END:
            if start in seen or start >= len(self.fat):
                raise ToolError("this .msg file is damaged")
            seen.add(start)
            out.append(self._sector(start))
            start = self.fat[start]
        return b"".join(out)

    def children(self, index: int) -> dict[str, int]:
        """name -> entry index for everything directly inside a storage (kept as a tree of siblings)."""
        found: dict[str, int] = {}
        stack, seen = [self.entries[index][4]], set()
        while stack:
            n = stack.pop()
            if n == NOBODY or n >= len(self.entries) or n in seen:
                continue
            seen.add(n)
            found[self.entries[n][0].lower()] = n
            stack += self.entries[n][2:4]
        return found

    def read(self, index: int) -> bytes:
        _, _, _, _, _, start, size = self.entries[index]
        if size > len(self.data):
            raise ToolError("this .msg file is damaged")
        if size >= self.cutoff:
            return self._chain(start)[:size]
        out, seen = [], set()
        while start < END:
            if start in seen or start >= len(self.mini_fat):
                raise ToolError("this .msg file is damaged")
            seen.add(start)
            out.append(self.mini[start * 64:(start + 1) * 64])
            start = self.mini_fat[start]
        return b"".join(out)[:size]


class _Storage:
    def __init__(self, file: _Compound, index: int, top: bool = False, codepage: str = "cp1252"):
        self.file, self.inside = file, file.children(index)
        # fixed-size properties live together in one table, after a header whose length depends on what holds it
        self.values: dict[int, int] = {}
        found = self.inside.get("__properties_version1.0")
        if found is not None:
            table = file.read(found)
            for at in range(32 if top else 8, len(table) - 15, 16):
                tag, _, value = struct.unpack_from("<IIQ", table, at)
                self.values[tag] = value
        # failing a stated code page, the one the mail was sent in says which Windows one the strings are stored in
        sent_as = self.values.get(0x3FDE0003, 0) & 0xFFFFFFFF
        sent_as = {50220: 932, 50221: 932, 50222: 932, 51932: 932, 20932: 932, 51949: 949, 28591: 1252, 20127: 1252, 20866: 1251}.get(sent_as, sent_as)
        self.codepage = _codec(self.values.get(0x3FFD0003, 0) & 0xFFFFFFFF) or _codec(sent_as) or codepage

    def stream(self, tag: str) -> bytes:
        index = self.inside.get(f"__substg1.0_{tag}".lower())
        return self.file.read(index) if index is not None else b""

    def text(self, tag: str) -> str:
        """A string property: stored as UTF-16 (001F) or in the sender's code page (001E)."""
        wide = self.stream(tag + "001F")
        if wide:
            return wide.decode("utf-16-le", errors="replace").rstrip("\0")
        return self.stream(tag + "001E").decode(self.codepage, errors="replace").rstrip("\0")


def _codec(number: int) -> str | None:
    """Python's name for a Windows code page."""
    name = {65001: "utf-8", 20127: "ascii", 28591: "latin-1", 50220: "iso2022_jp", 0: ""}.get(number, f"cp{number}")
    try:
        return codecs.lookup(name).name if name else None
    except LookupError:
        return None


def _sent(message: _Storage) -> str:
    """The time it was sent, or delivered."""
    for tag in (0x00390040, 0x0E060040):
        if message.values.get(tag):
            try:
                return (datetime(1601, 1, 1) + timedelta(microseconds=message.values[tag] // 10)).strftime("%Y-%m-%d %H:%M UTC")
            except OverflowError:
                continue
    return ""


# ------------------------------------------------------------------ rich text bodies

# the text every compressed stream may copy from before it has written any of its own (MS-OXRTFCP)
_SEED = (b"{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern \\fscript "
         b"\\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par "
         b"\\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx")
MAX_RTF = 8 * 1024 * 1024
# the code page behind each \fcharset number in a font table
_CHARSETS = {0: 1252, 128: 932, 129: 949, 134: 936, 136: 950, 161: 1253, 162: 1254, 163: 1258, 177: 1255, 178: 1256, 186: 1257, 204: 1251, 222: 874, 238: 1250}


def _decompress(data: bytes) -> bytes:
    if len(data) < 16:
        return b""
    _, size, kind, _ = struct.unpack_from("<4I", data, 0)
    if kind == 0x414C454D:  # "MELA": stored as is
        return data[16:16 + min(size, MAX_RTF)]
    if kind != 0x75465A4C:  # "LZFu"
        return b""
    window = bytearray(4096)
    window[:len(_SEED)] = _SEED
    write, at, out = len(_SEED), 16, bytearray()
    while at < len(data) and len(out) < MAX_RTF:
        control, at = data[at], at + 1
        for bit in range(8):
            if control >> bit & 1:  # copy an earlier run
                if at + 2 > len(data):
                    return bytes(out)
                word, at = data[at] << 8 | data[at + 1], at + 2
                offset, length = word >> 4, (word & 15) + 2
                if offset == write:
                    return bytes(out)
                for i in range(length):
                    byte = window[(offset + i) % 4096]
                    out.append(byte)
                    window[write] = byte
                    write = (write + 1) % 4096
            else:
                if at >= len(data):
                    return bytes(out)
                byte, at = data[at], at + 1
                out.append(byte)
                window[write] = byte
                write = (write + 1) % 4096
    return bytes(out)


_RTF = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z'])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_HIDDEN = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "themedata", "datastore", "listtable", "listoverridetable"}
_BREAKS = {"par": "\n", "line": "\n", "row": "\n", "tab": "\t", "cell": "\t"}


def _rtf_text(rtf: str, codepage: str) -> str:
    found = re.search(r"\\ansicpg(\d+)", rtf)
    codepage = (found and _codec(int(found.group(1)))) or codepage
    # each font carries its own character set, so what a byte means changes with the font
    fonts = {int(f): _codec(_CHARSETS.get(int(c), 0)) for f, c in re.findall(r"\\f(\d+)[^{};]*?\\fcharset(\d+)", rtf)}
    default = re.search(r"\\deff(\d+)", rtf)
    current = (default and fonts.get(int(default.group(1)))) or codepage
    out: list[str] = []
    pending = bytearray()  # \'hh bytes, decoded together: one character can take two
    stack: list[tuple[bool, int, str]] = []
    hidden, html_off, unicode_skip, skip = False, False, 1, 0

    def flush() -> None:
        if pending:
            out.append(pending.decode(current, errors="replace"))
            pending.clear()

    for m in _RTF.finditer(rtf):
        word, number, byte, symbol, brace, plain = m.groups()
        if byte:
            if skip:
                skip -= 1
            elif not hidden and not html_off:
                pending.append(int(byte, 16))
            continue
        flush()
        if brace == "{":
            stack.append((hidden, unicode_skip, current))
        elif brace == "}":
            if stack:
                hidden, unicode_skip, current = stack.pop()
        elif symbol:
            if symbol == "*":  # an optional destination; in HTML mail these hold the tags
                hidden = True
                tag = re.match(r"\\htmltag\d* ?(<br|</p|</div|</tr|</li)", rtf[m.end():m.end() + 40], re.I)
                if tag:
                    out.append("\n")
            elif not hidden and not html_off:
                out.append({"~": " ", "_": "-", "{": "{", "}": "}", "\\": "\\"}.get(symbol, "\n" if symbol in "\r\n" else ""))
        elif word:
            if word == "htmlrtf":
                html_off = number != "0"
            elif word in _HIDDEN:
                hidden = True
            elif word == "f" and number and not hidden:
                current = fonts.get(int(number)) or codepage
            elif word == "uc":
                unicode_skip = int(number or 1)
            elif not hidden and not html_off:
                if word == "u" and number:
                    out.append(chr(int(number) % 65536))
                    skip = unicode_skip
                else:
                    out.append(_BREAKS.get(word, ""))
        elif plain and not hidden and not html_off:
            out.append(plain[skip:])
            skip = max(0, skip - len(plain))
    flush()
    text = "".join(out).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def _body(message: _Storage) -> str:
    text = message.text("1000")
    if text.strip():
        return text
    raw = message.stream("10130102")
    html = raw.decode(_codec(message.values.get(0x3FDE0003, 0) & 0xFFFFFFFF) or "utf-8", errors="replace") if raw else message.text("1013")
    if html.strip():
        html = re.sub(r"(?is)<(script|style).*?</\1>", "", html)
        html = re.sub(r"(?i)<(br|/p|/div|/tr|/li)[^>]*>", "\n", html)
        return unescape(re.sub(r"<[^>]+>", " ", html))
    rich = message.stream("10090102")
    return _rtf_text(_decompress(rich).decode("latin-1"), message.codepage) if rich else ""


def read_msg(data: bytes) -> tuple[str, list[tuple[str, bytes | None]]]:
    """The message as text, and (name, contents) of each attachment. Contents are None for a forwarded email."""
    try:
        return _read(data)
    except (struct.error, IndexError, KeyError, ValueError, OverflowError) as exc:
        raise ToolError(f"this .msg file is damaged ({type(exc).__name__})") from None


def _read(data: bytes) -> tuple[str, list[tuple[str, bytes | None]]]:
    file = _Compound(data)
    message = _Storage(file, 0, top=True)
    name, address = message.text("0C1A"), message.text("5D01") or message.text("0C1F")
    sender = f"{name} <{address}>" if name and "@" in address else (name or address)
    headers = (("From", sender), ("To", message.text("0E04")), ("Date", _sent(message)), ("Subject", message.text("0037")))
    head = "".join(f"{label}: {value}\n" for label, value in headers if value)
    attachments: list[tuple[str, bytes | None]] = []
    for entry, index in sorted(message.inside.items()):
        if not entry.startswith("__attach_version1.0_"):
            continue
        part = _Storage(file, index, codepage=message.codepage)
        label = (part.text("3707") or part.text("3704") or part.text("3001") or "attachment").replace("\n", " ")
        forwarded = "__substg1.0_3701000d" in part.inside
        attachments.append((label, None if forwarded else part.stream("37010102")))
    return f"{head}\n{_body(message)}", attachments
