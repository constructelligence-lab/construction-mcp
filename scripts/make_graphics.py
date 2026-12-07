#!/usr/bin/env python3
"""Regenerates the diagrams in assets/ (light and dark SVG). Run from anywhere: python3 scripts/make_graphics.py
No dependencies. Diagrams that show data read it from this repository, so they cannot drift."""
# ── svg kit: a small, dependency-free set of helpers for clean, Apple-style diagrams ─────────────────────────
# Light and dark themes, system font stack, soft cards, Apple system colours. Every graphic is generated, so it
# can be reproduced and, where it shows data, regenerated from that data.
from __future__ import annotations

import html
from pathlib import Path

SANS = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Segoe UI", Inter, Helvetica, Arial, sans-serif'
MONO = 'ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, monospace'

THEMES = {
    "light": dict(
        bg0="#fbfbfd", bg1="#f2f2f7", card="#ffffff", edge="#e5e5ea", text="#1d1d1f", sub="#6e6e73", faint="#aeaeb2",
        track="#e8e8ed", shadow=0.07, chip="#f5f5f7",
        blue="#007aff", green="#34c759", orange="#ff9500", pink="#ff2d55", purple="#af52de", teal="#30b0c7",
        indigo="#5856d6", yellow="#d4a000", red="#ff3b30", mint="#00a99d", cyan="#32ade6", brown="#a2845e",
        ink=dict(blue="#0062cc", green="#248a3d", orange="#b25000", pink="#d30f45", purple="#8944ab", teal="#00809a",
                 indigo="#4a48c0", yellow="#8a6500", red="#d70015", mint="#007a72", cyan="#0071a4", brown="#7f6a4d", faint="#6e6e73"),
    ),
    "dark": dict(
        bg0="#1c1c1e", bg1="#000000", card="#2c2c2e", edge="#3a3a3c", text="#f5f5f7", sub="#a1a1a6", faint="#636366",
        track="#3a3a3c", shadow=0.5, chip="#38383a",
        blue="#0a84ff", green="#30d158", orange="#ff9f0a", pink="#ff375f", purple="#bf5af2", teal="#40c8e0",
        indigo="#5e5ce6", yellow="#ffd60a", red="#ff453a", mint="#63e6e2", cyan="#64d2ff", brown="#ac8e68",
        ink=dict(blue="#0a84ff", green="#30d158", orange="#ff9f0a", pink="#ff375f", purple="#bf5af2", teal="#40c8e0",
                 indigo="#7d7aff", yellow="#ffd60a", red="#ff453a", mint="#63e6e2", cyan="#64d2ff", brown="#ac8e68", faint="#a1a1a6"),
    ),
}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return lines


def text_width(s: str, size: float, mono: bool = False, weight: int = 400) -> float:
    k = 0.60 if mono else (0.56 if weight < 600 else 0.585)
    return len(s) * size * k


