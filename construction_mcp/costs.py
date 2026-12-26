"""The two cost reports every job keeps: the change order log and the job cost report."""

from __future__ import annotations

import re
from typing import Any

from .common import tool
from .money import NOTHING, total_kind
from .office import number
from .protocol import ToolError
from .registers import _DATE, _ITEMS, _ORDER, _PATH, as_of, date_order, parse_date, records

SHOWN = 60

CHANGES = {
    "number": r"^(co|pco|cor|change( order| event)?)? ?(no\.?|number|#)$|^(co|pco|cor|no\.?|#|number|id)$",
    "title": r"subject|title|description|scope",
    "status": r"^status|status$",
    "days": r"days|time extension|schedule impact",
    "approved_on": r"date approved|approved (date|on)|date executed|executed (date|on)",
    "opened": r"date submitted|submitted|date initiated|initiated|created|^date$|issue date",
    "amount": r"^(?!.*(date|days)).*(amount|value|cost|price|total)",
}
DECLINED = re.compile(r"\b(rejected|void(ed)?|withdrawn|denied|declined|cancell?(ed)?)\b", re.I)
APPROVED = re.compile(r"\b(approved|executed|signed|accepted)\b", re.I)
NOT_YET = re.compile(r"\b(not|pending|awaiting|to be|partially|un)\b[\W_]*(\w+[\W_]+)?(approved|executed|signed|accepted)\b", re.I)


def change_order_log_check(args: dict[str, Any]) -> dict[str, Any]:
    rows, names = records(args, CHANGES, ("status", "amount"))
    order, guessed = date_order([r.get(k) for r in rows for k in ("opened", "approved_on")], str(args.get("date_order") or ""))
    today = as_of(args)
    groups = {k: {"count": 0, "amount": 0.0, "days": 0.0} for k in ("approved", "pending", "declined")}
    pending, unread, repeats, seen = [], [], [], set()
    for row, r in enumerate(rows, 1):
        ref, title = str(r.get("number") or "").strip(), str(r.get("title") or "").strip()
        raw, status = r.get("amount"), str(r.get("status") or "").strip()
        if not ref and not status and total_kind(title or "total"):
            continue
        if any(total_kind(v) for v in (ref, title) if v):
            continue
        amount = number(raw)
        if amount is None and raw not in (None, "") and not NOTHING.fullmatch(str(raw).strip()):
            unread.append(f"{ref or f'entry {row}'}: amount reads {str(raw)[:30]!r}, not a number, so it is in no total")
        if ref:
            if ref.lower() in seen:
                repeats.append(ref)
            seen.add(ref.lower())
        kind = "declined" if DECLINED.search(status) else "approved" if APPROVED.search(status) and not NOT_YET.search(status) else "pending"
        group = groups[kind]
        group["count"] += 1
        group["amount"] = round(group["amount"] + (amount or 0), 2)
        group["days"] += number(r.get("days")) or 0
        if kind == "pending":
            opened = parse_date(r.get("opened"), order)
            pending.append({"number": ref, "title": title[:120], "status": status, "amount": amount,
                            "days_requested": number(r.get("days")), "age_days": (today - opened).days if opened else None})
    pending.sort(key=lambda p: (-(p["age_days"] or 0), -abs(p["amount"] or 0)))
    return {
        "as_of": today.isoformat(), "approved": groups["approved"], "pending": groups["pending"], "declined": groups["declined"],
        "oldest_pending": pending[:SHOWN], "numbers_used_twice": repeats[:SHOWN], "unread_amounts": unread[:SHOWN],
        "columns_used": names,
        "date_note": "Dates like 03/04 were read as month/day: pass date_order='dmy' if that is wrong." if guessed else None,
        "note": "Anything not marked approved or declined counts as pending. Pending amounts are not agreed money. Credits are negative.",
    }


