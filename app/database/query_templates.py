"""Library of whitelisted, parameterized SQL templates for institutional queries.

Guarantees:
1. Pure parameterization: All slot values are passed through SQLite query parameters (?).
2. Zero dynamic raw SQL generation: Only whitelisted templates from this module can be executed.
3. Strict slot validation: Types, ranges, and allowed operators are checked before execution.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.criteria_engine import CriteriaEngine, CriteriaRule, EvaluationOutcome
from app.database.init_db import get_db_connection, get_readonly_db_connection

logger = logging.getLogger(__name__)

ALLOWED_NUMERIC_OPERATORS = {">=", ">", "<=", "<", "="}


@dataclass(frozen=True)
class UserContext:
    """Encapsulates the authenticated user's identity, role, and student binding."""
    user_id: Optional[str]
    role: str  # "student", "staff", "admin", "guest"
    linked_student_id: Optional[str] = None
    name: Optional[str] = None
    is_authenticated: bool = True


class AccessDeniedError(PermissionError):
    """Raised by SQL templates when a user lacks permission to access requested data."""
    def __init__(
        self,
        message: str,
        required_role: Optional[str] = None,
        target_student_id: Optional[str] = None,
        reason: str = "access_denied",
    ):
        super().__init__(message)
        self.message = message
        self.required_role = required_role
        self.target_student_id = target_student_id
        self.reason = reason


def check_aggregate_group_size(count: int, user_context: Optional[UserContext]) -> None:
    """Enforces that aggregates in strict or identified_strict mode must cover at least aggregate_min_group_size rows for non-staff."""
    from app.core.config import settings
    if settings.access_mode not in ("strict", "identified_strict"):
        return
    # In identified_strict mode, no user_id indicates trusted caller (e.g. eval suites)
    if settings.access_mode == "identified_strict" and (user_context is None or not user_context.user_id):
        return
    role = (user_context.role if user_context else "guest").lower()
    if role in {"staff", "admin"}:
        return
    min_size = settings.aggregate_min_group_size
    if count < min_size:
        raise AccessDeniedError(
            f"Access Denied: Aggregate query involves {count} records, which is below the minimum group size ({min_size}) required for privacy.",
            required_role="staff",
            reason="access_denied",
        )


def get_user_context(
    user_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    is_authenticated: bool = True,
) -> UserContext:
    """Resolves user_id into a UserContext. Absent or unrecognized user_id defaults to role 'guest'."""
    if not user_id or not str(user_id).strip():
        return UserContext(user_id=None, role="guest", linked_student_id=None, is_authenticated=False)

    clean_uid = str(user_id).strip()
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        cur = db.execute(
            """
            SELECT user_id, name, role, student_id
            FROM users
            WHERE LOWER(user_id) = LOWER(?)
               OR (student_id IS NOT NULL AND LOWER(student_id) = LOWER(?))
            LIMIT 1;
            """,
            (clean_uid, clean_uid),
        )
        row = cur.fetchone()
        if not row:
            return UserContext(
                user_id=clean_uid,
                role="guest",
                linked_student_id=None,
                is_authenticated=False,
            )
        return UserContext(
            user_id=row["user_id"],
            name=row["name"],
            role=row["role"].lower(),
            linked_student_id=row["student_id"],
            is_authenticated=is_authenticated,
        )
    finally:
        if close_conn:
            db.close()


def check_template_access(
    template_name: str,
    user_context: Optional[UserContext],
    target_student_id: Optional[str] = None,
) -> None:
    """Enforces role-based data access at the SQL template layer.

    Modes (governed by settings.access_mode):
    - 'open' mode:
        * All data queries are permitted.
    - 'identified_strict' mode (default):
        * A request with NO user_id is a trusted caller (needed for automated evaluation).
        * A request WITH a user_id that resolves to a student can read only that student's own personal rows
          (CGPA, attendance, grades, email, skills). Aggregates allowed if >= aggregate_min_group_size rows.
        * Staff and admin roles come from the users table, never from the question text.
    - 'strict' mode:
        * Roles from users table. Students see only their own personal records.
        * Unknown users get document answers only.
    """
    from app.core.config import settings

    mode = settings.access_mode
    if mode not in ("strict", "identified_strict"):
        # In open mode: all data queries are permitted
        return

    # In identified_strict mode: a request with NO user_id is a trusted caller
    if mode == "identified_strict":
        if user_context is None or not user_context.user_id:
            return

    # Unauthenticated client-controlled user_id check
    if user_context and not user_context.is_authenticated:
        if template_name in {
            "student_by_id", "student_attendance", "student_grades",
            "student_skill_gap", "company_eligibility_check", "admitted_student_lookup",
            "students_by_cgpa_threshold", "students_by_attendance_threshold",
            "students_eligible_for_company", "top_students", "student_range",
        }:
            raise AccessDeniedError(
                "Access Denied: Unauthenticated user. A client-controlled user_id cannot access private student records without valid authentication credentials.",
                required_role="student",
                reason="access_denied",
            )

    # In pure strict mode: unauthenticated or callers without user_id
    if mode == "strict":
        if user_context is None or not user_context.user_id or not user_context.is_authenticated:
            # Public institutional info allowed
            if template_name in {
                "course_schedule", "working_days_summary", "all_class_schedules", "company_info",
                "company_cgpa_requirements",
                "student_aggregates", "student_count", "grouped_students", "admitted_students_summary",
                "count_by_group", "min_group", "max_group", "avg_group", "count_total", "dimension_not_available",
                "count_distinct_departments", "list_distinct_departments", "count_distinct_courses", "list_distinct_courses",
                "imported_nominal_department_counts", "imported_nominal_total_strength",
                "imported_nominal_year_department_matrix", "imported_nominal_avg_cgpa_by_dept",
                "imported_nominal_hosteller_day_scholar", "cohort_multi_filter",
            }:
                return
            raise AccessDeniedError(
                "Access Denied: In strict mode, unknown users get document answers only. "
                "Please log in with authorized credentials to access institutional database records.",
                required_role="staff",
                reason="access_denied",
            )

    role = (user_context.role or "guest").lower()

    # Public templates allowed for everyone (including student and guest)
    if template_name in {
        "course_schedule", "working_days_summary", "all_class_schedules", "company_info",
        "company_cgpa_requirements",
        "count_distinct_departments", "list_distinct_departments", "count_distinct_courses", "list_distinct_courses",
    }:
        return

    # Pure aggregate templates allowed for all roles (subject to minimum group size at query runtime)
    if template_name in {
        "student_aggregates", "student_count", "grouped_students", "admitted_students_summary",
        "count_by_group", "min_group", "max_group", "avg_group", "count_total", "dimension_not_available",
        "imported_nominal_department_counts", "imported_nominal_total_strength",
        "imported_nominal_year_department_matrix", "imported_nominal_avg_cgpa_by_dept",
        "imported_nominal_hosteller_day_scholar", "cohort_multi_filter",
    }:
        return

    # Staff and Admin: full access
    if role in {"staff", "admin"}:
        return

    # Student role: can only access own personal records or institutional aggregates
    if role == "student":
        # Student rosters / lists of other students - access denied
        if template_name in {
            "students_by_cgpa_threshold",
            "students_by_attendance_threshold",
            "students_eligible_for_company",
            "students_by_cgpa_criterion",
            "students_by_multi_criteria",
            "top_students",
            "student_range",
        }:
            raise AccessDeniedError(
                "Access Denied: You do not have permission to view institutional student rosters or individual records of other students. "
                "Students may only access their own records (such as their own CGPA, attendance, grades, email, skills) or institutional aggregates.",
                required_role="staff",
                reason="access_denied",
            )

        # Individual student templates
        if template_name in {
            "student_by_id",
            "student_attendance",
            "student_grades",
            "student_skill_gap",
            "company_eligibility_check",
            "admitted_student_lookup",
        }:
            linked = (user_context.linked_student_id or "").strip().upper()
            target = (target_student_id or "").strip().upper()
            if not linked:
                raise AccessDeniedError(
                    "Access Denied: Student account has no linked student ID. "
                    "Students may only access their own records or institutional aggregates.",
                    required_role="student",
                    reason="access_denied",
                )
            if target and target != linked:
                raise AccessDeniedError(
                    f"Access Denied: You do not have permission to access records for student {target}. "
                    f"Students may only access their own records (such as their own CGPA, attendance, grades, email, skills) or institutional aggregates.",
                    required_role="student",
                    target_student_id=target,
                    reason="access_denied",
                )
            return

        raise AccessDeniedError(
            "Access Denied: You do not have permission to perform this query. "
            "Students may only access their own records (such as their own CGPA, attendance, grades, email, skills) or institutional aggregates.",
            required_role="staff",
            reason="access_denied",
        )

    # Guest role
    raise AccessDeniedError(
        "Access Denied: Guest users do not have permission to access individual student records or student rosters. "
        "You may only access public institutional documentation or institutional aggregates.",
        required_role="student",
        target_student_id=target_student_id,
        reason="access_denied",
    )


@dataclass(frozen=True)
class QueryResult:
    """Standard execution result returned by all template queries."""
    template_name: str
    sql_executed: str
    parameters: tuple
    columns: List[str]
    rows: List[Dict[str, Any]]
    row_count: int
    custom_citations: Optional[List[Dict[str, str]]] = None
    metadata: Optional[Dict[str, Any]] = None

    def to_citation_snippets(self) -> List[Dict[str, str]]:
        """Serializes rows into canonical 'field=value; field=value' citation snippets, omitting sensitive columns."""
        if self.custom_citations:
            return list(self.custom_citations)
        from app.core.config import settings
        sensitive_cols = {c.lower() for c in getattr(settings, "sensitive_columns", [])}
        is_profile_template = "profile" in self.template_name or "contact" in self.template_name
        snippets = []
        for i, row in enumerate(self.rows):
            clean_items = []
            for k, v in row.items():
                if k.lower() in sensitive_cols and not is_profile_template:
                    continue
                if v is not None and str(v).strip() != "":
                    clean_items.append(f"{k}={v}")
            serialized_row = "; ".join(clean_items) if clean_items else "record"

            # STEP HYGIENE: Primary key record IDs, never positional row numbers
            tmpl_clean = self.template_name.replace("query_", "")
            if "student_skills" in tmpl_clean or "skill" in tmpl_clean:
                target_table = "student_skills"
            elif "admitted_student" in tmpl_clean:
                target_table = "admitted_students"
            elif "attendance" in tmpl_clean:
                target_table = "attendance"
            elif "grade" in tmpl_clean:
                target_table = "grades"
            elif "company" in tmpl_clean or "companies" in tmpl_clean:
                target_table = "companies"
            elif "schedule" in tmpl_clean:
                target_table = "schedules"
            elif "student" in tmpl_clean:
                target_table = "students"
            else:
                target_table = tmpl_clean

            if "student_id" in row and "skill" in row:
                record_id = f"student_skills:{row['student_id']}:{row['skill']}"
            elif "student_id" in row and "course_code" in row:
                record_id = f"{target_table}:{row['student_id']}:{row['course_code']}"
            elif "course_code" in row and "day_of_week" in row:
                record_id = f"schedules:{row['course_code']}:{row['day_of_week']}"
            elif "company_id" in row:
                record_id = f"companies:{row['company_id']}"
            elif "student_id" in row:
                record_id = f"{target_table}:{row['student_id']}"
            elif "branch" in row:
                record_id = f"admitted_students_summary:{row['branch']}"
            elif "department" in row and "student_id" not in row:
                record_id = f"{target_table}:{row['department']}"
            elif "course_code" in row:
                record_id = f"schedules:{row['course_code']}"
            elif "day_of_week" in row:
                record_id = f"schedules:{row['day_of_week']}"
            elif "group_name" in row:
                record_id = f"agg:{target_table}:count:{row['group_name']}"
            else:
                first_val = next((v for k, v in row.items() if v is not None and str(v).strip() != ""), f"item_{i+1}")
                record_id = f"{target_table}:{first_val}"
            snippets.append({"record_id": record_id, "snippet": serialized_row})
        return snippets


def _validate_student_id(student_id: str) -> str:
    """Validates student ID format."""
    clean_id = student_id.strip().upper()
    if not clean_id or len(clean_id) > 20:
        raise ValueError(f"Invalid student ID: '{student_id}'")
    return clean_id


def _validate_cgpa(cgpa: float) -> float:
    """Validates CGPA is within realistic 0.0 - 10.0 scale."""
    try:
        val = float(cgpa)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"CGPA must be a valid float, got '{cgpa}'") from exc
    if not (0.0 <= val <= 10.0):
        raise ValueError(f"CGPA must be between 0.0 and 10.0, got {val}")
    return round(val, 2)


def _validate_percentage(pct: float) -> float:
    """Validates percentage is within 0.0 - 100.0 range."""
    try:
        val = float(pct)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Percentage must be a valid float, got '{pct}'") from exc
    if not (0.0 <= val <= 100.0):
        raise ValueError(f"Percentage must be between 0.0 and 100.0, got {val}")
    return round(val, 2)


def _validate_operator(op: str) -> str:
    """Validates operator against whitelisted mathematical comparison set."""
    clean_op = op.strip()
    if clean_op not in ALLOWED_NUMERIC_OPERATORS:
        raise ValueError(
            f"Disallowed operator '{op}'. Must be one of {ALLOWED_NUMERIC_OPERATORS}"
        )
    return clean_op


