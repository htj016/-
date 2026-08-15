import json
import heapq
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
    {"key": "canteen", "name": "CAF", "width": 15, "height": 8},
    {"key": "auditorium", "name": "AUD", "width": 10, "height": 7},
    {"key": "library", "name": "LIB", "width": 15, "height": 8},
    {"key": "laboratory", "name": "LAB", "width": 21, "height": 2},
    {"key": "clinic", "name": "MED", "width": 3, "height": 2},
    {"key": "art_room", "name": "ART", "width": 3, "height": 2},
    {"key": "health_room", "name": "HLT", "width": 4, "height": 2},
    {"key": "computer_room", "name": "CPU", "width": 3, "height": 2},
]
DEFAULT_CLASSROOM_PARAMS = {
    "floor_count": 4,
    "count_per_floor": 6,
    "iterations": 2,
    "room_size": 2,
    "room_width": 2,
    "room_height": 2,
    "room_width_b": 3,
    "room_height_b": 2,
    "corridor_contact_min": 1,
    "neighbor_radius": 2,
    "single_loaded_corridor": False,
    "cross_floor_single_loaded_corridor": False,
    "start_floor": 1,
    "reserved": {},
}

CORRIDOR_NEIGHBOR_EDGE_LIMIT = 8
CORRIDOR_ALL_PAIR_LIMIT = 36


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
        raise ValueError("参数或输入数据无效。")

    return lines


def build_ordered_boundary(lines):
    merged = unary_union([LineString([p1, p2]) for p1, p2 in lines])
    polygons = list(polygonize(merged))

    if not polygons:
        raise ValueError("参数或输入数据无效。")

    polygon = max(polygons, key=lambda item: item.area)
    if not polygon.is_valid or polygon.area <= 0:
        raise ValueError("参数或输入数据无效。")

    boundary = [round_pt(point) for point in polygon.exterior.coords[:-1]]
    if len(boundary) < 3:
        raise ValueError("参数或输入数据无效。")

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
        raise ValueError("参数或输入数据无效。")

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


def distance_to_cells(cell, source_cells):
    if not source_cells:
        return 0
    i, j = cell
    return min(max(abs(i - si), abs(j - sj)) for si, sj in source_cells)


def get_playground_edge_cells(selected_playground):
    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])
    i0, j0 = origin
    return {
        "top": {(i, j0 + height - 1) for i in range(i0, i0 + width)},
        "right": {(i0 + width - 1, j) for j in range(j0, j0 + height)},
        "bottom": {(i, j0) for i in range(i0, i0 + width)},
        "left": {(i0, j) for j in range(j0, j0 + height)},
    }


def apply_playground_noise_to_site(site, selected_playground=None, playground_edge_weights=None):
    if not selected_playground or not playground_edge_weights:
        return site

    weights = normalize_edge_weights(playground_edge_weights)
    edge_cells = get_playground_edge_cells(selected_playground)
    source_weights = site.get("cell_weights", {})
    source_items = source_weights.get("cells", [])
    if not source_items:
        return site

    next_items = []
    next_lookup = {}
    min_total = None
    max_total = None

    for item in source_items:
        cell = tuple(item["cell"])
        playground_distances = {
            key: distance_to_cells(cell, cells)
            for key, cells in edge_cells.items()
        }
        playground_contributions = {
            key: calculate_edge_contribution(weights[key], playground_distances[key])
            for key in weights
        }
        total = float(item.get("weight", 0)) + sum(playground_contributions.values())
        next_item = {
            **item,
            "weight": total,
            "road_weight": item.get("weight", 0),
            "playground_distances": playground_distances,
            "playground_contributions": playground_contributions,
        }
        next_items.append(next_item)
        next_lookup[f"{cell[0]},{cell[1]}"] = total
        min_total = total if min_total is None else min(min_total, total)
        max_total = total if max_total is None else max(max_total, total)

    return {
        **site,
        "cell_weights": {
            **source_weights,
            "cells": next_items,
            "lookup": next_lookup,
            "min": min_total if min_total is not None else 0,
            "max": max_total if max_total is not None else 0,
            "playground_edge_weights": weights,
            "has_playground_noise": True,
        },
    }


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
        raise ValueError("参数或输入数据无效。")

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

    results.sort(key=lambda item: (item["origin"][0], item["origin"][1], item["w"], item["h"]))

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


def cell_distance(c1, c2):
    i1, j1 = c1
    i2, j2 = c2
    return abs(i1 - i2) + abs(j1 - j2)


def is_valid_min_distance(new_cell, selected, min_dist):
    for cell in selected:
        if cell_distance(new_cell, cell) < min_dist:
            return False
    return True


def has_close_neighbor(cell, others, max_dist):
    for other in others:
        if cell != other and cell_distance(cell, other) <= max_dist:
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
    return min(cell_distance(cell, other) for other in others)


def close_neighbor_count(cell, others, max_dist):
    return sum(1 for other in others if cell != other and cell_distance(cell, other) <= max_dist)


def enumerate_stair_candidates(remaining_valid_cells, fixed_stairs, min_dist, min_edge_buffer, step):
    fixed_stair_set = set(fixed_stairs)
    enumerated = sorted(
        [
            cell
            for cell in remaining_valid_cells
            if cell not in fixed_stair_set
            if cell[0] % step == 0
            and cell[1] % step == 0
            and is_far_enough_from_irregular_boundary(cell, remaining_valid_cells, min_edge_buffer)
        ]
    )
    candidates = sorted(
        [
            cell
            for cell in enumerated
            if is_valid_min_distance(cell, fixed_stairs, min_dist)
        ]
    )
    return enumerated, candidates


def select_stairs_by_spacing_enumeration(candidate_cells, fixed_stairs, min_dist, max_neighbor_dist):
    selected = []
    rejected_count = 0

    for cell in candidate_cells:
        if is_valid_min_distance(cell, fixed_stairs + selected, min_dist):
            selected.append(cell)
        else:
            rejected_count += 1

    return selected, {
        "attempt_count": len(candidate_cells),
        "mode": "min_distance_enumeration",
        "selected_count": len(selected),
        "rejected_count": rejected_count,
        "isolated_removed_count": 0,
        "min_dist_cells": min_dist,
        "max_neighbor_dist": max_neighbor_dist,
        "all_have_close_neighbor": True,
        "grid_distance_type": "manhattan",
    }


def select_stairs_by_random_spacing_enumeration(
    candidate_cells,
    fixed_stairs,
    min_dist,
    max_neighbor_dist,
    rng=None,
    attempt_index=0,
):
    """闅忔満鎵撲贡鍊欓€夌偣鍚庯紝鎸夋渶灏忚窛绂荤害鏉熻椽蹇冮€夋ゼ姊棿銆?
    娉ㄦ剰锛氳繖閲屼笉鍋氣€滃噺灏?閲嶉噰鏍封€濓紝鍙礋璐ｇ敓鎴愪竴涓弧瓒宠窛绂荤害鏉熺殑闅忔満鏂规銆?    """
    rng = rng or random
    shuffled_candidates = list(candidate_cells)
    rng.shuffle(shuffled_candidates)

    selected = []
    rejected_count = 0

    for cell in shuffled_candidates:
        if is_valid_min_distance(cell, fixed_stairs + selected, min_dist):
            selected.append(cell)
        else:
            rejected_count += 1

    return selected, {
        "attempt_count": len(shuffled_candidates),
        "attempt_index": attempt_index,
        "mode": "random_min_distance_enumeration",
        "selected_count": len(selected),
        "rejected_count": rejected_count,
        "isolated_removed_count": 0,
        "min_dist_cells": min_dist,
        "max_neighbor_dist": max_neighbor_dist,
        "all_have_close_neighbor": all_have_close_neighbor(fixed_stairs + selected, max_neighbor_dist),
        "grid_distance_type": "manhattan",
    }


def validate_stair_distance_constraints(stair_cells, min_dist):
    normalized = [tuple(cell) for cell in stair_cells]
    violations = []
    for index_a in range(len(normalized)):
        for index_b in range(index_a + 1, len(normalized)):
            distance = cell_distance(normalized[index_a], normalized[index_b])
            if distance < min_dist:
                violations.append(
                    {
                        "a": [normalized[index_a][0], normalized[index_a][1]],
                        "b": [normalized[index_b][0], normalized[index_b][1]],
                        "distance": distance,
                        "min_dist": min_dist,
                    }
                )
    return {
        "valid": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations[:20],
    }


def corridor_walkable_neighbors(cell, walkable_cells):
    i, j = cell
    for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
        if neighbor in walkable_cells:
            yield neighbor


def corridor_distances_between_stairs(stair_cells, corridor_result, max_search_dist=None):
    """计算楼梯间沿走廊网络的最短步数距离。

    walkable = 走廊格子 + 楼梯格子；距离按四邻接网格步数计算。
    返回每个楼梯到其他楼梯的最短走廊路径距离。
    """
    stairs = [tuple(cell) for cell in stair_cells]
    walkable_cells = build_corridor_walkable_set(stairs, corridor_result)
    distance_lookup = {}

    for source in stairs:
        if source not in walkable_cells:
            distance_lookup[source] = {}
            continue

        distances = {source: 0}
        queue = deque([source])
        while queue:
            current = queue.popleft()
            current_distance = distances[current]
            if max_search_dist is not None and current_distance >= max_search_dist:
                continue
            for neighbor in corridor_walkable_neighbors(current, walkable_cells):
                if neighbor in distances:
                    continue
                distances[neighbor] = current_distance + 1
                queue.append(neighbor)

        distance_lookup[source] = {target: distances[target] for target in stairs if target in distances and target != source}

    return distance_lookup


