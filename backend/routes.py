import secrets
import sqlite3
from datetime import date
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from backend.db import get_db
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
    database = get_db()
    if not database.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        return redirect(url_for("main.setup"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = database.execute(
            "SELECT id, password_hash FROM admins WHERE username = ?", (username,)
        ).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            return redirect(url_for("main.dashboard"))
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
    if latest_run:
        allocated_count = database.execute(
            "SELECT COUNT(*) FROM seats WHERE run_id = ?", (latest_run["id"],)
        ).fetchone()[0]
    return render_template(
        "dashboard.html",
        student_count=student_count,
        room_count=len(room_rows),
        room_capacity=room_capacity,
        latest_run=latest_run,
        allocated_count=allocated_count,
    )


@bp.route("/students", methods=["GET", "POST"])
def students():
    database = get_db()
    if request.method == "POST":
        roll_number = request.form.get("roll_number", "").strip()
        name = request.form.get("name", "").strip()
        subject = request.form.get("subject", "").strip()
        group_name = request.form.get("group_name", "").strip()
        if not roll_number or not name:
            flash("Roll number and student name are required.", "error")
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
    entries = database.execute("SELECT * FROM students ORDER BY roll_number").fetchall()
    return render_template("students.html", students=entries)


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
    try:
        cursor = database.execute("DELETE FROM students WHERE id = ?", (student_id,))
        if cursor.rowcount == 0:
            abort(404)
        database.commit()
    except sqlite3.IntegrityError:
        database.rollback()
        flash("This student is part of a saved seating plan and cannot be deleted.", "error")
    else:
        flash("Student deleted.", "success")
    return redirect(url_for("main.students"))


@bp.route("/rooms", methods=["GET", "POST"])
def rooms():
    database = get_db()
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
            return redirect(url_for("main.rooms"))
    entries = database.execute("SELECT * FROM rooms ORDER BY name").fetchall()
    return render_template("rooms.html", rooms=entries)


@bp.route("/rooms/<int:room_id>/delete", methods=["POST"])
def delete_room(room_id):
    database = get_db()
    try:
        cursor = database.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
        if cursor.rowcount == 0:
            abort(404)
        database.commit()
    except sqlite3.IntegrityError:
        database.rollback()
        flash("This room is part of a saved seating plan and cannot be deleted.", "error")
    else:
        flash("Room deleted.", "success")
    return redirect(url_for("main.rooms"))


@bp.route("/seating", methods=["GET", "POST"])
def seating():
    database = get_db()
    if request.method == "POST":
        exam_name = request.form.get("exam_name", "").strip()
        exam_date = request.form.get("exam_date", "").strip()
        try:
            parsed_date = date.fromisoformat(exam_date)
            if not exam_name or len(exam_name) > 120:
                raise ValueError("Examination name is required and must be at most 120 characters.")
        except ValueError:
            flash("Enter a valid examination name and date.", "error")
        else:
            student_rows = database.execute(
                "SELECT id, roll_number, name, subject, group_name FROM students"
            ).fetchall()
            room_rows = database.execute(
                "SELECT id, name, rows, columns_count FROM rooms ORDER BY name"
            ).fetchall()
            try:
                placements = generate_seats(student_rows, room_rows)
            except ValueError as error:
                flash(str(error), "error")
            else:
                try:
                    cursor = database.execute(
                        "INSERT INTO seating_runs (exam_name, exam_date) VALUES (?, ?)",
                        (exam_name, parsed_date.isoformat()),
                    )
                    run_id = cursor.lastrowid
                    database.executemany(
                        "INSERT INTO seats "
                        "(run_id, student_id, room_id, row_number, seat_number) "
                        "VALUES (?, ?, ?, ?, ?)",
                        [
                            (
                                run_id,
                                item["student_id"],
                                item["room_id"],
                                item["row_number"],
                                item["seat_number"],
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
                    flash("Seating plan generated.", "success")
                    return redirect(url_for("main.view_run", run_id=run_id))

    runs = database.execute(
        "SELECT id, exam_name, exam_date, created_at FROM seating_runs ORDER BY id DESC"
    ).fetchall()
    return render_template("seating.html", runs=runs, today=date.today().isoformat())


def _run_data(run_id):
    database = get_db()
    run = database.execute(
        "SELECT * FROM seating_runs WHERE id = ?", (run_id,)
    ).fetchone()
    if run is None:
        abort(404)
    rooms = database.execute(
        """
        SELECT DISTINCT r.id, r.name, r.rows, r.columns_count
        FROM rooms r JOIN seats s ON s.room_id = r.id
        WHERE s.run_id = ? ORDER BY r.name
        """,
        (run_id,),
    ).fetchall()
    placements = database.execute(
        """
        SELECT s.room_id, s.row_number, s.seat_number,
               st.roll_number, st.name, st.subject
        FROM seats s JOIN students st ON st.id = s.student_id
        WHERE s.run_id = ?
        ORDER BY s.room_id, s.row_number, s.seat_number
        """,
        (run_id,),
    ).fetchall()
    return run, rooms, placements


@bp.route("/runs/<int:run_id>")
def view_run(run_id):
    run, rooms_in_run, placements = _run_data(run_id)
    return render_template(
        "run.html",
        run=run,
        rooms=rooms_in_run,
        placements=placements,
    )


@bp.route("/runs/<int:run_id>/pdf")
def download_pdf(run_id):
    run, rooms_in_run, placements = _run_data(run_id)
    pdf = create_seating_pdf(run["exam_name"], run["exam_date"], rooms_in_run, placements)
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"seating-plan-{run_id}.pdf",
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
            SELECT st.roll_number, st.name, st.subject, r.name AS room_name,
                   s.row_number, s.seat_number
            FROM seats s JOIN students st ON st.id = s.student_id
            JOIN rooms r ON r.id = s.room_id
            WHERE s.run_id = ?
            ORDER BY st.roll_number
            """,
            (selected_id,),
        ).fetchall()
    return render_template(
        "reports.html",
        runs=runs,
        selected_id=selected_id,
        report_rows=report_rows,
    )


@bp.app_context_processor
def inject_template_values():
    return {"csrf_token": csrf_token, "current_admin": session.get("admin_id")}
