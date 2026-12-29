import random
from functools import lru_cache

from sklearn.ensemble import RandomForestClassifier


def _synthetic_training_data():
    random_source = random.Random(20261229)
    features = []
    labels = []
    for _ in range(4000):
        conflict_ratio = random_source.random()
        candidates = []
        for _ in range(random_source.randint(2, 5)):
            candidate = [
                conflict_ratio,
                random_source.random(),
                random_source.random(),
                random_source.uniform(0.05, 0.8),
            ]
            candidates.append(candidate)
        costs = [
            fill_ratio + 0.65 * conflict_ratio * room_conflict_ratio
            + 0.05 * (1 - capacity_share)
            for _, fill_ratio, room_conflict_ratio, capacity_share in candidates
        ]
        preferred = min(range(len(candidates)), key=costs.__getitem__)
        for index, candidate in enumerate(candidates):
            features.append(candidate)
            labels.append(int(index == preferred))
    return features, labels


@lru_cache(maxsize=1)
def _synthetic_room_assignment_model():
    features, labels = _synthetic_training_data()
    model = RandomForestClassifier(
        n_estimators=48,
        max_depth=8,
        min_samples_leaf=2,
        random_state=20261229,
        n_jobs=1,
    )
    model.fit(features, labels)
    return model


@lru_cache(maxsize=8)
def _room_assignment_model(historical_examples):
    features, labels = _synthetic_training_data()
    if not historical_examples:
        return _synthetic_room_assignment_model()
    history_features, history_labels = zip(*historical_examples)
    model = RandomForestClassifier(
        n_estimators=48,
        max_depth=8,
        min_samples_leaf=2,
        random_state=20261229,
        n_jobs=1,
    )
    model.fit(
        features + list(history_features),
        labels + list(history_labels),
        sample_weight=[1.0] * len(features) + [4.0] * len(history_features),
    )
    return model


def build_training_examples(historical_assignments, rolls_conflict):
    runs = {}
    for assignment in historical_assignments:
        if not assignment["student_roll_number"] or not assignment["room_name"]:
            continue
        rows = assignment["room_rows"]
        columns = assignment["room_columns_count"]
        if not rows or not columns:
            continue
        run = runs.setdefault(assignment["run_id"], {"students": {}, "rooms": {}})
        room_key = (
            ("id", assignment["room_id"])
            if assignment["room_id"] is not None
            else ("snapshot", assignment["room_name"], rows, columns)
        )
        run["rooms"][room_key] = {
            "rows": rows,
            "columns_count": columns,
        }
        student_key = assignment["student_id"]
        if student_key is None:
            student_key = (
                assignment["student_roll_number"],
                assignment["student_name"],
            )
        run["students"][student_key] = {
            "roll_number": assignment["student_roll_number"],
            "room_key": room_key,
        }

    examples = []
    for run in runs.values():
        students = list(run["students"].values())
        rooms = run["rooms"]
        if not students or not rooms:
            continue
        conflict_ratios = {}
        maximum_conflicts = max(len(students) - 1, 1)
        for index, student in enumerate(students):
            conflict_ratios[index] = sum(
                rolls_conflict(student["roll_number"], other["roll_number"])
                for other_index, other in enumerate(students)
                if index != other_index
            ) / maximum_conflicts

        room_loads = {room_key: 0 for room_key in rooms}
        room_conflict_loads = {room_key: 0.0 for room_key in rooms}
        for index, student in enumerate(students):
            room_loads[student["room_key"]] += 1
            room_conflict_loads[student["room_key"]] += conflict_ratios[index]
        total_capacity = sum(
            room["rows"] * room["columns_count"] for room in rooms.values()
        )

        for index, student in enumerate(students):
            for room_key, room in rooms.items():
                capacity = room["rows"] * room["columns_count"]
                features = (
                    conflict_ratios[index],
                    room_loads[room_key] / capacity,
                    room_conflict_loads[room_key] / max(room_loads[room_key], 1),
                    capacity / total_capacity,
                )
                examples.append((features, int(student["room_key"] == room_key)))
    return tuple(examples)


def choose_room(
    student_conflict_ratio,
    candidate_rooms,
    room_loads,
    room_conflict_loads,
    total_capacity,
    historical_examples=(),
):
    features = []
    for room in candidate_rooms:
        capacity = room["rows"] * room["columns_count"]
        load = room_loads[room["id"]]
        features.append(
            [
                student_conflict_ratio,
                load / capacity,
                room_conflict_loads[room["id"]] / max(load, 1),
                capacity / total_capacity,
            ]
        )

    model = (
        _room_assignment_model(historical_examples)
        if historical_examples
        else _synthetic_room_assignment_model()
    )
    probabilities = model.predict_proba(features)[:, 1]
    return min(
        zip(probabilities, candidate_rooms),
        key=lambda item: (-item[0], item[1]["name"].casefold()),
    )[1]