def validate_stair_corridor_distance_constraints(stair_cells, corridor_result, min_dist, max_neighbor_dist):
    """硬校验：楼梯间距必须按走廊路径距离满足最小/最大约束。

    1. 任意两处楼梯沿走廊最短距离不能小于 min_dist。
    2. 根据楼梯与走廊格子的邻接关系决定需要几个合格邻近楼梯：
       - 若楼梯四周只和 1 个走廊格子邻接，视为走廊端部楼梯，至少需要 1 个
         其他楼梯在 [min_dist, max_neighbor_dist] 内；
       - 若楼梯四周和多于 1 个走廊格子邻接，视为中间/交汇楼梯，至少需要 2 个
         其他楼梯在 [min_dist, max_neighbor_dist] 内。

    walkable = 走廊格子 + 楼梯格子；距离按四邻接网格步数计算。
    """
    stairs = [tuple(cell) for cell in stair_cells]
    corridor_cells = {tuple(cell) for cell in corridor_result.get("cells", [])}
    pair_violations = []
    neighbor_requirement_violations = []
    pair_distances = []
    stair_neighbor_requirements = []

    def adjacent_corridor_count(cell):
        i, j = cell
        return sum(
            1
            for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))
            if neighbor in corridor_cells
        )

    if len(stairs) <= 1:
        return {
            "valid": True,
            "distance_type": "corridor_path_distance",
            "min_dist": min_dist,
            "max_neighbor_dist": max_neighbor_dist,
            "pair_violation_count": 0,
            "isolated_violation_count": 0,
            "neighbor_requirement_violation_count": 0,
            "pair_violations": [],
            "isolated_violations": [],
            "neighbor_requirement_violations": [],
            "pair_distances": [],
            "stair_neighbor_requirements": [],
        }

    distance_lookup = corridor_distances_between_stairs(stairs, corridor_result)

    for index_a in range(len(stairs)):
        source = stairs[index_a]
        reachable_distances = []

        for index_b in range(index_a + 1, len(stairs)):
            target = stairs[index_b]
            distance = distance_lookup.get(source, {}).get(target)
            if distance is None:
                pair_violations.append({
                    "a": [source[0], source[1]],
                    "b": [target[0], target[1]],
                    "reason": "unreachable_by_corridor",
                })
                continue

            pair_distances.append({
                "a": [source[0], source[1]],
                "b": [target[0], target[1]],
                "distance": distance,
            })
            reachable_distances.append(distance)

            if distance < min_dist:
                pair_violations.append({
                    "a": [source[0], source[1]],
                    "b": [target[0], target[1]],
                    "distance": distance,
                    "min_dist": min_dist,
                    "reason": "below_min_corridor_distance",
                })

        # 补齐 index_a 之前的距离，用于判断该楼梯有几个合格近邻。
        for index_b in range(0, index_a):
            target = stairs[index_b]
            distance = distance_lookup.get(source, {}).get(target)
            if distance is not None:
                reachable_distances.append(distance)

        qualified_neighbor_distances = [
            distance
            for distance in reachable_distances
            if distance >= min_dist and distance <= max_neighbor_dist
        ]
        corridor_adjacent_count = adjacent_corridor_count(source)
        required_neighbor_count = 1 if corridor_adjacent_count <= 1 else 2
        nearest = min(reachable_distances) if reachable_distances else None

        stair_neighbor_requirements.append({
            "cell": [source[0], source[1]],
            "adjacent_corridor_count": corridor_adjacent_count,
            "required_neighbor_count": required_neighbor_count,
            "qualified_neighbor_count": len(qualified_neighbor_distances),
            "qualified_neighbor_distances": sorted(qualified_neighbor_distances)[:10],
            "nearest_corridor_distance": nearest,
        })

        if len(qualified_neighbor_distances) < required_neighbor_count:
            reason = (
                "end_stair_requires_one_neighbor_within_corridor_distance_range"
                if required_neighbor_count == 1
                else "non_end_stair_requires_two_neighbors_within_corridor_distance_range"
            )
            neighbor_requirement_violations.append({
                "cell": [source[0], source[1]],
                "adjacent_corridor_count": corridor_adjacent_count,
                "required_neighbor_count": required_neighbor_count,
                "qualified_neighbor_count": len(qualified_neighbor_distances),
                "qualified_neighbor_distances": sorted(qualified_neighbor_distances)[:10],
                "nearest_corridor_distance": nearest,
                "min_dist": min_dist,
                "max_neighbor_dist": max_neighbor_dist,
                "reason": reason,
            })

    return {
        "valid": len(pair_violations) == 0 and len(neighbor_requirement_violations) == 0,
        "distance_type": "corridor_path_distance",
        "min_dist": min_dist,
        "max_neighbor_dist": max_neighbor_dist,
        "pair_violation_count": len(pair_violations),
        "isolated_violation_count": len(neighbor_requirement_violations),
        "neighbor_requirement_violation_count": len(neighbor_requirement_violations),
        "pair_violations": pair_violations[:20],
        "isolated_violations": neighbor_requirement_violations[:20],
        "neighbor_requirement_violations": neighbor_requirement_violations[:20],
        "pair_distances": pair_distances[:50],
        "stair_neighbor_requirements": stair_neighbor_requirements[:50],
    }

def get_stairs_plan_key(fixed_stairs, selected_stairs):
    return tuple(sorted(tuple(cell) for cell in fixed_stairs + selected_stairs))


def stairs_distribution_score(stair_cells):
    if len(stair_cells) <= 1:
        return 0

    center_i = sum(cell[0] for cell in stair_cells) / len(stair_cells)
    center_j = sum(cell[1] for cell in stair_cells) / len(stair_cells)
    distances = [abs(cell[0] - center_i) + abs(cell[1] - center_j) for cell in stair_cells]
    average_radius = sum(distances) / len(distances)
    nearest_distances = [
        nearest_distance(cell, stair_cells[:index] + stair_cells[index + 1 :])
        for index, cell in enumerate(stair_cells)
    ]
    average_nearest = sum(nearest_distances) / len(nearest_distances)
    return average_radius + average_nearest


def score_stairs_option(fixed_stairs, selected_stairs, max_neighbor_dist, corridor_result):
    all_stairs = fixed_stairs + selected_stairs
    corridor_validation = corridor_result.get("stair_corridor_distance_validation") or {}
    close_neighbor_satisfied = bool(corridor_validation.get("valid", all_have_close_neighbor(all_stairs, max_neighbor_dist)))
    distribution = stairs_distribution_score(all_stairs)
    corridor_count = corridor_result.get("count", 0)

    value = 0
    value += len(selected_stairs) * 1000
    if close_neighbor_satisfied:
        value += 100000
    value -= corridor_count * 100
    value += distribution

    return {
        "value": value,
        "count_satisfied": True,
        "selected_count": len(selected_stairs),
        "target_count": len(selected_stairs),
        "all_have_close_neighbor": close_neighbor_satisfied,
        "corridor_distance_satisfied": close_neighbor_satisfied,
        "corridor_count": corridor_count,
        "distribution": distribution,
    }


def build_stairs_option(
    option_id,
    fixed_stairs,
    selected_stairs,
    remaining_valid_cells,
    min_dist_cells,
    max_neighbor_dist,
    base_debug,
    search_debug,
    playground_corridor_cells=None,
    corridor_option_count=5,
):
    all_stairs = fixed_stairs + selected_stairs
    corridor_options = build_corridor_options(
        remaining_valid_cells,
        all_stairs,
        playground_corridor_cells or [],
        corridor_option_count,
        min_dist_cells=min_dist_cells,
        max_neighbor_dist=max_neighbor_dist,
    )
    corridor_result = corridor_options[0]
    score = score_stairs_option(fixed_stairs, selected_stairs, max_neighbor_dist, corridor_result)

    return {
        "id": option_id,
        "fixed_stairs": [[i, j] for i, j in fixed_stairs],
        "stairs": [[i, j] for i, j in selected_stairs],
        "all_stairs": [[i, j] for i, j in all_stairs],
        "corridors": corridor_result,
        "corridor_options": corridor_options,
        "corridor_option_count": len(corridor_options),
        "score": score,
        "debug": {
            **base_debug,
            "search": search_debug,
            "remaining_valid_count": len(remaining_valid_cells),
            "fixed_stair_count": len(fixed_stairs),
            "corridor_cell_count": corridor_result["count"],
            "corridor_segment_count": len(corridor_result["paths"]),
            "corridor_option_count": len(corridor_options),
            "corridor_distance_validation": corridor_result.get("stair_corridor_distance_validation"),
        },
    }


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



