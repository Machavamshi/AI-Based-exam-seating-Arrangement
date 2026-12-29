import unittest

from backend.services.seating import generate_seats, rolls_conflict
from backend.services.analytics import analyze_allocation
from backend.services.room_assignment import build_training_examples, choose_room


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

    def test_learned_room_assignment_prefers_lower_fill_for_a_conflict_prone_student(self):
        rooms = [
            {"id": 1, "name": "Hall A", "rows": 1, "columns_count": 10},
            {"id": 2, "name": "Hall B", "rows": 1, "columns_count": 10},
        ]
        selected = choose_room(
            1.0,
            rooms,
            {1: 8, 2: 2},
            {1: 6.0, 2: 0.0},
            20,
        )

        self.assertEqual(selected["id"], 2)

    def test_saved_room_assignments_are_converted_to_training_examples(self):
        history = [
            {
                "run_id": 1,
                "student_id": 10,
                "student_roll_number": "A101",
                "student_name": "A",
                "room_id": 1,
                "room_name": "Hall A",
                "room_rows": 1,
                "room_columns_count": 2,
            },
            {
                "run_id": 1,
                "student_id": 11,
                "student_roll_number": "B201",
                "student_name": "B",
                "room_id": 2,
                "room_name": "Hall B",
                "room_rows": 1,
                "room_columns_count": 2,
            },
        ]

        examples = build_training_examples(history, rolls_conflict)

        self.assertEqual(len(examples), 4)
        self.assertEqual(sum(label for _, label in examples), 2)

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

    def test_optimizer_separates_same_subject_and_group_when_possible(self):
        students = [
            {"id": 1, "roll_number": "A101", "name": "A", "subject": "Math", "group_name": "Group A"},
            {"id": 2, "roll_number": "B201", "name": "B", "subject": "Math", "group_name": "Group A"},
            {"id": 3, "roll_number": "C301", "name": "C", "subject": "Science", "group_name": "Group B"},
            {"id": 4, "roll_number": "D401", "name": "D", "subject": "History", "group_name": "Group C"},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}]

        placements = generate_seats(students, rooms)
        student_by_id = {student["id"]: student for student in students}
        report = analyze_allocation(
            rooms,
            [
                {**student_by_id[item["student_id"]], **item}
                for item in placements
            ],
        )

        self.assertEqual(report["subject_adjacencies"], 0)
        self.assertEqual(report["group_adjacencies"], 0)

    def test_optimizer_avoids_orthogonal_roll_conflicts_before_diagonal_ones(self):
        students = [
            {"id": 1, "roll_number": "A100", "name": "A", "subject": "", "group_name": ""},
            {"id": 2, "roll_number": "A101", "name": "B", "subject": "", "group_name": ""},
        ]
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}]

        placements = generate_seats(students, rooms)
        student_by_id = {student["id"]: student for student in students}
        report = analyze_allocation(
            rooms,
            [
                {**student_by_id[item["student_id"]], **item}
                for item in placements
            ],
        )

        self.assertEqual(report["roll_conflicts"], 0)
        self.assertEqual(report["diagonal_roll_conflicts"], 1)


if __name__ == "__main__":
    unittest.main()
