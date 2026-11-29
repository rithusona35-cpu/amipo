"""Canonical views definition and schema catalog for the guarded NL-to-SQL fallback.

Provides:
1. Canonical v_* view creation statements protecting raw tables and omitting sensitive PII.
2. Metadata catalog for schema linking with column descriptions and keyword triggers.
3. Allow-lists of permitted views, columns, and aggregate functions.
"""

import logging
from typing import Dict, List, Optional, Set
import sqlite3
from pathlib import Path

from app.database.init_db import get_db_connection

logger = logging.getLogger(__name__)

# Canonical SQL view statements
CANONICAL_VIEW_DEFINITIONS = [
    """
    CREATE VIEW IF NOT EXISTS v_students AS
    SELECT 
        student_id,
        name,
        department,
        semester,
        cgpa,
        email
    FROM students;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_attendance AS
    SELECT 
        id,
        student_id,
        course_code,
        total_classes,
        attended_classes,
        ROUND(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL), 1) AS attendance_percentage
    FROM attendance;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_grades AS
    SELECT 
        id,
        student_id,
        course_code,
        course_name,
        credits,
        grade,
        semester
    FROM grades;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_student_skills AS
    SELECT 
        id,
        student_id,
        skill
    FROM student_skills;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_companies AS
    SELECT 
        company_id,
        name,
        ROUND(CAST(REPLACE(REPLACE(REPLACE(min_cgpa, '/10', ''), '%', ''), ',', '') AS REAL), 2) AS min_cgpa,
        eligible_departments,
        role,
        package_lpa
    FROM companies;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_schedules AS
    SELECT 
        id,
        course_code,
        course_name,
        department,
        day_of_week,
        start_time,
        end_time,
        time_slot,
        room,
        instructor
    FROM schedules;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_admitted_students AS
    SELECT 
        id,
        student_id,
        branch,
        department,
        year,
        seat_type,
        sec,
        registration_number,
        student_name,
        gender,
        ROUND(CAST(REPLACE(cutoff, ',', '') AS REAL), 2) AS cutoff,
        allotted_category,
        semester,
        ROUND(CAST(REPLACE(REPLACE(REPLACE(cgpa, '/10', ''), '%', ''), ',', '') AS REAL), 2) AS cgpa,
        ROUND(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL), 1) AS attendance_percentage,
        technical_skills,
        placement_eligibility_status
    FROM admitted_students;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_imported_nominal_roll AS
    SELECT
        id,
        student_id,
        student_name,
        department,
        branch,
        year,
        semester,
        ROUND(CAST(REPLACE(REPLACE(REPLACE(cgpa, '/10', ''), '%', ''), ',', '') AS REAL), 2) AS cgpa,
        ROUND(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL), 1) AS attendance_percentage,
        technical_skills,
        placement_eligibility_status,
        library_dues,
        lab_clearance,
        hosteller_day_scholar,
        ROUND(CAST(REPLACE(cutoff, ',', '') AS REAL), 2) AS cutoff,
        sec,
        registration_number,
        gender,
        email,
        source_filename,
        sheet_name,
        import_batch_id
    FROM imported_nominal_roll;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_company_criteria AS
    SELECT 
        cc.company_id,
        cc.company_name,
        cc.role,
        cc.field,
        cc.operator,
        cc.value,
        cc.unit,
        cc.rule_type
    FROM company_criteria cc
    UNION ALL
    SELECT 
        c.company_id,
        c.name AS company_name,
        c.role,
        'cgpa' AS field,
        '>=' AS operator,
        CAST(c.min_cgpa AS TEXT) AS value,
        'grade_point' AS unit,
        'required' AS rule_type
    FROM companies c
    WHERE c.min_cgpa IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM company_criteria cc2 
          WHERE (cc2.company_id = c.company_id OR LOWER(cc2.company_name) = LOWER(c.name))
            AND (cc2.role = c.role OR cc2.role IS NULL)
            AND cc2.field = 'cgpa'
      )
    UNION ALL
    SELECT 
        c.company_id,
        c.name AS company_name,
        c.role,
        'department' AS field,
        'in' AS operator,
        c.eligible_departments AS value,
        'text' AS unit,
        'required' AS rule_type
    FROM companies c
    WHERE c.eligible_departments IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM company_criteria cc2 
          WHERE (cc2.company_id = c.company_id OR LOWER(cc2.company_name) = LOWER(c.name))
            AND (cc2.role = c.role OR cc2.role IS NULL)
            AND cc2.field = 'department'
      )
    UNION ALL
    SELECT 
        c.company_id,
        c.name AS company_name,
        c.role,
        'active_arrears' AS field,
        '==' AS operator,
        '0' AS value,
        'count' AS unit,
        'required' AS rule_type
    FROM companies c
    WHERE NOT EXISTS (
          SELECT 1 FROM company_criteria cc2 
          WHERE (cc2.company_id = c.company_id OR LOWER(cc2.company_name) = LOWER(c.name))
            AND (cc2.role = c.role OR cc2.role IS NULL)
            AND cc2.field IN ('active_arrears', 'arrears', 'standing_arrears')
    );
    """,
    """
    CREATE VIEW IF NOT EXISTS v_course_completion AS
    SELECT 
        id,
        student_id,
        course_code,
        course_name,
        credits_earned,
        grade,
        completion_status,
        completion_date
    FROM supp_course_completions;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_module_scores AS
    SELECT 
        id,
        student_id,
        module_code,
        module_title,
        score,
        max_score,
        percentage,
        assessment_date
    FROM supp_module_scores;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_project_grades AS
    SELECT 
        id,
        student_id,
        project_title,
        project_domain,
        grade,
        score_percentage,
        semester,
        evaluator
    FROM supp_project_grades;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_coding_challenges AS
    SELECT 
        id,
        student_id,
        platform,
        handle,
        problems_solved,
        rating,
        percentile,
        rank_tier,
        last_active_date
    FROM supp_coding_challenges;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_skill_proficiency AS
    SELECT 
        id,
        student_id,
        skill_name,
        skill_type,
        proficiency_level,
        proficiency_score,
        years_experience,
        verified
    FROM supp_skill_proficiency;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_project_experience AS
    SELECT 
        id,
        student_id,
        project_name,
        domain,
        role,
        duration_weeks,
        technologies_used,
        description,
        github_url
    FROM supp_project_experience;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_communication_rating AS
    SELECT 
        id,
        student_id,
        verbal_score,
        written_score,
        presentation_score,
        overall_rating,
        evaluator,
        evaluation_date
    FROM supp_communication_ratings;
    """,
    """
    CREATE VIEW IF NOT EXISTS v_module_catalog AS
    SELECT 
        module_id,
        module_code,
        title,
        description,
        department,
        credits,
        skills_covered,
        duration_hours
    FROM supp_module_catalog;
    """,
]

