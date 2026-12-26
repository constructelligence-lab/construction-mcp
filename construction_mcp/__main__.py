import argparse
import os
import sys
from functools import partial

from . import __version__, audit, policy, redact, status
from . import kit as company
from .prompts import PROMPTS, get_prompt
from .protocol import Server
from . import files
from .catalog import EDITIONS, build


def _apply(rules: dict) -> None:
    """Put a company policy into force for files and connections."""
    files.restrict(rules.get("allowed_folders"), rules.get("blocked_files"))
    try:
        from . import connections
    except ImportError:
        return  # the offline bundle has none
    connections.only(rules.get("allowed_connections"))


def _check(company_folder: str, rules: dict) -> int:
    try:
        from . import connections
    except ImportError:
        print("This is the Offline edition, which has no connections. Install Max to use --check.")
        return 2
    try:
        if not rules.get("allow_max_edition", True):
            print("Company policy does not allow the max edition, so there are no connections to check.")
            return 0
        connections.use(company.load(company_folder, "max", rules.get("allow_company_code", True)).get("connections"))
    except (ValueError, OSError) as exc:
        print(f"Could not load the company kit: {exc}")
        return 2
    results = connections.check()
    for name, worked, detail in results:
        print(f"{ {True: 'OK    ', False: 'FAILED', None: '-     '}[worked]}  {name:<14} {detail}")
    if not any(worked is not None for _, worked, _ in results):
        print("\nNothing is set up yet. See docs/connectors.md for the settings each service needs.")
    return 1 if any(worked is False for _, worked, _ in results) else 0


def _report(folder: str, out: str, as_of: "str | None", rules: dict, log: "audit.Log | None") -> int:
    from pathlib import Path

    from . import dashboard, overview
    from .protocol import ToolError

    if not files.configure([folder]):
        print(f"{folder} is not a folder that can be checked. Choose one job's folder.")
        return 2
    if "project_overview" in rules.get("disabled_tools", []):
        print("Company policy has switched off the project overview, so there is no report.")
        return 2
    audit.begin()
    try:
        data = overview.project_overview({"as_of": as_of} if as_of else {})
    except ToolError as exc:
        print(exc)
        return 2
    data = redact.anything(data, rules.get("redact", []))
    if log:
        log.write("report", {"folder": folder}, "ok", "command line")
    path = Path(out).expanduser()
    number = 1
    while True:
        target = path if number == 1 else path.with_name(f"{path.stem}-{number}{path.suffix}")
        try:
            with target.open("x", encoding="utf-8") as handle:
                handle.write(dashboard.page(data))
            break
        except FileExistsError:
            number += 1
        except OSError as exc:
            print(f"Could not save the report: {exc}")
            return 2
    total = len(data["findings"]) + data["more_findings"]
    checked, missed = len(data["checked"]), data["not_checked_count"]
    if not checked and not total:
        print(f"Nothing was checked, so this says nothing about the job. {missed} files were not recognised.")
        print("It looks for schedules (.xer, Project XML), pay applications, RFI and submittal logs,")
        print("insurance and lien waiver registers, and contracts.")
    else:
        found = f"{total} {'thing needs' if total == 1 else 'things need'} attention" if total else "Nothing found"
        print(f"{found}, from {checked} {'file' if checked == 1 else 'files'} checked. {missed} not checked.")
    for f in data["could_not_read"][:5]:
        print(f"  could not read {f['file']}: {f['why']}")
    for f in data["findings"][:8]:
        print(f"  {f['urgency']:<6}{f['finding']}")
    print(f"\nFull report: {target.resolve()}")
    return 0


