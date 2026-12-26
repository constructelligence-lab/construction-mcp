"""Any other API, described in JSON. Max edition only; like connectors.py it is left out of the offline bundle.

A connection is data, not code: a base address, how to sign in, and named read-only resources. The built-in ones
are in presets.json; a company adds or replaces them in its kit's connections.json (see docs/make-it-yours.md).

What holds for every connection, whoever wrote it:

* only GET requests, apart from fetching a sign-in token;
* only the connection's own host, over HTTPS (plain http is accepted for this computer alone), and the assistant
  can never supply an address, only values that go into one;
* secrets are named by environment variable, never written in the file, and are blanked out of anything returned;
* a download follows a redirect (storage services use them) over HTTPS without any credentials attached.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import connectors, files
from .protocol import ToolError

PRESETS = Path(__file__).with_name("presets.json")
MAX_DOWNLOAD = 50 * 1024 * 1024
SAVE_SUFFIXES = (".pdf", ".xlsx", ".xls", ".csv", ".docx", ".txt", ".xer", ".xml", ".eml", ".png", ".jpg", ".jpeg", ".json")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_AUTH = {"none": (), "bearer": ("token_env",), "header": ("token_env", "header"), "query": ("token_env", "param"),
         "basic": ("user_env", "password_env"), "oauth2": ("token_url", "client_id_env", "client_secret_env")}

_company: dict[str, dict[str, Any]] = {}
_tokens: dict[str, tuple[str, float]] = {}
_rotated: dict[str, str] = {}
_only: "set[str] | None" = None  # company policy: the connections that may be used


def only(names: "list[str] | None") -> None:
    global _only
    _only = None if names is None else set(names)


# --------------------------------------------------------------------------- definitions

def validate(name: str, spec: Any) -> dict[str, Any]:
    """Refuse a definition that is incomplete or carries a secret in the file."""
    def need(ok: bool, why: str) -> None:
        if not ok:
            raise ValueError(f"connection {name!r}: {why}")

    need(bool(_NAME.fullmatch(name)), "use a short lower-case name")
    need(isinstance(spec, dict) and isinstance(spec.get("base_url"), str), "'base_url' is required")
    auth = spec.get("auth") or {"type": "none"}
    need(auth.get("type") in _AUTH, f"auth type must be one of {', '.join(_AUTH)}")
    for key in _AUTH[auth["type"]]:
        need(bool(auth.get(key)), f"auth '{auth['type']}' needs '{key}'")
    if auth["type"] == "oauth2":
        need(auth.get("grant", "client_credentials") in ("client_credentials", "refresh_token"), "grant must be client_credentials or refresh_token")
        need(auth.get("grant") != "refresh_token" or bool(auth.get("refresh_token_env")), "needs 'refresh_token_env'")
    for key, value in auth.items():
        if key.endswith("_env"):
            need(bool(re.fullmatch(r"[A-Z][A-Z0-9_]*", str(value))), f"'{key}' is the NAME of an environment variable, not the secret itself")
        need(key not in ("token", "password", "client_secret", "api_key", "refresh_token"), f"do not write '{key}' in the file; use '{key}_env'")
    resources = spec.get("resources") or {}
    need(isinstance(resources, dict) and all(isinstance(r, dict) and str(r.get("path", "")).startswith("/") for r in resources.values()), "every resource needs a 'path' starting with /")
    return {**spec, "auth": auth, "resources": resources}


def use(company: dict[str, Any] | None) -> None:
    """Set the company's own connections, which add to or replace the built-in ones."""
    _company.clear()
    _tokens.clear()
    for name, spec in (company or {}).items():
        _company[name] = validate(name, spec)


def registry() -> dict[str, dict[str, Any]]:
    built_in = {name: validate(name, spec) for name, spec in json.loads(PRESETS.read_text(encoding="utf-8")).items()}
    return {name: spec for name, spec in {**built_in, **_company}.items() if _only is None or name in _only}


def variables(spec: dict[str, Any]) -> list[str]:
    """Every environment variable a connection needs."""
    auth = spec.get("auth") or {}
    found = [str(v) for k, v in auth.items() if k.endswith("_env")]
    found += _VARIABLE.findall(json.dumps([spec.get("base_url"), auth.get("token_url"), auth.get("extra"), spec.get("headers")]))
    return list(dict.fromkeys(found))


def missing(spec: dict[str, Any]) -> list[str]:
    return [v for v in variables(spec) if not connectors._env(v)]


def _fill(text: str) -> str:
    def value(match: "re.Match[str]") -> str:
        found = connectors._env(match.group(1))
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", found):
            raise ToolError(f"{match.group(1)} is not set, or has characters that do not belong in an address")
        return found

    return _VARIABLE.sub(value, text)


