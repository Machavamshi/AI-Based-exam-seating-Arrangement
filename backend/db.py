import sqlite3
from pathlib import Path

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (
    remote_address TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    window_start INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS app_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY,
    roll_number TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    rows INTEGER NOT NULL CHECK (rows > 0),
    columns_count INTEGER NOT NULL CHECK (columns_count > 0)
);
CREATE TABLE IF NOT EXISTS seating_runs (
    id INTEGER PRIMARY KEY,
    exam_name TEXT NOT NULL,
    exam_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS seats (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES seating_runs(id),
    student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
    room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,
    row_number INTEGER NOT NULL,
    seat_number INTEGER NOT NULL,
    student_roll_number TEXT,
    student_name TEXT,
    student_subject TEXT,
    student_group TEXT,
    room_name TEXT,
    room_rows INTEGER,
    room_columns_count INTEGER,
    UNIQUE (run_id, student_id),
    UNIQUE (run_id, room_id, row_number, seat_number)
);
"""


SEAT_SNAPSHOT_COLUMNS = {
    "student_roll_number": "TEXT",
    "student_name": "TEXT",
    "student_subject": "TEXT",
    "student_group": "TEXT",
    "room_name": "TEXT",
    "room_rows": "INTEGER",
    "room_columns_count": "INTEGER",
}


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    database = g.pop("db", None)
    if database is not None:
        database.close()


def init_db(app):
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    database = sqlite3.connect(app.config["DATABASE"])
    try:
        database.execute("PRAGMA foreign_keys = ON")
        database.executescript(SCHEMA)
        existing_columns = {
            row[1]
            for row in database.execute("PRAGMA table_info(seats)").fetchall()
        }
        for column, column_type in SEAT_SNAPSHOT_COLUMNS.items():
            if column not in existing_columns:
                database.execute(f"ALTER TABLE seats ADD COLUMN {column} {column_type}")
        database.execute(
            """
            UPDATE seats
            SET student_roll_number = COALESCE(
                    student_roll_number,
                    (SELECT roll_number FROM students WHERE students.id = seats.student_id)
                ),
                student_name = COALESCE(
                    student_name,
                    (SELECT name FROM students WHERE students.id = seats.student_id)
                ),
                student_subject = COALESCE(
                    student_subject,
                    (SELECT subject FROM students WHERE students.id = seats.student_id)
                ),
                student_group = COALESCE(
                    student_group,
                    (SELECT group_name FROM students WHERE students.id = seats.student_id)
                ),
                room_name = COALESCE(
                    room_name,
                    (SELECT name FROM rooms WHERE rooms.id = seats.room_id)
                ),
                room_rows = COALESCE(
                    room_rows,
                    (SELECT rows FROM rooms WHERE rooms.id = seats.room_id)
                ),
                room_columns_count = COALESCE(
                    room_columns_count,
                    (SELECT columns_count FROM rooms WHERE rooms.id = seats.room_id)
                )
            WHERE student_roll_number IS NULL
               OR student_name IS NULL
               OR student_subject IS NULL
               OR student_group IS NULL
               OR room_name IS NULL
               OR room_rows IS NULL
               OR room_columns_count IS NULL
            """
        )
        student_column = next(
            column
            for column in database.execute("PRAGMA table_info(seats)").fetchall()
            if column[1] == "student_id"
        )
        student_foreign_key = next(
            (
                foreign_key
                for foreign_key in database.execute(
                    "PRAGMA foreign_key_list(seats)"
                ).fetchall()
                if foreign_key[3] == "student_id"
            ),
            None,
        )
        room_column = next(
            column
            for column in database.execute("PRAGMA table_info(seats)").fetchall()
            if column[1] == "room_id"
        )
        room_foreign_key = next(
            (
                foreign_key
                for foreign_key in database.execute(
                    "PRAGMA foreign_key_list(seats)"
                ).fetchall()
                if foreign_key[3] == "room_id"
            ),
            None,
        )
        if (
            student_column[3]
            or student_foreign_key is None
            or student_foreign_key[6].upper() != "SET NULL"
            or room_column[3]
            or room_foreign_key is None
            or room_foreign_key[6].upper() != "SET NULL"
        ):
            database.execute(
                """
                CREATE TABLE seats_new (
                    id INTEGER PRIMARY KEY,
                    run_id INTEGER NOT NULL REFERENCES seating_runs(id),
                    student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
                    room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,
                    row_number INTEGER NOT NULL,
                    seat_number INTEGER NOT NULL,
                    student_roll_number TEXT,
                    student_name TEXT,
                    student_subject TEXT,
                    student_group TEXT,
                    room_name TEXT,
                    room_rows INTEGER,
                    room_columns_count INTEGER,
                    UNIQUE (run_id, student_id),
                    UNIQUE (run_id, room_id, row_number, seat_number)
                )
                """
            )
            database.execute(
                """
                INSERT INTO seats_new (
                    id, run_id, student_id, room_id, row_number, seat_number,
                    student_roll_number, student_name, student_subject, student_group,
                    room_name, room_rows, room_columns_count
                )
                SELECT
                    id, run_id, student_id, room_id, row_number, seat_number,
                    student_roll_number, student_name, student_subject, student_group,
                    room_name, room_rows, room_columns_count
                FROM seats
                """
            )
            database.execute("DROP TABLE seats")
            database.execute("ALTER TABLE seats_new RENAME TO seats")
        database.commit()
    finally:
        database.close()
