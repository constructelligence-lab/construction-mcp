"""Procore and Autodesk (ACC / Forma) connectors. Max edition only.

All network requests go through ``_open`` here (connections.py uses it too), and the offline bundle has neither file.
It reads and never changes anything in either system: every call is a GET, apart from signing in and
Autodesk's RFI search, which Autodesk defines as a POST. Requests go only to the hosts listed below, redirects
are refused so a credential cannot be forwarded elsewhere, and secrets never appear in results or errors.

Credentials come from the environment (the bundle's settings fill these in):

    PROCORE_CLIENT_ID, PROCORE_CLIENT_SECRET   a Procore service account (DMSA) app
    PROCORE_COMPANY_ID                         optional default company
    PROCORE_ENVIRONMENT                        production (default) or sandbox
    PROCORE_ACCESS_TOKEN                       alternative: a token you already have
    APS_CLIENT_ID, APS_CLIENT_SECRET           an Autodesk Platform Services app added to your account
    APS_ACCESS_TOKEN                           alternative: a signed-in user's token, which more endpoints accept
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .protocol import ToolError

PROCORE = {
    "production": ("https://login.procore.com", "https://api.procore.com"),
    "sandbox": ("https://login-sandbox.procore.com", "https://sandbox.procore.com"),
}
AUTODESK = "https://developer.api.autodesk.com"
MAX_ITEMS = 500
MAX_BYTES = 10 * 1024 * 1024
TIMEOUT = 30

_tokens: dict[str, tuple[str, float]] = {}


def _env(name: str) -> str:
    value = (os.environ.get(name) or "").strip()
    return "" if "${" in value else value  # an unfilled bundle setting arrives as its placeholder


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, ANN001
        return None


def _open(request: urllib.request.Request, limit: int = 0) -> tuple[int, dict[str, str], bytes]:
    """The single point where bytes leave the machine. Tests replace it."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read((limit or MAX_BYTES) + 1)
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read(2000)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ToolError(f"could not reach the server: {getattr(error, 'reason', error)}") from None


class ApiError(ToolError):
    """The service answered, and said no."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


_sleep = time.sleep  # tests replace it
BUSY = (429, 502, 503, 504)
LONGEST_WAIT = 20  # seconds; a chat will not sit through more


def _wait(headers: dict[str, str], attempt: int) -> float:
    """How long the service asked us to stay away. Procore gives the time its limit resets, most give seconds."""
    try:
        if headers.get("retry-after"):
            return max(0.0, float(headers["retry-after"]))
        if headers.get("x-rate-limit-reset"):
            return max(0.0, float(headers["x-rate-limit-reset"]) - time.time())
    except ValueError:
        pass
    return 1.0 + attempt * 2


def _send(request: urllib.request.Request, limit: int = 0) -> tuple[int, dict[str, str], bytes]:
    """``_open``, waiting and trying again when the service is busy or the line drops. Every request is a read."""
    for attempt in range(3):
        try:
            status, headers, data = _open(request, limit) if limit else _open(request)
        except ToolError:
            if attempt:
                raise
            _sleep(1)
            continue
        if status not in BUSY or attempt == 2 or _wait(headers, attempt) > LONGEST_WAIT:
            break
        _sleep(_wait(headers, attempt))
    return status, headers, data


def _says(data: bytes) -> str:
    """The service's own words about what was wrong, which usually name the missing permission or setting."""
    try:
        reply = json.loads(data)
    except ValueError:
        return ""
    for _ in range(3):
        if isinstance(reply, list):
            reply = reply[0] if reply else ""
        elif isinstance(reply, dict):
            reply = next((reply[k] for k in ("error_description", "developerMessage", "errorMessage", "message", "errorMessages", "errors", "error", "detail", "title") if reply.get(k)), "")
    return " ".join(str(reply).split())[:300] if isinstance(reply, str) else ""


