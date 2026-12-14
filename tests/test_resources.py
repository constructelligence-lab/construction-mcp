"""Resource loading from P6 and Microsoft Project files."""

from __future__ import annotations

import unittest

from test_tools import HANDLERS, Folder

XER = "\r\n".join([
    "ERMHDR\t19.12",
    "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date", "%R\t1\tTOWER\t2026-03-02 00:00",
    "%T\tCALENDAR", "%F\tclndr_id\tday_hr_cnt", "%R\t1\t8",
    "%T\tRSRC", "%F\trsrc_id\trsrc_name\trsrc_type", "%R\t7\tCarpenter\tRT_Labor", "%R\t8\tRebar\tRT_Mat",
    "%T\tTASK", "%F\ttask_id\tproj_id\tclndr_id\ttask_code\ttask_name\tstatus_code\tearly_start_date\tearly_end_date",
    # ten working days across a month end, then five overlapping ones
    "%R\t10\t1\t1\tA100\tForms\tTK_NotStart\t2026-03-23 00:00\t2026-04-03 00:00",
    "%R\t11\t1\t1\tA200\tMore forms\tTK_NotStart\t2026-03-30 00:00\t2026-04-03 00:00",
    "%T\tTASKRSRC", "%F\ttask_id\tproj_id\trsrc_id\trsrc_type\ttarget_qty\tact_reg_qty\tremain_qty",
    "%R\t10\t1\t7\tRT_Labor\t160\t0\t160",
    "%R\t11\t1\t7\tRT_Labor\t120\t40\t80",
    "%R\t10\t1\t8\tRT_Mat\t500\t0\t500",
]) + "\r\n"

MSP = """<Project xmlns="http://schemas.microsoft.com/project"><MinutesPerDay>480</MinutesPerDay><StatusDate>2026-03-02T08:00:00</StatusDate>
<Tasks><Task><UID>1</UID><ID>1</ID><Name>Forms</Name><Start>2026-03-09T08:00:00</Start><Finish>2026-03-13T17:00:00</Finish><Duration>PT40H0M0S</Duration></Task></Tasks>
<Resources><Resource><UID>3</UID><Name>Carpenter</Name><Type>1</Type></Resource></Resources>
<Assignments><Assignment><TaskUID>1</TaskUID><ResourceUID>3</ResourceUID><Work>PT80H0M0S</Work><RemainingWork>PT80H0M0S</RemainingWork></Assignment></Assignments></Project>"""


class Resources(Folder):
    def test_p6_hours_by_month_and_peak(self):
        out = HANDLERS["schedule_resources"]({"path": self.put("a.xer", XER)})
        carpenter, rebar = sorted(out["resources"], key=lambda r: r["resource"])
        self.assertEqual((carpenter["budget"], carpenter["actual"], carpenter["remaining"]), (280, 40, 240))
        # 16 h a day for ten days, plus 16 h a day in the second week: 2 people, then 4
        self.assertEqual(carpenter["by_period"], [
            {"period": "2026-03", "quantity": 144.0, "average_on_site": 2.6, "peak": 4.0},
            {"period": "2026-04", "quantity": 96.0, "average_on_site": 4.0, "peak": 4.0},
        ])
        self.assertEqual((rebar["unit"], sum(p["quantity"] for p in rebar["by_period"])), ("units", 500))
        self.assertNotIn("peak", rebar["by_period"][0])

    def test_microsoft_project(self):
        out = HANDLERS["schedule_resources"]({"path": self.put("a.xml", MSP), "by": "week"})
        self.assertEqual(out["resources"][0]["by_period"], [{"period": "2026-03-09", "quantity": 80.0, "average_on_site": 2.0, "peak": 2.0}])


if __name__ == "__main__":
    unittest.main()
