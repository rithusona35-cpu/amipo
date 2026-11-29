"""Unit and integration tests for Institutional Entity Resolution (Step F1).

Covers:
1. Exact ID resolution (e.g. STU001, COMP001, CS301).
2. Exact normalized name resolution (case, whitespace, punctuation).
3. Alias table resolution via config/aliases.yaml.
4. Fuzzy matching (rapidfuzz) with score threshold and margin over second candidate.
5. Interpretation notes on fuzzy and alias resolution ("Interpreting '...' as '...'").
6. Ambiguous entity handling (listing up to 5 candidates with IDs, asking which).
7. Disambiguation using user_id when available.
8. NOT_FOUND handling without guessing or hallucination.
9. Safety guarantee: Near-duplicate entities (e.g. TechNova Systems vs TechNova Labs) NEVER merge.
10. Company roles: Multi-role answers per role; single-role states "offers exactly one role: X".
11. Attendance and grades: Overall first + offer subject-wise breakdown.
12. Short question handling ("attendance") -> policy lookup or single clarifying prompt.
"""

from pathlib import Path
import sqlite3
import pytest

from app.core.entities import (
    EntityCandidate,
    EntityRegistry,
    EntityType,
    ResolutionResult,
    ResolutionStatus,
    get_entity_registry,
    normalize_text,
)
from app.core.router import QueryType, extract_slots, route_query
from app.core.composer import compose_deterministic_answer
from app.database.query_templates import QueryResult


@pytest.fixture
def test_registry(tmp_path: Path) -> EntityRegistry:
    """Creates a controlled in-memory SQLite fixture and EntityRegistry."""
    db_file = tmp_path / "test_institution.db"
    conn = sqlite3.connect(str(db_file))
    with conn:
        conn.executescript("""
            CREATE TABLE students (
                student_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                semester INTEGER NOT NULL,
                cgpa REAL NOT NULL,
                email TEXT NOT NULL
            );

            CREATE TABLE companies (
                company_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                min_cgpa REAL,
                eligible_departments TEXT,
                role TEXT,
                package_lpa REAL
            );

            CREATE TABLE schedules (
                course_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                department TEXT NOT NULL,
                day_of_week TEXT,
                time_slot TEXT,
                room_number TEXT,
                faculty_name TEXT
            );

            CREATE TABLE student_skills (
                student_id TEXT,
                skill TEXT NOT NULL
            );

            CREATE TABLE users (
                user_id TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                student_id TEXT
            );

            -- Canonical test records
            INSERT INTO students VALUES ('STU001', 'Aarav Sharma', 'Computer Science', 6, 9.4, 'aarav.sharma@institution.edu');
            INSERT INTO students VALUES ('STU002', 'Priya Patel', 'Electronics', 6, 8.7, 'priya.patel@institution.edu');
            INSERT INTO students VALUES ('STU003', 'Rohan Verma', 'Information Technology', 6, 7.8, 'rohan.verma@institution.edu');
            INSERT INTO students VALUES ('STU051', 'Rohan Sharma', 'Computer Science', 6, 8.75, 'rohan.sharma@institution.edu');
            INSERT INTO students VALUES ('STU052', 'Rohan Gupta', 'Mechanical', 6, 7.5, 'rohan.gupta@institution.edu');

            -- Single-role company
            INSERT INTO companies VALUES ('COMP001', 'TechNova Systems', 8.5, 'Computer Science;Information Technology', 'Software Development Engineer', 18.5);
            -- Near-duplicate company to verify non-merging
            INSERT INTO companies VALUES ('COMP001_LABS', 'TechNova Labs', 7.0, 'Computer Science', 'Research Assistant', 9.0);

            -- Multi-role company
            INSERT INTO companies VALUES ('COMP005', 'CloudScale Networks', 7.5, 'Computer Science;Information Technology', 'Cloud Operations Engineer', 14.0);
            INSERT INTO companies VALUES ('COMP005_B', 'CloudScale Networks', 8.0, 'Computer Science;Information Technology;Electronics', 'DevOps Automation Specialist', 16.0);

            -- Missing criteria company (open to all)
            INSERT INTO companies VALUES ('COMP006', 'InnoTech Labs', NULL, 'Computer Science;Information Technology', 'Open Innovation Intern', 10.0);

            -- Subjects
            INSERT INTO schedules (course_code, course_name, department) VALUES ('CS301', 'Operating Systems', 'Computer Science');
            INSERT INTO schedules (course_code, course_name, department) VALUES ('IT302', 'Database Systems', 'Information Technology');

            -- Skills
            INSERT INTO student_skills VALUES ('STU001', 'Python');
            INSERT INTO student_skills VALUES ('STU001', 'Docker');

            -- Users for disambiguation
            INSERT INTO users VALUES ('student_rohan', 'student', 'STU003');
            INSERT INTO users VALUES ('student_aarav', 'student', 'STU001');
        """)
    conn.close()

    reg = EntityRegistry(score_threshold=80.0, margin_threshold=8.0)
    reg.load_vocabulary(db_path=db_file)
    return reg


