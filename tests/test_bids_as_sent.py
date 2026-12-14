import os
import tempfile
import unittest

from construction_mcp import files
from construction_mcp.catalog import build

SHEET = """Scope item,Apex,Birch,Budget
Framing,45000,42000,44000
Drywall hang,38000,Incl.,37000
Taping,12000,NIC,12000
Scaffold,w/ hang,3000,
Total station layout,500,500,
Alternate 1 - Level 5,6000,5500,
Subtotal,95500,45500,
Tax,7600,3640,
TOTAL BID,103100,49140,
Bond included?,Yes,No,
Lead time (weeks),6,8,
"""


class BidsAsSent(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        files.configure([self.folder])
        self.addCleanup(files.configure, [])
        self.call = build("offline")[1]

    def write(self, name, text):
        with open(os.path.join(self.folder, name), "w") as handle:
            handle.write(text)

    def test_totals_alternates_and_questions_are_not_added_up(self):
        self.write("bids.csv", SHEET)
        out = self.call["bid_level"]({"path": "bids.csv"})
        self.assertEqual({r["bidder"]: r["quoted"] for r in out["ranking"]}, {"Apex": 103100, "Birch": 49140})
        self.assertNotIn("total_does_not_match_lines", out)
        self.assertIn("Alternate 1 - Level 5", out["alternates_not_in_totals"])
        self.assertEqual(sorted(out["rows_not_counted"]), ["Bond included?", "Lead time (weeks)"])
        self.assertEqual(out["ranking"][0]["gaps"] + out["ranking"][1]["gaps"], ["Taping (excluded)"])

    def test_a_total_that_is_not_the_sum_of_its_lines_is_said(self):
        self.write("bids.csv", "Item,Apex,Birch\nFraming,100,200\nDrywall,100,200\nTotal Price,250,400\n")
        out = self.call["bid_level"]({"path": "bids.csv"})
        self.assertEqual(out["total_does_not_match_lines"], [{"bidder": "Apex", "sheet_total": 250, "lines_add_to": 200}])

    def test_quote_email_with_lists_on_one_line(self):
        self.write("q.txt", "From: estimating@apex.example\nOur price is $118,500.00\nAlternate No. 2 (delete soffits): DEDUCT $2,500\n"
                            "Exclusions: scaffolding, final cleaning, fire caulking.\n")
        quote = self.call["bid_collect"]({"paths": ["q.txt"]})["quotes"][0]
        self.assertEqual(quote["exclusions"], ["scaffolding, final cleaning, fire caulking."])
        self.assertEqual([a["amount"] for a in quote["alternates"]], [-2500])
        self.assertEqual(quote["bidder_guess"], "Apex")


if __name__ == "__main__":
    unittest.main()
