import json
import itertools
import math
import random
import sys
from collections import deque

import ezdxf
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union


DEFAULT_EDGE_WEIGHTS = {
    "top": 1.0,
    "right": 1.0,
    "bottom": 1.0,
    "left": 1.0,
}

DEFAULT_GROUND_FLOOR_UNITS = [
    {"key": "canteen", "name": "食堂", "width": 15, "height": 8},
    {"key": "library", "name": "图书馆", "width": 15, "height": 8},
    {"key": "laboratory", "name": "实验室", "width": 21, "height": 2},
]
DEFAULT_GROUND_FLOOR_UNITS = [
    {"key": "laboratory", "name": "实验室", "width": 20, "height": 3},
]

DEFAULT_CLASSROOM_PARAMS = {
    "floor_count": 4,
    "count_per_floor": 20,
    "floor_counts": {"0": 0, "1": 20, "2": 20, "3": 20},
    "max_corridor_distance": 5,
    "min_edge_buffer": 2,
    "iterations": 2,
    "room_size": 2,
    "room_width": 2,
    "room_height": 2,
    "room_width_b": 3,
    "room_height_b": 2,
    "corridor_contact_min": 1,
    "neighbor_radius": 2,
    "start_floor": 1,
    "reserved": {},
}

DEFAULT_GROUND_FLOOR_UNITS = [
    {"key": "canteen", "name": "CAF", "width": 15, "height": 8},
    {"key": "auditorium", "name": "AUD", "width": 10, "height": 7},
    {"key": "library", "name": "LIB", "width": 15, "height": 8},
    {"key": "laboratory", "name": "LAB", "width": 21, "height": 2},
    {"key": "clinic", "name": "MED", "width": 3, "height": 2},
    {"key": "art_room", "name": "ART", "width": 3, "height": 2},
    {"key": "health_room", "name": "HLT", "width": 4, "height": 2},
    {"key": "computer_room", "name": "CPU", "width": 3, "height": 2},
]

DEFAULT_GROUND_FLOOR_EDGE_BUFFER = 0


def round_pt(pt, ndigits=6):
    return (round(pt[0], ndigits), round(pt[1], ndigits))


def segment_points(points, closed=False):
    segments = []
    if len(points) < 2:
        return segments

    for index in range(len(points) - 1):
        p1 = round_pt(points[index])
        p2 = round_pt(points[index + 1])
        if p1 != p2:
            segments.append((p1, p2))

    if closed:
        p1 = round_pt(points[-1])
        p2 = round_pt(points[0])
        if p1 != p2:
            segments.append((p1, p2))

    return segments


def extract_lines_from_dxf(dxf_path):
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    lines = []

    for entity in msp.query("LINE"):
        x1, y1, _ = entity.dxf.start
        x2, y2, _ = entity.dxf.end
        p1 = round_pt((x1, y1))
        p2 = round_pt((x2, y2))
        if p1 != p2:
            lines.append((p1, p2))

    for entity in msp.query("LWPOLYLINE"):
        points = [(x, y) for x, y, *_ in entity.get_points()]
        lines.extend(segment_points(points, closed=entity.closed))

    for entity in msp.query("POLYLINE"):
        points = [(vertex.dxf.location.x, vertex.dxf.location.y) for vertex in entity.vertices]
        lines.extend(segment_points(points, closed=entity.is_closed))

    if not lines:
        raise ValueError("未找到可用于构建边界的 LINE、LWPOLYLINE 或 POLYLINE 实体。")

    return lines


def build_ordered_boundary(lines):
    merged = unary_union([LineString([p1, p2]) for p1, p2 in lines])
    polygons = list(polygonize(merged))

    if not polygons:
        raise ValueError("线段无法组成闭合区域，请检查图纸是否闭合，或是否存在明显断线。")

    polygon = max(polygons, key=lambda item: item.area)
    if not polygon.is_valid or polygon.area <= 0:
        raise ValueError("未能从 DXF 中提取有效区域。")

    boundary = [round_pt(point) for point in polygon.exterior.coords[:-1]]
    if len(boundary) < 3:
        raise ValueError("提取到的边界点过少，无法生成有效区域。")

    return boundary


def normalize_edge_weights(edge_weights=None):
    edge_weights = edge_weights or {}
    normalized = {}

    for key, default_value in DEFAULT_EDGE_WEIGHTS.items():
        value = edge_weights.get(key, default_value)
        try:
            normalized[key] = float(value)
        except (TypeError, ValueError):
            normalized[key] = default_value

    return normalized


def calculate_edge_contribution(base_weight, distance):
    layer_index = int(math.log2(distance + 1))
    return base_weight - 6 * layer_index


def calculate_cell_weights(valid_cells, edge_weights=None):
    valid_cell_set = {tuple(cell) for cell in valid_cells}
    weights = normalize_edge_weights(edge_weights)

    if not valid_cell_set:
        return {
            "edge_weights": weights,
            "cells": [],
            "min": 0,
            "max": 0,
        }

    cell_weight_items = []
    min_total = None
    max_total = None
    weight_lookup = {}

    for i, j in sorted(valid_cell_set):
        distance_top = 0
        while (i, j + distance_top + 1) in valid_cell_set:
            distance_top += 1

        distance_right = 0
        while (i + distance_right + 1, j) in valid_cell_set:
            distance_right += 1

        distance_bottom = 0
        while (i, j - distance_bottom - 1) in valid_cell_set:
            distance_bottom += 1

        distance_left = 0
        while (i - distance_left - 1, j) in valid_cell_set:
            distance_left += 1

        contributions = {
            "top": calculate_edge_contribution(weights["top"], distance_top),
            "right": calculate_edge_contribution(weights["right"], distance_right),
            "bottom": calculate_edge_contribution(weights["bottom"], distance_bottom),
            "left": calculate_edge_contribution(weights["left"], distance_left),
        }
        distances = {
            "top": distance_top,
            "right": distance_right,
            "bottom": distance_bottom,
            "left": distance_left,
        }
        total = sum(contributions.values())

        min_total = total if min_total is None else min(min_total, total)
        max_total = total if max_total is None else max(max_total, total)
        weight_lookup[(i, j)] = total
        cell_weight_items.append(
            {
                "cell": [i, j],
                "weight": total,
                "distances": distances,
                "contributions": contributions,
            }
        )

    return {
        "edge_weights": weights,
        "cells": cell_weight_items,
        "lookup": {f"{i},{j}": weight for (i, j), weight in weight_lookup.items()},
        "min": min_total,
        "max": max_total,
    }