def main(argv: "list[str] | None" = None) -> None:
    parser = argparse.ArgumentParser(
        prog="construction-mcp",
        description="MCP server for contractors: schedules, pay applications, bids, specs, contracts and takeoff. Speaks stdio by default; --http hosts it at a URL.",
    )
    env = os.environ.get
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--http", action="store_true", default=env("CONSTRUCTION_MCP_HTTP") == "1", help="serve Streamable HTTP instead of stdio")
    parser.add_argument("--host", default=env("HOST", "127.0.0.1"), help="address to listen on (default 127.0.0.1; use 0.0.0.0 in a container)")
    parser.add_argument("--port", type=int, default=int(env("PORT", "8000")), help="port (default 8000, or $PORT)")
    parser.add_argument("--path", default=env("CONSTRUCTION_MCP_PATH", "/mcp"), help="MCP endpoint path (default /mcp)")
    parser.add_argument("--token", default=env("CONSTRUCTION_MCP_TOKEN"), help="require 'Authorization: Bearer <token>' (or $CONSTRUCTION_MCP_TOKEN)")
    parser.add_argument(
        "--allowed-origin",
        action="append",
        default=[o for o in env("CONSTRUCTION_MCP_ALLOWED_ORIGINS", "").split(",") if o],
        help="browser Origin to accept; repeat for more. Requests without an Origin header are not affected",
    )
    parser.add_argument("--rate-limit", type=int, default=int(env("CONSTRUCTION_MCP_RATE_LIMIT", "120")), help="requests per minute per client IP, 0 for none (default 120)")
    parser.add_argument("--trust-proxy", action="store_true", default=env("CONSTRUCTION_MCP_TRUST_PROXY") == "1", help="take the client IP from X-Forwarded-For (only behind a proxy you run)")
    parser.add_argument("--edition", choices=EDITIONS, default=env("CONSTRUCTION_MCP_EDITION") or "offline",
                        help="offline (default): read-only, no network. max: can create files and connect to Procore, Autodesk and other APIs")
    parser.add_argument("--folder", action="extend", nargs="*", default=[], help="project folder the server may use; repeat or list several (or $CONSTRUCTION_MCP_FOLDER)")
    parser.add_argument("--company", default=env("CONSTRUCTION_MCP_COMPANY", ""), help="your company kit folder: house rules, prompts, tables, connections and tools (or $CONSTRUCTION_MCP_COMPANY)")
    parser.add_argument("--policy", default=env("CONSTRUCTION_MCP_POLICY", ""), help="company policy file; a machine-wide one, if present, wins (docs/for-it.md)")
    parser.add_argument("--verify-audit", metavar="LOG", help="check that an audit log has not been altered, and stop")
    parser.add_argument("--check", action="store_true", help="try every connection that is set up (reads only), print what worked, and stop")
    parser.add_argument("--report", metavar="FOLDER", help="check a project folder, save a one-page report as HTML, and stop (no AI and no network)")
    parser.add_argument("--out", default="construction-report.html", help="where --report saves (default construction-report.html; never replaces a file)")
    parser.add_argument("--as-of", help="date to judge lateness and expiry by, YYYY-MM-DD (default today)")
    parser.add_argument("--connect", nargs="?", const="all", metavar="APP",
                        help="print how to add this server to an AI app (claude-desktop, claude-code, codex, gemini, vscode, cursor) and stop")
    args = parser.parse_args(argv)

    if args.verify_audit:
        try:
            intact, detail = audit.verify(args.verify_audit)
        except OSError as exc:
            parser.error(str(exc))
        print(("OK: " if intact else "FAILED: ") + detail)
        raise SystemExit(0 if intact else 1)

    try:
        rules, source = policy.load(args.policy)
        _apply(rules)
        log = audit.Log(rules["audit_log"], __version__) if rules.get("audit_log") else None
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.edition == "max" and not rules.get("allow_max_edition", True):
        print("construction-mcp: company policy does not allow the max edition; running offline", file=sys.stderr)
        args.edition = "offline"

    if args.check:
        raise SystemExit(_check(args.company, rules))
    if args.report:
        raise SystemExit(_report(args.report, args.out, args.as_of, rules, log))

    folders = files.configure(args.folder or env("CONSTRUCTION_MCP_FOLDER", "").split(os.pathsep))
    if args.connect:
        from . import connect

        asked = [f for f in args.folder or env("CONSTRUCTION_MCP_FOLDER", "").split(os.pathsep) if f]
        if asked and len(folders) < len(asked):
            parser.error("a --folder was refused (see above): give one job's folder, not your whole home folder or a drive")
        raise SystemExit(connect.show(args.connect, [str(f) for f in folders], args.edition, args.company))
    private = bool(folders or args.company) or args.edition == "max"
    if args.http and private and not args.token:
        parser.error("over HTTP, project folders, a company kit and the max edition need --token: otherwise anyone who can reach the port can read them")

    try:
        kit = company.load(args.company, args.edition, rules.get("allow_company_code", True))
        tools, handlers, resources = build(args.edition, kit, rules)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    own = {p["name"] for p in kit["prompts"]}
    prompts = [p for p in PROMPTS if p["name"] not in own] + kit["prompts"]
    server = Server(tools, handlers, resources, prompts, partial(get_prompt, prompts=prompts), edition=args.edition,
                    company=kit["name"], house_rules=kit["instructions"], log=log, masked=rules.get("redact"))
    status.STATE.update(edition=args.edition, rules=rules, source=source, logging=bool(log))
    if not args.http:
        server.serve()
        return
    from .http_transport import serve_http

    serve_http(
        server,
        host=args.host,
        port=args.port,
        path=args.path,
        token=args.token,
        allowed_origins=args.allowed_origin,
        rate_limit_per_minute=args.rate_limit,
        trust_proxy=args.trust_proxy,
    )


if __name__ == "__main__":
    main()
