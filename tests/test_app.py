import tempfile
import unittest
from pathlib import Path

from backend.app import create_app


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-key",
                "DATABASE": str(Path(self.temp_dir.name) / "test.sqlite"),
                "LOGIN_RATE_LIMIT": 3,
                "LOGIN_RATE_WINDOW": 60,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf_token(self):
        with self.client.session_transaction() as session:
            return session["_csrf_token"]

    def setup_admin(self):
        self.client.get("/setup")
        response = self.client.post(
            "/setup",
            data={
                "csrf_token": self.csrf_token(),
                "username": "administrator",
                "password": "a-strong-test-password",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.client.get("/login")
        response = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token(),
                "username": "administrator",
                "password": "a-strong-test-password",
            },
        )
        self.assertEqual(response.status_code, 302)

    def test_private_dashboard_redirects_to_first_time_setup(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/setup", response.headers["Location"])

    def test_post_without_csrf_token_is_rejected(self):
        self.client.get("/setup")
        response = self.client.post(
            "/setup",
            data={"username": "administrator", "password": "a-strong-test-password"},
        )
        self.assertEqual(response.status_code, 400)

    def test_add_student_form_saves_a_record(self):
        self.setup_admin()
        response = self.client.get("/students/new")
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            "/students/new",
            data={
                "csrf_token": self.csrf_token(),
                "roll_number": "A-001",
                "name": "Asha Student",
                "subject": "Mathematics",
                "group_name": "Grade 10-A",
            },
        )
        self.assertEqual(response.status_code, 302)
        listing = self.client.get("/students?q=A-001&subject=Mathematics&group_name=Grade+10-A")
        self.assertIn(b"Asha Student", listing.data)
        self.assertIn(b"Student directory", listing.data)

    def test_login_is_rate_limited_after_configured_failures(self):
        self.setup_admin()
        self.client.get("/")
        self.client.post("/logout", data={"csrf_token": self.csrf_token()})
        self.client.get("/login")
        for _ in range(3):
            response = self.client.post(
                "/login",
                data={
                    "csrf_token": self.csrf_token(),
                    "username": "administrator",
                    "password": "incorrect-password",
                },
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token(),
                "username": "administrator",
                "password": "a-strong-test-password",
            },
        )
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.assertLessEqual(int(response.headers["Retry-After"]), 60)

    def test_can_generate_and_view_seating_plan_and_pdf(self):
        self.setup_admin()
        self.client.get("/students")
        for roll_number, name, group_name in (
            ("101", "Asha", "12-A"),
            ("102", "Ravi", "12-A"),
            ("103", "Mina", "12-B"),
        ):
            response = self.client.post(
                "/students",
                data={
                    "csrf_token": self.csrf_token(),
                    "roll_number": roll_number,
                    "name": name,
                    "subject": "Mathematics",
                    "group_name": group_name,
                },
                follow_redirects=True,
            )
            self.assertEqual(response.status_code, 200)

        self.client.get("/rooms")
        response = self.client.post(
            "/rooms",
            data={
                "csrf_token": self.csrf_token(),
                "name": "Hall A",
                "rows": "2",
                "columns_count": "3",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)

        self.client.get("/seating")
        response = self.client.post(
            "/seating",
            data={
                "csrf_token": self.csrf_token(),
                "exam_name": "Mathematics",
                "exam_date": "2026-12-28",
            },
        )
        self.assertEqual(response.status_code, 302)
        run_url = response.headers["Location"]
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Total students", dashboard.data)
        self.assertIn(b"Available seats", dashboard.data)
        self.assertIn(b"room-utilization-chart", dashboard.data)
        self.assertIn(b"dashboard.css", dashboard.data)
        plan = self.client.get(run_url)
        self.assertEqual(plan.status_code, 200)
        self.assertIn(b"Hall A", plan.data)
        self.assertIn(b"Asha", plan.data)
        self.assertIn(b"Print chart", plan.data)
        self.assertIn(b"seating.css", plan.data)

        pdf = self.client.get(f"{run_url}/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b"%PDF"))

        analytics = self.client.get(f"/analytics?run_id={run_url.rsplit('/', 1)[-1]}")
        self.assertEqual(analytics.status_code, 200)
        self.assertIn(b"Room utilization", analytics.data)
        self.assertIn(b"Adjacent roll-number conflicts", analytics.data)

        search = self.client.get("/students?q=10&subject=Mathematics&group_name=12-A")
        self.assertIn(b"Asha", search.data)
        self.assertIn(b"Ravi", search.data)
        self.assertNotIn(b"Mina", search.data)
        self.assertNotIn(b"No students match", search.data)

        self.client.get("/settings")
        setting = self.client.post(
            "/settings",
            data={
                "csrf_token": self.csrf_token(),
                "institution_name": "Greenfield School",
            },
        )
        self.assertEqual(setting.status_code, 302)
        self.assertIn(b"Greenfield School", self.client.get("/settings").data)
        self.assertEqual(self.client.get(f"{run_url}/pdf").status_code, 200)

        generation_page = self.client.get("/seating")
        self.assertIn(b"Choose one hall", generation_page.data)
        self.assertIn(b"seating.css", generation_page.data)
        custom_plan = self.client.post(
            "/seating",
            data={
                "csrf_token": self.csrf_token(),
                "exam_name": "Mathematics - Hall A",
                "exam_date": "2026-12-29",
                "room_id": "1",
                "rows": "1",
                "columns_count": "3",
            },
        )
        self.assertEqual(custom_plan.status_code, 302)
        custom_chart = self.client.get(custom_plan.headers["Location"])
        self.assertIn(b"ROW 1", custom_chart.data)
        self.assertNotIn(b"ROW 2", custom_chart.data)
        self.assertIn(b"Roll conflict", custom_chart.data)
        self.assertIn(b"physical seat", custom_chart.data)
        self.assertIn(b"Roll conflict", custom_chart.data)
        self.assertIn(b"2 rows", self.client.get("/rooms").data)
        self.assertIn(b"Mathematics - Hall A", self.client.get("/plans").data)

        edit_student = self.client.post(
            "/students/1/edit",
            data={
                "csrf_token": self.csrf_token(),
                "roll_number": "201",
                "name": "Asha Updated",
                "subject": "Physics",
                "group_name": "12-B",
            },
        )
        self.assertEqual(edit_student.status_code, 302)
        edit_room = self.client.post(
            "/rooms/1/edit",
            data={
                "csrf_token": self.csrf_token(),
                "name": "Hall B",
                "rows": "1",
                "columns_count": "1",
            },
        )
        self.assertEqual(edit_room.status_code, 302)

        historical_plan = self.client.get(run_url)
        self.assertIn(b"Hall A", historical_plan.data)
        self.assertIn(b"Asha", historical_plan.data)
        self.assertNotIn(b"Asha Updated", historical_plan.data)
        historical_report = self.client.get("/reports")
        self.assertIn(b"101", historical_report.data)
        self.assertNotIn(b"201", historical_report.data)
        edited_search = self.client.get("/students?q=201")
        self.assertIn(b"Asha Updated", edited_search.data)

    def test_database_migration_adds_snapshots_to_existing_seats(self):
        database_path = Path(self.temp_dir.name) / "legacy.sqlite"
        import sqlite3

        database = sqlite3.connect(database_path)
        try:
            database.executescript(
                """
                CREATE TABLE students (
                    id INTEGER PRIMARY KEY,
                    roll_number TEXT NOT NULL,
                    name TEXT NOT NULL,
                    subject TEXT NOT NULL DEFAULT '',
                    group_name TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE rooms (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    rows INTEGER NOT NULL,
                    columns_count INTEGER NOT NULL
                );
                CREATE TABLE seating_runs (
                    id INTEGER PRIMARY KEY,
                    exam_name TEXT NOT NULL,
                    exam_date TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE seats (
                    id INTEGER PRIMARY KEY,
                    run_id INTEGER NOT NULL,
                    student_id INTEGER NOT NULL,
                    room_id INTEGER NOT NULL,
                    row_number INTEGER NOT NULL,
                    seat_number INTEGER NOT NULL,
                    UNIQUE (run_id, student_id),
                    UNIQUE (run_id, room_id, row_number, seat_number)
                );
                INSERT INTO students VALUES (1, 'A101', 'Asha', 'Math', '12-A');
                INSERT INTO rooms VALUES (1, 'Hall A', 2, 3);
                INSERT INTO seating_runs (id, exam_name, exam_date)
                    VALUES (1, 'Final', '2026-12-28');
                INSERT INTO seats (run_id, student_id, room_id, row_number, seat_number)
                    VALUES (1, 1, 1, 1, 1);
                """
            )
        finally:
            database.close()

        legacy_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "migration-test",
                "DATABASE": str(database_path),
            }
        )
        with legacy_app.app_context():
            from backend.db import get_db

            seat = get_db().execute("SELECT * FROM seats WHERE id = 1").fetchone()
            self.assertEqual(seat["student_roll_number"], "A101")
            self.assertEqual(seat["room_name"], "Hall A")
            self.assertEqual(seat["room_rows"], 2)


if __name__ == "__main__":
    unittest.main()
