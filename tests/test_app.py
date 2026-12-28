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

    def test_can_generate_and_view_seating_plan_and_pdf(self):
        self.setup_admin()
        self.client.get("/students")
        for roll_number, name in (("101", "Asha"), ("102", "Ravi"), ("103", "Mina")):
            response = self.client.post(
                "/students",
                data={
                    "csrf_token": self.csrf_token(),
                    "roll_number": roll_number,
                    "name": name,
                    "subject": "Mathematics",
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
        plan = self.client.get(run_url)
        self.assertEqual(plan.status_code, 200)
        self.assertIn(b"Hall A", plan.data)
        self.assertIn(b"Asha", plan.data)

        pdf = self.client.get(f"{run_url}/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
