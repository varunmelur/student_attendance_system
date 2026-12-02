
import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

# TESTING ADMIN LOGIN
app.secret_key = os.environ.get(
    "ATTENDX_SECRET_KEY",
    "AttendX-local-testing-key-change-before-deployment"
)

ADMIN_USERNAME = "collegeadmin"
ADMIN_PASSWORD_HASH = generate_password_hash("AttendX@2026")

DATABASE = os.path.join(app.root_path, "attendance.db")


# DATABASE CONNECTION
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# CREATE DATABASE TABLES
def create_tables():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            reg_no TEXT UNIQUE NOT NULL,
            department TEXT NOT NULL,
            year TEXT NOT NULL,
            email TEXT,
            rfid_uid TEXT UNIQUE,
            fingerprint_id INTEGER UNIQUE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            attendance_date TEXT NOT NULL,
            attendance_time TEXT NOT NULL,
            status TEXT NOT NULL,
            UNIQUE(student_id, attendance_date),
            FOREIGN KEY(student_id) REFERENCES students(id)
        )
    """)

    conn.commit()
    conn.close()


create_tables()


# LOGIN PROTECTION
def login_required(route):
    @wraps(route)
    def wrapper(*args, **kwargs):
        if "admin" not in session:
            return redirect(url_for("login"))

        return route(*args, **kwargs)

    return wrapper


# LOGIN
@app.route("/", methods=["GET", "POST"])
def login():

    if "admin" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        if (
            username == ADMIN_USERNAME
            and check_password_hash(ADMIN_PASSWORD_HASH, password)
        ):
            session.clear()
            session["admin"] = username
            session.permanent = True

            return redirect(url_for("dashboard"))

        flash("Invalid username or password")

    return render_template("login.html")


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():

    conn = get_db()

    total = conn.execute(
        "SELECT COUNT(*) FROM students"
    ).fetchone()[0]

    today = datetime.now().strftime("%Y-%m-%d")

    present = conn.execute("""
        SELECT COUNT(*)
        FROM attendance
        WHERE attendance_date = ?
        AND status = 'Present'
    """, (today,)).fetchone()[0]

    absent = max(total - present, 0)

    percentage = round((present / total) * 100, 2) if total else 0

    conn.close()

    return render_template(
        "dashboard.html",
        total_students=total,
        present=present,
        absent=absent,
        percentage=percentage
    )


# STUDENT MANAGEMENT
@app.route("/students", methods=["GET", "POST"])
@login_required
def students():

    conn = get_db()

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        reg_no = request.form.get("reg_no", "").strip()
        department = request.form.get("department", "").strip()
        year = request.form.get("year", "").strip()
        email = request.form.get("email", "").strip()

        if not all([name, reg_no, department, year]):

            flash("Please fill all required fields")

        else:

            try:
                conn.execute("""
                    INSERT INTO students
                    (name, reg_no, department, year, email)
                    VALUES (?, ?, ?, ?, ?)
                """, (name, reg_no, department, year, email))

                conn.commit()
                flash("Student added successfully!")

            except sqlite3.IntegrityError:
                flash("Register number already exists!")

            conn.close()
            return redirect(url_for("students"))

    student_list = conn.execute("""
        SELECT * FROM students
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    return render_template("students.html", students=student_list)


# RFID AND FINGERPRINT MAPPING
@app.route("/biometric", methods=["GET", "POST"])
@login_required
def biometric():

    conn = get_db()

    if request.method == "POST":

        reg_no = request.form.get("reg_no", "").strip()
        rfid_uid = request.form.get("rfid_uid", "").strip()
        fingerprint_id = request.form.get("fingerprint_id", "").strip()

        try:

            student = conn.execute("""
                SELECT id FROM students
                WHERE reg_no = ?
            """, (reg_no,)).fetchone()

            if not student:

                flash("Student not found!")

            elif not rfid_uid or not fingerprint_id:

                flash("Enter both RFID UID and Fingerprint ID!")

            else:

                fp_id = int(fingerprint_id)

                conn.execute("""
                    UPDATE students
                    SET rfid_uid = ?,
                        fingerprint_id = ?
                    WHERE reg_no = ?
                """, (rfid_uid, fp_id, reg_no))

                conn.commit()
                flash("Biometric details updated!")

        except (ValueError, sqlite3.IntegrityError):

            flash("Invalid or already assigned RFID/Fingerprint ID!")

        finally:
            conn.close()

        return redirect(url_for("biometric"))

    student_list = conn.execute("""
        SELECT * FROM students
        ORDER BY name
    """).fetchall()

    conn.close()

    return render_template("biometric.html", students=student_list)


# MANUAL ATTENDANCE
@app.route("/attendance", methods=["GET", "POST"])
@login_required
def attendance():

    conn = get_db()

    if request.method == "POST":

        reg_no = request.form.get("reg_no", "").strip()

        student = conn.execute("""
            SELECT id FROM students
            WHERE reg_no = ?
        """, (reg_no,)).fetchone()

        if student:

            now = datetime.now()

            try:

                conn.execute("""
                    INSERT INTO attendance
                    (student_id, attendance_date,
                     attendance_time, status)
                    VALUES (?, ?, ?, 'Present')
                """, (
                    student["id"],
                    now.strftime("%Y-%m-%d"),
                    now.strftime("%H:%M:%S")
                ))

                conn.commit()
                flash("Attendance marked successfully!")

            except sqlite3.IntegrityError:

                flash("Attendance already marked today!")

        else:

            flash("Student not found!")

        conn.close()
        return redirect(url_for("attendance"))

    records = conn.execute("""
        SELECT students.name,
               students.reg_no,
               attendance.attendance_date,
               attendance.attendance_time,
               attendance.status
        FROM attendance
        JOIN students
        ON students.id = attendance.student_id
        ORDER BY attendance.id DESC
    """).fetchall()

    conn.close()

    return render_template("attendance.html", records=records)


# REPORTS
@app.route("/reports")
@login_required
def reports():

    conn = get_db()

    records = conn.execute("""
        SELECT students.name,
               students.reg_no,
               attendance.attendance_date,
               attendance.attendance_time,
               attendance.status
        FROM attendance
        JOIN students
        ON students.id = attendance.student_id
        ORDER BY attendance.attendance_date DESC
    """).fetchall()

    conn.close()

    return render_template("reports.html", records=records)


# APPLICATION START
if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
