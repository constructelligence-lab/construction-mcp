"""What changed between two drawing sets: sheets added and removed, notes changed, and a coloured overlay."""

from __future__ import annotations

import io
import re
from collections import Counter
from typing import Any

from . import files, office
from .common import tool
from .protocol import ToolError

NUMBER = re.compile(r"(?<![\w.\-])([A-Z]{1,2}[-.]?\d{1,2}\.?\d{2}[A-Z]?)(?![\w.\-])")
MAX_SHEETS = 600


def _sheet_number(page: Any, text: str) -> str | None:
    """The number in the title block: the match nearest the bottom right as the sheet is viewed."""
    box = page.mediabox
    width, height = float(box.width) or 1, float(box.height) or 1
    turn = (page.get("/Rotate") or 0) % 360
    found: list[tuple[float, str]] = []

    def visit(chunk: str, cm: list, tm: list, font: Any, size: float) -> None:
        for number in NUMBER.findall(chunk or ""):
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            u, v = x / width, y / height
            right, down = {0: (u, 1 - v), 90: (v, u), 180: (1 - u, v), 270: (1 - v, 1 - u)}.get(turn, (u, 1 - v))
            found.append((right + down, number))

    try:
        page.extract_text(visitor_text=visit)
    except Exception:
        pass
    if found:
        return max(found)[1]
    every = NUMBER.findall(text)
    return Counter(every).most_common(1)[0][0] if every else None


def _sheets(paths: Any) -> dict[str, dict[str, Any]]:
    names = [paths] if isinstance(paths, str) else paths
    if not isinstance(names, list) or not names:
        raise ToolError("give a drawing PDF, or a list of them")
    out: dict[str, dict[str, Any]] = {}
    for name in names[:200]:
        reader = office.pdf_reader(files.read_bytes(name, (".pdf",)))
        for n, page in enumerate(reader.pages, 1):
            if len(out) >= MAX_SHEETS:
                return out
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            key = _sheet_number(page, text) or f"page {n}"
            while key in out:
                key += " (again)"
            lines = Counter(re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip())
            out[key] = {"file": name, "page": n, "lines": lines}
    return out


def drawing_compare(args: dict[str, Any]) -> dict[str, Any]:
    old, new = _sheets(args.get("old")), _sheets(args.get("new"))
    changed, unchanged, no_text = [], [], []
    for key in new:
        if key not in old:
            continue
        a, b = old[key]["lines"], new[key]["lines"]
        if not a and not b:
            no_text.append(key)
        elif a == b:
            unchanged.append(key)
        else:
            changed.append({"sheet": key, "old_page": old[key]["page"], "new_page": new[key]["page"],
                            "added_text": list((b - a).elements())[:30], "removed_text": list((a - b).elements())[:30]})
    return {
        "old_sheets": len(old), "new_sheets": len(new),
        "added_sheets": [k for k in new if k not in old], "removed_sheets": [k for k in old if k not in new],
        "text_changed": changed[:100], "text_unchanged": unchanged[:300], "no_text_to_compare": no_text[:100],
        "note": "Text only. A moved wall with no new note shows no text change: use drawing_overlay on sheets that matter, including 'unchanged' ones. Check the revision block and the architect's narrative too.",
    }


def drawing_overlay(args: dict[str, Any]) -> dict[str, Any]:
    try:
        import pypdfium2
        from PIL import Image, ImageChops, ImageFilter
    except ImportError:
        raise ToolError('overlays need: pip install "construction-mcp[plans]"') from None
    old, new = _sheets(args.get("old")), _sheets(args.get("new"))
    sheet = str(args.get("sheet") or "")
    if sheet not in old or sheet not in new:
        raise ToolError(f"'sheet' must be in both sets: {', '.join(k for k in new if k in old)[:600]}")

    def render(entry: dict[str, Any], size: tuple[int, int] | None = None) -> Any:
        document = pypdfium2.PdfDocument(files.read_bytes(entry["file"], (".pdf",)))
        page = document[entry["page"] - 1]
        image = page.render(scale=min(2000 / max(page.get_size()), 6)).to_pil().convert("L")
        return image.resize(size) if size and image.size != size else image

    after = render(new[sheet])
    before = render(old[sheet], after.size)

    def ink(image: Any) -> Any:
        return image.point(lambda v: 255 if v < 200 else 0)

    # thicken the other sheet's lines a little so a one-pixel shift is not reported as a change
    removed = ImageChops.subtract(ink(before), ink(after).filter(ImageFilter.MaxFilter(3)))
    added = ImageChops.subtract(ink(after), ink(before).filter(ImageFilter.MaxFilter(3)))
    faded = after.point(lambda v: 255 - (255 - v) // 3).convert("RGB")
    faded.paste((214, 40, 40), mask=removed)
    faded.paste((20, 110, 220), mask=added)
    changed_pixels = sum(removed.histogram()[1:]) + sum(added.histogram()[1:])
    box = ImageChops.lighter(removed, added).getbbox()
    out = io.BytesIO()
    faded.save(out, "PNG", optimize=True)
    width, height = after.size
    return {
        "sheet": sheet, "changed": changed_pixels > 20,
        "changed_area": [round(box[0] / width, 3), round(box[1] / height, 3), round(box[2] / width, 3), round(box[3] / height, 3)] if box else None,
        "key": "red = only on the old sheet, blue = only on the new one",
        "note": "If the whole sheet is coloured, the two were plotted at a different scale or offset.",
        "_image": out.getvalue(),
    }


_SET = {"description": "A drawing PDF in the project folder, or a list of them", "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]}

TOOLS = [
    tool("drawing_compare", "Compare two drawing sets", "Which sheets were added or removed between two sets, and what text and notes changed on each sheet, matched by sheet number.",
         {"old": _SET, "new": _SET}, ["old", "new"]),
    tool("drawing_overlay", "Overlay two revisions of a sheet", "An image of one sheet with removed linework in red and added in blue, so you can see what moved.",
         {"old": _SET, "new": _SET, "sheet": {"type": "string", "description": "Sheet number from drawing_compare"}}, ["old", "new", "sheet"]),
]

HANDLERS = {"drawing_compare": drawing_compare, "drawing_overlay": drawing_overlay}
