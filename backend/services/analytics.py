from backend.services.seating import rolls_conflict


def analyze_allocation(rooms, placements):
    """Summarize room utilization and roll conflicts by orthogonal/diagonal adjacency."""
    room_by_id = {room["id"]: room for room in rooms}
    room_results = {
        room["id"]: {
            "room_id": room["id"],
            "room_name": room["name"],
            "capacity": room["rows"] * room["columns_count"],
            "allocated": 0,
            "utilization_percent": 0,
            "roll_conflicts": 0,
            "diagonal_roll_conflicts": 0,
            "subject_adjacencies": 0,
            "group_adjacencies": 0,
        }
        for room in rooms
    }
    seat_map = {}
    for student in placements:
        room_id = student["room_id"]
        if room_id not in room_by_id:
            continue
        seat = (room_id, student["row_number"], student["seat_number"])
        seat_map[seat] = student
        room_results[room_id]["allocated"] += 1

    conflict_details = []
    diagonal_conflict_details = []
    for (room_id, row_number, seat_number), student in seat_map.items():
        for neighbor_seat in (
            (room_id, row_number + 1, seat_number),
            (room_id, row_number, seat_number + 1),
        ):
            neighbor = seat_map.get(neighbor_seat)
            if neighbor is None:
                continue
            result = room_results[room_id]
            has_roll_conflict = rolls_conflict(
                student["roll_number"], neighbor["roll_number"]
            )
            same_subject = bool(student["subject"]) and (
                student["subject"].casefold() == neighbor["subject"].casefold()
            )
            same_group = bool(student["group_name"]) and (
                student["group_name"].casefold() == neighbor["group_name"].casefold()
            )
            result["roll_conflicts"] += has_roll_conflict
            result["subject_adjacencies"] += same_subject
            result["group_adjacencies"] += same_group
            if has_roll_conflict:
                conflict_details.append(
                    {
                        "room_name": result["room_name"],
                        "room_id": room_id,
                        "first_roll": student["roll_number"],
                        "first_name": student["name"],
                        "first_row": row_number,
                        "first_seat": seat_number,
                        "second_roll": neighbor["roll_number"],
                        "second_name": neighbor["name"],
                        "second_row": neighbor["row_number"],
                        "second_seat": neighbor["seat_number"],
                    }
                )
        for neighbor_seat in (
            (room_id, row_number + 1, seat_number - 1),
            (room_id, row_number + 1, seat_number + 1),
        ):
            neighbor = seat_map.get(neighbor_seat)
            if neighbor is None or not rolls_conflict(
                student["roll_number"], neighbor["roll_number"]
            ):
                continue
            result = room_results[room_id]
            result["diagonal_roll_conflicts"] += 1
            diagonal_conflict_details.append(
                {
                    "room_name": result["room_name"],
                    "room_id": room_id,
                    "first_roll": student["roll_number"],
                    "first_name": student["name"],
                    "first_row": row_number,
                    "first_seat": seat_number,
                    "second_roll": neighbor["roll_number"],
                    "second_name": neighbor["name"],
                    "second_row": neighbor["row_number"],
                    "second_seat": neighbor["seat_number"],
                }
            )

    for result in room_results.values():
        if result["capacity"]:
            result["utilization_percent"] = round(
                result["allocated"] / result["capacity"] * 100, 1
            )

    return {
        "rooms": list(room_results.values()),
        "total_allocated": sum(room["allocated"] for room in room_results.values()),
        "total_capacity": sum(room["capacity"] for room in room_results.values()),
        "roll_conflicts": len(conflict_details),
        "diagonal_roll_conflicts": len(diagonal_conflict_details),
        "all_roll_conflicts": len(conflict_details) + len(diagonal_conflict_details),
        "subject_adjacencies": sum(
            room["subject_adjacencies"] for room in room_results.values()
        ),
        "group_adjacencies": sum(
            room["group_adjacencies"] for room in room_results.values()
        ),
        "conflict_details": conflict_details,
        "diagonal_conflict_details": diagonal_conflict_details,
    }