class Canvas:
    def __init__(self, w: int, h: int, theme: str, title: str, desc: str, radius: int = 28):
        self.w, self.h, self.t, self.name = w, h, THEMES[theme], theme
        self.title, self.desc, self.radius = title, desc, radius
        self.parts: list[str] = []
        self.defs: list[str] = []

    # primitives ---------------------------------------------------------------------------------------------
    def add(self, s: str):
        self.parts.append(s)

    def text(self, x, y, s, size=16, weight=400, fill=None, anchor="start", mono=False, opacity=None, spacing=None):
        fill = fill or self.t["text"]
        fam = MONO if mono else SANS
        extra = (f' opacity="{opacity}"' if opacity is not None else "") + (f' letter-spacing="{spacing}"' if spacing is not None else "")
        self.add(f'<text x="{x}" y="{y}" font-family=\'{fam}\' font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{esc(s)}</text>')

    def lines(self, x, y, rows: list[str], size=15, weight=400, fill=None, anchor="start", lh=1.35, mono=False):
        for i, row in enumerate(rows):
            self.text(x, y + i * size * lh, row, size, weight, fill, anchor, mono)

    def rect(self, x, y, w, h, r=16, fill=None, stroke=None, sw=1, shadow=False, opacity=None):
        fill = fill or self.t["card"]
        attrs = f'fill="{fill}"' + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "") + (f' opacity="{opacity}"' if opacity is not None else "") + (' filter="url(#sh)"' if shadow else "")
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" {attrs}/>')

    def card(self, x, y, w, h, r=20, fill=None):
        # Default cards: soft vertical fill and a gradient hairline (lit top edge in dark mode).
        self.rect(x, y, w, h, r, fill=fill or "url(#cf)", stroke="url(#ce)", shadow=True)

    def dot(self, cx, cy, r, color):
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>')

    def pill(self, x, y, label, color=None, size=13, weight=600, mono=False, pad=12, h=None, fill=None, anchor="start", text_fill=None):
        w = text_width(label, size, mono, weight) + pad * 2
        h = h or size + 14
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        color = color or self.t["sub"]
        self.rect(x0, y, w, h, r=h / 2, fill=fill or self.t["chip"])
        self.text(x0 + w / 2, y + h / 2 + size * 0.35, label, size, weight, text_fill or color, "middle", mono)
        return w

    def badge(self, x, y, label, color, size=12):
        w = text_width(label, size, False, 700) + 18
        self.rect(x, y, w, size + 10, r=(size + 10) / 2, fill=color, opacity=0.14)
        self.text(x + w / 2, y + (size + 10) / 2 + size * 0.35, label, size, 700, color, "middle")
        return w

    def arrow(self, x1, y1, x2, y2, color=None, sw=2, head=7):
        color = color or self.t["faint"]
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        bx, by = x2 - math.cos(a) * 1.5, y2 - math.sin(a) * 1.5
        self.add(f'<line x1="{x1}" y1="{y1}" x2="{bx}" y2="{by}" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>')
        p1 = (x2 - head * math.cos(a - 0.5), y2 - head * math.sin(a - 0.5))
        p2 = (x2 - head * math.cos(a + 0.5), y2 - head * math.sin(a + 0.5))
        self.add(f'<path d="M{p1[0]:.1f} {p1[1]:.1f} L{x2} {y2} L{p2[0]:.1f} {p2[1]:.1f}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')

    def elbow(self, x1, y1, x2, y2, color=None, sw=2):
        """Right, then up/down, then right into the target, with rounded corners."""
        color = color or self.t["faint"]
        mid = (x1 + x2) / 2
        r = min(10, abs(y2 - y1) / 2)
        sgn = 1 if y2 > y1 else -1
        d = f"M{x1} {y1} H{mid - r} Q{mid} {y1} {mid} {y1 + sgn * r} V{y2 - sgn * r} Q{mid} {y2} {mid + r} {y2} H{x2 - 2}"
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>')
        self.add(f'<path d="M{x2 - 7} {y2 - 4} L{x2} {y2} L{x2 - 7} {y2 + 4}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')

    # output -------------------------------------------------------------------------------------------------
    def svg(self) -> str:
        t, dark = self.t, self.name == "dark"
        # kit v2: layered shadow, gradient card fill and hairline, faint two-colour glow behind everything.
        a1, a2 = (0.55, 0.6) if dark else (0.075, 0.06)
        glow = (0.2, 0.12) if dark else (0.07, 0.05)
        card_top, card_bot = (("#323234", "#28282a") if dark else ("#ffffff", "#fcfcfd"))
        edge_top, edge_bot = (("#5a5a5e", "#323234") if dark else ("#e3e3e8", "#d6d6dc"))
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-labelledby="t d">'
            f'<title id="t">{esc(self.title)}</title><desc id="d">{esc(self.desc)}</desc>'
            f'<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bg0"]}"/><stop offset="1" stop-color="{t["bg1"]}"/></linearGradient>'
            f'<radialGradient id="g1" cx="0.12" cy="0" r="0.75"><stop offset="0" stop-color="{t["blue"]}" stop-opacity="{glow[0]}"/><stop offset="1" stop-color="{t["blue"]}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="g2" cx="0.95" cy="0.05" r="0.6"><stop offset="0" stop-color="{t["purple"]}" stop-opacity="{glow[1]}"/><stop offset="1" stop-color="{t["purple"]}" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="cf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{card_top}"/><stop offset="1" stop-color="{card_bot}"/></linearGradient>'
            f'<linearGradient id="ce" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{edge_top}"/><stop offset="1" stop-color="{edge_bot}"/></linearGradient>'
            f'<filter id="sh" x="-10%" y="-12%" width="120%" height="140%">'
            f'<feGaussianBlur in="SourceAlpha" stdDeviation="14" result="b1"/><feOffset in="b1" dy="10" result="o1"/>'
            f'<feComponentTransfer in="o1" result="s1"><feFuncA type="linear" slope="{a1}"/></feComponentTransfer>'
            f'<feGaussianBlur in="SourceAlpha" stdDeviation="1" result="b2"/><feOffset in="b2" dy="1" result="o2"/>'
            f'<feComponentTransfer in="o2" result="s2"><feFuncA type="linear" slope="{a2}"/></feComponentTransfer>'
            f'<feMerge><feMergeNode in="s1"/><feMergeNode in="s2"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
            + "".join(self.defs)
            + "</defs>"
            f'<rect width="{self.w}" height="{self.h}" rx="{self.radius}" fill="url(#bg)"/>'
            f'<rect width="{self.w}" height="{self.h}" rx="{self.radius}" fill="url(#g1)"/>'
            f'<rect width="{self.w}" height="{self.h}" rx="{self.radius}" fill="url(#g2)"/>'
            f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="{self.radius}" fill="none" stroke="{t["edge"]}"/>'
        )
        return head + "".join(self.parts) + "</svg>\n"