def _address(url: str) -> str:
    url = _fill(url).rstrip("/")
    parts = urllib.parse.urlsplit(url)
    if parts.username or parts.password or not parts.hostname:
        raise ToolError("a connection address must be a plain host, without a user name in it")
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS):
        raise ToolError("a connection must use https (http is allowed only for this computer)")
    return url


def _connection(args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    name, found = str(args.get("connection") or ""), registry()
    if name not in found:
        raise ToolError(f"'connection' must be one of: {', '.join(found)}")
    if missing(found[name]):
        raise ToolError(f"{name} is not connected. The user needs to set: {', '.join(missing(found[name]))} (see docs/connectors.md)")
    return name, found[name]


# --------------------------------------------------------------------------- requests

def _scrub(text: str, spec: dict[str, Any]) -> str:
    secrets = [connectors._env(v) for k, v in (spec.get("auth") or {}).items() if k.endswith("_env") and k != "user_env" for v in [str(v)]]
    secrets += [token for token, _ in _tokens.values()] + list(_rotated.values())
    for secret in secrets:
        if len(secret) >= 4:
            text = text.replace(secret, "***")
    return text


def _token(name: str, auth: dict[str, Any]) -> str:
    cached = _tokens.get(name)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    grant = auth.get("grant", "client_credentials")
    form = {"grant_type": grant, **{k: _fill(str(v)) for k, v in (auth.get("extra") or {}).items()}}
    if auth.get("scope"):
        form["scope"] = auth["scope"]
    if grant == "refresh_token":
        form["refresh_token"] = _rotated.get(name) or connectors._env(auth["refresh_token_env"])
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json", "User-Agent": "construction-mcp"}
    client, secret = connectors._env(auth["client_id_env"]), connectors._env(auth["client_secret_env"])
    if auth.get("client_auth") == "basic":
        headers["Authorization"] = "Basic " + base64.b64encode(f"{client}:{secret}".encode()).decode()
    else:
        form.update(client_id=client, client_secret=secret)
    request = urllib.request.Request(_address(auth["token_url"]), data=urllib.parse.urlencode(form).encode(), method="POST", headers=headers)
    status, reply_headers, data = connectors._send(request)
    try:
        reply = json.loads(data)
        token = reply["access_token"]
    except (ValueError, KeyError, TypeError):
        said = connectors._says(data)
        for secret in (client, secret, form.get("refresh_token", "")):
            if len(secret) >= 4:
                said = said.replace(secret, "***")
        raise ToolError(f"{name}: sign-in failed (HTTP {status}). Check the client id, secret and permissions" + (f". The service said: {said}" if said else "")) from None
    _tokens[name] = (token, time.time() + float(reply.get("expires_in") or 600))
    if reply.get("refresh_token"):
        _rotated[name] = reply["refresh_token"]
    return token


def _signed(name: str, spec: dict[str, Any], url: str, query: dict[str, Any]) -> urllib.request.Request:
    auth, headers = spec["auth"], {"Accept": "application/json", "User-Agent": "construction-mcp"}
    headers.update({k: _fill(str(v)) for k, v in (spec.get("headers") or {}).items()})
    kind = auth["type"]
    if kind == "bearer":
        headers["Authorization"] = f"Bearer {connectors._env(auth['token_env'])}"
    elif kind == "header":
        headers[auth["header"]] = connectors._env(auth["token_env"])
    elif kind == "query":
        query = {**query, auth["param"]: connectors._env(auth["token_env"])}
    elif kind == "basic":
        pair = f"{connectors._env(auth['user_env'])}:{connectors._env(auth['password_env'])}"
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    elif kind == "oauth2":
        headers["Authorization"] = f"Bearer {_token(name, auth)}"
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query, doseq=True)
    return urllib.request.Request(url, method="GET", headers=headers)


def _fail(name: str, spec: dict[str, Any], status: int, path: str, headers: dict[str, str], data: bytes) -> None:
    hint = {401: "the credentials were rejected", 403: "signed in, but not allowed: check the app's permissions", 404: "not found: check the ids"}.get(status, "the request failed")
    raise connectors.ApiError(status, f"HTTP {status} from {name} {path}: {_scrub(connectors._why(status, headers, data, hint), spec)}")


