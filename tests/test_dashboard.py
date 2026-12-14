"""The in-chat view and the saved report."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from construction_mcp import dashboard, files  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.protocol import Server  # noqa: E402


class View(unittest.TestCase):
    def test_the_overview_tool_points_at_a_view_the_server_serves(self):
        tools, handlers, resources = build("offline")
        tool = next(t for t in tools if t["name"] == "project_overview")
        server = Server(tools, handlers, resources)
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": tool["_meta"]["ui"]["resourceUri"]}})
        content = reply["result"]["contents"][0]
        self.assertEqual(content["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("ui/initialize", content["text"])
        self.assertNotIn("innerHTML", content["text"], "file contents must never be parsed as HTML")

    def test_text_from_a_file_cannot_close_the_script(self):
        page = dashboard.page({"findings": [{"finding": "</script><img src=x onerror=alert(1)>"}]})
        self.assertNotIn("</script><img", page)

    def test_sample_project_totals_and_report(self):
        files.configure([str(ROOT / "examples")])
        self.addCleanup(files.configure, [])
        _, handlers, _ = build("offline")
        headline = handlers["project_overview"]({"as_of": "2026-04-15"})["headline"]
        self.assertEqual(headline, {"paid_without_waiver": 37000, "billed_over_value": 30000, "previous_not_supported": 15000,
                                    "finish_slip_working_days": 10, "overdue_items": 3, "expired_policies": 1})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.html"
            out.write_text("mine")
            done = subprocess.run([sys.executable, "server.py", "--report", "examples", "--as-of", "2026-04-15", "--out", str(out)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(out.read_text(), "mine", "an existing file is never replaced")
            self.assertIn("Cole & Co", (Path(tmp) / "report-2.html").read_text(encoding="utf-8"))

    def test_both_bundles_carry_the_view(self):
        import build_bundles

        with tempfile.TemporaryDirectory() as tmp:
            for edition in ("offline", "max"):
                with zipfile.ZipFile(build_bundles.make(edition, Path(tmp))) as z:
                    self.assertIn("construction_mcp/dashboard.html", z.namelist())


if __name__ == "__main__":
    unittest.main()