def _why(status: int, headers: dict[str, str], data: bytes, hint: str) -> str:
    if status == 429:
        hint = f"rate limited: try again in about {int(_wait(headers, 2)) + 1} seconds, and ask for less"
    said = _says(data)
    for secret in [_env(n) for n in ("PROCORE_CLIENT_SECRET", "PROCORE_ACCESS_TOKEN", "APS_CLIENT_SECRET", "APS_ACCESS_TOKEN")] + [t for t, _ in _tokens.values()]:
        if len(secret) >= 4:
            said = said.replace(secret, "***")
    return f"{hint}. The service said: {said}" if said else hint


def _request(base: str, path: str, query: dict[str, Any] | None = None, headers: dict[str, str] | None = None, body: bytes | None = None) -> tuple[dict[str, str], Any]:
    url = base + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
    request = urllib.request.Request(url, data=body, method="POST" if body is not None else "GET", headers={"Accept": "application/json", "User-Agent": "construction-mcp", **(headers or {})})
    status, reply_headers, data = _send(request)
    if len(data) > MAX_BYTES:
        raise ToolError("the reply is too large; narrow the request with filters or a smaller limit")
    if status >= 300:
        hint = {
            401: "the credentials were rejected",
            403: "signed in, but not allowed: check the app's permissions on this company or project. Some Autodesk endpoints need a user's token (APS_ACCESS_TOKEN)",
            404: "not found: check the project and company ids",
        }.get(status, "the request failed")
        raise ApiError(status, f"HTTP {status} from {urllib.parse.urlsplit(base).hostname}{path}: {_why(status, reply_headers, data, hint)}")
    try:
        return reply_headers, json.loads(data or b"null")
    except ValueError:
        raise ToolError("the server did not return JSON") from None


def _token(key: str, url_base: str, path: str, form: dict[str, str], headers: dict[str, str]) -> str:
    cached = _tokens.get(key)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    _, reply = _request(url_base, path, headers={"Content-Type": "application/x-www-form-urlencoded", **headers}, body=urllib.parse.urlencode(form).encode())
    if not isinstance(reply, dict) or not reply.get("access_token"):
        raise ToolError("sign-in did not return an access token")
    _tokens[key] = (reply["access_token"], time.time() + float(reply.get("expires_in") or 600))
    return reply["access_token"]


def _fresh(key: str, call: Any) -> Any:
    """Run a signed request; if a token we had kept is refused, sign in again and try once more."""
    kept = key in _tokens
    try:
        return call()
    except ApiError as error:
        if error.status != 401 or not kept:
            raise
        _tokens.pop(key, None)
        return call()


def _procore_hosts() -> tuple[str, str]:
    name = _env("PROCORE_ENVIRONMENT").lower() or "production"
    if name not in PROCORE:
        raise ToolError("PROCORE_ENVIRONMENT must be 'production' or 'sandbox'")
    return PROCORE[name]


def procore_ready() -> bool:
    return bool(_env("PROCORE_ACCESS_TOKEN") or (_env("PROCORE_CLIENT_ID") and _env("PROCORE_CLIENT_SECRET")))


def autodesk_ready() -> bool:
    return bool(_env("APS_ACCESS_TOKEN") or (_env("APS_CLIENT_ID") and _env("APS_CLIENT_SECRET")))


def _procore(path: str, query: dict[str, Any], company_id: str) -> tuple[dict[str, str], Any]:
    if not procore_ready():
        raise ToolError("Procore is not connected. The user needs to add a Procore app's client id and secret in the extension settings (see docs/connectors.md)")
    login, api = _procore_hosts()
    def call() -> tuple[dict[str, str], Any]:
        token = _env("PROCORE_ACCESS_TOKEN") or _token(
            "procore:" + login, login, "/oauth/token",
            {"grant_type": "client_credentials", "client_id": _env("PROCORE_CLIENT_ID"), "client_secret": _env("PROCORE_CLIENT_SECRET")}, {},
        )
        headers = {"Authorization": f"Bearer {token}"}
        if company_id:
            headers["Procore-Company-Id"] = company_id
        return _request(api, path, query, headers)

    return _fresh("procore:" + login, call)


