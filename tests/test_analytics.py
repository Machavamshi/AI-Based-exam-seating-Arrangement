import unittest

from backend.services.analytics import analyze_allocation


class AllocationAnalyticsTests(unittest.TestCase):
    def test_counts_orthogonal_conflicts_and_utilization(self):
        rooms = [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}]
        placements = [
            {
                "room_id": 1, "row_number": 1, "seat_number": 1,
                "roll_number": "A100", "name": "A", "subject": "Math", "group_name": "G1",
            },
            {
                "room_id": 1, "row_number": 1, "seat_number": 2,
                "roll_number": "A101", "name": "B", "subject": "Math", "group_name": "G1",
            },
            {
                "room_id": 1, "row_number": 2, "seat_number": 1,
                "roll_number": "B200", "name": "C", "subject": "Math", "group_name": "G2",
            },
            {
                "room_id": 1, "row_number": 2, "seat_number": 2,
                "roll_number": "X300", "name": "D", "subject": "Science", "group_name": "G3",
            },
        ]

        result = analyze_allocation(rooms, placements)

        self.assertEqual(result["roll_conflicts"], 1)
        self.assertEqual(result["subject_adjacencies"], 2)
        self.assertEqual(result["group_adjacencies"], 1)
        self.assertEqual(result["rooms"][0]["utilization_percent"], 100)

    def test_counts_diagonal_roll_conflicts_separately(self):
        result = analyze_allocation(
            [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}],
            [
                {
                    "room_id": 1, "row_number": 1, "seat_number": 1,
                    "roll_number": "A100", "name": "A", "subject": "", "group_name": "",
                },
                {
                    "room_id": 1, "row_number": 2, "seat_number": 2,
                    "roll_number": "A101", "name": "B", "subject": "", "group_name": "",
                },
            ],
        )

        self.assertEqual(result["roll_conflicts"], 0)
        self.assertEqual(result["diagonal_roll_conflicts"], 1)
        self.assertEqual(result["all_roll_conflicts"], 1)
        self.assertEqual(len(result["diagonal_conflict_details"]), 1)

    def test_unused_room_capacity_is_included_in_utilization(self):
        result = analyze_allocation(
            [{"id": 1, "name": "Hall A", "rows": 2, "columns_count": 2}],
            [{
                "room_id": 1, "row_number": 1, "seat_number": 1,
                "roll_number": "A1", "name": "A", "subject": "", "group_name": "",
            }],
        )

        self.assertEqual(result["rooms"][0]["allocated"], 1)
        self.assertEqual(result["rooms"][0]["capacity"], 4)
        self.assertEqual(result["rooms"][0]["utilization_percent"], 25)


if __name__ == "__main__":
    unittest.main()
