# -*- coding: utf-8 -*-
"""Generate a Rhino 3DM massing model from layout.json.

Rhino runs this file through the -RunPythonScript command. The backend passes
paths through environment variables so Windows spaces and Chinese characters do
not need fragile command-line escaping.
"""

from __future__ import print_function

import json
import os
import sys
import codecs

import Rhino
import rhinoscriptsyntax as rs
import scriptcontext as sc


LAYER_COLORS = {
    "Site": (35, 35, 35),
    "Rooms": (156, 163, 175),
    "Classrooms": (245, 114, 182),
    "Activity": (14, 165, 233),
    "Corridors": (37, 99, 235),
    "Walkways": (236, 72, 153),
    "Stairs": (239, 68, 68),
    "Playground": (20, 184, 166),
}


def fail(message):
    print("[Rhino Export Error] {0}".format(message))
    raise Exception(message)


def get_required_path(env_key, fallback):
    path = os.environ.get(env_key) or fallback
    if not path:
        fail("Missing path for {0}".format(env_key))
    return os.path.abspath(path)


def ensure_layer(name):
    if not rs.IsLayer(name):
        color = LAYER_COLORS.get(name, (180, 180, 180))
        rs.AddLayer(name, color)
    return name


def as_float(value, fallback=0.0):
    try:
        return float(value)
    except Exception:
        return float(fallback)


def point_xy(point, cell_size, z=0.0):
    return Rhino.Geometry.Point3d(as_float(point[0]), as_float(point[1]), z)


def rect_points(item, cell_size, z):
    origin = item.get("origin") or [0, 0]
    width = as_float(item.get("width", item.get("w", 1)), 1)
    height = as_float(item.get("height", item.get("h", 1)), 1)
    x0 = as_float(origin[0]) * cell_size
    y0 = as_float(origin[1]) * cell_size
    x1 = x0 + width * cell_size
    y1 = y0 + height * cell_size
    return [
        Rhino.Geometry.Point3d(x0, y0, z),
        Rhino.Geometry.Point3d(x1, y0, z),
        Rhino.Geometry.Point3d(x1, y1, z),
        Rhino.Geometry.Point3d(x0, y1, z),
        Rhino.Geometry.Point3d(x0, y0, z),
    ]


def add_planar_curve(points, layer_name, name=None):
    ensure_layer(layer_name)
    curve = Rhino.Geometry.Polyline(points).ToNurbsCurve()
    obj_id = sc.doc.Objects.AddCurve(curve)
    if obj_id:
        rs.ObjectLayer(obj_id, layer_name)
        if name:
            rs.ObjectName(obj_id, name)
    return obj_id


def get_floor_z(floor_heights, floor_index):
    z_base = 0.0
    for index in range(max(0, int(floor_index))):
        if index < len(floor_heights):
            z_base += as_float(floor_heights[index], 3600)
        else:
            z_base += 3600
    return z_base


def get_layer_for_item(item, fallback):
    item_type = str(item.get("type", "")).lower()
    if item_type == "playground":
        return "Playground"
    if item_type == "corridor":
        return "Corridors"
    if item_type == "walkway":
        return "Walkways"
    if item_type == "stair":
        return "Stairs"
    if item_type == "classroom":
        return "Classrooms"
    if item_type == "activity":
        return "Activity"
    return fallback


def add_extruded_box(item, layer_name, cell_size, floor_heights):
    floor_index = int(as_float(item.get("floor_index", 0), 0))
    z0 = get_floor_z(floor_heights, floor_index)
    if floor_index < len(floor_heights):
        floor_height = as_float(floor_heights[floor_index], 3600)
    else:
        floor_height = 3600

    height = as_float(item.get("extrude_height"), floor_height)
    points = rect_points(item, cell_size, z0)
    polyline = Rhino.Geometry.Polyline(points)
    curve = polyline.ToNurbsCurve()
    breps = Rhino.Geometry.Brep.CreatePlanarBreps(curve)
    if not breps:
        print("Skip invalid rectangle: {0}".format(item))
        return None

    extrusion = Rhino.Geometry.Extrusion.Create(curve, height, True)
    if not extrusion:
        print("Skip rectangle that could not be extruded: {0}".format(item))
        return None

    geometry = extrusion.ToBrep()
    if not geometry:
        print("Skip extrusion that could not be converted to Brep: {0}".format(item))
        return None

    obj_id = sc.doc.Objects.AddBrep(geometry)
    if not obj_id:
        print("Skip Brep that Rhino refused to add: {0}".format(item))
        return None

    rs.ObjectLayer(obj_id, ensure_layer(get_layer_for_item(item, layer_name)))
    rs.ObjectName(obj_id, item.get("name") or item.get("type") or layer_name)
    rs.SetUserText(obj_id, "type", str(item.get("type", "")))
    rs.SetUserText(obj_id, "name", str(item.get("name", "")))
    rs.SetUserText(obj_id, "floor_index", str(floor_index))
    rs.SetUserText(obj_id, "origin", json.dumps(item.get("origin", []), ensure_ascii=False))
    rs.SetUserText(obj_id, "width", str(item.get("width", item.get("w", ""))))
    rs.SetUserText(obj_id, "height", str(item.get("height", item.get("h", ""))))
    rs.SetUserText(obj_id, "extrude_height", str(item.get("extrude_height", "")))
    return obj_id


