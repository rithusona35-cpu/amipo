"""Database initialization and CSV ingestion module.

Creates the SQLite tables and populates them from institutional CSV data files.
Can be executed as a standalone script or imported by backend services and tests.
"""

import csv
import logging
import os
from pathlib import Path
import sqlite3
from typing import Dict, Optional

from app.database.models import (
    SCHEMA_STATEMENTS,
    TABLE_ATTENDANCE,
    TABLE_COMPANIES,
    TABLE_GRADES,
    TABLE_QUERY_LOG,
    TABLE_SCHEDULES,
    TABLE_STUDENT_SKILLS,
    TABLE_STUDENTS,
    TABLE_ADMITTED_STUDENTS,
    TABLE_USERS,
    TABLE_FEEDBACK,
)

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path("data/database/institution.db")
DEFAULT_CSV_DIR = Path("data/database")

SAMPLE_USERS = [
    ("admin_user", "Admin User", "admin", None, "admin@institution.edu"),
    ("DIR001", "Director / Institutional Head", "admin", None, "director@institution.edu"),
    ("staff_user", "Dr. Priya Sharma", "staff", None, "priya.sharma@institution.edu"),
    ("staff_dean", "Dr. Rajesh Dean", "staff", None, "dean@institution.edu"),
    ("student_aarav", "Aarav Sharma", "student", "STU001", "aarav.sharma@institution.edu"),
    ("student_diya", "Diya Patel", "student", "STU002", "diya.patel@institution.edu"),
    ("student_rohan", "Rohan Iyer", "student", "STU003", "rohan.iyer@institution.edu"),
    ("student_kavya", "Kavya Nair", "student", "STU004", "kavya.nair@institution.edu"),
    ("student_vikram", "Vikram Singh", "student", "STU005", "vikram.singh@institution.edu"),
]


def get_db_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Creates a connection to SQLite database with foreign key support enabled and concurrency locks guarded."""
    if db_path:
        target_path = Path(db_path)
    elif os.environ.get("INSTITUTION_DB_PATH"):
        target_path = Path(os.environ["INSTITUTION_DB_PATH"])
    else:
        try:
            from app.core.config import settings
            target_path = settings.db_path
        except Exception:
            target_path = DEFAULT_DB_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target_path), timeout=15.0)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except Exception:
        pass
    conn.row_factory = sqlite3.Row
    return conn


def get_readonly_db_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Creates a strictly read-only SQLite connection (PRAGMA query_only=ON and URI mode=ro)."""
    if db_path:
        target_path = Path(db_path)
    elif os.environ.get("INSTITUTION_DB_PATH"):
        target_path = Path(os.environ["INSTITUTION_DB_PATH"])
    else:
        try:
            from app.core.config import settings
            target_path = settings.db_path
        except Exception:
            target_path = DEFAULT_DB_PATH
    target_path = target_path.resolve()
    uri = f"file:{target_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    conn.execute("PRAGMA query_only = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(db_path: Optional[Path | str] = None) -> None:
    """Executes all schema creation statements and handles table migrations."""
    conn = get_db_connection(db_path)
    try:
        with conn:
            for stmt in SCHEMA_STATEMENTS:
                conn.execute(stmt)

            # Migrate query_log table columns if upgrading existing db
            cur = conn.execute("PRAGMA table_info(query_log);")
            cols = [r["name"] for r in cur.fetchall()]
            if "role" not in cols:
                conn.execute("ALTER TABLE query_log ADD COLUMN role TEXT DEFAULT 'guest';")
            if "access_status" not in cols:
                conn.execute("ALTER TABLE query_log ADD COLUMN access_status TEXT DEFAULT 'allowed';")
            if "effective_question" not in cols:
                conn.execute("ALTER TABLE query_log ADD COLUMN effective_question TEXT;")

        logger.info("Initialized database schema and migrations successfully.")
    finally:
        conn.close()


