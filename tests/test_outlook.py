"""Outlook .msg files, built here so the tests need nobody else's email."""

from __future__ import annotations

import struct
import unittest

from test_tools import HANDLERS, Folder

from construction_mcp import money, outlook
from construction_mcp.protocol import ToolError

END, FREE = 0xFFFFFFFE, 0xFFFFFFFF


def compound(tree: dict) -> bytes:
    """A minimal compound file: {name: bytes for a stream, dict for a storage}. Small streams go in the mini stream."""
    entries = [["Root Entry", 5, FREE, FREE, b""]]  # name, type, right sibling, child, data

    def add(parent: int, items: dict) -> None:
        last = None
        for name, value in items.items():
            entries.append([name, 1 if isinstance(value, dict) else 2, FREE, FREE, b"" if isinstance(value, dict) else value])
            me = len(entries) - 1
            if last is None:
                entries[parent][3] = me
            else:
                entries[last][2] = me
            last = me
            if isinstance(value, dict):
                add(me, value)

    add(0, tree)
    sectors, fat, mini, mini_fat, starts = [], [], b"", [], []

    def chain(data: bytes) -> int:
        if not data:
            return END
        first = len(sectors)
        for at in range(0, len(data), 512):
            sectors.append(data[at:at + 512].ljust(512, b"\0"))
            fat.append(len(sectors))
        fat[-1] = END
        return first

    for entry in entries[1:]:
        data = entry[4]
        if 0 < len(data) < 4096:
            starts.append(len(mini_fat))
            blocks = (len(data) + 63) // 64
            mini_fat += [len(mini_fat) + n + 1 for n in range(blocks - 1)] + [END]
            mini += data.ljust(blocks * 64, b"\0")
        else:
            starts.append(chain(data))
    starts = [chain(mini)] + starts
    entries[0][4] = mini
    first_mini = chain(struct.pack(f"<{len(mini_fat)}I", *mini_fat))
    directory = b""
    for (name, kind, right, child, data), start in zip(entries, starts):
        wide = name.encode("utf-16-le")
        directory += struct.pack("<64sHBB3I36xIQ", wide, len(wide) + 2, kind, 1, FREE, right, child, start, len(data))
    first_dir = chain(directory)
    first_fat = len(sectors)
    fat.append(0xFFFFFFFD)
    sectors.append(struct.pack("<128I", *(fat + [FREE] * (128 - len(fat)))))
    header = outlook.MAGIC + bytes(16) + struct.pack("<5H6x", 0x3E, 3, 0xFFFE, 9, 6)
    header += struct.pack("<9I", 0, 1, first_dir, 0, 4096, first_mini, 1, END, 0)
    header += struct.pack("<109I", first_fat, *[FREE] * 108)
    return header + b"".join(sectors)


def wide(text: str) -> bytes:
    return text.encode("utf-16-le")


def stored_rtf(text: str) -> bytes:
    data = text.encode("latin-1")
    return struct.pack("<4I", len(data) + 12, len(data), 0x414C454D, 0) + data


def email(body: dict | None = None, attachment: bytes | None = None) -> bytes:
    tree = {
        "__substg1.0_0037001F": wide("Drywall quote"), "__substg1.0_0C1A001F": wide("Birch Drywall"), "__substg1.0_0C1F001F": wide("bids@birch.example"),
        **(body or {"__substg1.0_1000001F": wide("Our price is $84,500.\r\n\r\nExclusions:\r\n- Scaffolding\r\n")}),
    }
    if attachment is not None:
        tree["__attach_version1.0_#00000000"] = {"__substg1.0_3707001F": wide("scope.txt"), "__substg1.0_37010102": attachment}
    return compound(tree)


class OutlookFiles(Folder):
    def test_a_quote_dragged_out_of_outlook(self):
        attachment = ("Fire caulking by others. " * 400).encode()  # large enough to leave the mini stream
        self.put("quotes/birch.msg", email(attachment=attachment))
        quote = money.read_quote("quotes/birch.msg")
        self.assertEqual(quote["bidder_guess"], "Birch Drywall")
        self.assertEqual([p["amount"] for p in quote["totals"]], [84500])
        self.assertIn("Scaffolding", quote["exclusions"])
        text = HANDLERS["read_document"]({"path": "quotes/birch.msg"})["pages"]
        self.assertIn("Subject: Drywall quote", text[0]["text"])
        self.assertEqual(text[1]["text"].count("Fire caulking by others."), 400)
        self.assertEqual(len(HANDLERS["bid_collect"]({"folder": "quotes"})["quotes"]), 1)

    def test_rich_text_body_follows_the_fonts_character_set(self):
        rtf = (r"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0\fcharset0 Arial;}{\f1\fcharset128 MS Gothic;}}"
               r"{\*\htmltag <p>}\htmlrtf {\htmlrtf0 Price \'80500\par {\f1 \'93\'fa\'96\'7b}\htmlrtf }\htmlrtf0 \u233?!}")
        self.put("a.msg", email({"__substg1.0_10090102": stored_rtf(rtf)}))
        body = HANDLERS["read_document"]({"path": "a.msg"})["pages"][0]["text"]
        self.assertIn("Price €500\n日本é!", body)

    def test_damaged_files_are_refused_not_crashed_on(self):
        good = email()
        for bad in (b"not an email", good[:600], good[:8] + bytes(len(good) - 8), good[:48] + b"\x99\x99\x00\x00" + good[52:]):
            with self.assertRaises(ToolError):
                outlook.read_msg(bad)


if __name__ == "__main__":
    unittest.main()
