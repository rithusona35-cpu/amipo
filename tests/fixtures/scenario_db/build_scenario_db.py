"""Builder script for the Scenario Fixture Database (Step F0).

Generates `tests/fixtures/scenario_db/scenario.db` containing deliberate institutional
anomalies, edge cases, conflicting rows, and boundary conditions:
- Duplicate student first names (e.g. Rohan Sharma STU051 vs Rohan Verma STU052)
- Multi-role companies & companies with missing criteria (NULL min_cgpa, NULL departments)
- NULL CGPA and NULL attendance rows
- Duplicate conflicting attendance rows
- Tied CGPA scores (8.75, 8.50)
- Exact boundary threshold values (CGPA 8.0 for 8.0 requirement; 75.0% and 65.0% attendance)
- Students with zero skill records
- Arrears history and cleared backlogs
- Skill synonym variations (ML vs Machine Learning, Postgres vs PostgreSQL, JS vs JavaScript)
- Also retains all canonical seed data (STU001-STU020, COMP001-COMP004) for full backward compatibility.
"""

from pathlib import Path
import sqlite3
import shutil
import sys

FIXTURE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = FIXTURE_DIR.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SCENARIO_DB_PATH = FIXTURE_DIR / "scenario.db"
CANONICAL_DB_PATH = PROJECT_ROOT / "data" / "database" / "institution.db"


