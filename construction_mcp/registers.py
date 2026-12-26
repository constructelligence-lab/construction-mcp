"""Logs and registers: RFI and submittal aging, insurance expiry and lien waivers.

Works from a spreadsheet export, or from records the assistant fetched from Procore or Autodesk.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from . import office
from .common import iso_date, tool
from .protocol import ToolError

# ------------------------------------------------------------------ reading dates and tables

NUMERIC = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$")


def date_order(values: list[Any], given: str = "") -> tuple[str, bool]:
    """Is 03/04 March or April? Decided by any value that can only be one of them. Returns (order, guessed)."""
    if given in ("mdy", "dmy"):
        return given, False
    for value in values:
        m = NUMERIC.match(str(value or "").strip())
        if m and int(m.group(1)) > 12:
            return "dmy", False
        if m and int(m.group(2)) > 12:
            return "mdy", False
    if any(re.match(r"\d{1,2}\.\d{1,2}\.\d", str(v or "").strip()) for v in values):
        return "dmy", False  # dots are how day.month.year is written
    return "mdy", any(NUMERIC.match(str(v or "").strip()) for v in values)


def parse_date(value: Any, order: str = "mdy") -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        text = office.excel_date(value)
        return date.fromisoformat(text) if text and len(text) == 10 and "-" in text else None
    text = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*[ ,]+", "", str(value).strip(), flags=re.I)
    iso = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", text)
    try:
        if iso:
            return date(*map(int, iso.groups()))
        m = NUMERIC.match(text.split(" ")[0])
        if m:
            a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            month, day = (a, b) if order == "mdy" else (b, a)
            return date(year + 2000 if year < 100 else year, month, day)
        named = re.sub(r"[ ,]+", " ", re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", text, flags=re.I))
        named = re.sub(r"\bsept\b\.?", "Sep", named, flags=re.I)
        for fmt in ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %y"):
            try:
                return datetime.strptime(named, fmt).date()
            except ValueError:
                continue
    except ValueError:
        return None
    return None


def _clean(value: Any) -> str:
    return re.sub(r"[\s_]+", " ", str(value or "")).strip().lower()


def _flat(value: Any) -> Any:
    """API records nest names inside objects and lists; a register wants the text."""
    if isinstance(value, dict):
        return value.get("name") or value.get("title") or value.get("login") or ""
    if isinstance(value, list):
        return ", ".join(str(_flat(v)) for v in value if _flat(v))
    return value


def _choices(pattern: str) -> list[str]:
    """Split on the top-level bars only, so each alternative is tried in order of preference."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(pattern):
        depth += (ch == "(") - (ch == ")")
        if ch == "|" and depth == 0:
            out.append(pattern[start:i])
            start = i + 1
    return out + [pattern[start:]]


