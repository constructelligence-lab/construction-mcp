"""More takeoff calculators: metric quantities, aggregates and truck loads, rebar grids, roofing, lumber
and fencing. Every result shows its working."""

from __future__ import annotations

import math
from typing import Any

from .common import tool
from .protocol import ToolError
from .tools import PLANNING_NOTE, _number

# typical loose densities in tonnes per cubic metre; the supplier's figure replaces these
DENSITY = {"gravel": 1.60, "crushed stone": 1.60, "sand": 1.55, "topsoil": 1.20, "fill": 1.45}


def _f(args: dict[str, Any], key: str, default: float | None = None, minimum: float = 0, positive: bool = False) -> float:
    value = _number(args, key, required=default is None, minimum=minimum, default=default)
    if positive and value <= 0:
        raise ToolError(f"'{key}' must be greater than zero")
    return float(value)


def _r(value: float, places: int = 2) -> float:
    return round(value + 0.0, places)


def _up(value: float) -> int:
    return math.ceil(value - 1e-9)


def metric_quantities(args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("kind")
    waste = _f(args, "waste_percent", 0)
    k = 1 + waste / 100
    if kind == "concrete":
        l, w, d, n = _f(args, "length_m", positive=True), _f(args, "width_m", positive=True), _f(args, "depth_mm", positive=True), _f(args, "count", 1, 1)
        volume = l * w * d / 1000 * n
        return {"neat_m3": _r(volume, 3), "order_m3": _r(volume * k, 3), "working": f"{l} m x {w} m x {d} mm x {n:g} = {volume:.3f} m3; plus {waste:g}% waste", "note": PLANNING_NOTE}
    if kind == "rebar":
        dia, length, n = _f(args, "diameter_mm", positive=True), _f(args, "length_m", positive=True), _f(args, "count", 1, 1)
        per_m = dia * dia / 162.2
        kg = per_m * length * n
        return {"kg_per_m": _r(per_m, 3), "weight_kg": _r(kg, 1), "order_tonnes": _r(kg * k / 1000, 3), "working": f"{dia:g}²/162.2 = {per_m:.3f} kg/m x {length} m x {n:g} bars", "note": "Include laps and hooks in the length."}
    if kind in ("blockwork", "brickwork"):
        area, openings = _f(args, "wall_area_m2", positive=True), _f(args, "openings_m2", 0)
        if openings >= area:
            raise ToolError("'openings_m2' must be less than 'wall_area_m2'")
        face_l, face_h = (440, 215) if kind == "blockwork" else (215, 65)
        per_m2 = 1e6 / ((face_l + 10) * (face_h + 10))
        units = (area - openings) * per_m2
        return {"units_per_m2": _r(per_m2, 2), "units": _up(units), "order_units": _up(units * k),
                "working": f"{face_l} x {face_h} mm face with 10 mm joints, single leaf, {area - openings:g} m2 net", "note": PLANNING_NOTE}
    if kind == "asphalt":
        area, d, density = _f(args, "area_m2", positive=True), _f(args, "depth_mm", positive=True), _f(args, "density_t_per_m3", 2.35, positive=True)
        tonnes = area * d / 1000 * density
        return {"tonnes": _r(tonnes), "order_tonnes": _r(tonnes * k), "working": f"{area} m2 x {d} mm x {density} t/m3", "note": "Use the plant's mix density."}
    raise ToolError("'kind' must be concrete, rebar, blockwork, brickwork or asphalt")


def aggregate_order(args: dict[str, Any]) -> dict[str, Any]:
    metric = args.get("units") == "metric"
    material = str(args.get("material") or "gravel").lower()
    if material not in DENSITY:
        raise ToolError(f"'material' must be one of {', '.join(DENSITY)}")
    waste = _f(args, "waste_percent", 0)
    if args.get("volume") is not None:
        volume = _f(args, "volume", positive=True)
        working = f"{volume:g} {'m3' if metric else 'CY'}"
    else:
        area, depth = _f(args, "area", positive=True), _f(args, "depth", positive=True)
        volume = area * depth / 1000 if metric else area * depth / 12 / 27
        working = f"{area:g} m2 x {depth:g} mm" if metric else f"{area:g} SF x {depth:g} in / 12 / 27"
    order = volume * (1 + waste / 100)
    default = DENSITY[material] if metric else DENSITY[material] * 0.8428  # t/m3 to short tons per CY
    density = _f(args, "density", default, positive=True)
    tons = order * density
    out: dict[str, Any] = {
        "volume_m3" if metric else "volume_cy": _r(volume), "order_volume": _r(order), "density_used": _r(density, 3),
        "density_source": "yours" if args.get("density") is not None else "typical loose value: confirm with the supplier",
        "tonnes" if metric else "short_tons": _r(tons), "working": f"{working}, plus {waste:g}% = {order:.2f}, x {density:.3f}",
    }
    if args.get("truck_capacity") is not None:
        capacity = _f(args, "truck_capacity", positive=True)
        out["truck_loads"] = _up(tons / capacity)
        out["working"] += f"; / {capacity:g} per truck"
    return out


def concrete_order(args: dict[str, Any]) -> dict[str, Any]:
    metric = args.get("units") == "metric"
    volume = _f(args, "volume", positive=True)
    capacity = _f(args, "truck_capacity", 6 if metric else 10, positive=True)
    bag = _f(args, "bag_yield", 0.011 if metric else 0.6, positive=True)  # m3 per 25 kg bag, CF per 80 lb bag
    bags = volume / bag if metric else volume * 27 / bag
    return {
        "truck_loads": _up(volume / capacity), "last_load": _r(volume - capacity * (_up(volume / capacity) - 1)),
        "bags_if_hand_mixed": _up(bags),
        "working": f"{volume:g} {'m3' if metric else 'CY'} / {capacity:g} per truck; bag yield {bag:g} {'m3' if metric else 'CF'}",
        "note": "Check the supplier's short-load minimum and the yield printed on the bag.",
    }


def rebar_grid(args: dict[str, Any]) -> dict[str, Any]:
    size = int(_f(args, "bar_size", minimum=3))
    if not 3 <= size <= 11:
        raise ToolError("'bar_size' is a US bar number from 3 to 11")
    length, width = _f(args, "length_ft", positive=True), _f(args, "width_ft", positive=True)
    spacing = _f(args, "spacing_in", positive=True) / 12
    cover = _f(args, "edge_cover_in", 3) / 12
    lap = _f(args, "lap_in", 40 * size / 8) / 12
    stock = _f(args, "stock_length_ft", 20, positive=True)
    if lap >= stock or 2 * cover >= min(length, width):
        raise ToolError("the lap must be shorter than a stock bar, and the cover smaller than the slab")
    ways = []
    total = 0.0
    for name, run, across in (("long way", length, width), ("short way", width, length)):
        bars = _up((across - 2 * cover) / spacing) + 1
        clear = run - 2 * cover
        pieces = 1 if clear <= stock else _up((clear - lap) / (stock - lap))
        each = clear + (pieces - 1) * lap
        total += bars * each
        ways.append({"direction": name, "bars": bars, "length_each_ft": _r(each), "laps_per_bar": pieces - 1})
    per_ft = size_weight(size)
    return {
        "grid": ways, "total_length_ft": _r(total, 1), "weight_lb": _r(total * per_ft, 1), "stock_bars_at_least": _up(total / stock),
        "working": f"bars = ceil((width - 2 x cover) / spacing) + 1; lap {lap * 12:g} in; {per_ft} lb/ft",
        "note": "Lap length comes from the drawings; the default is 40 bar diameters. Offcuts add to the stock count.",
    }


def size_weight(size: int) -> float:
    return {3: 0.376, 4: 0.668, 5: 1.043, 6: 1.502, 7: 2.044, 8: 2.670, 9: 3.400, 10: 4.303, 11: 5.313}[size]


def roofing(args: dict[str, Any]) -> dict[str, Any]:
    plan = _f(args, "plan_area_sf", positive=True)
    rise = _f(args, "rise_per_12")
    waste = _f(args, "waste_percent", 10)
    per_square = _f(args, "bundles_per_square", 3, positive=True)
    underlayment = _f(args, "underlayment_squares_per_roll", 10, positive=True)
    factor = math.hypot(12, rise) / 12
    area = plan * factor
    squares = area * (1 + waste / 100) / 100
    return {
        "slope_factor": _r(factor, 4), "pitch_degrees": _r(math.degrees(math.atan(rise / 12)), 1), "roof_area_sf": _r(area, 1),
        "squares_with_waste": _r(squares), "bundles": _up(squares * per_square), "underlayment_rolls": _up(squares / underlayment),
        "working": f"{plan:g} SF plan x sqrt(12² + {rise:g}²)/12 = {area:.1f} SF; +{waste:g}%",
        "note": "Plan area includes overhangs. Ridge, hip, starter and drip edge are extra; confirm coverage per bundle and roll.",
    }


def board_feet(args: dict[str, Any]) -> dict[str, Any]:
    items = args.get("items")
    if not isinstance(items, list) or not items:
        raise ToolError("'items' is a list of {thickness_in, width_in, length_ft, count}")
    price = args.get("price_per_mbf")
    rows, total = [], 0.0
    for item in items[:300]:
        t, w, l, n = _f(item, "thickness_in", positive=True), _f(item, "width_in", positive=True), _f(item, "length_ft", positive=True), _f(item, "count", 1, 1)
        feet = t * w * l / 12 * n
        total += feet
        rows.append({"size": f"{t:g}x{w:g}x{l:g}", "count": int(n), "board_feet": _r(feet)})
    out: dict[str, Any] = {"lines": rows, "total_board_feet": _r(total), "working": "nominal thickness x width (in) x length (ft) / 12 x count"}
    if price is not None:
        out["cost"] = _r(total / 1000 * _f(args, "price_per_mbf"))
    return out


def fence(args: dict[str, Any]) -> dict[str, Any]:
    length = _f(args, "length_ft", positive=True)
    spacing = _f(args, "post_spacing_ft", 8, positive=True)
    gates = int(_f(args, "gates", 0))
    gate_width = _f(args, "gate_width_ft", 4)
    rails = int(_f(args, "rails", 2, 1))
    run = length - gates * gate_width
    if run <= 0:
        raise ToolError("the gates are as long as the fence")
    sections = _up(run / spacing)
    out: dict[str, Any] = {"posts": sections + 1 + gates, "sections": sections, "rails": sections * rails}
    if args.get("picket_width_in") is not None:
        width, gap = _f(args, "picket_width_in", positive=True), _f(args, "picket_gap_in", 0)
        out["pickets"] = _up(run * 12 / (width + gap))
    if args.get("hole_diameter_in") is not None:
        d, depth = _f(args, "hole_diameter_in", positive=True), _f(args, "hole_depth_in", positive=True)
        out["post_concrete_cy"] = _r(out["posts"] * math.pi * (d / 24) ** 2 * depth / 12 / 27)
    out["working"] = f"{run:g} ft of fence / {spacing:g} ft spacing; a straight run, add a post for each extra corner or end"
    return out


_N = {"type": "number"}
_UNITS = {"type": "string", "enum": ["imperial", "metric"], "default": "imperial"}

TOOLS = [
    tool("metric_quantities", "Metric quantities", "Metric takeoff for concrete (m, mm), rebar (mm diameter), blockwork or brickwork (UK/Irish unit sizes) and asphalt.",
         {"kind": {"type": "string", "enum": ["concrete", "rebar", "blockwork", "brickwork", "asphalt"]},
          **{k: _N for k in ("length_m", "width_m", "depth_mm", "count", "diameter_mm", "wall_area_m2", "openings_m2", "area_m2", "density_t_per_m3", "waste_percent")}}, ["kind"]),
    tool("aggregate_order", "Gravel, sand, soil and paving base", "Volume, tons and truck loads for gravel, crushed stone, sand, topsoil or fill, from a volume or an area and depth (SF and inches, or m2 and mm).",
         {"material": {"type": "string", "enum": list(DENSITY)}, "units": _UNITS, "area": _N, "depth": _N, "volume": {"type": "number", "description": "CY or m3"},
          "density": {"type": "number", "description": "Short tons per CY, or tonnes per m3"}, "truck_capacity": {"type": "number", "description": "Tons per load"}, "waste_percent": _N}, ["material"]),
    tool("concrete_order", "Concrete truck loads and bags", "Truck loads, the size of the last load, and bag count for a concrete volume (CY or m3).",
         {"volume": _N, "units": _UNITS, "truck_capacity": _N, "bag_yield": {"type": "number", "description": "CF per bag, or m3 per bag"}}, ["volume"]),
    tool("rebar_grid", "Rebar slab grid", "Bars each way, laps, total length, weight and stock bars for a slab mat.",
         {k: _N for k in ("bar_size", "length_ft", "width_ft", "spacing_in", "edge_cover_in", "lap_in", "stock_length_ft")}, ["bar_size", "length_ft", "width_ft", "spacing_in"]),
    tool("roofing", "Roofing quantities", "Slope factor, roof area, squares, bundles and underlayment from plan area and pitch.",
         {k: _N for k in ("plan_area_sf", "rise_per_12", "waste_percent", "bundles_per_square", "underlayment_squares_per_roll")}, ["plan_area_sf", "rise_per_12"]),
    tool("board_feet", "Lumber board feet", "Board feet, and cost if priced, for a lumber list.",
         {"items": {"type": "array", "items": {"type": "object", "properties": {k: _N for k in ("thickness_in", "width_in", "length_ft", "count")}}}, "price_per_mbf": _N}, ["items"]),
    tool("fence", "Fence materials", "Posts, rails, pickets and post-hole concrete for a fence run.",
         {k: _N for k in ("length_ft", "post_spacing_ft", "rails", "gates", "gate_width_ft", "picket_width_in", "picket_gap_in", "hole_diameter_in", "hole_depth_in")}, ["length_ft"]),
]

HANDLERS = {"metric_quantities": metric_quantities, "aggregate_order": aggregate_order, "concrete_order": concrete_order,
            "rebar_grid": rebar_grid, "roofing": roofing, "board_feet": board_feet, "fence": fence}
