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


if __name__ == "__main__":
    unittest.main()