def add_item_geometry(item, layer_name, cell_size, floor_heights):
    if item.get("origin") is not None:
        return [add_extruded_box(item, layer_name, cell_size, floor_heights)]

    object_ids = []
    cells = item.get("cells") or []
    for index, cell in enumerate(cells):
        cell_item = dict(item)
        cell_item["origin"] = cell
        cell_item["width"] = 1
        cell_item["height"] = 1
        cell_item["name"] = "{0} cell {1}".format(item.get("name") or item.get("type") or layer_name, index + 1)
        obj_id = add_extruded_box(cell_item, layer_name, cell_size, floor_heights)
        if obj_id:
            object_ids.append(obj_id)
    if not object_ids:
        print("Skip item with no origin/cells: {0}".format(item))
    return object_ids


def add_boundary(layout, cell_size):
    boundary = layout.get("boundary") or []
    if len(boundary) < 3:
        print("No valid boundary found in layout.json")
        return
    points = [point_xy(point, cell_size, 0) for point in boundary]
    points.append(points[0])
    return add_planar_curve(points, "Site", "Site boundary")


def load_layout(layout_path):
    if not os.path.exists(layout_path):
        fail("layout.json not found: {0}".format(layout_path))
    with codecs.open(layout_path, "r", "utf-8") as handle:
        return json.load(handle)


def save_model(output_path):
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)
    ok = sc.doc.WriteFile(output_path, Rhino.FileIO.FileWriteOptions())
    if not ok or not os.path.exists(output_path):
        fail("Failed to save 3DM: {0}".format(output_path))


def write_text_file(path, text):
    if not path:
        return
    output_dir = os.path.dirname(path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)
    with codecs.open(path, "w", "utf-8") as handle:
        handle.write(text)


def move_model_to_origin():
    object_ids = rs.AllObjects() or []
    if not object_ids:
        return None

    bbox = rs.BoundingBox(object_ids)
    if not bbox:
        return None

    min_x = min(point.X for point in bbox)
    min_y = min(point.Y for point in bbox)
    min_z = min(point.Z for point in bbox)
    rs.MoveObjects(object_ids, Rhino.Geometry.Vector3d(-min_x, -min_y, -min_z))

    return {
        "x": min_x,
        "y": min_y,
        "z": min_z,
    }


def main():
    layout_path = get_required_path("RHINO_LAYOUT_JSON", os.path.join(os.getcwd(), "layout.json"))
    output_path = get_required_path("RHINO_OUTPUT_3DM", os.path.join(os.getcwd(), "output.3dm"))
    layout = load_layout(layout_path)

    existing_objects = rs.AllObjects() or []
    if existing_objects:
        rs.DeleteObjects(existing_objects)
    for layer_name in LAYER_COLORS:
        ensure_layer(layer_name)

    cell_size = as_float(layout.get("cell_size"), 3000)
    floor_heights = [as_float(item, 3600) for item in (layout.get("floor_heights") or [3600])]

    boundary_id = add_boundary(layout, cell_size)
    added_counts = {
        "boundary": 1 if boundary_id else 0,
        "spaces": 0,
        "corridors": 0,
    }

    for space in layout.get("spaces") or []:
        object_ids = add_item_geometry(space, "Rooms", cell_size, floor_heights)
        added_counts["spaces"] += len([obj_id for obj_id in object_ids if obj_id])

    for corridor in layout.get("corridors") or []:
        object_ids = add_item_geometry(corridor, "Corridors", cell_size, floor_heights)
        added_counts["corridors"] += len([obj_id for obj_id in object_ids if obj_id])

    origin_shift = move_model_to_origin()

    object_count = len(rs.AllObjects() or [])
    print("Rhino objects added: {0}".format(added_counts))
    print("Rhino model moved to origin from: {0}".format(origin_shift))
    if object_count <= 0:
        fail("Rhino model contains 0 objects. Check layout geometry and Rhino add-object calls.")

    sc.doc.Views.Redraw()
    save_model(output_path)
    write_text_file(
        os.environ.get("RHINO_DONE_FILE"),
        "{0}\nobjects={1}\ncounts={2}\norigin_shift={3}".format(
            output_path,
            object_count,
            json.dumps(added_counts),
            json.dumps(origin_shift),
        ),
    )
    print("Saved Rhino model: {0}".format(output_path))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc))
        write_text_file(os.environ.get("RHINO_ERROR_FILE"), str(exc))
        sys.exit(1)
    finally:
        Rhino.RhinoApp.Exit()