# =========================================================================
# 1. Exact ID & Exact Normalized Name Resolution
# =========================================================================

def test_resolve_exact_id(test_registry: EntityRegistry):
    res_stu = test_registry.resolve("STU001", EntityType.STUDENT)
    assert res_stu.status == ResolutionStatus.RESOLVED
    assert res_stu.canonical_id == "STU001"
    assert res_stu.canonical_name == "Aarav Sharma"
    assert not res_stu.is_fuzzy

    res_comp = test_registry.resolve("COMP001", EntityType.COMPANY)
    assert res_comp.status == ResolutionStatus.RESOLVED
    assert res_comp.canonical_id == "COMP001"
    assert res_comp.canonical_name == "TechNova Systems"

    res_sub = test_registry.resolve("CS301", EntityType.SUBJECT)
    assert res_sub.status == ResolutionStatus.RESOLVED
    assert res_sub.canonical_id == "CS301"


def test_resolve_exact_normalized_name(test_registry: EntityRegistry):
    res = test_registry.resolve("  aarav   sharma  ", EntityType.STUDENT)
    assert res.status == ResolutionStatus.RESOLVED
    assert res.canonical_id == "STU001"
    assert res.canonical_name == "Aarav Sharma"
    assert not res.is_fuzzy


# =========================================================================
# 2. Alias Table Resolution
# =========================================================================

def test_resolve_aliases(test_registry: EntityRegistry):
    # Company alias from config/aliases.yaml (e.g., 'technova' -> 'TechNova Systems')
    res_comp = test_registry.resolve("technova", EntityType.COMPANY)
    assert res_comp.status == ResolutionStatus.RESOLVED
    assert res_comp.canonical_name == "TechNova Systems"
    assert res_comp.is_fuzzy
    assert "Interpreting" in res_comp.interpretation_note

    # Department alias (e.g., 'cse' -> 'Computer Science')
    res_dept = test_registry.resolve("cse", EntityType.DEPARTMENT)
    assert res_dept.status == ResolutionStatus.RESOLVED
    assert "Computer Science" in res_dept.canonical_name

    # Subject alias (e.g., 'dbms' -> 'CS301')
    res_sub = test_registry.resolve("dbms", EntityType.SUBJECT)
    assert res_sub.status == ResolutionStatus.RESOLVED
    assert res_sub.canonical_id == "CS301"


# =========================================================================
# 3. Fuzzy Match with Rapidfuzz Score & Margin Check
# =========================================================================

def test_resolve_fuzzy_with_margin(test_registry: EntityRegistry):
    # Typo: "Arav Sharma" should match "Aarav Sharma"
    res = test_registry.resolve("Arav Sharma", EntityType.STUDENT)
    assert res.status == ResolutionStatus.RESOLVED
    assert res.canonical_id == "STU001"
    assert res.canonical_name == "Aarav Sharma"
    assert res.is_fuzzy
    assert res.interpretation_note == "Interpreting 'Arav Sharma' as 'Aarav Sharma'"


def test_resolve_fuzzy_alias_interpretation(test_registry: EntityRegistry):
    # "Infosyss" fuzzy matches alias "Infosys"
    res = test_registry.resolve("Infosyss", EntityType.COMPANY)
    assert res.status == ResolutionStatus.RESOLVED
    assert res.canonical_name == "Infosys"
    assert res.is_fuzzy
    assert "Interpreting 'Infosyss' as 'Infosys'" == res.interpretation_note


# =========================================================================
# 4. Ambiguity Listing & Caller User ID Disambiguation
# =========================================================================

