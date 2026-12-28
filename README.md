# ExamSeat — AI-Based Exam Seating Arrangement System

ExamSeat is a Flask and SQLite application for managing examination candidates and rooms, generating conflict-aware seat allocations, and printing room-wise seating charts.

## Features

- One-time administrator account setup, password hashing, session sign-in, and CSRF validation.
- Manual student entry and atomic `.xlsx` import.
- Room management using row and seat-per-row dimensions.
- Automatic seat allocation that balances room utilization and prioritizes separating consecutive or highly similar roll numbers from orthogonally adjacent seats. Repeating a subject or group beside a student is used as a secondary preference.
- Saved examination plans, room seating charts, student-wise allocation reports, and printable PDF plans.
- Capacity and duplicate-seat validation backed by database constraints.

The allocator is a deterministic constraint-aware heuristic, not a generative AI model or a formal guarantee that every possible conflict can be eliminated. It reports when total room capacity is insufficient.

## Requirements and startup

Python 3.10 or newer is recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SEATING_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python app.py
```

Open `http://127.0.0.1:5000`. On first use, create the administrator account. The SQLite database is created at `instance/seating.db`. Set a stable `SEATING_SECRET_KEY` for any deployment; without it the app uses a random key for local development and sessions will expire when the process restarts. Do not expose Flask's development server to the public internet.

## Excel import

Upload an `.xlsx` workbook from **Students**. The first worksheet's first row must contain `Roll Number` and `Name` columns. Optional columns are `Subject` and `Group` (also recognized: `Roll`, `Roll No`, `Student Name`, `Class`, `Section`, and `Stream`). Duplicate roll numbers or invalid rows cancel the entire import.

## Run tests

```powershell
python -m unittest discover -s tests -v
```
