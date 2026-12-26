"""Reading and writing the files contractors actually send: Excel, Word, CSV and PDF.

Excel and Word are zip files of XML, so the standard library is enough. PDF needs the optional ``pypdf``
package (``pip install "construction-mcp[pdf]"``; the one-click bundle includes it).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, timedelta
from html import escape, unescape
from typing import Any
from xml.etree import ElementTree as ET

from . import files, outlook, xls
from .protocol import ToolError

MAX_UNPACKED = 200 * 1024 * 1024
MAX_ROWS = 20000
TOO_LONG = f"the sheet has more than {MAX_ROWS:,} rows. Export fewer (one job, or open items only), so that nothing is silently left out"
MAX_COLUMNS = 200
MAX_PAGES = 3000

SS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _zip(data: bytes, what: str) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ToolError(f"this is not a readable {what} file (old binary formats and password-protected files are not supported)") from None
    if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
        raise ToolError(f"the {what} file is too large once unpacked")
    return archive


def _xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    data = archive.read(name)
    # a NUL byte means UTF-16, which would slip a DOCTYPE past the check below; Office writes UTF-8
    if b"\x00" in data or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ToolError("XML with a DOCTYPE or entities is refused")
    return ET.fromstring(data)


# --------------------------------------------------------------------------- reading spreadsheets

def _column(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def read_xlsx(data: bytes) -> dict[str, list[list[Any]]]:
    """Every sheet as rows of values. Formulas give the value Excel last calculated."""
    archive = _zip(data, "Excel (.xlsx)")
    try:
        names = set(archive.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for item in _xml(archive, "xl/sharedStrings.xml").findall(f"{SS}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{SS}t")))
        targets = {r.get("Id"): r.get("Target") for r in _xml(archive, "xl/_rels/workbook.xml.rels")}
        sheets: dict[str, list[list[Any]]] = {}
        for sheet in _xml(archive, "xl/workbook.xml").iter(f"{SS}sheet"):
            target = targets.get(sheet.get(f"{REL}id"), "")
            part = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            if part not in names:
                continue
            rows: list[list[Any]] = []
            for row in _xml(archive, part).iter(f"{SS}row"):
                index = int(row.get("r") or len(rows) + 1)
                if index > MAX_ROWS:
                    if any(c.find(f"{SS}v") is not None or c.find(f"{SS}is") is not None for c in row):
                        raise ToolError(TOO_LONG)
                    continue  # formatting dragged far down the sheet holds nothing
                while len(rows) < index - 1:
                    rows.append([])
                values: list[Any] = []
                for cell in row.findall(f"{SS}c"):
                    col = _column(cell.get("r", "")) if cell.get("r") else len(values)
                    if col >= MAX_COLUMNS:
                        continue
                    while len(values) <= col:
                        values.append(None)
                    kind, v = cell.get("t", "n"), cell.findtext(f"{SS}v")
                    if kind == "s" and v:
                        values[col] = shared[int(v)]
                    elif kind == "inlineStr":
                        values[col] = "".join(t.text or "" for t in cell.iter(f"{SS}t"))
                    elif kind == "b" and v is not None:
                        values[col] = v == "1"
                    elif kind in ("str", "e"):
                        values[col] = v
                    elif v:  # some writers store a formula with an empty result
                        number = float(v)
                        values[col] = int(number) if number.is_integer() else number
                rows.append(values)
            sheets[sheet.get("name", f"Sheet{len(sheets) + 1}")] = rows
    except (KeyError, IndexError, ValueError, ET.ParseError) as exc:
        raise ToolError(f"could not read the spreadsheet: {exc}") from None
    return sheets


SPREADSHEETS = (".xlsx", ".xlsm", ".xls")


def read_workbook(data: bytes, suffix: str) -> dict[str, list[list[Any]]]:
    if suffix == ".xls" and data[:2] != b"PK":  # some are .xlsx under the old name
        return xls.read_xls(data)
    return read_xlsx(data)


def read_table(path: str, sheet: str | None = None) -> dict[str, list[list[Any]]]:
    """Sheets of an .xlsx, .xlsm, .xls or .csv file inside the project folder."""
    found = files.existing(path, (".xlsx", ".xlsm", ".xls", ".csv", ".tsv", ".txt"))
    if found.suffix.lower() in SPREADSHEETS:
        sheets = read_workbook(found.read_bytes(), found.suffix.lower())
    else:
        text = files.decode(found.read_bytes())
        head = next((l for l in text.splitlines() if l.strip(" ,;\t")), "")  # the heading line, where no amounts confuse the count
        delimiter = "\t" if found.suffix.lower() == ".tsv" or "\t" in head else (";" if head.count(";") > head.count(",") else ",")
        rows = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)]
        if any(any(v.strip() for v in r) for r in rows[MAX_ROWS:]):
            raise ToolError(TOO_LONG)
        sheets = {found.stem: rows[:MAX_ROWS]}
    if sheet:
        if sheet not in sheets:
            raise ToolError(f"no sheet {sheet!r}; sheets: {', '.join(sheets)}")
        return {sheet: sheets[sheet]}
    if not sheets:
        raise ToolError("the file has no sheets")
    return sheets


def number(value: Any) -> float | None:
    """A number from a cell: handles currency symbols, thousands separators and (negatives)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    bare = re.sub(r"(?:CA|AU|NZ|US|HK|SG|C|A)\$|[$€£%\s]|USD|EUR|GBP|CAD|AUD|NZD", "", text)
    if bare == "-" and re.search(r"[$€£]", text):
        return 0.0  # "$ -" is how Excel's accounting format writes zero
    # Excel writes a negative as "$ (1,250.00)", with the symbol outside the brackets; ledgers as "1,250.00-"
    negative = bare.startswith("(") and bare.endswith(")") or bare.endswith("-") and len(bare) > 1
    if negative:
        bare = bare[1:-1] if bare.startswith("(") else bare[:-1]
        if bare.startswith(("+", "-")):
            bare = bare[1:]
    text = bare
    if re.fullmatch(r"[+-]?(\d+,\d{1,2}|\d{1,3}(\.\d{3})+,\d+)", text):  # 1234,50 and 1.234,50: the comma is the decimal point
        text = text.replace(".", "").replace(",", ".")
    text = text.replace(",", "")
    if not re.fullmatch(r"[+-]?(\d+(\.\d*)?|\.\d+)", text):
        return None
    result = float(text)
    return -result if negative else result