def header(c: Canvas, title: str, subtitle: str, x=56, y=82, size=40):
    # Display type: tight tracking on the title, as Apple sets large headlines.
    c.text(x, y, title, size, 700, c.t["text"], spacing=round(-size * 0.022, 2))
    c.text(x, y + 34, subtitle, 18, 400, c.t["sub"], spacing=-0.1)


def build(out: Path, name: str, make, *args):
    """make(theme) -> Canvas. Writes <name>-light.svg and <name>-dark.svg."""
    out.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        (out / f"{name}-{theme}.svg").write_text(make(theme, *args).svg(), encoding="utf-8")


def picture(name: str, alt: str, folder="assets", width="100%") -> str:
    return (
        f'<p align="center">\n  <picture>\n'
        f'    <source media="(prefers-color-scheme: dark)" srcset="{folder}/{name}-dark.svg">\n'
        f'    <img src="{folder}/{name}-light.svg" alt="{esc(alt)}" width="{width}">\n'
        f'  </picture>\n</p>\n'
    )


def make_cpm(theme, result, names):
    acts = {a["id"]: a for a in result["activities"]}
    preds = result["_preds"]
    level = {}
    for a in result["activities"]:
        level[a["id"]] = max([level[p] + 1 for p in preds.get(a["id"], [])], default=0)
    cols = max(level.values()) + 1
    W = 1200
    nw, nh = 176, 86
    colx = {l: 56 + l * ((W - 112 - nw) / (cols - 1)) for l in range(cols)}
    byl = {}
    for a in result["activities"]:
        byl.setdefault(level[a["id"]], []).append(a["id"])
    crit = set(result["critical_path"])
    # critical activities on the top row, so the path reads as a line
    rowy = {}
    for l, ids in byl.items():
        ids.sort(key=lambda i: (i not in crit, i))
        for r, i in enumerate(ids):
            rowy[i] = 210 + r * 120
    H = 210 + (max(len(v) for v in byl.values())) * 120 + 90
    c = Canvas(W, H, theme, "A critical path worked by construction-mcp",
               f"Six activities. The critical path is {' to '.join(result['critical_path'])}, {result['project_duration']} days; the other activities have {max(a['total_float'] for a in result['activities'])} days of float. These figures are the output of the critical_path tool.")
    t = c.t
    c.text(56, 84, "What critical_path returns", 40, 700, spacing=-0.7)
    c.text(56, 118, f"{len(acts)} activities, {result['project_duration']:g} days. The red path cannot slip; the rest has float.", 18, 400, t["sub"])
    pos = {i: (colx[level[i]], rowy[i]) for i in acts}
    for i in acts:
        for p in preds.get(i, []):
            x1, y1 = pos[p][0] + nw, pos[p][1] + nh / 2
            x2, y2 = pos[i][0], pos[i][1] + nh / 2
            is_crit = p in crit and i in crit
            col = t["red"] if is_crit else t["faint"]
            if abs(y1 - y2) < 1:
                c.arrow(x1, y1, x2 - 2, y2, col, 3 if is_crit else 2, 8)
            else:
                c.elbow(x1, y1, x2, y2, col, 3 if is_crit else 2)
    for i, a in acts.items():
        x, y = pos[i]
        on = i in crit
        c.card(x, y, nw, nh, 18)
        if on:
            c.rect(x, y, nw, nh, r=18, fill=t["red"], opacity=0.10)
            c.rect(x, y, nw, nh, r=18, fill="none", stroke=t["red"], sw=2)
        c.text(x + 18, y + 30, names[i], 16, 700)
        c.text(x + 18, y + 52, f"{a['duration']:g} days", 13.5, 500, t["sub"])
        fl = a["total_float"]
        c.badge(x + 18, y + 60, "critical" if on else f"{fl:g} days float", t["red"] if on else t["green"], 11.5)
    c.card(56, H - 78, W - 112, 46, 16)
    c.text(80, H - 48, f"project_duration: {result['project_duration']:g}", 14, 600, t["text"], mono=True)
    c.text(W - 80, H - 48, "Early and late dates, total and free float, loops and open ends are all in the answer.", 13.5, 400, t["sub"], "end")
    return c


