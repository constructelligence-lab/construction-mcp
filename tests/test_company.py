"""Company policy, the audit log, masking, and the two cost reports."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_tools import HANDLERS, Folder

from construction_mcp import audit, files, policy, redact
from construction_mcp.catalog import build
from construction_mcp.protocol import Server, ToolError


def call(server, name, **arguments):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return server.handle(message)["result"]


class Policy(Folder):
    def setUp(self):
        super().setUp()
        self.addCleanup(files.restrict)

    def test_blocked_files_are_not_listed_or_opened(self):
        self.put("Payroll-2026.csv", "a,b\n")
        self.put("ok.csv", "a,b\n")
        (self.dir / "HR").mkdir()
        self.put("HR/review.txt", "x")
        files.restrict(blocked_files=["*payroll*", "hr"])
        listed = [Path(f["path"]).name for f in files.list_files({})["files"]]
        self.assertEqual(listed, ["ok.csv"])
        for name in ("Payroll-2026.csv", "HR/review.txt"):
            with self.assertRaises(ToolError):
                files.read_text(name)

    def test_choosing_the_blocked_folder_itself_does_not_get_round_it(self):
        (self.dir / "HR").mkdir()
        self.put("HR/review.txt", "x")
        files.restrict(blocked_files=["HR"])
        files.configure([str(self.dir / "HR")])
        with self.assertRaises(ToolError):
            files.read_text("review.txt")

    def test_folders_outside_the_allowed_ones_are_refused(self):
        files.restrict(allowed_folders=[str(self.dir / "jobs")])
        self.assertEqual(files.configure([str(self.dir)]), [])
        files.restrict(allowed_folders=[])
        self.assertEqual(files.configure([str(self.dir)]), [])

    def test_a_machine_policy_wins_and_a_bad_one_stops_everything(self):
        machine = self.dir / "machine.json"
        other = self.dir / "mine.json"
        machine.write_text('{"allow_max_edition": false}')
        other.write_text("{}")
        with mock.patch.object(policy, "machine_file", lambda: machine):
            self.assertEqual(policy.load(str(other))[0], {"allow_max_edition": False})
            for bad in ('{"block_files": []}', '{"redact": ["names"]}', '{"allowed_folders": "x"}', "not json"):
                machine.write_text(bad)
                with self.assertRaises(ValueError, msg=bad):
                    policy.load()

    def test_disabled_tools_and_connections(self):
        names = {t["name"] for t in build("max", rules={"allowed_connections": [], "disabled_tools": ["bid_level"]})[0]}
        self.assertFalse(names & {"bid_level", "procore_list", "autodesk_get", "api_list"})
        self.assertIn("connection_status", names)
        self.assertNotIn("view_page", {t["name"] for t in build("offline", rules={"redact": ["ssn"]})[0]})


class Audit(Folder):
    def test_each_call_is_recorded_with_the_files_it_opened_and_edits_show(self):
        self.put("co.csv", "CO #,Status,Amount\n1,Approved,100\n")
        with tempfile.TemporaryDirectory() as logs:
            log = audit.Log(logs + "/audit.jsonl", "test")
            tools, handlers, _ = build("offline")
            server = Server(tools, handlers, log=log)
            call(server, "change_order_log_check", path="co.csv")
            call(server, "change_order_log_check", path="missing.csv")
            entries = [json.loads(line) for line in log.path.read_text().splitlines()]
            self.assertEqual([e["outcome"] for e in entries], ["ok", "error"])
            self.assertTrue(entries[0]["opened"][0].endswith("co.csv"))
            self.assertNotIn("Approved", log.path.read_text())
            self.assertTrue(audit.verify(str(log.path))[0])
            text = log.path.read_text()
            log.path.write_text(text.replace('"outcome": "ok"', '"outcome": "error"'))
            self.assertFalse(audit.verify(str(log.path))[0])
            log.path.write_text(text.splitlines(True)[1])
            self.assertFalse(audit.verify(str(log.path))[0])

    def test_nothing_runs_when_the_log_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as logs:
            log = audit.Log(logs + "/audit.jsonl", "test")
            log.path.unlink()
            log.path.mkdir()
            tools, handlers, _ = build("offline")
            out = call(Server(tools, handlers, log=log), "define_term", term="retainage")
            self.assertTrue(out["isError"])
            self.assertIn("audit log", out["content"][0]["text"])


class Masking(Folder):
    def test_personal_details_are_masked_and_amounts_and_dates_are_not(self):
        kinds = policy.REDACTIONS
        text = "jo@acme.com, (555) 201-3344, +353 87 123 4567, SSN 123-45-6789, account no: 0012345678, GB82 WEST 1234 5698 7654 32, 4111 1111 1111 1111"
        masked = redact.text(text, kinds)
        for secret in ("jo@acme", "201-3344", "123 4567", "6789", "0012345678", "WEST", "4111"):
            self.assertNotIn(secret, masked)
        plain = "Paid $1,250,000.00 on 2026-03-12 for CO 014, section 03 30 00, drawing A-101, 12,500 SF"
        self.assertEqual(redact.text(plain, kinds), plain)

    def test_tool_results_are_masked(self):
        self.put("n.txt", "Call jo@acme.com about the slab.")
        tools, handlers, _ = build("offline", rules={"redact": ["email"]})
        out = call(Server(tools, handlers, masked=["email"]), "read_document", path="n.txt")
        self.assertNotIn("jo@acme.com", json.dumps(out))
        self.assertIn("[email removed]", json.dumps(out))


class CostReports(Folder):
    def test_change_order_log(self):
        self.put("co.csv", 'CO #,Description,Date submitted,Status,Amount\n1,Footing,2026-03-01,Approved,"$ 10,000.00"\n'
                           '2,Credit,2026-03-02,Pending approval,"$ (2,000.00)"\n3,Roof,2026-03-03,Not approved,TBD\n4,Door,2026-03-04,Rejected,500\n,Total,,,8500\n')
        out = HANDLERS["change_order_log_check"]({"path": "co.csv", "as_of": "2026-04-01"})
        self.assertEqual((out["approved"]["amount"], out["pending"]["count"], out["pending"]["amount"], out["declined"]["count"]), (10000, 2, -2000, 1))
        self.assertEqual(out["oldest_pending"][0]["number"], "2")
        self.assertEqual(len(out["unread_amounts"]), 1)

    def test_job_cost(self):
        self.put("c.csv", "Cost code,Description,Original budget,Revised budget,Committed,Actual to date,Budget variance,Percent complete\n"
                          "03,Concrete,90000,100000,120000,50000,-20000,50%\n05,Steel,50000,50000,0,45000,5000,0.4\n99,Extra,0,0,0,700,0,\n,Total,140000,150000,120000,95700,,\n")
        out = HANDLERS["job_cost_check"]({"path": "c.csv"})
        self.assertEqual((out["over_budget_count"], out["over_budget_amount"], out["cost_with_no_budget_amount"]), (1, 20000, 700))
        self.assertEqual([a["line"] for a in out["spent_ahead_of_progress"]], ["05 Steel"])
        self.assertEqual(out["totals"]["budget"], 150000)

    def test_the_overview_finds_both(self):
        self.put("change order log.csv", "CO #,Status,Amount\n1,Pending,5000\n")
        self.put("job cost report.csv", "Cost code,Budget,Actual\n03,100,900\n")
        out = HANDLERS["project_overview"]({})
        self.assertEqual({f["area"] for f in out["findings"]}, {"change orders", "job cost"}, out)
        self.assertEqual(out["headline"], {"pending_change_orders": 5000, "over_budget": 800})


if __name__ == "__main__":
    unittest.main()
