# ExamSeat — AI-Based Exam Seating Arrangement System

ExamSeat is a Flask and SQLite application for managing examination candidates and rooms, generating conflict-aware seat allocations, and printing room-wise seating charts.

## Features

- One-time administrator account setup, password hashing, session sign-in, and CSRF validation.
- Additional administrator accounts can be created only by signed-in administrators; all accounts currently have full workspace access.
- Login attempt throttling by client IP (five failed attempts per 15-minute window by default).
- Manual student entry, roll/name search, editing, deletion, and atomic `.xlsx` import; saved plans retain snapshots when a student is deleted.
- Room management using row and seat-per-row dimensions, including editing and deletion; saved plans retain room snapshots after deletion.
- Date-based room availability, with full-day booking checks against saved seating plans.
- Responsive administrator dashboard with live counts, a room-utilization chart, student subject/group filters, and institution settings.
- Hall-selectable seating generation with optional per-plan row/column overrides, occupied/vacant seat maps, conflict highlighting, saved plans, browser printing, reports, and printable PDF output.
- Automatic seat allocation that balances room utilization and uses OR-Tools CP-SAT to avoid repeat seats when possible, then minimize orthogonal roll conflicts, diagonal conflicts, and same-subject/group neighbors.
- Saved examination plans, room seating charts, student-wise allocation reports, printable PDF plans, and analytics for orthogonal and diagonal roll conflicts.
- Capacity and duplicate-seat validation backed by database constraints.

Room assignment is balanced heuristically across halls; CP-SAT optimizes seat placement independently within each assigned room, so the overall plan is not guaranteed to be globally optimal. The solver has a two-second limit per room. If the model exceeds one million student-seat assignment variables or the solver cannot find a feasible result in time, that room uses the deterministic heuristic and the application reports the fallback. The objective first avoids reusing prior physical seats, then prioritizes orthogonal roll conflicts, diagonal roll conflicts, same-subject neighbors, and same-group neighbors. Later plans warn if a seat must be reused. Room bookings apply to the entire examination date because the application does not track time slots; a room already used by a saved plan cannot be booked again on that date. Machine learning and generative-AI integrations are not included. Saved plans retain student and room details from generation time, so later edits do not rewrite historical reports.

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
