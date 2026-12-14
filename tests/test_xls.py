"""Old .xls workbooks, built here record by record."""

from __future__ import annotations

import struct
import unittest

from test_outlook import compound
from test_tools import HANDLERS, Folder

from construction_mcp import office
from construction_mcp.protocol import ToolError
from construction_mcp.xls import read_xls


def record(kind: int, body: bytes) -> bytes:
    return struct.pack("<HH", kind, len(body)) + body


def bof(what: int) -> bytes:
    return record(0x0809, struct.pack("<4H2I", 0x0600, what, 0, 0, 0, 6))


def workbook(rows: list[list], split: int = 40) -> bytes:
    """One sheet. Text goes in the shared strings table, broken into small records to exercise the joins."""
    strings = [v for row in rows for v in row if isinstance(v, str)]
    blocks, block = [], struct.pack("<II", len(strings), len(strings))
    for text in strings:
        block += struct.pack("<HB", len(text), 1)
        raw = text.encode("utf-16-le")
        while raw:
            room = (split - len(block)) // 2 * 2
            if room <= 0:
                blocks.append(block)
                block = b"\x01"  # a carried-on string restates that it is two bytes a character
                continue
            block, raw = block + raw[:room], raw[room:]
        if len(block) > split - 8:
            blocks.append(block)
            block = b""
    blocks.append(block)
    shared = record(0x00FC, blocks[0]) + b"".join(record(0x003C, b) for b in blocks[1:])
    cells, index = b"", 0
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if isinstance(v, str):
                cells += record(0x00FD, struct.pack("<HHHI", r, c, 0, index))
                index += 1
            elif isinstance(v, int):
                cells += record(0x027E, struct.pack("<HHHI", r, c, 0, (v << 2 | 2) & 0xFFFFFFFF))
            elif v is not None:
                cells += record(0x0203, struct.pack("<HHHd", r, c, 0, v))
    name = b"Pay App"
    boundsheet = lambda at: record(0x0085, struct.pack("<IBBBB", at, 0, 0, len(name), 0) + name)
    start = len(bof(5) + boundsheet(0) + shared + record(0x000A, b""))
    stream = bof(5) + boundsheet(start) + shared + record(0x000A, b"") + bof(16) + cells + record(0x000A, b"")
    return compound({"Workbook": stream})


ROWS = [["Item", "Description", "Scheduled value", "From previous", "This period"],
        [1, "Concrete foundations and slab on grade", 100000, 40000, 20000],
        [2, "Structural steel: columns, beams, deck — 鉄骨", 50000.5, 500, -10],
        [None, "Total", 150000.5, 40500, 19990]]


class OldExcel(Folder):
    def test_cells_and_text_split_across_records(self):
        self.assertEqual(read_xls(workbook(ROWS))["Pay App"][1:], ROWS[1:])

    def test_a_pay_application_from_xls(self):
        self.put("app.xls", workbook(ROWS))
        out = HANDLERS["pay_app_check_file"]({"path": "app.xls", "retainage_percent": 10})
        self.assertEqual((out["line_count"], out["arithmetic_error_count"]), (2, 0), out["arithmetic_errors"])

    def test_html_and_tab_text_saved_as_xls(self):
        html = b"<html><table><tr><th colspan=2>Vendor</th><th>Amount</th></tr><tr><td>Apex &amp; Co</td><td></td><td>$5</td></tr></table></html>"
        self.assertEqual(read_xls(html)["Table 1"], [["Vendor", None, "Amount"], ["Apex & Co", "", "$5"]])
        self.assertEqual(office.read_table(self.put("t.xls", b"A\tB\n1\t2\n"))["Sheet1"], [["A", "B"], ["1", "2"]])

    def test_damaged_files_are_refused(self):
        good = workbook(ROWS)
        for bad in (b"\x00\x01\x02", good[:700], good[:48] + b"\x99\x99\x00\x00" + good[52:]):
            with self.assertRaises(ToolError):
                read_xls(bad)


if __name__ == "__main__":
    unittest.main()
