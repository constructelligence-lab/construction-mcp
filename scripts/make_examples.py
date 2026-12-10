#!/usr/bin/env python3
"""Write the made-up sample project in examples/: two schedule updates, two pay applications, three bids,
a spec section and a contract extract."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from construction_mcp.office import write_xlsx  # noqa: E402
from test_tools import xer  # noqa: E402

OUT = ROOT / "examples"
OUT.mkdir(exist_ok=True)

BASE = [
    (10, "A1000", "Mobilise", "TK_NotStart", 5, 0, "2026-03-02", "2026-03-06", "", ""),
    (11, "A1010", "Excavate", "TK_NotStart", 10, 0, "2026-03-09", "2026-03-20", "", ""),
    (12, "A1020", "Footings", "TK_NotStart", 10, 0, "2026-03-23", "2026-04-03", "", ""),
    (13, "A1030", "Underground plumbing", "TK_NotStart", 5, 5, "2026-03-23", "2026-03-27", "", ""),
    (14, "A1040", "Slab on grade", "TK_NotStart", 5, 0, "2026-04-06", "2026-04-10", "", ""),
    (15, "A1050", "Structural steel", "TK_NotStart", 15, 0, "2026-04-13", "2026-05-01", "", ""),
]
UPDATE = [
    (10, "A1000", "Mobilise", "TK_Complete", 5, 0, "", "", "2026-03-02", "2026-03-06"),
    (11, "A1010", "Excavate", "TK_Complete", 10, 0, "", "", "2026-03-09", "2026-03-27"),
    (12, "A1020", "Footings", "TK_NotStart", 15, -10, "2026-03-30", "2026-04-17", "", ""),
    (13, "A1030", "Underground plumbing", "TK_NotStart", 5, 0, "2026-03-30", "2026-04-03", "", ""),
    (14, "A1040", "Slab on grade", "TK_NotStart", 5, -10, "2026-04-20", "2026-04-24", "", ""),
    (15, "A1050", "Structural steel", "TK_NotStart", 15, -10, "2026-04-27", "2026-05-15", "", ""),
]
LINKS = [(10, 11), (11, 12), (11, 13), (12, 14), (13, 14), (14, 15)]
for name, date, rows in (("schedule-baseline.xer", "2026-03-02", BASE), ("schedule-update-1.xer", "2026-03-30", UPDATE)):
    (OUT / name).write_bytes(xer(date, rows, LINKS).replace("2026-04-30 00:00", "2026-05-01 00:00").encode())

HEAD = ["Item", "Description of work", "Scheduled value", "From previous application", "This period", "Materials stored", "Total completed and stored", "Retainage"]


def application(rows):
    body = [[i, d, v, p, t, s, p + t + s, round((p + t + s) * 0.1, 2)] for i, d, v, p, t, s in rows]
    return write_xlsx({"Continuation sheet": [HEAD] + body})


(OUT / "pay-app-1.xlsx").write_bytes(application([("1", "Mobilisation", 25000, 0, 25000, 0), ("2", "Concrete", 180000, 0, 30000, 0), ("3", "Structural steel", 240000, 0, 0, 40000)]))
# month 2 carries two deliberate mistakes: concrete's previous is overstated, and steel is billed past its value
(OUT / "pay-app-2.xlsx").write_bytes(application([("1", "Mobilisation", 25000, 25000, 0, 0), ("2", "Concrete", 180000, 45000, 60000, 0), ("3", "Structural steel", 240000, 0, 230000, 40000)]))

(OUT / "bids-drywall.csv").write_text(
    "Scope item,Apex Interiors,Birch Drywall,Cole & Co,Plug\n"
    "Framing,84000,79000,88000,\nBoard and finish,104000,104000,118000,\nInsulation,21000,excluded,23500,22000\n"
    "Firestopping,9000,excluded,included,9500\nScaffold,included,,6000,6500\nCleanup,4000,2500,3500,\n", encoding="utf-8")

(OUT / "spec-033000.txt").write_text(
    "SECTION 03 30 00 - CAST-IN-PLACE CONCRETE\nPART 1 - GENERAL\n1.1 SUMMARY\nA. Cast-in-place concrete.\n1.2 ACTION SUBMITTALS\n"
    "A. Product Data: For each type of product.\nB. Design Mixtures: For each concrete mix.\nC. Shop Drawings: For steel reinforcement, showing placing and bending.\n"
    "1.3 INFORMATIONAL SUBMITTALS\nA. Material Certificates: For cement and aggregates.\nB. Field quality-control test reports.\nPART 2 - PRODUCTS\nEND OF SECTION 03 30 00\n", encoding="utf-8")

(OUT / "contract-extract.txt").write_text(
    "EXTRACT FOR DEMONSTRATION ONLY. Invented clauses, not from any standard form.\n\n"
    "7.2 The Subcontractor shall give written notice of any delay within five (5) calendar days after it begins, failing which the claim is waived.\n\n"
    "7.4 Concealed conditions shall be notified within 48 hours of discovery and before they are disturbed.\n\n"
    "9.1 Applications for payment shall be submitted not later than 7 days before the end of each month.\n\n"
    "12.3 The Contractor may terminate if the Subcontractor fails to cure a default within three working days after written notice.\n", encoding="utf-8")
print("wrote", ", ".join(sorted(p.name for p in OUT.iterdir())))