def excel_date(value: Any) -> str | None:
    if isinstance(value, (int, float)) and 20000 < value < 80000:
        return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat()
    return str(value) if value else None


# --------------------------------------------------------------------------- writing spreadsheets

def _name(col: int) -> str:
    out = ""
    col += 1
    while col:
        col, rest = divmod(col - 1, 26)
        out = chr(65 + rest) + out
    return out


_CLEAN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _text(value: Any) -> str:
    return escape(_CLEAN.sub("", str(value)), quote=True)


class Formula:
    """A cell formula, written with the value it works out to so it shows without recalculating."""

    def __init__(self, formula: str, value: float | None = None, style: str = "money"):
        self.formula, self.value, self.style = formula, value, style


class Money(float):
    """A number to show with two decimals and thousands separators."""


class Bold(str):
    """A heading cell."""


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00"/><numFmt numFmtId="165" formatCode="0.0%"/></numFmts>'
    '<fonts count="2"><font><sz val="10"/><name val="Arial"/></font><font><b/><sz val="10"/><name val="Arial"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="5">'
    '<xf xfId="0"><alignment vertical="top" wrapText="1"/></xf>'
    '<xf xfId="0" fontId="1" applyFont="1"><alignment vertical="top" wrapText="1"/></xf>'
    '<xf xfId="0" numFmtId="164" applyNumberFormat="1"><alignment vertical="top"/></xf>'
    '<xf xfId="0" numFmtId="165" applyNumberFormat="1"><alignment vertical="top"/></xf>'
    '<xf xfId="0" numFmtId="164" fontId="1" applyNumberFormat="1" applyFont="1"><alignment vertical="top"/></xf>'
    '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)