def _fetch(name: str, spec: dict[str, Any], url: str, query: dict[str, Any], limit: int = 0) -> tuple[urllib.request.Request, int, dict[str, str], bytes]:
    """A signed GET. If a sign-in token we had kept is refused, sign in again and try once more."""
    kept = name in _tokens
    request = _signed(name, spec, url, query)
    status, headers, data = connectors._send(request, limit)
    if status == 401 and kept:
        _tokens.pop(name, None)
        request = _signed(name, spec, url, query)
        status, headers, data = connectors._send(request, limit)
    return request, status, headers, data


def _json(name: str, spec: dict[str, Any], url: str, query: dict[str, Any]) -> Any:
    _, status, headers, data = _fetch(name, spec, url, query)
    path = urllib.parse.urlsplit(url).path  # never the query, which may hold a key
    if status >= 300:
        _fail(name, spec, status, path, headers, data)
    if len(data) > connectors.MAX_BYTES:
        raise ToolError("the reply is too large; narrow the request or lower the limit")
    try:
        return json.loads(_scrub(data.decode("utf-8", errors="replace"), spec) or "null")
    except ValueError:
        raise ToolError(f"{name} did not return JSON") from None


# --------------------------------------------------------------------------- values the assistant supplies

def _params(args: dict[str, Any], defaults: dict[str, str]) -> dict[str, str]:
    given = args.get("params") or {}
    if not isinstance(given, dict) or any(isinstance(v, (dict, list)) for v in given.values()):
        raise ToolError("'params' must be an object of simple values")
    return {**defaults, **{k: str(v) for k, v in given.items()}}


def _template(text: str, params: dict[str, str], in_path: bool) -> str:
    def value(match: "re.Match[str]") -> str:
        key = match.group(1)
        if key not in params:
            raise ToolError(f"params '{key}' is required")
        found = params[key]
        if in_path:
            if not found or found in (".", "..") or re.search(r"[/\\?#%]", found):
                raise ToolError(f"params '{key}' is not a valid id")
            return urllib.parse.quote(found, safe=",!:")
        if re.search(r"['\"\\]", found):
            raise ToolError(f"params '{key}' cannot contain quotes")
        return found

    return re.sub(r"\{([a-z_]+)\}", value, text)


