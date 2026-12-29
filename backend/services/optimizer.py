from collections import defaultdict

from ortools.sat.python import cp_model

SOLVER_TIME_LIMIT_SECONDS = 2.0
MAX_ASSIGNMENT_VARIABLES = 1_000_000


def _and(model, literals, name):
    result = model.NewBoolVar(name)
    model.AddBoolAnd(literals).OnlyEnforceIf(result)
    model.AddBoolOr([literal.Not() for literal in literals]).OnlyEnforceIf(result.Not())
    return result


def _or(model, literals, name):
    result = model.NewBoolVar(name)
    model.AddBoolOr(literals).OnlyEnforceIf(result)
    model.AddBoolAnd([literal.Not() for literal in literals]).OnlyEnforceIf(result.Not())
    return result


def _equals(model, first, second, name):
    result = model.NewBoolVar(name)
    model.Add(first == second).OnlyEnforceIf(result)
    model.Add(first != second).OnlyEnforceIf(result.Not())
    return result


def _distance_is_one(model, distance, maximum, name):
    result = model.NewBoolVar(name)
    if maximum < 1:
        model.Add(result == 0)
    else:
        model.Add(distance == 1).OnlyEnforceIf(result)
        model.Add(distance != 1).OnlyEnforceIf(result.Not())
    return result


def _roll_adjacencies(model, first, second, room, name):
    row_limit = room["rows"] - 1
    column_limit = room["columns_count"] - 1
    row_difference = model.NewIntVar(0, row_limit, f"{name}_row_distance")
    column_difference = model.NewIntVar(0, column_limit, f"{name}_column_distance")
    model.AddAbsEquality(row_difference, first[0] - second[0])
    model.AddAbsEquality(column_difference, first[1] - second[1])

    same_row = _equals(model, first[0], second[0], f"{name}_same_row")
    same_column = _equals(model, first[1], second[1], f"{name}_same_column")
    row_step = _distance_is_one(
        model, row_difference, row_limit, f"{name}_row_step"
    )
    column_step = _distance_is_one(
        model, column_difference, column_limit, f"{name}_column_step"
    )
    orthogonal = _or(
        model,
        [
            _and(model, [same_row, column_step], f"{name}_horizontal"),
            _and(model, [same_column, row_step], f"{name}_vertical"),
        ],
        f"{name}_orthogonal",
    )
    diagonal = _and(
        model, [row_step, column_step], f"{name}_diagonal"
    )
    return orthogonal, diagonal


def _category_groups(students, field):
    groups = defaultdict(list)
    for index, student in enumerate(students):
        value = (student[field] or "").strip().casefold()
        if value:
            groups[value].append(index)
    return [members for members in groups.values() if len(members) > 1]


