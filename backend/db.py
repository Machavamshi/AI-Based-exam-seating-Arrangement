import sqlite3
from pathlib import Path

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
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
    student_id INTEGER NOT NULL REFERENCES students(id),
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    row_number INTEGER NOT NULL,
    seat_number INTEGER NOT NULL,
    UNIQUE (run_id, student_id),
    UNIQUE (run_id, room_id, row_number, seat_number)
);
"""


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
    finally:
        database.close()