def get_playground_outer_corridor_cells(valid_cell_set, origin, width, height):
    i0, j0 = origin
    cells = set()
    for i in range(i0, i0 + width):
        for cell in ((i, j0 - 1), (i, j0 + height)):
            if cell in valid_cell_set:
                cells.add(cell)
    for j in range(j0, j0 + height):
        for cell in ((i0 - 1, j), (i0 + width, j)):
            if cell in valid_cell_set:
                cells.add(cell)
    return cells


def path_to_nearest_corridor(valid_cell_set, start, corridor_cells, blocked_cells=None):
    corridor_set = set(corridor_cells)
    if not corridor_set:
        return [start]
    if start in corridor_set:
        return [start]

    blocked = set(blocked_cells or []) - {start}
    queue = deque([start])
    parents = {start: None}
    while queue:
        current = queue.popleft()
        for neighbor in ordered_neighbors(current, start):
            if neighbor not in valid_cell_set or neighbor in blocked or neighbor in parents:
                continue
            parents[neighbor] = current
            if neighbor in corridor_set:
                path = []
                cursor = neighbor
                while cursor is not None:
                    path.append(cursor)
                    cursor = parents[cursor]
                path.reverse()
                return path
            queue.append(neighbor)

    raise ValueError("楼梯间无法连接到操场外圈走廊。")


def build_corridor_from_edges(
    valid_cell_set,
    stair_cells,
    base_corridor_cells,
    edge_pairs,
    option_id=1,
    turn_penalty=5,
    min_dist_cells=None,
    max_neighbor_dist=None,
):
    unique_stairs = [tuple(cell) for cell in stair_cells]
    corridor_cells = set(base_corridor_cells)
    paths = []

    for index_a, index_b in edge_pairs:
        start = unique_stairs[index_a]
        goal = unique_stairs[index_b]
        path = shortest_grid_path(valid_cell_set, start, goal, turn_penalty=turn_penalty)
        for cell in path[1:-1]:
            corridor_cells.add(cell)
        turn_count = count_path_turns(path)
        paths.append(
            {
                "from": [start[0], start[1]],
                "to": [goal[0], goal[1]],
                "cells": [[i, j] for i, j in path],
                "length": len(path) - 1,
                "turn_count": turn_count,
                "cost": (len(path) - 1) + turn_count * max(0, float(turn_penalty)),
            }
        )

    result = {
        "id": option_id,
        "cells": [[i, j] for i, j in sorted(corridor_cells)],
        "paths": paths,
        "count": len(corridor_cells),
        "debug": {
            "mode": "playground_ring_plus_stair_shortest_paths",
            "playground_ring_cell_count": len(base_corridor_cells),
            "stair_edge_count": len(edge_pairs),
        },
    }

    if min_dist_cells is not None and max_neighbor_dist is not None:
        validation = validate_stair_corridor_distance_constraints(
            unique_stairs,
            result,
            float(min_dist_cells),
            float(max_neighbor_dist),
        )
        result["stair_corridor_distance_validation"] = validation
        result["debug"] = {
            **result["debug"],
            "corridor_distance_constraint_checked": True,
            "corridor_distance_constraint_valid": validation["valid"],
            "corridor_min_dist_cells": float(min_dist_cells),
            "corridor_max_neighbor_dist": float(max_neighbor_dist),
        }
        if not validation["valid"]:
            raise ValueError("楼梯间沿走廊路径距离不满足最小/最大间距约束。")

    return result


def build_corridor_options(
    valid_cell_set,
    stair_cells,
    playground_corridor_cells,
    option_count=5,
    min_dist_cells=None,
    max_neighbor_dist=None,
):
    base_ring = sorted({tuple(cell) for cell in playground_corridor_cells})
    stair_list = [tuple(cell) for cell in stair_cells]
    if len(stair_list) <= 1:
        return [
            {
                "id": 1,
                "cells": [[i, j] for i, j in base_ring],
                "paths": [],
                "count": len(base_ring),
                "debug": {
                    "mode": "playground_ring_only",
                    "playground_ring_cell_count": len(base_ring),
                },
                "solution_count": 1,
            }
        ]

    variants = []
    seen = set()
    order_index_sets = [
        list(range(len(stair_list))),
        list(reversed(range(len(stair_list)))),
        sorted(range(len(stair_list)), key=lambda index: (stair_list[index][1], stair_list[index][0])),
        sorted(range(len(stair_list)), key=lambda index: (stair_list[index][0] + stair_list[index][1], stair_list[index][0], stair_list[index][1])),
    ]

    for order in order_index_sets:
        edge_pairs = list(zip(order, order[1:]))
        try:
            option = build_corridor_from_edges(
                valid_cell_set,
                stair_list,
                base_ring,
                edge_pairs,
                option_id=len(variants) + 1,
                min_dist_cells=min_dist_cells,
                max_neighbor_dist=max_neighbor_dist,
            )
        except ValueError:
            continue
        key = tuple(tuple(cell) for cell in option["cells"])
        if key in seen:
            continue
        seen.add(key)
        variants.append(option)
        if len(variants) >= max(1, int(option_count or 1)):
            break

    if not variants:
        raise ValueError("没有找到满足沿走廊路径最小/最大间距约束的走廊方案。")

    for index, option in enumerate(variants, start=1):
        option["id"] = index
        option["solution_count"] = len(variants)
    return variants
def nearest_available_fixed_stair_cell(valid_cell_set, target, used_cells):
    candidates = sorted(
        valid_cell_set - used_cells,
        key=lambda cell: (
            cell_distance(cell, target),
            abs(cell[0] - target[0]),
            abs(cell[1] - target[1]),
            cell[0],
            cell[1],
        ),
    )
    return candidates[0] if candidates else None


def generate_fixed_stair_positions(valid_cell_set, origin, width, height, min_spacing, max_spacing):
    i0, j0 = origin
    long_axis_mid = width // 2 if width >= height else height // 2
    bottom_outside = any((i, j0 - 1) in valid_cell_set for i in range(i0, i0 + width))
    top_outside = any((i, j0 + height) in valid_cell_set for i in range(i0, i0 + width))
    left_outside = any((i0 - 1, j) in valid_cell_set for j in range(j0, j0 + height))
    right_outside = any((i0 + width, j) in valid_cell_set for j in range(j0, j0 + height))

    anchors = []
    if bottom_outside and left_outside:
        anchors.append({"cell": (i0 - 1, j0 - 1), "side": "corner_bottom_left"})
    if bottom_outside and right_outside:
        anchors.append({"cell": (i0 + width, j0 - 1), "side": "corner_bottom_right"})
    if top_outside and left_outside:
        anchors.append({"cell": (i0 - 1, j0 + height), "side": "corner_top_left"})
    if top_outside and right_outside:
        anchors.append({"cell": (i0 + width, j0 + height), "side": "corner_top_right"})

    if width >= height:
        if bottom_outside:
            anchors.append({"cell": (i0 + long_axis_mid, j0 - 1), "side": "long_bottom_mid"})
        if top_outside:
            anchors.append({"cell": (i0 + long_axis_mid, j0 + height), "side": "long_top_mid"})
    else:
        if left_outside:
            anchors.append({"cell": (i0 - 1, j0 + long_axis_mid), "side": "long_left_mid"})
        if right_outside:
            anchors.append({"cell": (i0 + width, j0 + long_axis_mid), "side": "long_right_mid"})

    fixed = []
    used_cells = set()
    for anchor in anchors:
        target = anchor["cell"]
        cell = target if target in valid_cell_set and target not in used_cells else nearest_available_fixed_stair_cell(
            valid_cell_set,
            target,
            used_cells,
        )
        if cell is None:
            continue
        fixed.append({"cell": cell, "side": anchor["side"], "target": target})
        used_cells.add(cell)

    return fixed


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


def cell_direction(from_cell, to_cell):
    return (to_cell[0] - from_cell[0], to_cell[1] - from_cell[1])


def count_path_turns(path):
    turn_count = 0
    previous_direction = None
    for index in range(1, len(path)):
        direction = cell_direction(path[index - 1], path[index])
        if previous_direction is not None and direction != previous_direction:
            turn_count += 1
        previous_direction = direction
    return turn_count


def manhattan_distance(cell_a, cell_b):
    return abs(cell_a[0] - cell_b[0]) + abs(cell_a[1] - cell_b[1])


