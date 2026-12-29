import secrets
import sqlite3
import time
from datetime import date
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from backend.db import get_db
from backend.services.analytics import analyze_allocation
from backend.services.excel_service import read_students
from backend.services.pdf_service import create_seating_pdf
from backend.services.seating import generate_seats

bp = Blueprint("main", __name__)


def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def _integer_field(name, minimum=1, maximum=100):
    try:
        value = int(request.form.get(name, ""))
    except ValueError:
        raise ValueError(f"{name.replace('_', ' ').capitalize()} must be a whole number.")
    if not minimum <= value <= maximum:
        raise ValueError(
            f"{name.replace('_', ' ').capitalize()} must be between {minimum} and {maximum}."
        )
    return value


def _optional_integer_field(name, minimum=1, maximum=100):
    value = request.form.get(name, "").strip()
    return _integer_field(name, minimum, maximum) if value else None


@bp.before_app_request
def enforce_login_and_csrf():
    if request.endpoint is None or request.endpoint == "static":
        return
    if request.method == "POST":
        token = request.form.get("csrf_token", "")
        session_token = session.get("_csrf_token", "")
        if not token or not session_token or not secrets.compare_digest(token, session_token):
            abort(400, description="The form expired or was invalid. Reload the page and try again.")
    if request.endpoint not in {"main.login", "main.setup"} and not session.get("admin_id"):
        return redirect(url_for("main.setup"))
    if session.get("admin_id"):
        g.admin_id = session["admin_id"]


