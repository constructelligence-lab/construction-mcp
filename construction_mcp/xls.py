"""Old Excel ``.xls`` workbooks, which plenty of accounting and estimating systems still export.

The file is a compound file holding a stream of records (MS-XLS). Only cell values are read; a formula gives
the result Excel last stored. Some systems give an HTML table the ``.xls`` name, so that is read too.
"""

from __future__ import annotations

import codecs
import struct
from html.parser import HTMLParser
from typing import Any

from . import files
from .outlook import MAGIC, _Compound, _codec
from .protocol import ToolError

MAX_ROWS = 20000
MAX_COLUMNS = 200


def _number(value: float) -> Any:
    return int(value) if value.is_integer() else value


def _rk(raw: int) -> Any:
    """A number packed into four bytes: an integer or the top of a double, perhaps times 100."""
    if raw & 2:
        value = float(raw >> 2) - (1 << 30 if raw & 0x80000000 else 0)
    else:
        value = struct.unpack("<d", struct.pack("<II", 0, raw & 0xFFFFFFFC))[0]
    return _number(value / 100 if raw & 1 else value)


class _Pieces:
    """The shared strings table runs over several records, and may break in the middle of a string."""

    def __init__(self, blocks: list[bytes]):
        self.blocks, self.block, self.at = blocks, 0, 0

    def _next(self) -> None:
        self.block, self.at = self.block + 1, 0
        if self.block >= len(self.blocks):
            raise IndexError("strings cut short")

    def take(self, size: int) -> bytes:
        out = b""
        while len(out) < size:
            if self.at >= len(self.blocks[self.block]):
                self._next()
            piece = self.blocks[self.block][self.at:self.at + size - len(out)]
            out += piece
            self.at += len(piece)
        return out

    def string(self) -> str:
        length, flags = struct.unpack("<HB", self.take(3))
        runs = struct.unpack("<H", self.take(2))[0] if flags & 8 else 0
        extra = struct.unpack("<I", self.take(4))[0] if flags & 4 else 0
        wide, text = flags & 1, ""
        while length:
            if self.at >= len(self.blocks[self.block]):
                self._next()
                wide = self.take(1)[0] & 1  # a string that carries on says again how wide its characters are
            fits = min(length, (len(self.blocks[self.block]) - self.at) // (2 if wide else 1))
            if not fits:
                raise IndexError("strings cut short")
            raw = self.take(fits * (2 if wide else 1))
            text += raw.decode("utf-16-le" if wide else "latin-1", errors="replace")
            length -= fits
        self.take(runs * 4 + extra)
        return text


def _records(stream: bytes, at: int = 0):
    while at + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, at)
        yield kind, stream[at + 4:at + 4 + size]
        at += 4 + size


