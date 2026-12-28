import unittest

from backend.services.seating import generate_seats, rolls_conflict


class SeatingTests(unittest.TestCase):
    def test_rolls_with_same_prefix_and_consecutive_numbers_conflict(self):
        self.assertTrue(rolls_conflict("X-1001", "X-1002"))
        self.assertFalse(rolls_conflict("X-1001", "X-1004"))

    def test_allocator_separates_three_consecutive_rolls_in_available_grid(self):
        students = [
            {"id": 1, "roll_number": "101", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "102", "name": "B", "subject": "", "group_name": ""},
            {"id": 3, "roll_number": "103", "name": "C", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 3}]

        placements = generate_seats(students, rooms)
        positions = {item["student_id"]: (item["row_number"], item["seat_number"])
                     for item in placements}

        for first, second in ((1, 2), (2, 3)):
            row_delta = abs(positions[first][0] - positions[second][0])
            seat_delta = abs(positions[first][1] - positions[second][1])
            self.assertFalse(row_delta + seat_delta == 1)

    def test_insufficient_capacity_is_reported(self):
        students = [
            {"id": index, "roll_number": str(index), "name": "Student", "subject": "", "group_name": ""}
            for index in range(1, 4)
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 1, "columns_count": 2}]
        with self.assertRaisesRegex(ValueError, "capacity is insufficient"):
            generate_seats(students, rooms)

    def test_students_receive_a_different_physical_seat_in_the_next_plan(self):
        students = [
            {"id": 1, "roll_number": "101", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "102", "name": "B", "subject": "", "group_name": ""},
            {"id": 3, "roll_number": "103", "name": "C", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}]
        first_plan = generate_seats(students, rooms)
        history = {
            item["student_id"]: {
                (item["room_id"], item["row_number"], item["seat_number"]): 1
            }
            for item in first_plan
        }

        next_plan = generate_seats(students, rooms, history)

        previous_positions = {
            student_id: next(iter(seats))
            for student_id, seats in history.items()
        }
        for item in next_plan:
            current_position = (
                item["room_id"],
                item["row_number"],
                item["seat_number"],
            )
            self.assertNotEqual(current_position, previous_positions[item["student_id"]])
            self.assertFalse(item["reused"])

    def test_second_plan_preserves_roll_separation_when_the_grid_allows_it(self):
        students = [
            {"id": 1, "roll_number": "101", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "102", "name": "B", "subject": "", "group_name": ""},
            {"id": 3, "roll_number": "103", "name": "C", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 3}]
        first_plan = generate_seats(students, rooms)
        history = {
            item["student_id"]: {
                (item["room_id"], item["row_number"], item["seat_number"]): 1
            }
            for item in first_plan
        }

        next_plan = generate_seats(students, rooms, history)
        positions = {
            item["student_id"]: (item["row_number"], item["seat_number"])
            for item in next_plan
        }

        self.assertTrue(all(not item["reused"] for item in next_plan))
        for first, second in ((1, 2), (2, 3)):
            row_delta = abs(positions[first][0] - positions[second][0])
            seat_delta = abs(positions[first][1] - positions[second][1])
            self.assertNotEqual(row_delta + seat_delta, 1)

    def test_capacity_fallback_reuses_the_least_recently_used_seat(self):
        students = [
            {"id": 1, "roll_number": "201", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "202", "name": "B", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 1, "columns_count": 2}]
        history = {
            1: {(1, 1, 1): 1, (1, 1, 2): 2},
            2: {(1, 1, 1): 1, (1, 1, 2): 2},
        }

        placements = generate_seats(students, rooms, history)
        positions = {item["student_id"]: item["seat_number"] for item in placements}

        self.assertTrue(all(item["reused"] for item in placements))
        self.assertEqual(positions[1], 1)
        self.assertEqual(positions[2], 2)

    def test_matching_maximizes_new_seats_when_some_students_exhaust_their_options(self):
        students = [
            {"id": 1, "roll_number": "301", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "302", "name": "B", "subject": "", "group_name": ""},
            {"id": 3, "roll_number": "303", "name": "C", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}]
        history = {
            1: {
                (1, 1, 1): 1,
                (1, 1, 2): 2,
                (1, 2, 1): 3,
                (1, 2, 2): 4,
            },
            2: {(1, 1, 1): 1},
        }

        placements = generate_seats(students, rooms, history)

        self.assertEqual(
            {item["student_id"] for item in placements if item["reused"]},
            {1},
        )


if __name__ == "__main__":
    unittest.main()