def shortest_grid_path(valid_cell_set, start, goal, turn_penalty=5):
    if start == goal:
        return [start]

    if start not in valid_cell_set or goal not in valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    turn_penalty = max(0, float(turn_penalty))
    start_state = (start, None)
    distances = {start_state: 0}
    path_lengths = {start_state: 0}
    turn_counts = {start_state: 0}
    parents = {start_state: None}
    queue = [(0, 0, 0, start[0], start[1], start, None)]
    best_goal_state = None

    while queue:
        cost, length, turn_count, _, _, current, current_direction = heapq.heappop(queue)
        state = (current, current_direction)
        if cost != distances.get(state):
            continue
        if current == goal:
            best_goal_state = state
            break

        for neighbor in ordered_neighbors(current, goal):
            if neighbor not in valid_cell_set:
                continue

            next_direction = cell_direction(current, neighbor)
            next_turn_count = turn_count + (
                1 if current_direction is not None and next_direction != current_direction else 0
            )
            next_length = length + 1
            next_cost = next_length + next_turn_count * turn_penalty
            next_state = (neighbor, next_direction)
            previous_cost = distances.get(next_state)
            if previous_cost is not None and (
                next_cost,
                next_length,
                next_turn_count,
            ) >= (
                previous_cost,
                path_lengths[next_state],
                turn_counts[next_state],
            ):
                continue

            distances[next_state] = next_cost
            path_lengths[next_state] = next_length
            turn_counts[next_state] = next_turn_count
            parents[next_state] = state
            heapq.heappush(
                queue,
                (
                    next_cost,
                    next_turn_count,
                    next_length,
                    neighbor[0],
                    neighbor[1],
                    neighbor,
                    next_direction,
                ),
            )

    if best_goal_state is None:
        raise ValueError("参数或输入数据无效。")

    path = []
    cursor = best_goal_state
    while cursor is not None:
        path.append(cursor[0])
        cursor = parents[cursor]

    path.reverse()
    return path


def corridor_candidate_pairs(unique_stairs, neighbor_edge_limit=CORRIDOR_NEIGHBOR_EDGE_LIMIT):
    pair_keys = set()
    stair_count = len(unique_stairs)
    if stair_count <= CORRIDOR_ALL_PAIR_LIMIT:
        for index_a in range(stair_count):
            for index_b in range(index_a + 1, stair_count):
                pair_keys.add((index_a, index_b))
        return sorted(pair_keys)

    edge_limit = max(1, min(int(neighbor_edge_limit or 1), stair_count - 1))
    for index_a, start in enumerate(unique_stairs):
        nearest = sorted(
            (
                (
                    manhattan_distance(start, goal),
                    goal[0],
                    goal[1],
                    index_b,
                )
                for index_b, goal in enumerate(unique_stairs)
                if index_b != index_a
            )
        )
        for _, _, _, index_b in nearest[:edge_limit]:
            pair_keys.add(tuple(sorted((index_a, index_b))))

    return sorted(pair_keys)


def build_corridor_network(valid_cell_set, stair_cells, turn_penalty=5):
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

    pair_queue = deque(corridor_candidate_pairs(unique_stairs))
    queued_pairs = set(pair_queue)
    processed_pairs = set()
    edges = []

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

    def add_remaining_pair_batch():
        remaining_pairs = []
        for index_a in range(len(unique_stairs)):
            root_a = find(index_a)
            for index_b in range(index_a + 1, len(unique_stairs)):
                pair_key = (index_a, index_b)
                if pair_key in queued_pairs or pair_key in processed_pairs:
                    continue
                if root_a == find(index_b):
                    continue
                remaining_pairs.append(
                    (
                        manhattan_distance(unique_stairs[index_a], unique_stairs[index_b]),
                        index_a,
                        index_b,
                    )
                )
        remaining_pairs.sort()
        for _, index_a, index_b in remaining_pairs[: len(unique_stairs)]:
            pair_key = (index_a, index_b)
            queued_pairs.add(pair_key)
            pair_queue.append(pair_key)

    selected_paths = []
    corridor_cells = set()

    while len(selected_paths) < len(unique_stairs) - 1:
        if not pair_queue:
            add_remaining_pair_batch()
            if not pair_queue:
                break

        index_a, index_b = pair_queue.popleft()
        processed_pairs.add((index_a, index_b))
        if find(index_a) == find(index_b):
            continue

        try:
            start = unique_stairs[index_a]
            goal = unique_stairs[index_b]
            path = shortest_grid_path(valid_cell_set, start, goal, turn_penalty=turn_penalty)
        except ValueError:
            continue

        turn_count = count_path_turns(path)
        cost = (len(path) - 1) + turn_count * max(0, float(turn_penalty))
        edge = {
            "from_index": index_a,
            "to_index": index_b,
            "from_cell": start,
            "to_cell": goal,
            "path": path,
            "length": len(path) - 1,
            "turn_count": turn_count,
            "cost": cost,
        }
        edges.append(edge)
        union(index_a, index_b)
        selected_paths.append(edge)
        for cell in edge["path"][1:-1]:
            corridor_cells.add(cell)

    if len(selected_paths) != len(unique_stairs) - 1:
        raise ValueError("参数或输入数据无效。")

    return {
        "cells": [[i, j] for i, j in sorted(corridor_cells)],
        "paths": [
            {
                "from": [edge["from_cell"][0], edge["from_cell"][1]],
                "to": [edge["to_cell"][0], edge["to_cell"][1]],
                "cells": [[i, j] for i, j in edge["path"]],
                "length": edge["length"],
                "turn_count": edge["turn_count"],
                "cost": edge["cost"],
            }
            for edge in selected_paths
        ],
        "count": len(corridor_cells),
        "turn_penalty": turn_penalty,
        "debug": {
            "stair_count": len(unique_stairs),
            "candidate_pair_count": len(queued_pairs),
            "processed_pair_count": len(processed_pairs),
            "used_pair_count": len(edges),
            "candidate_pair_mode": (
                "all_pairs"
                if len(unique_stairs) <= CORRIDOR_ALL_PAIR_LIMIT
                else "nearest_neighbors"
            ),
        },
    }


def corridor_neighbor_count(cell, corridor_cells):
    i, j = cell
    corridor_set = {tuple(item) for item in corridor_cells}
    return sum(
        1
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))
        if neighbor in corridor_set
    )


def get_corridor_end_stairs(stair_cells, corridor_result):
    corridor_cells = corridor_result.get("cells", [])
    return {
        tuple(cell)
        for cell in stair_cells
        if corridor_neighbor_count(tuple(cell), corridor_cells) == 1
    }


def get_stairs_adjacent_to_corridor_ends(corridor_end_stairs, corridor_result):
    protected = set()
    for path in corridor_result.get("paths", []):
        from_cell = tuple(path["from"])
        to_cell = tuple(path["to"])
        if from_cell in corridor_end_stairs:
            protected.add(to_cell)
        if to_cell in corridor_end_stairs:
            protected.add(from_cell)
    return protected


def build_corridor_walkable_set(stair_cells, corridor_result):
    return {tuple(cell) for cell in corridor_result.get("cells", [])} | {tuple(cell) for cell in stair_cells}


def add_cells_to_corridor_result(corridor_result, cells):
    next_cells = {tuple(cell) for cell in corridor_result.get("cells", [])}
    next_cells.update(tuple(cell) for cell in cells)
    return {
        **corridor_result,
        "cells": [[i, j] for i, j in sorted(next_cells)],
        "count": len(next_cells),
    }


def corridor_adjacent_cells(cell, corridor_result):
    i, j = tuple(cell)
    corridor_cells = {tuple(item) for item in corridor_result.get("cells", [])}
    return [
        neighbor
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))
        if neighbor in corridor_cells
    ]


def corridor_branch_reaches_stair(cell, branch_start, stair_cells, corridor_result, max_dist):
    origin = tuple(cell)
    branch_start = tuple(branch_start)
    other_stairs = {tuple(item) for item in stair_cells if tuple(item) != origin}
    walkable_cells = build_corridor_walkable_set(stair_cells, corridor_result) - {origin}
    if branch_start not in walkable_cells:
        return False

    distances = {branch_start: 1}
    queue = deque([branch_start])
    while queue:
        current = queue.popleft()
        current_distance = distances[current]
        if current in other_stairs and current_distance <= max_dist:
            return True
        if current_distance >= max_dist:
            continue

        i, j = current
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if neighbor not in walkable_cells or neighbor in distances:
                continue
            distances[neighbor] = current_distance + 1
            queue.append(neighbor)
    return False


def corridor_branch_neighbor_count(cell, stair_cells, corridor_result, max_dist):
    return sum(
        1
        for branch_start in corridor_adjacent_cells(cell, corridor_result)
        if corridor_branch_reaches_stair(cell, branch_start, stair_cells, corridor_result, max_dist)
    )


def invalid_non_end_stair_branch_checks(stair_cells, corridor_result, max_dist):
    corridor_end_stairs = get_corridor_end_stairs(stair_cells, corridor_result)
    invalid = []
    for cell in stair_cells:
        tuple_cell = tuple(cell)
        if tuple_cell in corridor_end_stairs:
            continue
        branch_count = corridor_branch_neighbor_count(tuple_cell, stair_cells, corridor_result, max_dist)
        if branch_count < 2:
            invalid.append(
                {
                    "cell": [tuple_cell[0], tuple_cell[1]],
                    "reachable_corridor_branch_count": branch_count,
                    "corridor_adjacent_branch_count": len(corridor_adjacent_cells(tuple_cell, corridor_result)),
                }
            )
    return invalid


def non_end_stairs_have_neighbors_on_both_corridor_sides(stair_cells, corridor_result, max_dist):
    return not invalid_non_end_stair_branch_checks(stair_cells, corridor_result, max_dist)


def min_reachable_branch_count_for_non_end_stairs(stair_cells, corridor_result, max_dist):
    corridor_end_stairs = get_corridor_end_stairs(stair_cells, corridor_result)
    counts = [
        corridor_branch_neighbor_count(cell, stair_cells, corridor_result, max_dist)
        for cell in stair_cells
        if tuple(cell) not in corridor_end_stairs
    ]
    return min(counts) if counts else 0