_NOT = r"^(?!.*(varian|remain|balance|over|under|percent|%))"
COSTS = {
    "code": r"cost ?code|^code$|^phase$|account",
    "description": r"description|item|scope|cost type|^name$",
    "complete": r"percent complete|% ?complete|^% ?comp|progress",
    "forecast": _NOT + r".*(forecast|estimate(d)? (cost )?at completion|\beac\b|projected)",
    "budget": _NOT + r".*(revised|current) budget|" + _NOT + r".*budget",
    "committed": _NOT + r".*commit",
    "actual": _NOT + r".*(actual|spent|incurred|to date)",
}


def job_cost_check(args: dict[str, Any]) -> dict[str, Any]:
    rows, names = records(args, COSTS, ("budget",))
    if not {"actual", "committed", "forecast"} & set(names):
        raise ToolError("could not find a column for actual, committed or forecast cost to compare with the budget")
    over, unbudgeted, ahead, unread = [], [], [], []
    totals = dict.fromkeys(("budget", "committed", "actual", "forecast"), 0.0)
    lines = 0
    for row, r in enumerate(rows, 1):
        code, description = str(r.get("code") or "").strip(), str(r.get("description") or "").strip()
        if any(total_kind(v) for v in (code, description) if v):
            continue
        label = f"{code} {description}".strip()
        values: dict[str, "float | None"] = {}
        for key in totals:
            raw = r.get(key)
            values[key] = number(raw)
            if values[key] is None and raw not in (None, "") and not NOTHING.fullmatch(str(raw).strip()) and label:
                unread.append(f"{label}: {key} reads {str(raw)[:30]!r}, not a number, so it was counted as 0")
        if not label or all(v is None for v in values.values()):
            continue
        lines += 1
        for key in totals:
            totals[key] = round(totals[key] + (values[key] or 0), 2)
        budget = values["budget"] or 0
        # the worst of what is forecast, what is already signed and what is already spent
        known = {k: values[k] for k in ("forecast", "committed", "actual") if values[k] is not None}
        if not known:
            continue
        basis = max(known, key=lambda k: known[k])
        cost = known[basis]
        if cost > budget + 0.5:
            entry = {"line": label, "budget": budget, "cost": cost, "cost_is": basis, "over_by": round(cost - budget, 2)}
            (unbudgeted if not budget else over).append(entry)
        complete = number(r.get("complete"))
        if complete is not None and budget > 0 and values["actual"] is not None:
            complete = complete * 100 if 0 < complete <= 1 else complete  # a percent cell stores 45% as 0.45
            spent = values["actual"] / budget * 100
            if spent - complete > 10:
                ahead.append({"line": label, "percent_spent": round(spent, 1), "percent_complete": round(complete, 1)})
    if not lines:
        raise ToolError("no cost lines found under the headings")
    over.sort(key=lambda e: -e["over_by"])
    unbudgeted.sort(key=lambda e: -e["over_by"])
    ahead.sort(key=lambda e: e["percent_complete"] - e["percent_spent"])
    return {
        "lines": lines, "totals": {k: v for k, v in totals.items() if k in names},
        "over_budget_count": len(over), "over_budget_amount": round(sum(e["over_by"] for e in over), 2), "over_budget": over[:SHOWN],
        "cost_with_no_budget": unbudgeted[:SHOWN], "cost_with_no_budget_amount": round(sum(e["over_by"] for e in unbudgeted), 2),
        "spent_ahead_of_progress": ahead[:SHOWN], "unread_amounts": unread[:SHOWN], "columns_used": names,
        "note": "A line is over when the largest of forecast, committed and actual passes its budget. It does not net overruns against savings elsewhere.",
    }


TOOLS = [
    tool("change_order_log_check", "Change order log", "From a change order or PCO log (spreadsheet or records): approved, pending and declined totals, days requested, the oldest pending items and numbers used twice.",
         {"path": _PATH, "sheet": {"type": "string"}, "items": _ITEMS, "as_of": _DATE, "date_order": _ORDER}, []),
    tool("job_cost_check", "Job cost against budget", "From a job cost or budget report (spreadsheet or records): lines over budget by forecast, committed or actual cost, cost with no budget, and spending running ahead of progress.",
         {"path": _PATH, "sheet": {"type": "string"}, "items": _ITEMS}, []),
]
HANDLERS = {"change_order_log_check": change_order_log_check, "job_cost_check": job_cost_check}