# Schema metadata catalog for canonical views
VIEW_SCHEMA_CATALOG: Dict[str, Dict[str, object]] = {
    "v_students": {
        "description": "Student profiles, academic departments, semester standing, and cumulative CGPA.",
        "keywords": ["student", "cgpa", "department", "semester", "email", "name", "gpa", "branch"],
        "columns": {
            "student_id": "Unique identifier for student (e.g., 'STU001', 'STU010')",
            "name": "Full name of the student",
            "department": "Academic department ('Computer Science', 'Electronics', 'Mechanical', 'Information Technology')",
            "semester": "Current semester number (1 to 8)",
            "cgpa": "Cumulative Grade Point Average (0.0 to 10.0)",
            "email": "Institutional email address",
        },
    },
    "v_attendance": {
        "description": "Per-course student attendance statistics, total conducted classes, attended classes, and percentage.",
        "keywords": ["attendance", "attended", "classes", "absent", "condonation", "detention", "percentage", "shortage"],
        "columns": {
            "id": "Internal unique attendance record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "course_code": "Course identifier (e.g., 'CS101', 'EC301', 'ME201')",
            "total_classes": "Total lecture/lab classes conducted",
            "attended_classes": "Number of classes attended by the student",
            "attendance_percentage": "Attendance percentage (0.0 to 100.0)",
        },
    },
    "v_grades": {
        "description": "Course grade history, credit values, and letter grades obtained by students.",
        "keywords": ["grade", "grades", "mark", "marks", "credits", "score", "course", "passed", "failed"],
        "columns": {
            "id": "Internal unique grade record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "course_code": "Course identifier (e.g., 'CS101', 'EC301')",
            "course_name": "Full name of the subject or course",
            "credits": "Credit weight of the course (integer > 0)",
            "grade": "Letter grade received ('S', 'A', 'B', 'C', 'D', 'E', 'U')",
            "semester": "Semester in which course was taken (1 to 8)",
        },
    },
    "v_student_skills": {
        "description": "Technical tools, programming languages, and proficiencies logged for each student.",
        "keywords": ["skill", "skills", "python", "sql", "java", "docker", "c++", "machine learning", "technolog"],
        "columns": {
            "id": "Internal unique skill record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "skill": "Technical skill name (e.g., 'Python', 'SQL', 'Docker')",
        },
    },
    "v_companies": {
        "description": "Campus recruiting companies, minimum CGPA eligibility cutoffs, allowed departments, job roles, and CTC package in LPA.",
        "keywords": ["company", "companies", "package", "ctc", "salary", "stipend", "role", "recruiter", "placement", "lpa", "cutoff"],
        "columns": {
            "company_id": "Company identifier (e.g., 'COMP001')",
            "name": "Full corporate name of recruiting company (e.g., 'TechNova Systems', 'CoreMech Dynamics')",
            "min_cgpa": "Minimum CGPA required to apply (0.0 to 10.0)",
            "eligible_departments": "Comma-separated list of permitted departments",
            "role": "Offered job designation (e.g., 'Software Engineer', 'Data Analyst')",
            "package_lpa": "Annual compensation offered in Lakhs Per Annum (REAL)",
        },
    },
    "v_schedules": {
        "description": "Weekly timetable and schedule for classes, classroom locations, time slots, and assigned instructors.",
        "keywords": ["schedule", "timetable", "class", "room", "instructor", "timing", "time", "day", "monday", "friday", "teach"],
        "columns": {
            "id": "Internal unique schedule record ID",
            "course_code": "Course identifier (e.g., 'CS101', 'EC301')",
            "course_name": "Full course title",
            "department": "Department offering the course",
            "day_of_week": "Day of lecture ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday')",
            "start_time": "Class start time in 24h format ('09:00')",
            "end_time": "Class end time in 24h format ('10:30')",
            "time_slot": "Formatted time duration ('09:00 - 10:30 AM')",
            "room": "Assigned classroom / laboratory number",
            "instructor": "Assigned professor or lecturer name",
        },
    },
    "v_admitted_students": {
        "description": "First-year admission roster (nominal roll), entrance cutoff marks, admission quota seat type, branch, and registration numbers.",
        "keywords": ["nominal roll", "admitted", "admission", "first year", "cutoff", "quota", "seat type", "branch", "registration number", "management quota", "govt quota"],
        "columns": {
            "id": "Internal unique record ID",
            "student_id": "Admitted student ID (e.g., 'STU_2026_001')",
            "branch": "Branch abbreviation ('CSE', 'ECE', 'MECH', 'IT', 'EEE', etc.)",
            "department": "Department full name",
            "year": "Academic admission year (e.g., '2026-2027')",
            "seat_type": "Admission quota ('Govt Quota', 'Management Quota')",
            "sec": "Assigned section ('A', 'B', 'C')",
            "registration_number": "University student registration number",
            "student_name": "Full name of the admitted student",
            "gender": "Gender ('M' or 'F')",
            "cutoff": "Admission entrance cutoff mark out of 200",
            "allotted_category": "Community reservation category ('OC', 'BC', 'MBC', 'SC', 'ST')",
            "semester": "Current semester standing (1)",
            "cgpa": "Current CGPA (if available)",
            "attendance_percentage": "Attendance percentage",
            "technical_skills": "Initial reported technical skills",
            "placement_eligibility_status": "Placement status note",
        },
    },
    "v_imported_nominal_roll": {
        "description": "Imported undergraduate nominal rolls across first, second, third, and fourth years, academic performance, attendance, library dues, lab clearance, hosteller status, and placement eligibility.",
        "keywords": ["imported", "nominal roll", "cohort", "year", "library dues", "lab clearance", "hosteller", "day scholar", "placement", "total student strength", "all cohorts", "strength"],
        "columns": {
            "id": "Internal unique record ID",
            "student_id": "Student identifier (e.g., 'STU_2026_0001', 'STU_2025_00001')",
            "student_name": "Full name of the student",
            "department": "Academic department name",
            "branch": "Branch abbreviation (e.g. 'CSE', 'ECE', 'MECH')",
            "year": "Academic year ('FIRST', 'SECOND', 'THIRD', 'FOURTH')",
            "semester": "Semester standing (1 to 8)",
            "cgpa": "Cumulative Grade Point Average (0.0 to 10.0)",
            "attendance_percentage": "Course attendance percentage (0.0 to 100.0)",
            "technical_skills": "Verified technical skills and competencies",
            "placement_eligibility_status": "Placement status ('Eligible for Corporate Drives', 'Conditional Eligibility ...')",
            "library_dues": "Library dues clearance status ('CLEAR', '1 Book Overdue')",
            "lab_clearance": "Laboratory clearance status ('COMPLETED', 'PENDING')",
            "hosteller_day_scholar": "Residence status ('HOSTELLER' or 'DAY SCHOLAR')",
            "cutoff": "Admission entrance cutoff mark",
            "sec": "Assigned section",
            "registration_number": "University registration number",
            "gender": "Gender ('MALE', 'FEMALE')",
            "email": "Institutional email address",
            "source_filename": "Uploaded workbook filename",
            "sheet_name": "Source branch sheet name",
            "import_batch_id": "Import transaction batch identifier",
        },
    },
    "v_company_criteria": {
        "description": "Company eligibility criteria rules across canonical fields (CGPA, department, arrears, 10th/12th, attendance, coding score, skills).",
        "keywords": ["criteria", "eligibility", "rule", "requirement", "minimum", "cutoff", "operator", "qualification"],
        "columns": {
            "company_id": "Company identifier (e.g. 'COMP001')",
            "company_name": "Full company name",
            "role": "Specific role designation or NULL if company-wide",
            "field": "Evaluated field (e.g. 'cgpa', 'department', 'active_arrears', 'skills')",
            "operator": "Comparison operator ('>=', '==', 'in', 'between', 'has_skill_level>=')",
            "value": "Threshold or target criterion value",
            "unit": "Measurement unit (e.g. 'grade_point', 'percentage', 'count', 'level')",
            "rule_type": "Rule requirement type ('required' or 'preferred')",
        },
    },
    "v_course_completion": {
        "description": "Course and degree requirement completion tracking, earned credits, completion date, and letter grade.",
        "keywords": ["course completion", "completed courses", "degree completion", "completed", "credits earned", "completion status"],
        "columns": {
            "id": "Internal unique completion record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "course_code": "Course identifier (e.g., 'CS101', 'CS201')",
            "course_name": "Full course title",
            "credits_earned": "Earned academic credits for completed course",
            "grade": "Final letter grade obtained",
            "completion_status": "Completion status ('Completed', 'In Progress', 'Dropped', 'Exempted')",
            "completion_date": "Date course requirement was completed (YYYY-MM-DD)",
        },
    },
    "v_module_scores": {
        "description": "Continuous modular evaluation scores and training assessment results.",
        "keywords": ["module score", "module scores", "assessment", "continuous assessment", "module test", "quiz", "training score"],
        "columns": {
            "id": "Internal unique assessment record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "module_code": "Module code (e.g., 'CS-MOD-01')",
            "module_title": "Full title of evaluated module",
            "score": "Score attained by student",
            "max_score": "Maximum attainable score",
            "percentage": "Assessment percentage (0.0 to 100.0)",
            "assessment_date": "Date of module assessment (YYYY-MM-DD)",
        },
    },
    "v_project_grades": {
        "description": "Semester and capstone project performance evaluations, domain classification, percentage score, and faculty evaluator.",
        "keywords": ["project grade", "project grades", "capstone", "project score", "project evaluation", "evaluator"],
        "columns": {
            "id": "Internal unique project grade ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "project_title": "Title of the academic or research project",
            "project_domain": "Domain or focus area (e.g., 'Cloud / Systems', 'Computer Vision')",
            "grade": "Letter grade assigned ('S', 'A', 'B', 'C')",
            "score_percentage": "Project score percentage (0.0 to 100.0)",
            "semester": "Semester project was evaluated (1 to 8)",
            "evaluator": "Faculty evaluator or jury panel member",
        },
    },
    "v_coding_challenges": {
        "description": "Competitive programming ratings, problems solved, rank tiers, and platform percentiles (LeetCode, CodeChef, HackerRank).",
        "keywords": ["coding challenge", "leetcode", "hackerrank", "codechef", "competitive programming", "rating", "problems solved", "percentile"],
        "columns": {
            "id": "Internal unique challenge record ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "platform": "Coding platform name ('LeetCode', 'CodeChef', 'HackerRank')",
            "handle": "Student competitive coding handle",
            "problems_solved": "Total number of algorithmic problems solved",
            "rating": "Competitive programming Elo rating",
            "percentile": "Global standing percentile (0.0 to 100.0)",
            "rank_tier": "Rank tier or badge ('Guardian', 'Knight', 'Gold', 'Silver')",
            "last_active_date": "Last recorded active contest/submission date",
        },
    },
    "v_skill_proficiency": {
        "description": "Structured skill inventory categorized by skill_type (language, framework, tool, soft) with ordinal proficiency levels.",
        "keywords": ["skill proficiency", "proficiency", "skill_type", "language", "framework", "tool", "soft skill", "years experience"],
        "columns": {
            "id": "Internal unique skill proficiency ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "skill_name": "Canonical skill name (e.g., 'Python', 'React', 'Docker', 'Communication')",
            "skill_type": "Skill classification ('language', 'framework', 'tool', 'soft')",
            "proficiency_level": "Ordinal proficiency level ('Beginner', 'Intermediate', 'Advanced', 'Expert')",
            "proficiency_score": "Ordinal rank score (1 to 4)",
            "years_experience": "Estimated years of hands-on experience",
            "verified": "Verification flag (1 if verified by assessment, 0 otherwise)",
        },
    },
    "v_project_experience": {
        "description": "Student project portfolio entries, industry domains, student roles, duration, technologies used, and code repository links.",
        "keywords": ["project experience", "portfolio", "projects built", "technologies used", "github", "project duration", "role in project"],
        "columns": {
            "id": "Internal unique project experience ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "project_name": "Name of the project",
            "domain": "Application domain (e.g., 'Fintech', 'Robotics')",
            "role": "Role performed by student (e.g., 'Lead Developer', 'Backend Engineer')",
            "duration_weeks": "Project implementation duration in weeks",
            "technologies_used": "Comma-separated list of technologies and libraries utilized",
            "description": "Summary of project architecture and achievements",
            "github_url": "Repository URL or project demonstration link",
        },
    },
    "v_communication_rating": {
        "description": "Placement soft skills and communication assessment rubric scores (verbal, written, presentation, overall).",
        "keywords": ["communication rating", "communication score", "verbal score", "written score", "presentation score", "soft skill rating"],
        "columns": {
            "id": "Internal unique communication rating ID",
            "student_id": "Student identifier referencing v_students.student_id",
            "verbal_score": "Verbal articulation score out of 10.0",
            "written_score": "Technical written score out of 10.0",
            "presentation_score": "Presentation delivery score out of 10.0",
            "overall_rating": "Overall composite communication rating out of 10.0",
            "evaluator": "Evaluator or placement panel name",
            "evaluation_date": "Date of communication assessment (YYYY-MM-DD)",
        },
    },
    "v_module_catalog": {
        "description": "Institutional training and elective module catalog with skills covered, syllabi descriptions, credits, and duration.",
        "keywords": ["module catalog", "supp_module_catalog", "modules", "training modules", "supplementary", "skill modules", "skills covered", "electives", "module credits", "curriculum"],
        "columns": {
            "module_id": "Unique module identifier (e.g., 'MOD_CS_01')",
            "module_code": "Canonical course module code (e.g., 'CS-MOD-01')",
            "title": "Full title of the module",
            "description": "Curriculum summary and key learning outcomes",
            "department": "Offering department ('Computer Science', 'Information Technology', 'General')",
            "credits": "Credit value of the module",
            "skills_covered": "Comma-separated list of core competencies and skills taught",
            "duration_hours": "Total classroom and lab instructional hours",
        },
    },
}

