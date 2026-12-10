#!/usr/bin/env python3
"""Draw assets/demo.gif: two schedules put in the project folder, "what slipped, and why?", and the answer.

The numbers come from running schedule_compare on examples/, so the picture cannot drift from the tool. The
window is a drawing of a generic chat assistant, not a capture of any product.

    uv run --no-project --with pillow python3 scripts/make_demo_gif.py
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

W, H = 960, 640
PAPER, INK, MUTED, LINE, PANEL, BLUE, RED, GREY = "#ffffff", "#16181d", "#6b7280", "#e2e5ea", "#f4f5f7", "#1f6feb", "#c93c37", "#c7ccd4"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    names = ["Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["Arial.ttf", "DejaVuSans.ttf"]
    for folder in ("/System/Library/Fonts/Supplemental", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts"):
        for name in names:
            if (Path(folder) / name).exists():
                return ImageFont.truetype(str(Path(folder) / name), size)
    return ImageFont.load_default(size)


def day(text: str) -> str:
    d = date.fromisoformat(text)
    return f"{d.day} {d:%b}"


def chip(draw: ImageDraw.ImageDraw, x: int, y: int, name: str) -> None:
    draw.rectangle([x, y, x + 300, y + 58], fill=PAPER, outline=LINE, width=2)
    draw.rectangle([x + 12, y + 10, x + 50, y + 48], fill=BLUE)
    draw.text((x + 31, y + 29), "XER", font=font(13, True), fill=PAPER, anchor="mm")
    draw.text((x + 62, y + 29), name, font=font(17), fill=INK, anchor="lm")


def frame(files_at: float = 0, typed: int = 0, sent: bool = False, working: bool = False, step: int = 0) -> Image.Image:
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 52], fill=PANEL)
    d.line([0, 52, W, 52], fill=LINE, width=2)
    d.text((24, 26), "construction-mcp", font=font(19, True), fill=INK, anchor="lm")
    d.text((W - 24, 26), "Illustration · sample data", font=font(14), fill=MUTED, anchor="rm")
    question = "What slipped, and why?"
    if not sent:
        d.text((W / 2, 150), "Drop two schedules in your project folder", font=font(31, True), fill=INK, anchor="mm")
        d.text((W / 2, 192), "Last month's and this month's", font=font(19), fill=MUTED, anchor="mm")
        d.rectangle([150, 250, 330, 274], fill=PANEL, outline=GREY, width=2)
        d.text((164, 262), "Project folder", font=font(14, True), fill=MUTED, anchor="lm")
        d.rectangle([150, 273, W - 150, 420], outline=GREY, width=2)
        if files_at > 0:
            ease = 1 - (1 - min(files_at, 1)) ** 3
            y = int(60 + (306 - 60) * ease)
            chip(d, 170, y, OLD)
            chip(d, 490, y, NEW)
        d.rectangle([60, 540, W - 60, 604], outline=BLUE if typed else LINE, width=2)
        d.text((84, 572), question[:typed] if typed else "Ask about your files…", font=font(21), fill=INK if typed else MUTED, anchor="lm")
        return img

    chip(d, W - 664, 72, OLD)
    chip(d, W - 340, 72, NEW)
    d.rectangle([W - 340, 142, W - 40, 190], fill=BLUE)
    d.text((W - 190, 166), question, font=font(19), fill=PAPER, anchor="mm")
    if working or step:
        d.polygon([(42, 208), (42, 220), (52, 214)], fill=MUTED)
        d.text((60, 214), "schedule_compare" + ("  …" if working else ""), font=font(15), fill=MUTED, anchor="lm")
    if step >= 1:
        moved = DIFF["finish_moved_working_days"]
        d.text((40, 258), f"The finish slipped {moved} working days.", font=font(32, True), fill=RED, anchor="lm")
        d.text((40, 296), f"{day(DIFF['old']['finish'])} → {day(DIFF['new']['finish'])}", font=font(20), fill=MUTED, anchor="lm")
    reasons = []
    for driver in sorted(DIFF["likely_drivers"], key=lambda r: r["id"]):
        k = driver["id"]
        was, now = int(BEFORE[k]["original_duration"]), int(AFTER[k]["original_duration"])
        if "duration changed" in driver["what_changed"]:
            why = f"duration grew from {was} to {now} days"
        else:
            why = f"finished {driver['working_days']} days late"
        reasons.append((AFTER[k]["name"], why, driver["days_added_here"]))
    if step >= 2:
        d.text((40, 342), "Why", font=font(18, True), fill=INK, anchor="lm")
    for n, (name, why, added) in enumerate(reasons):
        if step >= 3 + n:
            y = 376 + n * 36
            d.rectangle([40, y - 13, 100, y + 13], fill=RED)
            d.text((70, y), f"+{added} d", font=font(15, True), fill=PAPER, anchor="mm")
            d.text((116, y), f"{name}: {why}", font=font(19), fill=INK, anchor="lm")
    if step >= 3 + len(reasons):
        # the driving path, planned (grey) against now (red)
        keys = ["A1010", "A1020", "A1040", "A1050"]
        starts = [BEFORE[k]["forecast_start"] for k in keys]
        first, last = min(starts), max(AFTER[k]["forecast_finish"] or AFTER[k]["actual_finish"] for k in keys)
        span = (last - first).days or 1
        x = lambda when: 250 + int((when - first).days / span * 660)
        d.text((40, 462), "Driving path", font=font(15, True), fill=INK, anchor="lm")
        d.text((W - 40, 462), "grey = planned   red = now", font=font(14), fill=MUTED, anchor="rm")
        for n, k in enumerate(keys):
            y = 490 + n * 28
            a, b = BEFORE[k], AFTER[k]
            d.text((40, y), a["name"], font=font(14), fill=MUTED, anchor="lm")
            d.rectangle([x(a["forecast_start"]), y - 9, x(a["forecast_finish"]), y - 1], fill=GREY)
            d.rectangle([x(b["actual_start"] or b["forecast_start"]), y + 1, x(b["actual_finish"] or b["forecast_finish"]), y + 9], fill=RED)
    if step >= 4 + len(reasons):
        d.rectangle([0, H - 40, W, H], fill=INK)
        d.text((W / 2, H - 20), "Free and open source. The offline edition runs on your computer.", font=font(16, True), fill=PAPER, anchor="mm")
    return img


def main() -> None:
    frames: list[tuple[Image.Image, int]] = [(frame(), 900)]
    frames += [(frame(files_at=i / 12), 70) for i in range(1, 13)]
    frames += [(frame(files_at=1), 900)]
    question = "What slipped, and why?"
    frames += [(frame(files_at=1, typed=n), 90) for n in range(1, len(question) + 1)]
    frames += [(frame(files_at=1, typed=len(question)), 700), (frame(sent=True), 500), (frame(sent=True, working=True), 1100)]
    pauses = {1: 2200, 2: 600, 3: 1500, 4: 1700, 5: 2200}
    steps = 4 + len(DIFF["likely_drivers"])
    for step in range(1, steps + 1):
        frames.append((frame(sent=True, step=step), pauses.get(step, 4200) if step < steps else 4200))
    images = [f.quantize(colors=64, dither=Image.Dither.NONE) for f, _ in frames]
    out = ROOT / "assets" / "demo.gif"
    images[0].save(out, save_all=True, append_images=images[1:], duration=[t for _, t in frames], loop=0, optimize=True)
    frames[-1][0].save(sys.argv[1] if len(sys.argv) > 1 else "/dev/null", "PNG")
    print(f"{out.relative_to(ROOT)}  {out.stat().st_size // 1024} KB  {sum(t for _, t in frames) / 1000:.1f} s")


if __name__ == "__main__":
    main()