def polygon_to_valid_cells(boundary_pts, cell_size, edge_weights=None):
    minx0 = min(x for x, y in boundary_pts)
    miny0 = min(y for x, y in boundary_pts)

    local_pts = [(x - minx0, y - miny0) for x, y in boundary_pts]
    poly = Polygon(local_pts)

    if not poly.is_valid:
        raise ValueError("生成的多边形无效，请检查边界是否自交。")

    minx, miny, maxx, maxy = poly.bounds

    i_min = int(minx // cell_size)
    i_max = int(maxx // cell_size) + 1
    j_min = int(miny // cell_size)
    j_max = int(maxy // cell_size) + 1

    valid_cells = []
    cell_rects = []

    for i in range(i_min, i_max):
        for j in range(j_min, j_max):
            x0 = i * cell_size
            y0 = j * cell_size
            cx = x0 + cell_size / 2
            cy = y0 + cell_size / 2

            point = Point(cx, cy)
            if poly.contains(point) or poly.touches(point):
                valid_cells.append([i, j])
                cell_rects.append(
                    {
                        "x": x0,
                        "y": y0,
                        "w": cell_size,
                        "h": cell_size,
                    }
                )

    return {
        "boundary": [[x, y] for x, y in local_pts],
        "valid_cells": valid_cells,
        "cell_rects": cell_rects,
        "cell_weights": calculate_cell_weights(valid_cells, edge_weights),
        "bounds": {
            "minx": minx,
            "miny": miny,
            "maxx": maxx,
            "maxy": maxy,
        },
    }


def parse_site(dxf_path, cell_size, edge_weights=None):
    lines = extract_lines_from_dxf(dxf_path)
    boundary_pts = build_ordered_boundary(lines)
    return polygon_to_valid_cells(boundary_pts, cell_size, edge_weights)


def normalize_valid_cells(valid_cells):
    return {tuple(cell) for cell in valid_cells}


def get_weight_lookup(site):
    lookup = {}
    for item in site.get("cell_weights", {}).get("cells", []):
        lookup[tuple(item["cell"])] = float(item["weight"])
    return lookup


def can_place_rectangle(valid_cells, i0, j0, width, height):
    for i in range(i0, i0 + width):
        for j in range(j0, j0 + height):
            if (i, j) not in valid_cells:
                return False
    return True


def is_rectangle_edge_attached(valid_cells, i0, j0, width, height):
    left_attached = all((i0 - 1, j) not in valid_cells for j in range(j0, j0 + height))
    right_attached = all((i0 + width, j) not in valid_cells for j in range(j0, j0 + height))
    bottom_attached = all((i, j0 - 1) not in valid_cells for i in range(i0, i0 + width))
    top_attached = all((i, j0 + height) not in valid_cells for i in range(i0, i0 + width))
    return left_attached or right_attached or bottom_attached or top_attached


def score_playground_cells(cells, weight_lookup):
    return sum(weight_lookup.get(tuple(cell), 0.0) for cell in cells)


def average_cell_weight(cells, weight_lookup):
    if not cells:
        return 0.0
    return score_playground_cells(cells, weight_lookup) / len(cells)


def enumerate_playground_positions(site, playground):
    valid_cells = normalize_valid_cells(site["valid_cells"])
    weight_lookup = get_weight_lookup(site)
    width = int(playground["width"])
    height = int(playground["height"])
    allow_rotate = bool(playground.get("allow_rotate", False))
    must_attach_edge = bool(playground.get("must_attach_edge", True))

    if width <= 0 or height <= 0:
        raise ValueError("操场宽高必须为正整数。")

    if not valid_cells:
        return {"candidates": [], "count": 0, "recommended_id": None}

    i_values = [i for i, _ in valid_cells]
    j_values = [j for _, j in valid_cells]
    i_min, i_max = min(i_values), max(i_values)
    j_min, j_max = min(j_values), max(j_values)

    results = []
    seen = set()

    def collect_one_orientation(w0, h0):
        for i0 in range(i_min, i_max - w0 + 2):
            for j0 in range(j_min, j_max - h0 + 2):
                if not can_place_rectangle(valid_cells, i0, j0, w0, h0):
                    continue

                attached_edge = is_rectangle_edge_attached(valid_cells, i0, j0, w0, h0)
                if must_attach_edge and not attached_edge:
                    continue

                key = (i0, j0, w0, h0)
                if key in seen:
                    continue
                seen.add(key)

                covered = [[i, j] for i in range(i0, i0 + w0) for j in range(j0, j0 + h0)]
                score = score_playground_cells(covered, weight_lookup)
                results.append(
                    {
                        "origin": [i0, j0],
                        "w": w0,
                        "h": h0,
                        "cells": covered,
                        "attached_edge": attached_edge,
                        "noise_score": score,
                    }
                )

    collect_one_orientation(width, height)
    if allow_rotate and width != height:
        collect_one_orientation(height, width)

    results.sort(
        key=lambda item: (
            -item["noise_score"],
            item["origin"][0],
            item["origin"][1],
            item["w"],
            item["h"],
        )
    )

    candidates = []
    for index, item in enumerate(results, start=1):
        candidates.append({"id": index, **item})

    recommended = None
    if candidates:
        recommended = max(
            candidates,
            key=lambda item: (
                item["noise_score"],
                -item["origin"][0],
                -item["origin"][1],
                -item["w"],
                -item["h"],
            ),
        )

    return {
        "candidates": candidates,
        "count": len(candidates),
        "recommended_id": recommended["id"] if recommended else None,
        "recommended": recommended,
    }


def make_rectangle_cells(origin, width, height):
    i0, j0 = origin
    return {(i, j) for i in range(i0, i0 + width) for j in range(j0, j0 + height)}


STAIR_WIDTH = 2
STAIR_HEIGHT = 2
STAIR_GROUP_HORIZONTAL_GAP_M = 40
STAIR_GROUP_VERTICAL_GAP_M = 35
STAIR_GROUP_SIZE_CHOICES = (3, 2)


def stair_unit_cells(origin):
    return make_rectangle_cells(origin, STAIR_WIDTH, STAIR_HEIGHT)


def can_place_stair_unit(origin, valid_cell_set):
    return stair_unit_cells(origin).issubset(valid_cell_set)


def expand_stair_units(origins):
    occupied = set()
    for origin in origins:
        occupied.update(stair_unit_cells(tuple(origin)))
    return occupied


def infer_site_cell_size(site):
    for rect in site.get("cell_rects", []) or []:
        width = rect.get("w")
        height = rect.get("h")
        if isinstance(width, (int, float)) and width > 0:
            return float(width)
        if isinstance(height, (int, float)) and height > 0:
            return float(height)
    return 4000.0


def nearest_meter_gap_cells(meters, cell_size):
    return max(1, int(round((meters * 1000) / cell_size)))


def strict_meter_gap_cells(meters, cell_size):
    return max(1, int(math.floor((meters * 1000) / cell_size) + 1))


def positive_float(value, fallback):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    return parsed if parsed > 0 else float(fallback)


def stair_group_origins(anchor, group_size, horizontal_gap_cells):
    i0, j0 = anchor
    return [(i0 + index * horizontal_gap_cells, j0) for index in range(group_size)]


def can_add_stair_origin_to_origins(origin, origins, occupied, valid_cell_set):
    cells = stair_unit_cells(origin)
    return cells.issubset(valid_cell_set) and not (cells & occupied)


def maximal_stair_group_origins(anchor, valid_cell_set, horizontal_gap_cells):
    if not can_place_stair_unit(anchor, valid_cell_set):
        return []

    origins = [anchor]
    occupied = set(stair_unit_cells(anchor))

    left_i = anchor[0] - horizontal_gap_cells
    while True:
        left_origin = (left_i, anchor[1])
        if not can_add_stair_origin_to_origins(left_origin, origins, occupied, valid_cell_set):
            break
        origins.insert(0, left_origin)
        occupied.update(stair_unit_cells(left_origin))
        left_i -= horizontal_gap_cells

    right_i = anchor[0] + horizontal_gap_cells
    while True:
        right_origin = (right_i, anchor[1])
        if not can_add_stair_origin_to_origins(right_origin, origins, occupied, valid_cell_set):
            break
        origins.append(right_origin)
        occupied.update(stair_unit_cells(right_origin))
        right_i += horizontal_gap_cells

    return origins


def make_stair_group_candidate_from_origins(origins, valid_cell_set):
    occupied = expand_stair_units(origins)
    expected_cell_count = len(origins) * STAIR_WIDTH * STAIR_HEIGHT
    if len(occupied) != expected_cell_count:
        return None
    if not all(stair_unit_cells(origin).issubset(valid_cell_set) for origin in origins):
        return None

    i_values = [i for i, _ in occupied]
    j_values = [j for _, j in occupied]
    return {
        "anchor": origins[0],
        "size": len(origins),
        "origins": origins,
        "cells": occupied,
        "min_i": min(i_values),
        "max_i": max(i_values),
        "min_j": min(j_values),
        "max_j": max(j_values),
    }


def make_stair_group_candidate(anchor, group_size, valid_cell_set, horizontal_gap_cells):
    origins = stair_group_origins(anchor, group_size, horizontal_gap_cells)
    return make_stair_group_candidate_from_origins(origins, valid_cell_set)


def make_maximal_stair_group_candidate(anchor, valid_cell_set, horizontal_gap_cells, min_group_size):
    origins = maximal_stair_group_origins(anchor, valid_cell_set, horizontal_gap_cells)
    if len(origins) < min_group_size:
        return None
    return make_stair_group_candidate_from_origins(origins, valid_cell_set)


def vertical_empty_cells_between_groups(group_a, group_b):
    if group_a["max_j"] < group_b["min_j"]:
        return group_b["min_j"] - group_a["max_j"] - 1
    if group_b["max_j"] < group_a["min_j"]:
        return group_a["min_j"] - group_b["max_j"] - 1
    return -1


def can_add_stair_group(group, selected_groups, min_vertical_gap_cells):
    for selected in selected_groups:
        if group["cells"] & selected["cells"]:
            return False
        if vertical_empty_cells_between_groups(group, selected) < min_vertical_gap_cells:
            return False
    return True


def stair_group_sort_key(group):
    return (
        group["max_j"],
        -group["size"],
        group["min_i"],
        group["min_j"],
    )


def select_stair_groups(candidate_groups, count, min_vertical_gap_cells, rng=None, attempt_count=80):
    if rng is None:
        ordered = sorted(candidate_groups, key=stair_group_sort_key)
        selected = []
        for group in ordered:
            if can_add_stair_group(group, selected, min_vertical_gap_cells):
                selected.append(group)
                if len(selected) == count:
                    break
        return selected, {"mode": "deterministic_greedy", "attempt_count": 1}

    ordered_candidates = sorted(candidate_groups, key=stair_group_sort_key)
    best = []
    best_score = None
    attempts = max(1, int(attempt_count))
    top_window = min(len(ordered_candidates), max(count * 8, 24))

    for attempt_index in range(attempts):
        if attempt_index == 0:
            randomized = list(ordered_candidates)
            rng.shuffle(randomized)
        else:
            head = list(ordered_candidates[:top_window])
            tail = list(ordered_candidates[top_window:])
            rng.shuffle(head)
            rng.shuffle(tail)
            randomized = head + tail

        selected = []
        for group in randomized:
            if can_add_stair_group(group, selected, min_vertical_gap_cells):
                selected.append(group)
                if len(selected) == count:
                    break

        score = (
            -len(selected),
            sum(group["max_j"] for group in selected),
            sum(group["min_i"] for group in selected),
        )
        if best_score is None or score < best_score:
            best = selected
            best_score = score

        if len(selected) == count:
            return sorted(selected, key=stair_group_sort_key), {
                "mode": "seeded_random_greedy",
                "attempt_count": attempt_index + 1,
            }

    return sorted(best, key=stair_group_sort_key), {
        "mode": "seeded_random_greedy_best_effort",
        "attempt_count": attempts,
    }


def cell_distance(c1, c2):
    i1, j1 = c1
    i2, j2 = c2
    return math.hypot(i1 - i2, j1 - j2)


def stair_unit_distance(origin_a, origin_b):
    return min(cell_distance(cell_a, cell_b) for cell_a in stair_unit_cells(origin_a) for cell_b in stair_unit_cells(origin_b))


def is_valid_min_distance(new_cell, selected, min_dist):
    for cell in selected:
        if stair_unit_distance(new_cell, cell) < min_dist:
            return False
    return True


def has_close_neighbor(cell, others, max_dist):
    for other in others:
        if cell != other and stair_unit_distance(cell, other) <= max_dist:
            return True
    return False


def all_have_close_neighbor(selected, max_dist):
    for index, cell in enumerate(selected):
        others = selected[:index] + selected[index + 1 :]
        if not has_close_neighbor(cell, others, max_dist):
            return False
    return True


def nearest_distance(cell, others):
    if not others:
        return float("inf")
    return min(stair_unit_distance(cell, other) for other in others)


def close_neighbor_count(cell, others, max_dist):
    return sum(1 for other in others if cell != other and stair_unit_distance(cell, other) <= max_dist)


def select_stairs_with_bounded_search(candidate_cells, fixed_stairs, count, min_dist, max_neighbor_dist, max_seed_count=96):
    if count <= 0:
        return [], {"seed_count": 0, "attempt_count": 0, "mode": "bounded_greedy"}

    seeds = candidate_cells[:max_seed_count] if candidate_cells else []
    best = []
    attempt_count = 0

    def build_from_seed(seed):
        selected = []
        remaining = list(candidate_cells)

        if seed is not None:
            if not is_valid_min_distance(seed, fixed_stairs, min_dist):
                return []
            selected.append(seed)
            remaining = [cell for cell in remaining if cell != seed]

        while len(selected) < count:
            combined = fixed_stairs + selected
            feasible = [cell for cell in remaining if is_valid_min_distance(cell, combined, min_dist)]
            if not feasible:
                break

            feasible.sort(
                key=lambda cell: (
                    -close_neighbor_count(cell, combined, max_neighbor_dist),
                    nearest_distance(cell, combined),
                    cell[0],
                    cell[1],
                )
            )
            chosen = feasible[0]
            selected.append(chosen)
            remaining = [cell for cell in remaining if cell != chosen]

        return selected

    for seed in [None] + seeds:
        attempt_count += 1
        selected = build_from_seed(seed)
        if len(selected) > len(best):
            best = selected

        if len(selected) == count and all_have_close_neighbor(fixed_stairs + selected, max_neighbor_dist):
            return selected, {
                "seed_count": len(seeds),
                "attempt_count": attempt_count,
                "mode": "bounded_greedy",
            }

    if len(best) == count:
        return best, {
            "seed_count": len(seeds),
            "attempt_count": attempt_count,
            "mode": "bounded_greedy_relaxed_neighbor",
        }

    return None, {
        "seed_count": len(seeds),
        "attempt_count": attempt_count,
        "mode": "bounded_greedy_failed",
        "best_count": len(best),
    }


def find_max_stairs_with_neighbor_distance(candidate_cells, fixed_stairs, min_dist, max_neighbor_dist, max_seed_count=96):
    best = []
    selected = []
    ordered_candidates = sorted(
        candidate_cells,
        key=lambda cell: (
            nearest_distance(cell, fixed_stairs),
            cell[0],
            cell[1],
        ),
    )

    for cell in ordered_candidates:
        if is_valid_min_distance(cell, fixed_stairs + selected, min_dist):
            selected.append(cell)

    for end in range(len(selected), -1, -1):
        if all_have_close_neighbor(fixed_stairs + selected[:end], max_neighbor_dist):
            best = selected[:end]
            break

    return best


def is_far_enough_from_irregular_boundary(cell, valid_cell_set, buffer_cells):
    i, j = cell
    for di in range(-buffer_cells, buffer_cells + 1):
        for dj in range(-buffer_cells, buffer_cells + 1):
            if (i + di, j + dj) not in valid_cell_set:
                return False
    return True


def collect_internal_edge_segments(valid_cell_set, origin, width, height):
    i0, j0 = origin
    segments = []

    def collect_line(cells, side):
        current = []
        for cell in cells:
            if cell in valid_cell_set:
                current.append(cell)
            elif current:
                segments.append({"side": side, "cells": current[:]})
                current = []

        if current:
            segments.append({"side": side, "cells": current[:]})

    collect_line([(i, j0 + height) for i in range(i0, i0 + width)], "top")
    collect_line([(i0 + width, j) for j in range(j0, j0 + height)], "right")
    collect_line([(i, j0 - 1) for i in range(i0, i0 + width)], "bottom")
    collect_line([(i0 - 1, j) for j in range(j0, j0 + height)], "left")

    return segments


def generate_positions_for_segment(segment_cells, min_spacing, max_spacing):
    if not segment_cells:
        return []

    if len(segment_cells) == 1:
        return [segment_cells[0]]

    span = len(segment_cells) - 1
    feasible_count = None

    for count in range(2, len(segment_cells) + 1):
        gap_count = count - 1
        if min_spacing * gap_count <= span <= max_spacing * gap_count:
            feasible_count = count
            break

    if feasible_count is None:
        return [segment_cells[len(segment_cells) // 2]]

    base_gap = span // (feasible_count - 1)
    extra = span % (feasible_count - 1)
    indices = [0]
    current_index = 0

    for gap_index in range(feasible_count - 1):
        current_index += base_gap + (1 if gap_index < extra else 0)
        indices.append(current_index)

    return [segment_cells[index] for index in indices]


def generate_fixed_stair_positions(valid_cell_set, origin, width, height, min_spacing, max_spacing):
    max_spacing = max(min_spacing, max_spacing)
    segments = collect_internal_edge_segments(valid_cell_set, origin, width, height)

    proposed = []
    for segment in segments:
        for cell in generate_positions_for_segment(segment["cells"], min_spacing, max_spacing):
            if can_place_stair_unit(cell, valid_cell_set):
                proposed.append({"cell": cell, "side": segment["side"]})

    kept = []
    for item in proposed:
        cell = item["cell"]
        if is_valid_min_distance(cell, [entry["cell"] for entry in kept], min_spacing):
            kept.append(item)

    return kept


def ordered_neighbors(cell, goal):
    i, j = cell
    gi, gj = goal
    candidates = [(i + 1, j), (i, j + 1), (i - 1, j), (i, j - 1)]

    return sorted(
        candidates,
        key=lambda item: (
            abs(gi - item[0]) + abs(gj - item[1]),
            item[0],
            item[1],
        ),
    )


def shortest_grid_path(valid_cell_set, start, goal):
    if start == goal:
        return [start]

    if start not in valid_cell_set or goal not in valid_cell_set:
        raise ValueError("走廊起点或终点不在可通行网格内。")

    queue = deque([start])
    parents = {start: None}

    while queue:
        current = queue.popleft()
        for neighbor in ordered_neighbors(current, goal):
            if neighbor not in valid_cell_set or neighbor in parents:
                continue

            parents[neighbor] = current
            if neighbor == goal:
                queue.clear()
                break
            queue.append(neighbor)

    if goal not in parents:
        raise ValueError("当前楼梯间之间无法通过可用网格连通，无法生成走廊。")

    path = []
    cursor = goal
    while cursor is not None:
        path.append(cursor)
        cursor = parents[cursor]

    path.reverse()
    return path


def build_corridor_network(valid_cell_set, stair_cells):
    unique_stairs = []
    seen = set()
    for cell in stair_cells:
        normalized = tuple(cell)
        if normalized not in seen:
            seen.add(normalized)
            unique_stairs.append(normalized)

    if len(unique_stairs) <= 1:
        return {
            "cells": [],
            "paths": [],
            "count": 0,
        }

    stair_occupied = expand_stair_units(unique_stairs)
    path_valid_cells = valid_cell_set - stair_occupied

    def connection_cells(stair_origin):
        cells = []
        occupied = stair_unit_cells(stair_origin)
        for i, j in occupied:
            for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if neighbor in path_valid_cells:
                    cells.append(neighbor)
        return sorted(set(cells))

    stair_connections = [connection_cells(stair) for stair in unique_stairs]
    if any(not cells for cells in stair_connections):
        raise ValueError("当前楼梯间周边没有可生成走廊的缓冲后网格。")

    def shortest_path_between_stairs(index_a, index_b):
        starts = stair_connections[index_a]
        goals = set(stair_connections[index_b])
        queue = deque(starts)
        parents = {start: None for start in starts}
        found = None

        while queue and found is None:
            current = queue.popleft()
            if current in goals:
                found = current
                break
            for neighbor in ordered_neighbors(current, unique_stairs[index_b]):
                if neighbor not in path_valid_cells or neighbor in parents:
                    continue
                parents[neighbor] = current
                queue.append(neighbor)

        if found is None:
            return None

        path = []
        cursor = found
        while cursor is not None:
            path.append(cursor)
            cursor = parents[cursor]
        path.reverse()
        return path

    edges = []
    for index_a in range(len(unique_stairs)):
        for index_b in range(index_a + 1, len(unique_stairs)):
            start = unique_stairs[index_a]
            goal = unique_stairs[index_b]
            path = shortest_path_between_stairs(index_a, index_b)
            if path is None:
                continue
            edges.append(
                {
                    "from_index": index_a,
                    "to_index": index_b,
                    "from_cell": start,
                    "to_cell": goal,
                    "path": path,
                    "length": len(path) - 1,
                }
            )

    edges.sort(
        key=lambda item: (
            item["length"],
            item["from_cell"][0],
            item["from_cell"][1],
            item["to_cell"][0],
            item["to_cell"][1],
        )
    )

    parents = list(range(len(unique_stairs)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(index_a, index_b):
        root_a = find(index_a)
        root_b = find(index_b)
        if root_a == root_b:
            return False
        parents[root_b] = root_a
        return True

    selected_paths = []
    corridor_cells = set()

    for edge in edges:
        if not union(edge["from_index"], edge["to_index"]):
            continue

        selected_paths.append(edge)
        for cell in edge["path"]:
            corridor_cells.add(cell)

        if len(selected_paths) == len(unique_stairs) - 1:
            break

    if len(selected_paths) != len(unique_stairs) - 1:
        raise ValueError("当前楼梯间无法全部连成一套连续走廊。")

    return {
        "cells": [[i, j] for i, j in sorted(corridor_cells)],
        "paths": [
            {
                "from": [edge["from_cell"][0], edge["from_cell"][1]],
                "to": [edge["to_cell"][0], edge["to_cell"][1]],
                "cells": [[i, j] for i, j in edge["path"]],
                "length": edge["length"],
            }
            for edge in selected_paths
        ],
        "count": len(corridor_cells),
    }


def try_build_corridor_network(valid_cell_set, stair_cells):
    try:
        return build_corridor_network(valid_cell_set, stair_cells)
    except ValueError:
        return None


def build_grouped_corridor_network(valid_cell_set, stair_groups):
    all_group_stair_cells = set()
    for group in stair_groups:
        all_group_stair_cells.update(group["cells"])

    corridor_cells = set()
    paths = []

    for group_index, group in enumerate(stair_groups):
        group_stairs = group["origins"]
        if len(group_stairs) <= 1:
            continue

        other_group_stair_cells = all_group_stair_cells - group["cells"]
        group_valid_cells = (valid_cell_set - other_group_stair_cells) | group["cells"]
        group_corridor = build_corridor_network(group_valid_cells, group_stairs)

        corridor_cells.update({tuple(cell) for cell in group_corridor["cells"]})
        for path in group_corridor["paths"]:
            paths.append(
                {
                    **path,
                    "group_index": group_index,
                    "group_anchor": [group["anchor"][0], group["anchor"][1]],
                }
            )

    return {
        "cells": [[i, j] for i, j in sorted(corridor_cells)],
        "paths": paths,
        "count": len(corridor_cells),
        "mode": "group_internal_only",
    }


def try_build_grouped_corridor_network(valid_cell_set, stair_groups):
    try:
        return build_grouped_corridor_network(valid_cell_set, stair_groups)
    except ValueError:
        return None


def collect_ground_floor_result_cells(ground_floor_result):
    cells = set()
    for space in (ground_floor_result or {}).get("spaces", []) or []:
        cells.update({tuple(cell) for cell in space.get("cells", [])})
    return cells


def expand_blocked_cells(cells, buffer_cells):
    blocked = {tuple(cell) for cell in cells}
    if buffer_cells <= 0:
        return blocked

    expanded = set()
    for i, j in blocked:
        for di in range(-buffer_cells, buffer_cells + 1):
            for dj in range(-buffer_cells, buffer_cells + 1):
                expanded.add((i + di, j + dj))
    return expanded


def solve_stairs_legacy(site, selected_playground, stairs, ground_floor_result=None):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("当前场地没有可用网格。")

    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])

    count = int(stairs["count"])
    min_dist_cells = float(stairs["min_dist_cells"])
    max_neighbor_dist = float(stairs["max_neighbor_dist"])
    min_edge_buffer = int(stairs.get("min_edge_buffer", 3))
    step = max(1, int(stairs["step"]))

    if count <= 0:
        raise ValueError("楼梯数量必须为正整数。")

    playground_cells = make_rectangle_cells(origin, width, height)
    occupied_blocked_cells = playground_cells
    buffered_blocked_cells = expand_blocked_cells(occupied_blocked_cells, min_edge_buffer)
    remaining_valid_cells = valid_cell_set - buffered_blocked_cells

    if not remaining_valid_cells:
        raise ValueError("扣除操场和首层功能空间缓冲区域后没有剩余可用网格。")

    buffered_valid_cells = {
        cell for cell in remaining_valid_cells if is_far_enough_from_irregular_boundary(cell, remaining_valid_cells, min_edge_buffer)
    }
    if not buffered_valid_cells:
        raise ValueError("当前边界缓冲过大，扣除缓冲后没有可用网格。")

    fixed_stair_items = generate_fixed_stair_positions(
        buffered_valid_cells,
        origin,
        width,
        height,
        min_dist_cells,
        max_neighbor_dist,
    )
    fixed_stairs = [item["cell"] for item in fixed_stair_items]
    fixed_stair_occupied = expand_stair_units(fixed_stairs)
    fixed_distance_blocked_count = 0
    sampled_candidate_cells = sorted(
        [
            cell
            for cell in remaining_valid_cells
            if can_place_stair_unit(cell, buffered_valid_cells)
            and not (stair_unit_cells(cell) & fixed_stair_occupied)
            if cell[0] % step == 0
            and cell[1] % step == 0
        ]
    )

    candidate_cells = sorted(
        [
            cell
            for cell in sampled_candidate_cells
            if is_valid_min_distance(cell, fixed_stairs, min_dist_cells)
        ]
    )
    fixed_distance_blocked_count = len(sampled_candidate_cells) - len(candidate_cells)

    max_additional_stairs = find_max_stairs_with_neighbor_distance(
        candidate_cells,
        fixed_stairs,
        min_dist_cells,
        max_neighbor_dist,
    )
    max_additional_stair_count = len(max_additional_stairs)
    requested_count = count
    effective_count = min(count, max_additional_stair_count)
    count_shortfall = max(0, requested_count - effective_count)

    result, search_debug = select_stairs_with_bounded_search(
        candidate_cells,
        fixed_stairs,
        effective_count,
        min_dist_cells,
        max_neighbor_dist,
    )

    if result is None:
        result = max_additional_stairs
        search_debug = {
            "mode": "fallback_max_feasible",
            "requested_count": requested_count,
            "generated_count": len(result),
        }

    all_stairs = fixed_stairs + result
    all_stair_cells = expand_stair_units(all_stairs)
    corridor_valid_cells = buffered_valid_cells | all_stair_cells
    corridor_result = try_build_corridor_network(corridor_valid_cells, all_stairs)
    if corridor_result is None:
        while result:
            result = result[:-1]
            all_stairs = fixed_stairs + result
            all_stair_cells = expand_stair_units(all_stairs)
            corridor_valid_cells = buffered_valid_cells | all_stair_cells
            corridor_result = try_build_corridor_network(corridor_valid_cells, all_stairs)
            if corridor_result is not None:
                break
        if corridor_result is None:
            all_stairs = fixed_stairs
            all_stair_cells = expand_stair_units(all_stairs)
            corridor_valid_cells = buffered_valid_cells | all_stair_cells
            corridor_result = build_corridor_network(corridor_valid_cells, all_stairs)

    count_shortfall = max(0, requested_count - len(result))

    return {
        "fixed_stairs": [[i, j] for i, j in fixed_stairs],
        "stairs": [[i, j] for i, j in result],
        "all_stairs": [[i, j] for i, j in all_stairs],
        "fixed_stair_cells": [[i, j] for i, j in sorted(expand_stair_units(fixed_stairs))],
        "stair_cells": [[i, j] for i, j in sorted(expand_stair_units(result))],
        "all_stair_cells": [[i, j] for i, j in sorted(all_stair_cells)],
        "stair_unit": {"width": STAIR_WIDTH, "height": STAIR_HEIGHT},
        "selected_playground": {
            "origin": [origin[0], origin[1]],
            "w": width,
            "h": height,
        },
        "corridors": corridor_result,
        "debug": {
            "candidate_count": len(candidate_cells),
            "sampled_candidate_count": len(sampled_candidate_cells),
            "fixed_distance_blocked_count": fixed_distance_blocked_count,
            "search": search_debug,
            "requested_additional_stair_count": requested_count,
            "generated_additional_stair_count": len(result),
            "additional_stair_shortfall": count_shortfall,
            "used_max_feasible_count": count_shortfall > 0,
            "min_edge_buffer": min_edge_buffer,
            "remaining_valid_count": len(remaining_valid_cells),
            "playground_cell_count": len(playground_cells),
            "ground_floor_blocked_cell_count": len(ground_floor_cells),
            "buffered_blocked_cell_count": len(buffered_blocked_cells & valid_cell_set),
            "fixed_stair_count": len(fixed_stairs),
            "max_additional_stair_count": max_additional_stair_count,
            "max_total_stair_count": len(fixed_stairs) + max_additional_stair_count,
            "corridor_cell_count": corridor_result["count"],
            "corridor_segment_count": len(corridor_result["paths"]),
        },
    }


def solve_stairs(site, selected_playground, stairs, ground_floor_result=None):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("当前场地没有可用网格。")

    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])

    group_count = int(stairs["count"])
    min_edge_buffer = int(stairs.get("min_edge_buffer", 3))
    step = max(1, int(stairs["step"]))
    cell_size = infer_site_cell_size(site)
    horizontal_gap_m = positive_float(
        stairs.get("group_horizontal_gap_m", stairs.get("max_neighbor_dist")),
        STAIR_GROUP_HORIZONTAL_GAP_M,
    )
    min_vertical_gap_m = positive_float(
        stairs.get("group_vertical_gap_m", stairs.get("min_dist_cells")),
        STAIR_GROUP_VERTICAL_GAP_M,
    )
    horizontal_gap_cells = nearest_meter_gap_cells(horizontal_gap_m, cell_size)
    min_vertical_gap_cells = strict_meter_gap_cells(min_vertical_gap_m, cell_size)
    random_seed = normalize_random_seed(stairs.get("seed"))
    stair_rng = random.Random(random_seed) if random_seed is not None else None

    if group_count <= 0:
        raise ValueError("楼梯组数量必须为正整数。")

    playground_cells = make_rectangle_cells(origin, width, height)
    occupied_blocked_cells = playground_cells
    remaining_valid_cells = valid_cell_set - occupied_blocked_cells

    if not remaining_valid_cells:
        raise ValueError("扣除操场后没有剩余可用网格。")

    buffered_valid_cells = {
        cell for cell in remaining_valid_cells if is_far_enough_from_irregular_boundary(cell, remaining_valid_cells, min_edge_buffer)
    }
    if not buffered_valid_cells:
        raise ValueError("当前边界缓冲过大，扣除缓冲后没有可用网格。")

    sampled_candidate_cells = sorted(
        [
            cell
            for cell in buffered_valid_cells
            if can_place_stair_unit(cell, buffered_valid_cells)
            if cell[0] % step == 0
            and cell[1] % step == 0
        ]
    )

    candidate_groups = []
    seen_group_keys = set()
    min_group_size = min(STAIR_GROUP_SIZE_CHOICES)
    for anchor in sampled_candidate_cells:
        group = make_maximal_stair_group_candidate(
            anchor,
            buffered_valid_cells,
            horizontal_gap_cells,
            min_group_size,
        )
        if group is None:
            continue
        group_key = tuple(group["origins"])
        if group_key in seen_group_keys:
            continue
        seen_group_keys.add(group_key)
        candidate_groups.append(group)

    selected_groups, selection_debug = select_stair_groups(
        candidate_groups,
        group_count,
        min_vertical_gap_cells,
        rng=stair_rng,
    )
    if not selected_groups:
        raise ValueError("当前参数下无法生成符合成组、水平间距和边界缓冲要求的楼梯。")

    result = [stair_origin for group in selected_groups for stair_origin in group["origins"]]
    all_stairs = result
    all_stair_cells = expand_stair_units(all_stairs)
    corridor_valid_cells = buffered_valid_cells | all_stair_cells
    corridor_result = try_build_grouped_corridor_network(corridor_valid_cells, selected_groups)
    if corridor_result is None:
        while selected_groups:
            selected_groups = selected_groups[:-1]
            result = [stair_origin for group in selected_groups for stair_origin in group["origins"]]
            all_stairs = result
            all_stair_cells = expand_stair_units(all_stairs)
            corridor_valid_cells = buffered_valid_cells | all_stair_cells
            corridor_result = try_build_grouped_corridor_network(corridor_valid_cells, selected_groups)
            if corridor_result is not None:
                break
        if corridor_result is None:
            raise ValueError("当前楼梯组之间无法生成可连通的走廊网络。")

    group_shortfall = max(0, group_count - len(selected_groups))

    return {
        "fixed_stairs": [],
        "stairs": [[i, j] for i, j in result],
        "all_stairs": [[i, j] for i, j in all_stairs],
        "fixed_stair_cells": [],
        "stair_cells": [[i, j] for i, j in sorted(expand_stair_units(result))],
        "all_stair_cells": [[i, j] for i, j in sorted(all_stair_cells)],
        "stair_groups": [
            {
                "anchor": [group["anchor"][0], group["anchor"][1]],
                "size": group["size"],
                "origins": [[i, j] for i, j in group["origins"]],
                "cells": [[i, j] for i, j in sorted(group["cells"])],
            }
            for group in selected_groups
        ],
        "stair_unit": {"width": STAIR_WIDTH, "height": STAIR_HEIGHT},
        "selected_playground": {
            "origin": [origin[0], origin[1]],
            "w": width,
            "h": height,
        },
        "corridors": corridor_result,
        "debug": {
            "mode": "grouped_stairs",
            "seed": random_seed,
            "selection": selection_debug,
            "requested_group_count": group_count,
            "generated_group_count": len(selected_groups),
            "generated_additional_stair_count": len(result),
            "additional_stair_shortfall": group_shortfall,
            "group_shortfall": group_shortfall,
            "used_max_feasible_count": group_shortfall > 0,
            "candidate_count": len(candidate_groups),
            "sampled_candidate_count": len(sampled_candidate_cells),
            "min_group_size": min_group_size,
            "max_candidate_group_size": max((group["size"] for group in candidate_groups), default=0),
            "horizontal_gap_m": horizontal_gap_m,
            "horizontal_gap_cells": horizontal_gap_cells,
            "min_vertical_gap_m": min_vertical_gap_m,
            "min_vertical_gap_cells": min_vertical_gap_cells,
            "cell_size": cell_size,
            "min_edge_buffer": min_edge_buffer,
            "remaining_valid_count": len(remaining_valid_cells),
            "playground_cell_count": len(playground_cells),
            "fixed_stair_count": 0,
            "max_additional_stair_count": sum(group["size"] for group in candidate_groups),
            "max_total_stair_count": len(result),
            "corridor_mode": corridor_result.get("mode", "connected_all_stairs"),
            "corridor_cell_count": corridor_result["count"],
            "corridor_segment_count": len(corridor_result["paths"]),
        },
    }


def normalize_floor_generation_request(floor_generation):
    floor_generation = floor_generation or {}
    classroom = floor_generation.get("classroom") or {}
    reserved_constraints = floor_generation.get("constraint_hooks") or {}

    params = {**DEFAULT_CLASSROOM_PARAMS, **classroom}
    floor_count = int(params.get("floor_count", 4) or 4)
    count_per_floor = int(params.get("count_per_floor", 6) or 6)
    iterations = max(1, int(params.get("iterations", 2) or 2))
    room_size = max(1, int(params.get("room_size", 2) or 2))
    room_width = max(1, int(params.get("room_width", room_size) or room_size))
    room_height = max(1, int(params.get("room_height", room_size) or room_size))
    room_width_b = max(1, int(params.get("room_width_b", room_width) or room_width))
    room_height_b = max(1, int(params.get("room_height_b", room_height) or room_height))
    room_shapes = [
        {"id": "A", "width": room_width, "height": room_height},
        {"id": "B", "width": room_width_b, "height": room_height_b},
    ]
    corridor_contact_min = max(1, int(params.get("corridor_contact_min", 1) or 1))
    neighbor_radius = max(1, int(params.get("neighbor_radius", 2) or 2))
    start_floor = max(1, int(params.get("start_floor", 1) or 1))

    if floor_count <= 0:
        raise ValueError("楼层数必须为正整数。")
    if count_per_floor < 0:
        raise ValueError("每层教室数量不能为负数。")

    return {
        "floor_count": floor_count,
        "classroom": {
            "count_per_floor": count_per_floor,
            "iterations": iterations,
            "room_size": room_size,
            "room_width": room_width,
            "room_height": room_height,
            "room_width_b": room_width_b,
            "room_height_b": room_height_b,
            "room_shapes": room_shapes,
            "corridor_contact_min": corridor_contact_min,
            "neighbor_radius": neighbor_radius,
            "start_floor": start_floor,
            "reserved": params.get("reserved") or {},
        },
        "constraint_hooks": {
            "cross_floor_non_overlap": True,
            "must_touch_corridor": True,
            "cannot_overlap_stairs": True,
            "cannot_overlap_corridors": True,
            "isolated_room_dies": False,
            "one_long_side_touches_corridor": True,
            "opposite_long_side_clearance": 6,
            "noise_is_soft_score_only": True,
            "reserved": reserved_constraints or {},
        },
    }


def collect_corridor_adjacency_cells(valid_cell_set, corridor_cells):
    corridor_set = {tuple(cell) for cell in corridor_cells}
    adjacent = set()

    for i, j in corridor_set:
        for ni, nj in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if (ni, nj) in valid_cell_set and (ni, nj) not in corridor_set:
                adjacent.add((ni, nj))

    return adjacent


def count_corridor_contacts(room_cells, corridor_set):
    contacts = 0
    for i, j in room_cells:
        for ni, nj in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if (ni, nj) in corridor_set:
                contacts += 1
    return contacts


def get_room_long_sides(origin, room_width, room_height):
    i0, j0 = origin
    if room_width >= room_height:
        return [
            {
                "side": "bottom",
                "cells": {(i, j0) for i in range(i0, i0 + room_width)},
                "outward": (0, -1),
            },
            {
                "side": "top",
                "cells": {(i, j0 + room_height - 1) for i in range(i0, i0 + room_width)},
                "outward": (0, 1),
            },
        ]

    return [
        {
            "side": "left",
            "cells": {(i0, j) for j in range(j0, j0 + room_height)},
            "outward": (-1, 0),
        },
        {
            "side": "right",
            "cells": {(i0 + room_width - 1, j) for j in range(j0, j0 + room_height)},
            "outward": (1, 0),
        },
    ]


def count_side_corridor_contacts(side_cells, outward, corridor_set):
    di, dj = outward
    return sum(1 for i, j in side_cells if (i + di, j + dj) in corridor_set)


def get_opposite_long_side_clearance_cells(long_side_cells, outward, clearance):
    di, dj = outward
    clearance_cells = set()
    for i, j in long_side_cells:
        for step in range(1, clearance + 1):
            clearance_cells.add((i + di * step, j + dj * step))
    return clearance_cells


def collect_room_candidates(valid_cell_set, corridor_cells, blocked_cells, room_shapes, corridor_contact_min):
    corridor_set = {tuple(cell) for cell in corridor_cells}
    blocked_cell_set = {tuple(cell) for cell in blocked_cells}

    if not valid_cell_set:
        return []

    i_values = [i for i, _ in valid_cell_set]
    j_values = [j for _, j in valid_cell_set]
    i_min, i_max = min(i_values), max(i_values)
    j_min, j_max = min(j_values), max(j_values)

    candidates = []
    seen_candidate_cells = set()
    seen_shape_sizes = set()
    for shape in room_shapes:
        shape_id = shape.get("id", "A")
        room_width = int(shape["width"])
        room_height = int(shape["height"])
        shape_size_key = (room_width, room_height)
        if shape_size_key in seen_shape_sizes:
            continue
        seen_shape_sizes.add(shape_size_key)
        for i0 in range(i_min, i_max - room_width + 2):
            for j0 in range(j_min, j_max - room_height + 2):
                room_cells = {(i, j) for i in range(i0, i0 + room_width) for j in range(j0, j0 + room_height)}
                if not room_cells.issubset(valid_cell_set):
                    continue

                if room_cells & blocked_cell_set:
                    continue

                cell_key = tuple(sorted(room_cells))
                if cell_key in seen_candidate_cells:
                    continue
                seen_candidate_cells.add(cell_key)

                long_sides = get_room_long_sides((i0, j0), room_width, room_height)
                side_contacts = [
                    {
                        **side,
                        "corridor_contacts": count_side_corridor_contacts(side["cells"], side["outward"], corridor_set),
                    }
                    for side in long_sides
                ]
                touching_long_sides = [side for side in side_contacts if side["corridor_contacts"] >= corridor_contact_min]
                if len(touching_long_sides) != 1:
                    continue

                corridor_contacts = count_corridor_contacts(room_cells, corridor_set)
                corridor_side = touching_long_sides[0]
                opposite_side = next(side for side in side_contacts if side["side"] != corridor_side["side"])
                clearance_cells = get_opposite_long_side_clearance_cells(opposite_side["cells"], opposite_side["outward"], 6)

                candidates.append(
                    {
                        "shape_id": shape_id,
                        "origin": [i0, j0],
                        "width": room_width,
                        "height": room_height,
                        "cells": [[i, j] for i, j in sorted(room_cells)],
                        "corridor_contacts": corridor_contacts,
                        "corridor_long_side": corridor_side["side"],
                        "opposite_long_side": opposite_side["side"],
                        "opposite_clearance_cells": [[i, j] for i, j in sorted(clearance_cells)],
                    }
                )

    return candidates


def rank_room_candidates(candidates, weight_lookup):
    ranked = []
    for item in candidates:
        noise_score = score_playground_cells(item["cells"], weight_lookup)
        average_noise = average_cell_weight(item["cells"], weight_lookup)
        ranked.append(
            {
                **item,
                "score": item["corridor_contacts"] * 1000,
                "noise_score": noise_score,
                "average_noise": average_noise,
                "low_noise_bonus": 0,
            }
        )

    ranked.sort(
        key=lambda item: (
            -item["score"],
            item["origin"][0],
            item["origin"][1],
        )
    )
    return ranked


def classroom_has_neighbor(room_cells, other_room_cells_list, neighbor_radius):
    for other_cells in other_room_cells_list:
        if room_cells == other_cells:
            continue
        for i1, j1 in room_cells:
            for i2, j2 in other_cells:
                if max(abs(i1 - i2), abs(j1 - j2)) <= neighbor_radius:
                    return True
    return False


def apply_isolation_decay(selected_candidates, neighbor_radius):
    if len(selected_candidates) <= 1:
        return selected_candidates

    room_sets = [{tuple(cell) for cell in item["cells"]} for item in selected_candidates]
    survivors = []

    for index, candidate in enumerate(selected_candidates):
        others = room_sets[:index] + room_sets[index + 1 :]
        if classroom_has_neighbor(room_sets[index], others, neighbor_radius):
            survivors.append(candidate)

    return survivors


def candidate_cell_set(candidate):
    return {tuple(cell) for cell in candidate["cells"]}


def candidate_clearance_set(candidate):
    return {tuple(cell) for cell in candidate.get("opposite_clearance_cells", [])}


def classroom_neighbor_bonus(candidate_cells, occupied_cells, neighbor_radius):
    if not occupied_cells:
        return 0

    bonus = 0
    for i1, j1 in candidate_cells:
        for i2, j2 in occupied_cells:
            distance = max(abs(i1 - i2), abs(j1 - j2))
            if 0 < distance <= neighbor_radius:
                bonus += neighbor_radius - distance + 1
    return bonus


def build_floor_plan(
    candidates,
    count_per_floor,
    neighbor_radius=2,
    cluster_weight=250,
    forced_first=None,
    diversity_penalty_cells=None,
    diversity_penalty_weight=0,
):
    selected = []
    occupied = set()
    clearance_blocked = set()
    remaining = list(candidates)
    diversity_penalty_cells = diversity_penalty_cells or set()

    if forced_first is not None and count_per_floor > 0:
        forced_cells = candidate_cell_set(forced_first)
        selected.append(
            {
                **forced_first,
                "cluster_bonus": 0,
                "ca_score": forced_first["score"],
            }
        )
        occupied.update(forced_cells)
        clearance_blocked.update(candidate_clearance_set(forced_first))
        remaining = [item for item in remaining if item is not forced_first]

    while remaining and len(selected) < count_per_floor:
        scored_candidates = []
        for candidate in remaining:
            cells = candidate_cell_set(candidate)
            if cells & occupied:
                continue
            if cells & clearance_blocked:
                continue
            cluster_bonus = classroom_neighbor_bonus(cells, occupied, neighbor_radius)
            diversity_penalty = len(cells & diversity_penalty_cells) * diversity_penalty_weight
            scored_candidates.append(
                {
                    "candidate": candidate,
                    "cells": cells,
                    "cluster_bonus": cluster_bonus,
                    "ca_score": candidate["score"] + cluster_bonus * cluster_weight - diversity_penalty,
                }
            )

        if not scored_candidates:
            break

        scored_candidates.sort(
            key=lambda item: (
                -item["ca_score"],
                -item["cluster_bonus"],
                item["candidate"]["average_noise"],
                item["candidate"]["origin"][0],
                item["candidate"]["origin"][1],
            )
        )

        chosen = scored_candidates[0]
        selected.append(
            {
                **chosen["candidate"],
                "cluster_bonus": chosen["cluster_bonus"],
                "ca_score": chosen["ca_score"],
            }
        )
        occupied.update(chosen["cells"])
        clearance_blocked.update(candidate_clearance_set(chosen["candidate"]))
        remaining = [item for item in remaining if item is not chosen["candidate"]]


    return selected


def get_plan_key(plan):
    return tuple(
        sorted(
            tuple(sorted(tuple(cell) for cell in item.get("cells", [])))
            for item in plan
        )
    )


def build_floor_plan_options(ranked_candidates, count_per_floor, neighbor_radius=2, max_options=80):
    options_by_key = {}

    def add_plan(plan):
        if plan:
            options_by_key[get_plan_key(plan)] = plan

    add_plan(build_floor_plan(ranked_candidates, count_per_floor, neighbor_radius))

    for seed_index, seed in enumerate(ranked_candidates[:max_options]):
        if len(options_by_key) >= max_options:
            break
        reordered = [seed] + ranked_candidates[:seed_index] + ranked_candidates[seed_index + 1 :]
        add_plan(build_floor_plan(reordered, count_per_floor, neighbor_radius, forced_first=seed))

    previous_option_cells = set()
    for plan in options_by_key.values():
        previous_option_cells.update(plan_occupied_cells(plan))

    for offset in range(1, min(len(ranked_candidates), max_options)):
        if len(options_by_key) >= max_options:
            break
        rotated = ranked_candidates[offset:] + ranked_candidates[:offset]
        add_plan(
            build_floor_plan(
                rotated,
                count_per_floor,
                neighbor_radius,
                diversity_penalty_cells=previous_option_cells,
                diversity_penalty_weight=120,
            )
        )
        for plan in options_by_key.values():
            previous_option_cells.update(plan_occupied_cells(plan))

    options = list(options_by_key.values())
    options.sort(
        key=lambda plan: (
            -len(plan),
            -sum(item["score"] for item in plan),
            get_plan_key(plan),
        )
    )
    return options[:max_options]


def plan_occupied_cells(plan):
    occupied = set()
    for item in plan:
        occupied.update(candidate_cell_set(item))
    return occupied


def plan_noise_score(plan):
    return sum(item.get("noise_score", 0) for item in plan)


def serialize_classroom_candidate(item, index):
    return {
        "id": index + 1,
        "shape_id": item.get("shape_id", "A"),
        "origin": item["origin"],
        "width": item.get("width"),
        "height": item.get("height"),
        "cells": item["cells"],
        "score": item["score"],
        "ca_score": item.get("ca_score", item["score"]),
        "noise_score": item["noise_score"],
        "average_noise": item["average_noise"],
        "low_noise_bonus": item["low_noise_bonus"],
        "cluster_bonus": item.get("cluster_bonus", 0),
        "corridor_contacts": item["corridor_contacts"],
        "corridor_distance_cells": item.get("corridor_distance_cells"),
        "corridor_long_side": item.get("corridor_long_side"),
        "opposite_long_side": item.get("opposite_long_side"),
    }


def serialize_floor_plan_option(plan, option_index):
    return {
        "id": option_index + 1,
        "count": len(plan),
        "noise_score_sum": plan_noise_score(plan),
        "rooms": [serialize_classroom_candidate(item, index) for index, item in enumerate(plan)],
    }


def choose_floor_plan_sequence(plan_options, generated_floor_count):
    if generated_floor_count <= 0:
        return []

    searchable_options = plan_options + [[]]
    best_sequence = []
    best_score = None

    def score_sequence(sequence):
        return (
            sum(len(plan) for plan in sequence),
            sum(sum(item["score"] for item in plan) for plan in sequence),
        )

    def search(sequence, previous_occupied):
        nonlocal best_sequence, best_score

        if len(sequence) == generated_floor_count:
            current_score = score_sequence(sequence)
            if best_score is None or current_score > best_score:
                best_score = current_score
                best_sequence = sequence[:]
            return

        for plan in searchable_options:
            occupied = plan_occupied_cells(plan)
            if occupied & previous_occupied:
                continue
            search(sequence + [plan], occupied)

    search([], set())
    return best_sequence


def choose_floor_plan_with_lookahead(
    ranked_candidates,
    previous_floor_occupied,
    count_per_floor,
    has_next_floor,
    neighbor_radius,
):
    available = [
        candidate
        for candidate in ranked_candidates
        if not (candidate_cell_set(candidate) & previous_floor_occupied)
    ]
    options = build_floor_plan_options(available, count_per_floor, neighbor_radius)
    if not options:
        return [], len(available), []

    def next_floor_capacity(plan):
        if not has_next_floor:
            return 0

        occupied = plan_occupied_cells(plan)
        next_available = [
            candidate
            for candidate in ranked_candidates
            if not (candidate_cell_set(candidate) & occupied)
        ]
        return len(build_floor_plan(next_available, count_per_floor, neighbor_radius))

    options.sort(
        key=lambda plan: (
            -len(plan),
            -next_floor_capacity(plan),
            -sum(item["score"] for item in plan),
            get_plan_key(plan),
        )
    )
    return options[0], len(available), options[:10]


CLASSROOM_WIDTH = 3
CLASSROOM_HEIGHT = 2
CLASSROOM_NS_GAP = 6
CLASSROOM_NORTH_GAP = 2
CLASSROOM_FOURTH_TO_SECOND_NORTH_GAP_METERS = 12
CLASSROOM_MAX_OVERLAP_CELLS = 2
CLASSROOM_GENERATION_ATTEMPTS = 180
DEFAULT_CLASSROOM_FLOOR_COUNT = 4


def normalize_random_seed(value):
    if value in (None, ""):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isfinite(numeric) and numeric.is_integer():
        return int(numeric)
    return str(value)


def normalize_floor_counts(classroom_params, floor_count=DEFAULT_CLASSROOM_FLOOR_COUNT):
    floor_counts = classroom_params.get("floor_counts")
    if floor_counts is None and "count_per_floor" not in classroom_params:
        floor_counts = DEFAULT_CLASSROOM_PARAMS.get("floor_counts", {})
    fallback_count = classroom_params.get("count_per_floor", 20)
    try:
        fallback_count = int(fallback_count if fallback_count is not None else 20)
    except (TypeError, ValueError):
        fallback_count = 20

    counts = []
    for floor_index in range(floor_count):
        value = fallback_count
        if isinstance(floor_counts, list) and floor_index < len(floor_counts):
            value = floor_counts[floor_index]
        elif isinstance(floor_counts, dict):
            value = floor_counts.get(str(floor_index), floor_counts.get(floor_index, fallback_count))

        try:
            count = int(value if value is not None else fallback_count)
        except (TypeError, ValueError):
            count = fallback_count
        if count < 0:
            raise ValueError("每层教室数量不能为负数。")
        counts.append(count)

    return counts


def get_site_cell_size(site):
    for rect in site.get("cell_rects", []):
        size = rect.get("w") or rect.get("h")
        if size:
            return float(size)
    return 1.0


def cell_size_to_meters(cell_size):
    return cell_size / 1000 if cell_size > 100 else cell_size


def max_distance_to_corridor_cells(distance, cell_size):
    try:
        distance = float(distance)
    except (TypeError, ValueError):
        distance = 12
    if distance < 0:
        raise ValueError("教室离走廊的最大距离不能为负数。")
    if distance == 0:
        return 0
    cell_size_in_meters = cell_size / 1000 if cell_size > 100 else cell_size
    return max(1, int(math.ceil(distance / max(cell_size_in_meters, 1))))


def build_corridor_distance_lookup(valid_cell_set, corridor_cells):
    corridor_set = {tuple(cell) for cell in corridor_cells}
    starts = sorted(corridor_set & valid_cell_set)
    if not starts:
        return {}

    distances = {cell: 0 for cell in starts}
    queue = deque(starts)
    while queue:
        i, j = queue.popleft()
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if neighbor not in valid_cell_set or neighbor in distances:
                continue
            distances[neighbor] = distances[(i, j)] + 1
            queue.append(neighbor)
    return distances


def room_rect_cells(origin, width=CLASSROOM_WIDTH, height=CLASSROOM_HEIGHT):
    return rectangle_cells(origin, width, height)


def room_ns_gap_ok(candidate, rooms, min_gap=CLASSROOM_NS_GAP):
    x, y = candidate["origin"]
    cells = candidate_cell_set(candidate)
    x_range = set(range(x, x + CLASSROOM_WIDTH))
    for room in rooms:
        if cells & candidate_cell_set(room):
            return False
        other_x, other_y = room["origin"]
        other_x_range = set(range(other_x, other_x + CLASSROOM_WIDTH))
        if not (x_range & other_x_range):
            continue
        if y >= other_y:
            vertical_gap = y - (other_y + CLASSROOM_HEIGHT - 1) - 1
        else:
            vertical_gap = other_y - (y + CLASSROOM_HEIGHT - 1) - 1
        if vertical_gap <= min_gap:
            return False
    return True


def room_overlap_ok_with_previous(candidate, previous_rooms):
    candidate_cells = candidate_cell_set(candidate)
    for previous in previous_rooms:
        overlap = candidate_cells & candidate_cell_set(previous)
        if not overlap:
            continue
        if previous_room_overlap_side(previous, overlap) is None:
            return False
    return True


def previous_room_overlap_side(previous, overlap):
    previous_x, previous_y = previous["origin"]
    previous_width = int(previous.get("width") or CLASSROOM_WIDTH)
    previous_height = int(previous.get("height") or CLASSROOM_HEIGHT)
    left_strip = {(previous_x, previous_y + dy) for dy in range(previous_height)}
    right_strip = {(previous_x + previous_width - 1, previous_y + dy) for dy in range(previous_height)}
    if overlap == left_strip and len(overlap) == CLASSROOM_MAX_OVERLAP_CELLS:
        return "left"
    if overlap == right_strip and len(overlap) == CLASSROOM_MAX_OVERLAP_CELLS:
        return "right"
    return None


def candidate_previous_overlap_updates(candidate, previous_rooms, previous_overlap_usage):
    candidate_cells = candidate_cell_set(candidate)
    updates = []

    for previous_index, previous in enumerate(previous_rooms):
        overlap = candidate_cells & candidate_cell_set(previous)
        if not overlap:
            continue

        side = previous_room_overlap_side(previous, overlap)
        if side is None:
            return None

        used = previous_overlap_usage.get(previous_index, {"side": None, "count": 0})
        if used["side"] is not None and used["side"] != side:
            return None
        if used["count"] + len(overlap) > CLASSROOM_MAX_OVERLAP_CELLS:
            return None

        updates.append((previous_index, side, len(overlap)))

    return updates


def apply_previous_overlap_updates(previous_overlap_usage, updates):
    for previous_index, side, overlap_count in updates:
        used = previous_overlap_usage.setdefault(previous_index, {"side": side, "count": 0})
        used["side"] = used["side"] or side
        used["count"] += overlap_count


def room_north_gap_ok(candidate, previous_rooms, min_gap=CLASSROOM_NORTH_GAP):
    x, y = candidate["origin"]
    x_range = range(x, x + CLASSROOM_WIDTH)
    north_rooms = []
    for previous in previous_rooms:
        px, py = previous["origin"]
        px_range = range(px, px + CLASSROOM_WIDTH)
        if set(x_range) & set(px_range) and py > y:
            north_rooms.append(previous)
    if not north_rooms:
        return True
    nearest = min(north_rooms, key=lambda room: room["origin"][1] - y)
    vertical_gap = nearest["origin"][1] - (y + CLASSROOM_HEIGHT - 1) - 1
    return vertical_gap > min_gap


def room_north_gap_meters_ok(candidate, reference_rooms, min_gap_meters, cell_size):
    x, y = candidate["origin"]
    width = int(candidate.get("width") or CLASSROOM_WIDTH)
    height = int(candidate.get("height") or CLASSROOM_HEIGHT)
    x_range = set(range(x, x + width))
    cell_size_meters = cell_size_to_meters(cell_size)

    for reference in reference_rooms or []:
        ref_x, ref_y = reference["origin"]
        ref_width = int(reference.get("width") or CLASSROOM_WIDTH)
        ref_x_range = set(range(ref_x, ref_x + ref_width))
        if not (x_range & ref_x_range) or ref_y <= y:
            continue

        vertical_gap = ref_y - (y + height - 1) - 1
        if vertical_gap * cell_size_meters <= min_gap_meters:
            return False

    return True


def collect_fixed_classroom_candidates(valid_cell_set, blocked_cells, weight_lookup, corridor_distance_lookup=None, max_corridor_distance_cells=None):
    blocked = {tuple(cell) for cell in blocked_cells}
    if not valid_cell_set:
        return []
    i_values = [i for i, _ in valid_cell_set]
    j_values = [j for _, j in valid_cell_set]
    candidates = []
    for i0 in range(min(i_values), max(i_values) - CLASSROOM_WIDTH + 2):
        for j0 in range(min(j_values), max(j_values) - CLASSROOM_HEIGHT + 2):
            cells = room_rect_cells((i0, j0))
            if not cells.issubset(valid_cell_set):
                continue
            if cells & blocked:
                continue
            corridor_distances = []
            if corridor_distance_lookup is not None and max_corridor_distance_cells is not None:
                corridor_distances = [corridor_distance_lookup.get(cell) for cell in cells]
                if any(distance is None for distance in corridor_distances):
                    continue
                if min(corridor_distances) > max_corridor_distance_cells:
                    continue
            cell_list = [[i, j] for i, j in sorted(cells)]
            noise_score = score_playground_cells(cell_list, weight_lookup)
            min_corridor_distance = min(corridor_distances) if corridor_distances else None
            candidates.append(
                {
                    "shape_id": "A",
                    "origin": [i0, j0],
                    "width": CLASSROOM_WIDTH,
                    "height": CLASSROOM_HEIGHT,
                    "cells": cell_list,
                    "score": 0,
                    "ca_score": 0,
                    "noise_score": noise_score,
                    "average_noise": average_cell_weight(cell_list, weight_lookup),
                    "low_noise_bonus": 0,
                    "cluster_bonus": 0,
                    "corridor_contacts": 0,
                    "corridor_distance_cells": min_corridor_distance,
                }
            )
    return candidates


def normalize_edge_buffer(value, fallback):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return fallback


def choose_random_classrooms(
    candidates,
    target_count,
    rng,
    previous_rooms=None,
    require_previous_rules=False,
    north_gap_reference_rooms=None,
    north_gap_min_meters=None,
    cell_size=None,
):
    previous_rooms = previous_rooms or []
    previous_overlap_usage = {}
    selected = []
    shuffled = candidates[:]
    rng.shuffle(shuffled)
    for candidate in shuffled:
        if not room_ns_gap_ok(candidate, selected):
            continue
        if require_previous_rules:
            if not room_overlap_ok_with_previous(candidate, previous_rooms):
                continue
            overlap_updates = candidate_previous_overlap_updates(candidate, previous_rooms, previous_overlap_usage)
            if overlap_updates is None:
                continue
            if not room_north_gap_ok(candidate, previous_rooms):
                continue
        else:
            overlap_updates = []
        if north_gap_reference_rooms and north_gap_min_meters is not None and cell_size is not None:
            if not room_north_gap_meters_ok(candidate, north_gap_reference_rooms, north_gap_min_meters, cell_size):
                continue
        selected.append(candidate)
        apply_previous_overlap_updates(previous_overlap_usage, overlap_updates)
        if len(selected) >= target_count:
            break
    return selected


def floor_result(floor_index, rooms, target_count, attempts=0):
    return {
        "floor_index": floor_index,
        "label": f"{floor_index + 1}F",
        "generated": target_count > 0,
        "classrooms": [serialize_classroom_candidate(room, index) for index, room in enumerate(rooms)],
        "plan_options": [],
        "noise_score_sum": plan_noise_score(rooms),
        "count": len(rooms),
        "ca_debug": {
            "iterations": attempts,
            "seed_candidates": len(rooms),
            "shortfall": max(0, target_count - len(rooms)),
            "rule": "fixed_12m_by_8m_layered_random",
        },
    }


def generate_classrooms(site, stairs_result, floor_generation):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("当前场地没有可用网格，无法生成教室。")

    floor_generation = floor_generation or {}
    classroom_params = floor_generation.get("classroom") or {}
    floor_count = DEFAULT_CLASSROOM_FLOOR_COUNT
    floor_counts = normalize_floor_counts(classroom_params, floor_count)
    max_corridor_distance = classroom_params.get("max_corridor_distance", DEFAULT_CLASSROOM_PARAMS["max_corridor_distance"])
    cell_size = get_site_cell_size(site)
    max_corridor_distance_cells = max_distance_to_corridor_cells(max_corridor_distance, cell_size)
    min_edge_buffer = normalize_edge_buffer(classroom_params.get("min_edge_buffer"), DEFAULT_CLASSROOM_PARAMS["min_edge_buffer"])
    classroom_valid_cell_set = {
        cell for cell in valid_cell_set if is_far_enough_from_irregular_boundary(cell, valid_cell_set, min_edge_buffer)
    }
    weight_lookup = get_weight_lookup(site)
    blocked_cells = set()
    corridor_cells = []
    if stairs_result:
        blocked_cells.update({tuple(cell) for cell in (stairs_result.get("all_stair_cells") or stairs_result.get("all_stairs", []))})
        corridor_cells = stairs_result.get("corridors", {}).get("cells", [])
        blocked_cells.update({tuple(cell) for cell in corridor_cells})
    selected_playground = stairs_result.get("selected_playground") if isinstance(stairs_result, dict) else None
    if selected_playground:
        blocked_cells.update(
            make_rectangle_cells(
                tuple(selected_playground["origin"]),
                int(selected_playground["w"]),
                int(selected_playground["h"]),
            )
        )

    corridor_distance_lookup = build_corridor_distance_lookup(valid_cell_set, corridor_cells)
    corridor_distance_limit_cells = max_corridor_distance_cells if corridor_distance_lookup else None
    candidates = collect_fixed_classroom_candidates(
        classroom_valid_cell_set,
        blocked_cells,
        weight_lookup,
        corridor_distance_lookup,
        corridor_distance_limit_cells,
    )
    random_seed = normalize_random_seed(classroom_params.get("seed"))
    rng = random.Random(random_seed)
    best_floors = None
    best_score = -1
    attempts_used = 0

    for attempt in range(1, CLASSROOM_GENERATION_ATTEMPTS + 1):
        floors_for_attempt = []
        previous_floor = []
        for floor_index, target_count in enumerate(floor_counts):
            if target_count <= 0:
                floor_rooms = []
            elif floor_index == 0:
                floor_rooms = choose_random_classrooms(candidates, target_count, rng)
            else:
                second_floor_rooms = floors_for_attempt[1] if floor_index == 3 and len(floors_for_attempt) > 1 else None
                floor_rooms = choose_random_classrooms(
                    candidates,
                    target_count,
                    rng,
                    previous_floor,
                    True,
                    second_floor_rooms,
                    CLASSROOM_FOURTH_TO_SECOND_NORTH_GAP_METERS if second_floor_rooms else None,
                    cell_size if second_floor_rooms else None,
                )
            floors_for_attempt.append(floor_rooms)
            previous_floor = floor_rooms

        score = sum(len(floor_rooms) for floor_rooms in floors_for_attempt)
        if score > best_score:
            best_score = score
            best_floors = floors_for_attempt
            attempts_used = attempt
        if all(len(floor_rooms) >= target_count for floor_rooms, target_count in zip(floors_for_attempt, floor_counts)):
            attempts_used = attempt
            break

    generated_floor_rooms = best_floors or [[] for _ in range(floor_count)]
    floors = [
        floor_result(floor_index, generated_floor_rooms[floor_index], floor_counts[floor_index], attempts_used)
        for floor_index in range(floor_count)
    ]

    return {
        "mode": "fixed_layered_classroom_generator",
        "message": "已按固定12m×8m教室单元在2至4层生成教室。",
        "generation": {
            "floor_count": 4,
            "classroom": {
                "count_per_floor": floor_counts[0] if floor_counts else 0,
                "floor_counts": floor_counts,
                "max_corridor_distance": max_corridor_distance,
                "max_corridor_distance_cells": max_corridor_distance_cells,
                "fourth_to_second_north_gap": CLASSROOM_FOURTH_TO_SECOND_NORTH_GAP_METERS,
                "min_edge_buffer": min_edge_buffer,
                "seed": random_seed,
                "room_width": CLASSROOM_WIDTH,
                "room_height": CLASSROOM_HEIGHT,
                "start_floor": 0,
            },
        },
        "floors": floors,
        "debug": {
            "ranked_candidate_count": len(candidates),
            "corridor_cell_count": len(stairs_result.get("corridors", {}).get("cells") or []),
            "attempts_used": attempts_used,
            "room_size_cells": [CLASSROOM_WIDTH, CLASSROOM_HEIGHT],
            "floor_counts": floor_counts,
            "max_corridor_distance_cells": max_corridor_distance_cells,
            "fourth_to_second_north_gap": CLASSROOM_FOURTH_TO_SECOND_NORTH_GAP_METERS,
            "min_edge_buffer": min_edge_buffer,
            "seed": random_seed,
            "classroom_valid_cell_count": len(classroom_valid_cell_set),
        },
    }


def normalize_ground_floor_request(ground_floor):
    ground_floor = ground_floor or {}
    unit_overrides = ground_floor.get("units") or {}
    random_seed = ground_floor.get("seed")
    attempts = max(1, int(ground_floor.get("attempts", 450) or 450))
    min_edge_buffer = normalize_edge_buffer(ground_floor.get("min_edge_buffer"), DEFAULT_GROUND_FLOOR_EDGE_BUFFER)

    units = []
    for default_unit in DEFAULT_GROUND_FLOOR_UNITS:
        override = unit_overrides.get(default_unit["key"], {}) if isinstance(unit_overrides, dict) else {}
        width = max(1, int(override.get("width", default_unit["width"]) or default_unit["width"]))
        height = max(1, int(override.get("height", default_unit["height"]) or default_unit["height"]))
        units.append({**default_unit, "width": width, "height": height, "area": width * height})

    return {"units": units, "seed": random_seed, "attempts": attempts, "min_edge_buffer": min_edge_buffer}


def rectangle_cells(origin, width, height):
    i0, j0 = origin
    return {(i, j) for i in range(i0, i0 + width) for j in range(j0, j0 + height)}


def playground_horizontal_reference(selected_playground):
    if not selected_playground:
        return None
    origin = selected_playground.get("origin")
    if not origin:
        return None
    return float(origin[0]) + float(selected_playground.get("w", 0)) / 2


def ground_floor_candidate_sort_key(candidate, selected_playground):
    cells = candidate["cells"]
    north = max(j for _, j in cells)
    west = min(i for i, _ in cells)
    east = max(i for i, _ in cells)
    center_i = (west + east) / 2
    playground_center_i = playground_horizontal_reference(selected_playground)
    horizontal_distance = abs(center_i - playground_center_i) if playground_center_i is not None else 0
    return (-north, -horizontal_distance, west, candidate["origin"][1])


def collect_ground_floor_candidates(valid_cell_set, blocked_cells, unit):
    blocked_cell_set = {tuple(cell) for cell in blocked_cells}
    if not valid_cell_set:
        return []

    i_values = [i for i, _ in valid_cell_set]
    j_values = [j for _, j in valid_cell_set]
    i_min, i_max = min(i_values), max(i_values)
    j_min, j_max = min(j_values), max(j_values)
    candidates = []
    orientations = [(unit["width"], unit["height"])]

    for width, height in orientations:
        for i0 in range(i_min, i_max - width + 2):
            for j0 in range(j_min, j_max - height + 2):
                cells = rectangle_cells((i0, j0), width, height)
                if not cells.issubset(valid_cell_set):
                    continue
                if cells & blocked_cell_set:
                    continue
                candidates.append({"origin": [i0, j0], "width": width, "height": height, "cells": cells})

    return candidates


def generate_ground_floor(site, selected_playground, stairs_result, ground_floor):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("当前场地没有可用网格，无法生成首层功能空间。")

    config = normalize_ground_floor_request(ground_floor)
    ground_floor_valid_cell_set = {
        cell for cell in valid_cell_set if is_far_enough_from_irregular_boundary(cell, valid_cell_set, config["min_edge_buffer"])
    }
    blocked = set()

    if selected_playground:
        blocked.update(
            make_rectangle_cells(
                tuple(selected_playground["origin"]),
                int(selected_playground["w"]),
                int(selected_playground["h"]),
            )
        )

    if stairs_result:
        blocked.update({tuple(cell) for cell in (stairs_result.get("all_stair_cells") or stairs_result.get("all_stairs", []))})
        blocked.update({tuple(cell) for cell in stairs_result.get("corridors", {}).get("cells", [])})

    units = [unit for unit in config["units"] if unit["key"] == "laboratory"]
    spaces = []
    failed_units = []

    for unit in units:
        candidates = sorted(
            collect_ground_floor_candidates(ground_floor_valid_cell_set, blocked, unit),
            key=lambda candidate: ground_floor_candidate_sort_key(candidate, selected_playground),
        )
        placed = candidates[0] if candidates else None

        if not placed:
            failed_units.append({"key": unit["key"], "name": unit["name"], "width": unit["width"], "height": unit["height"]})
            continue

        blocked.update(placed["cells"])
        spaces.append(
            {
                "id": len(spaces) + 1,
                "key": unit["key"],
                "name": unit["name"],
                "origin": placed["origin"],
                "width": placed["width"],
                "height": placed["height"],
                "area": placed["width"] * placed["height"],
                "cells": [[i, j] for i, j in sorted(placed["cells"])],
            }
        )

    return {
        "mode": "ground_floor_laboratory_priority_generator",
        "floor_index": 0,
        "label": "1F",
        "spaces": spaces,
        "failed_units": failed_units,
        "generation": config,
        "debug": {
            "placed_count": len(spaces),
            "failed_count": len(failed_units),
            "blocked_count": len(blocked),
            "min_edge_buffer": config["min_edge_buffer"],
            "ground_floor_valid_cell_count": len(ground_floor_valid_cell_set),
            "allows_playground_overlap": False,
            "placement_priority": ["northmost", "horizontally_farthest_from_playground"],
        },
    }


def collect_ground_floor_candidates(valid_cell_set, blocked_cells, unit):
    blocked_cell_set = {tuple(cell) for cell in blocked_cells}
    if not valid_cell_set:
        return []

    i_values = [i for i, _ in valid_cell_set]
    j_values = [j for _, j in valid_cell_set]
    i_min, i_max = min(i_values), max(i_values)
    j_min, j_max = min(j_values), max(j_values)
    candidates = []
    orientations = [(unit["width"], unit["height"])]
    if unit["width"] != unit["height"]:
        orientations.append((unit["height"], unit["width"]))

    for width, height in orientations:
        for i0 in range(i_min, i_max - width + 2):
            for j0 in range(j_min, j_max - height + 2):
                cells = rectangle_cells((i0, j0), width, height)
                if not cells.issubset(valid_cell_set):
                    continue
                if cells & blocked_cell_set:
                    continue
                candidates.append({"origin": [i0, j0], "width": width, "height": height, "cells": cells})

    return candidates


def generate_ground_floor(site, selected_playground, stairs_result, ground_floor):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    config = normalize_ground_floor_request(ground_floor)
    rng = random.Random(config["seed"])
    blocked = set()

    if selected_playground:
        blocked.update(
            make_rectangle_cells(
                tuple(selected_playground["origin"]),
                int(selected_playground["w"]),
                int(selected_playground["h"]),
            )
        )

    if stairs_result:
        blocked.update({tuple(cell) for cell in (stairs_result.get("all_stair_cells") or stairs_result.get("all_stairs", []))})
        blocked.update({tuple(cell) for cell in stairs_result.get("corridors", {}).get("cells", [])})

    units = sorted(config["units"], key=lambda item: item["area"], reverse=True)
    spaces = []
    failed_units = []

    for unit in units:
        candidates = collect_ground_floor_candidates(valid_cell_set, blocked, unit)
        placed = None
        for _ in range(config["attempts"]):
            if not candidates:
                break
            candidate = rng.choice(candidates)
            candidate_cells = candidate["cells"]
            if candidate_cells & blocked:
                candidates.remove(candidate)
                continue
            placed = candidate
            break

        if not placed:
            failed_units.append({"key": unit["key"], "name": unit["name"], "width": unit["width"], "height": unit["height"]})
            continue

        blocked.update(placed["cells"])
        spaces.append(
            {
                "id": len(spaces) + 1,
                "key": unit["key"],
                "name": unit["name"],
                "origin": placed["origin"],
                "width": placed["width"],
                "height": placed["height"],
                "area": placed["width"] * placed["height"],
                "cells": [[i, j] for i, j in sorted(placed["cells"])],
            }
        )

    return {
        "mode": "ground_floor_random_ca_generator",
        "floor_index": 0,
        "label": "1F",
        "spaces": spaces,
        "failed_units": failed_units,
        "generation": config,
        "debug": {
            "placed_count": len(spaces),
            "failed_count": len(failed_units),
            "blocked_count": len(blocked),
            "allows_playground_overlap": False,
        },
    }


def cells_from_items(items):
    cells = set()
    for item in items or []:
        for cell in item.get("cells", []):
            cells.add(tuple(cell))
    return cells


def adjacent_passable_cells(cells, passable_cells):
    adjacent = set()
    for i, j in cells:
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if neighbor in passable_cells:
                adjacent.add(neighbor)
    return adjacent


def classroom_frontage_options(room, passable_cells):
    origin = room.get("origin")
    if origin:
        x, y = origin
        width = int(room.get("width") or CLASSROOM_WIDTH)
        height = int(room.get("height") or CLASSROOM_HEIGHT)
        sides = [
            {"side": "bottom", "cells": {(i, y - 1) for i in range(x, x + width)}},
            {"side": "top", "cells": {(i, y + height) for i in range(x, x + width)}},
        ]
        if height > width:
            sides = [
                {"side": "left", "cells": {(x - 1, j) for j in range(y, y + height)}},
                {"side": "right", "cells": {(x + width, j) for j in range(y, y + height)}},
            ]
    else:
        room_cells = {tuple(cell) for cell in room.get("cells", [])}
        sides = [{"side": "adjacent", "cells": adjacent_passable_cells(room_cells, passable_cells)}]

    options = []
    for side in sides:
        cells = side["cells"] & passable_cells
        if cells:
            options.append({**side, "cells": cells})
    return options


def choose_classroom_frontage(room, passable_cells, target_cells):
    options = classroom_frontage_options(room, passable_cells)
    if not options:
        return None
    if not target_cells:
        return max(options, key=lambda item: len(item["cells"]))

    def option_distance(option):
        best = None
        for i, j in option["cells"]:
            for ti, tj in target_cells:
                distance = abs(i - ti) + abs(j - tj)
                if best is None or distance < best:
                    best = distance
        return best if best is not None else float("inf")

    return min(options, key=lambda item: (option_distance(item), -len(item["cells"]), item["side"]))


def connected_components(cells):
    remaining = set(cells)
    components = []
    while remaining:
        start = remaining.pop()
        component = {start}
        queue = deque([start])
        while queue:
            i, j = queue.popleft()
            for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if neighbor not in remaining:
                    continue
                remaining.remove(neighbor)
                component.add(neighbor)
                queue.append(neighbor)
        components.append(component)
    return components


def shortest_path_between_cell_sets(passable_cells, starts, goals):
    starts = sorted(set(starts) & passable_cells)
    goals = set(goals) & passable_cells
    if not starts or not goals:
        return None

    queue = deque(starts)
    parents = {cell: None for cell in starts}
    found = None

    while queue:
        current = queue.popleft()
        if current in goals:
            found = current
            break
        i, j = current
        for neighbor in ((i + 1, j), (i, j + 1), (i - 1, j), (i, j - 1)):
            if neighbor not in passable_cells or neighbor in parents:
                continue
            parents[neighbor] = current
            queue.append(neighbor)

    if found is None:
        return None

    path = []
    cursor = found
    while cursor is not None:
        path.append(cursor)
        cursor = parents[cursor]
    path.reverse()
    return path


def shortest_path_to_network(passable_cells, starts, network_cells):
    return shortest_path_between_cell_sets(passable_cells, starts, network_cells)


def shortest_paths_from_network(passable_cells, network_cells):
    starts = sorted(set(network_cells) & passable_cells)
    if not starts:
        return {}

    queue = deque(starts)
    parents = {cell: None for cell in starts}

    while queue:
        current = queue.popleft()
        i, j = current
        for neighbor in ((i + 1, j), (i, j + 1), (i - 1, j), (i, j - 1)):
            if neighbor not in passable_cells or neighbor in parents:
                continue
            parents[neighbor] = current
            queue.append(neighbor)

    return parents


def path_from_network_parents(parents, goal):
    if goal not in parents:
        return None

    path = []
    cursor = goal
    while cursor is not None:
        path.append(cursor)
        cursor = parents[cursor]
    path.reverse()
    return path


def room_continuous_frontage_options(room, passable_cells, excluded_cells=None, min_length=2):
    excluded = set(excluded_cells or set())
    options = []
    for side in classroom_frontage_options(room, passable_cells):
        cells = sorted(side["cells"] - excluded)
        if len(cells) < min_length:
            continue

        if side["side"] in ("top", "bottom"):
            groups = itertools.groupby(cells, key=lambda cell: cell[1])
            for _, row_cells in groups:
                run = []
                previous = None
                for cell in sorted(row_cells):
                    if previous is None or cell[0] == previous[0] + 1:
                        run.append(cell)
                    else:
                        if len(run) >= min_length:
                            options.append({**side, "cells": set(run), "length": len(run)})
                        run = [cell]
                    previous = cell
                if len(run) >= min_length:
                    options.append({**side, "cells": set(run), "length": len(run)})
        elif side["side"] in ("left", "right"):
            groups = itertools.groupby(cells, key=lambda cell: cell[0])
            for _, column_cells in groups:
                run = []
                previous = None
                for cell in sorted(column_cells, key=lambda cell: cell[1]):
                    if previous is None or cell[1] == previous[1] + 1:
                        run.append(cell)
                    else:
                        if len(run) >= min_length:
                            options.append({**side, "cells": set(run), "length": len(run)})
                        run = [cell]
                    previous = cell
                if len(run) >= min_length:
                    options.append({**side, "cells": set(run), "length": len(run)})
        else:
            for component in connected_components(cells):
                if len(component) >= min_length:
                    options.append({**side, "cells": component, "length": len(component)})

    return options


def longest_continuous_contact(room, walkway_cells):
    cells = {tuple(cell) for cell in room.get("cells", [])}
    if not cells:
        return 0

    x_values = [i for i, _ in cells]
    y_values = [j for _, j in cells]
    x_min, x_max = min(x_values), max(x_values)
    y_min, y_max = min(y_values), max(y_values)
    sides = [
        [(i, y_min - 1) for i in range(x_min, x_max + 1)],
        [(i, y_max + 1) for i in range(x_min, x_max + 1)],
        [(x_min - 1, j) for j in range(y_min, y_max + 1)],
        [(x_max + 1, j) for j in range(y_min, y_max + 1)],
    ]

    best = 0
    for side_cells in sides:
        run = 0
        for cell in side_cells:
            if cell in walkway_cells:
                run += 1
                best = max(best, run)
            else:
                run = 0
    return best


def compact_frontage_cells(cells, side, min_length=2):
    ordered = sorted(cells, key=lambda cell: (cell[0], cell[1]))
    if side in ("left", "right"):
        ordered = sorted(cells, key=lambda cell: (cell[1], cell[0]))
    return set(ordered[:min_length])


def build_shortest_walkway_tree(passable_cells, terminals):
    terminal_sets = []
    for terminal in terminals:
        cells = set(terminal["cells"]) & passable_cells
        if not cells:
            return [], set(), []
        terminal_sets.append(cells)

    if not terminal_sets:
        return [], set(), []

    network_cells = set(terminal_sets[0])
    connected_indexes = {0}
    pending_indexes = set(range(1, len(terminal_sets)))
    paths = []
    failed = []

    while pending_indexes:
        parents = shortest_paths_from_network(passable_cells, network_cells)
        best = None
        for index in pending_indexes:
            reachable_cells = [cell for cell in terminal_sets[index] if cell in parents]
            if not reachable_cells:
                continue
            goal = min(
                reachable_cells,
                key=lambda cell: (
                    len(path_from_network_parents(parents, cell) or []),
                    cell[0],
                    cell[1],
                ),
            )
            path = path_from_network_parents(parents, goal)
            if path is None:
                continue
            candidate = {
                "index": index,
                "path": path,
                "length": len(path) - 1,
            }
            if best is None or (candidate["length"], index) < (best["length"], best["index"]):
                best = candidate

        if best is None:
            failed.extend(sorted(pending_indexes))
            break

        pending_indexes.remove(best["index"])
        connected_indexes.add(best["index"])
        network_cells.update(best["path"])
        network_cells.update(terminal_sets[best["index"]])
        paths.append(
            {
                "from_index": None,
                "to_index": best["index"],
                "path": best["path"],
                "length": best["length"],
            }
        )

    return paths, network_cells, failed


def has_adjacent_cell(cells, target_cells):
    targets = set(target_cells)
    for i, j in cells:
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if neighbor in targets:
                return True
    return False


def collect_activity_units(activity_floor, activity_cells):
    units = []
    for index, unit in enumerate((activity_floor or {}).get("units") or [], 1):
        cells = {tuple(cell) for cell in unit.get("cells", [])}
        if not cells:
            continue
        units.append(
            {
                "id": unit.get("id") or index,
                "cells": cells,
                "size": len(cells),
                "source_room_id": unit.get("source_room_id"),
            }
        )

    if units:
        return units

    remaining = set(activity_cells)
    fallback_units = []
    unit_id = 1
    for width, height in ((3, 2), (2, 3), (2, 2)):
        changed = True
        while changed:
            changed = False
            for i, j in sorted(remaining):
                cells = {(x, y) for x in range(i, i + width) for y in range(j, j + height)}
                if cells.issubset(remaining):
                    fallback_units.append({"id": unit_id, "cells": cells, "size": len(cells), "source_room_id": None})
                    unit_id += 1
                    remaining.difference_update(cells)
                    changed = True
                    break

    for cell in sorted(remaining):
        fallback_units.append({"id": unit_id, "cells": {cell}, "size": 1, "source_room_id": None})
        unit_id += 1

    return fallback_units


def activity_connection_passable_cells(walkway_passable_cells, activity_cells, unit_cells):
    return (set(walkway_passable_cells) - set(activity_cells)) | set(unit_cells)


def prune_low_degree_walkway_cells(network_cells, protected_cells):
    pruned = set(network_cells)
    protected = set(protected_cells)
    changed = True
    while changed:
        changed = False
        removable = []
        for cell in pruned - protected:
            i, j = cell
            degree = sum(
                1
                for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))
                if neighbor in pruned
            )
            if degree < 2:
                removable.append(cell)
        if removable:
            pruned.difference_update(removable)
            changed = True
    return pruned


def component_has_cycle(component):
    if len(component) < 4:
        return False
    edge_count = 0
    for i, j in component:
        edge_count += sum(1 for neighbor in ((i + 1, j), (i, j + 1)) if neighbor in component)
    return edge_count >= len(component)


def build_shortest_terminal_loop(passable_cells, terminals):
    terminal_count = len(terminals)
    if terminal_count < 2:
        return [], set()

    terminal_cells = []
    for terminal in terminals:
        cells = sorted(set(terminal["cells"]) & passable_cells)
        if not cells:
            return [], set()
        terminal_cells.append(set(cells))

    protected_terminal_cells = set().union(*terminal_cells)

    if terminal_count == 2:
        first_path = shortest_path_between_cell_sets(passable_cells, terminal_cells[0], terminal_cells[1])
        if first_path is None:
            return [], set()
        first_internal = set(first_path[1:-1])
        second_passable = passable_cells - first_internal
        second_passable.update(protected_terminal_cells)
        second_path = shortest_path_between_cell_sets(second_passable, terminal_cells[0], terminal_cells[1])
        if second_path is None:
            return [], set()
        paths = [
            {"from_index": 0, "to_index": 1, "path": first_path, "length": len(first_path) - 1},
            {"from_index": 1, "to_index": 0, "path": list(reversed(second_path)), "length": len(second_path) - 1},
        ]
        cells = set(first_path) | set(second_path) | protected_terminal_cells
        if not any(component_has_cycle(component) for component in connected_components(cells)):
            return [], set()
        return paths, cells

    pair_paths = {}
    for index_a in range(terminal_count):
        for index_b in range(index_a + 1, terminal_count):
            path = shortest_path_between_cell_sets(passable_cells, terminal_cells[index_a], terminal_cells[index_b])
            if path is None:
                continue
            pair_paths[(index_a, index_b)] = path

    anchors = [min(cells) for cells in terminal_cells]
    if terminal_count <= 9:
        candidate_orders = ((0,) + order_tail for order_tail in itertools.permutations(range(1, terminal_count)))
    else:
        center_x = sum(i for i, _ in anchors) / terminal_count
        center_y = sum(j for _, j in anchors) / terminal_count
        candidate_orders = [
            tuple(
                sorted(
                    range(terminal_count),
                    key=lambda index: math.atan2(anchors[index][1] - center_y, anchors[index][0] - center_x),
                )
            )
        ]

    def pair_path(index_a, index_b):
        if index_a < index_b:
            return pair_paths.get((index_a, index_b))
        path = pair_paths.get((index_b, index_a))
        return list(reversed(path)) if path else None

    best_paths = None
    best_length = None
    for order in candidate_orders:
        paths = []
        total_length = 0
        valid = True
        for edge_index in range(terminal_count):
            index_a = order[edge_index]
            index_b = order[(edge_index + 1) % terminal_count]
            path = pair_path(index_a, index_b)
            if path is None:
                valid = False
                break
            paths.append({"from_index": index_a, "to_index": index_b, "path": path, "length": len(path) - 1})
            total_length += len(path) - 1
        if not valid:
            continue
        cells = set(protected_terminal_cells)
        for path in paths:
            cells.update(path["path"])
        if not any(component_has_cycle(component) for component in connected_components(cells)):
            continue
        if best_length is None or total_length < best_length:
            best_length = total_length
            best_paths = paths

    if not best_paths:
        return [], set()

    cells = set(protected_terminal_cells)
    for path in best_paths:
        cells.update(path["path"])
    return best_paths, cells


def stair_unit_cells_from_result(stairs_result, origin):
    unit = stairs_result.get("stair_unit") or {}
    width = int(unit.get("width") or STAIR_WIDTH)
    height = int(unit.get("height") or STAIR_HEIGHT)
    return make_rectangle_cells(tuple(origin), width, height)


def build_floor_walkway(site, stairs_result, classroom_floor, activity_floor):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    floor_index = classroom_floor["floor_index"]
    rooms = classroom_floor.get("classrooms") or classroom_floor.get("rooms") or []
    room_cells = cells_from_items(rooms)
    activity_cells = {tuple(cell) for cell in activity_floor.get("cells", [])} if activity_floor else set()

    stair_origins = stairs_result.get("all_stairs") or []
    stair_cells = set()
    stair_units = []
    for origin in stair_origins:
        unit_cells = stair_unit_cells_from_result(stairs_result, origin)
        stair_cells.update(unit_cells)
        stair_units.append(unit_cells)
    if not stair_units:
        stair_cells = {tuple(cell) for cell in stairs_result.get("all_stair_cells", [])}
        stair_units = connected_components(stair_cells)

    passable_cells = valid_cell_set - room_cells - stair_cells
    terminals = []

    for index, room in enumerate(rooms):
        room_cell_set = {tuple(cell) for cell in room.get("cells", [])}
        terminal_cells = adjacent_passable_cells(room_cell_set, passable_cells)
        if terminal_cells:
            terminals.append({"type": "classroom", "id": index + 1, "cells": terminal_cells})

    for index, component in enumerate(connected_components(activity_cells & passable_cells)):
        terminals.append({"type": "activity", "id": index + 1, "cells": component})

    for index, unit_cells in enumerate(stair_units):
        terminal_cells = adjacent_passable_cells(unit_cells, passable_cells)
        if terminal_cells:
            terminals.append({"type": "stair", "id": index + 1, "cells": terminal_cells})

    if len(terminals) <= 1:
        return {
            "floor_index": floor_index,
            "label": f"{floor_index + 1}F 走道",
            "generated": False,
            "cells": [],
            "network_cells": [],
            "activity_connector_cells": [],
            "paths": [],
            "count": 0,
            "terminal_count": len(terminals),
            "error": "可连接目标不足。",
        }

    edges = []
    for index_a in range(len(terminals)):
        for index_b in range(index_a + 1, len(terminals)):
            path = shortest_path_between_cell_sets(passable_cells, terminals[index_a]["cells"], terminals[index_b]["cells"])
            if path is None:
                continue
            edges.append(
                {
                    "from_index": index_a,
                    "to_index": index_b,
                    "path": path,
                    "length": len(path) - 1,
                }
            )

    edges.sort(key=lambda item: (item["length"], item["from_index"], item["to_index"]))
    parents = list(range(len(terminals)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(index_a, index_b):
        root_a = find(index_a)
        root_b = find(index_b)
        if root_a == root_b:
            return False
        parents[root_b] = root_a
        return True

    selected_paths = []
    network_cells = set()
    for edge in edges:
        if not union(edge["from_index"], edge["to_index"]):
            continue
        selected_paths.append(edge)
        network_cells.update(edge["path"])
        if len(selected_paths) == len(terminals) - 1:
            break

    generated = len(selected_paths) == len(terminals) - 1
    walkway_cells = network_cells - activity_cells
    activity_connector_cells = network_cells & activity_cells

    return {
        "floor_index": floor_index,
        "label": f"{floor_index + 1}F 走道",
        "generated": generated,
        "cells": [[i, j] for i, j in sorted(walkway_cells)],
        "network_cells": [[i, j] for i, j in sorted(network_cells)],
        "activity_connector_cells": [[i, j] for i, j in sorted(activity_connector_cells)],
        "paths": [
            {
                "from": terminals[edge["from_index"]]["type"],
                "to": terminals[edge["to_index"]]["type"],
                "cells": [[i, j] for i, j in edge["path"]],
                "length": edge["length"],
            }
            for edge in selected_paths
        ],
        "count": len(walkway_cells),
        "network_count": len(network_cells),
        "terminal_count": len(terminals),
        "error": None if generated else "部分目标无法通过可通行网格连接。",
    }


def build_floor_walkway_loop(site, stairs_result, classroom_floor, activity_floor):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    floor_index = classroom_floor["floor_index"]
    rooms = classroom_floor.get("classrooms") or classroom_floor.get("rooms") or []
    room_cells = cells_from_items(rooms)
    activity_cells = {tuple(cell) for cell in activity_floor.get("cells", [])} if activity_floor else set()

    stair_origins = stairs_result.get("all_stairs") or []
    stair_cells = set()
    stair_units = []
    for origin in stair_origins:
        unit_cells = stair_unit_cells_from_result(stairs_result, origin)
        stair_cells.update(unit_cells)
        stair_units.append(unit_cells)
    if not stair_units:
        stair_cells = {tuple(cell) for cell in stairs_result.get("all_stair_cells", [])}
        stair_units = connected_components(stair_cells)

    passable_cells = valid_cell_set - room_cells
    walkway_passable_cells = passable_cells | stair_cells | activity_cells
    terminals = []
    stair_terminal_count = 0

    for index, unit_cells in enumerate(stair_units):
        terminal_cells = unit_cells & walkway_passable_cells
        if terminal_cells:
            terminals.append({"type": "stair", "id": index + 1, "cells": terminal_cells})
            stair_terminal_count += 1

    contact_min = 2
    classroom_contacts = []
    for index, room in enumerate(rooms):
        frontage_options = room_continuous_frontage_options(
            room,
            walkway_passable_cells,
            excluded_cells=stair_cells,
            min_length=contact_min,
        )
        if frontage_options:
            def frontage_distance(option):
                if not stair_cells:
                    return 0
                return min(
                    abs(i - si) + abs(j - sj)
                    for i, j in option["cells"]
                    for si, sj in stair_cells
                )

            frontage = min(
                frontage_options,
                key=lambda item: (
                    frontage_distance(item),
                    -item["length"],
                    min(cell[0] for cell in item["cells"]),
                    min(cell[1] for cell in item["cells"]),
                    item["side"],
                ),
            )
            terminals.append(
                {
                    "type": "classroom",
                    "id": index + 1,
                    "cells": compact_frontage_cells(frontage["cells"], frontage["side"], contact_min),
                    "frontage_side": frontage["side"],
                    "required": contact_min,
                }
            )
            classroom_contacts.append(
                {
                    "id": index + 1,
                    "contacts": 0,
                    "continuous_contacts": 0,
                    "required": contact_min,
                    "satisfied": False,
                    "connectable": True,
                    "frontage_side": frontage["side"],
                }
            )
        else:
            classroom_contacts.append(
                {
                    "id": index + 1,
                    "contacts": 0,
                    "continuous_contacts": 0,
                    "required": contact_min,
                    "satisfied": False,
                    "connectable": False,
                    "frontage_side": None,
                }
            )

    if stair_terminal_count < 1:
        return {
            "floor_index": floor_index,
            "label": f"{floor_index + 1}F walkway",
            "generated": False,
            "cells": [],
            "network_cells": [],
            "activity_connector_cells": [],
            "paths": [],
            "count": 0,
            "network_count": 0,
            "terminal_count": len(terminals),
            "core_terminal_count": stair_terminal_count,
            "ring": False,
            "classroom_contact_min": contact_min,
            "classroom_contacts": classroom_contacts,
            "error": "No stair targets available for walkway generation.",
        }

    selected_paths, network_cells, failed_indexes = build_shortest_walkway_tree(walkway_passable_cells, terminals)
    if failed_indexes:
        failed_targets = [
            {"type": terminals[index]["type"], "id": terminals[index]["id"]}
            for index in failed_indexes
        ]
    else:
        failed_targets = []

    if not network_cells:
        return {
            "floor_index": floor_index,
            "label": f"{floor_index + 1}F walkway",
            "generated": False,
            "cells": [],
            "network_cells": [],
            "activity_connector_cells": [],
            "paths": [],
            "count": 0,
            "network_count": 0,
            "terminal_count": len(terminals),
            "core_terminal_count": stair_terminal_count,
            "ring": False,
            "classroom_contact_min": contact_min,
            "classroom_contacts": [],
            "failed_targets": failed_targets,
            "error": "Walkway could not connect the required targets.",
        }

    for index, room in enumerate(rooms):
        current_room_cells = {tuple(cell) for cell in room.get("cells", [])}
        contacts = count_corridor_contacts(current_room_cells, network_cells - stair_cells)
        continuous_contacts = longest_continuous_contact(room, network_cells - stair_cells)
        classroom_contacts[index]["contacts"] = contacts
        classroom_contacts[index]["continuous_contacts"] = continuous_contacts
        classroom_contacts[index]["satisfied"] = continuous_contacts >= contact_min
        classroom_contacts[index]["connectable"] = (
            classroom_contacts[index]["connectable"]
            and not any(target["type"] == "classroom" and target["id"] == index + 1 for target in failed_targets)
        )

    activity_paths = []
    activity_connections = []
    activity_units = collect_activity_units(activity_floor, activity_cells & walkway_passable_cells)
    for unit in activity_units:
        unit_cells = unit["cells"] & walkway_passable_cells
        walkway_cells_for_adjacency = network_cells - activity_cells - stair_cells
        target_cells = stair_cells | walkway_cells_for_adjacency
        already_connected = has_adjacent_cell(unit_cells, target_cells)
        connected = already_connected

        if not already_connected:
            path_targets = (stair_cells | walkway_cells_for_adjacency) & walkway_passable_cells
            path_passable_cells = activity_connection_passable_cells(walkway_passable_cells, activity_cells, unit_cells)
            path = shortest_path_between_cell_sets(path_passable_cells, unit_cells, path_targets)
            if path is not None:
                network_cells.update(path)
                connected = True
                activity_paths.append(
                    {
                        "from_type": "activity",
                        "from_id": unit["id"],
                        "to_type": "nearest_stair_or_walkway",
                        "path": path,
                        "length": len(path) - 1,
                    }
                )

        activity_connections.append(
            {
                "id": unit["id"],
                "size": len(unit_cells),
                "source_room_id": unit.get("source_room_id"),
                "already_connected": already_connected,
                "connected": connected,
            }
        )

    walkway_cells = network_cells - activity_cells - stair_cells
    activity_connector_cells = network_cells & activity_cells
    generated = (
        not failed_indexes
        and all(item["satisfied"] for item in classroom_contacts)
        and all(item["connected"] for item in activity_connections)
    )

    return {
        "floor_index": floor_index,
        "label": f"{floor_index + 1}F walkway",
        "generated": generated,
        "cells": [[i, j] for i, j in sorted(walkway_cells)],
        "network_cells": [[i, j] for i, j in sorted(network_cells)],
        "activity_connector_cells": [[i, j] for i, j in sorted(activity_connector_cells)],
        "paths": [
            {
                "from": edge.get("from_type") or "walkway",
                "from_id": edge.get("from_id"),
                "to": edge["to_type"] if "to_type" in edge else terminals[edge["to_index"]]["type"],
                "to_id": edge.get("to_id") if "to_type" in edge else terminals[edge["to_index"]]["id"],
                "cells": [[i, j] for i, j in edge["path"]],
                "length": edge["length"],
            }
            for edge in selected_paths + activity_paths
        ],
        "count": len(walkway_cells),
        "network_count": len(network_cells),
        "terminal_count": len(terminals),
        "core_terminal_count": stair_terminal_count,
        "ring": False,
        "ring_path_count": 0,
        "service_path_count": len(selected_paths) + len(activity_paths),
        "activity_service_path_count": len(activity_paths),
        "classroom_service_path_count": sum(1 for edge in selected_paths if terminals[edge["to_index"]]["type"] == "classroom"),
        "connected_service_count": len(terminals) - len(failed_indexes),
        "classroom_contact_min": contact_min,
        "classroom_contacts": classroom_contacts,
        "activity_connections": activity_connections,
        "failed_targets": failed_targets,
        "error": None if generated else "Walkway could not connect every stair, classroom frontage, and isolated activity space.",
    }


def generate_walkways(site, stairs_result, classroom_result, activity_result):
    classroom_floors = {floor.get("floor_index"): floor for floor in classroom_result.get("floors", [])}
    activity_floors = {floor.get("floor_index"): floor for floor in activity_result.get("floors", [])}
    floors = []
    for floor_index in (1, 2, 3):
        classroom_floor = classroom_floors.get(floor_index)
        if not classroom_floor:
            floors.append(
                {
                    "floor_index": floor_index,
                    "label": f"{floor_index + 1}F 走道",
                    "generated": False,
                    "cells": [],
                    "network_cells": [],
                    "activity_connector_cells": [],
                    "paths": [],
                    "count": 0,
                    "terminal_count": 0,
                    "error": "缺少本层教室结果。",
                }
            )
            continue
        activity_floor = activity_floors.get(floor_index) if floor_index >= 2 else None
        floors.append(build_floor_walkway_loop(site, stairs_result, classroom_floor, activity_floor))

    return {
        "mode": "upper_floor_shortest_walkway_generator",
        "floors": floors,
        "count": sum(floor["count"] for floor in floors),
        "network_count": sum(floor.get("network_count", 0) for floor in floors),
        "debug": {
            "rules": {
                "floors": [1, 2, 3],
                "blocks_classrooms": True,
                "blocks_stairs": True,
                "stair_cells_are_passable_connectors": True,
                "activity_cells_are_passable_connectors": True,
                "second_floor_ignores_activity_spaces": True,
                "classrooms_require_two_continuous_walkway_contacts": True,
                "uses_shortest_tree_over_stairs_and_classroom_frontages": True,
                "activity_spaces_are_checked_by_generated_units": True,
                "isolated_activity_spaces_connect_to_nearest_stair_or_walkway": True,
            }
        },
    }

def read_stdin_json():
    raw = sys.stdin.read().strip()
    if not raw:
        raise ValueError("未收到请求数据。")
    return json.loads(raw)


def main():
    if len(sys.argv) < 2:
        raise ValueError("缺少动作参数。")

    action = sys.argv[1]

    if action == "parse_site":
        if len(sys.argv) < 4:
            raise ValueError("parse_site 需要 dxf_path 和 cell_size。")
        dxf_path = sys.argv[2]
        cell_size = float(sys.argv[3])
        edge_weights = json.loads(sys.argv[4]) if len(sys.argv) >= 5 else DEFAULT_EDGE_WEIGHTS
        result = parse_site(dxf_path, cell_size, edge_weights)
    elif action == "enumerate_playgrounds":
        payload = read_stdin_json()
        result = enumerate_playground_positions(payload["site"], payload["playground"])
    elif action == "solve_stairs":
        payload = read_stdin_json()
        result = solve_stairs(
            payload["site"],
            payload["selected_playground"],
            payload["stairs"],
            payload.get("ground_floor_result"),
        )
    elif action == "generate_classrooms":
        payload = read_stdin_json()
        result = generate_classrooms(
            payload["site"],
            payload["stairs_result"],
            payload.get("floor_generation"),
        )
    elif action == "generate_ground_floor":
        payload = read_stdin_json()
        result = generate_ground_floor(
            payload["site"],
            payload.get("selected_playground"),
            payload.get("stairs_result"),
            payload.get("ground_floor"),
        )
    elif action == "generate_walkways":
        payload = read_stdin_json()
        result = generate_walkways(
            payload["site"],
            payload["stairs_result"],
            payload["classroom_result"],
            payload["activity_result"],
        )
    else:
        raise ValueError(f"未知动作: {action}")

    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