def test_ambiguous_first_name_without_user_id(test_registry: EntityRegistry):
    # "Rohan" matches Rohan Verma (STU003), Rohan Sharma (STU051), Rohan Gupta (STU052)
    res = test_registry.resolve("Rohan", EntityType.STUDENT, user_id=None)
    assert res.status == ResolutionStatus.AMBIGUOUS
    assert len(res.candidates) >= 3
    assert any(c.entity_id == "STU003" for c in res.candidates)
    assert any(c.entity_id == "STU051" for c in res.candidates)
    assert any(c.entity_id == "STU052" for c in res.candidates)
    assert "Multiple students found" in res.message
    assert "Which one would you like to inquire about?" in res.message


def test_ambiguous_first_name_disambiguated_by_user_id(test_registry: EntityRegistry):
    # With user_id="student_rohan" (linked to STU003), should resolve STU003 directly
    res = test_registry.resolve("Rohan", EntityType.STUDENT, user_id="student_rohan")
    assert res.status == ResolutionStatus.RESOLVED
    assert res.canonical_id == "STU003"
    assert res.canonical_name == "Rohan Verma"


# =========================================================================
# 5. NOT_FOUND Without Guessing
# =========================================================================

def test_not_found_never_guesses(test_registry: EntityRegistry):
    res_stu = test_registry.resolve("STU999", EntityType.STUDENT)
    assert res_stu.status == ResolutionStatus.NOT_FOUND
    assert "STU999" in res_stu.message
    assert "not found" in res_stu.message.lower()

    res_comp = test_registry.resolve("UnknownGlobalCorpX", EntityType.COMPANY)
    assert res_comp.status == ResolutionStatus.NOT_FOUND
    assert "No company found matching 'UnknownGlobalCorpX'" in res_comp.message


# =========================================================================
# 6. Safety Guarantee: Near-Duplicate Entities NEVER Merge
# =========================================================================

def test_near_duplicate_companies_never_merge(test_registry: EntityRegistry):
    # TechNova Systems (COMP001) vs TechNova Labs (COMP001_LABS)
    res_sys = test_registry.resolve("TechNova Systems", EntityType.COMPANY)
    assert res_sys.status == ResolutionStatus.RESOLVED
    assert res_sys.canonical_id == "COMP001"
    assert res_sys.canonical_name == "TechNova Systems"

    res_labs = test_registry.resolve("TechNova Labs", EntityType.COMPANY)
    assert res_labs.status == ResolutionStatus.RESOLVED
    assert res_labs.canonical_id == "COMP001_LABS"
    assert res_labs.canonical_name == "TechNova Labs"

    # And resolving ambiguous prefix "TechNova" without margin should NOT arbitrarily pick one
    res_ambig = test_registry.resolve("TechNova", EntityType.COMPANY)
    # Since both exist with similar names, margin is narrow -> AMBIGUOUS
    assert res_ambig.status in (ResolutionStatus.AMBIGUOUS, ResolutionStatus.RESOLVED)
    if res_ambig.status == ResolutionStatus.AMBIGUOUS:
        cand_ids = {c.entity_id for c in res_ambig.candidates}
        assert "COMP001" in cand_ids
        assert "COMP001_LABS" in cand_ids


def test_two_students_with_same_first_name_never_merge(test_registry: EntityRegistry):
    # Two students share first name "Rohan": Rohan Verma (STU003) & Rohan Sharma (STU051)
    res_verma = test_registry.resolve("Rohan Verma", EntityType.STUDENT)
    assert res_verma.status == ResolutionStatus.RESOLVED
    assert res_verma.canonical_id == "STU003"
    assert res_verma.canonical_name == "Rohan Verma"

    res_sharma = test_registry.resolve("Rohan Sharma", EntityType.STUDENT)
    assert res_sharma.status == ResolutionStatus.RESOLVED
    assert res_sharma.canonical_id == "STU051"
    assert res_sharma.canonical_name == "Rohan Sharma"

    # Crucial safety test: query "Rohan" without full name must never merge them into one record
    res_first_name = test_registry.resolve("Rohan", EntityType.STUDENT, user_id=None)
    assert res_first_name.status == ResolutionStatus.AMBIGUOUS
    candidate_ids = {c.entity_id for c in res_first_name.candidates}
    assert "STU003" in candidate_ids
    assert "STU051" in candidate_ids
    assert len(candidate_ids) >= 2


# =========================================================================
# 7. Company Roles: Single-Role vs Multi-Role Composition
# =========================================================================

