import os
import tempfile
import unittest

from construction_mcp import files
from construction_mcp.catalog import build

SOV = "Item,Description,Scheduled Value,Previous,This Period,Total Completed,Retainage\n"


class MessyFolders(unittest.TestCase):
    """A real job folder is not the sample: names are loose, and silence must not read as all clear."""

    def overview(self, contents, **args):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, text in contents.items():
            path = os.path.join(folder.name, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write(text)
        files.configure([folder.name])
        self.addCleanup(files.configure, [])
        return build("offline")[1]["project_overview"]({"as_of": "2026-04-15", **args})

    def test_recognised_by_headings_when_the_name_says_nothing(self):
        out = self.overview({
            "RFIs/log.csv": "No,Subject,Status,Date Required,Ball In Court\n1,Footing,Open,2026-03-01,Architect\n",
            "vendors.csv": "Subcontractor,Policy Type,Expiration Date\nBirch,General Liability,2026-03-01\n",
            "releases.csv": "Vendor,Amount,Paid,Waiver Type,Waiver Status\nCole,12000,Yes,,\nDune,900,No,,\n",
        })
        self.assertEqual(out["headline"], {"overdue_items": 1, "expired_policies": 1, "paid_without_waiver": 12000})

    def test_other_logs_are_not_counted_as_rfis(self):
        out = self.overview({
            "change orders.csv": "PCO,Description,Amount,Status,Date Submitted\n7,Rebar,4200,Pending,2026-01-05\n",
            "punch.csv": "No,Description,Status,Due\n1,Paint,Open,2026-01-05\n",
            "client contacts.csv": "Name,Phone\nA,1\n",
        })
        self.assertEqual(out["checked"], ["change orders.csv"])  # as change orders, not as RFIs
        self.assertEqual(out["headline"], {"pending_change_orders": 4200})

    def test_pay_apps_named_by_month_are_compared_oldest_first(self):
        for earlier, later in (("Pay App - March.csv", "Pay App - April.csv"), ("App Dec.csv", "App Jan.csv"),
                               ("2026-03/payapp.csv", "2026-04/payapp.csv")):
            out = self.overview({earlier: SOV + "1,Concrete,100000,0,30000,30000,3000\n",
                                 later: SOV + "1,Concrete,100000,45000,30000,75000,7500\n"})
            self.assertEqual(out["headline"], {"previous_not_supported": 15000}, later)

    def test_applications_for_different_jobs_are_not_compared(self):
        out = self.overview({"Job 101/payapp.csv": SOV + "1,Concrete,100000,0,30000,30000,3000\n",
                             "Job 102/payapp.csv": SOV + "1,Concrete,100000,45000,30000,75000,7500\n"})
        self.assertEqual(out["headline"], {})

    def test_photos_do_not_use_up_the_limit(self):
        contents = {f"aaa-photos/{n:03}.jpg": "x" for n in range(450)}
        contents["rfi.csv"] = "No,Subject,Status,Date Required\n1,Footing,Open,2026-03-01\n"
        out = self.overview(contents)
        self.assertEqual(out["headline"], {"overdue_items": 1})
        self.assertEqual(out["not_checked_count"], 450)

    def test_dotted_dates_are_day_first(self):
        out = self.overview({"insurance.csv": "Subcontractor\tPolicy Type\tExpiration Date\nMuller\tGeneral Liability\t01.03.2026\n"})
        self.assertIn("expired 2026-03-01", out["findings"][0]["finding"])

    def test_excel_lock_files_are_ignored(self):
        out = self.overview({"~$rfi log.xlsx": "x"})
        self.assertEqual((out["could_not_read"], out["not_checked_count"]), ([], 0))


if __name__ == "__main__":
    unittest.main()
