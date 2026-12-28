# ExamSeat — AI-Based Exam Seating Arrangement System

ExamSeat is a Flask and SQLite application for managing examination candidates and rooms, generating conflict-aware seat allocations, and printing room-wise seating charts.

## Features

- One-time administrator account setup, password hashing, session sign-in, and CSRF validation.
- Login attempt throttling by client IP (five failed attempts per 15-minute window by default).
- Manual student entry, roll/name search, editing, and atomic `.xlsx` import.
- Room management using row and seat-per-row dimensions, including editing.
- Responsive administrator dashboard with live counts, a room-utilization chart, student subject/group filters, and institution settings.
- Hall-selectable seating generation with optional per-plan row/column overrides, occupied/vacant seat maps, conflict highlighting, saved plans, browser printing, reports, and printable PDF output.
- Automatic seat allocation that balances room utilization and prioritizes separating consecutive or highly similar roll numbers from orthogonally adjacent seats. Repeating a subject or group beside a student is used as a secondary preference.
- Saved examination plans, room seating charts, student-wise allocation reports, printable PDF plans, and allocation analytics.
- Capacity and duplicate-seat validation backed by database constraints.

The allocator is a deterministic, greedy, constraint-aware heuristic. It is not a machine-learning model, generative AI, or a formal optimizer, and it does not guarantee a globally optimal arrangement. Conflict analytics count only left/right/up/down neighbors (not diagonals); subject and group neighbor counts are informative preferences. For later exams, a maximum matching avoids each student's prior physical hall/row/seat positions when possible. If all options are exhausted, the plan reuses that student's least-recently-used seat and displays a warning. The generator reports when total room capacity is insufficient. Saved plans retain student and room details from generation time, so later edits do not rewrite historical reports.

The responsive frontend is served by Flask/Jinja and custom CSS, with Bootstrap 5, Bootstrap Icons, Inter, and Chart.js loaded from public CDNs. The main workflows still work without the dashboard chart; CDN assets require an internet connection.

## Requirements and startup

Python 3.10 or newer is recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SEATING_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python app.py
```

Open `http://127.0.0.1:5000`. On first use, create the administrator account. The SQLite database defaults to `instance/seating.db`. Set a stable `SEATING_SECRET_KEY` for any deployment; without it the app uses a random key for local development and sessions will expire when the process restarts. Do not expose Flask's development server to the public internet.

## Deployment

Run behind a production WSGI server, not Flask's built-in development server. The application factory is `backend.app:create_app()`. For example, on a Linux host install Gunicorn and run:

```sh
python -m pip install gunicorn
gunicorn --bind 0.0.0.0:${PORT:-8000} 'backend.app:create_app()'
```

Configure a persistent `SEATING_SECRET_KEY`, set `SEATING_COOKIE_SECURE=1` when HTTPS is enabled, and point `SEATING_DATABASE` at a persistent writable disk path (for example, `/var/data/seating.db` on a mounted volume). Login throttling uses the direct client address (`request.remote_addr`); behind a reverse proxy, configure trusted client-address handling at the server boundary rather than trusting arbitrary forwarded headers. SQLite data on an ephemeral application filesystem will not survive redeployments. Back up the database and restrict access to the deployed administrator account. The project does not currently include provider-specific deployment manifests or automated database backups.

## Excel import

Upload an `.xlsx` workbook from **Students**. The first worksheet's first row must contain `Roll Number` and `Name` columns. Optional columns are `Subject` and `Group` (also recognized: `Roll`, `Roll No`, `Student Name`, `Class`, `Section`, and `Stream`). Duplicate roll numbers or invalid rows cancel the entire import.

## Run tests

```powershell
python -m unittest discover -s tests -v
```
