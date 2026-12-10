"""Roll a pay application forward inside the firm's own workbook.

Only the cells that hold amounts are rewritten. Styles, merged cells, column widths, logos, other sheets and
formulas are left exactly as they were, and the result is a new file.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from typing import Any
from xml.dom import minidom

from . import files, office
from .common import WRITES, tool
from .money import find_columns, read_pay_app
from .protocol import ToolError

REF = re.compile(r"^([A-Z]{1,3})([1-9]\d{0,6})$")


def _parse(data: bytes) -> minidom.Document:
    if b"\x00" in data or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ToolError("XML with a DOCTYPE or entities is refused")
    return minidom.parseString(data)


def _children(node: Any, name: str) -> list[Any]:
    return [c for c in node.childNodes if c.nodeType == c.ELEMENT_NODE and c.localName == name]


def _sheet_part(archive: zipfile.ZipFile, name: str) -> str:
    book = _parse(archive.read("xl/workbook.xml"))
    rels = _parse(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {r.getAttribute("Id"): r.getAttribute("Target") for r in rels.getElementsByTagNameNS("*", "Relationship")}
    for sheet in book.getElementsByTagNameNS("*", "sheet"):
        if sheet.getAttribute("name") == name:
            rid = sheet.getAttributeNS("http://schemas.openxmlformats.org/officeDocument/2006/relationships", "id")
            target = targets[rid]
            return target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
    raise ToolError(f"no sheet {name!r}")


class Sheet:
    def __init__(self, data: bytes):
        self.doc = _parse(data)
        self.data = self.doc.getElementsByTagNameNS("*", "sheetData")[0]
        self.prefix = self.data.prefix + ":" if self.data.prefix else ""

    def _element(self, name: str) -> Any:
        return self.doc.createElementNS(self.data.namespaceURI, self.prefix + name)

    def cell(self, column: int, row: int, create: bool = True) -> Any:
        row_node = next((r for r in _children(self.data, "row") if r.getAttribute("r") == str(row)), None)
        if row_node is None:
            if not create:
                return None
            row_node = self._element("row")
            row_node.setAttribute("r", str(row))
            after = next((r for r in _children(self.data, "row") if int(r.getAttribute("r") or 0) > row), None)
            self.data.insertBefore(row_node, after)
        ref = f"{office._name(column)}{row}"
        for cell in _children(row_node, "c"):
            if cell.getAttribute("r") == ref:
                return cell
        if not create:
            return None
        cell = self._element("c")
        cell.setAttribute("r", ref)
        after = next((c for c in _children(row_node, "c") if office._column(c.getAttribute("r")) > column), None)
        row_node.insertBefore(cell, after)
        return cell

    def is_formula(self, column: int, row: int) -> bool:
        cell = self.cell(column, row, create=False)
        return cell is not None and bool(_children(cell, "f"))

    def has_result(self, column: int, row: int) -> bool:
        cell = self.cell(column, row, create=False)
        return cell is not None and any(v.firstChild is not None for v in _children(cell, "v"))

    def put(self, column: int, row: int, value: Any) -> None:
        cell = self.cell(column, row)
        for child in list(cell.childNodes):
            cell.removeChild(child)
        if cell.hasAttribute("t"):
            cell.removeAttribute("t")
        if value is None or value == "":
            return
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            node = self._element("v")
            node.appendChild(self.doc.createTextNode(repr(round(float(value), 2))))
            cell.appendChild(node)
        else:
            cell.setAttribute("t", "inlineStr")
            holder, text = self._element("is"), self._element("t")
            text.appendChild(self.doc.createTextNode(office._CLEAN.sub("", str(value))))
            holder.appendChild(text)
            cell.appendChild(holder)

    def forget_results(self) -> None:
        """Drop stored formula results so nothing shows last month's totals before Excel recalculates."""
        for cell in self.doc.getElementsByTagNameNS("*", "c"):
            if _children(cell, "f"):
                for value in _children(cell, "v"):
                    cell.removeChild(value)


def _recalculate(data: bytes) -> bytes:
    book = _parse(data)
    settings = book.getElementsByTagNameNS("*", "calcPr")
    if settings:
        settings[0].setAttribute("fullCalcOnLoad", "1")
    else:
        root = book.documentElement
        node = book.createElementNS(root.namespaceURI, (root.prefix + ":" if root.prefix else "") + "calcPr")
        node.setAttribute("fullCalcOnLoad", "1")
        later = ("oleSize", "customWorkbookViews", "pivotCaches", "smartTagPr", "smartTagTypes", "webPublishing", "fileRecoveryPr", "webPublishObjects", "extLst")
        root.insertBefore(node, next((c for c in root.childNodes if c.nodeType == c.ELEMENT_NODE and c.localName in later), None))
    return book.toxml(encoding="UTF-8")