def _extra_query(args: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    query = connectors._query(args)
    if spec["auth"].get("param") in query:
        raise ToolError("that query parameter is reserved for signing in")
    return query


def _dig(value: Any, dotted: str) -> Any:
    if isinstance(value, dict) and dotted in value:  # keys such as "@odata.nextLink" contain dots
        return value[dotted]
    for key in dotted.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _named_cells(reply: dict[str, Any], rows: list[Any], how: dict[str, str]) -> list[Any]:
    """Rows of numbered cells (Smartsheet) become {column title: value}."""
    titles = {c.get(how["column_id"]): c.get(how["title"]) for c in reply.get(how["columns"]) or []}
    return [{titles.get(c.get(how["id"]), c.get(how["id"])): c.get("displayValue", c.get("value")) for c in row.get(how["cells"]) or []} for row in rows]


def _flat(record: Any, prefix: str = "") -> dict[str, Any]:
    if not isinstance(record, dict):
        return {prefix or "value": record}
    out: dict[str, Any] = {}
    for key, value in record.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            out.update(_flat(value, name))
        else:
            out[name] = json.dumps(value) if isinstance(value, list) else value
    return out


def _csv(items: list[Any]) -> bytes:
    rows = [_flat(i) for i in items]
    columns = list(dict.fromkeys(k for row in rows for k in row))

    def safe(value: Any) -> Any:  # a spreadsheet would run text that starts like a formula
        if isinstance(value, str) and value[:1] in "=+-@\t\r" and not re.fullmatch(r"-?[\d,.]+", value):
            return "'" + value
        return value

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([safe(c) for c in columns])
    writer.writerows([[safe(row.get(c)) for c in columns] for row in rows])
    return out.getvalue().encode("utf-8-sig")


# --------------------------------------------------------------------------- tools

def api_list(args: dict[str, Any]) -> dict[str, Any]:
    name, spec = _connection(args)
    resource = str(args.get("resource") or "")
    if resource not in spec["resources"]:
        raise ToolError(f"'resource' for {name} must be one of: {', '.join(spec['resources']) or 'none: use api_get'}")
    item = spec["resources"][resource]
    params = _params(args, item.get("defaults") or {})
    base = _address(spec["base_url"])
    url = base + _template(item["path"], params, True)
    query = {k: _template(str(v), params, False) for k, v in (item.get("query") or {}).items()}
    query.update(_extra_query(args, spec))
    paging = item.get("paging", spec.get("paging")) or {}
    items_key, limit = item.get("items", spec.get("items")), connectors._limit(args)
    kind, size = paging.get("type"), int(paging.get("size") or 100)
    if paging.get("size_param"):
        query[paging["size_param"]] = size
    items: list[Any] = []
    page, more, cursor, stopped = 1, False, None, None
    for _ in range(50):
        if kind == "page":
            query[paging["param"]] = page
        elif kind == "offset":
            query[paging["param"]] = len(items)
        elif kind == "cursor" and cursor:
            query[paging["param"]] = cursor
        try:
            if kind == "next_url" and cursor:
                reply = _json(name, spec, cursor, {})
            else:
                reply = _json(name, spec, url, query)
        except ToolError as exc:
            if not items:
                raise
            stopped = str(exc)
            break
        batch = _dig(reply, items_key) if items_key else reply
        if not isinstance(batch, list):
            return {"connection": name, "resource": resource, "result": reply}
        if item.get("cells"):
            batch = _named_cells(reply, batch, item["cells"])
        items.extend(batch)
        if kind in ("page", "offset"):
            if not paging.get("size_param"):
                size = max(size, len(batch))
            # where the service gives a total, believe it: some send smaller pages than were asked for
            total = _dig(reply, paging["total"]) if paging.get("total") else None
            more = bool(batch) and (len(items) < total if isinstance(total, int) else len(batch) >= size)
        elif kind in ("cursor", "next_url"):
            cursor = _dig(reply, paging["next"])
            more = bool(cursor)
            if kind == "next_url" and cursor and urllib.parse.urlsplit(str(cursor))[:2] != urllib.parse.urlsplit(base)[:2]:
                raise ToolError(f"{name} pointed the next page at another host; stopped")
        if not more or len(items) >= limit:
            break
        page += 1
    out: dict[str, Any] = {"connection": name, "resource": resource, "count": len(items[:limit]), "more_available": more or len(items) > limit}
    if stopped:
        out.update(more_available=True, stopped_early=f"Only part of the list was fetched. {stopped}")
    if args.get("save_as"):
        out["saved_to"] = files.write_new(str(args["save_as"]), _csv(items[:limit]), ".csv")
        out["first_items"] = items[:3]
    else:
        out["items"] = items[:limit]
    return out


def api_get(args: dict[str, Any]) -> dict[str, Any]:
    name, spec = _connection(args)
    allowed = spec.get("paths") or []
    path = str(args.get("path") or "")
    ok = (re.fullmatch(r"/[A-Za-z0-9_\-./:,!=()~]*", path) and ".." not in path and "//" not in path
          and any(path == p or path.startswith(p.rstrip("/") + "/") for p in allowed))
    if not ok:
        raise ToolError(f"'path' for {name} must start with one of: {', '.join(allowed) or 'nothing: this connection has no open paths'} (put parameters in 'query')")
    return {"connection": name, "path": path, "result": _json(name, spec, _address(spec["base_url"]) + path, _extra_query(args, spec))}


def _follow(name: str, spec: dict[str, Any], url: str, query: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
    request, status, headers, data = _fetch(name, spec, url, query, MAX_DOWNLOAD)
    for _ in range(3):
        if status not in (301, 302, 303, 307, 308):
            break
        location = urllib.parse.urljoin(request.full_url, headers.get("location", ""))
        if urllib.parse.urlsplit(location).scheme != "https":
            raise ToolError("the download was redirected somewhere that is not https; stopped")
        request = urllib.request.Request(location, headers={"User-Agent": "construction-mcp"})  # no credentials
        status, headers, data = connectors._send(request, MAX_DOWNLOAD)
    return status, headers, data


def api_download(args: dict[str, Any]) -> dict[str, Any]:
    name, spec = _connection(args)
    if not spec.get("download"):
        raise ToolError(f"{name} has no file download set up")
    target = str(args.get("save_as") or "")
    suffix = Path(target).suffix.lower()
    if suffix not in SAVE_SUFFIXES:
        raise ToolError(f"'save_as' must end in one of: {' '.join(SAVE_SUFFIXES)}")
    files.resolve(target)  # fail before fetching anything
    params = _params(args, {})
    url = _address(spec["base_url"]) + _template(spec["download"], params, True)
    status, headers, data = _follow(name, spec, url, {})
    export = spec.get("export") or {}
    if status >= 300 and export and export["when"].encode() in data:
        # a document made online has no file to download; the service can turn it into one
        if suffix not in export["types"]:
            raise ToolError(f"that is an online document: 'save_as' must end in one of {' '.join(export['types'])}")
        url = _address(spec["base_url"]) + _template(export["path"], params, True)
        status, headers, data = _follow(name, spec, url, {"mimeType": export["types"][suffix]})
    if status >= 300:
        _fail(name, spec, status, urllib.parse.urlsplit(url).path, headers, data)
    if len(data) > MAX_DOWNLOAD:
        raise ToolError(f"the file is over the {MAX_DOWNLOAD // (1024 * 1024)} MB limit")
    return {"connection": name, "saved_to": files.write_new(target, data, suffix), "bytes": len(data)}


def try_out(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    """Sign in and read one thing: the first list that needs nothing from the user."""
    for resource, item in spec["resources"].items():
        needed = set(re.findall(r"\{([a-z_]+)\}", item["path"] + json.dumps(list((item.get("query") or {}).values()))))
        if needed <= set(item.get("defaults") or {}):
            try:
                found = api_list({"connection": name, "resource": resource, "limit": 1})
            except ToolError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True, "read": resource, "found": found.get("count", 1)}
    return {"ok": None, "error": "every resource needs an id, so there is nothing to try without one"}


def check() -> list[tuple[str, bool | None, str]]:
    """(connection, worked, detail) for Procore, Autodesk and every other connection. None means not set up."""
    status = connection_status({"test": True})
    out = []
    for name in ("procore", "autodesk"):
        if _only is not None and name not in _only:
            continue
        tried = status[name].get("test")
        out.append((name, tried["ok"], f"signed in, {len(tried['visible'] or [])} visible" if tried["ok"] else tried["error"]) if tried else (name, None, "not set up"))
    for name, entry in status["other_connections"].items():
        tried = entry.get("test")
        if not tried:
            out.append((name, None, "not set up: needs " + ", ".join(entry["set_these_to_connect"])))
        else:
            out.append((name, tried["ok"], f"signed in and read {tried['read']}" if tried["ok"] else tried["error"]))
    return out


def connection_status(args: dict[str, Any]) -> dict[str, Any]:
    refused = {n for n in ("procore", "autodesk") if _only is not None and n not in _only}
    out = connectors.connection_status({**args, "test": args.get("test") and not refused})
    for name in refused:
        out[name] = {"configured": False, "note": "not allowed by company policy"}
    out["access"] = "read-only: nothing in any connected system is created or changed"
    out["other_connections"] = {
        name: {
            "title": spec.get("title", name), "configured": not missing(spec), "set_these_to_connect": missing(spec),
            "resources": {r: sorted(set(re.findall(r"\{([a-z_]+)\}", json.dumps([v.get("path"), v.get("query")]).replace("{}", ""))) - set(v.get("defaults") or {})) for r, v in spec["resources"].items()},
            "can_download": bool(spec.get("download")), "open_paths": spec.get("paths") or [], "from": "company kit" if name in _company else "built in",
        }
        for name, spec in registry().items()
    }
    if args.get("test"):
        for name, spec in registry().items():
            if not missing(spec):
                out["other_connections"][name]["test"] = try_out(name, spec)
    return out


_CONN = {"type": "string", "description": "Connection name from connection_status, e.g. microsoft365, smartsheet, or one of the company's own"}
_PARAMS = {"type": "object", "description": "Values the resource needs, e.g. {\"project_id\": \"123\"}; connection_status lists them"}
_SAVES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}


def _tool(name: str, title: str, description: str, properties: dict[str, Any], required: list[str], annotations: dict[str, bool]) -> dict[str, Any]:
    return {"name": name, "title": title, "description": description, "annotations": annotations,
            "inputSchema": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}


TOOLS = [
    _tool("api_list", "List from a connected service", "Read records from any other connected service (Microsoft 365, Google Drive, Box, Smartsheet, CompanyCam, Asana, Jira or the company's own API). Call connection_status first for names. With save_as, writes the records to a new CSV in the project folder for the other tools to read. Read-only in the service.",
          {"connection": _CONN, "resource": {"type": "string"}, "params": _PARAMS, "query": connectors._QUERY, "limit": connectors._LIMIT, "save_as": {"type": "string", "description": "New .csv file name"}}, ["connection", "resource"], _SAVES),
    _tool("api_get", "Read a path from a connected service", "GET another path of a connected service, within the paths that connection allows. Read-only.",
          {"connection": _CONN, "path": {"type": "string"}, "query": connectors._QUERY}, ["connection", "path"], connectors.ONLINE),
    _tool("api_download", "Fetch a file into the project folder", "Download one file from a connected drive into the project folder as a new file, so the schedule, pay app, spec and drawing tools can read it.",
          {"connection": _CONN, "params": _PARAMS, "save_as": {"type": "string", "description": "New file name with its extension"}}, ["connection", "params", "save_as"], _SAVES),
]

HANDLERS = {"api_list": api_list, "api_get": api_get, "api_download": api_download, "connection_status": connection_status}