def records(args: dict[str, Any], patterns: dict[str, str], needed: tuple[str, ...]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Rows keyed by role, from a sheet ('path') or from objects ('items'). Returns the rows and which heading played each role."""

    def match(headings: list[str]) -> dict[str, int]:
        found: dict[str, int] = {}
        for role, pattern in patterns.items():
            for choice in _choices(pattern):
                hit = next((i for i, h in enumerate(headings) if i not in found.values() and re.search(choice, h)), None)
                if hit is not None:
                    found[role] = hit
                    break
        return found

    items = args.get("items")
    if items:
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ToolError("'items' must be a list of objects")
        keys = list(dict.fromkeys(k for i in items[:50] for k in i))
        columns = match([_clean(k) for k in keys])
        names = {role: keys[i] for role, i in columns.items()}
        rows = [{role: _flat(item.get(key)) for role, key in names.items()} for item in items[:5000]]
    elif args.get("path"):
        best: tuple[int, dict[str, int], list[list[Any]]] = (0, {}, [])
        for sheet in office.read_table(args["path"], args.get("sheet")).values():
            for i, row in enumerate(sheet[:20]):
                columns = match([_clean(v) for v in row])
                if len(columns) > len(best[1]):
                    best = (i, columns, sheet)
        start, columns, sheet = best
        names = {role: str(sheet[start][i]) for role, i in columns.items()} if columns else {}
        rows = [{role: row[i] if i < len(row) else None for role, i in columns.items()}
                for row in sheet[start + 1:] if any(v not in (None, "") for v in row)]
    else:
        raise ToolError("give 'path' (a spreadsheet export) or 'items' (records)")
    missing = [role for role in needed if role not in names]
    if missing:
        raise ToolError(f"could not find a column for: {', '.join(missing)}. Rename the heading, or pass 'items' with those keys")
    if not rows:
        raise ToolError("no rows found")
    return rows, names


def as_of(args: dict[str, Any]) -> date:
    return iso_date(args, "as_of", required=False) or date.today()


# ------------------------------------------------------------------ RFI and submittal aging

LOG = {
    "number": r"^(rfi|submittal)? ?(no\.?|number|#)$|number|^no\.?$|^#$|^id$",
    "title": r"subject|title|description|question",
    "status": r"^status|status$",
    "who": r"ball.?in.?court|responsible|assignee|assigned to|reviewer|with whom|^to$|received from",
    "opened": r"date initiated|initiated|date sent|date submitted|submitted|created|date opened|issue date|^date$",
    "due": r"due|required by|date required|response (required|needed)|need(ed)? by",
    "closed": r"date closed|closed (at|on|date)|returned|time resolved|response date|date answered|distributed",
}
# whole words, so "Incomplete" and "Unanswered" stay open
CLOSED = re.compile(r"\b(closed|answered|responded|approved|completed?|void(ed)?|cancell?(ed)?|distributed)\b", re.I)
NOT_YET = re.compile(r"\b(not|pending|awaiting|to be|partially)\b[\W_]*(\w+[\W_]+)?(closed|answered|responded|approved|completed?|distributed)\b", re.I)


def log_aging(args: dict[str, Any]) -> dict[str, Any]:
    rows, names = records(args, LOG, ())
    if "opened" not in names and "due" not in names:
        raise ToolError("could not find a column for the date opened or the date due. Rename a heading, or pass 'items' with 'opened' or 'due'")
    order, guessed = date_order([r.get(k) for r in rows for k in ("opened", "due", "closed")], str(args.get("date_order") or ""))
    today = as_of(args)
    allow = args.get("response_days")
    if allow is not None and (not isinstance(allow, int) or not 0 <= allow <= 365):
        raise ToolError("'response_days' must be a whole number of days")
    open_items, turnarounds, unread, late_closed = [], [], 0, 0
    people: dict[str, dict[str, Any]] = {}
    for r in rows:
        opened, due, closed = (parse_date(r.get(k), order) for k in ("opened", "due", "closed"))
        status = str(r.get("status") or "")
        if not opened and not due:
            unread += 1
            continue
        if due is None and allow is not None and opened:
            due = date.fromordinal(opened.toordinal() + allow)
        is_closed = bool(closed) or bool(CLOSED.search(status) and not NOT_YET.search(status))
        if is_closed:
            if closed and opened:
                turnarounds.append((closed - opened).days)
                late_closed += bool(due and closed > due)
            continue
        if re.search(r"draft", status, re.I):
            continue
        who = str(r.get("who") or "").strip() or "(nobody named)"
        late = (today - due).days if due else None
        item = {"number": str(r.get("number") or ""), "title": str(r.get("title") or "")[:120], "with": who, "status": status,
                "opened": opened.isoformat() if opened else None, "due": due.isoformat() if due else None, "age_days": (today - opened).days if opened else None,
                "days_late": late if late and late > 0 else 0}
        open_items.append(item)
        person = people.setdefault(who, {"with": who, "open": 0, "overdue": 0, "days_late_total": 0, "oldest_days": 0})
        person["open"] += 1
        person["overdue"] += item["days_late"] > 0
        person["days_late_total"] += item["days_late"]
        person["oldest_days"] = max(person["oldest_days"], item["age_days"] or 0)
    open_items.sort(key=lambda i: (-i["days_late"], -(i["age_days"] or 0)))
    ages = {"0-7": 0, "8-14": 0, "15-30": 0, "31+": 0}
    for i in open_items:
        if i["age_days"] is None:
            continue
        ages["0-7" if i["age_days"] <= 7 else "8-14" if i["age_days"] <= 14 else "15-30" if i["age_days"] <= 30 else "31+"] += 1
    return {
        "as_of": today.isoformat(),
        "open": len(open_items),
        "overdue": sum(1 for i in open_items if i["days_late"]),
        "no_due_date": sum(1 for i in open_items if i["due"] is None),
        "people": len(people),
        "by_person": sorted(people.values(), key=lambda p: (-p["days_late_total"], -p["open"]))[:25],
        "open_by_age_days": ages,
        "items": open_items[:100],
        "closed_average_days": round(sum(turnarounds) / len(turnarounds), 1) if turnarounds else None,
        "closed_late": late_closed,
        "rows_without_a_readable_date": unread,
        "columns_used": names,
        "date_note": "Dates like 03/04 were read as month/day: pass date_order='dmy' if that is wrong." if guessed else None,
    }


# ------------------------------------------------------------------ insurance expiry

INSURED = {"vendor": r"vendor|subcontractor|company|insured|contractor|supplier|^name$"}
TYPE_COLUMN = r"^(document|doc|policy|coverage|cert\w*|insurance)?[ ]?type$|^coverage$|^document$|^policy$"
EXPIRY = r"expir|exp\.? ?date|\bexp\b|valid (to|until)|renewal"


LAPSED = re.compile(r"(expired|lapsed|cancell?ed)\b", re.I)


def compliance_expiry(args: dict[str, Any]) -> dict[str, Any]:
    today = as_of(args)
    warn = args.get("warn_days", 30)
    if not isinstance(warn, int) or not 0 <= warn <= 365:
        raise ToolError("'warn_days' must be a whole number of days")
    entries: list[dict[str, Any]] = []
    notes: list[str] = []
    if args.get("certificates"):
        entries, notes = _certificates(args["certificates"], str(args.get("date_order") or ""))
    else:
        # either one row per policy with an expiry column, or one row per vendor with a column per policy
        found = None
        for sheet in office.read_table(args.get("path"), args.get("sheet")).values():
            for i, row in enumerate(sheet[:20]):
                headings = [_clean(v) for v in row]
                vendor = next((n for n, h in enumerate(headings) if re.search(INSURED["vendor"], h)), None)
                expiries = [n for n, h in enumerate(headings) if re.search(EXPIRY, h)]
                if vendor is not None and expiries:
                    found = (sheet, i, headings, vendor, expiries)
                    break
            if found:
                break
        if not found:
            raise ToolError("the sheet needs a vendor column and at least one column headed with 'expiry' or 'expires'")
        sheet, start, headings, vendor, expiries = found
        kind = next((n for n, h in enumerate(headings) if re.search(TYPE_COLUMN, h) and n not in expiries), None)
        body = [r for r in sheet[start + 1:] if vendor < len(r) and str(r[vendor] or "").strip()]
        order, guessed = date_order([r[n] for r in body for n in expiries if n < len(r)], str(args.get("date_order") or ""))
        if guessed:
            notes.append("Dates like 03/04 were read as month/day: pass date_order='dmy' if that is wrong.")
        for r in body:
            for n in expiries:
                value = r[n] if n < len(r) else None
                label = str(r[kind]) if kind is not None and kind < len(r) and r[kind] else re.sub(r"expir\w*|exp\.? ?date|\bexp\b|valid (to|until)|renewal|date|[:\-()]", "", str(sheet[start][n]), flags=re.I).strip()
                entries.append({"vendor": str(r[vendor]).strip(), "document": label or "insurance", "expires": parse_date(value, order), "as_written": value})
    expired, soon, current, missing = [], [], 0, []
    for e in entries:
        if e["expires"] is None and LAPSED.match(str(e["as_written"] or "").strip()):
            expired.append({"vendor": e["vendor"], "document": e["document"], "expires": None, "days": None, "as_written": str(e["as_written"]).strip()})
            continue
        if e["expires"] is None:
            missing.append({"vendor": e["vendor"], "document": e["document"], "as_written": str(e["as_written"] or "")})
            continue
        days = (e["expires"] - today).days
        row = {"vendor": e["vendor"], "document": e["document"], "expires": e["expires"].isoformat(), "days": days}
        if days < 0:
            expired.append(row)
        elif days <= warn:
            soon.append(row)
        else:
            current += 1
    return {
        "as_of": today.isoformat(), "warn_days": warn,
        "expired_count": len(expired), "expiring_soon_count": len(soon), "no_date_count": len(missing),
        # most recently lapsed first: those are the ones still likely to be on site
        "expired": sorted(expired, key=lambda r: (r["days"] is not None, -(r["days"] or 0)))[:60], "expiring_soon": sorted(soon, key=lambda r: r["days"])[:60],
        "current": current, "no_date": missing[:60],
        "notes": notes + ["A date is not proof of cover: check limits, endorsements and additional insured wording with your broker."],
    }


def _certificates(paths: Any, given: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Pull policy dates out of certificate PDFs. The earliest of the latest policy dates is the one to chase."""
    if not isinstance(paths, list) or not paths:
        raise ToolError("'certificates' must be a list of certificate files")
    entries, notes = [], ["Dates were read from the certificate text; open any certificate that matters and confirm them."]
    token = re.compile(r"\b(\d{1,2}[/\-]\d{1,2}[/\-](?:\d{4}|\d{2}))\b")
    for path in paths[:100]:
        text = "\n".join(t for _, t in office.pages(path))
        order, guessed = date_order(token.findall(text), given)
        pairs = []
        for line in text.splitlines():
            dates = [d for d in (parse_date(v, order) for v in token.findall(line)) if d]
            if len(dates) >= 2 and 150 <= (max(dates) - min(dates)).days <= 800:  # effective and expiry of a policy
                pairs.append((max(dates), re.sub(token, "", line).strip()[:60]))
        name = re.sub(r"\.[a-z]+$", "", str(path).split("/")[-1], flags=re.I)
        if not pairs:
            entries.append({"vendor": name, "document": "certificate", "expires": None, "as_written": "no effective/expiry pair found (a scan?)"})
        for expires, label in sorted(set(pairs)):
            entries.append({"vendor": name, "document": label or "policy", "expires": expires, "as_written": ""})
        if guessed:
            notes.append(f"{name}: dates read as month/day.")
    return entries, notes


# ------------------------------------------------------------------ lien waivers

WAIVER = {
    "vendor": r"vendor|subcontractor|company|supplier|claimant|contractor|^name$",
    "period": r"pay app|application|period|month|invoice|draw",
    "paid": r"amount paid|paid amount|^paid|payment amount|amount",
    "paid_date": r"date paid|paid date|payment date|check date",
    # one column for each form of waiver, a common register layout
    "unconditional": r"^(?!.*(?<!un)conditional).*unconditional",
    "conditional": r"^(?!.*unconditional).*(?<!un)conditional",
    "kind": r"waiver type|type of waiver|^type$|waiver$",
    "received": r"waiver (received|date)|received|date of waiver",
    "covers": r"waiver amount|amount waived|through amount",
    "amount": r"amount|value",  # beside a paid column that only says yes or no
}
PAID_YES = re.compile(r"(yes|y|true|x|paid( in full)?)")
PAID_NO = re.compile(r"(no|n|false|unpaid|not paid|pending|-+)?")


# what people type in a waiver column when there is no waiver
NO_WAIVER = re.compile(r"(no|n|false|none|✗|✘|☐|n/?a|nil|missing|outstanding|pending|tbd|-+|(not|awaiting|requested|waiting)\b.*)")


def lien_waiver_check(args: dict[str, Any]) -> dict[str, Any]:
    rows, names = records(args, WAIVER, ("vendor", "paid"))
    problems, by_vendor, unwaived = [], {}, 0.0
    for r in rows:
        vendor = str(r.get("vendor") or "").strip()
        paid = office.number(r.get("paid"))
        flag = str(r.get("paid") if r.get("paid") is not None else "").strip().lower()
        said = True if PAID_YES.fullmatch(flag) else False if PAID_NO.fullmatch(flag) and "amount" in names else None
        if said is not None:
            paid = office.number(r.get("amount"))
        if not vendor or re.fullmatch(r"(grand )?total", vendor, re.I):
            continue
        kind = str(r.get("kind") or "").strip().lower()
        received = str(r.get("received") or "").strip().lower()
        split = {form: str(r.get(form) or "").strip().lower() for form in ("unconditional", "conditional") if form in names}
        if split:
            on_file = [form for form, value in split.items() if value and not NO_WAIVER.fullmatch(value)]
            has_waiver, kind = bool(on_file), on_file[0] if on_file else ""
        elif NO_WAIVER.fullmatch(received):
            has_waiver = False
        elif NO_WAIVER.fullmatch(kind):
            has_waiver, kind = bool(received), ""
        else:
            has_waiver = bool(kind or received)
        was_paid = said if said is not None else bool(paid) and (r.get("paid_date") not in (None, "") if "paid_date" in names else True)
        covers = office.number(r.get("covers"))
        label = {"vendor": vendor, "period": str(r.get("period") or ""), "amount": paid}
        issue = None
        if not has_waiver:
            issue = "paid with no waiver" if was_paid else "no waiver yet: collect a conditional one before paying"
        elif was_paid and "unconditional" not in kind:
            issue = "paid, but only a conditional waiver on file" if "conditional" in kind else "paid; the waiver type is not recorded"
        elif not was_paid and "unconditional" in kind:
            issue = "unconditional waiver recorded before payment: confirm the money has gone"
        elif was_paid and covers is not None and paid is not None and covers + 0.5 < paid:
            issue = f"waiver covers {covers:,.2f}, less than the {paid:,.2f} paid"
        if was_paid and (not has_waiver or "unconditional" not in kind):
            unwaived += paid or 0
        if issue:
            problems.append({**label, "issue": issue})
            total = by_vendor.setdefault(vendor, {"vendor": vendor, "problems": 0, "amount_at_risk": 0.0})
            total["problems"] += 1
            total["amount_at_risk"] = round(total["amount_at_risk"] + ((paid or 0) if was_paid else 0), 2)
    return {
        "rows": len(rows), "problems": problems[:200],
        "by_vendor": sorted(by_vendor.values(), key=lambda v: -v["amount_at_risk"]),
        "paid_without_unconditional_waiver": round(unwaived, 2),
        "columns_used": names,
        "note": "Waiver forms and their effect differ by state and country, and some states require set wording. This checks the register, not the documents; not legal advice.",
    }


_PATH = {"type": "string", "description": "A .xlsx, .xls or .csv export in the project folder"}
_ITEMS = {"type": "array", "items": {"type": "object"}, "description": "Or records you already have, e.g. from procore_list"}
_DATE = {"type": "string", "format": "date", "description": "Defaults to today"}
_ORDER = {"type": "string", "enum": ["mdy", "dmy"]}

TOOLS = [
    tool("log_aging", "RFI and submittal aging", "Who is late and by how long, from an RFI or submittal log export or from Procore or Autodesk records: overdue items, totals per responsible person, age bands and average turnaround.",
         {"path": _PATH, "sheet": {"type": "string"}, "items": _ITEMS, "as_of": _DATE, "response_days": {"type": "integer", "minimum": 0, "description": "Due this many days after opening, where no due date is given"}, "date_order": _ORDER}, []),
    tool("compliance_expiry", "Insurance certificate expiry", "Expired and soon-to-expire insurance, from a vendor register (an 'expiry' column, or one per policy) or from certificate PDFs.",
         {"path": _PATH, "sheet": {"type": "string"}, "certificates": {"type": "array", "items": {"type": "string"}}, "as_of": _DATE, "warn_days": {"type": "integer", "minimum": 0, "default": 30}, "date_order": _ORDER}, []),
    tool("lien_waiver_check", "Lien waiver gaps", "From a payment and waiver register: payments made without a waiver or with only a conditional one, and amounts at risk by vendor.",
         {"path": _PATH, "sheet": {"type": "string"}, "items": _ITEMS}, []),
]

HANDLERS = {"log_aging": log_aging, "compliance_expiry": compliance_expiry, "lien_waiver_check": lien_waiver_check}