def pay_app_fill_template(args: dict[str, Any]) -> dict[str, Any]:
    source = files.existing(args.get("path"), (".xlsx", ".xlsm"))
    app = read_pay_app(args.get("path"), args.get("sheet"))
    rows = office.read_table(args.get("path"), app["sheet"])[app["sheet"]]
    columns = find_columns(rows)[1]
    if "previous" not in columns or "this" not in columns:
        raise ToolError("the sheet needs 'previous' and 'this period' columns to roll forward")
    roll = args.get("roll_forward", True)
    updates: dict[str, dict[str, Any]] = {}
    for u in args.get("updates") or []:
        if not isinstance(u, dict) or not str(u.get("item") or "").strip():
            raise ToolError("each update needs 'item' (item number or description) with 'this_period' or 'stored_materials'")
        updates[str(u["item"]).strip().lower()] = u
    data = source.read_bytes()
    kept_formulas, entered, used = [], [], set()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        office._zip(data, "Excel")  # size check
        part = _sheet_part(archive, app["sheet"])
        sheet = Sheet(archive.read(part))

        unknown_results = [
            f"{office._name(columns[c])}{line['row']}"
            for line in app["lines"] for c in ("previous", "this", "stored", "scheduled") if c in columns
            if sheet.is_formula(columns[c], line["row"]) and not sheet.has_result(columns[c], line["row"])
        ]
        if unknown_results:
            raise ToolError(f"cells {', '.join(unknown_results[:8])} are formulas with no stored result, so their amounts are unknown. Open the file in Excel, save it, and try again")

        def write(column: str, line: dict[str, Any], value: Any) -> None:
            if sheet.is_formula(columns[column], line["row"]):
                kept_formulas.append(f"{office._name(columns[column])}{line['row']}")
            else:
                sheet.put(columns[column], line["row"], value)

        for line in app["lines"]:
            key = next((k for k in (line["item"].lower(), line["description"].lower()) if k and k in updates), None)
            if key is None:
                key = next((k for k in updates if line["description"].lower().endswith(k)), None)
            if roll:
                write("previous", line, line["previous_completed"] + line["this_period"])
                write("this", line, 0)
            if key:
                used.add(key)
                for field, column in (("this_period", "this"), ("stored_materials", "stored")):
                    if updates[key].get(field) is not None:
                        amount = office.number(updates[key][field])
                        if amount is None:
                            raise ToolError(f"{updates[key]['item']}: {field} must be a number")
                        if column not in columns:
                            raise ToolError(f"the sheet has no column for {field}")
                        write(column, line, amount)
                        entered.append({"line": line["description"], field: amount})
        unknown = [updates[k]["item"] for k in updates if k not in used]
        if unknown:
            raise ToolError(f"no line matches: {', '.join(map(str, unknown))}. Nothing was written")
        for ref, value in (args.get("set_cells") or {}).items():
            m = REF.match(str(ref).upper())
            if not m:
                raise ToolError(f"'set_cells' keys are cell references such as B3, not {ref!r}")
            sheet.put(office._column(m.group(1)), int(m.group(2)), value)
        # totals and worked-out columns that someone typed, rather than calculated, are now last month's figures
        last = max(line["row"] for line in app["lines"])
        total_row = next((n for n, row in enumerate(rows[last:], last + 1) if any(isinstance(v, str) and re.search(r"\btotals?\b", v, re.I) for v in row)), None)
        derived = [c for c in ("to_date", "percent", "balance", "retainage") if c in columns]
        check = [(line["row"], c) for line in app["lines"] for c in derived]
        check += [(total_row, c) for c in ["previous", "this", "stored", *derived] if total_row and c in columns]
        stale = [f"{office._name(columns[c])}{row}" for row, c in check
                 if not sheet.is_formula(columns[c], row) and columns[c] < len(rows[row - 1]) and rows[row - 1][columns[c]] not in (None, "")]
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            for info in archive.infolist():
                content = archive.read(info.filename)
                if info.filename.startswith("xl/worksheets/") and info.filename.endswith(".xml"):
                    current = sheet if info.filename == part else Sheet(content)
                    current.forget_results()
                    content = current.doc.toxml(encoding="UTF-8")
                elif info.filename == "xl/workbook.xml":
                    content = _recalculate(content)
                target.writestr(info, content)
    saved = files.write_new(args.get("out_path"), out.getvalue(), source.suffix.lower())
    return {
        "saved": saved, "sheet": app["sheet"], "lines": len(app["lines"]), "entered": entered,
        "formula_cells_left_alone": kept_formulas[:50],
        "typed_cells_not_updated": stale[:60],
        "note": ("Your layout and formulas are unchanged. " + (f"WARNING: {len(stale)} cells hold typed figures, not formulas, and still show last month's amounts. Tell the user to update them. " if stale else "Totals recalculate when the file is opened. ")
                 + "Check the application number, dates and any header totals."),
    }


WRITE_TOOLS = [
    tool("pay_app_fill_template", "Fill your own pay app template", "Make next month's application inside the user's own Excel layout: roll this period into previous, enter new progress by line, set header cells. Formatting and formulas are kept; the original is not changed.",
         {"path": {"type": "string"}, "out_path": {"type": "string"}, "sheet": {"type": "string"},
          "roll_forward": {"type": "boolean", "default": True},
          "updates": {"type": "array", "items": {"type": "object", "properties": {"item": {"type": "string"}, "this_period": {"type": "number"}, "stored_materials": {"type": "number"}}, "required": ["item"]}},
          "set_cells": {"type": "object", "description": "Header cells, e.g. {\"B2\": 4, \"D2\": \"2026-04-30\"}"}},
         ["path", "out_path"], WRITES),
]
TOOLS: list[dict[str, Any]] = []
HANDLERS: dict[str, Any] = {}
WRITE_HANDLERS = {"pay_app_fill_template": pay_app_fill_template}
