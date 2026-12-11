"""Big jobs: nothing refused for being ordinary-sized, nothing dropped in silence, no answer that swamps a chat."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import files, office  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.protocol import ToolError  # noqa: E402
from construction_mcp.schedule import _date  # noqa: E402

HANDLERS = build("offline")[1]
HEAD = ["Item", "Description of work", "Scheduled value", "From previous application", "This period", "Materials stored", "Total completed and stored", "Retainage"]


class Scale(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        files.configure([str(self.dir)])
        self.addCleanup(files.configure, [])

    def run_tool(self, name, **args):
        out = HANDLERS[name](args)
        self.assertLess(len(json.dumps(out, indent=2, default=str)), 60_000, name)
        return out

    def test_a_long_pay_app_is_checked_in_full_and_summarised(self):
        for n in (1, 2):
            rows = [HEAD] + [[i, f"Line {i}", 1000, 500 if n == 2 else 0, 500, 0, 500 * n, 50 * n] for i in range(1500)]
            rows[-1][2] = 100  # one over-billed line, at the very end
            (self.dir / f"pay-{n}.xlsx").write_bytes(office.write_xlsx({"SOV": rows}))
        out = self.run_tool("pay_app_check_file", path="pay-2.xlsx")
        self.assertEqual((out["line_count"], out["lines_not_shown"], out["lines"][0]["description"]), (1500, 1440, "1499 Line 1499"))
        self.assertEqual(out["summary"]["total_completed_and_stored_to_date"], 1500000.0)
        (self.dir / "pay-2.xlsx").write_bytes(office.write_xlsx({"SOV": [HEAD] + [[i, f"Line {i}", 1000, 900, 0, 0, 900, 90] for i in range(1500)]}))
        diff = self.run_tool("pay_app_compare", previous_path="pay-1.xlsx", current_path="pay-2.xlsx")
        self.assertEqual((diff["problem_count"], len(diff["problems"])), (1501, 60))  # every line, plus one changed value
        text = " | ".join(f["finding"] for f in self.run_tool("project_overview")["findings"])
        self.assertIn("and 1491 more problems", text)

    def test_long_registers_are_counted_and_paged(self):
        (self.dir / "insurance.csv").write_text("Vendor,GL expiry\n" + "".join(f"Vendor {i},2026-01-01\n" for i in range(900)))
        self.assertEqual(self.run_tool("compliance_expiry", path="insurance.csv", as_of="2026-06-01")["expired_count"], 900)
        (self.dir / "contract.txt").write_text("".join(f"{i}.1 Give notice within {i % 20 + 1} days or the claim is waived.\n" for i in range(1, 251)))
        first = self.run_tool("contract_notices", path="contract.txt")
        last = self.run_tool("contract_notices", path="contract.txt", offset=200)
        self.assertEqual((first["count"], len(first["clauses"]), first["next_offset"], len(last["clauses"]), last["next_offset"]), (250, 100, 100, 50, None))

    def test_rows_past_the_limit_are_never_dropped_quietly(self):
        (self.dir / "rfi.csv").write_text("Number,Due date\n" + "1,2026-01-01\n" * (office.MAX_ROWS + 5))
        with self.assertRaisesRegex(ToolError, "more than 20,000 rows"):
            HANDLERS["log_aging"]({"path": "rfi.csv"})
        (self.dir / "rfi.csv").write_text("Number,Due date\n1,2026-01-01\n" + ",\n" * (office.MAX_ROWS + 5))
        self.assertEqual(HANDLERS["log_aging"]({"path": "rfi.csv"})["open"], 1)

    def test_schedule_dates(self):
        for text in ("2026-03-02", "2026-03-02 08:00", "2026-03-02T08:00:00", " 2026-3-2"):
            self.assertEqual(_date(text).isoformat(), "2026-03-02", text)
        for text in ("", None, "2026-13-01", "02/03/2026", "2026-03-021"):
            self.assertIsNone(_date(text), text)


if __name__ == "__main__":
    unittest.main()