ALLOWED_VIEWS: Set[str] = set(VIEW_SCHEMA_CATALOG.keys())

ALLOWED_COLUMNS_BY_VIEW: Dict[str, Set[str]] = {
    view_name: set(meta["columns"].keys())
    for view_name, meta in VIEW_SCHEMA_CATALOG.items()
}

ALL_ALLOWED_COLUMNS: Set[str] = {
    col for cols in ALLOWED_COLUMNS_BY_VIEW.values() for col in cols
}

ALLOWED_FUNCTIONS: Set[str] = {
    "count",
    "avg",
    "sum",
    "min",
    "max",
    "lower",
    "upper",
    "round",
    "coalesce",
    "cast",
    "length",
    "trim",
}


def ensure_canonical_views(db_path: Optional[Path | str] = None) -> None:
    """Creates canonical views in the database if they do not already exist."""
    # Ensure supplementary tables exist first
    try:
        from app.database.supplementary import populate_supplementary_tables
        populate_supplementary_tables(db_path)
    except Exception as exc:
        logger.warning("Could not auto-populate supplementary tables: %s", exc)

    conn = get_db_connection(db_path)
    try:
        with conn:
            conn.execute("""
            CREATE TABLE IF NOT EXISTS company_criteria (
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
            for stmt in CANONICAL_VIEW_DEFINITIONS:
                conn.execute(stmt)
    finally:
        conn.close()

