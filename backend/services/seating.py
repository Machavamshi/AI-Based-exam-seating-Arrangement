import re
from difflib import SequenceMatcher

from backend.services.optimizer import optimize_room
from backend.services.room_assignment import build_training_examples, choose_room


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


def _seat_room_with_history(assigned_students, room, seat_history, student_conflicts):
    coordinates = [
        (row, seat)
        for row in range(1, room["rows"] + 1)
        for seat in range(1, room["columns_count"] + 1)
    ]
    coordinates.sort(key=lambda position: ((position[0] + position[1]) % 2, *position))
    fresh_positions = {
        student["id"]: [
            position
            for position in coordinates
            if (room["id"], position[0], position[1])
            not in seat_history.get(student["id"], {})
        ]
        for student in assigned_students
    }

    # Maximum bipartite matching ensures as many students as possible receive an
    # unvisited physical seat before any earlier seat is reused.
    student_by_id = {student["id"]: student for student in assigned_students}
    position_owner = {}

    def assign_fresh_position(start_student_id):
        pending_students = [start_student_id]
        seen_students = {start_student_id}
        seen_positions = set()
        parent_student_by_position = {}
        parent_position_by_student = {}
        pending_index = 0

        while pending_index < len(pending_students):
            student_id = pending_students[pending_index]
            pending_index += 1
            for position in fresh_positions[student_id]:
                if position in seen_positions:
                    continue
                seen_positions.add(position)
                parent_student_by_position[position] = student_id
                owner = position_owner.get(position)
                if owner is None:
                    while position is not None:
                        assigned_student = parent_student_by_position[position]
                        previous_position = parent_position_by_student.get(assigned_student)
                        position_owner[position] = assigned_student
                        position = previous_position
                    return True
                if owner not in seen_students:
                    seen_students.add(owner)
                    parent_position_by_student[owner] = position
                    pending_students.append(owner)
        return False

    ordered_students = sorted(
        assigned_students,
        key=lambda student: (
            len(fresh_positions[student["id"]]),
            -student_conflicts[student["id"]],
            student["roll_number"].casefold(),
        ),
    )
    for student in ordered_students:
        assign_fresh_position(student["id"])

    position_by_student = {
        student_id: position
        for position, student_id in position_owner.items()
    }
    seated = {
        position: student_by_id[student_id]
        for position, student_id in position_owner.items()
    }
    reused_student_ids = set()
    neighbor_offsets = ((-1, 0), (1, 0), (0, -1), (0, 1))

    students_requiring_reuse = sorted(
        (
            student
            for student in assigned_students
            if student["id"] not in position_by_student
        ),
        key=lambda student: (
            -student_conflicts[student["id"]],
            student["roll_number"].casefold(),
        ),
    )
    for student in students_requiring_reuse:
        candidates = []
        prior_positions = seat_history.get(student["id"], {})
        for row, seat in coordinates:
            if (row, seat) in seated:
                continue
            last_used_run = prior_positions.get((room["id"], row, seat))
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
                    last_used_run if last_used_run is not None else float("inf"),
                    conflict_count,
                    same_subject_count + same_group_count,
                    len(neighbors),
                    row,
                    seat,
                )
            )
        _, _, _, _, row, seat = min(candidates)
        position_by_student[student["id"]] = (row, seat)
        seated[(row, seat)] = student
        reused_student_ids.add(student["id"])

    def affected_edges(first_position, second_position):
        edges = set()
        for row, seat in (first_position, second_position):
            for row_delta, seat_delta in neighbor_offsets:
                neighbor_position = (row + row_delta, seat + seat_delta)
                if neighbor_position in seated:
                    edges.add(tuple(sorted(((row, seat), neighbor_position))))
        return edges

    def edge_score(edges, changes):
        score = [0, 0]
        for first_seat, second_seat in edges:
            first_student = changes.get(first_seat, seated.get(first_seat))
            second_student = changes.get(second_seat, seated.get(second_seat))
            if first_student is None or second_student is None:
                continue
            score[0] += rolls_conflict(
                first_student["roll_number"], second_student["roll_number"]
            )
            score[1] += bool(first_student["subject"]) and (
                first_student["subject"].casefold() == second_student["subject"].casefold()
            )
            score[1] += bool(first_student["group_name"]) and (
                first_student["group_name"].casefold() == second_student["group_name"].casefold()
            )
        return tuple(score)

    fresh_students = [
        student
        for student in assigned_students
        if student["id"] not in reused_student_ids
    ]
    for _ in range(2):
        improved = False
        for first_student in fresh_students:
            first_position = position_by_student[first_student["id"]]
            for candidate_position in coordinates:
                if candidate_position in seated:
                    continue
                if (
                    room["id"],
                    candidate_position[0],
                    candidate_position[1],
                ) in seat_history.get(first_student["id"], {}):
                    continue
                edges = affected_edges(first_position, candidate_position)
                if edge_score(
                    edges,
                    {first_position: None, candidate_position: first_student},
                ) < edge_score(edges, {}):
                    del seated[first_position]
                    seated[candidate_position] = first_student
                    position_by_student[first_student["id"]] = candidate_position
                    first_position = candidate_position
                    improved = True
                    break

        for first_index, first_student in enumerate(fresh_students):
            first_position = position_by_student[first_student["id"]]
            for second_index in range(first_index + 1, len(fresh_students)):
                second_student = fresh_students[second_index]
                second_position = position_by_student[second_student["id"]]
                first_history = seat_history.get(first_student["id"], {})
                second_history = seat_history.get(second_student["id"], {})
                if (
                    (room["id"], *second_position) in first_history
                    or (room["id"], *first_position) in second_history
                ):
                    continue
                edges = affected_edges(first_position, second_position)
                if edge_score(
                    edges,
                    {
                        first_position: seated[second_position],
                        second_position: seated[first_position],
                    },
                ) < edge_score(edges, {}):
                    seated[first_position], seated[second_position] = (
                        seated[second_position],
                        seated[first_position],
                    )
                    position_by_student[first_student["id"]] = second_position
                    position_by_student[second_student["id"]] = first_position
                    first_position = second_position
                    improved = True
        if not improved:
            break

    return [
        {
            "student_id": student["id"],
            "room_id": room["id"],
            "row_number": position_by_student[student["id"]][0],
            "seat_number": position_by_student[student["id"]][1],
            "reused": student["id"] in reused_student_ids,
        }
        for student in assigned_students
    ]