def corridor_network_distances_from(source, stair_cells, corridor_result, max_dist=None):
    source = tuple(source)
    walkable_cells = build_corridor_walkable_set(stair_cells, corridor_result)
    if source not in walkable_cells:
        return {}

    distances = {source: 0}
    queue = deque([source])
    while queue:
        current = queue.popleft()
        current_distance = distances[current]
        if max_dist is not None and current_distance >= max_dist:
            continue

        i, j = current
        for neighbor in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if neighbor not in walkable_cells or neighbor in distances:
                continue
            distances[neighbor] = current_distance + 1
            queue.append(neighbor)
    return distances


def corridor_distance_to_nearest(cell, targets, stair_cells, corridor_result):
    if not targets:
        return float("inf")
    distances = corridor_network_distances_from(cell, stair_cells, corridor_result)
    reachable = [distances[target] for target in targets if target in distances and target != cell]
    return min(reachable) if reachable else float("inf")


def resample_stairs_by_corridor_spacing(all_stairs, resample_candidates, protected_stairs, corridor_result, target_spacing):
    kept = set(protected_stairs)
    remaining = [cell for cell in resample_candidates if cell not in kept]
    if not kept and remaining:
        first = remaining[0]
        kept.add(first)
        remaining = [cell for cell in remaining if cell != first]

    kept_by_spacing = []

    while remaining:
        scored = []
        for cell in remaining:
            distance = corridor_distance_to_nearest(cell, kept, all_stairs, corridor_result)
            if math.isinf(distance):
                continue
            if distance >= target_spacing:
                scored.append((abs(distance - target_spacing), distance, cell[0], cell[1], cell))

        if not scored:
            break

        scored.sort()
        chosen = scored[0][-1]
        kept.add(chosen)
        kept_by_spacing.append(chosen)
        remaining = [cell for cell in remaining if cell != chosen]

    return kept, kept_by_spacing


def reduce_stairs_after_corridor(site, selected_playground, stairs_result, stairs):
    max_neighbor_dist = float(stairs["max_neighbor_dist"])

    fixed_stairs = [tuple(cell) for cell in stairs_result.get("fixed_stairs", [])]
    stairs = [tuple(cell) for cell in stairs_result.get("stairs", [])]
    all_stairs = fixed_stairs + stairs
    if len(all_stairs) <= 2:
        return stairs_result

    corridor_result = stairs_result.get("corridors") or build_corridor_network(remaining_valid_cells, all_stairs)
    corridor_end_stairs = get_corridor_end_stairs(all_stairs, corridor_result)
    protected_adjacent_stairs = get_stairs_adjacent_to_corridor_ends(corridor_end_stairs, corridor_result)
    protected_stairs = corridor_end_stairs | protected_adjacent_stairs
    target_remove_count = len([cell for cell in all_stairs if cell not in protected_stairs]) // 2

    removable = sorted(
        [cell for cell in all_stairs if cell not in protected_stairs],
        key=lambda cell: (
            cell in fixed_stairs,
            -nearest_distance(cell, list(protected_stairs) or all_stairs),
            cell[0],
            cell[1],
        ),
    )

    removed = []
    kept = set(all_stairs)
    skipped_by_branch_constraint = []
    for cell in removable:
        if len(removed) >= target_remove_count:
            break
        candidate_kept = sorted(kept - {cell})
        if len(candidate_kept) < 2:
            continue
        candidate_corridor_result = add_cells_to_corridor_result(corridor_result, removed + [cell])
        if not non_end_stairs_have_neighbors_on_both_corridor_sides(
            candidate_kept,
            candidate_corridor_result,
            max_neighbor_dist * 2,
        ):
            skipped_by_branch_constraint.append(cell)
            continue
        kept.remove(cell)
        removed.append(cell)

    next_fixed_stairs = [cell for cell in fixed_stairs if cell in kept]
    next_stairs = [cell for cell in stairs if cell in kept]
    next_all_stairs = next_fixed_stairs + next_stairs
    preserved_corridor_result = add_cells_to_corridor_result(corridor_result, removed)

    return {
        **stairs_result,
        "fixed_stairs": [[i, j] for i, j in next_fixed_stairs],
        "stairs": [[i, j] for i, j in next_stairs],
        "all_stairs": [[i, j] for i, j in next_all_stairs],
        "corridors": preserved_corridor_result,
        "debug": {
            **(stairs_result.get("debug") or {}),
            "reduced_stairs": True,
            "corridor_preserved_after_reduce": True,
            "original_stair_count": len(all_stairs),
            "reduced_stair_count": len(next_all_stairs),
            "removed_stair_count": len(removed),
            "corridor_end_stair_count": len(corridor_end_stairs),
            "protected_end_stair_count": len(corridor_end_stairs),
            "protected_adjacent_stair_count": len(protected_adjacent_stairs),
            "protected_stair_count": len(protected_stairs),
            "target_remove_count": target_remove_count,
            "removable_stair_count": len(removable),
            "skipped_by_branch_constraint_count": len(skipped_by_branch_constraint),
            "min_reachable_branch_count_for_non_end_stairs": min_reachable_branch_count_for_non_end_stairs(
                next_all_stairs,
                preserved_corridor_result,
                max_neighbor_dist * 2,
            ),
            "invalid_non_end_stair_branch_checks": invalid_non_end_stair_branch_checks(
                next_all_stairs,
                preserved_corridor_result,
                max_neighbor_dist * 2,
            ),
            "neighbor_distance_limit": max_neighbor_dist * 2,
            "neighbor_distance_type": "corridor_path_distance",
            "removed_stairs_converted_to_corridor_count": len(removed),
            "corridor_cell_count": preserved_corridor_result.get("count", 0),
            "corridor_segment_count": len(preserved_corridor_result.get("paths", [])),
        },
    }


def get_remaining_valid_cells_for_stairs(site, selected_playground):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])
    playground_cells = make_rectangle_cells(origin, width, height)
    remaining_valid_cells = valid_cell_set - playground_cells
    if not remaining_valid_cells:
        raise ValueError("参数或输入数据无效。")
    return remaining_valid_cells


def reduce_stairs_and_rebuild_corridors(site, selected_playground, stairs_result, stairs):
    max_neighbor_dist = float(stairs["max_neighbor_dist"])
    turn_penalty = float(stairs.get("turn_penalty", 5))
    target_spacing = max_neighbor_dist * 2
    remaining_valid_cells = get_remaining_valid_cells_for_stairs(site, selected_playground)

    fixed_stairs = [tuple(cell) for cell in stairs_result.get("fixed_stairs", [])]
    stairs = [tuple(cell) for cell in stairs_result.get("stairs", [])]
    all_stairs = fixed_stairs + stairs
    if len(all_stairs) <= 2:
        return stairs_result

    original_corridor_result = stairs_result.get("corridors") or build_corridor_network(
        remaining_valid_cells,
        all_stairs,
        turn_penalty=turn_penalty,
    )
    corridor_end_stairs = get_corridor_end_stairs(all_stairs, original_corridor_result)
    protected_adjacent_stairs = get_stairs_adjacent_to_corridor_ends(corridor_end_stairs, original_corridor_result)
    protected_stairs = corridor_end_stairs | protected_adjacent_stairs
    resample_candidates = [cell for cell in all_stairs if cell not in protected_stairs]
    spacing_kept, kept_by_spacing = resample_stairs_by_corridor_spacing(
        all_stairs,
        resample_candidates,
        protected_stairs,
        original_corridor_result,
        target_spacing,
    )
    removal_candidates = sorted(
        [cell for cell in resample_candidates if cell not in spacing_kept],
        key=lambda cell: (
            corridor_distance_to_nearest(cell, spacing_kept, all_stairs, original_corridor_result),
            cell in fixed_stairs,
            cell[0],
            cell[1],
        ),
    )

    removed_by_spacing = []
    kept = set(all_stairs)
    skipped_by_rebuild_error = []
    skipped_by_branch_constraint = []
    latest_corridor_result = build_corridor_network(
        remaining_valid_cells,
        all_stairs,
        turn_penalty=turn_penalty,
    )

    for cell in removal_candidates:
        candidate_kept = sorted(kept - {cell})
        if len(candidate_kept) < 2:
            continue
        try:
            candidate_corridor_result = build_corridor_network(
                remaining_valid_cells,
                candidate_kept,
                turn_penalty=turn_penalty,
            )
        except ValueError:
            skipped_by_rebuild_error.append(cell)
            continue
        if not non_end_stairs_have_neighbors_on_both_corridor_sides(
            candidate_kept,
            candidate_corridor_result,
            target_spacing,
        ):
            skipped_by_branch_constraint.append(cell)
            continue
        kept.remove(cell)
        removed_by_spacing.append(cell)
        latest_corridor_result = candidate_corridor_result

    next_fixed_stairs = [cell for cell in fixed_stairs if cell in kept]
    next_stairs = [cell for cell in stairs if cell in kept]
    next_all_stairs = next_fixed_stairs + next_stairs

    return {
        **stairs_result,
        "fixed_stairs": [[i, j] for i, j in next_fixed_stairs],
        "stairs": [[i, j] for i, j in next_stairs],
        "all_stairs": [[i, j] for i, j in next_all_stairs],
        "corridors": latest_corridor_result,
        "debug": {
            **(stairs_result.get("debug") or {}),
            "reduced_stairs": True,
            "corridor_preserved_after_reduce": False,
            "corridor_rebuilt_after_reduce": True,
            "corridor_rebuild_mode": "shortest_connected_network",
            "original_stair_count": len(all_stairs),
            "reduced_stair_count": len(next_all_stairs),
            "removed_stair_count": len(removed_by_spacing),
            "corridor_end_stair_count": len(corridor_end_stairs),
            "protected_end_stair_count": len(corridor_end_stairs),
            "protected_adjacent_stair_count": len(protected_adjacent_stairs),
            "protected_stair_count": len(protected_stairs),
            "resampled_non_end_count": len(kept_by_spacing),
            "target_remove_count": len(removal_candidates),
            "removable_stair_count": len(removal_candidates),
            "skipped_by_rebuild_error_count": len(skipped_by_rebuild_error),
            "skipped_by_branch_constraint_count": len(skipped_by_branch_constraint),
            "target_spacing": target_spacing,
            "kept_by_end_count": len(corridor_end_stairs | protected_adjacent_stairs),
            "kept_by_spacing_count": len(kept_by_spacing),
            "removed_by_spacing_count": len(removed_by_spacing),
            "turn_penalty": turn_penalty,
            "min_reachable_branch_count_for_non_end_stairs": min_reachable_branch_count_for_non_end_stairs(
                next_all_stairs,
                latest_corridor_result,
                target_spacing,
            ),
            "invalid_non_end_stair_branch_checks": invalid_non_end_stair_branch_checks(
                next_all_stairs,
                latest_corridor_result,
                target_spacing,
            ),
            "neighbor_distance_limit": target_spacing,
            "neighbor_distance_type": "corridor_path_distance",
            "grid_distance_type": "manhattan",
            "remaining_valid_count": len(remaining_valid_cells),
            "corridor_cell_count": latest_corridor_result.get("count", 0),
            "corridor_segment_count": len(latest_corridor_result.get("paths", [])),
        },
    }


