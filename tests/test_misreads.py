"""Inputs that used to give a wrong answer without saying anything was wrong."""

from __future__ import annotations

import unittest

from test_tools import HANDLERS, Folder

from construction_mcp import money, registers

HEAD = "Item,Description,Scheduled value,Previous,This period,Stored\n"


class PayAppTotals(Folder):
    def read(self, body: str) -> dict:
        return money.read_pay_app(self.put("pay.csv", HEAD + body))

    def test_a_line_with_total_in_its_name_is_still_a_line(self):
        app = self.read("1,Concrete,10000,0,0,0\n2,Total station layout,5000,0,0,0\n3,Steel,20000,0,0,0\n,Total,35000,0,0,0\n")
        self.assertEqual([l["scheduled_value"] for l in app["lines"]], [10000, 5000, 20000])

    def test_subtotals_are_not_lines_and_do_not_end_the_schedule(self):
        for word in ("Subtotal", "Sub-total Div 03", "Division 03 total"):
            app = self.read(f"1,Concrete,10000,0,0,0\n,{word},10000,0,0,0\n3,Steel,20000,0,0,0\n,Grand total,30000,0,0,0\n,Less previous certificates,500,0,0,0\n")
            self.assertEqual([l["scheduled_value"] for l in app["lines"]], [10000, 20000], word)

    def test_schedule_goes_on_below_a_last_subtotal(self):
        app = self.read("1,Concrete,10000,0,0,0\n,Subtotal,10000,0,0,0\nCO1,Added footing,2000,0,0,0\n")
        self.assertEqual(len(app["lines"]), 2)

    def test_every_total_row_is_checked(self):
        self.put("pay.csv", HEAD + "1,Concrete,10000,0,0,0\n,Subtotal,11000,0,0,0\n3,Steel,20000,0,0,0\n,Subtotal,20000,0,0,0\n,Grand total,30000,0,0,0\n")
        out = HANDLERS["pay_app_check_file"]({"path": "pay.csv", "retainage_percent": 10})
        self.assertEqual(out["arithmetic_error_count"], 1, out["arithmetic_errors"])
        self.assertIn("11,000.00", out["arithmetic_errors"][0])


class Amounts(Folder):
    def test_quote_shorthand_is_not_read_as_dollars(self):
        quote = money.read_quote(self.put("q.txt", "Base bid: $1.2M\nAlternate 1: $12.5k\nTotal price $2.4 million\n"))
        self.assertEqual([p["amount"] for p in quote["totals"]], [1200000, 2400000])
        self.assertEqual([p["amount"] for p in quote["alternates"]], [12500])

    def test_bid_cells(self):
        out = money.bid_level({"bids": [{"bidder": "A", "items": {"Frame": "$1.1k", "Cleanup": "No charge"}},
                                        {"bidder": "B", "items": {"Frame": 1000, "Cleanup": 200}}]})
        cells = {row["item"]: row["bids"]["A"] for row in out["table"]}
        self.assertEqual(cells["Frame"]["amount"], 1100)
        self.assertEqual(cells["Cleanup"]["status"], "included elsewhere")


class Registers(Folder):
    def test_incomplete_and_unanswered_are_open(self):
        statuses = ["Incomplete", "Open - with Dunn", "Closed - Dunn", "Not approved", "Awaiting approval / completion", "Unanswered", "Approved"]
        body = "".join(f"{n},x,{s},1/2/2026,1/20/2026\n" for n, s in enumerate(statuses, 1))
        out = registers.log_aging({"path": self.put("log.csv", "No,Subject,Status,Date Initiated,Due\n" + body), "as_of": "2026-03-01"})
        self.assertEqual(sorted(i["number"] for i in out["items"]), ["1", "2", "4", "5", "6"])

    def test_not_received_is_no_waiver(self):
        body = "A,100,1/1/2026,N/A,\nB,100,1/1/2026,Unconditional,Not received\nC,100,1/1/2026,Unconditional,1/5/2026\n"
        out = registers.lien_waiver_check({"path": self.put("w.csv", "Vendor,Amount Paid,Date Paid,Waiver Type,Received\n" + body)})
        self.assertEqual({p["vendor"]: p["issue"] for p in out["problems"]}, {"A": "paid with no waiver", "B": "paid with no waiver"})


if __name__ == "__main__":
    unittest.main()
