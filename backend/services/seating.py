import re
from difflib import SequenceMatcher


def _roll_parts(value):
    match = re.fullmatch(r"(.*?)(\d+)", value.strip())
    if match:
        return match.group(1).casefold(), int(match.group(2))
    return None


def rolls_conflict(first, second):
    first_value = first.strip().casefold()
    second_value = second.strip().casefold()
    if first_value == second_value:
        return True

    first_parts = _roll_parts(first_value)
    second_parts = _roll_parts(second_value)
    if first_parts and second_parts and first_parts[0] == second_parts[0]:
        return abs(first_parts[1] - second_parts[1]) <= 1

    return (
        min(len(first_value), len(second_value)) >= 4
        and SequenceMatcher(None, first_value, second_value).ratio() >= 0.9
    )


def generate_seats(students, rooms):
    """Return placements while spreading students and minimizing adjacent conflicts."""
    capacities = [
        room["rows"] * room["columns_count"]
        for room in rooms
    ]
    if not students:
        raise ValueError("Add at least one student before generating a seating plan.")
    if not rooms:
        raise ValueError("Add at least one examination room before generating a plan.")
    if sum(capacities) < len(students):
        raise ValueError(
            "Room capacity is insufficient: "
            f"{len(students)} students need seats, but only {sum(capacities)} are available."
        )

    # Spread the highest-conflict students first across rooms with the lowest fill ratio.
    student_conflicts = {}
    for student in students:
        student_conflicts[student["id"]] = sum(
            1
            for other in students
            if other["id"] != student["id"]
            and rolls_conflict(student["roll_number"], other["roll_number"])
        )

    room_students = {room["id"]: [] for room in rooms}
    room_loads = {room["id"]: 0 for room in rooms}
    ordered_students = sorted(
        students,
        key=lambda student: (
            -student_conflicts[student["id"]],
            student["roll_number"].casefold(),
        ),
    )
    for student in ordered_students:
        available = [
            room
            for room, capacity in zip(rooms, capacities)
            if room_loads[room["id"]] < capacity
        ]
        room = min(
            available,
            key=lambda candidate: (
                room_loads[candidate["id"]]
                / (candidate["rows"] * candidate["columns_count"]),
                candidate["name"].casefold(),
            ),
        )
        room_students[room["id"]].append(student)
        room_loads[room["id"]] += 1

    placements = []
    room_by_id = {room["id"]: room for room in rooms}
    for room_id, assigned_students in room_students.items():
        room = room_by_id[room_id]
        seated = {}
        neighbor_offsets = ((-1, 0), (1, 0), (0, -1), (0, 1))

        for student in sorted(
            assigned_students,
            key=lambda item: (
                -student_conflicts[item["id"]],
                item["roll_number"].casefold(),
            ),
        ):
            candidates = []
            for row in range(1, room["rows"] + 1):
                for seat in range(1, room["columns_count"] + 1):
                    if (row, seat) in seated:
                        continue
                    neighbors = [
                        seated[(row + row_delta, seat + seat_delta)]
                        for row_delta, seat_delta in neighbor_offsets
                        if (row + row_delta, seat + seat_delta) in seated
                    ]
                    conflict_count = sum(
                        rolls_conflict(student["roll_number"], neighbor["roll_number"])
                        for neighbor in neighbors
                    )
                    same_subject_count = sum(
                        bool(student["subject"])
                        and student["subject"].casefold() == neighbor["subject"].casefold()
                        for neighbor in neighbors
                    )
                    same_group_count = sum(
                        bool(student["group_name"])
                        and student["group_name"].casefold() == neighbor["group_name"].casefold()
                        for neighbor in neighbors
                    )
                    candidates.append(
                        (
                            conflict_count,
                            same_subject_count + same_group_count,
                            len(neighbors),
                            row,
                            seat,
                        )
                    )

            _, _, _, row, seat = min(candidates)
            seated[(row, seat)] = student
            placements.append(
                {
                    "student_id": student["id"],
                    "room_id": room_id,
                    "row_number": row,
                    "seat_number": seat,
                }
            )

    return placements
