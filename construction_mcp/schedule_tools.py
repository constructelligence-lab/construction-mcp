"""Tools over real schedule files: Primavera P6 (.xer) and Microsoft Project XML.

Health check, comparison of two updates, trend across many, activity lookup, cost loading, and (Max
edition) writing progress into a new .xer file.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from . import files
from .common import READ_ONLY, WRITES, iso_date, tool
from .protocol import ToolError
from .schedule import assess, parse_mspdi, parse_xer, workdays_between

SKIP = ("summary", "level of effort")


def load(path: str, project: str | None = None) -> dict[str, Any]:
    found = files.existing(path, (".xer", ".xml"))
    text = files.decode(found.read_bytes())
    if found.suffix.lower() == ".xer" or text.startswith("ERMHDR"):
        return parse_xer(text, project)
    return parse_mspdi(text)


def _n(value: Decimal | None) -> float | None:
    return None if value is None else round(float(value), 2)


def _d(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _finish(project: dict[str, Any]) -> date | None:
    dates = [a["actual_finish"] or a["forecast_finish"] for a in project["activities"].values() if a["type"] != "summary"]
    return max((d for d in dates if d), default=None)


def integrity(project: dict[str, Any]) -> dict[str, Any]:
    """Was this update statused properly? Out-of-sequence progress and contradictions between fields."""
    acts, data_date = project["activities"], project["data_date"]
    sequence, dates, progress = [], [], []
    for key, a in acts.items():
        if a["type"] in SKIP:
            continue
        for pred, kind, _ in a["preds"]:
            p = acts[pred]
            if kind == "FS" and a["actual_start"] and (not p["actual_finish"] or a["actual_start"] < p["actual_finish"]):
                sequence.append(f"{key} started {a['actual_start']} before its predecessor {pred} finished")
            elif kind == "SS" and a["actual_start"] and not p["actual_start"]:
                sequence.append(f"{key} started but {pred}, which it waits to start, has not")
            elif kind == "FF" and a["actual_finish"] and not p["actual_finish"]:
                sequence.append(f"{key} finished but {pred}, which it waits to finish, has not")
        if a["status"] == "complete" and not (a["actual_start"] and a["actual_finish"]):
            dates.append(f"{key} is complete without both actual dates")
        if a["status"] == "in progress" and not a["actual_start"]:
            dates.append(f"{key} is in progress without an actual start")
        if a["status"] == "not started" and (a["actual_start"] or a["actual_finish"]):
            dates.append(f"{key} is marked not started but has actual dates")
        if data_date and any(d and d > data_date for d in (a["actual_start"], a["actual_finish"])):
            dates.append(f"{key} has actual dates after the data date")
        if a["status"] == "complete" and a["remaining_duration"] > 0:
            progress.append(f"{key} is complete but still has remaining duration")
        if a["status"] != "complete" and a["remaining_duration"] == 0 and a["type"] == "task" and a["original_duration"] > 0:
            progress.append(f"{key} has no remaining duration but is not complete")
    return {
        "data_date": _d(data_date),
        "out_of_sequence": {"count": len(sequence), "examples": sequence[:20]},
        "date_problems": {"count": len(dates), "examples": dates[:20]},
        "progress_problems": {"count": len(progress), "examples": progress[:20]},
    }


def schedule_check(args: dict[str, Any]) -> dict[str, Any]:
    project = load(args.get("path"), args.get("project"))
    out = assess(project, iso_date(args, "contract_finish", required=False))
    out["update_integrity"] = integrity(project)
    return out


def compare(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    a, b = old["activities"], new["activities"]
    common = [k for k in b if k in a and b[k]["type"] not in SKIP]
    changes: dict[str, list[Any]] = {"duration": [], "logic": [], "constraints": [], "names": [], "actual_dates_rewritten": []}
    slipped, floats = [], []
    for k in common:
        x, y = a[k], b[k]
        if x["original_duration"] != y["original_duration"]:
            changes["duration"].append({"id": k, "name": y["name"], "from_days": _n(x["original_duration"]), "to_days": _n(y["original_duration"])})
        before, after = {(p, t): lag for p, t, lag in x["preds"]}, {(p, t): lag for p, t, lag in y["preds"]}
        if before != after:
            changes["logic"].append({
                "id": k,
                "added": [f"{p} {t} lag {_n(after[(p, t)])}" for p, t in after if (p, t) not in before],
                "removed": [f"{p} {t} lag {_n(before[(p, t)])}" for p, t in before if (p, t) not in after],
                "lag_changed": [f"{p} {t}: {_n(before[(p, t)])} to {_n(after[(p, t)])}" for p, t in after if (p, t) in before and before[(p, t)] != after[(p, t)]],
            })
        if x["constraint"] != y["constraint"]:
            changes["constraints"].append({"id": k, "from": x["constraint"], "to": y["constraint"]})
        if x["name"] != y["name"]:
            changes["names"].append({"id": k, "from": x["name"], "to": y["name"]})
        for field in ("actual_start", "actual_finish"):
            if x[field] and x[field] != y[field]:
                changes["actual_dates_rewritten"].append({"id": k, "field": field, "from": _d(x[field]), "to": _d(y[field])})
        was = x["actual_finish"] or x["forecast_finish"]
        now = y["actual_finish"] or y["forecast_finish"]
        if was and now and now != was:
            slipped.append({
                "id": k, "name": y["name"], "finish_was": _d(was), "finish_now": _d(now),
                "working_days": workdays_between(was, now), "total_float_days": _n(y["file_total_float"]),
                "status": y["status"],
            })
        if x["file_total_float"] is not None and y["file_total_float"] is not None and y["status"] != "complete":
            lost = x["file_total_float"] - y["file_total_float"]
            if lost > 0:
                floats.append({"id": k, "name": y["name"], "float_was": _n(x["file_total_float"]), "float_now": _n(y["file_total_float"]), "lost_days": _n(lost)})

    def critical(p: dict[str, Any]) -> set[str]:
        return {k for k, v in p["activities"].items() if v["status"] != "complete" and v["type"] not in SKIP and v["file_total_float"] is not None and v["file_total_float"] <= 0}

    old_cp, new_cp = critical(old), critical(new)
    old_finish, new_finish = _finish(old), _finish(new)
    slipped.sort(key=lambda r: -r["working_days"])
    # Likely drivers: slipped activities with no float whose predecessors did not slip as far, so the delay starts there.
    slip_by = {r["id"]: r["working_days"] for r in slipped}
    drivers = []
    for row in slipped:
        k = row["id"]
        float_now = b[k]["file_total_float"]
        if row["working_days"] <= 0 or (float_now is not None and float_now > 0 and b[k]["status"] != "complete"):
            continue
        inherited = max((slip_by.get(p, 0) for p, _, _ in b[k]["preds"]), default=0)
        own = row["working_days"] - max(inherited, 0)
        if own > 0:
            reasons = []
            if any(c["id"] == k for c in changes["duration"]):
                reasons.append("duration changed")
            if any(c["id"] == k for c in changes["logic"]):
                reasons.append("logic changed")
            if any(c["id"] == k for c in changes["constraints"]):
                reasons.append("constraint changed")
            if b[k]["actual_start"] and a[k]["forecast_start"] and b[k]["actual_start"] > a[k]["forecast_start"]:
                reasons.append("started late")
            if any(p not in a for p, _, _ in b[k]["preds"]):
                reasons.append("new predecessor activity")
            drivers.append({**row, "days_added_here": own, "what_changed": reasons or ["progress slower than forecast, or a calendar change"]})
    drivers.sort(key=lambda r: -r["days_added_here"])

    return {
        "old": {"name": old["name"], "data_date": _d(old["data_date"]), "finish": _d(old_finish)},
        "new": {"name": new["name"], "data_date": _d(new["data_date"]), "finish": _d(new_finish)},
        "finish_moved_working_days": workdays_between(old_finish, new_finish) if old_finish and new_finish else None,
        "likely_drivers": drivers[:10],
        "slipped": slipped[:30],
        "recovered": sorted((r for r in slipped if r["working_days"] < 0), key=lambda r: r["working_days"])[:10],
        "float_erosion": sorted(floats, key=lambda r: -r["lost_days"])[:20],
        "joined_critical_path": sorted(new_cp - old_cp)[:30],
        "left_critical_path": sorted(old_cp - new_cp)[:30],
        "added_activities": [{"id": k, "name": b[k]["name"], "days": _n(b[k]["original_duration"])} for k in b if k not in a][:50],
        "removed_activities": [{"id": k, "name": a[k]["name"], "status_when_removed": a[k]["status"]} for k in a if k not in b][:50],
        "changes": {name: {"count": len(rows), "items": rows[:30]} for name, rows in changes.items()},
        "note": (
            "Dates and float are those the scheduling software stored in each file; working days are Monday to Friday. "
            "'Likely drivers' is a screening aid, not a forensic delay analysis."
        ),
    }


def schedule_compare(args: dict[str, Any]) -> dict[str, Any]:
    return compare(load(args.get("old_path"), args.get("project")), load(args.get("new_path"), args.get("project")))


def schedule_trend(args: dict[str, Any]) -> dict[str, Any]:
    paths = args.get("paths")
    if not isinstance(paths, list) or not 2 <= len(paths) <= 36:
        raise ToolError("'paths' must list between 2 and 36 schedule files")
    projects = [(p, load(p, args.get("project"))) for p in paths]
    projects.sort(key=lambda item: item[1]["data_date"] or date.min)
    points, previous = [], None
    for path, project in projects:
        acts = [a for a in project["activities"].values() if a["type"] not in SKIP]
        live = [a for a in acts if a["status"] != "complete"]
        finish = _finish(project)
        points.append({
            "file": path, "data_date": _d(project["data_date"]), "finish": _d(finish),
            "finish_moved_working_days": workdays_between(previous, finish) if previous and finish else None,
            "activities": len(acts), "complete": len(acts) - len(live),
            "critical": sum(1 for a in live if a["file_total_float"] is not None and a["file_total_float"] <= 0),
            "negative_float": sum(1 for a in live if a["file_total_float"] is not None and a["file_total_float"] < 0),
        })
        previous = finish
    first, last = _finish(projects[0][1]), _finish(projects[-1][1])
    return {"updates": points, "total_finish_movement_working_days": workdays_between(first, last) if first and last else None}


def schedule_resources(args: dict[str, Any]) -> dict[str, Any]:
    """Remaining hours by resource, spread over the days each assignment runs."""
    project = load(args.get("path"), args.get("project"))
    by = str(args.get("by") or "month")
    if by not in ("month", "week"):
        raise ToolError("'by' must be 'month' or 'week'")
    wanted = str(args.get("resource") or "").lower()
    assignments = [a for a in project["assignments"] if wanted in a["resource"].lower()]
    if not assignments:
        raise ToolError(f"no resource matching {args.get('resource')!r}" if wanted and project["assignments"] else "this schedule has no resource assignments")

    resources: dict[tuple[str, str], dict[str, Any]] = {}
    daily: dict[tuple[str, str], dict[date, float]] = {}
    heads: dict[tuple[str, str], dict[date, float]] = {}
    unplaced = []
    for a in assignments:
        key = (a["resource"], a["kind"])
        total = resources.setdefault(key, {"budget": Decimal(0), "actual": Decimal(0), "remaining": Decimal(0)})
        for field in total:
            total[field] += a[field]
        if a["remaining"] <= 0:
            continue
        start, finish = a["start"], a["finish"]
        if not start or not finish or finish < start or (finish - start).days > 3700:
            unplaced.append(a["activity"])
            continue
        days = [start + timedelta(days=n) for n in range((finish - start).days + 1)]
        days = [d for d in days if d.weekday() < 5] or days
        each = float(a["remaining"]) / len(days)
        for d in days:
            daily.setdefault(key, {})[d] = daily.setdefault(key, {}).get(d, 0.0) + each
            if a["kind"] != "material":
                heads.setdefault(key, {})[d] = heads.setdefault(key, {}).get(d, 0.0) + each / float(a["hours_per_day"])

    def period(d: date) -> str:
        return d.strftime("%Y-%m") if by == "month" else (d - timedelta(days=d.weekday())).isoformat()

    out = []
    for key, total in sorted(resources.items(), key=lambda item: -item[1]["remaining"]):
        buckets: dict[str, dict[str, Any]] = {}
        for d, quantity in sorted(daily.get(key, {}).items()):
            b = buckets.setdefault(period(d), {"period": period(d), "quantity": 0.0, "peak": 0.0, "days": 0, "head_days": 0.0})
            b["quantity"] += quantity
            b["days"] += 1
            b["peak"] = max(b["peak"], heads.get(key, {}).get(d, 0.0))
            b["head_days"] += heads.get(key, {}).get(d, 0.0)
        people = key[1] != "material"
        rows = [{"period": b["period"], "quantity": round(b["quantity"], 1),
                 **({"average_on_site": round(b["head_days"] / b["days"], 1), "peak": round(b["peak"], 1)} if people else {})} for b in buckets.values()]
        out.append({"resource": key[0], "type": key[1], "unit": "hours" if people else "units",
                    "budget": _n(total["budget"]), "actual": _n(total["actual"]), "remaining": _n(total["remaining"]), "by_period": rows[:120]})
    return {
        "data_date": _d(project["data_date"]), "by": by, "resources": out[:40], "resources_not_shown": max(0, len(out) - 40),
        "activities_with_hours_but_no_usable_dates": sorted(set(unplaced))[:30],
        "note": (
            "Remaining quantities spread evenly over Monday-to-Friday between each assignment's dates: resource curves, shift patterns and holidays "
            "are not applied. 'average_on_site' and 'peak' are full-time equivalents on the days that resource is working."
        ),
    }


def schedule_activities(args: dict[str, Any]) -> dict[str, Any]:
    project = load(args.get("path"), args.get("project"))
    acts = project["activities"]
    query, status = str(args.get("query") or "").lower(), str(args.get("status") or "")
    start, end = iso_date(args, "from_date", required=False), iso_date(args, "to_date", required=False)
    limit = max(1, min(int(args.get("limit") or 50), 200))
    successors: dict[str, list[str]] = {}
    for k, a in acts.items():
        for p, kind, _ in a["preds"]:
            successors.setdefault(p, []).append(f"{k} {kind}")
    hits = []
    for k, a in acts.items():
        if a["type"] == "summary" or (status and a["status"] != status):
            continue
        if query and query not in f"{k} {a['name']} {a['wbs']}".lower():
            continue
        begins = a["actual_start"] or a["forecast_start"]
        ends = a["actual_finish"] or a["forecast_finish"]
        # in the window if the activity is under way at any point inside it
        if (start and (not ends or ends < start)) or (end and (not begins or begins > end)):
            continue
        hits.append({
            "id": k, "name": a["name"], "wbs": a["wbs"], "status": a["status"], "percent": _n(a["percent"]),
            "start": _d(begins), "finish": _d(ends), "remaining_days": _n(a["remaining_duration"]),
            "total_float_days": _n(a["file_total_float"]), "constraint": a["constraint"],
            "predecessors": [f"{p} {kind}" + (f" +{_n(lag)}" if lag else "") for p, kind, lag in a["preds"]],
            "successors": successors.get(k, []),
        })
    hits.sort(key=lambda r: (r["start"] or "9999", r["id"]))
    return {"project": project["name"], "data_date": _d(project["data_date"]), "count": len(hits), "activities": hits[:limit]}


def schedule_costs(args: dict[str, Any]) -> dict[str, Any]:
    project = load(args.get("path"), args.get("project"))
    acts = [a for a in project["activities"].values() if a["type"] != "summary"]
    budget = sum((a["budget_cost"] for a in acts), Decimal(0))
    if not budget:
        raise ToolError("this schedule has no costs loaded")
    actual = sum((a["actual_cost"] for a in acts), Decimal(0))

    def done(a: dict[str, Any]) -> Decimal:
        if a["status"] == "complete":
            return Decimal(1)
        if a["percent"]:
            return a["percent"] / 100
        if a["status"] == "in progress" and a["original_duration"]:
            return max(Decimal(0), 1 - a["remaining_duration"] / a["original_duration"])
        return Decimal(0)

    earned = sum((a["budget_cost"] * done(a) for a in acts), Decimal(0))
    groups: dict[str, list[Decimal]] = {}
    for a in acts:
        g = groups.setdefault(a["wbs"] or "(none)", [Decimal(0), Decimal(0), Decimal(0)])
        g[0] += a["budget_cost"]
        g[1] += a["budget_cost"] * done(a)
        g[2] += a["actual_cost"]
    return {
        "budget_at_completion": _n(budget), "earned_value": _n(earned), "actual_cost": _n(actual),
        "cpi": round(float(earned / actual), 3) if actual else None,
        "estimate_at_completion": _n(budget * actual / earned) if earned and actual else None,
        "by_wbs": [{"wbs": k, "budget": _n(v[0]), "earned": _n(v[1]), "actual": _n(v[2])} for k, v in sorted(groups.items(), key=lambda i: -i[1][0])[:40]],
        "note": "Earned value uses physical percent complete where given, otherwise duration progress. Costs are the resource or task costs stored in the file.",
    }


def schedule_update_xer(args: dict[str, Any]) -> dict[str, Any]:
    """Write progress into a copy of an XER. Only the named fields of the named activities change."""
    updates = args.get("updates")
    if not isinstance(updates, list) or not updates:
        raise ToolError("'updates' must be a non-empty list")
    found = files.existing(args.get("path"), (".xer",))
    raw = found.read_bytes()
    encoding = "utf-8"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        encoding, text = "cp1252", raw.decode("cp1252", errors="surrogateescape")
    project = parse_xer(text.lstrip("﻿"), args.get("project"))
    wanted: dict[str, dict[str, Any]] = {}
    for u in updates:
        if not isinstance(u, dict) or str(u.get("id")) not in project["activities"]:
            raise ToolError(f"unknown activity id {u.get('id') if isinstance(u, dict) else u!r}")
        wanted[str(u["id"])] = u
    lines = text.split("\n")
    table, fields, changed = None, [], []
    hours = {}
    for line in lines:
        parts = line.rstrip("\r").split("\t")
        if parts[0] == "%T":
            table = parts[1].strip()
        elif parts[0] == "%F":
            fields = parts[1:]
        elif parts[0] == "%R" and table == "CALENDAR":
            row = dict(zip(fields, parts[1:]))
            hours[row.get("clndr_id")] = Decimal(row.get("day_hr_cnt") or 8)
    table = None
    names: set[str] = set()
    for i, line in enumerate(lines):
        end = "\r" if line.endswith("\r") else ""
        parts = line.rstrip("\r").split("\t")
        if parts[0] == "%T":
            table = parts[1].strip()
        elif parts[0] == "%F":
            fields = parts[1:]
        elif parts[0] == "%R" and table == "TASK":
            row = dict(zip(fields, parts[1:]))
            key = row.get("task_code") or row.get("task_id")
            if key not in wanted or key in names:
                continue
            names.add(key)
            u, edits = wanted[key], {}
            for name, column, clock in (("actual_start", "act_start_date", "08:00"), ("actual_finish", "act_end_date", "17:00")):
                day = iso_date(u, name, required=False)
                if day:
                    if project["data_date"] and day > project["data_date"]:
                        raise ToolError(f"{key}: {name} {day} is after the data date {project['data_date']}")
                    edits[column] = f"{day} {clock}"
            try:
                if u.get("percent_complete") is not None:
                    pct = Decimal(str(u["percent_complete"]))
                    if not 0 <= pct <= 100:
                        raise ToolError(f"{key}: percent_complete must be 0 to 100")
                    edits["phys_complete_pct"] = str(pct)
                if u.get("remaining_days") is not None:
                    days = Decimal(str(u["remaining_days"]))
                    if days < 0:
                        raise ToolError(f"{key}: remaining_days cannot be negative")
                    edits["remain_drtn_hr_cnt"] = str(days * hours.get(row.get("clndr_id"), Decimal(8)))
            except InvalidOperation:
                raise ToolError(f"{key}: percent_complete and remaining_days must be numbers") from None
            has_start = edits.get("act_start_date") or row.get("act_start_date")
            if edits.get("act_end_date"):
                if not has_start:
                    raise ToolError(f"{key}: give actual_start as well as actual_finish")
                edits.update(status_code="TK_Complete", phys_complete_pct="100", remain_drtn_hr_cnt="0")
            elif has_start and row.get("status_code") == "TK_NotStart":
                edits["status_code"] = "TK_Active"
            elif not has_start and (u.get("percent_complete") or u.get("remaining_days") is not None):
                raise ToolError(f"{key}: has not started; give actual_start with the progress")
            for column, value in edits.items():
                if column not in fields:
                    raise ToolError(f"the file has no {column} column")
                index = fields.index(column) + 1
                while len(parts) <= index:
                    parts.append("")
                changed.append({"id": key, "field": column, "from": parts[index], "to": value})
                parts[index] = value
            lines[i] = "\t".join(parts) + end
    saved = files.write_new(args.get("out_path"), "\n".join(lines).encode(encoding, errors="surrogateescape"), ".xer")
    return {
        "saved": saved, "changes": changed,
        "next": "Import into P6 and reschedule (F9) at the data date. Float and forecast dates in the file are still the old ones until you do.",
    }


_PATH = {"type": "string", "description": "A .xer or Microsoft Project .xml file in the project folder"}
_PROJECT = {"type": "string", "description": "Project id or short name, when an XER holds several"}

TOOLS = [
    tool("schedule_check", "Check a schedule file", "Open a P6 .xer or MS Project .xml and assess it: DCMA 14-point check, driving path, lowest float, forecast finish, and whether the update was statused properly (out-of-sequence progress, bad dates). Start here for any schedule file. For .mpp, ask the user to save as XML.",
         {"path": _PATH, "project": _PROJECT, "contract_finish": {"type": "string", "format": "date"}}, ["path"], READ_ONLY),
    tool("schedule_compare", "Compare two schedule updates", "What changed between two versions: how far the finish moved, likely drivers, slipped activities, float erosion, critical path changes, added and removed activities, and edits to logic, durations, constraints and actual dates.",
         {"old_path": _PATH, "new_path": _PATH, "project": _PROJECT}, ["old_path", "new_path"], READ_ONLY),
    tool("schedule_trend", "Trend across updates", "Finish date, completion, critical and negative-float counts across a series of updates, ordered by data date.",
         {"paths": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 36}, "project": _PROJECT}, ["paths"], READ_ONLY),
    tool("schedule_activities", "Find activities", "Search activities by words, status or date window (for a lookahead), with dates, float, predecessors and successors.",
         {"path": _PATH, "project": _PROJECT, "query": {"type": "string"}, "status": {"type": "string", "enum": ["not started", "in progress", "complete"]},
          "from_date": {"type": "string", "format": "date"}, "to_date": {"type": "string", "format": "date"}, "limit": {"type": "integer", "minimum": 1, "maximum": 200}}, ["path"], READ_ONLY),
    tool("schedule_costs", "Costs in a schedule", "Budget, earned value, actual cost, CPI and estimate at completion from a cost-loaded schedule, by WBS.",
         {"path": _PATH, "project": _PROJECT}, ["path"], READ_ONLY),
    tool("schedule_resources", "Resource loading", "Who and what is needed when, from a resource-loaded schedule: budget, actual and remaining hours (or material units) per resource, by month or week, with average and peak numbers on site.",
         {"path": _PATH, "project": _PROJECT, "by": {"type": "string", "enum": ["month", "week"]}, "resource": {"type": "string", "description": "Only resources whose name contains this"}}, ["path"], READ_ONLY),
]

WRITE_TOOLS = [
    tool("schedule_update_xer", "Write progress to a new XER", "Copy a .xer with actual dates, percent complete and remaining durations filled in for named activities. The original is not changed. Confirm the values with the user first.",
         {"path": _PATH, "project": _PROJECT, "out_path": {"type": "string"},
          "updates": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "actual_start": {"type": "string"}, "actual_finish": {"type": "string"}, "percent_complete": {"type": "number"}, "remaining_days": {"type": "number"}}, "required": ["id"]}}},
         ["path", "updates", "out_path"], WRITES),
]

HANDLERS = {"schedule_check": schedule_check, "schedule_compare": schedule_compare, "schedule_trend": schedule_trend, "schedule_activities": schedule_activities, "schedule_costs": schedule_costs, "schedule_resources": schedule_resources}
WRITE_HANDLERS = {"schedule_update_xer": schedule_update_xer}