def _workbook(data: bytes) -> dict[str, list[list[Any]]]:
    file = _Compound(data)
    streams = file.children(0)
    index = streams.get("workbook", streams.get("book"))
    if index is None:
        raise ToolError("there is no workbook in this .xls file")
    stream = file.read(index)

    sheets: list[tuple[str, int]] = []
    shared_blocks: list[bytes] = []
    total, version, codepage, last = 0, 0x600, "cp1252", None
    for kind, body in _records(stream):
        if kind == 0x0809 and version == 0x600:
            version = struct.unpack_from("<H", body)[0]
        elif kind == 0x002F:
            raise ToolError("the .xls file is password-protected")
        elif kind == 0x0042:
            number = struct.unpack_from("<H", body)[0]
            codepage = _codec(number) or codepage if number != 1200 else codepage
        elif kind == 0x0085 and body[5] == 0:  # worksheets, not charts or macros
            offset, length = struct.unpack_from("<I", body)[0], body[6]
            if version >= 0x600:
                name = body[8:].decode("utf-16-le" if body[7] & 1 else "latin-1", errors="replace")[:length]
            else:
                name = body[7:7 + length].decode(codepage, errors="replace")
            sheets.append((name, offset))
        elif kind == 0x00FC:
            total = struct.unpack_from("<I", body, 4)[0]
            shared_blocks = [body[8:]]
        elif kind == 0x003C and last == 0x00FC:
            shared_blocks.append(body)
            continue
        elif kind == 0x000A:
            break
        last = kind
    strings: list[str] = []
    if shared_blocks:
        pieces = _Pieces(shared_blocks)
        for _ in range(min(total, len(stream) // 3)):
            strings.append(pieces.string())

    def text_at(body: bytes, at: int) -> str:
        length = struct.unpack_from("<H", body, at)[0]
        if version < 0x600:
            return body[at + 2:at + 2 + length].decode(codepage, errors="replace")
        wide = body[at + 2] & 1
        return body[at + 3:at + 3 + length * (2 if wide else 1)].decode("utf-16-le" if wide else "latin-1", errors="replace")

    out: dict[str, list[list[Any]]] = {}
    for name, offset in sheets:
        cells: dict[tuple[int, int], Any] = {}
        waiting = None  # a formula whose text result is in the next record
        depth = 0
        for kind, body in _records(stream, offset):
            if kind == 0x0809:
                depth += 1
            elif kind == 0x000A:
                depth -= 1
                if depth <= 0:
                    break
            if depth != 1:  # charts embedded in a sheet have their own cells
                continue
            if kind == 0x0207 and waiting:
                cells[waiting] = text_at(body, 0)
                waiting = None
                continue
            if kind not in (0x00FD, 0x0203, 0x027E, 0x00BD, 0x0204, 0x0006, 0x0205):
                continue
            row, col = struct.unpack_from("<HH", body)
            if row >= MAX_ROWS:
                raise ToolError(f"the sheet has more than {MAX_ROWS:,} rows. Export fewer, so that nothing is silently left out")
            if kind == 0x00BD:
                for i in range((len(body) - 6) // 6):
                    cells[(row, col + i)] = _rk(struct.unpack_from("<I", body, 6 + i * 6)[0])
            elif kind == 0x00FD:
                cells[(row, col)] = strings[struct.unpack_from("<I", body, 6)[0]]
            elif kind == 0x0203:
                cells[(row, col)] = _number(struct.unpack_from("<d", body, 6)[0])
            elif kind == 0x027E:
                cells[(row, col)] = _rk(struct.unpack_from("<I", body, 6)[0])
            elif kind == 0x0204:
                cells[(row, col)] = text_at(body, 6)
            elif kind == 0x0205:
                if not body[7]:
                    cells[(row, col)] = bool(body[6])
            elif body[12:14] != b"\xff\xff":  # a formula with a number stored
                cells[(row, col)] = _number(struct.unpack_from("<d", body, 6)[0])
            elif body[6] == 0:
                waiting = (row, col)
            elif body[6] == 1:
                cells[(row, col)] = bool(body[8])
        out[name] = _grid(cells)
    return out


def _grid(cells: dict[tuple[int, int], Any]) -> list[list[Any]]:
    rows: list[list[Any]] = [[] for _ in range(max((r for r, _ in cells), default=-1) + 1)]
    for (row, col), value in sorted(cells.items()):
        if col < MAX_COLUMNS:
            rows[row] += [None] * (col - len(rows[row])) + [value]
    return rows


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[Any]]] = []
        self.cell: list[str] | None = None
        self.span = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            if len(self.tables[-1]) >= MAX_ROWS:
                raise ToolError(f"the sheet has more than {MAX_ROWS:,} rows. Export fewer, so that nothing is silently left out")
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables and self.tables[-1]:
            self.cell = []
            wide = dict(attrs).get("colspan") or "1"
            self.span = min(int(wide), MAX_COLUMNS) if wide.isdigit() else 1
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self.cell is not None:
            self.tables[-1][-1] += [" ".join("".join(self.cell).split())] + [None] * (self.span - 1)
            self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)


def read_xls(data: bytes) -> dict[str, list[list[Any]]]:
    """Every sheet as rows of values."""
    if data[:8] == MAGIC:
        try:
            return _workbook(data)
        except (struct.error, IndexError, KeyError, ValueError, OverflowError) as exc:
            raise ToolError(f"this .xls file is damaged ({type(exc).__name__})") from None
    head = data[:2000].lstrip(codecs.BOM_UTF8).lstrip().lower()
    if head.startswith(b"<") and (b"<table" in data.lower() or b"<html" in head):
        parser = _Tables()
        parser.feed(data.decode("utf-8-sig", errors="replace"))
        tables = {f"Table {n}": rows for n, rows in enumerate(parser.tables, 1) if rows}
        if tables:
            return tables
    if b"\t" in data[:4000] and b"\0" not in data[:4000]:  # tab-separated text under an .xls name
        rows = files.decode(data).splitlines()
        if len(rows) > MAX_ROWS:
            raise ToolError(f"the sheet has more than {MAX_ROWS:,} rows. Export fewer, so that nothing is silently left out")
        return {"Sheet1": [line.split("\t") for line in rows]}
    raise ToolError("this .xls file is not a kind that can be read. Open it in Excel and save it as .xlsx")