def load_students(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads student records from CSV into students table."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO students (student_id, name, department, semester, cgpa, email)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(student_id) DO UPDATE SET
                        name=excluded.name,
                        department=excluded.department,
                        semester=excluded.semester,
                        cgpa=excluded.cgpa,
                        email=excluded.email;
                    """,
                    (
                        row["student_id"].strip(),
                        row["name"].strip(),
                        row["department"].strip(),
                        int(row["semester"]),
                        float(row["cgpa"]),
                        row["email"].strip(),
                    ),
                )
                count += 1
    return count


def load_attendance(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads attendance records from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            # Clear existing table data to avoid duplicate runs
            conn.execute("DELETE FROM attendance;")
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (
                        row["student_id"].strip(),
                        row["course_code"].strip(),
                        int(row["total_classes"]),
                        int(row["attended_classes"]),
                        float(row["attendance_percentage"]),
                    ),
                )
                count += 1
    return count


def load_grades(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads grades records from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            conn.execute("DELETE FROM grades;")
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO grades (student_id, course_code, course_name, credits, grade, semester)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        row["student_id"].strip(),
                        row["course_code"].strip(),
                        row["course_name"].strip(),
                        int(row["credits"]),
                        row["grade"].strip(),
                        int(row["semester"]),
                    ),
                )
                count += 1
    return count


def load_student_skills(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads student skills from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            conn.execute("DELETE FROM student_skills;")
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO student_skills (student_id, skill)
                    VALUES (?, ?);
                    """,
                    (row["student_id"].strip(), row["skill"].strip()),
                )
                count += 1
    return count


def load_companies(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads company records from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO companies (company_id, name, min_cgpa, eligible_departments, role, package_lpa)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(company_id) DO UPDATE SET
                        name=excluded.name,
                        min_cgpa=excluded.min_cgpa,
                        eligible_departments=excluded.eligible_departments,
                        role=excluded.role,
                        package_lpa=excluded.package_lpa;
                    """,
                    (
                        row["company_id"].strip(),
                        row["name"].strip(),
                        float(row["min_cgpa"]),
                        row["eligible_departments"].strip(),
                        row["role"].strip(),
                        float(row["package_lpa"]),
                    ),
                )
                count += 1
    return count


def load_schedules(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads course schedules from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            conn.execute("DELETE FROM schedules;")
            for row in reader:
                start_time = row.get("start_time", "").strip() or "09:00"
                end_time = row.get("end_time", "").strip() or "10:30"
                time_slot = row.get("time_slot", "").strip() or f"{start_time} - {end_time}"
                department = row.get("department", "General").strip()
                conn.execute(
                    """
                    INSERT INTO schedules (course_code, course_name, department, day_of_week, start_time, end_time, time_slot, room, instructor)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        row["course_code"].strip(),
                        row["course_name"].strip(),
                        department,
                        row["day_of_week"].strip(),
                        start_time,
                        end_time,
                        time_slot,
                        row["room"].strip(),
                        row["instructor"].strip(),
                    ),
                )
                count += 1
    return count


def load_admitted_students(conn: sqlite3.Connection, csv_file: Path) -> int:
    """Loads first-year admitted students records from CSV."""
    count = 0
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        with conn:
            conn.execute("DELETE FROM admitted_students;")
            for row in reader:
                sl_no = int(row["SL NO"]) if row.get("SL NO") and str(row["SL NO"]).isdigit() else None
                app_no = int(row["APPLICATION NO"]) if row.get("APPLICATION NO") and str(row["APPLICATION NO"]).isdigit() else None
                cutoff = float(row["CUTOFF"]) if row.get("CUTOFF") and row["CUTOFF"] != "" else None
                sem = int(row.get("SEMESTER", 1)) if row.get("SEMESTER") else 1
                cgpa = float(row["CGPA"]) if row.get("CGPA") and row["CGPA"] != "" else None
                att = float(row["ATTENDANCE_PERCENTAGE"]) if row.get("ATTENDANCE_PERCENTAGE") and row["ATTENDANCE_PERCENTAGE"] != "" else None

                conn.execute(
                    """
                    INSERT INTO admitted_students (
                        student_id, sl_no, admission_number, application_no, date_of_admn,
                        branch, department, year, seat_type, sec,
                        registration_number, student_name, gender, dob, aadhaar_no,
                        father_name, mother_name, district, state, blood_group,
                        community, school_studied, email, hosteller_day_scholar,
                        cutoff, allotted_category, first_graduate, file_dues,
                        semester, cgpa, attendance_percentage, technical_skills,
                        placement_eligibility_status
                    ) VALUES (
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?
                    );
                    """,
                    (
                        row.get("STUDENT_ID", "").strip(),
                        sl_no,
                        row.get("ADMISSION NUMBER", "").strip(),
                        app_no,
                        row.get("DATE OF ADMN", "").strip(),
                        row.get("BRANCH", "").strip(),
                        row.get("DEPARTMENT", "").strip(),
                        row.get("YEAR", "I").strip(),
                        row.get("SEAT TYPE", "").strip(),
                        row.get("SEC", "").strip(),
                        row.get("REGISTRATION NUMBER", "").strip(),
                        row.get("STUDENT NAME", "").strip(),
                        row.get("GENDER", "").strip(),
                        row.get("DOB", "").strip(),
                        row.get("AADHAARNO.", "").strip(),
                        row.get("FATHER NAME", "").strip(),
                        row.get("MOTHER NAME", "").strip(),
                        row.get("DISTRICT", "").strip(),
                        row.get("STATE", "").strip(),
                        row.get("BLOOD GROUP", "").strip(),
                        row.get("COMMUNITY", "").strip(),
                        row.get("SCHOOL / COLLEGE LAST STUDIED", "").strip(),
                        row.get("E MAIL ID", "").strip(),
                        row.get("HOSTELLER/DAY SCHOLAR", "").strip(),
                        cutoff,
                        row.get("ALLOTTED CATEGORY", "").strip(),
                        row.get("FIRST GRADUATE / PMSS", "").strip(),
                        row.get("FILE DUES", "").strip(),
                        sem,
                        cgpa,
                        att,
                        row.get("TECHNICAL_SKILLS", "").strip(),
                        row.get("PLACEMENT_ELIGIBILITY_STATUS", "").strip(),
                    ),
                )
                count += 1
    return count