def solve_stairs_single_legacy(site, selected_playground, stairs):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])

    min_dist_cells = float(stairs["min_dist_cells"])
    max_neighbor_dist = float(stairs["max_neighbor_dist"])
    min_edge_buffer = int(stairs["min_edge_buffer"])
    step = max(1, int(stairs["step"]))


    playground_cells = make_rectangle_cells(origin, width, height)
    remaining_valid_cells = valid_cell_set - playground_cells

    if not remaining_valid_cells:
        raise ValueError("参数或输入数据无效。")

    fixed_stair_items = generate_fixed_stair_positions(
        remaining_valid_cells,
        origin,
        width,
        height,
        min_dist_cells,
        max_neighbor_dist,
    )
    fixed_stairs = [item["cell"] for item in fixed_stair_items]
    playground_corridor_cells = get_playground_outer_corridor_cells(remaining_valid_cells, origin, width, height)
    enumerated_candidate_cells, candidate_cells = enumerate_stair_candidates(
        remaining_valid_cells,
        fixed_stairs,
        min_dist_cells,
        min_edge_buffer,
        step,
    )
    fixed_distance_blocked_count = len(enumerated_candidate_cells) - len(candidate_cells)

    if False:
        raise ValueError("参数或输入数据无效。")

    result, search_debug = select_stairs_by_spacing_enumeration(
        candidate_cells,
        fixed_stairs,
        min_dist_cells,
        max_neighbor_dist,
    )

    if not result and not fixed_stairs:
        raise ValueError("参数或输入数据无效。")

    all_stairs = fixed_stairs + result
    corridor_result = build_corridor_network(remaining_valid_cells, all_stairs)

    return {
        "fixed_stairs": [[i, j] for i, j in fixed_stairs],
        "stairs": [[i, j] for i, j in result],
        "all_stairs": [[i, j] for i, j in all_stairs],
        "corridors": corridor_result,
        "debug": {
            "candidate_count": len(candidate_cells),
            "sampled_candidate_count": len(enumerated_candidate_cells),
            "enumerated_candidate_count": len(enumerated_candidate_cells),
            "generated_stair_count": len(result),
            "fixed_distance_blocked_count": fixed_distance_blocked_count,
            "search": search_debug,
            "grid_distance_type": "manhattan",
            "remaining_valid_count": len(remaining_valid_cells),
            "playground_cell_count": len(playground_cells),
            "fixed_stair_count": len(fixed_stairs),
            "corridor_cell_count": corridor_result["count"],
            "corridor_segment_count": len(corridor_result["paths"]),
            "corridor_option_count": len(corridor_options),
        },
    }


def solve_stairs_options(site, selected_playground, stairs, option_count=10):
    return solve_stairs_by_spacing_options(site, selected_playground, stairs, option_count)


def solve_stairs(site, selected_playground, stairs):
    options_result = solve_stairs_by_spacing_options(site, selected_playground, stairs)
    first_option = options_result["options"][0]
    return {
        "fixed_stairs": first_option["fixed_stairs"],
        "stairs": first_option["stairs"],
        "all_stairs": first_option["all_stairs"],
        "corridors": first_option["corridors"],
        "score": first_option["score"],
        "debug": first_option["debug"],
    }


