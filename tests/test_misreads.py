"""Inputs that used to give a wrong answer without saying anything was wrong."""

from __future__ import annotations

import unittest

from test_tools import HANDLERS, Folder

from construction_mcp import money, office, registers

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


class Wording(Folder):
    def periods(self, sentence: str) -> list:
        out = HANDLERS["contract_notices"]({"path": self.put("c.txt", f"9.1 The Contractor shall {sentence}.\n")})
        return [(p["number"], p["unit"]) for c in out["clauses"] for p in c["periods"]]

    def test_notice_periods_however_they_are_written(self):
        for sentence, expected in (
            ("act within 14-day period after notice", 14), ("give a seven-day written notice", 7),
            ("respond within thirty (30) consecutive days", 30), ("notify within twenty one days", 21),
            ("claim within one hundred and twenty (120) days", 120), ("pay no later than the fifth (5th) day of the month", 5),
        ):
            self.assertEqual(self.periods(sentence), [(expected, "days")], sentence)

    def test_submittal_headings_in_title_case(self):
        for head in ("1.3 Submittals", "1.3 SUBMITTALS:", "1.3   Action Submittals"):
            spec = f"SECTION 03 30 00 - CONCRETE\n{head}\nA. Product Data: each mix.\nB. Samples of finish.\n1.4 QUALITY ASSURANCE\nA. Installer.\n"
            self.assertEqual(HANDLERS["submittal_register"]({"path": self.put("s.txt", spec)})["count"], 2, head)


class Numbers(Folder):
    def test_decimal_commas(self):
        for written, value in (("1234,50", 1234.5), ("1.234,50", 1234.5), ("1,000", 1000), ("1,234.50", 1234.5), ("12 500,00", 12500)):
            self.assertEqual(office.number(written), value, written)

    def test_date_styles(self):
        for written in ("2026/03/04", "March 4 2026", "4 March, 2026", "Wed 3/4/26"):
            self.assertEqual(str(registers.parse_date(written)), "2026-03-04", written)

    def test_item_numbers_that_restart(self):
        self.put("o.csv", HEAD + "1,Concrete,1000,0,500,0\n1,Change: footing,200,0,100,0\n")
        self.put("n.csv", HEAD + "1,Concrete,1000,500,0,0\n1,Change: footing,200,100,0,0\n")
        self.assertEqual(HANDLERS["pay_app_compare"]({"previous_path": "o.csv", "current_path": "n.csv"})["problems"], [])