def generate_seats(
    students,
    rooms,
    seat_history=None,
    room_assignment_history=None,
):
    """Return placements while spreading students and minimizing adjacent conflicts."""
    seat_history = seat_history or {}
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
    room_conflict_loads = {room["id"]: 0 for room in rooms}
    has_seat_history = any(seat_history.get(student["id"]) for student in students)
    maximum_conflicts = max(len(students) - 1, 1)
    historical_examples = build_training_examples(
        room_assignment_history or [],
        rolls_conflict,
    )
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
        if has_seat_history:
            rooms_with_fresh_seats = [
                room
                for room in available
                if room_loads[room["id"]]
                < room["rows"] * room["columns_count"]
                - sum(
                    1
                    for room_id, row, seat in seat_history.get(student["id"], {})
                    if room_id == room["id"]
                    and row <= room["rows"]
                    and seat <= room["columns_count"]
                )
            ]
            if rooms_with_fresh_seats:
                available = rooms_with_fresh_seats
        room = choose_room(
            student_conflicts[student["id"]] / maximum_conflicts,
            available,
            room_loads,
            room_conflict_loads,
            sum(capacities),
            historical_examples,
        )
        room_students[room["id"]].append(student)
        room_loads[room["id"]] += 1
        room_conflict_loads[room["id"]] += (
            student_conflicts[student["id"]] / maximum_conflicts
        )

    placements = []
    room_by_id = {room["id"]: room for room in rooms}
    for room_id, assigned_students in room_students.items():
        room = room_by_id[room_id]
        optimized, optimizer_status = optimize_room(
            assigned_students,
            room,
            seat_history,
            rolls_conflict,
        )
        if optimized is not None:
            placements.extend(optimized)
            continue

        fallback_start = len(placements)
        if any(seat_history.get(student["id"]) for student in assigned_students):
            placements.extend(
                _seat_room_with_history(
                    assigned_students,
                    room,
                    seat_history,
                    student_conflicts,
                )
            )
            for placement in placements[fallback_start:]:
                placement["optimization_status"] = (
                    f"HEURISTIC_FALLBACK:{optimizer_status}"
                )
            continue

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
                    "reused": False,
                    "optimization_status": (
                        f"HEURISTIC_FALLBACK:{optimizer_status}"
                    ),
                }
            )

    return placements
