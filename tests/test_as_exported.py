"""Cells written the way Excel, ledgers and site registers write them."""

from __future__ import annotations

import unittest
from datetime import date

from test_tools import HANDLERS, Folder

from construction_mcp import office, registers


class Signs(unittest.TestCase):
    def test_a_negative_stays_negative(self):
        for text in ("$(1,250.00)", "$ (1,250.00)", "($1,250.00)", "USD (1,250.00)", "-$1,250", "1,250.00-", "C$(1,250)"):
            self.assertEqual(office.number(text), -1250, text)

    def test_accounting_zero_and_things_that_are_not_numbers(self):
        self.assertEqual(office.number("$ -"), 0)
        for text in ("-", "(1,250", "N/A", "12-03", "1,250 CR"):
            self.assertIsNone(office.number(text), text)


class Dates(unittest.TestCase):
    def test_written_dates(self):
        for text in ("Sept 3 2026", "3rd September 2026", "Sep 3rd, 2026", "2026.09.03"):
            self.assertEqual(registers.parse_date(text), date(2026, 9, 3), text)


class Registers(Folder):
    def test_a_column_for_each_form_of_waiver(self):
        self.put("w.csv", "Vendor,Payment date,Amount paid,Conditional waiver,Unconditional waiver\n"
                          "Ace,3/1/2026,100,Yes,Pending\nBolt,3/1/2026,200,Yes,Yes\nCore,3/1/2026,300,,\nDeck,3/1/2026,400,N/A,3/5/2026\n")
        out = HANDLERS["lien_waiver_check"]({"path": "w.csv"})
        self.assertEqual({p["vendor"]: p["issue"] for p in out["problems"]},
                         {"Ace": "paid, but only a conditional waiver on file", "Core": "paid with no waiver"})
        self.assertEqual(out["paid_without_unconditional_waiver"], 400)

    def test_insurance_marked_expired_is_not_just_undated(self):
        self.put("i.csv", "Subcontractor,GL Expiry\nAce,EXPIRED\nBolt,Sept 3 2025\nCore,TBD\n")
        out = HANDLERS["compliance_expiry"]({"path": "i.csv", "as_of": "2026-04-01"})
        self.assertEqual((out["expired_count"], out["no_date_count"]), (2, 1))

    def test_responded_is_closed_and_not_responded_is_open(self):
        self.put("r.csv", "RFI #,Date Submitted,Status\n1,2026-03-01,Responded\n2,2026-03-01,Not responded\n")
        out = HANDLERS["log_aging"]({"path": "r.csv", "as_of": "2026-04-01"})
        self.assertEqual([i["number"] for i in out["items"]], ["2"])


class PayApp(Folder):
    def test_an_unreadable_amount_is_reported_not_silently_zero(self):
        self.put("p.csv", "Item,Description,Scheduled value,Previous,This period,Stored\n"
                          "1,Concrete,10000,0,TBD,-\n2,Steel,see CO 4,0,0,0\n3,Roof,5000,1000,\"$ (500.00)\",0\n")
        out = HANDLERS["pay_app_check_file"]({"path": "p.csv", "retainage_percent": 10})
        text = "\n".join(out["arithmetic_errors"])
        self.assertIn("this period reads 'TBD'", text)
        self.assertIn("scheduled value reads 'see CO 4'", text)
        self.assertEqual(out["arithmetic_error_count"], 2, text)


if __name__ == "__main__":
    unittest.main()