def _cell(ref: str, value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, Formula):
        style = {"money": 2, "percent": 3, "total": 4}[value.style]
        cached = "" if value.value is None else f"<v>{value.value}</v>"
        return f'<c r="{ref}" s="{style}"><f>{_text(value.formula)}</f>{cached}</c>'
    if isinstance(value, Money):
        return f'<c r="{ref}" s="2"><v>{float(value)}</v></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}"><v>{value}</v></c>'
    style = 1 if isinstance(value, Bold) else 0
    # inline strings are never evaluated, so text from an untrusted file cannot become a formula
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_text(value)}</t></is></c>'


def write_xlsx(sheets: dict[str, list[list[Any]]], widths: dict[str, list[int]] | None = None) -> bytes:
    out = io.BytesIO()
    names = [re.sub(r"[\[\]:*?/\\]", " ", n)[:31] or "Sheet" for n in sheets]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(names) + 1)
        )
        z.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{overrides}</Types>"
        ))
        z.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ))
        z.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(f'<sheet name="{_text(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
            + "</sheets></workbook>"
        ))
        z.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(names) + 1)
            )
            + f'<Relationship Id="rId{len(names) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
        ))
        z.writestr("xl/styles.xml", _STYLES)
        for i, (name, rows) in enumerate(sheets.items(), 1):
            sizes = (widths or {}).get(name) or []
            cols = "".join(f'<col min="{n}" max="{n}" width="{w}" customWidth="1"/>' for n, w in enumerate(sizes, 1))
            body = "".join(
                f'<row r="{r}">' + "".join(_cell(f"{_name(c)}{r}", v) for c, v in enumerate(row)) + "</row>"
                for r, row in enumerate(rows, 1)
            )
            z.writestr(f"xl/worksheets/sheet{i}.xml", (
                '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                + (f"<cols>{cols}</cols>" if cols else "")
                + f'<sheetData>{body}</sheetData><pageSetup orientation="landscape"/></worksheet>'
            ))
    return out.getvalue()


# --------------------------------------------------------------------------- Word

def read_docx(data: bytes) -> str:
    archive = _zip(data, "Word (.docx)")
    try:
        root = _xml(archive, "word/document.xml")
    except (KeyError, ET.ParseError) as exc:
        raise ToolError(f"could not read the Word file: {exc}") from None
    lines = []
    for paragraph in root.iter(f"{W}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{W}t":
                parts.append(node.text or "")
            elif node.tag == f"{W}tab":
                parts.append("\t")
            elif node.tag == f"{W}br":
                parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def write_docx(blocks: list[tuple[str, Any]]) -> bytes:
    """``blocks``: ("title", text), ("heading", text), ("text", text), ("bullets", [text]) or ("table", rows)."""

    def para(text: str, size: int = 20, bold: bool = False, before: int = 0, indent: int = 0) -> str:
        props = f'<w:spacing w:before="{before}" w:after="80"/>' + (f'<w:ind w:left="{indent}" w:hanging="220"/>' if indent else "")
        run = f'<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/>{"<w:b/>" if bold else ""}<w:sz w:val="{size}"/></w:rPr>'
        pieces = "<w:br/>".join(f'<w:t xml:space="preserve">{_text(line)}</w:t>' for line in str(text).split("\n"))
        return f"<w:p><w:pPr>{props}</w:pPr><w:r>{run}{pieces}</w:r></w:p>"

    body = []
    for kind, value in blocks:
        if kind == "title":
            body.append(para(value, 32, True))
        elif kind == "heading":
            body.append(para(value, 24, True, before=200))
        elif kind == "text":
            body.append(para(value))
        elif kind == "bullets":
            body.extend(para(f"•  {item}", indent=360) for item in value)
        elif kind == "table" and value:
            edge = "".join(f'<w:{side} w:val="single" w:sz="4" w:color="999999"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
            rows = "".join(
                "<w:tr>" + "".join(f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/></w:tcPr>{para(c, 18, r == 0)}</w:tc>' for c in row) + "</w:tr>"
                for r, row in enumerate(value)
            )
            body.append(f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{edge}</w:tblBorders></w:tblPr>{rows}</w:tbl>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
        ))
        z.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
        ))
        z.writestr("word/document.xml", (
            '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(body)
            + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000"/></w:sectPr></w:body></w:document>'
        ))
    return out.getvalue()


