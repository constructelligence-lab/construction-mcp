import argparse
import os
from functools import partial

from . import __version__
from . import kit as company
from .prompts import PROMPTS, get_prompt
from .protocol import Server
from . import files
from .catalog import EDITIONS, build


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
    args = parser.parse_args(argv)

    folders = files.configure(args.folder or env("CONSTRUCTION_MCP_FOLDER", "").split(os.pathsep))
    private = bool(folders) or args.edition == "max"
    if args.http and private and not args.token:
        parser.error("over HTTP, project folders and the max edition need --token: otherwise anyone who can reach the port can read them")

    try:
        kit = company.load(args.company, args.edition)
        tools, handlers, resources = build(args.edition, kit)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    own = {p["name"] for p in kit["prompts"]}
    prompts = [p for p in PROMPTS if p["name"] not in own] + kit["prompts"]
    server = Server(tools, handlers, resources, prompts, partial(get_prompt, prompts=prompts), edition=args.edition,
                    company=kit["name"], house_rules=kit["instructions"])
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
