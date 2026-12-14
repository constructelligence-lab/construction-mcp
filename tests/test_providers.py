"""The server must answer old clients and 2026-07-28 ones, and its tools must pass strict providers."""
import base64
import http.client
import json
import threading
import unittest

from construction_mcp.catalog import build
from construction_mcp.http_transport import serve_http
from construction_mcp.protocol import Server

P = "io.modelcontextprotocol/"
META = {P + "protocolVersion": "2026-07-28", P + "clientCapabilities": {}, P + "clientInfo": {"name": "t", "version": "1"}}


def ask(method, params=None, meta=META, request_id=1):
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": {**(params or {}), "_meta": meta}}


class Stateless(unittest.TestCase):
    def setUp(self):
        tools, handlers, resources = build("offline")
        self.server = Server(tools, handlers, resources)

    def test_discover_and_list_without_initialize(self):
        found = self.server.handle(ask("server/discover"))["result"]
        self.assertEqual((found["resultType"], found["supportedVersions"], found["cacheScope"]), ("complete", ["2026-07-28"], "private"))
        listed = self.server.handle(ask("tools/list"))["result"]
        self.assertGreater(len(listed["tools"]), 40)
        self.assertIn(P + "serverInfo", listed["_meta"])
        self.assertIsInstance(listed["ttlMs"], int)

    def test_a_call_is_complete_and_has_no_cache_hints(self):
        out = self.server.handle(ask("tools/call", {"name": "convert_units", "arguments": {"value": 1, "from_unit": "ft", "to_unit": "m"}}))["result"]
        self.assertEqual((out["resultType"], out["isError"]), ("complete", False))
        self.assertNotIn("ttlMs", out)

    def test_errors_use_the_new_codes(self):
        self.assertEqual(self.server.handle(ask("tools/list", meta={**META, P + "protocolVersion": "1900-01-01"}))["error"]["code"], -32022)
        self.assertEqual(self.server.handle(ask("tools/list", meta={P + "protocolVersion": "2026-07-28"}))["error"]["code"], -32602)
        self.assertEqual(self.server.handle(ask("ping"))["error"]["code"], -32601)
        missing = self.server.handle(ask("resources/read", {"uri": "construction://nope"}))["error"]
        self.assertEqual((missing["code"], missing["data"]), (-32602, {"uri": "construction://nope"}))

    def test_older_clients_are_answered_as_before(self):
        out = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]
        self.assertEqual(set(out), {"tools"})
        self.assertEqual(self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})

    def test_no_array_lacks_items(self):
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "array":
                    self.assertIn("items", node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk([t["inputSchema"] for t in build("max")[0]])


class OverHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tools, handlers, resources = build("offline")
        ready, cls.holder = threading.Event(), {}
        threading.Thread(target=serve_http, args=(Server(tools, handlers, resources),), kwargs={"port": 0, "ready": ready, "holder": cls.holder}, daemon=True).start()
        ready.wait(5)

    @classmethod
    def tearDownClass(cls):
        cls.holder["httpd"].shutdown()

    def post(self, body, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.holder["port"], timeout=5)
        connection.request("POST", "/mcp", json.dumps(body), {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})
        response = connection.getresponse()
        data = json.loads(response.read() or "null")
        connection.close()
        return response.status, data

    def test_headers_must_match_the_body(self):
        call = ask("tools/call", {"name": "convert_units", "arguments": {"value": 1, "from_unit": "ft", "to_unit": "m"}})
        good = {"MCP_Protocol_Version": "2026-07-28", "Mcp_Method": "tools/call", "Mcp_Name": "convert_units"}
        self.assertEqual(self.post(call, **good)[0], 200)
        encoded = "=?base64?" + base64.b64encode(b"convert_units").decode() + "?="
        self.assertEqual(self.post(call, **{**good, "Mcp_Name": encoded})[0], 200)
        for wrong in ({**good, "Mcp_Name": "other"}, {k: v for k, v in good.items() if k != "Mcp_Method"}):
            status, data = self.post(call, **wrong)
            self.assertEqual((status, data["error"]["code"], data["id"]), (400, -32020, 1))

    def test_unknown_method_and_version(self):
        status, data = self.post(ask("nope/nothing"), MCP_Protocol_Version="2026-07-28", Mcp_Method="nope/nothing")
        self.assertEqual((status, data["error"]["code"]), (404, -32601))
        old = ask("tools/list", meta={**META, P + "protocolVersion": "1900-01-01"})
        status, data = self.post(old, MCP_Protocol_Version="1900-01-01", Mcp_Method="tools/list")
        self.assertEqual((status, data["error"]["code"]), (400, -32022))


if __name__ == "__main__":
    unittest.main()