def optimize_room(assigned_students, room, seat_history, rolls_conflict):
    """Optimize one pre-balanced room, returning placements and solver status."""
    coordinates = [
        (row, seat)
        for row in range(1, room["rows"] + 1)
        for seat in range(1, room["columns_count"] + 1)
    ]
    student_count = len(assigned_students)
    if not student_count:
        return [], "OPTIMAL"
    if student_count * len(coordinates) > MAX_ASSIGNMENT_VARIABLES:
        return None, "MODEL_LIMIT"

    model = cp_model.CpModel()
    assignment = [
        [
            model.NewBoolVar(f"student_{student_index}_seat_{position}")
            for position in range(len(coordinates))
        ]
        for student_index in range(student_count)
    ]
    for student_variables in assignment:
        model.AddExactlyOne(student_variables)
    for position in range(len(coordinates)):
        model.AddAtMostOne(
            assignment[student_index][position]
            for student_index in range(student_count)
        )

    student_coordinates = []
    for student_variables in assignment:
        row = model.NewIntVar(1, room["rows"], f"student_{len(student_coordinates)}_row")
        seat = model.NewIntVar(
            1, room["columns_count"], f"student_{len(student_coordinates)}_seat"
        )
        model.Add(
            row
            == sum(
                coordinates[position][0] * student_variables[position]
                for position in range(len(coordinates))
            )
        )
        model.Add(
            seat
            == sum(
                coordinates[position][1] * student_variables[position]
                for position in range(len(coordinates))
            )
        )
        student_coordinates.append((row, seat))

    orthogonal_edges = []
    diagonal_edges = []
    position_by_coordinate = {
        coordinate: position for position, coordinate in enumerate(coordinates)
    }
    for row, seat in coordinates:
        position = position_by_coordinate[(row, seat)]
        for neighbor in ((row, seat + 1), (row + 1, seat)):
            if neighbor in position_by_coordinate:
                orthogonal_edges.append((position, position_by_coordinate[neighbor]))
        for neighbor in ((row + 1, seat - 1), (row + 1, seat + 1)):
            if neighbor in position_by_coordinate:
                diagonal_edges.append((position, position_by_coordinate[neighbor]))

    roll_pairs = [
        (first, second)
        for first in range(student_count)
        for second in range(first + 1, student_count)
        if rolls_conflict(
            assigned_students[first]["roll_number"],
            assigned_students[second]["roll_number"],
        )
    ]
    orthogonal_roll_terms = []
    diagonal_roll_terms = []
    for first, second in roll_pairs:
        orthogonal, diagonal = _roll_adjacencies(
            model,
            student_coordinates[first],
            student_coordinates[second],
            room,
            f"roll_{first}_{second}",
        )
        orthogonal_roll_terms.append(orthogonal)
        diagonal_roll_terms.append(diagonal)

    categories = {
        field: _category_groups(assigned_students, field)
        for field in ("subject", "group_name")
    }
    category_terms = {"subject": [], "group_name": []}
    for field, groups in categories.items():
        for category_index, members in enumerate(groups):
            at_position = []
            for position in range(len(coordinates)):
                category_present = model.NewBoolVar(
                    f"{field}_{category_index}_at_{position}"
                )
                model.Add(
                    sum(assignment[student_index][position] for student_index in members)
                    == category_present
                )
                at_position.append(category_present)
            for first, second in orthogonal_edges:
                category_terms[field].append(
                    _and(
                        model,
                        [at_position[first], at_position[second]],
                        f"{field}_{category_index}_edge_{first}_{second}",
                    )
                )

    history_terms = []
    most_recent_run = 0
    for student_index, student in enumerate(assigned_students):
        previous_positions = seat_history.get(student["id"], {})
        for position, (row, seat) in enumerate(coordinates):
            last_used_run = previous_positions.get((room["id"], row, seat))
            if last_used_run is None:
                continue
            last_used_run = max(0, int(last_used_run))
            most_recent_run = max(most_recent_run, last_used_run)
            history_terms.append((assignment[student_index][position], last_used_run))

    max_group_cost = min(
        len(orthogonal_edges),
        sum(len(members) * (len(members) - 1) // 2 for members in categories["group_name"]),
    )
    max_subject_cost = min(
        len(orthogonal_edges),
        sum(len(members) * (len(members) - 1) // 2 for members in categories["subject"]),
    )
    subject_weight = max_group_cost + 1
    max_social_cost = max_subject_cost * subject_weight + max_group_cost
    diagonal_weight = max_social_cost + 1
    max_diagonal_cost = min(len(diagonal_edges), len(roll_pairs)) * diagonal_weight
    orthogonal_weight = max_diagonal_cost + max_social_cost + 1
    max_roll_cost = (
        min(len(orthogonal_edges), len(roll_pairs)) * orthogonal_weight
        + max_diagonal_cost
        + max_social_cost
    )
    repeat_weight = max_roll_cost + student_count * most_recent_run + 1

    objective = [
        repeat_weight + last_used_run
        for _, last_used_run in history_terms
    ]
    objective_terms = [
        variable * weight
        for (variable, _), weight in zip(history_terms, objective)
    ]
    objective_terms.extend(
        variable * subject_weight
        for variable in category_terms["subject"]
    )
    objective_terms.extend(category_terms["group_name"])
    objective_terms.extend(variable * diagonal_weight for variable in diagonal_roll_terms)
    objective_terms.extend(variable * orthogonal_weight for variable in orthogonal_roll_terms)
    model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = SOLVER_TIME_LIMIT_SECONDS
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status = solver.Solve(model)
    status_name = solver.StatusName(status)
    if status == cp_model.UNKNOWN:
        return None, status_name
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError(f"OR-Tools could not solve a valid room layout: {status_name}.")

    placements = []
    for student_index, student in enumerate(assigned_students):
        selected_position = next(
            position
            for position, variable in enumerate(assignment[student_index])
            if solver.Value(variable)
        )
        row, seat = coordinates[selected_position]
        previous_positions = seat_history.get(student["id"], {})
        placements.append(
            {
                "student_id": student["id"],
                "room_id": room["id"],
                "row_number": row,
                "seat_number": seat,
                "reused": (room["id"], row, seat) in previous_positions,
                "optimization_status": status_name,
            }
        )
    return placements, status_name
