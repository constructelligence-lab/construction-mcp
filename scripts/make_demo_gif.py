#!/usr/bin/env python3
"""Draw assets/demo.gif: "what slipped, and why?" asked in a chat, and the answer from two files in the folder.

The numbers come from running schedule_compare on examples/, so the picture cannot drift from the tool. The window
is a drawing of a generic chat assistant, not a capture of any product. Drawn at twice the size and scaled down so
type and corners stay smooth.

    uv run --no-project --with pillow python3 scripts/make_demo_gif.py [last-frame.png]
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from construction_mcp import files  # noqa: E402
from construction_mcp.schedule_tools import load, schedule_compare  # noqa: E402

files.configure([str(ROOT / "examples")])
OLD, NEW = "schedule-baseline.xer", "schedule-update-1.xer"
DIFF = schedule_compare({"old_path": OLD, "new_path": NEW})
BEFORE, AFTER = load(OLD)["activities"], load(NEW)["activities"]
QUESTION = "What slipped since the baseline, and why?"

W, H, S = 960, 640, 2
PAPER, INK, SOFT, FAINT, LINE, TINT, RED, GREEN, GREY = "#ffffff", "#0d0d0d", "#5d5d5d", "#8f8f8f", "#e5e5e5", "#f4f4f4", "#c4281c", "#0a7d55", "#cfcfcf"


def font(size: float, weight: str = "") -> ImageFont.FreeTypeFont:
    helvetica = Path("/System/Library/Fonts/HelveticaNeue.ttc")
    if helvetica.exists():
        return ImageFont.truetype(str(helvetica), int(size * S), index={"": 0, "bold": 1, "medium": 10}[weight])
    name = "DejaVuSans-Bold.ttf" if weight else "DejaVuSans.ttf"
    for folder in ("/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts"):
        if (Path(folder) / name).exists():
            return ImageFont.truetype(str(Path(folder) / name), int(size * S))
    return ImageFont.load_default(size * S)


class Pen:
    """Draws in 960 x 640 units onto the double-size picture."""

    def __init__(self, image: Image.Image):
        self.d = ImageDraw.Draw(image)

    def box(self, x, y, w, h, r=0, fill=None, outline=None, width=1):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], r * S, fill=fill, outline=outline, width=int(width * S))

    def text(self, x, y, s, size=17, weight="", fill=INK, anchor="ls"):
        self.d.text((x * S, y * S), s, font=font(size, weight), fill=fill, anchor=anchor)

    def length(self, s, size, weight=""):
        return font(size, weight).getlength(s) / S

    def line(self, points, fill, width=2):
        self.d.line([(x * S, y * S) for x, y in points], fill=fill, width=int(width * S), joint="curve")


def day(text: str) -> str:
    d = date.fromisoformat(text)
    return f"{d.day} {d:%B}"


def reasons() -> list[tuple[str, str, int]]:
    out = []
    for driver in sorted(DIFF["likely_drivers"], key=lambda r: r["id"]):
        k = driver["id"]
        was, now = int(BEFORE[k]["original_duration"]), int(AFTER[k]["original_duration"])
        why = f"duration grew from {was} to {now} days" if "duration changed" in driver["what_changed"] else f"finished {driver['working_days']} days late"
        out.append((AFTER[k]["name"], why, driver["days_added_here"]))
    return out


REASONS = reasons()


# ------------------------------------------------------------------ pieces, each drawn on its own so it can fade in

def header(p: Pen):
    p.text(32, 36, "construction-mcp", 17, "bold")
    p.text(928, 36, "Illustration · sample data", 13, fill=FAINT, anchor="rs")


def welcome(p: Pen):
    p.text(480, 236, "What can I check for you?", 34, "bold", anchor="ms")
    names = [OLD, NEW]
    p.text(480, 292, "In your project folder", 14, fill=FAINT, anchor="ms")
    for i, name in enumerate(names):
        x = 480 - 252 + i * 258
        p.box(x, 310, 246, 52, 14, PAPER, LINE, 1)
        p.box(x + 10, 320, 32, 32, 8, INK)
        p.text(x + 26, 340, "XER", 10, "bold", PAPER, "ms")
        p.text(x + 54, 341, name, 14, "medium")


def composer(p: Pen, typed: str = "", ready: bool = False):
    p.box(110, 560, 740, 54, 27, PAPER, LINE, 1.5)
    p.line([(134, 587), (150, 587)], SOFT)
    p.line([(142, 579), (142, 595)], SOFT)
    p.text(168, 593, typed or "Ask about your project", 17, fill=INK if typed else FAINT)
    if typed and not ready:
        x = 170 + p.length(typed, 17)
        p.line([(x, 576), (x, 598)], INK, 1.5)
    p.box(804, 568, 38, 38, 19, INK if typed else GREY)
    p.line([(823, 596), (823, 579)], PAPER, 2.4)
    p.line([(815, 587), (823, 579), (831, 587)], PAPER, 2.4)


def bubble(p: Pen):
    width = p.length(QUESTION, 17) + 44
    p.box(850 - width, 66, width, 46, 23, TINT)
    p.text(850 - width + 22, 95, QUESTION, 17)


def tool(p: Pen, done: bool, spin: int = 0):
    label = "Read 2 files in your project folder  ·  schedule_compare" if done else "Reading 2 files in your project folder"
    width = p.length(label, 13) + 52
    p.box(110, 132, width, 32, 16, PAPER, LINE, 1)
    if done:
        p.line([(124, 148), (128, 152), (136, 144)], GREEN)
    else:
        p.d.arc([123 * S, 141 * S, 137 * S, 155 * S], spin, spin + 270, fill=SOFT, width=2 * S)
    p.text(146, 153, label, 13, fill=SOFT)


def finish(p: Pen):
    p.text(110, 206, f"The finish slipped {DIFF['finish_moved_working_days']} working days,", 28, "bold")
    p.text(110, 241, f"from {day(DIFF['old']['finish'])} to {day(DIFF['new']['finish'])}.", 28, "bold")


def lead(p: Pen):
    p.text(110, 280, "Two things on the driving path caused it:" if len(REASONS) == 2 else "What caused it:", 17)


def reason(n: int):
    def draw(p: Pen):
        name, why, added = REASONS[n]
        y = 314 + n * 32
        p.box(114, y - 9, 6, 6, 3, INK)
        p.text(132, y, f"{name}: {why}", 17)
        x = 144 + p.length(f"{name}: {why}", 17)
        p.box(x, y - 17, 50, 23, 11.5, "#fdecea")
        p.text(x + 25, y - 1, f"+{added} d", 12, "bold", RED, "ms")
    return draw


def chart(grow: float):
    def draw(p: Pen):
        keys = ["A1010", "A1020", "A1040", "A1050"]
        first = min(BEFORE[k]["forecast_start"] for k in keys)
        last = max(AFTER[k]["forecast_finish"] or AFTER[k]["actual_finish"] for k in keys)
        span = (last - first).days or 1
        at = lambda when: 280 + (when - first).days / span * 544
        p.box(110, 372, 740, 164, 16, PAPER, LINE, 1)
        p.text(130, 398, "Driving path", 13, "bold")
        p.box(672, 389, 12, 8, 3, GREY)
        p.text(690, 398, "planned", 12, fill=SOFT)
        p.box(764, 389, 12, 8, 3, RED)
        p.text(782, 398, "now", 12, fill=SOFT)
        for n, k in enumerate(keys):
            y = 424 + n * 29
            a, b = BEFORE[k], AFTER[k]
            p.text(130, y + 5, a["name"], 13, fill=SOFT)
            p.box(at(a["forecast_start"]), y - 9, max(at(a["forecast_finish"]) - at(a["forecast_start"]), 8), 8, 4, GREY)
            start, end = at(b["actual_start"] or b["forecast_start"]), at(b["actual_finish"] or b["forecast_finish"])
            p.box(start, y + 1, max((end - start) * grow, 8), 8, 4, RED)
    return draw


def footer(p: Pen):
    p.text(480, 636, "Free and open source. The offline edition runs on your computer.", 12.5, fill=FAINT, anchor="ms")


# ------------------------------------------------------------------ animation

def render(layers) -> Image.Image:
    """layers: (draw, opacity, pixels it still has to rise)."""
    image = Image.new("RGBA", (W * S, H * S), PAPER)
    for draw, opacity, rise in layers:
        if opacity >= 1:
            draw(Pen(image))
            continue
        layer = Image.new("RGBA", image.size, (255, 255, 255, 0))
        draw(Pen(layer))
        layer.putalpha(layer.getchannel("A").point(lambda a: int(a * max(opacity, 0))))
        image.alpha_composite(layer, (0, rise * S))
    return image.convert("RGB").resize((W, H), Image.LANCZOS)


def main() -> None:
    frames: list[tuple[Image.Image, int]] = []
    shown: list = [(header, 1, 0)]

    def hold(ms: int, *extra):
        frames.append((render(shown + [(d, 1, 0) for d in extra]), ms))

    def enter(draw, *extra, steps: int = 5):
        for i in range(1, steps):
            ease = 1 - (1 - i / steps) ** 3
            frames.append((render(shown + [(draw, ease, round(14 * (1 - ease)))] + [(d, 1, 0) for d in extra]), 50))
        shown.append((draw, 1, 0))

    enter(welcome, composer)
    hold(1900, composer)
    for n in range(2, len(QUESTION) + 2, 2):
        hold(75, lambda p, n=n: composer(p, QUESTION[:n]))
    hold(600, lambda p: composer(p, QUESTION, True))
    del shown[1:]
    enter(bubble, composer)
    for i in range(8):
        hold(130, composer, lambda p, i=i: tool(p, False, i * 60))
    shown.append((lambda p: tool(p, True), 1, 0))
    enter(finish, composer)
    hold(1500, composer)
    enter(lead, composer)
    for n in range(len(REASONS)):
        enter(reason(n), composer)
        hold(800, composer)
    for i in range(0, 9):
        hold(60, composer, chart(1 - (1 - i / 8) ** 3))
    shown.append((chart(1), 1, 0))
    hold(900, composer)
    enter(footer, composer)
    hold(8400, composer)

    palette = frames[-1][0].quantize(colors=96, dither=Image.Dither.NONE)
    images = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f, _ in frames]
    colours, page = images[0].getpalette(), images[0].getpixel((5, 5))
    colours[page * 3:page * 3 + 3] = [255, 255, 255]  # median cut leaves the page slightly grey
    for image in images:
        image.putpalette(colours)
    out = ROOT / "assets" / "demo.gif"
    images[0].save(out, save_all=True, append_images=images[1:], duration=[t for _, t in frames], loop=0, optimize=True)
    if len(sys.argv) > 1:
        frames[-1][0].save(sys.argv[1], "PNG")
    print(f"{out.relative_to(ROOT)}  {out.stat().st_size // 1024} KB  {sum(t for _, t in frames) / 1000:.1f} s  {len(frames)} frames")


if __name__ == "__main__":
    main()
