"""Grasshopper Python script for visualizing exported space matrices.

Inputs recommended for the GhPython / Python component:
    json_path: str, path to the exported rhino_space_matrices_seed_*.json file
    json_text: str, optional raw JSON text. Used when json_path is empty
    draw_site_grid: bool, optional, default True
    draw_blocks: bool, optional, default True
    show_labels: bool, optional, default False
    origin_x: float, optional, default 0
    origin_y: float, optional, default 0
    origin_z: float, optional, default 0

Outputs you can create in the component:
    blocks, full_blocks, flat_blocks, site_grid, labels, type_names, colors, report
"""

import json
import os
import io

import Rhino.Geometry as rg
import System.Drawing as drawing


def get_input(name, default=None):
    try:
        value = globals()[name]
    except KeyError:
        return default
    return default if value is None else value


def as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    if text in ("true", "yes", "y", "1", "on"):
        return True
    if text in ("false", "no", "n", "0", "off"):
        return False
    return default


def load_payload():
    text = get_input("json_text", None)
    path = get_input("json_path", None)

    if text:
        return json.loads(text)

    if not path:
        raise ValueError("Please provide json_path or json_text.")

    path = str(path).strip().strip('"')
    if not os.path.exists(path):
        raise ValueError("JSON file does not exist: {0}".format(path))

    with io.open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def make_box(x, y, z, width, depth, height):
    plane = rg.Plane.WorldXY
    plane.Origin = rg.Point3d(x, y, z)
    box = rg.Box(
        plane,
        rg.Interval(0, width),
        rg.Interval(0, depth),
        rg.Interval(0, height),
    )
    return box.ToBrep()


def make_cell_grid(i, j, bounds, cell_size, base_z, ox, oy, oz):
    x0 = ox + (i - bounds["min_i"]) * cell_size
    y0 = oy + (j - bounds["min_j"]) * cell_size
    z0 = oz + base_z
    points = [
        rg.Point3d(x0, y0, z0),
        rg.Point3d(x0 + cell_size, y0, z0),
        rg.Point3d(x0 + cell_size, y0 + cell_size, z0),
        rg.Point3d(x0, y0 + cell_size, z0),
        rg.Point3d(x0, y0, z0),
    ]
    return rg.Polyline(points).ToNurbsCurve()


def make_label(text, i, j, bounds, cell_size, z, ox, oy, oz):
    x = ox + (i - bounds["min_i"] + 0.5) * cell_size
    y = oy + (j - bounds["min_j"] + 0.5) * cell_size
    plane = rg.Plane(rg.Point3d(x, y, oz + z + 0.08), rg.Vector3d.ZAxis)
    entity = rg.TextEntity()
    entity.Plane = plane
    entity.Text = text
    entity.TextHeight = cell_size * 0.28
    entity.Justification = rg.TextJustification.MiddleCenter
    return entity


TYPE_COLORS = {
    "ST": drawing.Color.FromArgb(230, 239, 68, 68),
    "LAB": drawing.Color.FromArgb(220, 20, 184, 166),
    "PG": drawing.Color.FromArgb(190, 14, 165, 233),
    "CLS": drawing.Color.FromArgb(215, 168, 85, 247),
    "WK": drawing.Color.FromArgb(210, 236, 72, 153),
    "SITE": drawing.Color.FromArgb(90, 100, 116, 139),
}


payload = load_payload()
grid_info = payload.get("grid", {})
bounds = grid_info.get("bounds", {})
viz = payload.get("visualization", {})
legend = payload.get("legend", {})
floor_layers = payload.get("floor_matrices", [])
scheme_payloads = payload.get("schemes") or [
    {
        "seed": payload.get("seed"),
        "label": "方案",
        "offset_m": [0, 0, 0],
        "floor_matrices": floor_layers,
    }
]
base_layer = payload.get("base_matrix", {})

cell_size = float(viz.get("cell_size_m", 4))
vertical_spacing = float(viz.get("vertical_spacing_m", 4))
ox = float(get_input("origin_x", 0))
oy = float(get_input("origin_y", 0))
oz = float(get_input("origin_z", 0))
use_site_grid = as_bool(get_input("draw_site_grid", True), True)
use_blocks = as_bool(get_input("draw_blocks", True), True)
use_labels = as_bool(get_input("show_labels", False), False)

blocks = []
full_blocks = []
flat_blocks = []
site_grid = []
labels = []
type_names = []
colors = []
debug_rows = []

for scheme_index, scheme in enumerate(scheme_payloads):
    offset = scheme.get("offset_m") or [0, 0, 0]
    sx = float(offset[0]) if len(offset) > 0 else 0
    sy = float(offset[1]) if len(offset) > 1 else 0
    sz = float(offset[2]) if len(offset) > 2 else 0
    scheme_ox = ox + sx
    scheme_oy = oy + sy
    scheme_oz = oz + sz
    scheme_layers = scheme.get("floor_matrices", [])

    if use_site_grid:
        for item in base_layer.get("cells", []):
            if item.get("code") != "SITE":
                continue
            site_grid.append(
                make_cell_grid(
                    int(item.get("i")),
                    int(item.get("j")),
                    bounds,
                    cell_size,
                    0,
                    scheme_ox,
                    scheme_oy,
                    scheme_oz,
                )
            )

    for layer in scheme_layers:
        floor_index = layer.get("floor_index")
        if floor_index is None:
            floor_index = 0

        z_base = float(layer.get("z_base_m", floor_index * vertical_spacing))

        for item in layer.get("cells", []):
            code = item.get("code", "")
            item_type = item.get("type", "")
            i = int(item.get("i"))
            j = int(item.get("j"))

            x = scheme_ox + (i - bounds["min_i"]) * cell_size
            y = scheme_oy + (j - bounds["min_j"]) * cell_size
            z = scheme_oz + z_base

            if code == "SITE":
                continue

            if not use_blocks:
                debug_rows.append("Skipped block because draw_blocks is False: {0}".format(code))
                continue

            dims = item.get("dimensions_m")
            if not dims:
                dims = legend.get(item_type, {}).get("dimensions_m", [cell_size, cell_size, cell_size])

            width = float(dims[0])
            depth = float(dims[1])
            height = float(dims[2])
            brep = make_box(x, y, z, width, depth, height)
            blocks.append(brep)
            type_names.append("{0} {1}".format(scheme.get("label", "方案"), item.get("name", code)))
            colors.append(TYPE_COLORS.get(code, drawing.Color.LightGray))

            if code == "WK":
                flat_blocks.append(brep)
            else:
                full_blocks.append(brep)

            if use_labels:
                labels.append(make_label(code, i, j, bounds, cell_size, z_base + height, scheme_ox, scheme_oy, scheme_oz))

report = (
    "Loaded {0} schemes and {1} floor matrices. Blocks: {2}. Full blocks: {3}. Flat walkway blocks: {4}. "
    "Site grid curves: {5}. Cell size: {6}m. Vertical spacing: {7}m. draw_blocks: {8}. "
    "Non-site cells in JSON: {9}."
).format(
    len(scheme_payloads),
    sum(len(scheme.get("floor_matrices", [])) for scheme in scheme_payloads),
    len(blocks),
    len(full_blocks),
    len(flat_blocks),
    len(site_grid),
    cell_size,
    vertical_spacing,
    use_blocks,
    sum(
        1
        for scheme in scheme_payloads
        for layer in scheme.get("floor_matrices", [])
        for item in layer.get("cells", [])
        if item.get("code") != "SITE"
    ),
)

debug = debug_rows[:30]