@bp.after_app_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if session.get("admin_id"):
        return redirect(url_for("main.dashboard"))
    database = get_db()
    if database.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        return redirect(url_for("main.login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) < 3 or len(username) > 80:
            flash("Username must be between 3 and 80 characters.", "error")
        elif len(password) < 10:
            flash("Choose a password with at least 10 characters.", "error")
        else:
            try:
                database.execute(
                    "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                database.commit()
            except sqlite3.IntegrityError:
                flash("That username is already in use.", "error")
            else:
                flash("Administrator created. Sign in to continue.", "success")
                return redirect(url_for("main.login"))
    return render_template("setup.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("main.dashboard"))
    database = get_db()
    if not database.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        return redirect(url_for("main.setup"))
    if request.method == "POST":
        database.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        remote_address = request.remote_addr or "unknown"
        database.execute(
            "DELETE FROM login_attempts WHERE window_start < ?",
            (now - current_app.config["LOGIN_RATE_WINDOW"],),
        )
        attempt = database.execute(
            "SELECT attempts, window_start FROM login_attempts WHERE remote_address = ?",
            (remote_address,),
        ).fetchone()
        limit = current_app.config["LOGIN_RATE_LIMIT"]
        window_seconds = current_app.config["LOGIN_RATE_WINDOW"]
        if attempt and now < attempt["window_start"] + window_seconds and attempt["attempts"] >= limit:
            retry_after = attempt["window_start"] + window_seconds - now
            database.commit()
            flash("Too many failed sign-in attempts. Try again later.", "error")
            response = make_response(render_template("login.html"), 429)
            response.headers["Retry-After"] = str(retry_after)
            return response

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = database.execute(
            "SELECT id, password_hash FROM admins WHERE username = ?", (username,)
        ).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            database.execute(
                "DELETE FROM login_attempts WHERE remote_address = ?", (remote_address,)
            )
            database.commit()
            session.clear()
            session["admin_id"] = admin["id"]
            return redirect(url_for("main.dashboard"))
        if not attempt or now >= attempt["window_start"] + window_seconds:
            attempts = 1
            window_start = now
        else:
            attempts = attempt["attempts"] + 1
            window_start = attempt["window_start"]
        database.execute(
            """
            INSERT INTO login_attempts (remote_address, attempts, window_start)
            VALUES (?, ?, ?)
            ON CONFLICT(remote_address) DO UPDATE SET
                attempts = excluded.attempts,
                window_start = excluded.window_start
            """,
            (remote_address, attempts, window_start),
        )
        database.commit()
        flash("Incorrect username or password.", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("main.login"))


@bp.route("/")
def dashboard():
    database = get_db()
    student_count = database.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    room_rows = database.execute(
        "SELECT id, name, rows, columns_count FROM rooms ORDER BY name"
    ).fetchall()
    room_capacity = sum(room["rows"] * room["columns_count"] for room in room_rows)
    latest_run = database.execute(
        "SELECT id, exam_name, exam_date, created_at FROM seating_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    allocated_count = 0
    latest_analytics = None
    if latest_run:
        run, run_rooms, placements = _run_data(latest_run["id"])
        allocated_count = len(placements)
        latest_analytics = analyze_allocation(run_rooms, placements)
    available_capacity = (
        latest_analytics["total_capacity"] if latest_analytics else room_capacity
    )
    available_seats = max(0, available_capacity - allocated_count)
    return render_template(
        "dashboard.html",
        student_count=student_count,
        room_count=len(room_rows),
        room_capacity=room_capacity,
        latest_run=latest_run,
        allocated_count=allocated_count,
        available_seats=available_seats,
        latest_analytics=latest_analytics,
    )


@bp.route("/students", methods=["GET", "POST"])
def students():
    database = get_db()
    if request.method == "POST":
        roll_number = request.form.get("roll_number", "").strip()
        name = request.form.get("name", "").strip()
        subject = request.form.get("subject", "").strip()
        group_name = request.form.get("group_name", "").strip()
        if (
            not roll_number
            or not name
            or len(roll_number) > 80
            or len(name) > 120
            or len(subject) > 120
            or len(group_name) > 120
        ):
            flash(
                "Roll number and name are required; roll number must be at most 80 "
                "characters and other fields at most 120.",
                "error",
            )
        else:
            try:
                database.execute(
                    "INSERT INTO students (roll_number, name, subject, group_name) "
                    "VALUES (?, ?, ?, ?)",
                    (roll_number, name, subject, group_name),
                )
                database.commit()
            except sqlite3.IntegrityError:
                flash("That roll number already exists.", "error")
            else:
                flash("Student added.", "success")
                return redirect(url_for("main.students"))
    search = request.args.get("q", "").strip()[:100]
    subject_filter = request.args.get("subject", "").strip()[:120]
    group_filter = request.args.get("group_name", "").strip()[:120]
    query = "SELECT * FROM students WHERE 1 = 1"
    parameters = []
    if search:
        pattern = f"%{search}%"
        query += " AND (roll_number LIKE ? COLLATE NOCASE OR name LIKE ? COLLATE NOCASE)"
        parameters.extend((pattern, pattern))
    if subject_filter:
        query += " AND subject = ?"
        parameters.append(subject_filter)
    if group_filter:
        query += " AND group_name = ?"
        parameters.append(group_filter)
    entries = database.execute(query + " ORDER BY roll_number", parameters).fetchall()
    subjects = database.execute(
        "SELECT DISTINCT subject FROM students WHERE subject != '' ORDER BY subject"
    ).fetchall()
    groups = database.execute(
        "SELECT DISTINCT group_name FROM students WHERE group_name != '' ORDER BY group_name"
    ).fetchall()
    return render_template(
        "students.html",
        students=entries,
        search=search,
        subject_filter=subject_filter,
        group_filter=group_filter,
        subjects=subjects,
        groups=groups,
    )


@bp.route("/students/new", methods=["GET", "POST"])
def add_student():
    if request.method == "POST":
        values = {
            "roll_number": request.form.get("roll_number", "").strip(),
            "name": request.form.get("name", "").strip(),
            "subject": request.form.get("subject", "").strip(),
            "group_name": request.form.get("group_name", "").strip(),
        }
        if (
            not values["roll_number"]
            or not values["name"]
            or len(values["roll_number"]) > 80
            or len(values["name"]) > 120
            or len(values["subject"]) > 120
            or len(values["group_name"]) > 120
        ):
            flash("Enter a roll number and name; values must fit the stated field limits.", "error")
        else:
            database = get_db()
            try:
                database.execute(
                    "INSERT INTO students (roll_number, name, subject, group_name) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        values["roll_number"],
                        values["name"],
                        values["subject"],
                        values["group_name"],
                    ),
                )
                database.commit()
            except sqlite3.IntegrityError:
                flash("That roll number already exists.", "error")
            else:
                flash("Student added.", "success")
                return redirect(url_for("main.students"))
        return render_template("student_form.html", student=None, form_data=values)
    return render_template("student_form.html", student=None, form_data=None)


@bp.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
def edit_student(student_id):
    database = get_db()
    student = database.execute(
        "SELECT * FROM students WHERE id = ?", (student_id,)
    ).fetchone()
    if student is None:
        abort(404)
    if request.method == "POST":
        roll_number = request.form.get("roll_number", "").strip()
        name = request.form.get("name", "").strip()
        subject = request.form.get("subject", "").strip()
        group_name = request.form.get("group_name", "").strip()
        if not roll_number or not name or len(roll_number) > 80 or len(name) > 120:
            flash("Roll number and name are required (80 and 120 characters maximum).", "error")
        elif len(subject) > 120 or len(group_name) > 120:
            flash("Subject and group must be 120 characters or fewer.", "error")
        else:
            try:
                database.execute(
                    """
                    UPDATE students
                    SET roll_number = ?, name = ?, subject = ?, group_name = ?
                    WHERE id = ?
                    """,
                    (roll_number, name, subject, group_name, student_id),
                )
                database.commit()
            except sqlite3.IntegrityError:
                flash("That roll number already exists.", "error")
            else:
                flash("Student updated. Saved seating plans remain unchanged.", "success")
                return redirect(url_for("main.students"))
    return render_template(
        "student_form.html",
        student=student,
        form_data=request.form if request.method == "POST" else None,
    )


@bp.route("/students/import", methods=["POST"])
def import_students():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        flash("Choose an .xlsx workbook to import.", "error")
        return redirect(url_for("main.students"))
    if not upload.filename.casefold().endswith(".xlsx"):
        flash("Only .xlsx workbooks are supported.", "error")
        return redirect(url_for("main.students"))
    try:
        student_rows = read_students(upload.read())
        database = get_db()
        database.executemany(
            "INSERT INTO students (roll_number, name, subject, group_name) VALUES (?, ?, ?, ?)",
            student_rows,
        )
        database.commit()
    except ValueError as error:
        flash(str(error), "error")
    except sqlite3.IntegrityError:
        get_db().rollback()
        flash("Import cancelled: a roll number already exists in the workbook or database.", "error")
    else:
        flash(f"Imported {len(student_rows)} students.", "success")
    return redirect(url_for("main.students"))


@bp.route("/students/<int:student_id>/delete", methods=["POST"])
def delete_student(student_id):
    database = get_db()
    has_saved_plan = database.execute(
        "SELECT 1 FROM seats WHERE student_id = ? LIMIT 1", (student_id,)
    ).fetchone()
    cursor = database.execute("DELETE FROM students WHERE id = ?", (student_id,))
    if cursor.rowcount == 0:
        abort(404)
    database.commit()
    if has_saved_plan:
        flash("Student deleted. Saved seating plans retain the recorded student details.", "success")
    else:
        flash("Student deleted.", "success")
    return redirect(url_for("main.students"))


@bp.route("/rooms", methods=["GET", "POST"])
def rooms():
    database = get_db()
    availability_date = (
        request.args.get("date")
        or request.form.get("availability_date")
        or date.today().isoformat()
    )
    try:
        availability_date = date.fromisoformat(availability_date).isoformat()
    except ValueError:
        flash("Choose a valid date to check room availability.", "error")
        availability_date = date.today().isoformat()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            row_count = _integer_field("rows")
            column_count = _integer_field("columns_count")
            if not name or len(name) > 80:
                raise ValueError("Room name is required and must be at most 80 characters.")
            database.execute(
                "INSERT INTO rooms (name, rows, columns_count) VALUES (?, ?, ?)",
                (name, row_count, column_count),
            )
            database.commit()
        except ValueError as error:
            flash(str(error), "error")
        except sqlite3.IntegrityError:
            flash("A room with that name already exists.", "error")
        else:
            flash("Room added.", "success")
            return redirect(url_for("main.rooms", date=availability_date))
    entries = database.execute("SELECT * FROM rooms ORDER BY name").fetchall()
    scheduled_rooms = database.execute(
        """
        SELECT DISTINCT seats.room_id, seating_runs.id AS run_id,
                        seating_runs.exam_name, seating_runs.exam_date
        FROM seats
        JOIN seating_runs ON seating_runs.id = seats.run_id
        WHERE seating_runs.exam_date = ?
        ORDER BY seats.room_id, seating_runs.id
        """,
        (availability_date,),
    ).fetchall()
    bookings_by_room = {}
    for booking in scheduled_rooms:
        bookings_by_room.setdefault(booking["room_id"], []).append(
            {
                "run_id": booking["run_id"],
                "exam_name": booking["exam_name"],
                "exam_date": booking["exam_date"],
            }
        )
    rooms_with_availability = []
    for entry in entries:
        room = dict(entry)
        room["bookings"] = bookings_by_room.get(room["id"], [])
        room["is_available"] = not room["bookings"]
        rooms_with_availability.append(room)
    return render_template(
        "rooms.html",
        rooms=rooms_with_availability,
        availability_date=availability_date,
    )


@bp.route("/rooms/<int:room_id>/edit", methods=["GET", "POST"])
def edit_room(room_id):
    database = get_db()
    room = database.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room is None:
        abort(404)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            row_count = _integer_field("rows")
            column_count = _integer_field("columns_count")
            if not name or len(name) > 80:
                raise ValueError("Room name is required and must be at most 80 characters.")
            database.execute(
                "UPDATE rooms SET name = ?, rows = ?, columns_count = ? WHERE id = ?",
                (name, row_count, column_count, room_id),
            )
            database.commit()
        except ValueError as error:
            flash(str(error), "error")
        except sqlite3.IntegrityError:
            flash("A room with that name already exists.", "error")
        else:
            flash("Room updated. Saved seating plans remain unchanged.", "success")
            return redirect(url_for("main.rooms"))
    return render_template(
        "room_edit.html",
        room=room,
        form_data=request.form if request.method == "POST" else None,
    )


@bp.route("/rooms/<int:room_id>/delete", methods=["POST"])
def delete_room(room_id):
    database = get_db()
    has_saved_plan = database.execute(
        "SELECT 1 FROM seats WHERE room_id = ? LIMIT 1", (room_id,)
    ).fetchone()
    cursor = database.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
    if cursor.rowcount == 0:
        abort(404)
    database.commit()
    if has_saved_plan:
        flash("Room deleted. Saved seating plans retain the recorded room details.", "success")
    else:
        flash("Room deleted.", "success")
    return redirect(url_for("main.rooms"))


@bp.route("/seating", methods=["GET", "POST"])
def seating():
    database = get_db()
    if request.method == "POST":
        exam_name = request.form.get("exam_name", "").strip()
        exam_date = request.form.get("exam_date", "").strip()
        selected_room_id = request.form.get("room_id", "all").strip()
        try:
            try:
                parsed_date = date.fromisoformat(exam_date)
            except ValueError as error:
                raise ValueError("Enter a valid examination date.") from error
            if not exam_name or len(exam_name) > 120:
                raise ValueError("Examination name is required and must be at most 120 characters.")
            if selected_room_id == "all":
                plan_rooms = [
                    dict(room)
                    for room in database.execute(
                        "SELECT id, name, rows, columns_count FROM rooms ORDER BY name"
                    ).fetchall()
                ]
                if (
                    request.form.get("rows", "").strip()
                    or request.form.get("columns_count", "").strip()
                ):
                    raise ValueError("Choose one examination hall to set a custom grid.")
            else:
                try:
                    room_id = int(selected_room_id)
                except ValueError as error:
                    raise ValueError("Choose a valid examination hall.") from error
                selected_room = database.execute(
                    "SELECT id, name, rows, columns_count FROM rooms WHERE id = ?",
                    (room_id,),
                ).fetchone()
                if selected_room is None:
                    raise ValueError("The selected examination hall no longer exists.")
                selected_room = dict(selected_room)
                row_count = _optional_integer_field("rows")
                column_count = _optional_integer_field("columns_count")
                if (row_count is None) != (column_count is None):
                    raise ValueError("Enter both rows and seats per row, or leave both unchanged.")
                if row_count is not None:
                    selected_room["rows"] = row_count
                    selected_room["columns_count"] = column_count
                plan_rooms = [selected_room]
            booked_room_ids = {
                row["room_id"]
                for row in database.execute(
                    """
                    SELECT DISTINCT seats.room_id
                    FROM seats
                    JOIN seating_runs ON seating_runs.id = seats.run_id
                    WHERE seating_runs.exam_date = ?
                    """,
                    (parsed_date.isoformat(),),
                ).fetchall()
            }
            booked_room_names = [
                room["name"] for room in plan_rooms if room["id"] in booked_room_ids
            ]
            if booked_room_names:
                raise ValueError(
                    "These rooms are already booked for "
                    f"{parsed_date.isoformat()}: {', '.join(booked_room_names)}."
                )
        except ValueError as error:
            flash(str(error), "error")
        else:
            student_rows = database.execute(
                "SELECT id, roll_number, name, subject, group_name FROM students"
            ).fetchall()
            prior_seats = database.execute(
                """
                SELECT student_id, room_id, row_number, seat_number, MAX(run_id) AS last_used_run
                FROM seats
                GROUP BY student_id, room_id, row_number, seat_number
                """
            ).fetchall()
            room_assignment_history = database.execute(
                """
                SELECT s.run_id, s.student_id, s.student_roll_number,
                       s.student_name, s.room_id,
                       COALESCE(s.room_name, r.name) AS room_name,
                       COALESCE(s.room_rows, r.rows) AS room_rows,
                       COALESCE(s.room_columns_count, r.columns_count) AS room_columns_count
                FROM seats s
                LEFT JOIN rooms r ON r.id = s.room_id
                ORDER BY s.run_id, s.id
                """
            ).fetchall()
            seat_history = {}
            for prior_seat in prior_seats:
                seat_history.setdefault(prior_seat["student_id"], {})[
                    (
                        prior_seat["room_id"],
                        prior_seat["row_number"],
                        prior_seat["seat_number"],
                    )
                ] = prior_seat["last_used_run"]
            try:
                placements = generate_seats(
                    student_rows,
                    plan_rooms,
                    seat_history,
                    room_assignment_history,
                )
            except ValueError as error:
                flash(str(error), "error")
            else:
                try:
                    cursor = database.execute(
                        "INSERT INTO seating_runs (exam_name, exam_date) VALUES (?, ?)",
                        (exam_name, parsed_date.isoformat()),
                    )
                    run_id = cursor.lastrowid
                    students_by_id = {
                        student["id"]: student for student in student_rows
                    }
                    rooms_by_id = {room["id"]: room for room in plan_rooms}
                    database.executemany(
                        "INSERT INTO seats "
                        "(run_id, student_id, room_id, row_number, seat_number, "
                        "student_roll_number, student_name, student_subject, student_group, "
                        "room_name, room_rows, room_columns_count) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            (
                                run_id,
                                item["student_id"],
                                item["room_id"],
                                item["row_number"],
                                item["seat_number"],
                                students_by_id[item["student_id"]]["roll_number"],
                                students_by_id[item["student_id"]]["name"],
                                students_by_id[item["student_id"]]["subject"],
                                students_by_id[item["student_id"]]["group_name"],
                                rooms_by_id[item["room_id"]]["name"],
                                rooms_by_id[item["room_id"]]["rows"],
                                rooms_by_id[item["room_id"]]["columns_count"],
                            )
                            for item in placements
                        ],
                    )
                    database.commit()
                except sqlite3.Error:
                    database.rollback()
                    current_app.logger.exception("Could not save generated seating plan")
                    flash("The seating plan could not be saved. Check the application log.", "error")
                else:
                    reused_count = sum(item["reused"] for item in placements)
                    fallback_count = sum(
                        item["optimization_status"].startswith("HEURISTIC_FALLBACK:")
                        for item in placements
                    )
                    feasible_count = sum(
                        item["optimization_status"] == "FEASIBLE"
                        for item in placements
                    )
                    warnings = []
                    if reused_count:
                        warnings.append(
                            f"{reused_count} student(s) reused a previously used seat."
                        )
                    if fallback_count:
                        warnings.append(
                            f"The heuristic allocator was used for {fallback_count} "
                            "student(s) because the optimizer reached its time or model limit."
                        )
                    elif feasible_count:
                        warnings.append(
                            "A feasible optimized arrangement was found, but optimality "
                            "was not proven within the time limit."
                        )
                    if warnings:
                        flash("Seating plan generated. " + " ".join(warnings), "warning")
                    else:
                        flash("Seating plan generated. All students received a new physical seat.", "success")
                    return redirect(url_for("main.view_run", run_id=run_id))

    rooms = database.execute(
        "SELECT id, name, rows, columns_count FROM rooms ORDER BY name"
    ).fetchall()
    exam_names = database.execute(
        "SELECT DISTINCT exam_name FROM seating_runs ORDER BY exam_name"
    ).fetchall()
    return render_template(
        "seating.html",
        rooms=rooms,
        exam_names=exam_names,
        today=date.today().isoformat(),
    )


@bp.route("/plans")
def plans():
    runs = get_db().execute(
        "SELECT id, exam_name, exam_date, created_at FROM seating_runs ORDER BY id DESC"
    ).fetchall()
    return render_template("plans.html", runs=runs)


def _run_data(run_id):
    database = get_db()
    run = database.execute(
        "SELECT * FROM seating_runs WHERE id = ?", (run_id,)
    ).fetchone()
    if run is None:
        abort(404)
    rooms = [
        dict(room)
        for room in database.execute(
            """
            SELECT room_id AS id, room_name AS name, room_rows AS rows,
                   room_columns_count AS columns_count
            FROM seats
            WHERE run_id = ?
            GROUP BY room_id, room_name, room_rows, room_columns_count
            ORDER BY room_name
            """,
            (run_id,),
        ).fetchall()
    ]
    room_ids_by_snapshot = {}
    for index, room in enumerate(rooms):
        if room["id"] is None:
            room["id"] = -(index + 1)
        room_ids_by_snapshot[
            (room["name"], room["rows"], room["columns_count"])
        ] = room["id"]
    placements = [
        dict(placement)
        for placement in database.execute(
            """
            SELECT s.room_id, COALESCE(s.room_name, r.name) AS room_name,
                   COALESCE(s.room_rows, r.rows) AS room_rows,
                   COALESCE(s.room_columns_count, r.columns_count) AS room_columns_count,
                   s.row_number, s.seat_number,
                   COALESCE(s.student_roll_number, st.roll_number) AS roll_number,
                   COALESCE(s.student_name, st.name) AS name,
                   COALESCE(s.student_subject, st.subject) AS subject,
                   COALESCE(s.student_group, st.group_name) AS group_name
            FROM seats s
            LEFT JOIN students st ON st.id = s.student_id
            LEFT JOIN rooms r ON r.id = s.room_id
            WHERE s.run_id = ?
            ORDER BY s.room_id, s.row_number, s.seat_number
            """,
            (run_id,),
        ).fetchall()
    ]
    for placement in placements:
        if placement["room_id"] is None:
            snapshot = (
                placement["room_name"],
                placement["room_rows"],
                placement["room_columns_count"],
            )
            placement["room_id"] = room_ids_by_snapshot[snapshot]
    return run, rooms, placements


@bp.route("/runs/<int:run_id>")
def view_run(run_id):
    run, rooms_in_run, placements = _run_data(run_id)
    allocation = analyze_allocation(rooms_in_run, placements)
    conflict_seats = set()
    seat_map = {}
    room_stats = {}
    for room in rooms_in_run:
        room_stats[room["id"]] = {
            "capacity": room["rows"] * room["columns_count"],
            "occupied": 0,
        }
    for placement in placements:
        key = (placement["room_id"], placement["row_number"], placement["seat_number"])
        seat_map[key] = placement
        room_stats[placement["room_id"]]["occupied"] += 1
    for conflict in allocation["conflict_details"]:
        conflict_seats.add((conflict["room_id"], conflict["first_row"], conflict["first_seat"]))
        conflict_seats.add((conflict["room_id"], conflict["second_row"], conflict["second_seat"]))
    diagonal_conflict_seats = set()
    for conflict in allocation["diagonal_conflict_details"]:
        positions = (
            (conflict["room_id"], conflict["first_row"], conflict["first_seat"]),
            (conflict["room_id"], conflict["second_row"], conflict["second_seat"]),
        )
        conflict_seats.update(positions)
        diagonal_conflict_seats.update(positions)
    for room in room_stats.values():
        room["vacant"] = room["capacity"] - room["occupied"]
    return render_template(
        "run.html",
        run=run,
        rooms=rooms_in_run,
        placements=placements,
        conflict_seats=conflict_seats,
        diagonal_conflict_seats=diagonal_conflict_seats,
        conflict_count=allocation["all_roll_conflicts"],
        orthogonal_conflict_count=allocation["roll_conflicts"],
        diagonal_conflict_count=allocation["diagonal_roll_conflicts"],
        seat_map=seat_map,
        room_stats=room_stats,
    )


@bp.route("/runs/<int:run_id>/pdf")
def download_pdf(run_id):
    run, rooms_in_run, placements = _run_data(run_id)
    institution_name = get_db().execute(
        "SELECT setting_value FROM app_settings WHERE setting_key = 'institution_name'"
    ).fetchone()
    pdf = create_seating_pdf(
        run["exam_name"],
        run["exam_date"],
        rooms_in_run,
        placements,
        institution_name["setting_value"] if institution_name else "",
    )
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"seating-plan-{run_id}.pdf",
    )


@bp.route("/analytics")
def analytics():
    database = get_db()
    runs = database.execute(
        "SELECT id, exam_name, exam_date, created_at FROM seating_runs ORDER BY id DESC"
    ).fetchall()
    selected_id = request.args.get("run_id", type=int)
    if selected_id is None and runs:
        selected_id = runs[0]["id"]
    run = None
    report = None
    if selected_id is not None:
        run = database.execute(
            "SELECT * FROM seating_runs WHERE id = ?", (selected_id,)
        ).fetchone()
        if run is None:
            abort(404)
        _, run_rooms, placements = _run_data(selected_id)
        report = analyze_allocation(run_rooms, placements)
    return render_template(
        "analytics.html",
        runs=runs,
        selected_id=selected_id,
        run=run,
        report=report,
    )


@bp.route("/reports")
def reports():
    database = get_db()
    runs = database.execute(
        "SELECT id, exam_name, exam_date, created_at FROM seating_runs ORDER BY id DESC"
    ).fetchall()
    selected_id = request.args.get("run_id", type=int)
    if selected_id is None and runs:
        selected_id = runs[0]["id"]
    report_rows = []
    if selected_id is not None:
        selected = database.execute(
            "SELECT id FROM seating_runs WHERE id = ?", (selected_id,)
        ).fetchone()
        if selected is None:
            abort(404)
        report_rows = database.execute(
            """
            SELECT COALESCE(s.student_roll_number, st.roll_number) AS roll_number,
                   COALESCE(s.student_name, st.name) AS name,
                   COALESCE(s.student_subject, st.subject) AS subject,
                   COALESCE(s.room_name, r.name) AS room_name,
                   s.row_number, s.seat_number
            FROM seats s
            LEFT JOIN students st ON st.id = s.student_id
            LEFT JOIN rooms r ON r.id = s.room_id
            WHERE s.run_id = ?
            ORDER BY COALESCE(s.student_roll_number, st.roll_number)
            """,
            (selected_id,),
        ).fetchall()
    return render_template(
        "reports.html",
        runs=runs,
        selected_id=selected_id,
        report_rows=report_rows,
    )


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    database = get_db()
    if request.method == "POST":
        institution_name = request.form.get("institution_name", "").strip()
        if len(institution_name) > 120:
            flash("School or institution name must be at most 120 characters.", "error")
        else:
            database.execute(
                """
                INSERT INTO app_settings (setting_key, setting_value)
                VALUES ('institution_name', ?)
                ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value
                """,
                (institution_name,),
            )
            database.commit()
            flash("Application settings saved.", "success")
            return redirect(url_for("main.settings"))
    institution_name = database.execute(
        "SELECT setting_value FROM app_settings WHERE setting_key = 'institution_name'"
    ).fetchone()
    return render_template(
        "settings.html",
        institution_name=institution_name["setting_value"] if institution_name else "",
    )


@bp.route("/admins", methods=["GET", "POST"])
def admins():
    database = get_db()
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) < 3 or len(username) > 80:
            flash("Username must be between 3 and 80 characters.", "error")
        elif len(password) < 10:
            flash("Choose a password with at least 10 characters.", "error")
        else:
            try:
                database.execute(
                    "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                database.commit()
            except sqlite3.IntegrityError:
                flash("That username is already in use.", "error")
            else:
                flash("Administrator account created. They can now sign in.", "success")
                return redirect(url_for("main.admins"))

    account_rows = database.execute(
        "SELECT id, username FROM admins ORDER BY username"
    ).fetchall()
    return render_template("admins.html", admins=account_rows)


@bp.app_context_processor
def inject_template_values():
    current_admin = session.get("admin_id")
    admin = None
    if current_admin:
        admin = get_db().execute(
            "SELECT username FROM admins WHERE id = ?", (current_admin,)
        ).fetchone()
    return {
        "csrf_token": csrf_token,
        "current_admin": current_admin,
        "current_admin_name": admin["username"] if admin else "Administrator",
    }