def build_scenario_db() -> None:
    if SCENARIO_DB_PATH.exists():
        SCENARIO_DB_PATH.unlink()

    conn = sqlite3.connect(str(SCENARIO_DB_PATH))
    cur = conn.cursor()

    # Create schema with permissive nullable types for deliberate anomaly testing
    cur.executescript("""
    CREATE TABLE users (
        user_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role TEXT NOT NULL,
        student_id TEXT,
        email TEXT
    );

    CREATE TABLE students (
        student_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        semester INTEGER NOT NULL,
        cgpa REAL,
        email TEXT
    );

    CREATE TABLE attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        course_code TEXT NOT NULL,
        total_classes INTEGER,
        attended_classes INTEGER,
        attendance_percentage REAL
    );

    CREATE TABLE grades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        course_code TEXT NOT NULL,
        course_name TEXT,
        credits INTEGER DEFAULT 3,
        grade TEXT NOT NULL,
        semester INTEGER NOT NULL
    );

    CREATE TABLE student_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        skill TEXT NOT NULL
    );

    CREATE TABLE companies (
        company_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        min_cgpa REAL,
        eligible_departments TEXT,
        role TEXT NOT NULL,
        package_lpa REAL
    );

    CREATE TABLE schedules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_code TEXT NOT NULL,
        course_name TEXT NOT NULL,
        department TEXT NOT NULL,
        day_of_week TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        time_slot TEXT NOT NULL,
        room TEXT NOT NULL,
        instructor TEXT NOT NULL
    );

    CREATE TABLE query_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        request_id TEXT NOT NULL,
        question TEXT NOT NULL,
        query_type TEXT NOT NULL,
        sql_executed TEXT,
        retrieved_doc_ids TEXT,
        answer TEXT NOT NULL,
        confidence REAL NOT NULL,
        user_id TEXT,
        role TEXT,
        access_status TEXT
    );

    CREATE TABLE feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        request_id TEXT NOT NULL,
        user_id TEXT,
        question TEXT NOT NULL,
        answer TEXT NOT NULL,
        rating INTEGER NOT NULL,
        comment TEXT
    );

    CREATE TABLE admitted_students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        sl_no INTEGER,
        admission_number TEXT,
        application_no TEXT,
        date_of_admn TEXT,
        branch TEXT,
        department TEXT,
        year INTEGER,
        seat_type TEXT,
        sec TEXT,
        registration_number TEXT,
        student_name TEXT,
        gender TEXT,
        dob TEXT,
        aadhaar_no TEXT,
        father_name TEXT,
        mother_name TEXT,
        district TEXT,
        state TEXT,
        blood_group TEXT,
        community TEXT,
        school_studied TEXT,
        email TEXT,
        hosteller_day_scholar TEXT,
        cutoff REAL,
        allotted_category TEXT,
        first_graduate TEXT,
        file_dues TEXT,
        semester INTEGER,
        cgpa REAL,
        attendance_percentage REAL,
        technical_skills TEXT,
        placement_eligibility_status TEXT
    );

    CREATE TABLE company_criteria (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id TEXT NOT NULL,
        company_name TEXT NOT NULL,
        role TEXT,
        field TEXT NOT NULL,
        operator TEXT NOT NULL,
        value TEXT NOT NULL,
        unit TEXT,
        rule_type TEXT DEFAULT 'required'
    );
    """)

    # Copy canonical baseline data if available
    if CANONICAL_DB_PATH.exists():
        src_conn = sqlite3.connect(str(CANONICAL_DB_PATH))
        src_cur = src_conn.cursor()
        for tbl in ["users", "students", "attendance", "grades", "student_skills", "companies", "schedules", "admitted_students"]:
            rows = src_cur.execute(f"SELECT * FROM {tbl}").fetchall()
            col_count = len(src_cur.description)
            placeholders = ",".join(["?"] * col_count)
            cur.executemany(f"INSERT OR REPLACE INTO {tbl} VALUES ({placeholders})", rows)
        src_conn.close()

    # -------------------------------------------------------------------------
    # 1. Students: Duplicate first names, NULL CGPA, Boundary CGPA, Arrears
    # -------------------------------------------------------------------------
    new_students = [
        # Duplicate first names: "Rohan"
        ("STU051", "Rohan Sharma", "Computer Science", 6, 8.75, "rohan.sharma@institution.edu"),
        ("STU052", "Rohan Verma", "Mechanical", 6, 7.50, "rohan.verma@institution.edu"),
        # NULL CGPA (exchange / transferred student)
        ("STU053", "Kavya Krishnan", "Computer Science", 6, None, "kavya.krishnan@institution.edu"),
        # Student with NULL attendance
        ("STU054", "Aditya Roy", "Electronics", 6, 8.20, "aditya.roy@institution.edu"),
        # Student with duplicate conflicting attendance
        ("STU055", "Manish Tiwari", "Computer Science", 6, 7.80, "manish.tiwari@institution.edu"),
        # Tied score with STU051 (CGPA 8.75)
        ("STU056", "Deepak Kumar", "Computer Science", 6, 8.75, "deepak.kumar@institution.edu"),
        # Exact boundary: CGPA = 8.00 (min requirement for QuantFin Analytics is 8.0)
        ("STU057", "Neha Joshi", "Electronics", 6, 8.00, "neha.joshi@institution.edu"),
        # Student with NO skills registered
        ("STU058", "Suresh Menon", "Mechanical", 6, 7.10, "suresh.menon@institution.edu"),
        # Student with history of arrears
        ("STU059", "Pooja Hegde", "Information Technology", 6, 7.40, "pooja.hegde@institution.edu"),
        # Exact boundary: CGPA = 8.50 (min requirement for TechNova Systems is 8.5)
        ("STU060", "Tarun Sen", "Computer Science", 6, 8.50, "tarun.sen@institution.edu"),
        # Exact boundary: Attendance = 75.0%
        ("STU061", "Alok Verma", "Computer Science", 6, 8.10, "alok.verma@institution.edu"),
        # Exact boundary: Attendance = 65.0%
        ("STU062", "Bhavna Patel", "Information Technology", 6, 7.90, "bhavna.patel@institution.edu"),
    ]

    for s in new_students:
        cur.execute(
            """
            INSERT OR REPLACE INTO students (student_id, name, department, semester, cgpa, email)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            s,
        )

    # -------------------------------------------------------------------------
    # 2. Companies: Multi-role company, missing criteria (NULL min_cgpa, NULL depts)
    # -------------------------------------------------------------------------
    new_companies = [
        # Multi-role company: CloudScale Networks with 2 distinct openings
        ("COMP005", "CloudScale Networks", 7.5, "Computer Science;Information Technology", "Cloud Operations Engineer", 14.0),
        ("COMP005_B", "CloudScale Networks", 8.0, "Computer Science;Information Technology;Electronics", "DevOps Automation Specialist", 16.0),
        # Company with NULL min_cgpa (Open to all academic grades)
        ("COMP006", "InnoTech Labs", None, "Computer Science;Information Technology", "Open Innovation Intern", 10.0),
        # Company with NULL eligible_departments (Open to all engineering branches)
        ("COMP007", "NovaDynamics", 7.0, None, "Graduate Systems Trainee", 8.0),
        # Real-world benchmark company: Infosys (for fuzzy typos like Infosyss)
        ("COMP008", "Infosys", 7.0, "Computer Science;Information Technology", "Systems Engineer", 9.5),
        # Company with ordinal skill proficiency criterion (COMP009)
        ("COMP009", "AI Dynamics", 8.0, "Computer Science;Information Technology", "Machine Learning Engineer", 18.0),
    ]

    for c in new_companies:
        cur.execute(
            """
            INSERT OR REPLACE INTO companies (company_id, name, min_cgpa, eligible_departments, role, package_lpa)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            c,
        )

    # -------------------------------------------------------------------------
    # 3. Attendance: Conflicting duplicates, NULL attendance, and boundary values
    # -------------------------------------------------------------------------
    new_attendance = [
        # STU054: NULL attendance
        ("STU054", "EC301", 40, None, None),
        # STU055: Duplicate conflicting rows for CS301
        ("STU055", "CS301", 40, 28, 70.0),
        ("STU055", "CS301", 40, 34, 85.0),
        # STU057: Attendance for boundary CGPA student
        ("STU057", "EC301", 40, 36, 90.0),
        # STU061: Exact boundary 75.0% attendance
        ("STU061", "CS301", 40, 30, 75.0),
        # STU062: Exact boundary 65.0% attendance
        ("STU062", "IT301", 40, 26, 65.0),
        # Rohan Sharma (STU051) attendance
        ("STU051", "CS301", 40, 36, 90.0),
        # Rohan Verma (STU052) attendance
        ("STU052", "ME301", 40, 32, 80.0),
    ]

    for a in new_attendance:
        cur.execute(
            """
            INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage)
            VALUES (?, ?, ?, ?, ?);
            """,
            a,
        )

    # -------------------------------------------------------------------------
    # 4. Student Skills: Synonyms (ML vs Machine Learning, Postgres vs PostgreSQL)
    # -------------------------------------------------------------------------
    new_skills = [
        # STU051: Rohan Sharma has "Machine Learning:advanced" and "PostgreSQL"
        ("STU051", "Machine Learning:advanced"),
        ("STU051", "Machine Learning"),
        ("STU051", "PostgreSQL"),
        ("STU051", "JavaScript"),
        # STU052: Rohan Verma has synonyms: "ML", "Postgres", "JS"
        ("STU052", "ML"),
        ("STU052", "Postgres"),
        ("STU052", "JS"),
        # STU053: Kavya Krishnan has "Machine Learning:advanced" but NULL CGPA
        ("STU053", "Machine Learning:advanced"),
        # STU057: Neha Joshi
        ("STU057", "Python"),
        ("STU057", "SQL"),
        ("STU057", "Docker"),
        # STU060: Tarun Sen
        ("STU060", "Python"),
        ("STU060", "Machine Learning"),
        ("STU060", "Docker"),
    ]

    for sk in new_skills:
        cur.execute(
            """
            INSERT INTO student_skills (student_id, skill)
            VALUES (?, ?);
            """,
            sk,
        )

    # Criteria rules for data-driven evaluation
    new_criteria = [
        # AI Dynamics (COMP009) criteria requiring advanced Machine Learning
        ("COMP009", "AI Dynamics", "Machine Learning Engineer", "skills", "has_skill_level>=", "Machine Learning:advanced", "level", "required"),
        ("COMP009", "AI Dynamics", "Machine Learning Engineer", "cgpa", ">=", "8.0", "grade_point", "required"),
        ("COMP009", "AI Dynamics", "Machine Learning Engineer", "department", "in", "Computer Science;Information Technology", "text", "required"),
        # TechNova Systems (COMP001) preferred criterion
        ("COMP001", "TechNova Systems", "Software Development Engineer", "coding_score", ">=", "80", "score", "preferred"),
        # Apex Innovations (COMP003) criterion with unknown field
        ("COMP003", "Apex Innovations", "Systems Associate", "leadership_quotient", ">=", "75", "score", "required"),
    ]

    for cr in new_criteria:
        cur.execute(
            """
            INSERT INTO company_criteria (company_id, company_name, role, field, operator, value, unit, rule_type)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            cr,
        )

    # -------------------------------------------------------------------------
    # 5. Grades: Arrears history and cleared supplementary exam
    # -------------------------------------------------------------------------
    new_grades = [
        # STU059: Historical Arrear in CS201 (Grade F), then cleared in summer (Grade C)
        ("STU059", "CS201", "Data Structures", 4, "F", 3),
        ("STU059", "CS201", "Data Structures", 4, "C", 4),
        ("STU059", "IT301", "Web Technologies", 3, "B", 5),
        # STU051
        ("STU051", "CS301", "Algorithms", 4, "A+", 5),
        # STU052
        ("STU052", "ME301", "Thermodynamics", 4, "B", 5),
        # STU057
        ("STU057", "EC301", "Signals", 4, "A", 5),
    ]

    for g in new_grades:
        cur.execute(
            """
            INSERT INTO grades (student_id, course_code, course_name, credits, grade, semester)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            g,
        )

    # -------------------------------------------------------------------------
    # 6. Users: RBAC profiles for scenario tests
    # -------------------------------------------------------------------------
    scenario_users = [
        ("student_rohan_sharma", "Rohan Sharma", "student", "STU051", "rohan.sharma@institution.edu"),
        ("student_rohan_verma", "Rohan Verma", "student", "STU052", "rohan.verma@institution.edu"),
        ("student_neha", "Neha Joshi", "student", "STU057", "neha.joshi@institution.edu"),
        ("student_suresh", "Suresh Menon", "student", "STU058", "suresh.menon@institution.edu"),
        ("scenario_staff", "Dr. Anita Desai", "staff", None, "anita.desai@institution.edu"),
        ("scenario_admin", "System Administrator", "admin", None, "admin@institution.edu"),
    ]

    for u in scenario_users:
        cur.execute(
            """
            INSERT OR REPLACE INTO users (user_id, name, role, student_id, email)
            VALUES (?, ?, ?, ?, ?);
            """,
            u,
        )

    conn.commit()
    conn.close()

    # Create canonical views
    try:
        from app.database.views import ensure_canonical_views
        ensure_canonical_views(SCENARIO_DB_PATH)
    except Exception as exc:
        print(f"Warning: could not create canonical views: {exc}")

    print(f"Scenario fixture database successfully built at: {SCENARIO_DB_PATH}")


if __name__ == "__main__":
    build_scenario_db()
