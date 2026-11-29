"""Database schemas and table definitions for institutional data.

Tables implemented:
1. students
2. attendance
3. grades
4. student_skills
5. companies
6. schedules
7. query_log
"""

from dataclasses import dataclass
from typing import Optional

TABLE_STUDENTS = "students"
TABLE_ATTENDANCE = "attendance"
TABLE_GRADES = "grades"
TABLE_STUDENT_SKILLS = "student_skills"
TABLE_COMPANIES = "companies"
TABLE_SCHEDULES = "schedules"
TABLE_QUERY_LOG = "query_log"
TABLE_RUNTIME_QUERY_LOG = "runtime_query_log"
TABLE_ADMITTED_STUDENTS = "admitted_students"
TABLE_IMPORTED_NOMINAL_ROLL = "imported_nominal_roll"
TABLE_EXCEL_IMPORT_AUDIT = "excel_import_audit"
TABLE_USERS = "users"
TABLE_FEEDBACK = "feedback"
TABLE_LOCAL_CREDENTIALS = "local_credentials"
TABLE_REVOKED_TOKENS = "revoked_tokens"

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('student', 'staff', 'admin')),
        student_id TEXT,
        email TEXT,
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS students (
        student_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        semester INTEGER NOT NULL,
        cgpa REAL NOT NULL CHECK(cgpa >= 0.0 AND cgpa <= 10.0),
        email TEXT UNIQUE NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        course_code TEXT NOT NULL,
        total_classes INTEGER NOT NULL CHECK(total_classes >= 0),
        attended_classes INTEGER NOT NULL CHECK(attended_classes >= 0),
        attendance_percentage REAL NOT NULL CHECK(attendance_percentage >= 0.0 AND attendance_percentage <= 100.0),
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS grades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        course_code TEXT NOT NULL,
        course_name TEXT NOT NULL,
        credits INTEGER NOT NULL CHECK(credits > 0),
        grade TEXT NOT NULL,
        semester INTEGER NOT NULL,
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS student_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        skill TEXT NOT NULL,
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS companies (
        company_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        min_cgpa REAL NOT NULL CHECK(min_cgpa >= 0.0 AND min_cgpa <= 10.0),
        eligible_departments TEXT NOT NULL,
        role TEXT NOT NULL,
        package_lpa REAL NOT NULL CHECK(package_lpa > 0.0)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS schedules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_code TEXT NOT NULL,
        course_name TEXT NOT NULL,
        department TEXT NOT NULL DEFAULT 'General',
        day_of_week TEXT NOT NULL,
        start_time TEXT NOT NULL DEFAULT '09:00',
        end_time TEXT NOT NULL DEFAULT '10:30',
        time_slot TEXT NOT NULL,
        room TEXT NOT NULL,
        instructor TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS admitted_students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT UNIQUE NOT NULL,
        sl_no INTEGER,
        admission_number TEXT,
        application_no INTEGER,
        date_of_admn TEXT,
        branch TEXT NOT NULL,
        department TEXT NOT NULL,
        year TEXT NOT NULL,
        seat_type TEXT NOT NULL,
        sec TEXT NOT NULL,
        registration_number TEXT,
        student_name TEXT NOT NULL,
        gender TEXT NOT NULL,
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
        semester INTEGER DEFAULT 1,
        cgpa REAL,
        attendance_percentage REAL,
        technical_skills TEXT,
        placement_eligibility_status TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS query_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        request_id TEXT NOT NULL,
        user_id TEXT,
        role TEXT DEFAULT 'guest',
        access_status TEXT DEFAULT 'allowed',
        question TEXT NOT NULL,
        effective_question TEXT,
        query_type TEXT NOT NULL,
        sql_executed TEXT,
        retrieved_doc_ids TEXT,
        answer TEXT NOT NULL,
        confidence REAL NOT NULL CHECK(confidence >= 0.0 AND confidence <= 1.0)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        request_id TEXT,
        user_id TEXT,
        question TEXT NOT NULL,
        answer TEXT NOT NULL,
        rating INTEGER NOT NULL CHECK(rating IN (-1, 1)),
        comment TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS runtime_query_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        request_id TEXT NOT NULL,
        question TEXT NOT NULL,
        route TEXT NOT NULL,
        outcome TEXT NOT NULL,
        latency_ms REAL NOT NULL,
        user_id_hash TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS imported_nominal_roll (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT NOT NULL,
        student_name TEXT NOT NULL,
        department TEXT NOT NULL,
        branch TEXT NOT NULL,
        year TEXT NOT NULL,
        semester INTEGER NOT NULL,
        cgpa REAL,
        attendance_percentage REAL,
        technical_skills TEXT,
        placement_eligibility_status TEXT,
        library_dues TEXT,
        lab_clearance TEXT,
        hosteller_day_scholar TEXT,
        cutoff REAL,
        seat_type TEXT,
        sec TEXT,
        registration_number TEXT,
        gender TEXT,
        dob TEXT,
        blood_group TEXT,
        community TEXT,
        email TEXT,
        aadhaar_no TEXT,
        student_phone TEXT,
        father_phone TEXT,
        mother_phone TEXT,
        parent_email TEXT,
        address TEXT,
        district TEXT,
        state TEXT,
        pincode TEXT,
        source_filename TEXT NOT NULL,
        sheet_name TEXT NOT NULL,
        source_row INTEGER NOT NULL,
        import_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        import_batch_id TEXT NOT NULL,
        is_synthetic INTEGER DEFAULT 1,
        raw_extra_columns TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS excel_import_audit (
        batch_id TEXT PRIMARY KEY,
        filename TEXT NOT NULL,
        file_sha256 TEXT NOT NULL,
        uploaded_by TEXT NOT NULL,
        upload_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        total_sheets INTEGER NOT NULL,
        sheet_names TEXT NOT NULL,
        total_rows_read INTEGER NOT NULL,
        valid_rows_imported INTEGER NOT NULL,
        duplicate_rows_detected INTEGER NOT NULL,
        rejected_rows_count INTEGER NOT NULL,
        status TEXT NOT NULL,
        update_policy TEXT NOT NULL,
        error_summary TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS local_credentials (
        user_id TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL,
        iterations INTEGER NOT NULL DEFAULT 310000,
        is_demo INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS revoked_tokens (
        jti TEXT PRIMARY KEY,
        exp INTEGER NOT NULL,
        revoked_at TEXT NOT NULL
    );
    """,
    # Performance indexes
    "CREATE INDEX IF NOT EXISTS idx_users_student ON users(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_revoked_tokens_exp ON revoked_tokens(exp);",
    "CREATE INDEX IF NOT EXISTS idx_attendance_student ON attendance(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_grades_student ON grades(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_skills_student ON student_skills(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_schedules_course ON schedules(course_code);",
    "CREATE INDEX IF NOT EXISTS idx_admitted_branch ON admitted_students(branch);",
    "CREATE INDEX IF NOT EXISTS idx_admitted_reg ON admitted_students(registration_number);",
    "CREATE INDEX IF NOT EXISTS idx_admitted_app ON admitted_students(application_no);",
    "CREATE INDEX IF NOT EXISTS idx_inr_student_id ON imported_nominal_roll(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_inr_dept_year ON imported_nominal_roll(department, year);",
    "CREATE INDEX IF NOT EXISTS idx_inr_batch ON imported_nominal_roll(import_batch_id);",
    "CREATE INDEX IF NOT EXISTS idx_runtime_query_log_ts ON runtime_query_log(timestamp);"
]


@dataclass(frozen=True)
class StudentRecord:
    student_id: str
    name: str
    department: str
    semester: int
    cgpa: float
    email: str


@dataclass(frozen=True)
class AttendanceRecord:
    id: Optional[int]
    student_id: str
    course_code: str
    total_classes: int
    attended_classes: int
    attendance_percentage: float


@dataclass(frozen=True)
class GradeRecord:
    id: Optional[int]
    student_id: str
    course_code: str
    course_name: str
    credits: int
    grade: str
    semester: int


@dataclass(frozen=True)
class StudentSkillRecord:
    id: Optional[int]
    student_id: str
    skill: str


@dataclass(frozen=True)
class CompanyRecord:
    company_id: str
    name: str
    min_cgpa: float
    eligible_departments: str
    role: str
    package_lpa: float


@dataclass(frozen=True)
class ScheduleRecord:
    id: Optional[int]
    course_code: str
    course_name: str
    day_of_week: str
    time_slot: str
    room: str
    instructor: str


@dataclass(frozen=True)
class QueryLogRecord:
    id: Optional[int]
    request_id: str
    user_id: Optional[str]
    question: str
    query_type: str
    sql_executed: Optional[str]
    retrieved_doc_ids: Optional[str]
    answer: str
    confidence: float
