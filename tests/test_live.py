"""The network code against a real HTTP server on this computer that behaves the way live services do."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import connections, connectors, files  # noqa: E402
from construction_mcp.protocol import ToolError  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.signins += 1
        self.reply(200, {"access_token": f"token-{self.server.signins}", "expires_in": 3600})

    def do_GET(self):
        path = self.path.split("?")[0]
        self.server.seen.append(path)
        script = self.server.script.get(path)
        self.reply(*(script.pop(0) if script else (404, {"error": {"message": "no such thing"}})))


class Live(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.script, self.server.seen, self.server.signins = {}, [], 0
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.waits = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "project"
        self.dir.mkdir()
        files.configure([str(self.dir)])
        self.addCleanup(files.configure, [])
        for patch in (mock.patch.object(connectors, "_sleep", self.waits.append), mock.patch.dict(os.environ, {"T_ID": "id", "T_SECRET": "very-secret", "NO_PROXY": "127.0.0.1"})):
            patch.start()
            self.addCleanup(patch.stop)
        self.spec = {
            "base_url": self.url,
            "auth": {"type": "oauth2", "token_url": self.url + "/token", "client_id_env": "T_ID", "client_secret_env": "T_SECRET"},
            "items": "data",
            "resources": {"jobs": {"path": "/jobs", "paging": {"type": "page", "param": "page", "size_param": "per_page", "size": 100, "total": "total"}}},
            "download": "/files/{file_id}",
            "export": {"when": "fileNotDownloadable", "path": "/files/{file_id}/export", "types": {".xlsx": "sheet/type"}},
        }
        connections.use({"site": self.spec})
        self.addCleanup(connections.use, None)

    def jobs(self, **more):
        return connections.api_list({"connection": "site", "resource": "jobs", **more})

    def test_a_busy_service_is_waited_for(self):
        self.server.script["/jobs"] = [(429, {}, [("Retry-After", "2")]), (503, {}), (200, {"data": [1], "total": 1})]
        self.assertEqual(self.jobs()["items"], [1])
        self.assertEqual(self.waits, [2.0, 3.0])

    def test_a_long_wait_is_reported_instead(self):
        self.server.script["/jobs"] = [(429, {}, [("Retry-After", "600")])]
        with self.assertRaisesRegex(ToolError, "try again in about 601 seconds"):
            self.jobs()
        self.assertEqual(self.waits, [])

    def test_a_token_that_stops_working_is_renewed_once(self):
        ok = (200, {"data": [1], "total": 1})
        self.server.script["/jobs"] = [ok, (401, {}), ok]
        self.jobs()
        self.jobs()
        self.assertEqual(self.server.signins, 2)

    def test_the_services_own_explanation_is_passed_on_without_secrets(self):
        self.server.script["/jobs"] = [(403, {"error_description": "App very-secret lacks Sites.Read.All"})]
        with self.assertRaises(ToolError) as caught:
            self.jobs()
        self.assertIn("lacks Sites.Read.All", str(caught.exception))
        self.assertNotIn("very-secret", str(caught.exception))

    def test_small_pages_do_not_cut_the_list_short_and_a_failure_keeps_what_was_read(self):
        page = lambda a, b: (200, {"data": list(range(a, b)), "total": 150})
        self.server.script["/jobs"] = [page(0, 50), page(50, 100), page(100, 150)]
        self.assertEqual(self.jobs(limit=500)["count"], 150)
        self.server.script["/jobs"] = [page(0, 50), (500, {"message": "boom"})]
        out = self.jobs(limit=500)
        self.assertEqual((out["count"], out["more_available"]), (50, True))
        self.assertIn("boom", out["stopped_early"])

    def test_an_online_document_is_exported(self):
        refusal = (403, {"error": {"errors": [{"reason": "fileNotDownloadable"}]}})
        self.server.script.update({"/files/9": [refusal], "/files/9/export": [(200, b"PK-sheet")]})
        out = connections.api_download({"connection": "site", "params": {"file_id": "9"}, "save_as": "log.xlsx"})
        self.assertEqual(Path(out["saved_to"]).read_bytes(), b"PK-sheet")

    def test_check_says_what_works_and_what_does_not(self):
        self.server.script["/jobs"] = [(200, {"data": [1], "total": 1})]
        self.assertEqual(connections.try_out("site", connections.registry()["site"]), {"ok": True, "read": "jobs", "found": 1})
        self.server.script["/jobs"] = [(403, {"message": "not allowed here"})]
        tried = connections.try_out("site", connections.registry()["site"])
        self.assertFalse(tried["ok"])
        self.assertIn("not allowed here", tried["error"])


class CheckCommand(unittest.TestCase):
    def test_with_nothing_set_up_it_says_so_and_succeeds(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PROCORE_", "APS_", "MS_", "GOOGLE_", "BOX_", "SMARTSHEET_", "COMPANYCAM_", "ASANA_", "JIRA_"))}
        done = subprocess.run([sys.executable, "server.py", "--check"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Nothing is set up yet", done.stdout)


if __name__ == "__main__":
    unittest.main()