def make_mcp_tools(theme):
    W, H = 1200, 620
    c = Canvas(W, H, theme, "The tools in construction-mcp",
               "21 tools in four groups: seven reference lookups, eight calculators, three schedule and money tools, and three for project records. Offline, no dependencies, stdio or HTTP.")
    t = c.t
    c.text(56, 84, "21 tools. Offline. No dependencies.", 40, 700, spacing=-0.7)
    c.text(56, 118, "The reference data and arithmetic a language model would otherwise guess at.", 18, 400, t["sub"])
    x = 56
    for label, col in (("No outbound network", "green"), ("stdio and HTTP", "blue"), ("5 prompts", "purple"), ("8 datasets", "orange")):
        w = text_width(label, 13, False, 600) + 40
        c.rect(x, 148, w, 28, r=14, fill=t["chip"])
        c.dot(x + 15, 162, 4.5, t[col])
        c.text(x + 28, 167, label, 13, 600, t["text"])
        x += w + 10
    groups = [
        ("Reference lookups", "blue", ["lookup_cost_code", "define_term", "waste_factor", "pay_unit", "trade_sequence", "metric_formula", "convert_units"], "Cost codes, terms, waste, pay units"),
        ("Calculators", "green", ["concrete_volume", "rebar_weight", "masonry_units", "asphalt_tonnage", "earthwork_volume", "earned_value", "retainage", "markup_margin"], "Quantities, earned value, markup"),
        ("Schedule and money", "orange", ["critical_path", "pay_application", "change_order_markup"], "CPM, pay apps, change orders"),
        ("Project records", "purple", ["schema_describe", "records_validate", "records_trace"], "Validate and trace RFIs to costs"),
    ]
    gw, gap = 536, 16
    spots = [(56, 200, 196), (56 + gw + gap, 200, 196), (56, 200 + 196 + gap, 172), (56 + gw + gap, 200 + 196 + gap, 172)]
    for (name, col, tools, sub), (x, y, gh) in zip(groups, spots):
        c.card(x, y, gw, gh, 22)
        c.dot(x + 30, y + 36, 7, t[col])
        c.text(x + 48, y + 42, name, 20, 700)
        c.text(x + gw - 24, y + 42, f"{len(tools)} tools", 13, 600, t["sub"], "end")
        c.text(x + 24, y + 68, sub, 14, 400, t["sub"])
        cols = 2 if len(tools) > 4 else 1
        per = (len(tools) + cols - 1) // cols
        for i, tool in enumerate(tools):
            c.text(x + 24 + (i // per) * 250, y + 100 + (i % per) * 24, tool, 14, 500, t["text"], mono=True)
    return c


def cpm_example():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from construction_mcp import tools
    acts = [{"id": "A", "duration": 3}, {"id": "B", "duration": 4, "predecessors": ["A"]}, {"id": "C", "duration": 2, "predecessors": ["A"]},
            {"id": "D", "duration": 5, "predecessors": ["B"]}, {"id": "E", "duration": 3, "predecessors": ["C"]}, {"id": "F", "duration": 2, "predecessors": ["D", "E"]}]
    result = tools.critical_path({"activities": acts})
    result["_preds"] = {a["id"]: a.get("predecessors", []) for a in acts}
    names = {"A": "Mobilise", "B": "Excavate", "C": "Order steel", "D": "Foundations", "E": "Fabricate steel", "F": "Erect"}
    return result, names


if __name__ == "__main__":
    HERE = Path(__file__).resolve().parent.parent
    out = HERE / "assets"
    build(out, "tools", make_mcp_tools)
    result, names = cpm_example()
    build(out, "critical-path", make_cpm, result, names)