def load_users(conn: sqlite3.Connection) -> int:
    """Populates sample users into the users table."""
    count = 0
    with conn:
        for u in SAMPLE_USERS:
            conn.execute(
                """
                INSERT INTO users (user_id, name, role, student_id, email)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name=excluded.name,
                    role=excluded.role,
                    student_id=excluded.student_id,
                    email=excluded.email;
                """,
                u,
            )
            count += 1
    return count


def populate_from_csv(
    csv_dir: Optional[Path | str] = None, db_path: Optional[Path | str] = None
) -> Dict[str, int]:
    """Populates all tables from their corresponding CSV files and loads sample users."""
    target_csv_dir = Path(csv_dir) if csv_dir else DEFAULT_CSV_DIR
    init_schema(db_path)
    conn = get_db_connection(db_path)

    stats: Dict[str, int] = {}
    try:
        # Load students first to satisfy foreign keys
        students_csv = target_csv_dir / "students.csv"
        if students_csv.exists():
            stats[TABLE_STUDENTS] = load_students(conn, students_csv)

        # Load sample users
        stats[TABLE_USERS] = load_users(conn)

        # Load child tables
        attendance_csv = target_csv_dir / "attendance.csv"
        if attendance_csv.exists():
            stats[TABLE_ATTENDANCE] = load_attendance(conn, attendance_csv)

        grades_csv = target_csv_dir / "grades.csv"
        if grades_csv.exists():
            stats[TABLE_GRADES] = load_grades(conn, grades_csv)

        skills_csv = target_csv_dir / "student_skills.csv"
        if skills_csv.exists():
            stats[TABLE_STUDENT_SKILLS] = load_student_skills(conn, skills_csv)

        companies_csv = target_csv_dir / "companies.csv"
        if companies_csv.exists():
            stats[TABLE_COMPANIES] = load_companies(conn, companies_csv)

        schedules_csv = target_csv_dir / "schedules.csv"
        if schedules_csv.exists():
            stats[TABLE_SCHEDULES] = load_schedules(conn, schedules_csv)

        admitted_csv = target_csv_dir / "admitted_students_nominal_roll_2026_2027.csv"
        if admitted_csv.exists():
            stats[TABLE_ADMITTED_STUDENTS] = load_admitted_students(conn, admitted_csv)

        # Verify query_log table is ready
        cur = conn.execute(f"SELECT COUNT(*) FROM {TABLE_QUERY_LOG}")
        stats[TABLE_QUERY_LOG] = cur.fetchone()[0]

    finally:
        conn.close()

    try:
        from app.database.views import ensure_canonical_views
        ensure_canonical_views(db_path)
    except Exception as exc:
        logger.warning("Could not auto-populate canonical views: %s", exc)

    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logger.info(f"Initializing database at: {DEFAULT_DB_PATH}")
    results = populate_from_csv()
    for table_name, row_count in results.items():
        logger.info(f"  - Table '{table_name}': {row_count} rows")
    logger.info("Database initialization complete.")