def solve_stairs_by_spacing_options(site, selected_playground, stairs, option_count=10):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    origin = tuple(selected_playground["origin"])
    width = int(selected_playground["w"])
    height = int(selected_playground["h"])

    min_dist_cells = float(stairs["min_dist_cells"])
    max_neighbor_dist = float(stairs["max_neighbor_dist"])
    min_edge_buffer = int(stairs["min_edge_buffer"])
    step = max(1, int(stairs["step"]))
    max_options = max(1, int(stairs.get("option_count", option_count) or option_count))
    random_attempts = max(
        max_options * 30,
        int(stairs.get("random_attempts", max_options * 30) or max_options * 30),
    )
    random_seed = stairs.get("random_seed")
    rng = random.Random(random_seed) if random_seed is not None else random.Random()

    playground_cells = make_rectangle_cells(origin, width, height)
    remaining_valid_cells = valid_cell_set - playground_cells
    if not remaining_valid_cells:
        raise ValueError("参数或输入数据无效。")

    fixed_stair_items = generate_fixed_stair_positions(
        remaining_valid_cells,
        origin,
        width,
        height,
        min_dist_cells,
        max_neighbor_dist,
    )
    fixed_stairs = [item["cell"] for item in fixed_stair_items]
    playground_corridor_cells = get_playground_outer_corridor_cells(remaining_valid_cells, origin, width, height)
    enumerated_candidate_cells, candidate_cells = enumerate_stair_candidates(
        remaining_valid_cells,
        fixed_stairs,
        min_dist_cells,
        min_edge_buffer,
        step,
    )

    if not candidate_cells and not fixed_stairs:
        raise ValueError("参数或输入数据无效。")

    base_debug_template = {
        "candidate_count": len(candidate_cells),
        "sampled_candidate_count": len(enumerated_candidate_cells),
        "enumerated_candidate_count": len(enumerated_candidate_cells),
        "fixed_distance_blocked_count": len(enumerated_candidate_cells) - len(candidate_cells),
        "playground_cell_count": len(playground_cells),
        "grid_distance_type": "manhattan",
        "option_generation_mode": "random_enumeration_without_reduce_or_resample",
        "requested_option_count": max_options,
        "random_attempts": random_attempts,
        "random_seed": random_seed,
        "playground_corridor_cell_count": len(playground_corridor_cells),
    }

    options_by_key = {}
    failed_searches = []
    failed_corridors = []

    for attempt_index in range(random_attempts):
        result, search_debug = select_stairs_by_random_spacing_enumeration(
            candidate_cells,
            fixed_stairs,
            min_dist_cells,
            max_neighbor_dist,
            rng=rng,
            attempt_index=attempt_index,
        )

        if not result and not fixed_stairs:
            failed_searches.append(search_debug)
            continue

        key = get_stairs_plan_key(fixed_stairs, result)
        if key in options_by_key:
            continue

        all_stairs = fixed_stairs + result
        validation = validate_stair_distance_constraints(all_stairs, min_dist_cells)
        if not validation["valid"]:
            failed_searches.append({**search_debug, "distance_validation": validation})
            continue

        base_debug = {
            **base_debug_template,
            "generated_stair_count": len(result),
            "distance_validation": validation,
        }

        try:
            option = build_stairs_option(
                len(options_by_key) + 1,
                fixed_stairs,
                result,
                remaining_valid_cells,
                min_dist_cells,
                max_neighbor_dist,
                base_debug,
                search_debug,
                playground_corridor_cells,
                max_options,
            )
            options_by_key[key] = option
        except ValueError as exc:
            failed_corridors.append({"attempt_index": attempt_index, "error": str(exc)})

        if len(options_by_key) >= max_options:
            break

    options = list(options_by_key.values())
    if not options:
        raise ValueError("参数或输入数据无效。")

    options.sort(
        key=lambda option: (
            not option["score"]["count_satisfied"],
            not option["score"]["all_have_close_neighbor"],
            -option["score"]["selected_count"],
            -option["score"]["distribution"],
            option["id"],
        )
    )
    options = options[:max_options]
    for index, option in enumerate(options, start=1):
        option["id"] = index
        option["debug"] = {
            **option.get("debug", {}),
            "multi_option_count": len(options),
            "unique_option_count": len(options_by_key),
            "failed_search_count": len(failed_searches),
            "failed_corridor_count": len(failed_corridors),
        }

    return {"options": options}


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
    single_loaded_corridor = bool(params.get("single_loaded_corridor", False))
    cross_floor_single_loaded_corridor = bool(params.get("cross_floor_single_loaded_corridor", False))
    start_floor = max(1, int(params.get("start_floor", 1) or 1))

    if floor_count <= 0:
        raise ValueError("参数或输入数据无效。")
    if count_per_floor < 0:
        raise ValueError("参数或输入数据无效。")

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
            "single_loaded_corridor": single_loaded_corridor,
            "cross_floor_single_loaded_corridor": cross_floor_single_loaded_corridor,
            "start_floor": start_floor,
            "reserved": params.get("reserved") or {},
        },
        "constraint_hooks": {
            "cross_floor_non_overlap": True,
            "must_touch_corridor": True,
            "cannot_overlap_stairs": True,
            "cannot_overlap_corridors": True,
            "cannot_overlap_playground": True,
            "isolated_room_dies": False,
            "one_long_side_touches_corridor": True,
            "opposite_long_side_clearance": 6,
            "single_loaded_corridor": single_loaded_corridor,
            "cross_floor_single_loaded_corridor": cross_floor_single_loaded_corridor,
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


def get_corridor_side_adjacencies(room_cells, corridor_set):
    adjacencies = []
    for i, j in room_cells:
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            corridor_cell = (i + di, j + dj)
            if corridor_cell in corridor_set:
                adjacencies.append(
                    {
                        "corridor": corridor_cell,
                        "side": (-di, -dj),
                    }
                )
    return adjacencies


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
                corridor_side_adjacencies = get_corridor_side_adjacencies(room_cells, corridor_set)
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
                        "corridor_side_adjacencies": [
                            {
                                "corridor": [adjacency["corridor"][0], adjacency["corridor"][1]],
                                "side": [adjacency["side"][0], adjacency["side"][1]],
                            }
                            for adjacency in corridor_side_adjacencies
                        ],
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


def candidate_corridor_side_pairs(candidate):
    pairs = set()
    for adjacency in candidate.get("corridor_side_adjacencies", []):
        corridor = tuple(adjacency.get("corridor", []))
        side = tuple(adjacency.get("side", []))
        if len(corridor) == 2 and len(side) == 2:
            pairs.add((corridor, side))
    return pairs


def has_opposite_corridor_side_conflict(candidate_pairs, occupied_corridor_sides):
    for corridor, side in candidate_pairs:
        opposite_side = (-side[0], -side[1])
        if (corridor, opposite_side) in occupied_corridor_sides:
            return True
    return False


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
    single_loaded_corridor=False,
    initial_occupied_corridor_sides=None,
    return_selected_corridor_sides=False,
):
    selected = []
    occupied = set()
    clearance_blocked = set()
    initial_corridor_sides = set(initial_occupied_corridor_sides or [])
    occupied_corridor_sides = set(initial_corridor_sides)
    selected_corridor_sides = set()
    remaining = list(candidates)
    diversity_penalty_cells = diversity_penalty_cells or set()

    if forced_first is not None and count_per_floor > 0:
        forced_cells = candidate_cell_set(forced_first)
        forced_corridor_sides = candidate_corridor_side_pairs(forced_first)
        if has_opposite_corridor_side_conflict(forced_corridor_sides, initial_corridor_sides) or (
            single_loaded_corridor
            and has_opposite_corridor_side_conflict(forced_corridor_sides, occupied_corridor_sides)
        ):
            if return_selected_corridor_sides:
                return [], set()
            return []
        selected.append(
            {
                **forced_first,
                "cluster_bonus": 0,
                "ca_score": forced_first["score"],
            }
        )
        occupied.update(forced_cells)
        clearance_blocked.update(candidate_clearance_set(forced_first))
        occupied_corridor_sides.update(forced_corridor_sides)
        selected_corridor_sides.update(forced_corridor_sides)
        remaining = [item for item in remaining if item is not forced_first]

    while remaining and len(selected) < count_per_floor:
        scored_candidates = []
        for candidate in remaining:
            cells = candidate_cell_set(candidate)
            if cells & occupied:
                continue
            if cells & clearance_blocked:
                continue
            corridor_sides = candidate_corridor_side_pairs(candidate)
            if has_opposite_corridor_side_conflict(corridor_sides, initial_corridor_sides) or (
                single_loaded_corridor
                and has_opposite_corridor_side_conflict(corridor_sides, occupied_corridor_sides)
            ):
                continue
            cluster_bonus = classroom_neighbor_bonus(cells, occupied, neighbor_radius)
            diversity_penalty = len(cells & diversity_penalty_cells) * diversity_penalty_weight
            scored_candidates.append(
                {
                    "candidate": candidate,
                    "cells": cells,
                    "corridor_sides": corridor_sides,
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
        occupied_corridor_sides.update(chosen["corridor_sides"])
        selected_corridor_sides.update(chosen["corridor_sides"])
        remaining = [item for item in remaining if item is not chosen["candidate"]]


    if return_selected_corridor_sides:
        return selected, selected_corridor_sides
    return selected


def get_plan_key(plan):
    return tuple(
        sorted(
            tuple(sorted(tuple(cell) for cell in item.get("cells", [])))
            for item in plan
        )
    )


def build_floor_plan_options(
    ranked_candidates,
    count_per_floor,
    neighbor_radius=2,
    max_options=80,
    single_loaded_corridor=False,
    initial_occupied_corridor_sides=None,
):
    options_by_key = {}

    def add_plan(plan):
        if plan:
            options_by_key[get_plan_key(plan)] = plan

    add_plan(
        build_floor_plan(
            ranked_candidates,
            count_per_floor,
            neighbor_radius,
            single_loaded_corridor=single_loaded_corridor,
            initial_occupied_corridor_sides=initial_occupied_corridor_sides,
        )
    )

    for seed_index, seed in enumerate(ranked_candidates[:max_options]):
        if len(options_by_key) >= max_options:
            break
        reordered = [seed] + ranked_candidates[:seed_index] + ranked_candidates[seed_index + 1 :]
        add_plan(
            build_floor_plan(
                reordered,
                count_per_floor,
                neighbor_radius,
                forced_first=seed,
                single_loaded_corridor=single_loaded_corridor,
                initial_occupied_corridor_sides=initial_occupied_corridor_sides,
            )
        )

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
                single_loaded_corridor=single_loaded_corridor,
                initial_occupied_corridor_sides=initial_occupied_corridor_sides,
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


def plan_corridor_side_pairs(plan):
    corridor_sides = set()
    for item in plan:
        corridor_sides.update(candidate_corridor_side_pairs(item))
    return corridor_sides


def plan_noise_score(plan):
    return sum(item.get("noise_score", 0) for item in plan)


def plan_corridor_connection_cells(plan):
    cells = set()
    for item in plan:
        for adjacency in item.get("corridor_side_adjacencies", []):
            corridor = adjacency.get("corridor")
            if corridor and len(corridor) == 2:
                cells.add(tuple(corridor))
    return cells


def plan_corridor_connection_length(plan, cell_size):
    return len(plan_corridor_connection_cells(plan)) * cell_size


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
        "corridor_side_adjacencies": item.get("corridor_side_adjacencies", []),
        "corridor_long_side": item.get("corridor_long_side"),
        "opposite_long_side": item.get("opposite_long_side"),
    }


def serialize_floor_plan_option(plan, option_index, cell_size):
    corridor_connection_cells = plan_corridor_connection_cells(plan)
    return {
        "id": option_index + 1,
        "count": len(plan),
        "noise_score_sum": plan_noise_score(plan),
        "corridor_connection_cell_count": len(corridor_connection_cells),
        "corridor_connection_length": len(corridor_connection_cells) * cell_size,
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
    single_loaded_corridor,
    initial_occupied_corridor_sides=None,
):
    available = [
        candidate
        for candidate in ranked_candidates
        if not (candidate_cell_set(candidate) & previous_floor_occupied)
    ]
    options = build_floor_plan_options(
        available,
        count_per_floor,
        neighbor_radius,
        single_loaded_corridor=single_loaded_corridor,
        initial_occupied_corridor_sides=initial_occupied_corridor_sides,
    )
    if not options:
        return [], set(), len(available), []

    def next_floor_capacity(plan):
        if not has_next_floor:
            return 0

        occupied = plan_occupied_cells(plan)
        next_available = [
            candidate
            for candidate in ranked_candidates
            if not (candidate_cell_set(candidate) & occupied)
        ]
        next_initial_occupied_corridor_sides = set(initial_occupied_corridor_sides or [])
        next_initial_occupied_corridor_sides.update(plan_corridor_side_pairs(plan))
        return len(
            build_floor_plan(
                next_available,
                count_per_floor,
                neighbor_radius,
                single_loaded_corridor=single_loaded_corridor,
                initial_occupied_corridor_sides=next_initial_occupied_corridor_sides,
            )
        )

    options.sort(
        key=lambda plan: (
            -len(plan),
            -next_floor_capacity(plan),
            -sum(item["score"] for item in plan),
            get_plan_key(plan),
        )
    )
    selected = options[0]
    return selected, plan_corridor_side_pairs(selected), len(available), options[:10]


def generate_classrooms(site, stairs_result, floor_generation, selected_playground=None, playground_edge_weights=None):
    valid_cell_set = normalize_valid_cells(site["valid_cells"])
    if not valid_cell_set:
        raise ValueError("参数或输入数据无效。")

    generation = normalize_floor_generation_request(floor_generation)
    site = apply_playground_noise_to_site(site, selected_playground, playground_edge_weights)
    cell_size = float(site.get("cell_size", 1) or 1)
    corridor_cells = stairs_result.get("corridors", {}).get("cells") or []
    if not corridor_cells:
        raise ValueError("参数或输入数据无效。")

    weight_lookup = get_weight_lookup(site)
    classroom_params = generation["classroom"]
    floor_count = generation["floor_count"]
    room_shapes = classroom_params["room_shapes"]
    count_per_floor = classroom_params["count_per_floor"]
    corridor_contact_min = classroom_params["corridor_contact_min"]
    neighbor_radius = classroom_params["neighbor_radius"]
    single_loaded_corridor = classroom_params["single_loaded_corridor"]
    cross_floor_single_loaded_corridor = classroom_params["cross_floor_single_loaded_corridor"]
    start_floor = classroom_params["start_floor"]
    iterations = classroom_params["iterations"]
    playground_cells = set()
    if selected_playground:
        origin = tuple(selected_playground["origin"])
        width = int(selected_playground["w"])
        height = int(selected_playground["h"])
        playground_cells = make_rectangle_cells(origin, width, height)
    blocked_cells = (
        (stairs_result.get("all_stairs") or [])
        + (stairs_result.get("corridors", {}).get("cells") or [])
        + [[i, j] for i, j in playground_cells]
    )

    ranked_candidates = rank_room_candidates(
        collect_room_candidates(valid_cell_set, corridor_cells, blocked_cells, room_shapes, corridor_contact_min),
        weight_lookup,
    )

    if not ranked_candidates:
        raise ValueError("参数或输入数据无效。")

    floors = []
    previous_floor_occupied = set()
    global_occupied_corridor_sides = set()

    for floor_index in range(floor_count):
        display_floor = floor_index + 1
        if display_floor <= start_floor:
            floors.append(
                {
                    "floor_index": floor_index,
                    "label": f"{display_floor}F",
                    "generated": False,
                    "classrooms": [],
                    "count": 0,
                    "ca_debug": {
                        "iterations": 0,
                        "seed_candidates": 0,
                        "reserved_constraints": generation["constraint_hooks"],
                    },
                }
            )
            previous_floor_occupied = set()
            continue

        blocked_same_position = 0
        for candidate in ranked_candidates:
            if candidate_cell_set(candidate) & previous_floor_occupied:
                blocked_same_position += 1

        has_next_floor = display_floor < floor_count
        selected, selected_corridor_sides, available_count, plan_options = choose_floor_plan_with_lookahead(
            ranked_candidates,
            previous_floor_occupied,
            count_per_floor,
            has_next_floor,
            neighbor_radius,
            single_loaded_corridor,
            global_occupied_corridor_sides if cross_floor_single_loaded_corridor else None,
        )
        occupied_this_floor = plan_occupied_cells(selected)

        floors.append(
            {
                "floor_index": floor_index,
                "label": f"{display_floor}F",
                "generated": True,
                "classrooms": [serialize_classroom_candidate(item, index) for index, item in enumerate(selected)],
                "plan_options": [
                    serialize_floor_plan_option(plan, option_index, cell_size)
                    for option_index, plan in enumerate(plan_options)
                    if len(plan) >= min(count_per_floor, 1)
                ],
                "noise_score_sum": plan_noise_score(selected),
                "corridor_connection_cell_count": len(plan_corridor_connection_cells(selected)),
                "corridor_connection_length": plan_corridor_connection_length(selected, cell_size),
                "count": len(selected),
                "ca_debug": {
                    "iterations": iterations,
                    "seed_candidates": available_count,
                    "blocked_by_previous_floor": blocked_same_position,
                    "blocked_by_stairs_or_corridors": 0,
                    "blocked_by_playground": len(playground_cells),
                    "isolation_decay_count": 0,
                    "shortfall": max(0, count_per_floor - len(selected)),
                    "neighbor_radius": neighbor_radius,
                    "single_loaded_corridor": single_loaded_corridor,
                    "cross_floor_single_loaded_corridor": cross_floor_single_loaded_corridor,
                    "reserved_constraints": generation["constraint_hooks"],
                },
            }
        )
        previous_floor_occupied = occupied_this_floor
        if cross_floor_single_loaded_corridor:
            global_occupied_corridor_sides.update(selected_corridor_sides)

    return {
        "mode": "cellular_classroom_generator",
        "message": "已生成布局。",
        "generation": generation,
        "floors": floors,
        "debug": {
            "ranked_candidate_count": len(ranked_candidates),
            "corridor_cell_count": len(corridor_cells),
            "playground_blocked_cell_count": len(playground_cells),
            "playground_noise_enabled": bool(selected_playground and playground_edge_weights),
        },
        "effective_cell_weights": site.get("cell_weights"),
    }


def normalize_ground_floor_request(ground_floor):
    ground_floor = ground_floor or {}
    unit_overrides = ground_floor.get("units") or {}
    random_seed = ground_floor.get("seed")
    attempts = max(1, int(ground_floor.get("attempts", 450) or 450))

    units = []
    for default_unit in DEFAULT_GROUND_FLOOR_UNITS:
        override = unit_overrides.get(default_unit["key"], {}) if isinstance(unit_overrides, dict) else {}
        width = max(1, int(override.get("width", default_unit["width"]) or default_unit["width"]))
        height = max(1, int(override.get("height", default_unit["height"]) or default_unit["height"]))
        units.append({**default_unit, "width": width, "height": height, "area": width * height})

    return {"units": units, "seed": random_seed, "attempts": attempts}


def rectangle_cells(origin, width, height):
    i0, j0 = origin
    return {(i, j) for i in range(i0, i0 + width) for j in range(j0, j0 + height)}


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

    if stairs_result:
        blocked.update({tuple(cell) for cell in stairs_result.get("all_stairs", [])})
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
            "allows_playground_overlap": True,
        },
    }

