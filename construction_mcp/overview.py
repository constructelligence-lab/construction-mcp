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

from . import dashboard, documents, files, money, registers, schedule_tools
from .common import tool
from .protocol import ToolError

MAX_FILES = 400
URGENCY = {"now": 0, "soon": 1, "check": 2}
UNREADABLE = (ToolError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, OSError)
TABLES = (".xlsx", ".xlsm", ".xls", ".csv")


def _walk(folder: str) -> list[Path]:
    if not files.roots():
        raise ToolError(files.HOW_TO_ENABLE)
    starts = [files.resolve(folder)] if folder else files.roots()
    found: list[Path] = []
    for start in starts:
        for base, dirs, names in os.walk(start):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() != "company-data")
            found += [Path(base) / n for n in sorted(names) if not n.startswith(".") and files._inside((Path(base) / n).resolve())]
    return found


def _natural(path: Path) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.name.lower())]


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
    pay_apps: dict[tuple[Path, str], list[Path]] = {}
    for path in found[:MAX_FILES]:
        name, ext, full = path.name.lower(), path.suffix.lower(), str(path)
        if ext in (".xer", ".xml"):
            try:
                project = schedule_tools.load(full)
                schedules.setdefault(project["name"], []).append((project["data_date"] or date.min, path))
            except UNREADABLE as exc:
                (failed.append({"file": short[path], "why": str(exc)[:200]}) if ext == ".xer" else skipped.append(short[path]))
        elif ext in TABLES and re.search(r"rfi|submittal", name):
            def log(path: Path = path) -> None:
                out = registers.log_aging({"path": str(path), "as_of": today})
                count("overdue_items", out["overdue"])
                if out["overdue"]:
                    worst = out["by_person"][0]
                    add("now", "logs", f"{out['overdue']} of {out['open']} open items overdue; most with {worst['with']} ({worst['days_late_total']} days late in total)", path, "log_aging")

            attempt(path, log)
        elif ext in TABLES and re.search(r"insur|\bcoi\b|coi[-_ ]|certificate", name):
            def cover(path: Path = path) -> None:
                out = registers.compliance_expiry({"path": str(path), "as_of": today})
                count("expired_policies", out["expired_count"])
                for key, urgency, verb in (("expired", "now", "expired"), ("expiring_soon", "soon", "expires")):
                    for r in out[key][:10]:
                        add(urgency, "insurance", f"{r['vendor']}: {r['document']} {verb} {r['expires']}", path, "compliance_expiry")
                    rest(urgency, "insurance", out[key + "_count"], "policies " + ("expired" if key == "expired" else "expiring"), path, "compliance_expiry")

            attempt(path, cover)
        elif ext in TABLES and re.search(r"lien|waiver", name):
            def waivers(path: Path = path) -> None:
                out = registers.lien_waiver_check({"path": str(path)})
                problems = out["problems"]
                count("paid_without_waiver", out["paid_without_unconditional_waiver"])
                for r in problems[:10]:
                    amount = f" ({r['amount']:,.0f})" if r["amount"] else ""
                    add("now", "lien waivers", f"{r['vendor']}{amount}: {r['issue']}", path, "lien_waiver_check")
                rest("now", "lien waivers", len(problems), "waiver problems", path, "lien_waiver_check")

            attempt(path, waivers)
        elif ext in TABLES:
            try:
                columns = money.read_pay_app(full)["columns_found"]
            except UNREADABLE:
                skipped.append(short[path])
                continue
            if "previous" in columns and "this" in columns:
                pay_apps.setdefault((path.parent, re.sub(r"\d+", "", path.stem.lower())), []).append(path)
            else:
                skipped.append(short[path])
        elif ext in (".pdf", ".docx", ".txt") and re.search(r"contract|agreement|conditions", name):
            def notices(path: Path = path) -> None:
                clauses = documents.contract_notices({"path": str(path)})["clauses"]
                for c in [c for c in clauses if c["may_lose_rights"]][:5]:
                    p = c["periods"][0]
                    add("check", "contract", f"clause {c['clause'] or '?'}: {p['number']} {p['unit']} or rights may be lost", path, "contract_notices")

            attempt(path, notices)
        else:
            skipped.append(short[path])

    for versions in schedules.values():
        versions.sort(key=lambda item: (item[0], _natural(item[1])))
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

    for group in pay_apps.values():
        group.sort(key=_natural)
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
    return {
        "as_of": today,
        "headline": totals,
        "findings": findings[:60],
        "more_findings": max(len(findings) - 60, 0),
        "checked": looked,
        "could_not_read": failed[:30],
        "not_checked": skipped[:30],
        "not_checked_count": len(skipped) + max(len(found) - MAX_FILES, 0),
        "note": "Files are recognised by type and name (rfi, submittal, insurance, coi, waiver, contract), and pay apps by their columns. "
                "Tell the user what was not checked. Nothing listed does not mean nothing is wrong. headline figures are sums of what was found, not savings or losses.",
    }


TOOLS = [
    tool("project_overview", "What needs attention", "Start here when the user asks what is wrong, what is due or how the job is doing: checks every schedule, pay application, RFI or submittal log, insurance and lien waiver register and contract it recognises in the project folder, worst findings first.",
         {"folder": {"type": "string", "description": "A subfolder to limit it to, such as one job"}, "as_of": {"type": "string", "description": "YYYY-MM-DD; today if omitted"}}, []),
]
# apps that support MCP Apps draw the result; the others ignore this and get the text
TOOLS[0]["_meta"] = {"ui": {"resourceUri": dashboard.URI}}
HANDLERS = {"project_overview": project_overview}
