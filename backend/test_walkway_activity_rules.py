import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dxf_to_json as planner


class ActivityWalkwayRulesTest(unittest.TestCase):
    def test_adjacent_activity_units_need_individual_walkway_connections(self):
        walkway = {(0, 0)}
        stairs = set()
        activity_cells = {(1, 0), (2, 0)}
        units = [
            {"id": 1, "cells": {(1, 0)}},
            {"id": 2, "cells": {(2, 0)}},
        ]

        first_unit_targets = stairs | (walkway - activity_cells - stairs)
        self.assertTrue(planner.has_adjacent_cell(units[0]["cells"], first_unit_targets))

        second_unit_targets = stairs | (walkway - activity_cells - stairs)
        self.assertFalse(planner.has_adjacent_cell(units[1]["cells"], second_unit_targets))

    def test_activity_path_does_not_pass_through_other_activity_units(self):
        passable = {(0, 0), (1, 0), (2, 0), (3, 0)}
        activity_cells = {(1, 0), (2, 0)}
        unit_cells = {(2, 0)}

        path_passable = planner.activity_connection_passable_cells(passable, activity_cells, unit_cells)

        self.assertNotIn((1, 0), path_passable)
        self.assertIn((2, 0), path_passable)
        self.assertIsNone(planner.shortest_path_between_cell_sets(path_passable, unit_cells, {(0, 0)}))

    def test_fallback_keeps_two_by_two_activity_unit(self):
        activity_cells = {(0, 0), (0, 1), (1, 0), (1, 1)}

        units = planner.collect_activity_units(None, activity_cells)

        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["cells"], activity_cells)

    def test_generate_walkways_includes_second_floor_without_activity_spaces(self):
        valid_cells = {(i, j) for i in range(8) for j in range(4)}
        room_cells = planner.room_rect_cells((3, 1))
        second_floor = {
            "floor_index": 1,
            "label": "2F",
            "generated": True,
            "classrooms": [
                {
                    "id": 1,
                    "origin": [3, 1],
                    "width": planner.CLASSROOM_WIDTH,
                    "height": planner.CLASSROOM_HEIGHT,
                    "cells": [[i, j] for i, j in sorted(room_cells)],
                }
            ],
        }
        result = planner.generate_walkways(
            {"valid_cells": [[i, j] for i, j in sorted(valid_cells)]},
            {
                "all_stairs": [[0, 1]],
                "stair_unit": {"width": planner.STAIR_WIDTH, "height": planner.STAIR_HEIGHT},
            },
            {"floors": [second_floor]},
            {"floors": []},
        )

        second_floor_walkway = next(floor for floor in result["floors"] if floor["floor_index"] == 1)

        self.assertTrue(second_floor_walkway["generated"])
        self.assertGreater(second_floor_walkway["count"], 0)
        self.assertEqual(second_floor_walkway["activity_connector_cells"], [])
        self.assertEqual(second_floor_walkway["activity_service_path_count"], 0)
        self.assertEqual(second_floor_walkway["activity_connections"], [])


class ClassroomOverlapRulesTest(unittest.TestCase):
    def make_room(self, origin):
        cells = planner.room_rect_cells(origin)
        return {
            "origin": list(origin),
            "width": planner.CLASSROOM_WIDTH,
            "height": planner.CLASSROOM_HEIGHT,
            "cells": [[i, j] for i, j in sorted(cells)],
        }

    def test_upper_room_may_overlap_exact_previous_left_strip(self):
        previous = self.make_room((0, 0))
        candidate = self.make_room((-2, 0))

        self.assertTrue(planner.room_overlap_ok_with_previous(candidate, [previous]))

    def test_upper_room_may_overlap_exact_previous_right_strip(self):
        previous = self.make_room((0, 0))
        candidate = self.make_room((2, 0))

        self.assertTrue(planner.room_overlap_ok_with_previous(candidate, [previous]))

    def test_upper_room_cannot_overlap_only_one_previous_cell(self):
        previous = self.make_room((0, 0))
        candidate = self.make_room((-2, 1))

        self.assertFalse(planner.room_overlap_ok_with_previous(candidate, [previous]))

    def test_previous_room_cannot_be_used_by_more_than_two_cells(self):
        previous = self.make_room((0, 0))
        left_candidate = self.make_room((-2, 0))
        right_candidate = self.make_room((2, 0))
        usage = {}

        left_updates = planner.candidate_previous_overlap_updates(left_candidate, [previous], usage)
        self.assertIsNotNone(left_updates)
        planner.apply_previous_overlap_updates(usage, left_updates)

        self.assertIsNone(planner.candidate_previous_overlap_updates(right_candidate, [previous], usage))


if __name__ == "__main__":
    unittest.main()