def read_stdin_json():
    raw = sys.stdin.read().strip()
    if not raw:
        raise ValueError("参数或输入数据无效。")
    return json.loads(raw)


def main():
    if len(sys.argv) < 2:
        raise ValueError("参数或输入数据无效。")

    action = sys.argv[1]

    if action == "parse_site":
        if len(sys.argv) < 4:
            raise ValueError("参数或输入数据无效。")
        dxf_path = sys.argv[2]
        cell_size = float(sys.argv[3])
        edge_weights = json.loads(sys.argv[4]) if len(sys.argv) >= 5 else DEFAULT_EDGE_WEIGHTS
        result = parse_site(dxf_path, cell_size, edge_weights)
    elif action == "enumerate_playgrounds":
        payload = read_stdin_json()
        result = enumerate_playground_positions(payload["site"], payload["playground"])
    elif action == "solve_stairs":
        payload = read_stdin_json()
        result = solve_stairs(payload["site"], payload["selected_playground"], payload["stairs"])
    elif action == "solve_stairs_options":
        payload = read_stdin_json()
        result = solve_stairs_by_spacing_options(
            payload["site"],
            payload["selected_playground"],
            payload["stairs"],
            payload.get("option_count", 10),
        )
    elif action == "reduce_stairs":
        payload = read_stdin_json()
        result = reduce_stairs_after_corridor(
            payload["site"],
            payload["selected_playground"],
            payload["stairs_result"],
            payload["stairs"],
        )
    elif action == "reduce_stairs_rebuild_corridors":
        payload = read_stdin_json()
        result = reduce_stairs_and_rebuild_corridors(
            payload["site"],
            payload["selected_playground"],
            payload["stairs_result"],
            payload["stairs"],
        )
    elif action == "generate_classrooms":
        payload = read_stdin_json()
        result = generate_classrooms(
            payload["site"],
            payload["stairs_result"],
            payload.get("floor_generation"),
            payload.get("selected_playground"),
            payload.get("playground_edge_weights"),
        )
    elif action == "generate_ground_floor":
        payload = read_stdin_json()
        result = generate_ground_floor(
            payload["site"],
            payload.get("selected_playground"),
            payload.get("stairs_result"),
            payload.get("ground_floor"),
        )
    else:
        raise ValueError(f"閺堫亞鐓￠崝銊ょ稊: {action}")

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)



