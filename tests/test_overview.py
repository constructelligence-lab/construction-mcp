"""The folder-wide check, and the awkward real-world files that used to fail."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import files  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.office import write_xlsx  # noqa: E402
from construction_mcp.protocol import Server, ToolError  # noqa: E402

HANDLERS = build("offline")[1]

# the AIA G703 layout: title rows, then headings over three rows with column letters between them
G703 = [["APPLICATION AND CERTIFICATE FOR PAYMENT"], ["Project: Tower", "", "Application No: 4"], [],
        ["ITEM NO.", "DESCRIPTION OF WORK", "SCHEDULED VALUE", "WORK COMPLETED", "", "MATERIALS PRESENTLY STORED", "TOTAL COMPLETED AND STORED TO DATE", "%", "BALANCE TO FINISH", "RETAINAGE"],
        ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"],
        ["", "", "", "FROM PREVIOUS APPLICATION", "THIS PERIOD", "", "(D+E+F)", "(G/C)", "(C-G)", ""],
        [1, "Mobilization", "$25,000.00", "$25,000.00", "$0.00", "", "$25,000.00", "100%", "$0.00", "$2,500.00"],
        [2, "Concrete", "$180,000.00", "$30,000.00", "$75,000.00", "", "$105,000.00", "58%", "$75,000.00", "$10,500.00"],
        ["", "GRAND TOTALS", "$205,000.00", "$55,000.00", "$75,000.00", "", "$130,000.00", "63%", "$75,000.00", "$13,000.00"]]


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "project"
        self.dir.mkdir()
        files.configure([str(self.dir)])
        self.addCleanup(files.configure, [])


class AwkwardFiles(Folder):
    def test_three_row_g703_headings(self):
        (self.dir / "g703.xlsx").write_bytes(write_xlsx({"G703": G703}))
        out = HANDLERS["pay_app_check_file"]({"path": "g703.xlsx"})
        self.assertEqual((out["line_count"], out["retainage_percent_used"], out["arithmetic_errors"]), (2, 10.0, []))
        self.assertEqual(out["summary"]["total_completed_and_stored_to_date"], 130000.0)

    def test_logs_with_other_headings_and_without_a_date_opened(self):
        (self.dir / "a.csv").write_text("ID,Title,Status,Assigned To,Created On,Required By\nRFI-7,Door,In review,Maria,15/03/2026,22/03/2026\n")
        self.assertEqual(HANDLERS["log_aging"]({"path": "a.csv", "as_of": "2026-04-15"})["overdue"], 1)
        (self.dir / "b.csv").write_text("Number;Subject;Status;Due date\n1;Roof;Open;01.03.2026\n")
        out = HANDLERS["log_aging"]({"path": "b.csv", "as_of": "2026-04-15", "date_order": "dmy"})
        self.assertEqual((out["overdue"], out["items"][0]["age_days"], out["items"][0]["days_late"]), (1, None, 45))

    def test_nic_means_excluded(self):
        out = HANDLERS["bid_level"]({"bids": [{"bidder": "A", "items": {"x": 10, "y": 5}}, {"bidder": "B", "items": {"x": 9, "y": "NIC"}}]})
        self.assertIn("excluded", str(out["ranking"]))

    def test_errors_say_what_to_do(self):
        (self.dir / "spec.txt").write_text("a")
        (self.dir / "plan.mpp").write_bytes(b"x")
        with self.assertRaisesRegex(ToolError, "Did you mean 'spec.txt'"):
            HANDLERS["read_document"]({"path": "specs.txt"})
        with self.assertRaisesRegex(ToolError, "Save As > XML"):
            HANDLERS["schedule_check"]({"path": "plan.mpp"})


class Honesty(Folder):
    def test_typed_totals_are_named_as_stale(self):
        (self.dir / "g703.xlsx").write_bytes(write_xlsx({"G703": G703}))
        out = build("max")[1]["pay_app_fill_template"]({"path": "g703.xlsx", "out_path": "next.xlsx", "updates": [{"item": "2", "this_period": 20000}]})
        self.assertIn("G8", out["typed_cells_not_updated"])
        self.assertIn("D9", out["typed_cells_not_updated"])
        self.assertIn("WARNING", out["note"])

    def test_a_misspelled_argument_is_refused(self):
        tools, handlers, _ = build("max")
        reply = Server(tools, handlers).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "pay_app_fill_template", "arguments": {"path": "a", "out_path": "b", "progress": []}}})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("'progress'", reply["result"]["content"][0]["text"])


class Overview(Folder):
    def test_the_sample_project(self):
        shutil.copytree(ROOT / "examples", self.dir, dirs_exist_ok=True)
        out = HANDLERS["project_overview"]({"as_of": "2026-04-15"})
        text = " | ".join(f"{f['urgency']} {f['area']}: {f['finding']}" for f in out["findings"])
        for expected in ("finish slipped 10 working days", "previous does not carry forward", "over the scheduled value", "3 of 3 open items overdue",
                         "Birch Drywall: General liability expired 2026-03-01", "paid with no waiver", "clause 7.2: 5 days"):
            self.assertIn(expected, text)
        self.assertEqual([f["urgency"] for f in out["findings"]], sorted((f["urgency"] for f in out["findings"]), key=["now", "soon", "check"].index))
        self.assertEqual(out["could_not_read"], [])
        self.assertIn("bids-drywall.csv", out["not_checked"])

    def test_unreadable_files_are_reported_not_hidden(self):
        (self.dir / "bad.xer").write_text("ERMHDR\t19\n")
        (self.dir / "rfi log.csv").write_text("a,b\n1,2\n")
        out = HANDLERS["project_overview"]({})
        self.assertEqual(sorted(f["file"] for f in out["could_not_read"]), ["bad.xer", "rfi log.csv"])
        self.assertEqual(out["findings"], [])


if __name__ == "__main__":
    unittest.main()