def _autodesk(path: str, query: dict[str, Any] | None = None, body: dict[str, Any] | None = None) -> Any:
    if not autodesk_ready():
        raise ToolError("Autodesk is not connected. The user needs to add an APS app's client id and secret in the extension settings (see docs/connectors.md)")
    def call() -> Any:
        token = _env("APS_ACCESS_TOKEN")
        if not token:
            basic = base64.b64encode(f"{_env('APS_CLIENT_ID')}:{_env('APS_CLIENT_SECRET')}".encode()).decode()
            token = _token("aps", AUTODESK, "/authentication/v2/token", {"grant_type": "client_credentials", "scope": "data:read account:read"}, {"Authorization": f"Basic {basic}"})
        headers = {"Authorization": f"Bearer {token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        return _request(AUTODESK, path, query, headers, json.dumps(body).encode() if body is not None else None)[1]

    return _fresh("aps", call)


# --------------------------------------------------------------------------- tools

def _id(args: dict[str, Any], key: str, default: str = "", required: bool = False) -> str:
    value = str(args.get(key) or default).strip()
    if not value:
        if required:
            raise ToolError(f"'{key}' is required")
        return ""
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", value) or ".." in value:
        raise ToolError(f"'{key}' is not a valid id")
    return value


def _limit(args: dict[str, Any]) -> int:
    try:
        return max(1, min(int(args.get("limit") or 100), MAX_ITEMS))
    except (TypeError, ValueError):
        raise ToolError("'limit' must be a whole number") from None


def _query(args: dict[str, Any]) -> dict[str, Any]:
    query = args.get("query") or {}
    if not isinstance(query, dict) or any(isinstance(v, dict) for v in query.values()):
        raise ToolError("'query' must be an object of simple values")
    return dict(query)


# resource -> (path, whether it needs project_id, whether project_id also goes in the query)
PROCORE_RESOURCES = {
    "companies": "/rest/v1.0/companies",
    "projects": "/rest/v1.1/projects",
    "rfis": "/rest/v1.0/projects/{project_id}/rfis",
    "submittals": "/rest/v1.1/projects/{project_id}/submittals",
    "change_events": "/rest/v1.0/change_events",
    "prime_change_orders": "/rest/v1.0/projects/{project_id}/prime_change_orders",
    "commitment_change_orders": "/rest/v1.0/projects/{project_id}/commitment_change_orders",
    "subcontracts": "/rest/v1.0/work_order_contracts",
    "requisitions": "/rest/v1.1/requisitions",
    "payment_applications": "/rest/v1.0/payment_applications",
    "direct_costs": "/rest/v1.1/projects/{project_id}/direct_costs",
    "punch_items": "/rest/v1.1/punch_items",
    "observations": "/rest/v1.0/observations/items",
    "meetings": "/rest/v1.1/projects/{project_id}/meetings",
    "manpower_logs": "/rest/v1.0/projects/{project_id}/manpower_logs",
    "work_logs": "/rest/v1.0/projects/{project_id}/work_logs",
    "drawing_revisions": "/rest/v1.0/projects/{project_id}/drawing_revisions",
    "schedule_tasks": "/rest/v1.0/tasks",
}


def _listed(resource: str, items: list[Any], limit: int, more: bool, stopped: str | None) -> dict[str, Any]:
    out = {"resource": resource, "count": len(items[:limit]), "more_available": more or len(items) > limit, "items": items[:limit]}
    if stopped:
        out.update(more_available=True, stopped_early=f"Only part of the list was fetched. {stopped}")
    return out


def procore_list(args: dict[str, Any]) -> dict[str, Any]:
    resource = str(args.get("resource") or "")
    if resource not in PROCORE_RESOURCES:
        raise ToolError(f"'resource' must be one of: {', '.join(PROCORE_RESOURCES)}")
    template, query, limit = PROCORE_RESOURCES[resource], _query(args), _limit(args)
    company = _id(args, "company_id", _env("PROCORE_COMPANY_ID"), required=resource != "companies")
    if resource == "projects":
        query["company_id"] = company
    elif resource != "companies":
        project = _id(args, "project_id", required=True)
        if "{project_id}" in template:
            template = template.replace("{project_id}", urllib.parse.quote(project))
        else:
            query["project_id"] = project
    items: list[Any] = []
    page, more, stopped = 1, False, None
    while len(items) < limit:
        try:
            headers, reply = _procore(template, {**query, "page": page, "per_page": 100}, company)
        except ToolError as exc:
            if not items:
                raise
            stopped = str(exc)
            break
        batch = reply.get("data", reply) if isinstance(reply, dict) else reply
        if not isinstance(batch, list):
            return {"resource": resource, "result": reply}
        items.extend(batch)
        total = headers.get("total")
        if total:
            more = bool(batch) and int(total) > len(items)
        elif "link" in headers:
            more = 'rel="next"' in headers["link"]
        else:
            more = len(batch) == 100
        if not more:
            break
        page += 1
    return _listed(resource, items, limit, more, stopped)


def procore_get(args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    if not re.fullmatch(r"/rest/v\d+(\.\d+)?/[A-Za-z0-9_\-/]+", path):
        raise ToolError("'path' must be a Procore REST path such as /rest/v1.0/projects/123/rfis/456 (put parameters in 'query')")
    headers, reply = _procore(path, _query(args), _id(args, "company_id", _env("PROCORE_COMPANY_ID")))
    return {"path": path, "total": headers.get("total"), "result": reply}


AUTODESK_RESOURCES = ("hubs", "projects", "issues", "rfis", "submittals", "forms", "budgets", "contracts", "folders", "folder_contents")


def autodesk_list(args: dict[str, Any]) -> dict[str, Any]:
    resource = str(args.get("resource") or "")
    if resource not in AUTODESK_RESOURCES:
        raise ToolError(f"'resource' must be one of: {', '.join(AUTODESK_RESOURCES)}")
    query, limit = _query(args), _limit(args)

    def guid() -> str:  # the ACC APIs take the bare id
        value = _id(args, "project_id", required=True)
        return urllib.parse.quote(value[2:] if value.startswith("b.") else value)

    def dm(key: str) -> str:  # Data Management takes the b. form
        value = _id(args, key, required=True)
        return urllib.parse.quote(value if value.startswith("b.") else "b." + value)

    offsets = {
        "issues": lambda: (f"/construction/issues/v1/projects/{guid()}/issues", 100),
        "submittals": lambda: (f"/construction/submittals/v2/projects/{guid()}/items", 50),
        "forms": lambda: (f"/construction/forms/v2/projects/{guid()}/forms", 50),
        "budgets": lambda: (f"/cost/v1/containers/{guid()}/budgets", 100),
        "contracts": lambda: (f"/cost/v1/containers/{guid()}/contracts", 100),
    }
    items: list[Any] = []
    more, stopped = False, None
    if resource == "rfis" or resource in offsets:
        path, size = (f"/construction/rfis/v3/projects/{guid()}/search:rfis", 100) if resource == "rfis" else offsets[resource]()
        while len(items) < limit:
            try:
                if resource == "rfis":
                    reply = _autodesk(path, body={**query, "limit": min(size, limit - len(items)), "offset": len(items)})
                else:
                    reply = _autodesk(path, {**query, "limit": size, "offset": len(items)})
            except ToolError as exc:
                if not items:
                    raise
                stopped = str(exc)
                break
            batch = reply if isinstance(reply, list) else reply.get("results", reply.get("data", []))
            items.extend(batch)
            total = None if isinstance(reply, list) else (reply.get("pagination") or {}).get("totalResults")
            more = bool(batch) and (total > len(items) if total is not None else len(batch) >= size)
            if not more:
                break
    else:
        if resource == "hubs":
            path = "/project/v1/hubs"
        elif resource == "projects":
            path = f"/project/v1/hubs/{dm('hub_id')}/projects"
        elif resource == "folders":
            path = f"/project/v1/hubs/{dm('hub_id')}/projects/{dm('project_id')}/topFolders"
        else:
            folder = str(args.get("folder_id") or "")
            if not re.fullmatch(r"urn:[A-Za-z0-9._:=-]+", folder):
                raise ToolError("'folder_id' is required: take it from resource 'folders'")
            path = f"/data/v1/projects/{dm('project_id')}/folders/{urllib.parse.quote(folder, safe='')}/contents"
        reply = _autodesk(path, query)
        items = reply.get("data", []) if isinstance(reply, dict) else []
        more = bool(isinstance(reply, dict) and (reply.get("links") or {}).get("next"))
    return _listed(resource, items, limit, more, stopped)


def autodesk_get(args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    if not re.fullmatch(r"/(construction|cost|project|data|issues)/[A-Za-z0-9_\-./:%]+", path) or ".." in path or re.search(r"%(2e|2f|5c|25)", path, re.I):
        raise ToolError("'path' must be an Autodesk API path such as /construction/issues/v1/projects/{id}/issue-types (put parameters in 'query')")
    return {"path": path, "result": _autodesk(path, _query(args))}


def connection_status(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "procore": {"configured": procore_ready(), "environment": _env("PROCORE_ENVIRONMENT") or "production", "default_company_id": _env("PROCORE_COMPANY_ID") or None},
        "autodesk": {"configured": autodesk_ready(), "sign_in": "user token" if _env("APS_ACCESS_TOKEN") else "app (client credentials)"},
        "access": "read-only: nothing in Procore or Autodesk is ever created or changed",
    }
    if args.get("test"):
        for name, ready, call in (("procore", procore_ready(), lambda: procore_list({"resource": "companies", "limit": 5})), ("autodesk", autodesk_ready(), lambda: autodesk_list({"resource": "hubs", "limit": 5}))):
            if ready:
                try:
                    out[name]["test"] = {"ok": True, "visible": call().get("items")}
                except ToolError as exc:
                    out[name]["test"] = {"ok": False, "error": str(exc)}
    return out


ONLINE = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}
_STR = {"type": "string"}
_QUERY = {"type": "object", "description": "Extra query parameters, e.g. {\"filter[status]\": \"open\"}"}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_ITEMS, "default": 100}


def _tool(name: str, title: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"name": name, "title": title, "description": description, "annotations": ONLINE,
            "inputSchema": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}


TOOLS = [
    _tool("connection_status", "What is connected", "Which services are set up: Procore, Autodesk and every other connection, with the resources each offers. With test=true, signs in to every one that is set up and reads one thing, to show whether it really works.",
          {"test": {"type": "boolean", "default": False}}, []),
    _tool("procore_list", "List from Procore", "Read records from Procore: " + ", ".join(PROCORE_RESOURCES) + ". Start with companies, then projects. Read-only.",
          {"resource": {"type": "string", "enum": list(PROCORE_RESOURCES)}, "company_id": _STR, "project_id": _STR, "query": _QUERY, "limit": _LIMIT}, ["resource"]),
    _tool("procore_get", "Read a Procore path", "GET any other Procore REST path, for example one record's detail. Read-only.",
          {"path": _STR, "company_id": _STR, "query": _QUERY}, ["path"]),
    _tool("autodesk_list", "List from Autodesk", "Read records from Autodesk Construction Cloud / Forma: " + ", ".join(AUTODESK_RESOURCES) + ". Start with hubs, then projects (needs hub_id). Read-only.",
          {"resource": {"type": "string", "enum": list(AUTODESK_RESOURCES)}, "hub_id": _STR, "project_id": _STR, "folder_id": _STR, "query": _QUERY, "limit": _LIMIT}, ["resource"]),
    _tool("autodesk_get", "Read an Autodesk path", "GET any other Autodesk Platform Services path under /construction, /cost, /project or /data. Read-only.",
          {"path": _STR, "query": _QUERY}, ["path"]),
]

HANDLERS = {"connection_status": connection_status, "procore_list": procore_list, "procore_get": procore_get, "autodesk_list": autodesk_list, "autodesk_get": autodesk_get}