# --------------------------------------------------------------------------- PDF (optional)

def pdf_reader(data: bytes) -> Any:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ToolError('reading PDFs needs the pypdf package: pip install "construction-mcp[pdf]". You can also attach the PDF to the chat instead') from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ToolError("the PDF is password-protected")
        len(reader.pages)
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"could not read the PDF: {exc}") from None
    return reader


def read_eml(data: bytes) -> list[str]:
    """The message first, then the text of each attached PDF, Word, Excel or text file."""
    from email import policy
    from email.parser import BytesParser

    message = BytesParser(policy=policy.default).parsebytes(data)
    head = "".join(f"{name}: {message.get(name)}\n" for name in ("From", "To", "Date", "Subject") if message.get(name))
    body = message.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        try:
            text = body.get_content()
        except (LookupError, ValueError):
            text = ""
        if body.get_content_subtype() == "html":
            text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
            text = re.sub(r"(?i)<(br|/p|/div|/tr|/li)[^>]*>", "\n", text)
            text = unescape(re.sub(r"<[^>]+>", " ", text))
    attachments = [((a.get_filename() or "attachment").replace("\n", " "), a.get_payload(decode=True) or b"") for a in list(message.iter_attachments())[:20]]
    return [f"{head}\n{text}"] + [_attachment(name, payload) for name, payload in attachments]


def read_msg(data: bytes) -> list[str]:
    """Like read_eml, for an Outlook .msg file."""
    message, attachments = outlook.read_msg(data)
    return [message] + [_attachment(name, payload) for name, payload in attachments[:20]]


def _attachment(name: str, payload: bytes | None) -> str:
    suffix = name.lower().rsplit(".", 1)[-1]
    try:
        if payload is None:
            found = "(a forwarded email: not read. Save it on its own to read it)"
        elif suffix == "pdf":
            found = "\n".join(p.extract_text() or "" for p in pdf_reader(payload).pages[:200])
        elif suffix == "docx":
            found = read_docx(payload)
        elif f".{suffix}" in SPREADSHEETS:
            found = "\n".join("\t".join("" if v is None else str(v) for v in row) for rows in read_workbook(payload, f".{suffix}").values() for row in rows)
        elif suffix in ("txt", "csv"):
            found = files.decode(payload)
        else:
            found = "(not read)"
    except Exception as exc:
        found = f"(could not read: {exc})"
    return f"[attachment: {name}]\n{found}"


def pages(path: str, first: int = 1, last: int | None = None) -> list[tuple[int, str]]:
    """(page number, text) for a PDF, Word, spreadsheet or text file in the project folder."""
    found = files.existing(path)
    suffix = found.suffix.lower()
    if suffix == ".pdf":
        reader = pdf_reader(found.read_bytes())
        end = min(last or len(reader.pages), len(reader.pages), max(first, 1) + MAX_PAGES - 1)
        out = []
        for n in range(max(first, 1), end + 1):
            try:
                out.append((n, reader.pages[n - 1].extract_text() or ""))
            except Exception:
                out.append((n, ""))
        return out
    if suffix == ".docx":
        return [(1, read_docx(found.read_bytes()))]
    if suffix in SPREADSHEETS:
        return [
            (n, f"[sheet {name}]\n" + "\n".join("\t".join("" if v is None else str(v) for v in row) for row in rows))
            for n, (name, rows) in enumerate(read_workbook(found.read_bytes(), suffix).items(), 1)
        ]
    if suffix in (".eml", ".msg"):
        return list(enumerate((read_eml if suffix == ".eml" else read_msg)(found.read_bytes()), 1))
    if suffix in (".txt", ".md", ".csv", ".tsv", ".xml", ".json", ".log"):
        text = files.decode(found.read_bytes())
        return [(n, chunk) for n, chunk in enumerate(text.split("\f"), 1)]
    raise ToolError(f"{found.name}: supported types are PDF, Word (.docx), Excel (.xlsx, .xls), CSV and text")
