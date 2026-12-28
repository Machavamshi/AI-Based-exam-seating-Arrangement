from io import BytesIO
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


HEADER_ALIASES = {
    "roll_number": {"roll", "roll no", "roll number", "roll_number", "admission number"},
    "name": {"name", "student name", "full name"},
    "subject": {"subject", "exam", "paper"},
    "group_name": {"group", "class", "section", "stream"},
}


def read_students(upload):
    try:
        workbook = load_workbook(BytesIO(upload), read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException) as error:
        raise ValueError("The uploaded file is not a valid .xlsx workbook.") from error
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if not header_row:
            raise ValueError("The Excel workbook is empty.")

        headers = {
            str(value).strip().casefold(): index
            for index, value in enumerate(header_row)
            if value is not None
        }
        columns = {}
        for field, aliases in HEADER_ALIASES.items():
            match = next((headers[alias] for alias in aliases if alias in headers), None)
            if match is not None:
                columns[field] = match
        if "roll_number" not in columns or "name" not in columns:
            raise ValueError(
                "The first row must include roll number and name columns. "
                "Subject and group columns are optional."
            )

        students = []
        seen_rolls = set()
        for line_number, row in enumerate(rows, start=2):
            if not any(value is not None and str(value).strip() for value in row):
                continue
            student = {
                field: str(row[index]).strip() if index < len(row) and row[index] is not None else ""
                for field, index in columns.items()
            }
            if not student["roll_number"] or not student["name"]:
                raise ValueError(f"Row {line_number} is missing a roll number or name.")
            normalized_roll = student["roll_number"].casefold()
            if normalized_roll in seen_rolls:
                raise ValueError(f"Duplicate roll number {student['roll_number']} in the workbook.")
            seen_rolls.add(normalized_roll)
            students.append(
                (
                    student["roll_number"],
                    student["name"],
                    student.get("subject", ""),
                    student.get("group_name", ""),
                )
            )
        if not students:
            raise ValueError("The workbook contains no student rows.")
        return students
    finally:
        workbook.close()