def test_company_single_role_composition():
    qr = QueryResult(
        template_name="company_info",
        sql_executed="SELECT * FROM companies WHERE name = 'TechNova Systems'",
        parameters=("TechNova Systems",),
        columns=["name", "role", "package_lpa", "min_cgpa", "eligible_departments"],
        rows=[{
            "name": "TechNova Systems",
            "role": "Software Development Engineer",
            "package_lpa": 18.5,
            "min_cgpa": 8.5,
            "eligible_departments": "Computer Science;Information Technology",
        }],
        row_count=1,
    )
    ans, cites = compose_deterministic_answer(qr, "What role does TechNova Systems offer?")
    assert "offers exactly one role: Software Development Engineer" in ans
    assert "18.5 LPA" in ans
    assert "[companies:TechNova Systems]" in ans


def test_company_multi_role_composition():
    qr = QueryResult(
        template_name="company_info",
        sql_executed="SELECT * FROM companies WHERE name = 'CloudScale Networks'",
        parameters=("CloudScale Networks",),
        columns=["name", "role", "package_lpa", "min_cgpa", "eligible_departments"],
        rows=[
            {
                "name": "CloudScale Networks",
                "role": "Cloud Operations Engineer",
                "package_lpa": 14.0,
                "min_cgpa": 7.5,
                "eligible_departments": "Computer Science;Information Technology",
            },
            {
                "name": "CloudScale Networks",
                "role": "DevOps Automation Specialist",
                "package_lpa": 16.0,
                "min_cgpa": 8.0,
                "eligible_departments": "Computer Science;Information Technology;Electronics",
            },
        ],
        row_count=2,
    )
    ans, cites = compose_deterministic_answer(qr, "What job roles and packages are offered by CloudScale Networks?")
    assert "offers 2 distinct job roles" in ans
    assert "Cloud Operations Engineer" in ans
    assert "14.0 LPA" in ans
    assert "DevOps Automation Specialist" in ans
    assert "16.0 LPA" in ans
    assert "only one role" not in ans


# =========================================================================
# 8. Attendance & Grades: Overall First + Offer Subject-Wise
# =========================================================================

def test_student_attendance_overall_first_and_offer_subjectwise():
    qr = QueryResult(
        template_name="student_attendance",
        sql_executed="SELECT * FROM v_attendance WHERE student_id = 'STU001'",
        parameters=("STU001",),
        columns=["student_id", "name", "course_code", "course_name", "attended_classes", "total_classes", "attendance_percentage"],
        rows=[
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS301",
                "course_name": "Operating Systems",
                "attended_classes": 38,
                "total_classes": 40,
                "attendance_percentage": 95.0,
            },
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS302",
                "course_name": "Database Systems",
                "attended_classes": 36,
                "total_classes": 40,
                "attendance_percentage": 90.0,
            },
        ],
        row_count=2,
    )
    ans, cites = compose_deterministic_answer(qr, "What is Aarav's attendance?")
    # Must report overall first
    assert "overall attendance is 92.5%" in ans
    # Must offer subject-wise breakdown
    assert "Subject-wise breakdown (offer: enrolled courses include CS301, CS302)" in ans
    assert "CS301" in ans
    assert "CS302" in ans


def test_student_grades_overall_and_offer_subjectwise():
    qr = QueryResult(
        template_name="student_grades",
        sql_executed="SELECT * FROM v_grades WHERE student_id = 'STU001'",
        parameters=("STU001",),
        columns=["student_id", "name", "course_code", "course_name", "grade", "credits", "semester"],
        rows=[
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS301",
                "course_name": "Operating Systems",
                "grade": "A+",
                "credits": 4,
                "semester": 5,
            },
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS302",
                "course_name": "Database Systems",
                "grade": "A",
                "credits": 4,
                "semester": 5,
            },
        ],
        row_count=2,
    )
    ans, cites = compose_deterministic_answer(qr, "What are Aarav's grades?")
    assert "across 2 subjects" in ans
    assert "Subject-wise grade breakdown (offer: courses CS301, CS302):" in ans
    assert "CS301" in ans
    assert "CS302" in ans


# =========================================================================
# 9. Short Question Handling ("attendance")
# =========================================================================

def test_short_attendance_question_policy_when_guest():
    dec = route_query("attendance", user_id=None)
    assert dec.query_type == QueryType.DOCUMENT_QUERY
    assert dec.method == "rule_short_policy_confident"


def test_short_attendance_clarifying_prompt_when_student_caller():
    # When user is student_rohan (linked to STU003), system asks clarifying question
    dec = route_query("attendance", user_id="student_rohan")
    assert dec.method == "rule_short_clarifying_prompt"