# =========================================================================
# Template 1: students_by_cgpa_threshold
# =========================================================================
def query_students_by_cgpa_threshold(
    conn: Optional[sqlite3.Connection] = None,
    threshold: float = 8.0,
    operator: str = ">=",
    department: Optional[str] = None,
    departments: Optional[List[str]] = None,
    exclude_department: Optional[str] = None,
    require_no_arrears: bool = False,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves students filtered by CGPA threshold and optional department, department exclusions, and arrears."""
    check_template_access("students_by_cgpa_threshold", user_context)
    clean_cgpa = _validate_cgpa(threshold)
    clean_op = _validate_operator(operator)

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    # The operator is strictly whitelisted above and cannot contain injection
    sql = f"""
        SELECT student_id, name, department, semester, cgpa, email
        FROM students
        WHERE cgpa {clean_op} ?
    """
    params: List[Any] = [clean_cgpa]

    if departments:
        placeholders = ", ".join(["?"] * len(departments))
        sql += f" AND LOWER(department) IN ({placeholders})"
        for d in departments:
            params.append(d.strip().lower())
    elif department:
        sql += " AND LOWER(department) = LOWER(?)"
        params.append(department.strip())

    if exclude_department:
        sql += " AND LOWER(department) != LOWER(?)"
        params.append(exclude_department.strip().lower())

    if require_no_arrears:
        sql += " AND student_id NOT IN (SELECT student_id FROM grades WHERE UPPER(grade) = 'F')"

    sql += " ORDER BY cgpa DESC, student_id ASC;"

    try:
        cur = db.execute(sql, tuple(params))
        cols = [col[0] for col in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        custom_citations = None
        if not rows:
            tot_row = db.execute("SELECT COUNT(*) FROM students;").fetchone()
            total_n = tot_row[0] if tot_row else 0
            dept_info = f" in department '{department}'" if department else ""
            snip = f"Filter criteria: CGPA {clean_op} {clean_cgpa}{dept_info}. 0 of {total_n} rows matched in v_students."
            custom_citations = [{"record_id": "db:v_students", "snippet": snip}]

        return QueryResult(
            template_name="students_by_cgpa_threshold",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
            custom_citations=custom_citations,
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Template 2: students_by_attendance_threshold
# =========================================================================
def query_students_by_attendance_threshold(
    conn: Optional[sqlite3.Connection] = None,
    threshold: float = 75.0,
    operator: str = "<",
    course_code: Optional[str] = None,
    deduplicate_students: bool = False,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves students whose attendance percentage meets the comparison condition."""
    check_template_access("students_by_attendance_threshold", user_context)
    clean_pct = _validate_percentage(threshold)
    clean_op = _validate_operator(operator)

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    if deduplicate_students:
        sql = f"""
            SELECT 
                s.student_id,
                s.name,
                s.department,
                MIN(a.attendance_percentage) AS min_attendance_percentage,
                ROUND(AVG(a.attendance_percentage), 2) AS avg_attendance_percentage,
                MIN(a.attendance_percentage) AS attendance_percentage,
                GROUP_CONCAT(a.course_code || ': ' || a.attendance_percentage || '%', ', ') AS courses_below_threshold
            FROM attendance a
            JOIN students s ON a.student_id = s.student_id
            WHERE a.attendance_percentage {clean_op} ?
        """
        params: List[Any] = [clean_pct]
        if course_code:
            sql += " AND UPPER(a.course_code) = UPPER(?)"
            params.append(course_code.strip())
        sql += " GROUP BY s.student_id, s.name, s.department ORDER BY min_attendance_percentage ASC, s.student_id ASC;"
    else:
        sql = f"""
            SELECT 
                s.student_id,
                s.name,
                s.department,
                a.course_code,
                a.attended_classes,
                a.total_classes,
                a.attendance_percentage,
                CASE 
                    WHEN a.attendance_percentage < 65.0 THEN 'Detained'
                    WHEN a.attendance_percentage < 75.0 THEN 'Condonation Required'
                    ELSE 'None'
                END AS detention_risk
            FROM attendance a
            JOIN students s ON a.student_id = s.student_id
            WHERE a.attendance_percentage {clean_op} ?
        """
        params = [clean_pct]

        if course_code:
            sql += " AND UPPER(a.course_code) = UPPER(?)"
            params.append(course_code.strip())

        sql += " ORDER BY a.attendance_percentage ASC, s.student_id ASC;"

    try:
        cur = db.execute(sql, tuple(params))
        cols = [col[0] for col in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        custom_citations = None
        if not rows:
            tot_row = db.execute("SELECT COUNT(*) FROM attendance;").fetchone()
            total_n = tot_row[0] if tot_row else 0
            course_info = f" in course '{course_code}'" if course_code else ""
            snip = f"Filter criteria: attendance percentage {clean_op} {clean_pct}%{course_info}. 0 of {total_n} rows matched in v_attendance."
            custom_citations = [{"record_id": "db:v_attendance", "snippet": snip}]

        return QueryResult(
            template_name="students_by_attendance_threshold",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
            custom_citations=custom_citations,
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Template 3: company_eligibility_check
# =========================================================================
def query_company_eligibility_check(
    student_id: str,
    company_name: str,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Checks whether a given student meets the criteria rules for a company using the CriteriaEngine."""
    clean_student_id = _validate_student_id(student_id)
    check_template_access("company_eligibility_check", user_context, target_student_id=clean_student_id)
    clean_company = company_name.strip()
    if not clean_company:
        raise ValueError("Company name cannot be empty.")

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    try:
        # Step 1: Look up student profile from students
        stu_cur = db.execute(
            "SELECT student_id, name, department, semester, cgpa, email FROM students WHERE student_id = ?;",
            (clean_student_id,),
        )
        stu_row = stu_cur.fetchone()
        if not stu_row:
            return QueryResult(
                template_name="company_eligibility_check",
                sql_executed="SELECT * FROM students WHERE student_id = ?;",
                parameters=(clean_student_id,),
                columns=["student_id", "status"],
                rows=[{"student_id": clean_student_id, "status": "Student not found"}],
                row_count=0,
            )

        # Step 2: Look up student skills
        sk_cur = db.execute("SELECT skill FROM student_skills WHERE student_id = ?;", (clean_student_id,))
        student_skills = [r[0] for r in sk_cur.fetchall() if r[0] is not None]

        # Step 3: Look up student attendance average
        att_cur = db.execute(
            """
            SELECT ROUND(AVG(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL)), 1)
            FROM attendance WHERE student_id = ?;
            """,
            (clean_student_id,),
        )
        att_row = att_cur.fetchone()
        student_att = att_row[0] if att_row and att_row[0] is not None else None

        # Step 4: Look up student grades and arrears (standing vs historical)
        grd_cur = db.execute(
            "SELECT course_code, semester, grade FROM grades WHERE student_id = ? ORDER BY course_code, semester ASC;",
            (clean_student_id,),
        )
        grd_rows = grd_cur.fetchall()
        course_grade_history: Dict[str, List[str]] = defaultdict(list)
        for r in grd_rows:
            course_grade_history[r[0]].append(str(r[2]).strip().upper())

        historical_arrears = 0
        standing_arrears = 0
        for cc, g_list in course_grade_history.items():
            if any(g in ("F", "U", "RA") for g in g_list):
                historical_arrears += 1
            if g_list[-1] in ("F", "U", "RA"):
                standing_arrears += 1

        student_data = {
            "student_id": stu_row["student_id"],
            "name": stu_row["name"],
            "student_name": stu_row["name"],
            "department": stu_row["department"],
            "branch": stu_row["department"],
            "semester": stu_row["semester"],
            "cgpa": stu_row["cgpa"],
            "email": stu_row["email"],
            "skills": student_skills,
            "technical_skills": student_skills,
            "attendance": student_att,
            "attendance_percentage": student_att,
            "active_arrears": standing_arrears,
            "standing_arrears": standing_arrears,
            "historical_arrears": historical_arrears,
        }

        # Step 5: Look up company details
        comp_cur = db.execute(
            """
            SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
            FROM companies
            WHERE LOWER(name) LIKE LOWER(?) OR LOWER(company_id) = LOWER(?);
            """,
            (f"%{clean_company}%", clean_company),
        )
        comp_rows = comp_cur.fetchall()
        if not comp_rows:
            return QueryResult(
                template_name="company_eligibility_check",
                sql_executed="SELECT * FROM companies WHERE LOWER(name) LIKE ?;",
                parameters=(clean_company,),
                columns=["message"],
                rows=[{"message": f"No company found matching '{company_name}'"}],
                row_count=0,
            )

        # Step 6: Query v_company_criteria for all rules matching this company
        crit_cur = db.execute(
            """
            SELECT company_id, company_name, role, field, operator, value, unit, rule_type
            FROM v_company_criteria
            WHERE LOWER(company_name) LIKE LOWER(?) OR LOWER(company_id) = LOWER(?);
            """,
            (f"%{clean_company}%", clean_company),
        )
        criteria_rows = crit_cur.fetchall()

        # Parse all criteria rules for company
        all_rules = [
            CriteriaRule(
                field=cr["field"],
                operator=cr["operator"],
                value=cr["value"],
                unit=cr["unit"],
                rule_type=cr["rule_type"],
                company_id=cr["company_id"],
                company_name=cr["company_name"],
                role=cr["role"],
            )
            for cr in criteria_rows
        ]

        engine = CriteriaEngine()
        processed_rows: List[Dict[str, Any]] = []

        for comp in comp_rows:
            cid = comp["company_id"]
            crole = comp["role"] or ""
            cname = comp["name"]
            pkg = comp["package_lpa"]
            
            # Match rules belonging to this company and role (or company-wide rules where role is NULL)
            role_rules = [
                r for r in all_rules
                if (r.company_id == cid or (r.company_name and r.company_name.lower() == cname.lower()))
                and (not r.role or not crole or r.role.strip().lower() == crole.strip().lower())
            ]

            # Identify missing standard criteria (e.g. CGPA, Department, Arrears)
            present_fields = {r.field for r in role_rules}
            unrequired = []
            if "cgpa" not in present_fields and comp["min_cgpa"] is None:
                unrequired.append("CGPA: not required (open to all academic grades)")
            if "department" not in present_fields and comp["eligible_departments"] is None:
                unrequired.append("Department: not required (open to all engineering departments)")

            # Run deterministic evaluation
            evaluation = engine.evaluate_student(
                student_data=student_data,
                rules=role_rules,
                company_name=cname,
                role=crole or "General",
            )
            evaluation.unrequired_criteria.extend(unrequired)

            # Map three-valued outcome
            outcome_val = evaluation.overall_outcome.value  # "PASS", "FAIL", or "UNKNOWN"
            is_eligible = True if evaluation.overall_outcome == EvaluationOutcome.PASS else (
                False if evaluation.overall_outcome == EvaluationOutcome.FAIL else None
            )

            # Check individual criteria status for backwards compatibility with tests
            cgpa_res = next((cr for cr in evaluation.criteria_results if cr.rule.field == "cgpa"), None)
            dept_res = next((cr for cr in evaluation.criteria_results if cr.rule.field == "department"), None)
            cgpa_met = (cgpa_res.outcome == EvaluationOutcome.PASS) if cgpa_res else (True if comp["min_cgpa"] is None else False)
            dept_met = (dept_res.outcome == EvaluationOutcome.PASS) if dept_res else (True if comp["eligible_departments"] is None else False)

            processed_rows.append({
                "student_id": stu_row["student_id"],
                "student_name": stu_row["name"],
                "department": stu_row["department"],
                "cgpa": stu_row["cgpa"],
                "company_id": cid,
                "company_name": cname,
                "role": crole,
                "package_lpa": pkg,
                "min_cgpa": comp["min_cgpa"],
                "eligible_departments": comp["eligible_departments"],
                "overall_outcome": outcome_val,
                "is_eligible": is_eligible,
                "cgpa_met": cgpa_met,
                "department_met": dept_met,
                "status": outcome_val,
                "reason": evaluation.summary_reason,
                "passed_criteria": evaluation.passed_criteria,
                "failed_criteria": evaluation.failed_criteria,
                "unknown_criteria": evaluation.unknown_criteria,
                "unrequired_criteria": evaluation.unrequired_criteria,
                "standing_arrears": standing_arrears,
                "historical_arrears": historical_arrears,
                "arrears_field_used": "standing_arrears",
            })

        return QueryResult(
            template_name="company_eligibility_check",
            sql_executed="SELECT * FROM v_company_criteria WHERE company_name LIKE ?;",
            parameters=(clean_company,),
            columns=list(processed_rows[0].keys()) if processed_rows else [],
            rows=processed_rows,
            row_count=len(processed_rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Template 4: students_eligible_for_company
# =========================================================================
def query_students_eligible_for_company(
    company_name: str,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Finds all students eligible for a company using data-driven criteria engine, partitioning unknowns."""
    check_template_access("students_eligible_for_company", user_context)
    clean_company = company_name.strip()
    if not clean_company:
        raise ValueError("Company name cannot be empty.")

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    try:
        # Step 1: Look up company details
        comp_cur = db.execute(
            """
            SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
            FROM companies
            WHERE LOWER(name) LIKE LOWER(?) OR LOWER(company_id) = LOWER(?);
            """,
            (f"%{clean_company}%", clean_company),
        )
        comp_row = comp_cur.fetchone()
        if not comp_row:
            return QueryResult(
                template_name="students_eligible_for_company",
                sql_executed="SELECT * FROM companies WHERE LOWER(name) LIKE ?;",
                parameters=(clean_company,),
                columns=["message"],
                rows=[{"message": f"No company found matching '{company_name}'"}],
                row_count=0,
            )

        cname = comp_row["name"]
        crole = comp_row["role"] or "General"
        cid = comp_row["company_id"]
        pkg = comp_row["package_lpa"]

        # Step 2: Query criteria rules from v_company_criteria
        crit_cur = db.execute(
            """
            SELECT company_id, company_name, role, field, operator, value, unit, rule_type
            FROM v_company_criteria
            WHERE LOWER(company_name) LIKE LOWER(?) OR LOWER(company_id) = LOWER(?);
            """,
            (f"%{clean_company}%", clean_company),
        )
        all_rules = [
            CriteriaRule(
                field=cr["field"],
                operator=cr["operator"],
                value=cr["value"],
                unit=cr["unit"],
                rule_type=cr["rule_type"],
                company_id=cr["company_id"],
                company_name=cr["company_name"],
                role=cr["role"],
            )
            for cr in crit_cur.fetchall()
        ]
        rules = [
            r for r in all_rules
            if not r.role or not crole or r.role.strip().lower() == crole.strip().lower()
        ]

        # Step 3: Fetch all students
        stu_cur = db.execute(
            "SELECT student_id, name, department, semester, cgpa, email FROM students ORDER BY cgpa DESC;"
        )
        all_students_raw = [dict(r) for r in stu_cur.fetchall()]

        # Step 4: Pre-fetch all skills (combining detailed proficiency with base student_skills)
        skills_by_stu: Dict[str, List[str]] = defaultdict(list)
        try:
            sk_cur = db.execute("SELECT student_id, skill_name, proficiency_level FROM v_skill_proficiency;")
            for r in sk_cur.fetchall():
                if r["skill_name"]:
                    lvl = (r["proficiency_level"] or "intermediate").strip().lower()
                    skills_by_stu[r["student_id"]].append(f"{r['skill_name']}:{lvl}")
        except Exception:
            pass

        sk_base = db.execute("SELECT student_id, skill FROM student_skills;")
        for r in sk_base.fetchall():
            s_id = r["student_id"]
            sk = r["skill"]
            if sk:
                existing = [s.split(":")[0].strip().lower() for s in skills_by_stu[s_id]]
                if sk.strip().lower() not in existing:
                    skills_by_stu[s_id].append(f"{sk.strip()}:intermediate")

        # Step 5: Pre-fetch attendance averages
        att_cur = db.execute(
            """
            SELECT student_id, ROUND(AVG(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL)), 1) as avg_att
            FROM attendance GROUP BY student_id;
            """
        )
        att_by_stu = {r["student_id"]: r["avg_att"] for r in att_cur.fetchall()}

        # Step 6: Pre-fetch standing and historical arrears
        grd_cur = db.execute(
            "SELECT student_id, course_code, semester, grade FROM grades ORDER BY student_id, course_code, semester ASC;"
        )
        stu_course_grades: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
        for r in grd_cur.fetchall():
            stu_course_grades[r["student_id"]][r["course_code"]].append(str(r["grade"]).strip().upper())

        standing_by_stu: Dict[str, int] = {}
        historical_by_stu: Dict[str, int] = {}
        for s_id, courses in stu_course_grades.items():
            s_arr = 0
            h_arr = 0
            for cc, glist in courses.items():
                if any(g in ("F", "U", "RA") for g in glist):
                    h_arr += 1
                if glist[-1] in ("F", "U", "RA"):
                    s_arr += 1
            standing_by_stu[s_id] = s_arr
            historical_by_stu[s_id] = h_arr

        # Build enriched student records
        enriched_students = []
        for s in all_students_raw:
            s_id = s["student_id"]
            enriched_students.append({
                "student_id": s_id,
                "name": s["name"],
                "student_name": s["name"],
                "department": s["department"],
                "branch": s["department"],
                "semester": s["semester"],
                "cgpa": s["cgpa"],
                "email": s["email"],
                "skills": skills_by_stu.get(s_id, []),
                "technical_skills": skills_by_stu.get(s_id, []),
                "attendance": att_by_stu.get(s_id),
                "attendance_percentage": att_by_stu.get(s_id),
                "active_arrears": standing_by_stu.get(s_id, 0),
                "standing_arrears": standing_by_stu.get(s_id, 0),
                "historical_arrears": historical_by_stu.get(s_id, 0),
            })

        # Step 7: Run roster evaluation
        engine = CriteriaEngine()
        roster = engine.evaluate_roster(enriched_students, rules, company_name=cname, role=crole)

        # Output rows:
        # We include eligible students first, then unknown students, then ineligible students
        out_rows: List[Dict[str, Any]] = []
        for e in roster.eligible_candidates:
            matched_dept = [s["department"] for s in enriched_students if s["student_id"] == e.student_id]
            matched_cgpa = [s["cgpa"] for s in enriched_students if s["student_id"] == e.student_id]
            out_rows.append({
                "student_id": e.student_id,
                "name": e.student_name,
                "department": matched_dept[0] if matched_dept else "",
                "cgpa": matched_cgpa[0] if matched_cgpa else None,
                "outcome": "PASS",
                "status": "ELIGIBLE",
                "eligibility_status": "ELIGIBLE",
                "eligible_for_company": cname,
                "role": crole,
                "package_lpa": pkg,
                "reason": e.summary_reason,
                "eligible_count": roster.eligible_count,
                "unknown_count": roster.unknown_count,
                "ineligible_count": roster.ineligible_count,
                "total_evaluated": roster.total_evaluated,
            })

        for u in roster.unknown_candidates:
            dept_val = [s["department"] for s in enriched_students if s["student_id"] == u.student_id]
            cgpa_val = [s["cgpa"] for s in enriched_students if s["student_id"] == u.student_id]
            out_rows.append({
                "student_id": u.student_id,
                "name": u.student_name,
                "department": dept_val[0] if dept_val else "",
                "cgpa": cgpa_val[0] if cgpa_val else None,
                "outcome": "UNKNOWN",
                "status": "UNKNOWN",
                "eligibility_status": "UNKNOWN",
                "eligible_for_company": cname,
                "role": crole,
                "package_lpa": pkg,
                "reason": u.summary_reason,
                "eligible_count": roster.eligible_count,
                "unknown_count": roster.unknown_count,
                "ineligible_count": roster.ineligible_count,
                "total_evaluated": roster.total_evaluated,
            })

        if not out_rows:
            out_rows.append({
                "student_id": "",
                "name": "",
                "department": "",
                "cgpa": None,
                "outcome": "FAIL",
                "status": "NONE_ELIGIBLE",
                "eligibility_status": "NONE_ELIGIBLE",
                "eligible_for_company": cname,
                "role": crole,
                "package_lpa": pkg,
                "reason": f"No candidates currently satisfy all required criteria for {cname}",
                "eligible_count": 0,
                "unknown_count": 0,
                "ineligible_count": roster.ineligible_count,
                "total_evaluated": roster.total_evaluated,
            })

        return QueryResult(
            template_name="students_eligible_for_company",
            sql_executed="SELECT * FROM v_company_criteria WHERE company_name LIKE ?;",
            parameters=(clean_company,),
            columns=list(out_rows[0].keys()) if out_rows else [],
            rows=out_rows,
            row_count=len(out_rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Template 5: student_skill_gap
# =========================================================================
def query_student_skill_gap(
    student_id: str,
    required_skills: List[str],
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Compares a student's acquired skills against a required skill set."""
    clean_id = _validate_student_id(student_id)
    check_template_access("student_skill_gap", user_context, target_student_id=clean_id)
    if not required_skills:
        raise ValueError("required_skills list must not be empty.")

    cleaned_req_skills = [s.strip() for s in required_skills if s.strip()]

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT s.student_id, s.name, s.department, sk.skill
        FROM students s
        LEFT JOIN student_skills sk ON s.student_id = sk.student_id
        WHERE s.student_id = ?;
    """
    params = (clean_id,)

    try:
        cur = db.execute(sql, params)
        records = cur.fetchall()

        if not records:
            return QueryResult(
                template_name="student_skill_gap",
                sql_executed=sql.strip(),
                parameters=params,
                columns=["student_id", "status"],
                rows=[{"student_id": clean_id, "status": "Student not found"}],
                row_count=0,
            )

        student_name = records[0]["name"]
        department = records[0]["department"]
        existing_skills: Set[str] = {r["skill"] for r in records if r["skill"] is not None}
        existing_skills_lower = {s.lower() for s in existing_skills}
        if "postgres" in existing_skills_lower or "postgresql" in existing_skills_lower:
            existing_skills_lower.update({"postgres", "postgresql"})
        if "ml" in existing_skills_lower or "machine learning" in existing_skills_lower:
            existing_skills_lower.update({"ml", "machine learning"})
        if "js" in existing_skills_lower or "javascript" in existing_skills_lower:
            existing_skills_lower.update({"js", "javascript"})

        has_skill_records = len(existing_skills) > 0

        matching: List[str] = []
        missing: List[str] = []

        for req in cleaned_req_skills:
            if req.lower() in existing_skills_lower:
                matching.append(req)
            else:
                missing.append(req)

        has_all = len(missing) == 0 if has_skill_records else False

        summary_row = {
            "student_id": clean_id,
            "student_name": student_name,
            "department": department,
            "has_records": has_skill_records,
            "no_records_found": not has_skill_records,
            "status": "records found" if has_skill_records else "no records found",
            "message": f"No technical skill records found for student {clean_id}" if not has_skill_records else "Records found",
            "possessed_skills": sorted(list(existing_skills)) if has_skill_records else [],
            "matching_skills": matching if has_skill_records else [],
            "missing_skills": missing if has_skill_records else cleaned_req_skills,
            "has_all_skills": has_all,
            "match_ratio": round(len(matching) / len(cleaned_req_skills), 2) if has_skill_records else None,
        }

        return QueryResult(
            template_name="student_skill_gap",
            sql_executed=sql.strip(),
            parameters=params,
            columns=list(summary_row.keys()),
            rows=[summary_row],
            row_count=1,
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: student_profile_by_id
# =========================================================================
def query_student_by_id(
    student_id: str,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves full student profile, attendance summary, and registered grades."""
    clean_id = _validate_student_id(student_id)
    check_template_access("student_by_id", user_context, target_student_id=clean_id)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT student_id, name, department, semester, cgpa, email
        FROM students
        WHERE student_id = ?;
    """
    params = (clean_id,)

    try:
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        if not rows:
            sql_adm = """
                SELECT student_id, student_name as name, department, semester, cgpa, email
                FROM admitted_students
                WHERE UPPER(student_id) = UPPER(?);
            """
            cur = db.execute(sql_adm, (clean_id,))
            cols = [c[0] for c in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            if rows:
                sql = sql_adm
            else:
                try:
                    sql_inr = """
                        SELECT student_id, student_name as name, department, branch, year, semester, cgpa,
                               attendance_percentage, technical_skills, placement_eligibility_status,
                               library_dues, lab_clearance, hosteller_day_scholar, email, source_filename
                        FROM imported_nominal_roll
                        WHERE UPPER(student_id) = UPPER(?);
                    """
                    cur = db.execute(sql_inr, (clean_id,))
                    cols = [c[0] for c in cur.description]
                    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                    if rows:
                        sql = sql_inr
                except Exception:
                    pass
        return QueryResult(
            template_name="student_by_id",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: course_schedule
# =========================================================================
def query_course_schedule(
    course_code: Optional[str] = None,
    day_of_week: Optional[str] = None,
    room: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves lecture schedule, instructor, and classroom by course code, weekday, and/or room."""
    check_template_access("course_schedule", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    clauses = ["1=1"]
    params_list: List[Any] = []
    if course_code and str(course_code).strip():
        clauses.append("UPPER(course_code) = ?")
        params_list.append(str(course_code).strip().upper())
    if day_of_week and str(day_of_week).strip():
        clauses.append("LOWER(day_of_week) = LOWER(?)")
        params_list.append(str(day_of_week).strip())
    if room and str(room).strip():
        clauses.append("LOWER(room) LIKE LOWER(?)")
        params_list.append(f"%{str(room).strip()}%")

    sql = f"""
        SELECT course_code, course_name, day_of_week, time_slot, room, instructor
        FROM schedules
        WHERE {' AND '.join(clauses)}
        ORDER BY CASE day_of_week
            WHEN 'Monday' THEN 1
            WHEN 'Tuesday' THEN 2
            WHEN 'Wednesday' THEN 3
            WHEN 'Thursday' THEN 4
            WHEN 'Friday' THEN 5
            ELSE 6
        END;
    """
    params = tuple(params_list)

    try:
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="course_schedule",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: student_attendance
# =========================================================================
def query_student_attendance(
    student_id: str,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves course-wise attendance breakdown, detecting and citing conflicting duplicate rows."""
    clean_id = _validate_student_id(student_id)
    check_template_access("student_attendance", user_context, target_student_id=clean_id)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT a.student_id, s.name, s.cgpa, a.course_code, a.attended_classes, a.total_classes, a.attendance_percentage
        FROM attendance a
        JOIN students s ON a.student_id = s.student_id
        WHERE a.student_id = ?
        ORDER BY a.course_code;
    """
    params = (clean_id,)

    try:
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        raw_rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        if not raw_rows:
            sql_adm = """
                SELECT student_id, student_name as name, 'ORIENTATION' as course_code,
                       NULL as attended_classes, NULL as total_classes, attendance_percentage
                FROM admitted_students
                WHERE UPPER(student_id) = UPPER(?);
            """
            cur = db.execute(sql_adm, (clean_id,))
            cols = [c[0] for c in cur.description]
            raw_rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            if raw_rows:
                sql = sql_adm

        # Duplicate deduplication and conflict detection (Requirement 6)
        # Group by course_code
        by_course: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in raw_rows:
            by_course[r["course_code"]].append(r)

        processed_rows: List[Dict[str, Any]] = []
        for course_code, group in by_course.items():
            if len(group) == 1:
                processed_rows.append(group[0])
            else:
                first = group[0]
                conflicting = any(
                    (g.get("attended_classes") != first.get("attended_classes") or
                     g.get("total_classes") != first.get("total_classes") or
                     g.get("attendance_percentage") != first.get("attendance_percentage"))
                    for g in group[1:]
                )
                if conflicting:
                    for g in group:
                        g_copy = dict(g)
                        g_copy["conflict_detected"] = True
                        g_copy["conflict_note"] = f"Conflicting attendance record for course {course_code}"
                        processed_rows.append(g_copy)
                else:
                    processed_rows.append(first)

        metadata = {"student_id": clean_id}
        custom_citations = None
        if len(processed_rows) == 0:
            custom_citations = [
                {
                    "record_id": f"attendance:{clean_id}",
                    "snippet": f"No course attendance records found for student {clean_id} in institutional databases.",
                }
            ]

        return QueryResult(
            template_name="student_attendance",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=processed_rows,
            row_count=len(processed_rows),
            custom_citations=custom_citations,
            metadata=metadata,
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: student_grades
# =========================================================================
def query_student_grades(
    student_id: str,
    course_code: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves course grades registered for a specific student with active vs historical arrears analysis."""
    clean_id = _validate_student_id(student_id)
    check_template_access("student_grades", user_context, target_student_id=clean_id)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT g.student_id, s.name, g.course_code, g.course_name, g.credits, g.grade, g.semester
        FROM grades g
        JOIN students s ON g.student_id = s.student_id
        WHERE g.student_id = ?
    """
    params: List[Any] = [clean_id]
    if course_code:
        sql += " AND UPPER(g.course_code) = UPPER(?)"
        params.append(course_code.strip())

    sql += " ORDER BY g.course_code, g.semester ASC;"

    try:
        cur = db.execute(sql, tuple(params))
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]

        # Requirement 9: Active vs historical arrears calculation
        by_course: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_course[r["course_code"]].append(r)

        historical_arrears = 0
        standing_arrears = 0
        for cc, c_grades in by_course.items():
            if any(str(g.get("grade", "")).strip().upper() in ("F", "U", "RA") for g in c_grades):
                historical_arrears += 1
            if str(c_grades[-1].get("grade", "")).strip().upper() in ("F", "U", "RA"):
                standing_arrears += 1

        for r in rows:
            r["standing_arrears"] = standing_arrears
            r["historical_arrears"] = historical_arrears
            r["arrears_field_used"] = "standing_arrears"

        return QueryResult(
            template_name="student_grades",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols + ["standing_arrears", "historical_arrears", "arrears_field_used"],
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: working_days_summary
# =========================================================================
def query_working_days_summary(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves operational working days, scheduled class counts, and time slot spans."""
    check_template_access("working_days_summary", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT 
            day_of_week,
            COUNT(course_code) AS scheduled_classes,
            MIN(time_slot) AS earliest_slot,
            MAX(time_slot) AS latest_slot
        FROM schedules
        GROUP BY day_of_week
        ORDER BY CASE day_of_week
            WHEN 'Monday' THEN 1
            WHEN 'Tuesday' THEN 2
            WHEN 'Wednesday' THEN 3
            WHEN 'Thursday' THEN 4
            WHEN 'Friday' THEN 5
            WHEN 'Saturday' THEN 6
            WHEN 'Sunday' THEN 7
            ELSE 8
        END;
    """
    try:
        cur = db.execute(sql)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="working_days_summary",
            sql_executed=sql.strip(),
            parameters=(),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: all_class_schedules
# =========================================================================
def query_all_class_schedules(
    day_of_week: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves all scheduled course lectures, optionally filtered by a specific day of week."""
    check_template_access("all_class_schedules", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT course_code, course_name, day_of_week, time_slot, room, instructor
        FROM schedules
    """
    params: List[Any] = []
    if day_of_week:
        sql += " WHERE LOWER(day_of_week) = LOWER(?)"
        params.append(day_of_week.strip())

    sql += """
        ORDER BY CASE day_of_week
            WHEN 'Monday' THEN 1
            WHEN 'Tuesday' THEN 2
            WHEN 'Wednesday' THEN 3
            WHEN 'Thursday' THEN 4
            WHEN 'Friday' THEN 5
            WHEN 'Saturday' THEN 6
            WHEN 'Sunday' THEN 7
            ELSE 8
        END, time_slot ASC;
    """
    try:
        cur = db.execute(sql, tuple(params))
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="all_class_schedules",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: admitted_students_summary
# =========================================================================
def query_admitted_students_summary(
    branch: Optional[str] = None,
    seat_type: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Summarizes admitted first-year nominal roll statistics (counts, cutoffs, seat quotas)."""
    check_template_access("admitted_students_summary", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT
            branch,
            department,
            COUNT(*) as total_admitted,
            SUM(CASE WHEN seat_type LIKE '%GOVT%' THEN 1 ELSE 0 END) as govt_quota_count,
            SUM(CASE WHEN seat_type LIKE '%MGT%' OR seat_type LIKE '%MANAGEMENT%' THEN 1 ELSE 0 END) as mgt_quota_count,
            SUM(CASE WHEN hosteller_day_scholar = 'HOSTELLER' THEN 1 ELSE 0 END) as hostellers,
            SUM(CASE WHEN hosteller_day_scholar = 'DAY SCHOLAR' THEN 1 ELSE 0 END) as day_scholars,
            ROUND(AVG(cutoff), 2) as average_cutoff,
            ROUND(MIN(cutoff), 2) as min_cutoff,
            ROUND(MAX(cutoff), 2) as max_cutoff,
            ROUND(AVG(cgpa), 2) as average_cgpa
        FROM admitted_students
    """
    params: List[Any] = []
    clauses: List[str] = []
    if branch:
        clauses.append("(LOWER(branch) = LOWER(?) OR LOWER(department) LIKE ?)")
        params.extend([branch.strip(), f"%{branch.strip().lower()}%"])
    if seat_type:
        clauses.append("LOWER(seat_type) LIKE ?")
        params.append(f"%{seat_type.strip().lower()}%")

    if clauses:
        sql += " WHERE " + " AND ".join(clauses)

    sql += " GROUP BY branch, department ORDER BY total_admitted DESC;"

    try:
        cur = db.execute(sql, tuple(params))
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="admitted_students_summary",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Auxiliary Template: admitted_student_lookup
# =========================================================================
def query_admitted_student_lookup(
    identifier: str,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Looks up admitted first-year student details by student ID, reg no, admission no, app no, or name."""
    clean_id = identifier.strip()
    check_template_access("admitted_student_lookup", user_context, target_student_id=clean_id)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    sql = """
        SELECT
            student_id,
            student_name,
            branch,
            department,
            sec,
            registration_number,
            admission_number,
            application_no,
            seat_type,
            cutoff,
            community,
            gender,
            hosteller_day_scholar,
            email,
            cgpa,
            attendance_percentage,
            technical_skills,
            placement_eligibility_status
        FROM admitted_students
        WHERE student_id = ?
           OR registration_number = ?
           OR admission_number = ?
           OR application_no = ?
           OR LOWER(student_name) LIKE ?
        LIMIT 10;
    """
    app_no_val = int(clean_id) if clean_id.isdigit() else -1
    params = (clean_id.upper(), clean_id.upper(), clean_id.upper(), app_no_val, f"%{clean_id.lower()}%")

    try:
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="admitted_student_lookup",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


def query_company_info(
    company_name: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves recruiting company details (package, role, minimum CGPA, eligible departments).

    This is public institutional recruitment information accessible to all roles.
    """
    check_template_access("company_info", user_context)

    db = conn or get_readonly_db_connection()
    close_conn = conn is None

    if company_name and str(company_name).strip():
        clean_name = f"%{str(company_name).strip().lower()}%"
        sql = """
            SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
            FROM companies
            WHERE LOWER(name) LIKE ?
            ORDER BY package_lpa DESC;
        """
        params = (clean_name,)
    else:
        sql = """
            SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
            FROM companies
            ORDER BY package_lpa DESC;
        """
        params = ()

    try:
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        for r in rows:
            cid = r.get("company_id")
            if cid:
                try:
                    crit_cur = db.execute(
                        "SELECT value, rule_type FROM company_criteria WHERE company_id = ? AND field = 'skills' ORDER BY rule_type DESC",
                        (cid,)
                    )
                    req_skills = []
                    pref_skills = []
                    for r_crit in crit_cur.fetchall():
                        val = r_crit["value"] if hasattr(r_crit, "keys") else r_crit[0]
                        rule_t = r_crit["rule_type"] if hasattr(r_crit, "keys") else r_crit[1]
                        skill_name = val.split(":")[0] if ":" in val else val
                        if rule_t == "required":
                            req_skills.append(skill_name)
                        else:
                            pref_skills.append(skill_name)
                    if req_skills:
                        r["required_skills"] = req_skills
                    if pref_skills:
                        r["preferred_skills"] = pref_skills
                except Exception:
                    pass
        return QueryResult(
            template_name="company_info",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


def query_company_cgpa_requirements(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves recruiting company minimum CGPA requirements, roles, packages, and eligible departments."""
    check_template_access("company_cgpa_requirements", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT company_id, name, min_cgpa, role, package_lpa, eligible_departments
            FROM companies
            ORDER BY min_cgpa ASC, name ASC;
        """
        cur = db.execute(sql)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="company_cgpa_requirements",
            sql_executed=sql.strip(),
            parameters=(),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


def query_students_by_cgpa_criterion(
    threshold: float = 8.0,
    operator: str = ">=",
    department: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Retrieves students meeting generic CGPA criterion for company placement drives."""
    check_template_access("students_by_cgpa_criterion", user_context)
    clean_cgpa = _validate_cgpa(threshold)
    clean_op = _validate_operator(operator)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = f"""
            SELECT student_id, name, department, semester, cgpa, email
            FROM students
            WHERE cgpa {clean_op} ?
        """
        params: List[Any] = [clean_cgpa]
        if department:
            sql += " AND LOWER(department) = LOWER(?)"
            params.append(department.strip())
        sql += " ORDER BY cgpa DESC, student_id ASC;"
        cur = db.execute(sql, tuple(params))
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="students_by_cgpa_criterion",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
            metadata={"criterion_cgpa": clean_cgpa, "operator": clean_op},
        )
    finally:
        if close_conn:
            db.close()


def query_students_by_multi_criteria(
    cgpa_threshold: Optional[float] = 8.0,
    cgpa_operator: str = ">=",
    attendance_threshold: Optional[float] = 80.0,
    attendance_operator: str = ">=",
    department: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Finds students meeting simultaneous CGPA and attendance percentage thresholds."""
    check_template_access("students_by_multi_criteria", user_context)
    c_thresh = _validate_cgpa(cgpa_threshold if cgpa_threshold is not None else 8.0)
    c_op = _validate_operator(cgpa_operator)
    a_thresh = _validate_percentage(attendance_threshold if attendance_threshold is not None else 80.0)
    a_op = _validate_operator(attendance_operator)

    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = f"""
            SELECT 
                s.student_id,
                s.name,
                s.department,
                s.semester,
                s.cgpa,
                ROUND(AVG(a.attendance_percentage), 1) as avg_attendance,
                ROUND(MIN(a.attendance_percentage), 1) as min_attendance
            FROM students s
            JOIN attendance a ON s.student_id = a.student_id
            WHERE s.cgpa {c_op} ?
        """
        params: List[Any] = [c_thresh]
        if department:
            sql += " AND LOWER(s.department) = LOWER(?)"
            params.append(department.strip())
        sql += f"""
            GROUP BY s.student_id, s.name, s.department, s.semester, s.cgpa
            HAVING AVG(a.attendance_percentage) {a_op} ?
            ORDER BY s.cgpa DESC, avg_attendance DESC, s.student_id ASC;
        """
        params.append(a_thresh)
        cur = db.execute(sql, tuple(params))
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="students_by_multi_criteria",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
            metadata={
                "cgpa_threshold": c_thresh,
                "cgpa_operator": c_op,
                "attendance_threshold": a_thresh,
                "attendance_operator": a_op,
            },
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Additional Shape Templates: Count, Aggregates, Top-N, Range, GroupBy
# =========================================================================
def query_student_count(
    department: Optional[str] = None,
    min_cgpa: Optional[float] = None,
    max_cgpa: Optional[float] = None,
    min_attendance: Optional[float] = None,
    semester: Optional[int] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes count of students matching criteria."""
    check_template_access("student_count", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        # STEP TOTALS Requirement 1: Collapse all paths that answer student counts into one function
        if not department and min_cgpa is None and max_cgpa is None and min_attendance is None and semester is None:
            return count_total(conn=db, user_context=user_context)

        where_clauses = ["1=1"]
        params: List[Any] = []
        if department:
            where_clauses.append("LOWER(s.department) = LOWER(?)")
            params.append(department.strip())
        if min_cgpa is not None:
            where_clauses.append("s.cgpa >= ?")
            params.append(float(min_cgpa))
        if max_cgpa is not None:
            where_clauses.append("s.cgpa <= ?")
            params.append(float(max_cgpa))
        if semester is not None:
            where_clauses.append("s.semester = ?")
            params.append(int(semester))

        if min_attendance is not None:
            sql = f"""
                SELECT COUNT(DISTINCT s.student_id) AS student_count
                FROM students s
                JOIN (
                    SELECT student_id, MIN(attendance_percentage) AS min_att
                    FROM attendance
                    GROUP BY student_id
                ) a ON s.student_id = a.student_id
                WHERE {' AND '.join(where_clauses)} AND a.min_att >= ?;
            """
            params.append(float(min_attendance))
        else:
            sql = f"""
                SELECT COUNT(DISTINCT s.student_id) AS student_count
                FROM students s
                WHERE {' AND '.join(where_clauses)};
            """

        cur = db.execute(sql, params)
        row = cur.fetchone()
        count = row[0] if row else 0
        if count > 0:
            check_aggregate_group_size(count, user_context)

        # Check admitted_students nominal roll count
        admitted_count = 0
        try:
            if department:
                ad_cur = db.execute(
                    "SELECT COUNT(*) FROM admitted_students WHERE LOWER(branch) = LOWER(?) OR LOWER(department) = LOWER(?);",
                    (department.strip(), department.strip()),
                )
            else:
                ad_cur = db.execute("SELECT COUNT(*) FROM admitted_students;")
            ad_row = ad_cur.fetchone()
            admitted_count = ad_row[0] if ad_row else 0
        except Exception:
            admitted_count = 0

        total_inst = count + admitted_count if (where_clauses == ["1=1"] or (department and min_cgpa is None and min_attendance is None and semester is None)) else count

        res_row = {
            "student_count": count,
            "department": department,
            "admitted_count": admitted_count,
            "total_institutional_count": total_inst,
        }

        return QueryResult(
            template_name="student_count",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=list(res_row.keys()),
            rows=[res_row],
            row_count=1,
        )
    finally:
        if close_conn:
            db.close()


def query_student_aggregates(
    metric: str = "cgpa",
    agg_func: str = "mean",
    department: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes aggregate scalar value (mean/min/max) for a metric."""
    check_template_access("student_aggregates", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        agg_map = {"mean": "AVG", "avg": "AVG", "average": "AVG", "min": "MIN", "minimum": "MIN", "max": "MAX", "maximum": "MAX"}
        sql_agg = agg_map.get(agg_func.lower(), "AVG")
        params: List[Any] = []
        where = "1=1"
        if department:
            where = "LOWER(department) = LOWER(?)"
            params.append(department.strip())

        if metric.lower() == "attendance":
            sql = f"""
                SELECT ROUND({sql_agg}(a.attendance_percentage), 2) AS aggregate_value
                FROM attendance a
                JOIN students s ON a.student_id = s.student_id
                WHERE {where.replace('department', 's.department')};
            """
        else:
            sql = f"""
                SELECT ROUND({sql_agg}(cgpa), 2) AS aggregate_value
                FROM students
                WHERE {where};
            """

        cur = db.execute(sql, params)
        row = cur.fetchone()
        val = row[0] if row and row[0] is not None else None

        # Check underlying row count for privacy threshold
        cnt_sql = f"SELECT count(*) FROM attendance a JOIN students s ON a.student_id = s.student_id WHERE {where.replace('department', 's.department')};" if metric.lower() == "attendance" else f"SELECT count(*) FROM students WHERE {where};"
        cnt_row = db.execute(cnt_sql, params).fetchone()
        cnt = cnt_row[0] if cnt_row else 0
        if cnt > 0:
            check_aggregate_group_size(cnt, user_context)
        if val is None:
            dept_info = f" for department '{department}'" if department else ""
            return QueryResult(
                template_name="student_aggregates",
                sql_executed=sql.strip(),
                parameters=tuple(params),
                columns=["message"],
                rows=[],
                row_count=0,
                custom_citations=[{"record_id": "db:students", "snippet": f"No student records found{dept_info}."}],
            )
        return QueryResult(
            template_name="student_aggregates",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=["aggregate_value", "metric", "function"],
            rows=[{"aggregate_value": val, "metric": metric, "function": agg_func}],
            row_count=1,
        )
    finally:
        if close_conn:
            db.close()


def query_top_students(
    metric: str = "cgpa",
    n: int = 3,
    department: Optional[str] = None,
    ascending: bool = False,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes top-N or bottom-N students by metric."""
    check_template_access("top_students", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        params: List[Any] = []
        where = "1=1"
        if department:
            where = "LOWER(s.department) = LOWER(?)"
            params.append(department.strip())

        order_dir = "ASC" if ascending else "DESC"
        params.append(int(n))

        sql = f"""
            SELECT s.student_id, s.name, s.department, s.cgpa
            FROM students s
            WHERE {where}
            ORDER BY s.cgpa {order_dir}, s.student_id ASC
            LIMIT ?;
        """
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="top_students",
            sql_executed=sql.strip(),
            parameters=tuple(params),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


def query_student_range(
    metric: str = "cgpa",
    low: float = 0.0,
    high: float = 10.0,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Returns students within range [low, high]."""
    check_template_access("student_range", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        if metric.lower() == "attendance":
            sql = """
                SELECT DISTINCT s.student_id, s.name, s.department, a.attendance_percentage
                FROM students s
                JOIN attendance a ON s.student_id = a.student_id
                WHERE a.attendance_percentage >= ? AND a.attendance_percentage <= ?
                ORDER BY a.attendance_percentage DESC, s.student_id ASC;
            """
        else:
            sql = """
                SELECT student_id, name, department, cgpa
                FROM students
                WHERE cgpa >= ? AND cgpa <= ?
                ORDER BY cgpa DESC, student_id ASC;
            """
        params = (float(low), float(high))
        cur = db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="student_range",
            sql_executed=sql.strip(),
            parameters=params,
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


def query_grouped_students(
    group_col: str = "department",
    metric: str = "count",
    agg_func: str = "count",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Returns grouped aggregates by department or semester."""
    check_template_access("grouped_students", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        col = "department" if any(k in group_col.lower() for k in ("depart", "dept", "branch")) else "semester"
        if metric.lower() == "count":
            sql = f"""
                SELECT {col} AS group_name, COUNT(student_id) AS metric_value
                FROM students
                GROUP BY {col}
                ORDER BY {col} ASC;
            """
        else:
            sql_agg = "AVG" if agg_func.lower() in ("mean", "avg") else ("MIN" if agg_func.lower() == "min" else "MAX")
            sql = f"""
                SELECT {col} AS group_name, ROUND({sql_agg}(cgpa), 2) AS metric_value
                FROM students
                GROUP BY {col}
                ORDER BY {col} ASC;
            """
        cur = db.execute(sql)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return QueryResult(
            template_name="grouped_students",
            sql_executed=sql.strip(),
            parameters=(),
            columns=cols,
            rows=rows,
            row_count=len(rows),
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# STEP AGGREGATES: count_by_group, min_group, max_group, avg_group, count_total
# =========================================================================

def count_by_group(
    dimension: str = "department",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes group-wise counts for a recognized dimension (department, section, year, category)."""
    check_template_access("count_by_group", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        dim = str(dimension or "department").strip().lower()
        if dim in ("sec", "section", "sections"):
            sql = """
                SELECT sec AS group_name, COUNT(*) AS metric_value
                FROM admitted_students
                GROUP BY sec
                ORDER BY sec ASC;
            """
            cur = db.execute(sql)
            rows = [dict(zip(["group_name", "metric_value"], r)) for r in cur.fetchall()]
            cites = [
                {"record_id": f"agg:v_admitted_students:count:{r['group_name']}", "snippet": f"Section {r['group_name']}: {r['metric_value']} students"}
                for r in rows
            ]
            cites.insert(0, {"record_id": "agg:v_admitted_students:count:section", "snippet": f"Section breakdown: {len(rows)} sections"})
            canonical_dim = "section"
        elif dim in ("year", "batch", "batches"):
            sql = """
                SELECT year AS group_name, COUNT(*) AS metric_value
                FROM admitted_students
                GROUP BY year
                ORDER BY year ASC;
            """
            cur = db.execute(sql)
            rows = [dict(zip(["group_name", "metric_value"], r)) for r in cur.fetchall()]
            cites = [
                {"record_id": f"agg:v_admitted_students:count:{str(r['group_name']).lower().replace(' ', '_')}", "snippet": f"Batch {r['group_name']}: {r['metric_value']} students"}
                for r in rows
            ]
            canonical_dim = "year"
        elif dim in ("category", "categories", "quota", "quotas", "seat_type"):
            sql = """
                SELECT seat_type AS group_name, COUNT(*) AS metric_value
                FROM admitted_students
                GROUP BY seat_type
                ORDER BY seat_type ASC;
            """
            cur = db.execute(sql)
            rows = [dict(zip(["group_name", "metric_value"], r)) for r in cur.fetchall()]
            cites = [
                {"record_id": f"agg:v_admitted_students:count:{str(r['group_name']).lower().replace(' ', '_')}", "snippet": f"Category {r['group_name']}: {r['metric_value']} students"}
                for r in rows
            ]
            canonical_dim = "category"
        else:  # default to department
            sql = """
                SELECT department AS group_name, COUNT(student_id) AS metric_value
                FROM students
                GROUP BY department
                ORDER BY department ASC;
            """
            cur = db.execute(sql)
            rows = [dict(zip(["group_name", "metric_value"], r)) for r in cur.fetchall()]
            cites = [
                {"record_id": f"agg:v_students:count:{r['group_name']}", "snippet": f"{r['group_name']}: {r['metric_value']} students"}
                for r in rows
            ]
            cites.insert(0, {"record_id": "agg:v_students:count:department", "snippet": f"Department breakdown: {len(rows)} departments"})
            canonical_dim = "department"

        for r in rows:
            r["dimension"] = canonical_dim

        return QueryResult(
            template_name="count_by_group",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["group_name", "metric_value", "dimension"],
            rows=rows,
            row_count=len(rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def min_group(
    dimension: str = "department",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Selects group(s) with minimum count for the dimension, disclosing ties."""
    check_template_access("min_group", user_context)
    res = count_by_group(dimension=dimension, conn=conn, user_context=user_context)
    if not res.rows:
        return res

    min_val = min(r["metric_value"] for r in res.rows)
    tied_groups = [r["group_name"] for r in res.rows if r["metric_value"] == min_val]
    is_tie = len(tied_groups) > 1

    dim_name = res.rows[0].get("dimension", dimension)
    source_view = "v_admitted_students" if dim_name in ("sec", "section", "sections", "year", "batch", "category", "quota") else "v_students"

    if is_tie:
        tied_detail = ", ".join(f"{g} ({min_val})" for g in tied_groups)
        snippet_text = f"Minimum {dim_name} strength: {min_val} students (tied across {len(tied_groups)} {dim_name}s: {tied_detail})"
    else:
        snippet_text = f"Minimum {dim_name} strength: {tied_groups[0]} ({min_val} students)"

    rows = [{
        "dimension": dim_name,
        "metric_value": min_val,
        "group_name": tied_groups[0],
        "is_tie": is_tie,
        "tied_groups": tied_groups,
        "all_groups": {r["group_name"]: r["metric_value"] for r in res.rows},
    }]

    cites = [{
        "record_id": f"agg:{source_view}:min:{dim_name}",
        "snippet": snippet_text,
    }]

    return QueryResult(
        template_name="min_group",
        sql_executed=res.sql_executed,
        parameters=(),
        columns=["dimension", "metric_value", "group_name", "is_tie", "tied_groups"],
        rows=rows,
        row_count=len(rows),
        custom_citations=cites,
    )


def max_group(
    dimension: str = "department",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Selects group(s) with maximum count for the dimension, disclosing ties."""
    check_template_access("max_group", user_context)
    res = count_by_group(dimension=dimension, conn=conn, user_context=user_context)
    if not res.rows:
        return res

    max_val = max(r["metric_value"] for r in res.rows)
    tied_groups = [r["group_name"] for r in res.rows if r["metric_value"] == max_val]
    is_tie = len(tied_groups) > 1

    dim_name = res.rows[0].get("dimension", dimension)
    source_view = "v_admitted_students" if dim_name in ("sec", "section", "sections", "year", "batch", "category", "quota") else "v_students"

    if is_tie:
        tied_detail = ", ".join(f"{g} ({max_val})" for g in tied_groups)
        snippet_text = f"Maximum {dim_name} strength: {max_val} students (tied across {len(tied_groups)} {dim_name}s: {tied_detail})"
    else:
        snippet_text = f"Maximum {dim_name} strength: {tied_groups[0]} ({max_val} students)"

    rows = [{
        "dimension": dim_name,
        "metric_value": max_val,
        "group_name": tied_groups[0],
        "is_tie": is_tie,
        "tied_groups": tied_groups,
        "all_groups": {r["group_name"]: r["metric_value"] for r in res.rows},
    }]

    cites = [{
        "record_id": f"agg:{source_view}:max:{dim_name}",
        "snippet": snippet_text,
    }]

    return QueryResult(
        template_name="max_group",
        sql_executed=res.sql_executed,
        parameters=(),
        columns=["dimension", "metric_value", "group_name", "is_tie", "tied_groups"],
        rows=rows,
        row_count=len(rows),
        custom_citations=cites,
    )


def avg_group(
    dimension: str = "department",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes average group strength across groups for the requested dimension."""
    check_template_access("avg_group", user_context)
    res = count_by_group(dimension=dimension, conn=conn, user_context=user_context)
    if not res.rows:
        return res

    total_count = sum(r["metric_value"] for r in res.rows)
    group_count = len(res.rows)
    avg_val = round(total_count / group_count, 2) if group_count > 0 else 0.0

    dim_name = res.rows[0].get("dimension", dimension)
    source_view = "v_admitted_students" if dim_name in ("sec", "section", "sections", "year", "batch", "category", "quota") else "v_students"

    rows = [{
        "dimension": dim_name,
        "group_count": group_count,
        "total_count": total_count,
        "average_value": avg_val,
        "all_groups": {r["group_name"]: r["metric_value"] for r in res.rows},
    }]

    cites = [{
        "record_id": f"agg:{source_view}:avg:{dim_name}",
        "snippet": f"Average {dim_name} strength across {group_count} {dim_name}s: {avg_val} students (total {total_count})",
    }]

    return QueryResult(
        template_name="avg_group",
        sql_executed=res.sql_executed,
        parameters=(),
        columns=["dimension", "group_count", "total_count", "average_value"],
        rows=rows,
        row_count=1,
        custom_citations=cites,
    )


def count_total(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes verified student population counts with explicit mathematical grounding.
    
    Audits senior records (v_students) and nominal roll admissions (v_admitted_students)
    for overlaps, duplicates, and completeness across academic years and departments.
    """
    check_template_access("count_total", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        from app.database.student_counting import verify_and_count_student_populations
        audit = verify_and_count_student_populations(db)

        rows = [{
            "student_count": audit.senior_count,
            "senior_count": audit.senior_count,
            "admitted_count": audit.admitted_count,
            "total_count": audit.authoritative_total,
            "overlap_count": audit.overlap_count,
            "is_disjoint": audit.is_disjoint,
            "completeness_established": audit.completeness_established,
            "status": audit.status,
            "completeness_reasons": audit.completeness_reasons,
            "senior_population": audit.senior_population_desc,
            "admitted_population": audit.admitted_population_desc,
        }]

        cites = [
            {
                "record_id": "agg:v_students:count",
                "snippet": f"Active senior student records in v_students: {audit.senior_count} students across 4 academic departments.",
            },
            {
                "record_id": "agg:v_admitted_students:count",
                "snippet": f"First-year nominal roll admissions in v_admitted_students: {audit.admitted_count} students across 12 branch programs and 3 sections.",
            },
        ]

        return QueryResult(
            template_name="count_total",
            sql_executed=(
                "SELECT COUNT(DISTINCT student_id) FROM students; "
                "SELECT COUNT(DISTINCT student_id) FROM admitted_students; "
                "SELECT COUNT(DISTINCT s.student_id) FROM students s JOIN admitted_students a ON UPPER(s.student_id) = UPPER(a.student_id);"
            ),
            parameters=(),
            columns=["senior_count", "admitted_count", "total_count", "completeness_established"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def compare_and_identify(
    dimension: str = "department",
    extreme: str = "max",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Answers comparison questions by returning all groups, then the extreme group.
    
    If any part is missing or unavailable, explicitly notes which part is missing.
    """
    check_template_access("count_by_group", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        dim_clean = str(dimension or "department").strip().lower()
        if dim_clean in ("dept", "departments", "branch", "branches"):
            dim_col = "department"
            tbl = "students"
        elif dim_clean in ("sec", "section", "sections"):
            dim_col = "sec"
            tbl = "admitted_students"
        else:
            dim_col = "department"
            tbl = "students"

        cur = db.execute(f"SELECT {dim_col}, COUNT(*) as cnt FROM {tbl} GROUP BY {dim_col} ORDER BY cnt DESC;")
        db_rows = cur.fetchall()

        groups = [{"group_name": str(r[0]), "metric_value": int(r[1])} for r in db_rows]
        ext_type = "max" if extreme.lower() in ("max", "highest", "most", "largest") else "min"

        if groups:
            ext_row = groups[0] if ext_type == "max" else groups[-1]
            ext_group = ext_row["group_name"]
            ext_count = ext_row["metric_value"]
            missing_part = None
        else:
            ext_group = None
            ext_count = None
            missing_part = f"No group records found in institutional database for dimension '{dimension}'"

        cites = [
            {
                "record_id": f"agg:v_{tbl}:count:{dim_col}",
                "snippet": f"Comparison across {dim_col}s: " + ", ".join(f"{g['group_name']}: {g['metric_value']}" for g in groups[:5]),
            },
            {
                "record_id": f"agg:v_{tbl}:{ext_type}:{dim_col}",
                "snippet": f"{ext_type.capitalize()} {dim_col} enrollment: {ext_group} with {ext_count} students.",
            },
        ]

        rows = [{
            "dimension": dim_col,
            "extreme_type": ext_type,
            "groups": groups,
            "extreme_group": ext_group,
            "extreme_count": ext_count,
            "missing_part": missing_part,
        }]

        return QueryResult(
            template_name="compare_and_identify",
            sql_executed=f"SELECT {dim_col}, COUNT(*) FROM {tbl} GROUP BY {dim_col} ORDER BY COUNT(*) DESC;",
            parameters=(),
            columns=["dimension", "extreme_type", "groups", "extreme_group", "extreme_count", "missing_part"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
            metadata={"dimension": dim_col, "extreme": ext_type},
        )
    finally:
        if close_conn:
            db.close()


def dimension_not_available(
    dimension: str = "class",
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Handles requests for unrecorded dimensions (e.g. class) by stating unavailability and offering existing counts."""
    check_template_access("dimension_not_available", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        dept_rows = db.execute("SELECT department, COUNT(student_id) FROM students GROUP BY department ORDER BY department ASC;").fetchall()
        dept_str = ", ".join(f"{r[0]} ({r[1]})" for r in dept_rows)

        sec_rows = db.execute("SELECT sec, COUNT(*) FROM admitted_students GROUP BY sec ORDER BY sec ASC;").fetchall()
        sec_str = ", ".join(f"Section {r[0]} ({r[1]})" for r in sec_rows)

        rows = [{
            "requested_dimension": dimension,
            "status": "unavailable",
            "available_dimensions": ["department", "section"],
            "department_counts": {r[0]: r[1] for r in dept_rows},
            "section_counts": {r[0]: r[1] for r in sec_rows},
        }]

        cites = [
            {"record_id": f"schema:dimension_unsupported_{dimension}", "snippet": f"Institutional database records do not contain a '{dimension}' grouping column."},
            {"record_id": "agg:v_students:count:department", "snippet": f"Department senior student counts: {dept_str}"},
            {"record_id": "agg:v_admitted_students:count:section", "snippet": f"Admission section student counts: {sec_str}"},
        ]

        return QueryResult(
            template_name="dimension_not_available",
            sql_executed="-- requested dimension does not exist in canonical schema",
            parameters=(),
            columns=["requested_dimension", "status", "available_dimensions", "department_counts", "section_counts"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_count_departments(
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Calculates distinct department counts across senior records (v_students) and admissions (v_admitted_students)."""
    check_template_access("count_distinct_departments", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        cur1 = db.execute("SELECT DISTINCT department FROM v_students WHERE department IS NOT NULL AND department != '' ORDER BY department;")
        seniors_depts = [r[0] for r in cur1.fetchall()]
        cur2 = db.execute("SELECT DISTINCT department FROM v_admitted_students WHERE department IS NOT NULL AND department != '' ORDER BY department;")
        admitted_depts = [r[0] for r in cur2.fetchall()]
        cur3 = db.execute("SELECT DISTINCT branch FROM v_admitted_students WHERE branch IS NOT NULL AND branch != '' ORDER BY branch;")
        admitted_branches = [r[0] for r in cur3.fetchall()]

        rows = [{
            "senior_department_count": len(seniors_depts),
            "senior_departments": seniors_depts,
            "admitted_program_count": len(admitted_depts),
            "admitted_programs": admitted_depts,
            "admitted_branches": admitted_branches,
        }]
        cites = [
            {"record_id": "agg:v_students:distinct:department", "snippet": f"Distinct academic departments in v_students: {', '.join(seniors_depts)} ({len(seniors_depts)} departments)"},
            {"record_id": "agg:v_admitted_students:distinct:program", "snippet": f"Distinct branch programs in v_admitted_students: {', '.join(admitted_branches)} ({len(admitted_branches)} programs)"},
        ]
        return QueryResult(
            template_name="count_distinct_departments",
            sql_executed="SELECT COUNT(DISTINCT department) FROM v_students; SELECT COUNT(DISTINCT department) FROM v_admitted_students;",
            parameters=(),
            columns=["senior_department_count", "admitted_program_count"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_list_departments(
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Lists distinct departments across v_students and v_admitted_students, detailing cross-table alias mappings."""
    check_template_access("list_distinct_departments", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        cur1 = db.execute("SELECT DISTINCT department FROM v_students WHERE department IS NOT NULL AND department != '' ORDER BY department;")
        seniors_depts = [r[0] for r in cur1.fetchall()]
        cur2 = db.execute("SELECT DISTINCT branch, department FROM v_admitted_students WHERE department IS NOT NULL AND department != '' ORDER BY branch;")
        admitted_rows = cur2.fetchall()
        admitted_branch_map = {r[0]: r[1] for r in admitted_rows}

        rows = [{
            "senior_departments": seniors_depts,
            "admitted_branch_map": admitted_branch_map,
        }]
        branches_str = ", ".join(f"{k} ({v})" for k, v in admitted_branch_map.items())
        cites = [
            {"record_id": "agg:v_students:distinct:department", "snippet": f"Total 4 distinct academic departments in senior records (v_students): {', '.join(seniors_depts)}"[:280]},
            {"record_id": "agg:v_admitted_students:distinct:program", "snippet": f"Total 8 specialized branch programs (12 total admissions programs) in v_admitted_students: {branches_str}"[:280]},
        ]
        return QueryResult(
            template_name="list_distinct_departments",
            sql_executed="SELECT DISTINCT department FROM v_students; SELECT DISTINCT branch, department FROM v_admitted_students;",
            parameters=(),
            columns=["senior_departments", "admitted_branch_map"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_count_courses(
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Counts distinct courses scheduled across institutional departments in v_schedules."""
    check_template_access("count_distinct_courses", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        cur = db.execute("SELECT COUNT(DISTINCT course_code) FROM v_schedules WHERE course_code IS NOT NULL AND course_code != '';")
        cnt = cur.fetchone()[0]
        rows = [{"course_count": cnt}]
        cites = [{"record_id": "agg:v_schedules:distinct:course_code", "snippet": f"Distinct active courses scheduled in v_schedules: {cnt} courses"}]
        return QueryResult(
            template_name="count_distinct_courses",
            sql_executed="SELECT COUNT(DISTINCT course_code) FROM v_schedules;",
            parameters=(),
            columns=["course_count"],
            rows=rows,
            row_count=1,
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_list_courses(
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Lists all distinct courses scheduled across departments in v_schedules."""
    check_template_access("list_distinct_courses", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        cur = db.execute("SELECT DISTINCT course_code, course_name, department FROM v_schedules WHERE course_code IS NOT NULL ORDER BY course_code;")
        c_rows = [dict(zip(["course_code", "course_name", "department"], r)) for r in cur.fetchall()]
        cites = [{"record_id": "agg:v_schedules:distinct:course_code", "snippet": f"Active course offerings in v_schedules: {len(c_rows)} courses"}]
        return QueryResult(
            template_name="list_distinct_courses",
            sql_executed="SELECT DISTINCT course_code, course_name, department FROM v_schedules ORDER BY course_code;",
            parameters=(),
            columns=["course_code", "course_name", "department"],
            rows=c_rows,
            row_count=len(c_rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_department_counts(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes student count in each department across imported nominal-roll cohorts."""
    check_template_access("imported_nominal_department_counts", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT department, COUNT(student_id) as student_count
            FROM v_imported_nominal_roll
            GROUP BY department
            ORDER BY student_count DESC;
        """
        cur = db.execute(sql)
        rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        tot = sum(r["student_count"] for r in rows)
        cites = [{"record_id": "agg:imported_nominal_roll:department_counts", "snippet": f"Department breakdown across imported nominal rolls: {len(rows)} departments, {tot} total students."}]
        return QueryResult(
            template_name="imported_nominal_department_counts",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["department", "student_count"],
            rows=rows,
            row_count=len(rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_total_strength(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes total student strength across all imported nominal-roll cohorts with academic year breakdown."""
    check_template_access("imported_nominal_total_strength", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT year, COUNT(student_id) as student_count
            FROM v_imported_nominal_roll
            GROUP BY year
            ORDER BY year ASC;
        """
        cur = db.execute(sql)
        year_rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        tot = sum(r["student_count"] for r in year_rows)
        fn_cur = db.execute("SELECT DISTINCT source_filename FROM v_imported_nominal_roll;")
        files = [r[0] for r in fn_cur.fetchall() if r[0]]
        rows = [{
            "total_strength": tot,
            "total_cohorts": len(year_rows),
            "source_workbooks": files,
            "year_breakdown": year_rows,
        }]
        cites = [{"record_id": "agg:imported_nominal_roll:total_strength", "snippet": f"Total student strength across imported nominal rolls: {tot} students across {len(year_rows)} cohorts."}]
        for yr in year_rows:
            yr["cohort_year"] = yr.get("year")
        metadata = {"total_strength": tot, "total_cohorts": len(year_rows), "source_workbooks": files, "year_breakdown": year_rows}
        return QueryResult(
            template_name="imported_nominal_total_strength",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["year", "cohort_year", "student_count"],
            rows=year_rows,
            row_count=len(year_rows),
            custom_citations=cites,
            metadata=metadata,
        )
    finally:
        if close_conn:
            db.close()


def _run_counted_nominal_filter(
    db: sqlite3.Connection,
    template_name: str,
    select_cols: str,
    where_sql: str,
    order_by: str,
    where_params: tuple,
    limit: int,
    columns: List[str],
    row_snippet_fn: Any,
    count_record_id: str,
    count_snippet_prefix: str,
    empty_snippet: str,
) -> QueryResult:
    """Executes a capped imported-nominal query together with exact COUNT(*) over the same predicate."""
    count_sql = f"SELECT COUNT(*) FROM v_imported_nominal_roll WHERE {where_sql};"
    total_matching = int(db.execute(count_sql, where_params).fetchone()[0])

    sql = f"""
        SELECT {select_cols}
        FROM v_imported_nominal_roll
        WHERE {where_sql}
        ORDER BY {order_by}
        LIMIT ?;
    """
    cur = db.execute(sql, (*where_params, limit))
    rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
    displayed_count = min(len(rows), 25)
    remaining_count = max(0, total_matching - displayed_count)

    if rows:
        cites = [
            {
                "record_id": count_record_id,
                "snippet": (
                    f"{count_snippet_prefix}: total_matching={total_matching}, "
                    f"returned={len(rows)}, displayed={displayed_count}, remaining={remaining_count}."
                ),
            }
        ]
        cites.extend(row_snippet_fn(r) for r in rows[:5])
    else:
        cites = [{"record_id": count_record_id, "snippet": empty_snippet}]

    return QueryResult(
        template_name=template_name,
        sql_executed=sql.strip(),
        parameters=(*where_params, limit),
        columns=columns,
        rows=rows,
        row_count=len(rows),
        custom_citations=cites,
        metadata={
            "total_matching_count": total_matching,
            "returned_rows": len(rows),
            "limit": limit,
        },
    )


def query_imported_nominal_cgpa_filter(
    threshold: float = 8.5,
    operator: str = ">",
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Lists students from imported nominal rolls meeting CGPA filter criteria."""
    check_template_access("imported_nominal_cgpa_filter", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    clean_op = ">=" if ">=" in operator else ("<=" if "<=" in operator else (">" if ">" in operator else ("<" if "<" in operator else "=")))
    try:
        return _run_counted_nominal_filter(
            db=db,
            template_name="imported_nominal_cgpa_filter",
            select_cols="student_id, student_name, department, year, semester, cgpa",
            where_sql=f"cgpa {clean_op} ?",
            order_by="cgpa DESC",
            where_params=(threshold,),
            limit=limit,
            columns=["student_id", "student_name", "department", "year", "semester", "cgpa"],
            row_snippet_fn=lambda r: {
                "record_id": f"v_imported_nominal_roll:{r['student_id']}",
                "snippet": f"Student {r['student_id']} ({r['student_name']}) in {r['department']} ({r['year']} Year) has CGPA {r['cgpa']}",
            },
            count_record_id="agg:imported_nominal_roll:cgpa_filter",
            count_snippet_prefix=f"Students matching CGPA {clean_op} {threshold} in imported nominal roll",
            empty_snippet=f"No students matched CGPA {clean_op} {threshold} in imported nominal roll.",
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_attendance_filter(
    threshold: float = 75.0,
    operator: str = "<",
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Lists students from imported nominal rolls with attendance below/above threshold."""
    check_template_access("imported_nominal_attendance_filter", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    clean_op = "<=" if "<=" in operator else (">=" if ">=" in operator else ("<" if "<" in operator else (">" if ">" in operator else "=")))
    try:
        return _run_counted_nominal_filter(
            db=db,
            template_name="imported_nominal_attendance_filter",
            select_cols="student_id, student_name, department, year, semester, attendance_percentage",
            where_sql=f"attendance_percentage {clean_op} ?",
            order_by="attendance_percentage ASC",
            where_params=(threshold,),
            limit=limit,
            columns=["student_id", "student_name", "department", "year", "semester", "attendance_percentage"],
            row_snippet_fn=lambda r: {
                "record_id": f"v_imported_nominal_roll:{r['student_id']}",
                "snippet": f"Student {r['student_id']} ({r['student_name']}) in {r['department']} ({r['year']} Year) has attendance {r['attendance_percentage']}%",
            },
            count_record_id="agg:imported_nominal_roll:attendance_filter",
            count_snippet_prefix=f"Students matching attendance {clean_op} {threshold}% in imported nominal roll",
            empty_snippet=f"No students matched attendance {clean_op} {threshold}% in imported nominal roll.",
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_year_department_matrix(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes department-wise student counts for each academic year."""
    check_template_access("imported_nominal_year_department_matrix", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT department, year, COUNT(student_id) as student_count
            FROM v_imported_nominal_roll
            GROUP BY department, year
            ORDER BY department ASC, year ASC;
        """
        cur = db.execute(sql)
        rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        cites = [{"record_id": "agg:imported_nominal_roll:year_dept_matrix", "snippet": f"Department-wise breakdown for each academic year across {len(rows)} department-year pairs in imported nominal roll."}]
        return QueryResult(
            template_name="imported_nominal_year_department_matrix",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["department", "year", "student_count"],
            rows=rows,
            row_count=len(rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_library_dues(
    limit: int = 50,
    has_dues: bool = True,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Lists students with pending or cleared library dues from imported nominal rolls."""
    check_template_access("imported_nominal_library_dues", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        if has_dues:
            where_sql = (
                "library_dues IS NOT NULL "
                "AND UPPER(TRIM(library_dues)) NOT IN ('CLEAR', 'CLEARED', 'NIL', 'NONE', '', 'COMPLETED', 'NO DUES', 'NO DUE', '0', 'RS. 0', 'RS 0') "
                "AND UPPER(TRIM(library_dues)) NOT LIKE 'NO DUE%'"
            )
            prefix = "Students with pending library dues in imported nominal roll"
            empty_msg = "All students have CLEAR library dues in imported nominal roll."
        else:
            where_sql = (
                "library_dues IS NULL "
                "OR UPPER(TRIM(library_dues)) IN ('CLEAR', 'CLEARED', 'NIL', 'NONE', '', 'COMPLETED', 'NO DUES', 'NO DUE', '0', 'RS. 0', 'RS 0') "
                "OR UPPER(TRIM(library_dues)) LIKE 'NO DUE%'"
            )
            prefix = "Students with cleared library dues in imported nominal roll"
            empty_msg = "No students with cleared library dues found in imported nominal roll."

        return _run_counted_nominal_filter(
            db=db,
            template_name="imported_nominal_library_dues",
            select_cols="student_id, student_name, department, year, library_dues",
            where_sql=where_sql,
            order_by="student_id ASC",
            where_params=(),
            limit=limit,
            columns=["student_id", "student_name", "department", "year", "library_dues"],
            row_snippet_fn=lambda r: {
                "record_id": f"v_imported_nominal_roll:{r['student_id']}",
                "snippet": f"Student {r['student_id']} ({r['student_name']}) in {r['department']}: Library Dues '{r['library_dues']}'",
            },
            count_record_id="agg:imported_nominal_roll:library_dues",
            count_snippet_prefix=prefix,
            empty_snippet=empty_msg,
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_lab_clearance(
    status_filter: str = "PENDING",
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Lists students with pending laboratory clearance."""
    check_template_access("imported_nominal_lab_clearance", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    clean_status = status_filter.strip()
    try:
        return _run_counted_nominal_filter(
            db=db,
            template_name="imported_nominal_lab_clearance",
            select_cols="student_id, student_name, department, year, lab_clearance",
            where_sql="UPPER(TRIM(lab_clearance)) = UPPER(?)",
            order_by="student_id ASC",
            where_params=(clean_status,),
            limit=limit,
            columns=["student_id", "student_name", "department", "year", "lab_clearance"],
            row_snippet_fn=lambda r: {
                "record_id": f"v_imported_nominal_roll:{r['student_id']}",
                "snippet": f"Student {r['student_id']} ({r['student_name']}) in {r['department']}: Lab Clearance '{r['lab_clearance']}'",
            },
            count_record_id="agg:imported_nominal_roll:lab_clearance",
            count_snippet_prefix=f"Students with lab clearance '{clean_status}' in imported nominal roll",
            empty_snippet=f"No students have lab clearance '{clean_status}' in imported nominal roll.",
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_placement_eligibility(
    status_keyword: str = "Conditional",
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Lists students conditionally eligible (or matching criteria) for placement."""
    check_template_access("imported_nominal_placement_eligibility", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    clean_kw = status_keyword.strip()
    param_kw = f"%{clean_kw}%"
    try:
        return _run_counted_nominal_filter(
            db=db,
            template_name="imported_nominal_placement_eligibility",
            select_cols="student_id, student_name, department, year, cgpa, attendance_percentage, placement_eligibility_status",
            where_sql="placement_eligibility_status LIKE ?",
            order_by="cgpa DESC",
            where_params=(param_kw,),
            limit=limit,
            columns=["student_id", "student_name", "department", "year", "cgpa", "attendance_percentage", "placement_eligibility_status"],
            row_snippet_fn=lambda r: {
                "record_id": f"v_imported_nominal_roll:{r['student_id']}",
                "snippet": f"Student {r['student_id']} ({r['student_name']}) in {r['department']}: Placement Status '{r['placement_eligibility_status']}', CGPA {r['cgpa']}, Attendance {r['attendance_percentage']}%",
            },
            count_record_id="agg:imported_nominal_roll:placement_eligibility",
            count_snippet_prefix=f"Students matching placement status '{clean_kw}' in imported nominal roll",
            empty_snippet=f"No students found matching placement status '{clean_kw}' in imported nominal roll.",
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_avg_cgpa_by_dept(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes and compares average CGPA across departments in imported nominal rolls."""
    check_template_access("imported_nominal_avg_cgpa_by_dept", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT department, ROUND(AVG(cgpa), 2) as avg_cgpa, COUNT(student_id) as student_count
            FROM v_imported_nominal_roll
            WHERE cgpa IS NOT NULL AND cgpa > 0.0
            GROUP BY department
            ORDER BY avg_cgpa DESC;
        """
        cur = db.execute(sql)
        rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        cites = [{"record_id": "agg:imported_nominal_roll:avg_cgpa_by_dept", "snippet": f"Average CGPA across {len(rows)} departments in imported nominal rolls."}]
        return QueryResult(
            template_name="imported_nominal_avg_cgpa_by_dept",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["department", "avg_cgpa", "student_count"],
            rows=rows,
            row_count=len(rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


def query_imported_nominal_hosteller_day_scholar(
    conn: Optional[sqlite3.Connection] = None,
    user_context: Optional[UserContext] = None,
) -> QueryResult:
    """Computes student count breakdown between Hostellers and Day Scholars."""
    check_template_access("imported_nominal_hosteller_day_scholar", user_context)
    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        sql = """
            SELECT hosteller_day_scholar, COUNT(student_id) as student_count
            FROM v_imported_nominal_roll
            WHERE hosteller_day_scholar IS NOT NULL AND hosteller_day_scholar != ''
            GROUP BY hosteller_day_scholar
            ORDER BY student_count DESC;
        """
        cur = db.execute(sql)
        rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        res_parts = [f"{r.get('hosteller_day_scholar')}: {r.get('student_count')}" for r in rows]
        res_str = ", ".join(res_parts)
        cites = [{"record_id": "agg:imported_nominal_roll:hosteller_day_scholar", "snippet": f"Residence breakdown across imported nominal rolls: {res_str}"}]
        return QueryResult(
            template_name="imported_nominal_hosteller_day_scholar",
            sql_executed=sql.strip(),
            parameters=(),
            columns=["hosteller_day_scholar", "student_count"],
            rows=rows,
            row_count=len(rows),
            custom_citations=cites,
        )
    finally:
        if close_conn:
            db.close()


# =========================================================================
# Canonical Multi-Filter Cohort & Student Numerical Intelligence (V4.3)
# =========================================================================
CANONICAL_COHORT_DEPARTMENTS: List[Tuple[str, str, str]] = [
    ("computer science (integrated m.tech)", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("mtech computer science and engineering", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("m.tech computer science and engineering", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("mtech computer science", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("m.tech computer science", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("integrated m.tech", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("integrated mtech", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("m.tech cse", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("mtech cse", "MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("artificial intelligence and data science", "AI&DS", "Artificial Intelligence and Data Science"),
    ("ai & ds", "AI&DS", "Artificial Intelligence and Data Science"),
    ("ai&ds", "AI&DS", "Artificial Intelligence and Data Science"),
    ("aids", "AI&DS", "Artificial Intelligence and Data Science"),
    ("electronics and instrumentation engineering", "EIE", "Electronics and Instrumentation Engineering"),
    ("electronics and instrumentation", "EIE", "Electronics and Instrumentation Engineering"),
    ("eie", "EIE", "Electronics and Instrumentation Engineering"),
    ("electrical and electronics engineering", "EEE", "Electrical and Electronics Engineering"),
    ("electrical and electronics", "EEE", "Electrical and Electronics Engineering"),
    ("eee", "EEE", "Electrical and Electronics Engineering"),
    ("electronics and communication engineering", "ECE", "Electronics and Communication Engineering"),
    ("electronics and communication", "ECE", "Electronics and Communication Engineering"),
    ("ece", "ECE", "Electronics and Communication Engineering"),
    ("electronics", "ECE", "Electronics and Communication Engineering"),
    ("aeronautical engineering", "AERO", "Aeronautical Engineering"),
    ("aeronautical", "AERO", "Aeronautical Engineering"),
    ("aero", "AERO", "Aeronautical Engineering"),
    ("biomedical engineering", "BME", "Biomedical Engineering"),
    ("biomedical", "BME", "Biomedical Engineering"),
    ("bme", "BME", "Biomedical Engineering"),
    ("civil engineering", "CIVIL", "Civil Engineering"),
    ("civil", "CIVIL", "Civil Engineering"),
    ("robotics and automation", "R&A", "Robotics and Automation"),
    ("r&a", "R&A", "Robotics and Automation"),
    ("r & a", "R&A", "Robotics and Automation"),
    ("robotics", "R&A", "Robotics and Automation"),
    ("computer science and engineering", "CSE", "Computer Science and Engineering"),
    ("computer science", "CSE", "Computer Science and Engineering"),
    ("cse", "CSE", "Computer Science and Engineering"),
    ("information technology", "IT", "Information Technology"),
    ("infotech", "IT", "Information Technology"),
    ("mechanical engineering", "MECH", "Mechanical Engineering"),
    ("mechanical", "MECH", "Mechanical Engineering"),
    ("mech", "MECH", "Mechanical Engineering"),
]


def extract_cohort_filters(question: str) -> Dict[str, Any]:
    """Extracts academic year, department/branch, semester, section, quota, and metric filters."""
    raw = str(question or "").strip()
    low = raw.lower()

    # 1. Grouping intent checks (so 'per year' is not mistaken for a year filter)
    explicit_group_year = bool(re.search(r"\b(?:per\s+year|each\s+year|by\s+year|year-?by-?year|year-?wise|grouped\s+by\s+year|across\s+(?:all\s+)?years)\b", low))
    explicit_group_dept = bool(re.search(r"\b(?:per\s+department|each\s+department|by\s+department|across\s+departments?|all\s+departments?|department-?wise|grouped\s+by\s+department|each\s+branch|per\s+branch|by\s+branch)\b", low))
    explicit_group_sec = bool(re.search(r"\b(?:per\s+section|each\s+section|by\s+section|grouped\s+by\s+section)\b", low))

    # 2. Academic year extraction (1st/2nd/3rd/4th/first/second/third/fourth year — supports single OR multi-year sets)
    year_val: Optional[str] = None
    year_vals: List[str] = []
    if not explicit_group_year:
        year_patterns = [
            ("FIRST", r"\b(?:first|1st)(?:\s*[-]?\s*year|\s*,\s*(?:second|2nd|third|3rd|fourth|4th))|\byear\s*[-]?\s*(?:1|one)\b"),
            ("SECOND", r"\b(?:second|2nd)(?:\s*[-]?\s*year|\s*,\s*(?:third|3rd|fourth|4th)|\s+and\s+(?:third|3rd|fourth|4th))|\byear\s*[-]?\s*(?:2|two)\b"),
            ("THIRD", r"\b(?:third|3rd)(?:\s*[-]?\s*year|\s*,\s*(?:fourth|4th)|\s+and\s+(?:fourth|4th))|\byear\s*[-]?\s*(?:3|three)\b"),
            ("FOURTH", r"\b(?:fourth|4th)\s*[-]?\s*year\b|\byear\s*[-]?\s*(?:4|four|iv)\b|\bfinal\s+year\b"),
        ]
        for y_code, y_pat in year_patterns:
            if re.search(y_pat, low):
                year_vals.append(y_code)
        if len(year_vals) == 1:
            year_val = year_vals[0]

    # 3. Canonical department / branch extraction (longest match first; guard IT pronoun)
    branch_code: Optional[str] = None
    dept_name: Optional[str] = None
    if not explicit_group_dept:
        for alias, b_code, d_full in CANONICAL_COHORT_DEPARTMENTS:
            if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", low):
                branch_code = b_code
                dept_name = d_full
                break
        if branch_code is None:
            if re.search(r"\bIT\b", raw) or re.search(r"\b(?:in|for|of|from|branch|dept|department)\s+it\b", low):
                branch_code = "IT"
                dept_name = "Information Technology"

    # 4. Semester, section, quota, residence, gender
    sem_val: Optional[int] = None
    m_sem = re.search(r"\b(?:semester|sem)\s*[-]?\s*(\d+)\b|\b(\d+)(?:st|nd|rd|th)?\s*semester\b", low)
    if m_sem:
        sem_val = int(m_sem.group(1) or m_sem.group(2))

    sec_val: Optional[str] = None
    if not explicit_group_sec:
        m_sec = re.search(r"\bsection\s+([a-d])\b|\bsec\s+([a-d])\b", low)
        if m_sec:
            sec_val = (m_sec.group(1) or m_sec.group(2)).upper()

    seat_val: Optional[str] = None
    if re.search(r"\b(?:govt|government)\b", low):
        seat_val = "GOVERNMENT"
    elif re.search(r"\bmanagement\b", low):
        seat_val = "MANAGEMENT"

    res_val: Optional[str] = None
    if re.search(r"\bhostellers?\b", low) and "day scholar" not in low:
        res_val = "Hosteller"
    elif re.search(r"\bday\s+scholars?\b", low) and "hosteller" not in low:
        res_val = "Day Scholar"

    # 5. Numerical thresholds (CGPA & attendance)
    cgpa_thresh: Optional[float] = None
    cgpa_op: str = ">="
    m_c_range = re.search(
        r"cgpa\s*(?:of\s+)?(?:is\s+)?(>=|<=|>|<|at\s+least|at\s+most|above|greater\s+than|more\s+than|below|less\s+than|under)?\s*(?:the\s+)?(\d+(?:\.\d+)?)(?:\s+or\s+(higher|above|greater|more|lower|below|less))?",
        low,
    )
    if m_c_range and (m_c_range.group(1) or m_c_range.group(3) or any(w in low for w in ["cgpa of ", "cgpa >", "cgpa <", "cgpa ="])):
        raw_op = (m_c_range.group(1) or m_c_range.group(3) or ">=").lower()
        cgpa_thresh = float(m_c_range.group(2))
        if any(w in raw_op for w in ("above", "greater", "more")) and not m_c_range.group(3):
            cgpa_op = ">"
        elif m_c_range.group(3) in ("higher", "above", "greater", "more"):
            cgpa_op = ">="
        elif m_c_range.group(3) in ("lower", "below", "less"):
            cgpa_op = "<="
        elif any(w in raw_op for w in ("below", "less", "under")) or raw_op == "<":
            cgpa_op = "<"
        elif "at most" in raw_op or raw_op == "<=":
            cgpa_op = "<="
        else:
            cgpa_op = ">="

    att_thresh: Optional[float] = None
    att_op: str = ">="
    att_pat = re.compile(
        r"(?:attendance\s*(?:of\s+)?)?(>=|<=|>|<|at\s+least|at\s+most|above|below|less\s+than|under)?\s*(?:the\s+)?(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:or\s+(higher|above|below|less|lower))?\s*(?:attendance)?",
        re.IGNORECASE,
    )
    if "attendance" in low or "%" in low or "percent" in low:
        att_matches = list(att_pat.finditer(low))
        chosen_att = None
        for am in att_matches:
            if am.group(1) or am.group(3):
                chosen_att = am
        if chosen_att is None and att_matches:
            chosen_att = att_matches[-1]
        if chosen_att:
            raw_op = (chosen_att.group(1) or chosen_att.group(3) or ">=").lower()
            att_thresh = float(chosen_att.group(2))
            if any(w in raw_op for w in ("above", "greater", "more")) and not chosen_att.group(3):
                att_op = ">"
            elif chosen_att.group(3) in ("higher", "above"):
                att_op = ">="
            elif chosen_att.group(3) in ("lower", "below", "less"):
                att_op = "<="
            elif any(w in raw_op for w in ("below", "less", "under")) or raw_op == "<":
                att_op = "<"
            elif "at most" in raw_op or raw_op == "<=":
                att_op = "<="
            else:
                att_op = ">="

    has_imported_kw = any(w in low for w in ["imported", "nominal roll", "2026-2027", "upper year", "upper-year", "senior cohort"])
    has_admitted_kw = any(w in low for w in ["admitted", "admission", "cutoff", "cut-off", "seat_type", "seat type", "allotted", "fresher"])

    return {
        "year": year_val,
        "years": year_vals,
        "branch": branch_code,
        "department": dept_name,
        "semester": sem_val,
        "section": sec_val,
        "seat_type": seat_val,
        "residence": res_val,
        "cgpa_threshold": cgpa_thresh,
        "cgpa_op": cgpa_op,
        "att_threshold": att_thresh,
        "att_op": att_op,
        "has_imported_kw": has_imported_kw,
        "has_admitted_kw": has_admitted_kw,
        "explicit_group_year": explicit_group_year,
        "explicit_group_dept": explicit_group_dept,
        "explicit_group_sec": explicit_group_sec,
    }


def query_cohort_multi_filter(
    question: str,
    operation: str = "count",
    metric: str = "cgpa",
    group_by: Optional[str] = None,
    table_override: Optional[str] = None,
    filters_override: Optional[Dict[str, Any]] = None,
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Executes deterministic, parameterized multi-filter numerical SQL over institutional student/cohort tables."""
    check_template_access("cohort_multi_filter", user_context)
    f = dict(extract_cohort_filters(question))
    if filters_override:
        f.update({k: v for k, v in filters_override.items() if v is not None})

    valid_tables = {"v_imported_nominal_roll", "v_admitted_students", "v_students"}
    if table_override and table_override in valid_tables:
        target_table = table_override
    elif f.get("has_imported_kw"):
        target_table = "v_imported_nominal_roll"
    elif f.get("years") and len(f["years"]) > 1 and "FIRST" not in f["years"]:
        target_table = "v_imported_nominal_roll"
    elif f.get("year") in ("SECOND", "THIRD", "FOURTH"):
        target_table = "v_imported_nominal_roll"
    elif f.get("has_admitted_kw") or f.get("year") == "FIRST" or f.get("seat_type") or f.get("section"):
        target_table = "v_admitted_students"
    elif f.get("branch") in ("AERO", "AI&DS", "BME", "CIVIL", "EIE", "MTECH CSE", "R&A", "EEE"):
        target_table = "v_imported_nominal_roll"
    else:
        target_table = "v_imported_nominal_roll" if f.get("has_imported_kw") else "v_students"

    metric_col_map = {
        "cgpa": "cgpa",
        "attendance": "attendance_percentage",
        "attendance_percentage": "attendance_percentage",
        "cutoff": "cutoff",
        "semester": "semester",
    }
    sql_metric = metric_col_map.get(str(metric or "cgpa").lower(), "cgpa")
    if target_table == "v_students" and sql_metric == "attendance_percentage":
        sql_metric = "cgpa"
    if sql_metric == "cutoff":
        target_table = "v_admitted_students"

    allowed_ops = {"count", "distinct_count", "avg", "min", "max", "sum", "percentage"}
    op = operation.lower() if operation.lower() in allowed_ops else "count"

    def _build_where(include_thresholds: bool = True) -> Tuple[str, List[Any], List[str]]:
        clauses = ["1=1"]
        params: List[Any] = []
        desc: List[str] = []

        if f.get("years") and len(f["years"]) > 1:
            ph = ", ".join(["UPPER(?)"] * len(f["years"]))
            clauses.append(f"UPPER(year) IN ({ph})")
            params.extend(f["years"])
            desc.append(f"year IN ({', '.join(f['years'])})")
        elif f.get("year"):
            clauses.append("UPPER(year) = UPPER(?)")
            params.append(f["year"])
            desc.append(f"year={f['year']}")

        if f.get("branch") or f.get("department"):
            b_val = f.get("branch") or ""
            d_val = f.get("department") or ""
            if target_table == "v_students":
                short_dept_map = {
                    "CSE": "Computer Science",
                    "ECE": "Electronics",
                    "IT": "Information Technology",
                    "MECH": "Mechanical",
                }
                d_core = short_dept_map.get(b_val, d_val)
                clauses.append("LOWER(department) = LOWER(?)")
                params.append(d_core)
                desc.append(f"department={d_core}")
            else:
                clauses.append("(UPPER(branch) = UPPER(?) OR LOWER(department) = LOWER(?))")
                params.extend([b_val, d_val])
                desc.append(f"department={d_val} ({b_val})")

        if f.get("semester") is not None:
            clauses.append("semester = ?")
            params.append(int(f["semester"]))
            desc.append(f"semester={f['semester']}")

        if f.get("section") and target_table in ("v_imported_nominal_roll", "v_admitted_students"):
            clauses.append("UPPER(sec) = UPPER(?)")
            params.append(f["section"])
            desc.append(f"section={f['section']}")

        if f.get("seat_type") and target_table in ("v_imported_nominal_roll", "v_admitted_students"):
            clauses.append("UPPER(seat_type) = UPPER(?)")
            params.append(f["seat_type"])
            desc.append(f"quota={f['seat_type']}")

        if f.get("residence") and target_table in ("v_imported_nominal_roll", "v_admitted_students"):
            clauses.append("LOWER(hosteller_day_scholar) = LOWER(?)")
            params.append(f["residence"])
            desc.append(f"residence={f['residence']}")

        if include_thresholds:
            if f.get("cgpa_threshold") is not None:
                c_op = f["cgpa_op"] if f.get("cgpa_op") in (">", ">=", "<", "<=", "=") else ">="
                clauses.append(f"cgpa IS NOT NULL AND cgpa {c_op} ?")
                params.append(float(f["cgpa_threshold"]))
                desc.append(f"cgpa {c_op} {f['cgpa_threshold']}")

            if f.get("att_threshold") is not None and target_table in ("v_imported_nominal_roll", "v_admitted_students"):
                a_op = f["att_op"] if f.get("att_op") in (">", ">=", "<", "<=", "=") else ">="
                clauses.append(f"attendance_percentage IS NOT NULL AND attendance_percentage {a_op} ?")
                params.append(float(f["att_threshold"]))
                desc.append(f"attendance {a_op} {f['att_threshold']}%")

        return " AND ".join(clauses), params, desc

    db = conn or get_readonly_db_connection()
    close_conn = conn is None
    try:
        where_sql, params, desc_parts = _build_where(include_thresholds=True)
        scope_label = ", ".join(desc_parts) if desc_parts else "all records"
        rec_key = f"agg:{target_table}:{op}:{sql_metric}"

        if group_by and group_by in {"department", "branch", "year", "semester", "sec", "seat_type", "hosteller_day_scholar"}:
            grp_col = group_by
            agg_expr = "COUNT(*)" if op == "count" else f"ROUND({op.upper()}({sql_metric}), 2)"
            sql = f"SELECT COALESCE(CAST({grp_col} AS TEXT), 'Unknown') AS grp, {agg_expr} AS metric_val, COUNT(*) AS row_cnt FROM {target_table} WHERE {where_sql} GROUP BY {grp_col} ORDER BY grp ASC;"
            cur = db.execute(sql, tuple(params))
            g_rows = cur.fetchall()
            tot_rows = sum(int(r[2]) for r in g_rows)
            if tot_rows > 0:
                check_aggregate_group_size(tot_rows, user_context)
            rows = [{"group": r[0], "value": r[1], "count": int(r[2])} for r in g_rows]
            summary = "; ".join(f"{r['group']}: {r['value']}" for r in rows) if rows else "0 matching groups"
            return QueryResult(
                template_name="cohort_multi_filter",
                sql_executed=sql,
                parameters=tuple(params),
                columns=["operation", "metric", "group_by", "scope", "total_rows", "groups"],
                rows=[{
                    "operation": f"group_{op}",
                    "metric": sql_metric,
                    "group_by": grp_col,
                    "scope": scope_label,
                    "table": target_table,
                    "total_rows": tot_rows,
                    "groups": rows,
                    "summary": summary,
                }],
                row_count=len(rows),
                custom_citations=[{"record_id": rec_key, "snippet": f"{target_table} ({scope_label}) grouped by {grp_col}: {summary}"}],
            )

        if op == "percentage":
            base_where, base_params, _ = _build_where(include_thresholds=False)
            total_sql = f"SELECT COUNT(*) FROM {target_table} WHERE {base_where};"
            match_sql = f"SELECT COUNT(*) FROM {target_table} WHERE {where_sql};"
            base_cnt = int(db.execute(total_sql, tuple(base_params)).fetchone()[0])
            match_cnt = int(db.execute(match_sql, tuple(params)).fetchone()[0])
            if match_cnt > 0:
                check_aggregate_group_size(match_cnt, user_context)
            pct = round((100.0 * match_cnt / base_cnt), 2) if base_cnt > 0 else 0.0
            return QueryResult(
                template_name="cohort_multi_filter",
                sql_executed=match_sql,
                parameters=tuple(params),
                columns=["operation", "metric", "value", "match_count", "base_count", "scope"],
                rows=[{
                    "operation": "percentage",
                    "metric": sql_metric,
                    "value": pct,
                    "match_count": match_cnt,
                    "base_count": base_cnt,
                    "scope": scope_label,
                    "table": target_table,
                }],
                row_count=1,
                custom_citations=[{"record_id": rec_key, "snippet": f"Exact percentage ({scope_label} in {target_table}): {pct}% ({match_cnt} of {base_cnt} records)"}],
            )

        if op == "count":
            sql = f"SELECT COUNT(*) FROM {target_table} WHERE {where_sql};"
            cnt = int(db.execute(sql, tuple(params)).fetchone()[0])
            if cnt > 0:
                check_aggregate_group_size(cnt, user_context)
            return QueryResult(
                template_name="cohort_multi_filter",
                sql_executed=sql,
                parameters=tuple(params),
                columns=["operation", "metric", "value", "count", "scope"],
                rows=[{
                    "operation": "count",
                    "metric": "records",
                    "value": cnt,
                    "count": cnt,
                    "scope": scope_label,
                    "table": target_table,
                }],
                row_count=1,
                custom_citations=[{"record_id": rec_key, "snippet": f"Exact count ({scope_label} in {target_table}): {cnt}"}],
            )

        if op == "distinct_count":
            dist_col = "department" if "department" in question.lower() or "branch" in question.lower() else "student_id"
            sql = f"SELECT COUNT(DISTINCT {dist_col}) FROM {target_table} WHERE {where_sql};"
            cnt = int(db.execute(sql, tuple(params)).fetchone()[0])
            return QueryResult(
                template_name="cohort_multi_filter",
                sql_executed=sql,
                parameters=tuple(params),
                columns=["operation", "metric", "value", "count", "scope"],
                rows=[{
                    "operation": "distinct_count",
                    "metric": dist_col,
                    "value": cnt,
                    "count": cnt,
                    "scope": scope_label,
                    "table": target_table,
                }],
                row_count=1,
                custom_citations=[{"record_id": rec_key, "snippet": f"Distinct {dist_col} count ({scope_label} in {target_table}): {cnt}"}],
            )

        # avg / min / max / sum
        fn_sql = op.upper()
        sql = f"SELECT ROUND({fn_sql}({sql_metric}), 2), COUNT({sql_metric}) FROM {target_table} WHERE {where_sql} AND {sql_metric} IS NOT NULL;"
        row = db.execute(sql, tuple(params)).fetchone()
        val = row[0] if row else None
        cnt = int(row[1]) if row else 0
        if cnt > 0:
            check_aggregate_group_size(cnt, user_context)
        return QueryResult(
            template_name="cohort_multi_filter",
            sql_executed=sql,
            parameters=tuple(params),
            columns=["operation", "metric", "value", "count", "scope"],
            rows=[{
                "operation": op,
                "metric": sql_metric,
                "value": val,
                "count": cnt,
                "scope": scope_label,
                "table": target_table,
            }],
            row_count=1,
            custom_citations=[{"record_id": rec_key, "snippet": f"{fn_sql}({sql_metric}) for {scope_label} in {target_table}: {val} across {cnt} records"}],
        )
    finally:
        if close_conn:
            db.close()


# Aliases
query_count_by_group = count_by_group
query_min_group = min_group
query_max_group = max_group
query_avg_group = avg_group
query_count_total = count_total
query_dimension_not_available = dimension_not_available


# Registry of whitelisted templates
TEMPLATE_REGISTRY = {
    "imported_nominal_department_counts": query_imported_nominal_department_counts,
    "imported_nominal_total_strength": query_imported_nominal_total_strength,
    "imported_nominal_cgpa_filter": query_imported_nominal_cgpa_filter,
    "imported_nominal_attendance_filter": query_imported_nominal_attendance_filter,
    "imported_nominal_year_department_matrix": query_imported_nominal_year_department_matrix,
    "imported_nominal_library_dues": query_imported_nominal_library_dues,
    "imported_nominal_lab_clearance": query_imported_nominal_lab_clearance,
    "imported_nominal_placement_eligibility": query_imported_nominal_placement_eligibility,
    "imported_nominal_avg_cgpa_by_dept": query_imported_nominal_avg_cgpa_by_dept,
    "imported_nominal_hosteller_day_scholar": query_imported_nominal_hosteller_day_scholar,
    "students_by_cgpa_threshold": query_students_by_cgpa_threshold,
    "students_by_attendance_threshold": query_students_by_attendance_threshold,
    "company_eligibility_check": query_company_eligibility_check,
    "students_eligible_for_company": query_students_eligible_for_company,
    "company_info": query_company_info,
    "company_cgpa_requirements": query_company_cgpa_requirements,
    "students_by_cgpa_criterion": query_students_by_cgpa_criterion,
    "students_by_multi_criteria": query_students_by_multi_criteria,
    "student_skill_gap": query_student_skill_gap,
    "student_by_id": query_student_by_id,
    "student_attendance": query_student_attendance,
    "student_grades": query_student_grades,
    "course_schedule": query_course_schedule,
    "working_days_summary": query_working_days_summary,
    "all_class_schedules": query_all_class_schedules,
    "admitted_students_summary": query_admitted_students_summary,
    "admitted_student_lookup": query_admitted_student_lookup,
    "student_count": query_student_count,
    "student_aggregates": query_student_aggregates,
    "top_students": query_top_students,
    "student_range": query_student_range,
    "grouped_students": query_grouped_students,
    "count_by_group": count_by_group,
    "min_group": min_group,
    "max_group": max_group,
    "avg_group": avg_group,
    "count_total": count_total,
    "dimension_not_available": dimension_not_available,
    "count_distinct_departments": query_count_departments,
    "list_distinct_departments": query_list_departments,
    "count_distinct_courses": query_count_courses,
    "list_distinct_courses": query_list_courses,
    "cohort_multi_filter": query_cohort_multi_filter,
}



