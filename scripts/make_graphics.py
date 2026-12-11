#!/usr/bin/env python3
"""Draw the README graphics, light and dark, into assets/.

    python3 scripts/make_graphics.py

One visual system, close to the chat apps people already use: white or charcoal, near-black text, hairlines,
rounded bubbles and almost no colour. Product names are written as text; no third-party logos are used.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
W = 1200

THEMES = {
    "light": dict(bg="#ffffff", card="#ffffff", ink="#0d0d0d", soft="#5d5d5d", faint="#8f8f8f", line="#e5e5e5", blue="#0d0d0d",
                  tint="#f4f4f4", green="#0a7d55", orange="#a8550a", red="#c4281c", track="#f4f4f4"),
    "dark": dict(bg="#212121", card="#2b2b2b", ink="#ececec", soft="#b4b4b4", faint="#8a8a8a", line="#424242", blue="#ececec",
                 tint="#383838", green="#4cc38a", orange="#e8a355", red="#ff6b5e", track="#383838"),
}


class Canvas:
    def __init__(self, theme: str, height: int, label: str, width: int = W):
        self.c, self.h, self.w, self.label = THEMES[theme], height, width, label
        self.parts: list[str] = [f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="24" fill="{self.c["bg"]}" stroke="{self.c["line"]}"/>']

    def rect(self, x, y, w, h, r=18, fill="card", stroke=None, dash=None, sw=1):
        if fill == "card" and not stroke:
            stroke = "line"
        attrs = f'fill="{self.c.get(fill, fill)}"'
        if stroke:
            attrs += f' stroke="{self.c.get(stroke, stroke)}" stroke-width="{sw}"'
        if dash:
            attrs += f' stroke-dasharray="{dash}"'
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" {attrs}/>')

    def text(self, x, y, s, size=17, weight=400, fill="ink", anchor="start", spacing=None, mono=False):
        if spacing is None:  # large type tightens, small type does not
            spacing = -0.022 * size if size >= 28 else (-0.011 * size if size >= 19 else 0)
        self.parts.append(
            f'<text x="{x}" y="{y}" font-family="{MONO if mono else FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{self.c.get(fill, fill)}" text-anchor="{anchor}" letter-spacing="{spacing:.2f}">{escape(s)}</text>')

    def line(self, points, stroke="faint", sw=1.5, head=False, tail=False, dash=None):
        path = "M" + " L".join(f"{x},{y}" for x, y in points)
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        color = self.c.get(stroke, stroke)
        self.parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"{extra}/>')
        for wanted, (end, before) in ((head, (points[-1], points[-2])), (tail, (points[0], points[1]))):
            if wanted:
                (x, y), (px, py) = end, before
                dx, dy = (x > px) - (x < px), (y > py) - (y < py)
                a, b = (x - 8 * dx + 5 * dy, y - 8 * dy + 5 * dx), (x - 8 * dx - 5 * dy, y - 8 * dy - 5 * dx)
                self.parts.append(f'<path d="M{a[0]},{a[1]} L{x},{y} L{b[0]},{b[1]}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')

    def pill(self, x, y, label, fill="tint", ink="blue", size=13, width=None):
        width = width or int(len(label) * size * 0.58) + 24
        self.rect(x, y, width, size + 13, r=(size + 13) / 2, fill=fill)
        self.text(x + width / 2, y + size + 4, label, size, 600, ink, "middle")
        return width

    def icon(self, kind: str, x: float, y: float, color="blue"):
        """Simple 28px line icons drawn here, so nothing is borrowed."""
        c = self.c.get(color, color)
        shapes = {
            "schedule": '<path d="M3 6h14M8 14h14M13 22h12"/>',
            "money": '<rect x="3" y="6" width="22" height="16" rx="3"/><circle cx="14" cy="14" r="4"/>',
            "scale": '<path d="M14 4v20M6 9h16M6 9l-4 8h8zM22 9l-4 8h8zM8 24h12"/>',
            "doc": '<path d="M7 3h10l6 6v16H7zM17 3v6h6M11 15h8M11 20h8"/>',
            "clock": '<circle cx="14" cy="14" r="11"/><path d="M14 8v6l4 3"/>',
            "layers": '<path d="M14 3l11 6-11 6L3 9zM3 14l11 6 11-6M3 19l11 6 11-6"/>',
            "shield": '<path d="M14 3l10 4v7c0 6-4 9-10 11C8 23 4 20 4 14V7zM9 14l4 4 6-7"/>',
            "ruler": '<path d="M3 19L19 3l6 6L9 25zM8 14l3 3M12 10l3 3M16 6l3 3"/>',
        }
        self.parts.append(f'<g transform="translate({x},{y})" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{shapes[kind]}</g>')

    def svg(self) -> str:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img" '
                f'aria-label="{escape(self.label)}"><title>{escape(self.label)}</title>' + "".join(self.parts) + "</svg>\n")


def heading(c: Canvas, title: str, sub: str):
    c.text(c.w / 2, 82, title, 40, 700, anchor="middle")
    c.text(c.w / 2, 116, sub, 18, 400, "soft", "middle")


# --------------------------------------------------------------------------- hero

def hero(theme: str, w: int = W, h: int = 760) -> Canvas:
    c = Canvas(theme, h, "Ask your project anything. A chat: what slipped between these two schedules, and why? Answer: the finish slipped 10 working days, from 1 May to 15 May, because excavation finished 5 days late and the footings duration grew from 10 to 15 days.", w)
    short = h < 700
    top = 0 if not short else -34
    c.text(w / 2, top + 92, "Ask your project anything.", 52, 700, anchor="middle")
    c.text(w / 2, top + 128, "Schedules, pay apps, bids, specs, contracts and drawings, in a chat.", 20, 400, "soft", "middle")
    x, y, wide = w / 2 - 380, top + 166, 760
    tall = 480 if short else 544
    c.rect(x, y, wide, tall, 22)
    right = x + wide - 32
    # the question, on the right
    c.rect(right - 472, y + 46, 472, 52, 26, "tint")
    c.text(right - 236, y + 78, "What slipped between the baseline and update 1?", 16.5, 400, anchor="middle")
    # the reply, plain on the left
    left = x + 40
    c.rect(left, y + 138, 392, 30, 15, "card", "line")
    c.line([(left + 15, y + 153), (left + 19, y + 157), (left + 27, y + 149)], "green", 2)
    c.text(left + 36, y + 158, "Read 2 files in your project folder · schedule_compare", 13, 400, "soft")
    c.text(left, y + 226, "The finish slipped 10 working days,", 25, 700)
    c.text(left, y + 258, "from 1 May to 15 May.", 25, 700)
    c.text(left, y + 298, "Two things on the driving path caused it:", 16.5, 400)
    for i, (name, why) in enumerate([("Excavate", "finished 5 days late"), ("Footings", "duration grew from 10 to 15 days")]):
        ly = y + 334 + i * 32
        c.rect(left + 6, ly - 8, 5, 5, 2.5, "ink")
        c.text(left + 24, ly, f"{name}: {why}", 16.5, 400)
    if not short:
        c.text(left, y + 412, "Slab and structural steel move with them.", 16.5, 400)
    # composer
    cy = y + tall - 70
    c.rect(x + 24, cy, wide - 48, 52, 26)
    c.line([(x + 48, cy + 26), (x + 62, cy + 26)], "soft", 2)
    c.line([(x + 55, cy + 19), (x + 55, cy + 33)], "soft", 2)
    c.text(x + 80, cy + 32, "Ask about your project", 16, 400, "faint")
    c.rect(x + wide - 68, cy + 8, 36, 36, 18, "ink")
    c.line([(x + wide - 50, cy + 35), (x + wide - 50, cy + 18)], "bg", 2.2)
    c.line([(x + wide - 57, cy + 25), (x + wide - 50, cy + 18), (x + wide - 43, cy + 25)], "bg", 2.2)
    if not short:
        c.text(w / 2, y + tall + 30, "Illustration with the sample project in examples/", 13, 400, "faint", "middle")
    return c


# --------------------------------------------------------------------------- how it connects

def connect(theme: str) -> Canvas:
    c = Canvas(theme, 872, "How it connects. Your AI app, for example Claude Desktop, Claude Code, Cursor or VS Code, talks to construction-mcp on your computer over the Model Context Protocol. "
                           "The server reads files in the project folder you choose. The app sends your question and the tool results to its AI model in the cloud. "
                           "A company kit folder adds your own rules, prompts, tables and tools. In the Max edition only, the server also reads from Procore, Autodesk, SharePoint, Google Drive, Box, Smartsheet, Jira, Asana, CompanyCam and your own APIs over HTTPS. ChatGPT cannot run a local server, so it cannot open your files through this.")
    heading(c, "How it connects", "One small server between your AI app and your project files.")

    # the model, in the cloud
    c.rect(60, 150, 320, 76, 20)
    c.text(220, 183, "AI model", 19, 600, anchor="middle")
    c.text(220, 208, "Claude, or your app's model · cloud", 14, 400, "soft", "middle")
    c.line([(220, 232), (220, 306)], "faint", head=True, tail=True)
    c.text(236, 266, "your question and", 13, 400, "soft")
    c.text(236, 284, "what the tools return", 13, 400, "soft")

    # the computer boundary
    c.rect(32, 290, 1136, 342, 30, "none", "line", "2 7", 1.5)
    c.pill(516, 277, "ON YOUR COMPUTER", "bg", "soft", 12, 168)

    # apps
    c.rect(60, 314, 320, 290, 22)
    c.text(86, 352, "Your AI app", 21, 600)
    for i, (name, how) in enumerate([("Claude Desktop", "one-click install"), ("Claude Code", "plugin"), ("Cursor", "config file"), ("VS Code", "config file"), ("Any MCP client", "stdio or HTTP")]):
        y = 388 + i * 42
        if i:
            c.line([(86, y - 18), (354, y - 18)], "track", 1)
        c.text(86, y + 6, name, 16, 500)
        c.text(354, y + 6, how, 13, 400, "soft", "end")

    # server
    c.rect(454, 362, 292, 194, 24, "blue")
    c.text(600, 410, "construction-mcp", 24, 700, "bg", "middle")
    c.text(600, 436, "reads, calculates, cites", 15, 400, "bg", "middle")
    c.rect(482, 458, 236, 1, 0, "faint")
    for i, text in enumerate(["Schedules · pay apps · bids", "Specs · contracts · drawings", "Logs · registers · takeoff"]):
        c.text(600, 489 + i * 23, text, 14, 500, "bg", "middle")

    # folder
    c.rect(820, 314, 320, 290, 22)
    c.text(846, 352, "Your project folder", 21, 600)
    c.text(846, 376, "Only the folders you pick", 14, 400, "soft")
    for i, (ext, what) in enumerate([("XER · XML", "P6 and MS Project"), ("XLSX · CSV", "pay apps, bids, logs"), ("PDF", "specs, contracts, drawings"), ("DOCX · EML", "reports and quotes")]):
        y = 412 + i * 46
        c.rect(846, y - 19, 104, 32, 9, "track")
        c.text(898, y + 2, ext, 12, 600, "ink", "middle")
        c.text(964, y + 2, what, 14, 400, "soft")

    c.line([(386, 459), (448, 459)], "blue", 2.2, head=True, tail=True)
    c.text(417, 445, "MCP", 13, 700, "blue", "middle")
    c.line([(814, 459), (752, 459)], "blue", 2.2, head=True)
    c.text(783, 445, "reads", 13, 700, "blue", "middle")

    # the company's own folder
    c.line([(600, 352), (600, 362)], "faint", 1.5)
    c.rect(454, 306, 292, 46, 14, "tint")
    c.text(600, 326, "Your company kit", 14, 600, anchor="middle")
    c.text(600, 343, "your rules, prompts, tables and tools", 12.5, 400, "soft", "middle")

    # online, max only
    centres = [144, 372, 600, 828, 1056]
    c.line([(600, 562), (600, 694)], "orange", 2, dash="5 6")
    c.line([(centres[0], 718), (centres[0], 694), (centres[-1], 694), (centres[-1], 718)], "orange", 2, dash="5 6")
    for x in centres[1:-1]:
        c.line([(x, 694), (x, 718)], "orange", 2, dash="5 6")
    c.pill(612, 656, "MAX EDITION ONLY · HTTPS · READ-ONLY", "bg", "orange", 12, 292)
    for x, name, what in zip(centres, ("Procore", "Autodesk", "Drives", "Trackers", "Your own API"),
                             ("RFIs, submittals, costs", "Construction Cloud / Forma", "SharePoint · Google · Box", "Smartsheet · Jira · more", "added in a JSON file")):
        c.rect(x - 106, 718, 212, 76, 18)
        c.text(x, 751, name, 18, 600, anchor="middle")
        c.text(x, 775, what, 12.5, 400, "soft", "middle")
    c.text(600, 838, "ChatGPT can’t run local servers. Hosted at a web address, it gets the calculators and reference tools, not your files.", 14, 400, "soft", "middle")
    return c


# --------------------------------------------------------------------------- one question

def flow(theme: str) -> Canvas:
    c = Canvas(theme, 430, "One question from start to finish: you ask what slipped and why; your AI app picks the schedule_compare tool; the server reads both schedule files on your computer and calculates; you get the answer, 10 working days, with the activities that caused it.")
    heading(c, "One question, start to finish", "The model chooses the tool. The arithmetic happens in code, not in its head.")
    steps = [("You ask", "“What slipped,", "and why?”", "In plain words"),
             ("The app picks", "schedule_", "compare", "A tool on the server"),
             ("The server works", "2 files read,", "dates compared", "On your computer"),
             ("You get", "10 working days", "and the 2 causes", "With activity names")]
    for i, (title, a, b, foot) in enumerate(steps):
        x = 48 + i * 284
        c.rect(x, 158, 252, 224, 22)
        c.rect(x + 24, 182, 34, 34, 17, "tint")
        c.text(x + 41, 205, str(i + 1), 16, 700, "blue", "middle")
        c.text(x + 24, 252, title, 15, 600, "soft")
        mono = i == 1
        c.text(x + 24, 292, a, 22 if mono else 24, 600, "ink", mono=mono, spacing=0 if mono else None)
        c.text(x + 24, 322, b, 22 if mono else 24, 600, "ink", mono=mono, spacing=0 if mono else None)
        c.text(x + 24, 357, foot, 14, 400, "faint")
        if i < 3:
            c.line([(x + 258, 270), (x + 278, 270)], "faint", 2, head=True)
    return c


# --------------------------------------------------------------------------- what you can ask

def jobs(theme: str) -> Canvas:
    c = Canvas(theme, 690, "What you can ask: is this schedule any good and what slipped; did the sub overbill; who is actually cheapest; what do I have to submit; what do I lose if I miss a notice; what changed in this drawing set; who is sitting on our RFIs; whose insurance has lapsed.")
    heading(c, "Eight jobs it does", "Say it the way you'd say it to a colleague.")
    tiles = [
        ("schedule", "“What slipped, and why?”", "P6 and MS Project: health check, update comparison"),
        ("money", "“Did the sub overbill?”", "Excel pay apps checked, rolled forward in your template"),
        ("scale", "“Who's actually cheapest?”", "Quotes collected and leveled, exclusions priced"),
        ("doc", "“What do I have to submit?”", "Submittal register with section, paragraph and page"),
        ("clock", "“What do I lose if I miss it?”", "Contract notice periods, quoted and dated"),
        ("layers", "“What changed in this set?”", "Sheets and notes compared, red and blue overlay"),
        ("shield", "“Whose insurance lapsed?”", "Certificates, lien waivers, overdue RFIs by person"),
        ("ruler", "“How much do I order?”", "Quantities, truck loads and bags, imperial or metric"),
    ]
    for i, (icon, ask, what) in enumerate(tiles):
        x, y = 48 + (i % 2) * 560, 154 + (i // 2) * 128
        c.rect(x, y, 544, 112, 22)
        c.rect(x + 24, y + 28, 56, 56, 16, "tint")
        c.icon(icon, x + 38, y + 42)
        c.text(x + 102, y + 52, ask, 21, 600)
        c.text(x + 102, y + 79, what, 14.5, 400, "soft")
    return c


# --------------------------------------------------------------------------- editions

def editions(theme: str) -> Canvas:
    c = Canvas(theme, 640, "Two editions. Offline: reads your chosen folders, no network, creates nothing. Max: also creates new files, reads from Procore, Autodesk, drives, trackers and your own APIs, and runs your own tools.")
    heading(c, "Two editions", "Start offline. Move up when you want it to make files or read your project system.")
    both = ["Everything in the eight jobs", "Opens only the folders you pick", "Shows its working and sources"]
    cards = [
        (150, "Offline", "Read-only. Nothing leaves through the server.", "green", [("yes", "No network code in the download"), ("yes", "Your rules, prompts and tables"), ("no", "Creates no files"), ("no", "No outside connections")]),
        (610, "Max", "Makes files and connects.", "orange", [("yes", "Word, Excel, pay app templates, XER"), ("yes", "Procore, SharePoint, Jira and more"), ("yes", "Your own APIs and tools"), ("yes", "Never overwrites a file")]),
    ]
    for x, name, sub, color, extra in cards:
        c.rect(x, 154, 440, 440, 28)
        c.text(x + 36, 214, name, 36, 700)
        c.text(x + 36, 244, sub, 15, 400, color)
        c.line([(x + 36, 272), (x + 404, 272)], "line", 1)
        for i, (state, label) in enumerate([("yes", b) for b in both] + extra):
            y = 308 + i * 40
            if state == "yes":
                c.line([(x + 38, y - 5), (x + 43, y), (x + 52, y - 11)], color if i >= 3 else "blue", 2.4)
            else:
                c.line([(x + 39, y - 6), (x + 51, y - 6)], "faint", 2.4)
            c.text(x + 68, y, label, 16, 400, "ink" if state == "yes" else "soft")
    return c


# --------------------------------------------------------------------------- six answers

def answers(theme: str) -> Canvas:
    c = Canvas(theme, 832, "Six questions and the answers from the sample project. Pay application: concrete's previous amount does not carry forward and steel is billed at 112.5 percent. "
                           "Bids: Birch quotes lowest at 185,500 dollars, but leveled it is 223,500 and Apex is cheapest at 222,000. Contract clause 7.2: notice of delay within 5 calendar days or the claim is waived. "
                           "Insurance: Birch Drywall's general liability expired on 1 March. RFIs: 3 overdue, 2 with the architect. Spec section 03 30 00: 5 submittals.")
    heading(c, "Six more answers", "All from the made-up sample project in examples/. Try them yourself.")
    cards = [
        ("Did the sub overbill?", "Yes, two problems.", ["Concrete: 45,000 shown as previous, was 30,000", "Structural steel billed at 112.5%"], "pay_app_compare"),
        ("Who's actually cheapest?", "Apex, at $222,000.", ["Birch quotes $185,500, the lowest", "With its exclusions priced: $223,500"], "bid_level"),
        ("How long to give notice of delay?", "5 calendar days.", ["Clause 7.2, page 1", "“failing which the claim is waived”"], "contract_notices"),
        ("Whose insurance has lapsed?", "Birch Drywall.", ["General liability expired 1 March 2026", "Checked as of 15 April 2026"], "compliance_expiry"),
        ("Who's sitting on our RFIs?", "3 are overdue.", ["Architect: 2, 47 days late between them", "Structural engineer: 1, 23 days late"], "log_aging"),
        ("What do I submit for concrete?", "5 submittals.", ["Product data, mix designs, shop drawings", "Material certificates, field test reports"], "submittal_register"),
    ]
    for i, (ask, answer, lines, tool) in enumerate(cards):
        x, y = 48 + (i % 2) * 560, 154 + (i // 2) * 218
        c.rect(x, y, 544, 202, 22)
        width = int(len(ask) * 7.6) + 40
        c.rect(x + 520 - width, y + 20, width, 36, 18, "tint")
        c.text(x + 520 - width / 2, y + 43, ask, 15, 400, anchor="middle")
        c.text(x + 28, y + 92, answer, 25, 700)
        for k, line in enumerate(lines):
            c.text(x + 28, y + 122 + k * 23, line, 15, 400, "soft")
        c.line([(x + 29, y + 176), (x + 33, y + 180), (x + 41, y + 172)], "green", 2)
        c.text(x + 50, y + 181, tool, 12, 400, "faint", mono=True)
    return c


def steps(c: Canvas, y: int, cards: list) -> None:
    """Four cards in a row joined by arrows: (label, line one, line two, foot)."""
    for i, (label, a, b, foot) in enumerate(cards):
        x = 48 + i * 284
        c.rect(x, y, 252, 176, 22)
        c.text(x + 24, y + 38, label, 14, 600, "soft")
        c.text(x + 24, y + 80, a, 20, 600)
        c.text(x + 24, y + 108, b, 20, 600)
        c.text(x + 24, y + 150, foot, 12.5, 400, "faint")
        if i < 3:
            c.line([(x + 258, y + 88), (x + 278, y + 88)], "faint", 2, head=True)


# --------------------------------------------------------------------------- a connected morning

def week(theme: str) -> Canvas:
    c = Canvas(theme, 424, "A connected morning in the Max edition: download this week's schedule from SharePoint, compare it with last week's, check which Procore RFIs are overdue, and save a Word summary as a new file. The connections have not been tried against live accounts.")
    heading(c, "Monday morning, connected", "Max edition. One request, four tools.")
    steps(c, 152, [("Fetch", "This week's schedule", "from SharePoint", "api_download"),
                   ("Compare", "What moved since", "last week", "schedule_compare"),
                   ("Chase", "Overdue RFIs", "from Procore", "procore_list, log_aging"),
                   ("Write", "A one-page summary", "in Word, as a new file", "save_document")])
    c.text(600, 378, "Needs connections you set up. Tested with simulated replies, not yet against live accounts.", 13, 400, "faint", "middle")
    return c


# --------------------------------------------------------------------------- company kit

def company(theme: str) -> Canvas:
    c = Canvas(theme, 424, "Make it yours: put your rules, prompts, tables, APIs and tools in one company kit folder, build it into one installer, and staff double-click it. No fork needed. APIs and tools need the Max edition.")
    heading(c, "Make it your company's", "One folder of your own. No fork, so taking updates stays easy.")
    steps(c, 152, [("You write", "House rules,", "prompts, tables", "company.json, prompts.json, CSVs"),
                   ("Add, in Max", "Your APIs and", "your own tools", "connections.json, tools/*.py"),
                   ("Build once", "One installer with", "your name on it", "build_bundles.py --company"),
                   ("Your team", "Double-click, pick", "a project folder", "Keys are entered by each person")])
    c.text(600, 378, "Passwords and keys never go in the kit. Keep the kit outside your project folders.", 13, 400, "faint", "middle")
    return c


# --------------------------------------------------------------------------- what goes where

def privacy(theme: str) -> Canvas:
    c = Canvas(theme, 480, "What goes where. On your computer: your files, which the server opens only in folders you pick. To your AI model: your question and what the tools return, which can include text from your files. Online, Max edition only: read requests to the services you connect.")
    heading(c, "What goes where", "Worth knowing before you point it at a real job.")
    columns = [
        ("Stays on your computer", "green", ["Your files, in the folders you pick", "The reading and the arithmetic", "New files it creates (Max)", "Hidden files are never opened"]),
        ("Goes to your AI model", "orange", ["Your question", "What the tools return", "Which can quote your files", "Including names, prices, page images"]),
        ("Goes online (Max only)", "orange", ["Read requests to services you connect", "Your sign-in, to that service only", "Nothing is changed over there", "Offline has no network code at all"]),
    ]
    for i, (title, color, lines) in enumerate(columns):
        x = 48 + i * 376
        c.rect(x, 154, 352, 272, 22)
        c.rect(x + 28, 184, 12, 12, 6, color)
        c.text(x + 52, 196, title, 19, 600)
        c.line([(x + 28, 222), (x + 324, 222)], "line", 1)
        for k, line in enumerate(lines):
            c.text(x + 28, 260 + k * 38, line, 15, 400)
    return c


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    for name, make in (("hero", hero), ("connect", connect), ("flow", flow), ("jobs", jobs), ("editions", editions),
                       ("answers", answers), ("week", week), ("company", company), ("privacy", privacy)):
        for theme in THEMES:
            (ASSETS / f"{name}-{theme}.svg").write_text(make(theme).svg(), encoding="utf-8")
    # source for the 1280 x 640 image GitHub shows when the repository is shared
    (ASSETS / "social-preview.svg").write_text(hero("light", 1280, 640).svg().replace('rx="24" fill', 'rx="0" fill', 1), encoding="utf-8")
    print("wrote", len(list(ASSETS.glob("*.svg"))), "graphics")


if __name__ == "__main__":
    main()
