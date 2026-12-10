"""Files, editions, connectors and the security limits around them."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import connectors, files, office  # noqa: E402
from construction_mcp.catalog import build  # noqa: E402
from construction_mcp.office import read_xlsx, write_xlsx  # noqa: E402
from construction_mcp.protocol import Server, ToolError  # noqa: E402

TOOLS, HANDLERS, _ = build("max")


def xer(data_date: str, rows: list[tuple], links: list[tuple]) -> str:
    """rows: (id, code, name, status, days, float_days, start, finish, actual_start, actual_finish)"""
    out = ["ERMHDR\t19.12", "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date\tplan_end_date", f"%R\t1\tTOWER\t{data_date} 00:00\t2026-04-30 00:00",
           "%T\tCALENDAR", "%F\tclndr_id\tday_hr_cnt", "%R\t1\t8",
           "%T\tTASK", "%F\ttask_id\tproj_id\tclndr_id\ttask_code\ttask_name\ttask_type\tstatus_code\ttarget_drtn_hr_cnt\tremain_drtn_hr_cnt\ttotal_float_hr_cnt\tearly_start_date\tearly_end_date\tact_start_date\tact_end_date\tphys_complete_pct"]
    for i, code, name, status, days, tf, start, finish, a_start, a_finish in rows:
        remain = 0 if status == "TK_Complete" else days * 8
        out.append(f"%R\t{i}\t1\t1\t{code}\t{name}\tTT_Task\t{status}\t{days * 8}\t{remain}\t{tf * 8}\t{start}\t{finish}\t{a_start}\t{a_finish}\t0")
    out += ["%T\tTASKPRED", "%F\ttask_id\tpred_task_id\tpred_type\tlag_hr_cnt"]
    out += [f"%R\t{succ}\t{pred}\tPR_FS\t0" for pred, succ in links]
    return "\r\n".join(out) + "\r\n"


OLD = xer("2026-03-02", [
    (10, "A100", "Excavate", "TK_NotStart", 5, 0, "2026-03-02", "2026-03-06", "", ""),
    (11, "A200", "Footings", "TK_NotStart", 10, 0, "2026-03-09", "2026-03-20", "", ""),
    (12, "A300", "Steel", "TK_NotStart", 10, 0, "2026-03-23", "2026-04-03", "", ""),
], [(10, 11), (11, 12)])
NEW = xer("2026-03-16", [
    (10, "A100", "Excavate", "TK_Complete", 5, 0, "", "", "2026-03-02", "2026-03-06"),
    (11, "A200", "Footings", "TK_NotStart", 15, -5, "2026-03-16", "2026-04-03", "", ""),
    (12, "A300", "Steel", "TK_NotStart", 10, -5, "2026-04-06", "2026-04-17", "", ""),
], [(10, 11), (11, 12)])

SOV = [["Item", "Description of work", "Scheduled value", "From previous application", "This period", "Materials stored", "Total completed and stored", "Retainage"],
       ["1", "Concrete", 100000, 40000, 20000, 0, 60000, 6000],
       ["2", "Steel", "$50,000.00", 0, 10000, 5000, 15000, 1500],
       ["", "TOTAL", 150000, 40000, 30000, 5000, 75000, 7500]]


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve() / "project"
        self.dir.mkdir()
        files.configure([str(self.dir)])
        self.addCleanup(files.configure, [])

    def put(self, name: str, content) -> str:
        path = self.dir / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return name


class Editions(unittest.TestCase):
    def test_offline_edition_is_read_only_and_never_loads_the_connectors(self):
        tools, handlers, _ = build("offline")
        self.assertTrue(all(t["annotations"]["readOnlyHint"] and not t["annotations"]["openWorldHint"] for t in tools))
        self.assertFalse({"save_document", "save_spreadsheet", "pay_app_next_month", "schedule_update_xer", "procore_list", "autodesk_list"} & set(handlers))
        code = "import sys; from construction_mcp.catalog import build; build('offline'); sys.exit(any(m in sys.modules for m in ('construction_mcp.connectors','construction_mcp.connections','urllib.request')))"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=ROOT).returncode, 0)

    def test_max_edition(self):
        names = {t["name"] for t in TOOLS}
        self.assertEqual(names, set(HANDLERS))
        self.assertEqual(len(names), len(TOOLS), "duplicate tool names")
        self.assertTrue({"save_document", "procore_list", "autodesk_list"} <= names)
        for t in TOOLS:
            self.assertFalse(t["inputSchema"]["additionalProperties"], t["name"])
            self.assertFalse(t["annotations"]["destructiveHint"], t["name"])

    def test_http_refuses_private_data_without_a_token(self):
        proc = subprocess.run([sys.executable, str(ROOT / "server.py"), "--http", "--edition", "max"], capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--token", proc.stderr)


class Sandbox(Folder):
    def test_off_until_a_folder_is_chosen(self):
        files.configure(["", "${user_config.project_folders}"])
        with self.assertRaisesRegex(ToolError, "File access is off"):
            files.read_text("a.txt")

    def test_home_and_drive_are_refused(self):
        self.assertEqual(files.configure([str(Path.home()), "/"]), [])

    def test_escapes_are_refused(self):
        outside = self.dir.parent / "secret.txt"
        outside.write_text("secret")
        os.symlink(outside, self.dir / "link.txt")
        self.put(".env", "KEY=1")
        self.put(".ssh/id.txt", "key")
        for name in ("../secret.txt", str(outside), "link.txt", ".env", ".ssh/id.txt", "a\0b"):
            with self.assertRaises(ToolError, msg=name):
                files.read_text(name)
        self.assertEqual(files.list_files({})["files"], [])
        for name in ("../new", str(self.dir.parent / "new"), ".hidden", "company-data/waste-factors"):
            (self.dir / "company-data").mkdir(exist_ok=True)
            with self.assertRaises(ToolError, msg=name):
                files.write_new(name, b"x", ".docx")

    def test_writing_never_replaces(self):
        first, second = files.write_new("r", b"1", ".docx"), files.write_new("r", b"2", ".docx")
        self.assertNotEqual(first, second)
        self.assertEqual(Path(first).read_bytes(), b"1")
        os.symlink(self.dir.parent / "elsewhere.docx", self.dir / "s.docx")
        with self.assertRaises(ToolError):
            files.write_new("s", b"x", ".docx")

    def test_hostile_xml_is_refused(self):
        for xml in ('<!DOCTYPE a [<!ENTITY b "c">]><a/>', '<?xml version="1.0"?>' + " " * 5000 + "<!DOCTYPE a><a/>"):
            with self.assertRaises(ToolError):
                HANDLERS["schedule_check"]({"path": self.put("x.xml", xml)})
        for payload in (b'<!DOCTYPE a><a/>', '<!DOCTYPE a><a/>'.encode("utf-16")):
            blob = io.BytesIO()
            with zipfile.ZipFile(blob, "w") as z:
                z.writestr("word/document.xml", payload)
            with self.assertRaises(ToolError):
                office.read_docx(blob.getvalue())

    def test_spreadsheet_text_cannot_become_a_formula(self):
        data = write_xlsx({"S": [["=cmd|' /C calc'!A0", 5]]})
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertNotIn("<f>", z.read("xl/worksheets/sheet1.xml").decode())
        self.assertEqual(read_xlsx(data)["S"][0], ["=cmd|' /C calc'!A0", 5])

    def test_company_data_is_used_and_disclosed(self):
        self.put("company-data/waste-factors.csv", "material,planning_low_percent,planning_high_percent,basis,drivers,notes\nConcrete,1,2,ours,x,y\n")
        out = HANDLERS["waste_factor"]({"material": "concrete"})
        self.assertEqual(out["matches"][0]["planning_high_percent"], 2.0)
        self.assertEqual(out["used_company_data"], ["company-data/waste-factors.csv"])

    def test_a_broken_argument_does_not_become_an_internal_error(self):
        server = Server(TOOLS, HANDLERS)
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "schedule_activities", "arguments": {"path": self.put("a.xer", OLD), "limit": "lots"}}})
        self.assertTrue(reply["result"]["isError"])


class Schedules(Folder):
    def test_check_and_compare(self):
        old, new = self.put("old.xer", OLD), self.put("new.xer", NEW)
        check = HANDLERS["schedule_check"]({"path": old})
        self.assertEqual(len(check["dcma_14_point"]["checks"]), 14)
        diff = HANDLERS["schedule_compare"]({"old_path": old, "new_path": new})
        self.assertEqual(diff["finish_moved_working_days"], 10)
        self.assertEqual(diff["likely_drivers"][0]["id"], "A200")
        self.assertIn("duration changed", diff["likely_drivers"][0]["what_changed"])
        self.assertEqual(diff["joined_critical_path"], [])
        self.assertEqual(HANDLERS["schedule_trend"]({"paths": [new, old]})["total_finish_movement_working_days"], 10)
        window = HANDLERS["schedule_activities"]({"path": old, "from_date": "2026-03-23", "to_date": "2026-03-27"})
        self.assertEqual([a["id"] for a in window["activities"]], ["A300"])

    def test_progress_is_written_to_a_copy(self):
        name = self.put("old.xer", OLD)
        out = HANDLERS["schedule_update_xer"]({"path": name, "out_path": "updated", "updates": [{"id": "A100", "actual_start": "2026-03-02", "percent_complete": 40, "remaining_days": 3}]})
        self.assertEqual((self.dir / name).read_bytes(), OLD.encode())
        acts = HANDLERS["schedule_activities"]({"path": out["saved"]})["activities"]
        first = next(a for a in acts if a["id"] == "A100")
        self.assertEqual((first["status"], first["percent"], first["remaining_days"]), ("in progress", 40.0, 3.0))
        with self.assertRaisesRegex(ToolError, "after the data date"):
            HANDLERS["schedule_update_xer"]({"path": name, "out_path": "x", "updates": [{"id": "A100", "actual_start": "2026-05-01"}]})

    def test_calendar_and_constraints(self):
        out = HANDLERS["critical_path"]({"start_date": "2026-03-02", "holidays": ["2026-03-04"], "work_days": ["mon", "tue", "wed", "thu", "fri", "sat"],
                                         "activities": [{"id": "A", "duration": 5, "finish_no_later_than": "2026-03-06"}]})
        self.assertEqual(out["finish_date"], "2026-03-07")
        self.assertEqual(out["activities"][0]["total_float"], -1)


class Money(Folder):
    def test_pay_application_file(self):
        out = HANDLERS["pay_app_check_file"]({"path": self.put("sov.xlsx", write_xlsx({"G": SOV}))})
        self.assertEqual((out["line_count"], out["retainage_percent_used"], out["arithmetic_errors"]), (2, 10.0, []))
        self.assertEqual(out["summary"]["current_payment_due"], 67500.0)
        bad = [list(r) for r in SOV]
        bad[1][6] = 70000
        out = HANDLERS["pay_app_check_file"]({"path": self.put("bad.xlsx", write_xlsx({"G": bad})), "retainage_percent": 10})
        self.assertIn("columns add to 60,000.00", out["arithmetic_errors"][0])

    def test_roll_forward_then_compare(self):
        month1 = self.put("m1.xlsx", write_xlsx({"G": SOV}))
        saved = HANDLERS["pay_app_next_month"]({"path": month1, "out_path": "m2", "retainage_percent": 10})["saved"]
        self.assertEqual(HANDLERS["pay_app_compare"]({"previous_path": month1, "current_path": saved})["problems"], [])
        wrong = [list(r) for r in SOV]
        wrong[1][3] = 75000
        problems = HANDLERS["pay_app_compare"]({"previous_path": month1, "current_path": self.put("w.xlsx", write_xlsx({"G": wrong}))})["problems"]
        self.assertEqual(problems[0]["issue"], "previous does not carry forward")

    def test_bid_leveling(self):
        sheet = "Item,Acme,Bolt,Core,Plug\nSupply,100,110,105,\nInstall,80,excluded,85,90\nCleanup,included,5,,\n"
        out = HANDLERS["bid_level"]({"path": self.put("bids.csv", sheet)})
        totals = {r["bidder"]: r["leveled_total"] for r in out["ranking"]}
        self.assertEqual(totals, {"Acme": 180.0, "Bolt": 205.0, "Core": 195.0})
        self.assertIn("Install (excluded)", next(r for r in out["ranking"] if r["bidder"] == "Bolt")["gaps"])


class Documents(Folder):
    def test_submittal_register(self):
        spec = "SECTION 03 30 00 - CAST-IN-PLACE CONCRETE\nPART 1 - GENERAL\n1.1 SUMMARY\nA. Concrete.\n1.2 ACTION SUBMITTALS\nA. Product Data: For each type\n   of admixture.\nB. Design Mixtures: For each mix design.\n1.3 QUALITY ASSURANCE\nA. Not a submittal.\nPART 2 - PRODUCTS\n"
        out = HANDLERS["submittal_register"]({"path": self.put("spec.txt", spec)})
        self.assertEqual([r["reference"] for r in out["register"]], ["1.2.A", "1.2.B"])
        self.assertEqual(out["register"][0]["types"], ["Product data"])
        self.assertIn("of admixture", out["register"][0]["requirement"])

    def test_contract_notices_and_dates(self):
        text = "15.1.3 Claims shall be initiated by written notice within twenty-one (21) days after the event, or the claim is waived.\n\n9.3 Submit applications ten days before the date.\n"
        out = HANDLERS["contract_notices"]({"path": self.put("c.txt", text)})
        first = out["clauses"][0]
        self.assertEqual((first["clause"], first["periods"][0]["number"], first["may_lose_rights"]), ("15.1.3", 21, True))
        due = HANDLERS["deadline_date"]({"event_date": "2026-03-02", "days": 5, "day_type": "calendar"})
        self.assertEqual((due["deadline"], due["send_by"]), ("2026-03-07", "2026-03-06"))

    def test_documents_round_trip_and_search(self):
        saved = HANDLERS["save_document"]({"out_path": "daily", "title": "Daily report", "sections": [{"heading": "Delays", "text": "Crane down 2 hours"}, {"table": [["Trade", "Men"], ["Steel", 6]]}]})["saved"]
        self.assertIn("Crane down", HANDLERS["read_document"]({"path": saved})["pages"][0]["text"])
        self.assertEqual(HANDLERS["search_documents"]({"query": "crane down"})["total"], 1)
        book = HANDLERS["save_spreadsheet"]({"out_path": "log", "sheets": {"Log": [["a", "b"], [1, 2]]}})["saved"]
        self.assertEqual(read_xlsx(Path(book).read_bytes())["Log"], [["a", "b"], [1, 2]])


class Estimating(unittest.TestCase):
    def test_quantities(self):
        self.assertEqual(HANDLERS["metric_quantities"]({"kind": "blockwork", "wall_area_m2": 10})["units"], 99)
        self.assertEqual(HANDLERS["metric_quantities"]({"kind": "concrete", "length_m": 10, "width_m": 5, "depth_mm": 150})["neat_m3"], 7.5)
        self.assertEqual(HANDLERS["roofing"]({"plan_area_sf": 1000, "rise_per_12": 5, "waste_percent": 0})["roof_area_sf"], 1083.3)
        self.assertEqual(HANDLERS["board_feet"]({"items": [{"thickness_in": 2, "width_in": 4, "length_ft": 12, "count": 10}]})["total_board_feet"], 80.0)
        self.assertEqual(HANDLERS["concrete_order"]({"volume": 23})["truck_loads"], 3)
        self.assertEqual(HANDLERS["fence"]({"length_ft": 80})["posts"], 11)
        grid = HANDLERS["rebar_grid"]({"bar_size": 4, "length_ft": 40, "width_ft": 20, "spacing_in": 12})
        self.assertEqual([g["laps_per_bar"] for g in grid["grid"]], [2, 0])


class Connectors(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.replies = []
        patch = mock.patch.object(connectors, "_open", self.fake)
        env = mock.patch.dict(os.environ, {"PROCORE_CLIENT_ID": "id", "PROCORE_CLIENT_SECRET": "TOPSECRET", "PROCORE_COMPANY_ID": "7", "APS_CLIENT_ID": "a", "APS_CLIENT_SECRET": "APSSECRET"})
        for p in (patch, env):
            p.start()
            self.addCleanup(p.stop)
        connectors._tokens.clear()

    def fake(self, request):
        self.sent.append(request)
        if request.full_url.endswith("/token"):
            return 200, {}, json.dumps({"access_token": "tok", "expires_in": 3600}).encode()
        status, body = self.replies.pop(0)
        return status, {}, json.dumps(body).encode()

    def test_procore_lists_with_the_right_headers_and_pages(self):
        self.replies = [(200, [{"id": n} for n in range(100)]), (200, [{"id": 100}])]
        out = HANDLERS["procore_list"]({"resource": "rfis", "project_id": "55", "limit": 200})
        self.assertEqual(out["count"], 101)
        token, first, second = self.sent
        self.assertEqual(token.full_url, "https://login.procore.com/oauth/token")
        self.assertTrue(first.full_url.startswith("https://api.procore.com/rest/v1.0/projects/55/rfis?page=1"))
        self.assertEqual((first.get_method(), first.get_header("Procore-company-id")), ("GET", "7"))
        self.assertIn("page=2", second.full_url)

    def test_autodesk(self):
        self.replies = [(200, {"results": [{"id": "i1"}], "pagination": {"totalResults": 1}})]
        self.assertEqual(HANDLERS["autodesk_list"]({"resource": "issues", "project_id": "b.abc"})["count"], 1)
        self.assertIn("/construction/issues/v1/projects/abc/issues", self.sent[-1].full_url)

    def test_nothing_leaves_the_allowed_hosts_and_secrets_stay_secret(self):
        for call, args in (("procore_get", {"path": "https://evil.example/x"}), ("procore_get", {"path": "/rest/v1.0/../oauth"}), ("procore_get", {"path": "/oauth/token"}),
                           ("autodesk_get", {"path": "/authentication/v2/service-accounts"}), ("autodesk_get", {"path": "/data/%2e%2e/authentication"}),
                           ("autodesk_get", {"path": "//evil.example/x"}), ("procore_list", {"resource": "rfis", "project_id": "1/../.."})):
            with self.assertRaises(ToolError, msg=args):
                HANDLERS[call](args)
        self.assertEqual(self.sent, [])
        self.replies = [(403, {"error": "TOPSECRET"})]
        with self.assertRaises(ToolError) as caught:
            HANDLERS["procore_list"]({"resource": "companies"})
        self.assertNotIn("SECRET", str(caught.exception))
        status = json.dumps(HANDLERS["connection_status"]({}))
        for value in ("TOPSECRET", "APSSECRET"):  # setting names such as MS_CLIENT_SECRET are fine
            self.assertNotIn(value, status)

    def test_redirects_are_refused(self):
        self.assertIsNone(connectors._NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))



class QuotesAndRegisters(Folder):
    def test_quotes_including_an_email(self):
        self.put("quotes/apex.txt", "Framing $84,000\nTotal price: $222,000\n\nInclusions:\n- Scaffold\n")
        self.put("quotes/birch.eml", "From: Birch Drywall <e@birch.example>\nContent-Type: text/plain\n\nOur price is $185,500.\n\nExclusions:\n- Insulation\n\nSubject to escalation.\n")
        out = HANDLERS["bid_collect"]({"folder": "quotes"})
        apex, birch = out["quotes"]
        self.assertEqual((apex["totals"][0]["amount"], apex["inclusions"]), (222000.0, ["Scaffold"]))
        self.assertEqual((birch["bidder_guess"], birch["totals"][0]["amount"], birch["exclusions"]), ("Birch Drywall", 185500.0, ["Insulation"]))

    def test_log_aging_from_a_sheet_and_from_records(self):
        log = "Number,Subject,Status,Ball in court,Date initiated,Due date\nR1,a,Open,Architect,01/03/2026,13/03/2026\nR2,b,Closed,Architect,02/03/2026,09/03/2026\n"
        out = HANDLERS["log_aging"]({"path": self.put("log.csv", log), "as_of": "2026-03-20"})
        self.assertEqual((out["open"], out["overdue"], out["items"][0]["days_late"], out["date_note"]), (1, 1, 7, None))
        items = [{"number": "7", "subject": "x", "status": {"name": "Open"}, "ball_in_court": [{"name": "Sam"}], "created_at": "2026-03-01T10:00:00Z", "due_date": "2026-03-10"}]
        out = HANDLERS["log_aging"]({"items": items, "as_of": "2026-03-20"})
        self.assertEqual((out["by_person"][0]["with"], out["items"][0]["days_late"]), ("Sam", 10))

    def test_insurance_expiry(self):
        sheet = "Subcontractor,General liability expiry,Auto expiry\nApex,2027-01-01,2026-04-01\nBirch,2026-01-01,\n"
        out = HANDLERS["compliance_expiry"]({"path": self.put("coi.csv", sheet), "as_of": "2026-03-20"})
        self.assertEqual([(e["vendor"], e["document"]) for e in out["expired"]], [("Birch", "General liability")])
        self.assertEqual([(e["vendor"], e["days"]) for e in out["expiring_soon"]], [("Apex", 12)])
        self.assertEqual((out["current"], len(out["no_date"])), (1, 1))
        certificate = self.put("apex-coi.txt", "GENERAL LIABILITY GL-1 04/15/2025 04/15/2026\nDATE 03/01/2025\n")
        out = HANDLERS["compliance_expiry"]({"certificates": [certificate], "as_of": "2026-03-20"})
        self.assertEqual(out["expiring_soon"][0]["expires"], "2026-04-15")

    def test_lien_waivers(self):
        sheet = "Subcontractor,Amount paid,Date paid,Waiver type\nA,100,2026-03-01,Unconditional\nB,200,2026-03-01,Conditional\nC,300,2026-03-01,\n"
        out = HANDLERS["lien_waiver_check"]({"path": self.put("w.csv", sheet)})
        self.assertEqual([p["vendor"] for p in out["problems"]], ["B", "C"])
        self.assertEqual(out["by_vendor"][0], {"vendor": "C", "problems": 1, "amount_at_risk": 300.0})


class Template(Folder):
    def test_fills_their_workbook_and_keeps_everything_else(self):
        from construction_mcp.office import Formula

        rows = [["ACME application"], [], SOV[0], ["1", "Concrete", 100000, 40000, 20000, 0, Formula("D4+E4+F4", 60000), 6000]]
        name = self.put("theirs.xlsx", write_xlsx({"Pay": rows, "Notes": [["keep me"]]}, {"Pay": [6, 40]}))
        before = (self.dir / name).read_bytes()
        out = HANDLERS["pay_app_fill_template"]({"path": name, "out_path": "next", "updates": [{"item": "1", "this_period": 5000}], "set_cells": {"B2": "April"}})
        self.assertEqual((self.dir / name).read_bytes(), before)
        book = read_xlsx(Path(out["saved"]).read_bytes())
        self.assertEqual(book["Pay"][3][3:6], [60000, 5000, 0])
        self.assertEqual((book["Pay"][1][1], book["Notes"]), ("April", [["keep me"]]))
        with zipfile.ZipFile(out["saved"]) as z:
            sheet = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("<f>D4+E4+F4</f>", sheet)
            self.assertNotIn("<v>60000</v></c><c r=\"H4\"", sheet)
            self.assertIn('width="40"', sheet)
            self.assertIn('fullCalcOnLoad="1"', z.read("xl/workbook.xml").decode())
        with self.assertRaisesRegex(ToolError, "Nothing was written"):
            HANDLERS["pay_app_fill_template"]({"path": name, "out_path": "no", "updates": [{"item": "99", "this_period": 1}]})
        self.assertFalse((self.dir / "no.xlsx").exists())

    def test_empty_formula_results_are_not_read_as_amounts(self):
        from construction_mcp.office import Formula

        rows = [SOV[0], ["1", "Concrete", 100000, Formula("1+1"), 20000, 0, 0, 0]]
        name = self.put("t.xlsx", write_xlsx({"P": rows}))
        with self.assertRaisesRegex(ToolError, "no stored result"):
            HANDLERS["pay_app_fill_template"]({"path": name, "out_path": "x"})


def drawing(path: Path, sheets: list[tuple[str, str]]) -> None:
    """A minimal PDF: one page per (sheet number, note)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for number, note in sheets:
        stream = f"BT /F1 14 Tf 60 500 Td (SEE 3/A-501) Tj ET BT /F1 14 Tf 60 470 Td ({note}) Tj ET BT /F1 24 Tf 640 40 Td ({number}) Tj ET"
        page = len(objects) + 1
        kids.append(f"{page} 0 R")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Resources << /Font << /F1 3 0 R >> >> /Contents {page + 1} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    data, offsets = b"%PDF-1.5\n", []
    for i, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{i} 0 obj\n{body}\nendobj\n".encode()
    table = "".join(f"{o:010d} 00000 n \n" for o in offsets)
    path.write_bytes(data + f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF".encode())


class Drawings(Folder):
    def test_sheets_and_notes_that_changed(self):
        try:
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf not installed")
        drawing(self.dir / "r1.pdf", [("A-101", "DOOR 3-0"), ("A-102", "CEILING 9 FT")])
        drawing(self.dir / "r2.pdf", [("A-101", "DOOR 3-6"), ("A-102", "CEILING 9 FT"), ("A-103", "NEW")])
        out = HANDLERS["drawing_compare"]({"old": "r1.pdf", "new": "r2.pdf"})
        self.assertEqual((out["added_sheets"], out["removed_sheets"], out["text_unchanged"]), (["A-103"], [], ["A-102"]))
        self.assertEqual((out["text_changed"][0]["removed_text"], out["text_changed"][0]["added_text"]), (["DOOR 3-0"], ["DOOR 3-6"]))


if __name__ == "__main__":
    unittest.main()
