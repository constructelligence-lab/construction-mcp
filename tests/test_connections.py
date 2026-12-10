"""Other APIs and company kits, and the limits around them. No request here leaves the computer."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_bundles  # noqa: E402
from construction_mcp import connections, connectors, files, kit  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.protocol import ToolError  # noqa: E402

KIT = ROOT / "company-kit-example"
ENV = {"FIELD_APP_KEY": "KEY-123456", "MS_TENANT_ID": "tenant", "MS_CLIENT_ID": "cid", "MS_CLIENT_SECRET": "MS-SECRET",
       "SMARTSHEET_TOKEN": "SHEET-TOKEN", "BOX_CLIENT_ID": "", "ASANA_TOKEN": ""}


class Fake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve() / "project"
        self.dir.mkdir()
        files.configure([str(self.dir)])
        self.addCleanup(files.configure, [])
        self.sent, self.replies = [], []
        for patch in (mock.patch.object(connectors, "_open", self.fake), mock.patch.dict(os.environ, ENV)):
            patch.start()
            self.addCleanup(patch.stop)
        _, self.tools, _ = build("max", kit.load(str(KIT), "max"))
        self.addCleanup(build, "max", dict(kit.EMPTY))
        self.addCleanup(connections.use, None)

    def fake(self, request, limit=0):
        self.sent.append(request)
        if request.get_method() == "POST":
            return 200, {}, json.dumps({"access_token": "ACCESS-TOKEN", "expires_in": 3600}).encode()
        status, headers, body = self.replies.pop(0)
        return status, headers, body if isinstance(body, bytes) else json.dumps(body).encode()


class Connections(Fake):
    def test_a_companys_own_api_pages_and_saves_a_csv(self):
        self.replies = [(200, {}, {"data": [{"id": n, "who": {"name": "=HYPERLINK(1)"}} for n in range(100)]}), (200, {}, {"data": [{"id": 100}]})]
        out = self.tools["api_list"]({"connection": "field_app", "resource": "timesheets", "params": {"job_id": "26-014"}, "limit": 500, "save_as": "times"})
        self.assertEqual(out["count"], 101)
        self.assertEqual(self.sent[0].full_url, "https://api.example.com/v1/jobs/26-014/timesheets?per_page=100&page=1")
        self.assertEqual(self.sent[0].get_header("X-api-key"), "KEY-123456")
        saved = Path(out["saved_to"]).read_text(encoding="utf-8-sig")
        self.assertTrue(saved.startswith("id,who.name"))
        self.assertIn("'=HYPERLINK(1)", saved)

    def test_sign_in_then_download_without_passing_credentials_to_the_storage_host(self):
        self.replies = [(302, {"location": "https://storage.example/file?sig=1"}, b""), (200, {}, b"%PDF-1.4")]
        out = self.tools["api_download"]({"connection": "microsoft365", "params": {"drive_id": "b!abc", "item_id": "9"}, "save_as": "spec.pdf"})
        self.assertEqual(Path(out["saved_to"]).read_bytes(), b"%PDF-1.4")
        token, first, second = self.sent
        self.assertEqual(token.full_url, "https://login.microsoftonline.com/tenant/oauth2/v2.0/token")
        self.assertEqual(first.get_header("Authorization"), "Bearer ACCESS-TOKEN")
        self.assertIsNone(second.get_header("Authorization"))

    def test_smartsheet_cells_get_their_column_names(self):
        self.replies = [(200, {}, {"columns": [{"id": 1, "title": "Task"}], "rows": [{"cells": [{"columnId": 1, "value": "Pour"}]}]})]
        out = self.tools["api_list"]({"connection": "smartsheet", "resource": "rows", "params": {"sheet_id": "5"}})
        self.assertEqual(out["items"], [{"Task": "Pour"}])

    def test_the_assistant_cannot_change_where_requests_go(self):
        for tool, args in (("api_get", {"connection": "field_app", "path": "https://evil.example/"}), ("api_get", {"connection": "field_app", "path": "/admin"}),
                           ("api_get", {"connection": "field_app", "path": "/jobs/../admin"}), ("api_get", {"connection": "field_app", "path": "/jobsx"}),
                           ("api_list", {"connection": "field_app", "resource": "timesheets", "params": {"job_id": "../.."}}),
                           ("api_list", {"connection": "microsoft365", "resource": "libraries", "params": {"site_id": "a?x=1"}}),
                           ("api_download", {"connection": "field_app", "params": {"document_id": "1"}, "save_as": "run.sh"}),
                           ("api_download", {"connection": "field_app", "params": {"document_id": "1"}, "save_as": "../out.pdf"}),
                           ("api_list", {"connection": "asana", "resource": "projects"})):
            with self.assertRaises(ToolError, msg=args):
                self.tools[tool](args)
        self.assertEqual(self.sent, [])

    def test_a_next_page_on_another_host_and_an_insecure_redirect_are_refused(self):
        self.replies = [(200, {}, {"value": [1], "@odata.nextLink": "https://evil.example/more"})]
        with self.assertRaisesRegex(ToolError, "another host"):
            self.tools["api_list"]({"connection": "microsoft365", "resource": "sites"})
        self.replies = [(302, {"location": "http://storage.example/file"}, b"")]
        with self.assertRaisesRegex(ToolError, "not https"):
            self.tools["api_download"]({"connection": "field_app", "params": {"document_id": "1"}, "save_as": "a.pdf"})

    def test_secrets_never_come_back(self):
        self.replies = [(200, {}, {"result": "your key is KEY-123456"})]
        self.assertNotIn("KEY-123456", json.dumps(self.tools["api_get"]({"connection": "field_app", "path": "/jobs"})))
        status = json.dumps(self.tools["connection_status"]({}))
        for secret in ("KEY-123456", "MS-SECRET", "SHEET-TOKEN"):
            self.assertNotIn(secret, status)
        self.assertIn('"job_id"', status)

    def test_bad_definitions_are_refused(self):
        for spec in ({"base_url": "https://a.example", "auth": {"type": "bearer", "token": "abc"}},
                     {"base_url": "https://a.example", "auth": {"type": "bearer", "token_env": "sk-live-abc"}},
                     {"base_url": "https://a.example", "auth": {"type": "magic"}}):
            with self.assertRaises(ValueError):
                connections.validate("x", spec)
        connections.use({"plain": {"base_url": "http://a.example", "resources": {"r": {"path": "/r"}}}})
        with self.assertRaisesRegex(ToolError, "https"):
            self.tools["api_list"]({"connection": "plain", "resource": "r"})


class Kits(Fake):
    def test_the_example_kit_adds_rules_prompts_tools_and_tables(self):
        loaded = kit.load(str(KIT), "max")
        tools, handlers, _ = build("max", loaded)
        self.assertEqual(handlers["check_job_number"]({"job_number": "26-014"})["year"], 2026)
        self.assertIn("5%", loaded["instructions"])
        self.assertIn("for Tower", loaded["prompts"][0]["render"]({"project": "Tower"}))
        self.assertIn("used_company_data", handlers["waste_factor"]({"material": "concrete"}))
        _, off, _ = build("offline", kit.load(str(KIT), "offline"))
        self.assertNotIn("check_job_number", off)
        _, fewer, _ = build("max", {**loaded, "disable": ["procore_get"]})
        self.assertNotIn("procore_get", fewer)

    def test_a_kit_inside_a_project_folder_is_refused(self):
        (self.dir / "kit").mkdir()
        with self.assertRaisesRegex(ValueError, "outside the project folders"):
            kit.load(str(self.dir / "kit"), "max")

    def test_the_server_starts_with_a_kit(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "id": 2, "method": "prompts/get", "params": {"name": "weekly_owner_report", "arguments": {"project": "Tower"}}}]
        proc = subprocess.run([sys.executable, str(ROOT / "server.py"), "--edition", "max", "--company", str(KIT)], input="".join(json.dumps(x) + "\n" for x in lines), capture_output=True, text=True, timeout=30)
        first, second = (json.loads(x) for x in proc.stdout.splitlines())
        self.assertIn("House rules from Example Builders", first["result"]["instructions"])
        self.assertIn("Tower", second["result"]["messages"][0]["content"]["text"])

    def test_bundles_pack_the_kit_and_keep_network_code_out_of_offline(self):
        files.configure([])
        with tempfile.TemporaryDirectory() as out:
            offline = zipfile.ZipFile(build_bundles.make("offline", Path(out), KIT)).namelist()
            full = zipfile.ZipFile(build_bundles.make("max", Path(out), KIT))
            self.assertFalse([n for n in offline if n.endswith(("connectors.py", "connections.py", "presets.json", "connections.json", "job_number.py"))])
            self.assertIn("company/company.json", offline)
            for name in ("company/connections.json", "company/tools/job_number.py", "construction_mcp/presets.json"):
                self.assertIn(name, full.namelist())
            manifest = json.loads(full.read("manifest.json"))
            self.assertTrue(manifest["user_config"]["field_app_key"]["sensitive"])
            self.assertIn("--company", manifest["server"]["mcp_config"]["args"])


if __name__ == "__main__":
    unittest.main()
