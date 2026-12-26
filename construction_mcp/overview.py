"""One question across the whole folder: what needs attention?

Runs the other read-only checks over whatever it recognises and returns the findings worst first. It says what it
looked at and what it did not, so silence about a file is never read as a clean bill of health.
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

from . import costs, dashboard, documents, files, money, office, registers, schedule_tools
from .common import tool
from .protocol import ToolError

MAX_FILES = 400
URGENCY = {"now": 0, "soon": 1, "check": 2}
UNREADABLE = (ToolError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, OSError)
TABLES = (".xlsx", ".xlsm", ".xls", ".csv")
PAPERS = TABLES + (".xer", ".xml", ".pdf", ".docx", ".doc", ".txt", ".msg", ".eml", ".mpp")
LOG_NAME = r"rfi|submittal|request.?for.?information"
INSURANCE_NAME = r"insur|(?<![a-z])cois?(?![a-z])|certificate"
CERTIFICATE_NAME = r"insur|(?<![a-z])cois?(?![a-z])|acord|certificate of liability"  # a PDF "certificate" may be anything
CHANGE_NAME = r"change.?order|(?<![a-z])p?co.?log"
COST_NAME = r"job.?cost|cost.?report|budget"
WAIVER_NAME = r"(?<![a-z])liens?(?![a-z])|waiver"  # not the lien in "client"
INSURANCE_WORDS = r"insur|liabilit|workers.? ?comp|umbrella|\bpolicy|coverage"
MONTHS = ("jan(uary)?", "feb(ruary)?", "mar(ch)?", "apr(il)?", "may", "june?", "july?", "aug(ust)?", "sep(t(ember)?)?", "oct(ober)?", "nov(ember)?", "dec(ember)?")
MONTH = re.compile(r"(?<![a-z])(?:" + "|".join(f"(?P<m{n}>{word})" for n, word in enumerate(MONTHS, 1)) + r")(?![a-z])")
BILLING_WORDS = {"pay", "app", "apps", "application", "applications", "draw", "billing", "period", "month", "no"}


def _walk(folder: str) -> list[Path]:
    if not files.roots():
        raise ToolError(files.HOW_TO_ENABLE)
    starts = [files.resolve(folder)] if folder else files.roots()
    found: list[Path] = []
    for start in starts:
        for base, dirs, names in os.walk(start):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() != "company-data")
            found += [Path(base) / n for n in sorted(names) if not n.startswith((".", "~$")) and files._inside((Path(base) / n).resolve())]
    return found


def _natural(text: str) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


def _kind(path: Path, short: str) -> str | None:
    """What a spreadsheet is, from its name, and failing that from its column headings."""
    name, folders = path.name.lower(), short.lower().rsplit("/", 1)[0] if "/" in short else ""
    for kind, pattern in (("log", LOG_NAME), ("insurance", INSURANCE_NAME), ("waivers", WAIVER_NAME)):
        if re.search(pattern, name):
            return kind
    try:
        columns = money.read_pay_app(str(path))["columns_found"]
        if "previous" in columns and "this" in columns:
            return "pay"
    except UNREADABLE:
        pass
    for kind, pattern in (("changes", CHANGE_NAME), ("cost", COST_NAME)):
        if re.search(pattern, name):
            return kind
    try:
        rows = [[registers._clean(v) for v in row] for sheet in office.read_table(str(path)).values() for row in sheet[:20]]
    except UNREADABLE:
        return None

    def has(row: list[str], pattern: str) -> bool:
        return any(re.search(pattern, cell) for cell in row)

    insurance = bool(re.search(INSURANCE_WORDS, " ".join([folders, name, *(c for row in rows for c in row)])))
    for row in rows:
        if has(row, registers.INSURED["vendor"]):
            if has(row, registers.EXPIRY) and insurance:
                return "insurance"
            if any("waiver" in c and "subrogation" not in c for c in row) and has(row, registers.WAIVER["paid"]):
                return "waivers"
        # a status and a due date alone could be a punch list or a change order log: it has to say what it is
        dated = has(row, registers.LOG["due"]) or has(row, registers.LOG["opened"])
        if dated and (has(row, r"ball.?in.?court") or ((re.search(LOG_NAME, folders) or has(row, r"\brfi\b|submittal")) and has(row, r"status"))):
            return "log"
    return None


def _month(name: str) -> int:
    hit = MONTH.search(name)
    return int(hit.lastgroup[1:]) if hit and hit.lastgroup else 0


def _series(short: str) -> str:
    """Applications that follow one another share this: the path without its dates and numbers."""
    *folders, name = short.lower().split("/")
    while folders and set(re.findall(r"[a-z]+", MONTH.sub(" ", folders[-1]))) <= BILLING_WORDS:
        folders.pop()  # a folder per month or per draw, not a different job
    stem = MONTH.sub(" ", name.rsplit(".", 1)[0])
    return "/".join(folders + [" ".join(re.findall(r"[a-z]+", stem))])


def _oldest_first(group: list[tuple[str, Path]]) -> list[Path]:
    dated = []
    for short, path in group:
        text = short.lower().rsplit(".", 1)[0]
        year = re.search(r"(?<!\d)20\d\d(?!\d)", text)
        month = _month(text)
        if not month:
            numeric = re.search(r"(?<!\d)20\d\d[-_ .](0?[1-9]|1[0-2])(?!\d)", text)
            month = int(numeric.group(1)) if numeric else 0
        dated.append((int(year.group()) if year else 0, month, _natural(text), path))
    months = [m for y, m, _, _ in dated if m and not y]
    if any(m >= 10 for m in months) and any(m <= 3 for m in months):  # Nov, Dec, Jan with no year written
        dated = [(-1 if not y and m >= 7 else y, m, n, p) for y, m, n, p in dated]
    return [path for *_, path in sorted(dated, key=lambda d: d[:3])]


def project_overview(args: dict[str, Any]) -> dict[str, Any]:
    today = registers.as_of(args).isoformat()
    found = _walk(str(args.get("folder") or ""))
    findings: list[dict[str, str]] = []
    looked: list[str] = []
    failed: list[dict[str, str]] = []
    skipped: list[str] = []
    totals: dict[str, float] = {}  # each is a plain sum of what the checks found, never an estimate

    def count(key: str, amount: float) -> None:
        if amount and amount > 0:
            totals[key] = round(totals.get(key, 0) + amount, 2)

    short: dict[Path, str] = {}
    for path in found:
        root = next((r for r in files.roots() if r in path.parents), path.parent)
        short[path] = path.relative_to(root).as_posix()

    def add(urgency: str, area: str, finding: str, path: Path, tool_name: str) -> None:
        findings.append({"urgency": urgency, "area": area, "finding": finding, "file": short[path], "for_detail": tool_name})

    def rest(urgency: str, area: str, total: int, what: str, path: Path, tool_name: str) -> None:
        if total > 10:
            add(urgency, area, f"and {total - 10} more {what}", path, tool_name)

    def attempt(path: Path, work: Callable[[], None]) -> None:
        try:
            work()
            looked.append(short[path])
        except UNREADABLE as exc:
            failed.append({"file": short[path], "why": str(exc)[:200]})

    schedules: dict[str, list[tuple[date, Path]]] = {}
    pay_apps: dict[str, list[tuple[str, Path]]] = {}
    certificates: list[Path] = []
    opened = over_limit = 0

    def log(path: Path) -> None:
        out = registers.log_aging({"path": str(path), "as_of": today})
        count("overdue_items", out["overdue"])
        if out["overdue"]:
            worst = out["by_person"][0]
            add("now", "logs", f"{out['overdue']} of {out['open']} open items overdue; most with {worst['with']} ({worst['days_late_total']} days late in total)", path, "log_aging")
        unread = out["rows_without_a_readable_date"]
        if unread:
            add("check", "logs", f"{unread} rows have no date that can be read, so they were not aged", path, "log_aging")

    def cover(path: Path, out: "dict[str, Any] | None" = None) -> None:
        out = out or registers.compliance_expiry({"path": str(path), "as_of": today})
        count("expired_policies", out["expired_count"])
        for key, urgency, verb in (("expired", "now", "expired"), ("expiring_soon", "soon", "expires")):
            for r in out[key][:10]:
                when = f"{verb} {r['expires']}" if r["expires"] else f"is marked {r['as_written']!r}"
                add(urgency, "insurance", f"{r['vendor']}: {r['document']} {when}", path, "compliance_expiry")
            rest(urgency, "insurance", out[key + "_count"], "policies " + ("expired" if key == "expired" else "expiring"), path, "compliance_expiry")
        for r in out["no_date"][:5]:
            add("check", "insurance", f"{r['vendor']}: no readable {r['document']} expiry date", path, "compliance_expiry")
        if out["no_date_count"] > 5:
            add("check", "insurance", f"and {out['no_date_count'] - 5} more without a readable date", path, "compliance_expiry")

    def waivers(path: Path) -> None:
        out = registers.lien_waiver_check({"path": str(path)})
        problems = out["problems"]
        count("paid_without_waiver", out["paid_without_unconditional_waiver"])
        for r in problems[:10]:
            amount = f" ({r['amount']:,.0f})" if r["amount"] else ""
            add("now", "lien waivers", f"{r['vendor']}{amount}: {r['issue']}", path, "lien_waiver_check")
        rest("now", "lien waivers", len(problems), "waiver problems", path, "lien_waiver_check")

    def changes(path: Path) -> None:
        out = costs.change_order_log_check({"path": str(path), "as_of": today})
        pending = out["pending"]
        count("pending_change_orders", pending["amount"])
        if pending["count"]:
            oldest = out["oldest_pending"][0]["age_days"]
            age = f", the oldest {oldest} days old" if oldest is not None else ""
            add("soon", "change orders", f"{pending['count']} pending, {pending['amount']:,.0f} not yet approved{age}", path, "change_order_log_check")
        for text in out["unread_amounts"][:5]:
            add("check", "change orders", text, path, "change_order_log_check")

    def cost(path: Path) -> None:
        out = costs.job_cost_check({"path": str(path)})
        count("over_budget", out["over_budget_amount"] + out["cost_with_no_budget_amount"])
        for r in (out["over_budget"] + out["cost_with_no_budget"])[:10]:
            add("now", "job cost", f"{r['line']}: {r['cost_is']} {r['cost']:,.0f} against a budget of {r['budget']:,.0f}", path, "job_cost_check")
        rest("now", "job cost", out["over_budget_count"] + len(out["cost_with_no_budget"]), "lines over budget", path, "job_cost_check")
        for text in out["unread_amounts"][:5]:
            add("check", "job cost", text, path, "job_cost_check")

    def notices(path: Path) -> None:
        clauses = documents.contract_notices({"path": str(path)})["clauses"]
        for c in [c for c in clauses if c["may_lose_rights"]][:5]:
            p = c["periods"][0]
            add("check", "contract", f"clause {c['clause'] or '?'}: {p['number']} {p['unit']} or rights may be lost", path, "contract_notices")

    for path in found:
        name, ext, full = path.name.lower(), path.suffix.lower(), str(path)
        contract = ext in (".pdf", ".docx", ".txt") and re.search(r"contract|agreement|conditions", name)
        certificate = ext == ".pdf" and not contract and re.search(CERTIFICATE_NAME, name)
        if not (ext in TABLES or ext in (".xer", ".xml") or contract or certificate):
            skipped.append(short[path])  # photos and drawings are not opened, so they do not use up the limit
            continue
        if opened >= MAX_FILES:
            over_limit += 1
            continue
        opened += 1
        if ext in (".xer", ".xml"):
            try:
                project = schedule_tools.load(full)
                schedules.setdefault(project["name"], []).append((project["data_date"] or date.min, path))
            except UNREADABLE as exc:
                (failed.append({"file": short[path], "why": str(exc)[:200]}) if ext == ".xer" else skipped.append(short[path]))
        elif contract:
            attempt(path, lambda path=path: notices(path))
        elif certificate:
            certificates.append(path)
        else:
            kind = _kind(path, short[path])
            if kind == "pay":
                pay_apps.setdefault(_series(short[path]), []).append((short[path], path))
            elif kind:
                work = {"log": log, "insurance": cover, "waivers": waivers, "changes": changes, "cost": cost}[kind]
                attempt(path, lambda path=path, work=work: work(path))
            else:
                skipped.append(short[path])

    for path in certificates:
        attempt(path, lambda path=path: cover(path, registers.compliance_expiry({"certificates": [str(path)], "as_of": today})))

    for versions in schedules.values():
        versions.sort(key=lambda item: (item[0], _natural(item[1].name)))
        latest = versions[-1][1]

        def schedule(latest: Path = latest, versions: list = versions) -> None:
            if len(versions) > 1:
                diff = schedule_tools.schedule_compare({"old_path": str(versions[-2][1]), "new_path": str(latest)})
                moved = diff["finish_moved_working_days"]
                if moved and moved > 0:
                    count("finish_slip_working_days", moved)
                    add("now", "schedule", f"finish slipped {moved} working days, {diff['old']['finish']} to {diff['new']['finish']}", latest, "schedule_compare")
            report = schedule_tools.schedule_check({"path": str(latest)})
            worst = min((a["total_float_days"] for a in report["lowest_float"] if a["total_float_days"] is not None), default=0)
            if worst < 0:
                add("soon", "schedule", f"{-worst:g} days of negative float on the driving work", latest, "schedule_check")
            if report["dcma_14_point"]["failed"]:
                add("check", "schedule", f"fails {report['dcma_14_point']['failed']} of the DCMA 14-point checks", latest, "schedule_check")

        attempt(latest, schedule)

    for series in pay_apps.values():
        group = _oldest_first(series)
        latest = group[-1]

        def application(latest: Path = latest, group: list = group) -> None:
            if len(group) > 1:
                diff = money.pay_app_compare({"previous_path": str(group[-2]), "current_path": str(latest)})
                count("previous_not_supported", diff["previous_not_supported"])
                for p in diff["problems"][:10]:
                    add("now", "pay application", f"{p['line']}: {p['issue']} ({p['detail']})", latest, "pay_app_compare")
                rest("now", "pay application", diff["problem_count"], "problems against last month", latest, "pay_app_compare")
            try:
                sums = money.pay_app_check_file({"path": str(latest)})
            except ToolError as exc:
                if "retainage_percent" not in str(exc):
                    raise
                add("check", "pay application", "arithmetic not checked: the sheet has no retainage column, so a rate is needed", latest, "pay_app_check_file")
                return
            count("billed_over_value", -sum(min(0, line["balance_to_finish"]) for line in sums["lines"]))
            for error in sums["arithmetic_errors"][:10]:
                add("now", "pay application", error, latest, "pay_app_check_file")
            rest("now", "pay application", sums["arithmetic_error_count"], "arithmetic errors", latest, "pay_app_check_file")

        attempt(latest, application)

    findings.sort(key=lambda f: URGENCY[f["urgency"]])
    skipped.sort(key=lambda name: not name.lower().endswith(PAPERS))  # name the documents before the photos
    return {
        "as_of": today,
        "headline": totals,
        "findings": findings[:60],
        "more_findings": max(len(findings) - 60, 0),
        "checked": looked,
        "could_not_read": failed[:30],
        "not_checked": skipped[:30],
        "not_checked_count": len(skipped) + over_limit,
        "note": ("" if looked else "NOTHING WAS CHECKED, so this says nothing about the job. ")
                + (f"{over_limit} files were past the limit of {MAX_FILES}: run it on a subfolder. " if over_limit else "")
                + "Schedules are recognised by type, contracts and certificates by name, and spreadsheets by name or column headings. "
                "Tell the user what was not checked. Nothing listed does not mean nothing is wrong. headline figures are sums of what was found, not savings or losses.",
    }


TOOLS = [
    tool("project_overview", "What needs attention", "Start here when the user asks what is wrong, what is due or how the job is doing: checks every schedule, pay application, RFI or submittal log, insurance and lien waiver register, change order log, job cost report and contract it recognises in the project folder, worst findings first.",
         {"folder": {"type": "string", "description": "A subfolder to limit it to, such as one job"}, "as_of": {"type": "string", "description": "YYYY-MM-DD; today if omitted"}}, []),
]
# apps that support MCP Apps draw the result; the others ignore this and get the text
TOOLS[0]["_meta"] = {"ui": {"resourceUri": dashboard.URI}}
HANDLERS = {"project_overview": project_overview}
