import unittest
from io import BytesIO

from openpyxl import Workbook

from backend.services.excel_service import read_students
from backend.services.pdf_service import create_seating_pdf


class ServiceTests(unittest.TestCase):
    def make_workbook(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        for row in rows:
            sheet.append(row)
        data = BytesIO()
        workbook.save(data)
        return data.getvalue()

    def test_excel_import_reads_required_and_optional_fields(self):
        data = self.make_workbook(
            [
                ["Roll Number", "Name", "Subject", "Group"],
                ["A101", "Asha", "Physics", "12-A"],
            ]
        )
        self.assertEqual(read_students(data), [("A101", "Asha", "Physics", "12-A")])

    def test_excel_import_rejects_duplicate_rolls(self):
        data = self.make_workbook(
            [["Roll", "Name"], ["A101", "Asha"], ["A101", "Ravi"]]
        )
        with self.assertRaisesRegex(ValueError, "Duplicate roll number"):
            read_students(data)

    def test_excel_import_rejects_invalid_workbook(self):
        with self.assertRaisesRegex(ValueError, "not a valid .xlsx"):
            read_students(b"not an Excel workbook")

    def test_pdf_generation_returns_pdf_bytes_and_escapes_user_text(self):
        pdf = create_seating_pdf(
            "Math & Science",
            "2026-12-28",
            [{"id": 1, "name": "Hall A", "rows": 1, "columns_count": 1}],
            [
                {
                    "room_id": 1,
                    "row_number": 1,
                    "seat_number": 1,
                    "roll_number": "A1",
                    "name": "<Student>",
                }
            ],
        )
        self.assertTrue(pdf.read().startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
