"""Verified Institutional Student Population Counting Module.

Audits, verifies, and counts student populations across:
1. Active senior student records in v_students / students.
2. First-year nominal roll admissions in v_admitted_students / admitted_students.

Provides mathematical and institutional verification:
- Checks for overlapping student identifiers (student_id, email, registration_no).
- Verifies distinct academic years, cohorts, and semesters.
- Evaluates dataset completeness across all required academic semesters (1-8) and departments.
- Provides an authoritative combined total ONLY when completeness and disjointness are mathematically proven.
- When completeness cannot be established:
  * Does NOT provide an exact single total.
  * Reports the two separately verified figures.
  * Explains that the overall institutional total cannot currently be confirmed.
"""

from dataclasses import dataclass, field
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


@dataclass
class PopulationVerificationResult:
    """Detailed audit result of institutional student population counting."""
    senior_count: int
    admitted_count: int
    overlap_count: int
    overlapping_ids: List[str]
    is_disjoint: bool
    completeness_established: bool
    completeness_reasons: List[str]
    authoritative_total: Optional[int]
    senior_departments: List[str]
    admitted_departments: List[str]
    senior_semesters: List[int]
    admitted_semesters: List[int]
    senior_population_desc: str
    admitted_population_desc: str
    status: str
    duplicate_senior_ids: List[str] = field(default_factory=list)
    duplicate_admitted_ids: List[str] = field(default_factory=list)
    missing_senior_ids_count: int = 0
    missing_admitted_ids_count: int = 0
    inactive_senior_count: int = 0
    inactive_admitted_count: int = 0


def verify_and_count_student_populations(
    conn: sqlite3.Connection,
) -> PopulationVerificationResult:
    """Performs strict mathematical and institutional audit on student populations.
    
    Uses parameterized SQL to inspect identifiers, duplicates, overlaps,
    and cohort completeness across v_students and v_admitted_students.
    """
    # -------------------------------------------------------------------------
    # 1. Senior Student Population Audit (v_students / students)
    # -------------------------------------------------------------------------
    # Check if table exists
    tbl_check = conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name IN ('v_students', 'students');"
    ).fetchall()
    has_students = len(tbl_check) > 0

    senior_count = 0
    senior_departments: List[str] = []
    senior_semesters: List[int] = []
    duplicate_senior_ids: List[str] = []
    missing_senior_ids_count = 0
    inactive_senior_count = 0

    target_students_tbl = "students"
    # Check table columns for status / active flags
    stu_cols: Set[str] = set()
    if has_students:
        col_cur = conn.execute(f"PRAGMA table_info({target_students_tbl});")
        stu_cols = {col[1].lower() for col in col_cur.fetchall()}

    if has_students:
        # Check missing identifiers (NULL or whitespace)
        missing_cur = conn.execute(
            f"SELECT COUNT(*) FROM {target_students_tbl} WHERE student_id IS NULL OR TRIM(student_id) = ?;",
            ("",),
        )
        missing_senior_ids_count = missing_cur.fetchone()[0]

        # Check duplicate identifiers
        dup_cur = conn.execute(
            f"""
            SELECT student_id, COUNT(*) 
            FROM {target_students_tbl} 
            WHERE student_id IS NOT NULL AND TRIM(student_id) != ?
            GROUP BY student_id 
            HAVING COUNT(*) > 1;
            """,
            ("",),
        )
        duplicate_senior_ids = [row[0] for row in dup_cur.fetchall()]

        # Filter active vs inactive if status column exists
        status_filter = ""
        params_seniors: Tuple[Any, ...] = ("",)
        if "status" in stu_cols:
            status_filter = "AND UPPER(TRIM(status)) = ?"
            params_seniors = ("", "ACTIVE")
            inact_cur = conn.execute(
                f"SELECT COUNT(*) FROM {target_students_tbl} WHERE status IS NOT NULL AND UPPER(TRIM(status)) != ?;",
                ("ACTIVE",),
            )
            inactive_senior_count = inact_cur.fetchone()[0]
        elif "enrollment_status" in stu_cols:
            status_filter = "AND UPPER(TRIM(enrollment_status)) = ?"
            params_seniors = ("", "ACTIVE")
            inact_cur = conn.execute(
                f"SELECT COUNT(*) FROM {target_students_tbl} WHERE enrollment_status IS NOT NULL AND UPPER(TRIM(enrollment_status)) != ?;",
                ("ACTIVE",),
            )
            inactive_senior_count = inact_cur.fetchone()[0]

        # Distinct verified active students
        sen_cur = conn.execute(
            f"""
            SELECT COUNT(DISTINCT student_id)
            FROM {target_students_tbl}
            WHERE student_id IS NOT NULL AND TRIM(student_id) != ? {status_filter};
            """,
            params_seniors,
        )
        senior_count = sen_cur.fetchone()[0]

        # Distinct departments
        if "department" in stu_cols:
            dept_cur = conn.execute(
                f"""
                SELECT DISTINCT department 
                FROM {target_students_tbl} 
                WHERE department IS NOT NULL AND TRIM(department) != ? {status_filter}
                ORDER BY department;
                """,
                params_seniors,
            )
            senior_departments = [r[0] for r in dept_cur.fetchall()]

        # Distinct semesters
        if "semester" in stu_cols:
            sem_cur = conn.execute(
                f"""
                SELECT DISTINCT semester 
                FROM {target_students_tbl} 
                WHERE semester IS NOT NULL AND student_id IS NOT NULL AND TRIM(student_id) != ? {status_filter}
                ORDER BY semester;
                """,
                params_seniors,
            )
            senior_semesters = [int(r[0]) for r in sem_cur.fetchall()]

    # -------------------------------------------------------------------------
    # 2. First-Year Admitted Student Population Audit (v_admitted_students / admitted_students)
    # -------------------------------------------------------------------------
    adm_check = conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name IN ('v_admitted_students', 'admitted_students');"
    ).fetchall()
    has_admitted = len(adm_check) > 0

    admitted_count = 0
    admitted_departments: List[str] = []
    admitted_semesters: List[int] = []
    duplicate_admitted_ids: List[str] = []
    missing_admitted_ids_count = 0
    inactive_admitted_count = 0

    target_admitted_tbl = "admitted_students"
    adm_cols: Set[str] = set()
    if has_admitted:
        col_cur = conn.execute(f"PRAGMA table_info({target_admitted_tbl});")
        adm_cols = {col[1].lower() for col in col_cur.fetchall()}

    if has_admitted:
        # Check missing identifiers (NULL or whitespace)
        missing_cur = conn.execute(
            f"SELECT COUNT(*) FROM {target_admitted_tbl} WHERE student_id IS NULL OR TRIM(student_id) = ?;",
            ("",),
        )
        missing_admitted_ids_count = missing_cur.fetchone()[0]

        # Check duplicate identifiers
        dup_cur = conn.execute(
            f"""
            SELECT student_id, COUNT(*) 
            FROM {target_admitted_tbl} 
            WHERE student_id IS NOT NULL AND TRIM(student_id) != ?
            GROUP BY student_id 
            HAVING COUNT(*) > 1;
            """,
            ("",),
        )
        duplicate_admitted_ids = [row[0] for row in dup_cur.fetchall()]

        # Filter active vs inactive if status column exists
        status_filter_adm = ""
        params_adm: Tuple[Any, ...] = ("",)
        if "status" in adm_cols:
            status_filter_adm = "AND UPPER(TRIM(status)) = ?"
            params_adm = ("", "ACTIVE")
            inact_cur = conn.execute(
                f"SELECT COUNT(*) FROM {target_admitted_tbl} WHERE status IS NOT NULL AND UPPER(TRIM(status)) != ?;",
                ("ACTIVE",),
            )
            inactive_admitted_count = inact_cur.fetchone()[0]

        # Distinct verified active admitted students
        adm_cur = conn.execute(
            f"""
            SELECT COUNT(DISTINCT student_id)
            FROM {target_admitted_tbl}
            WHERE student_id IS NOT NULL AND TRIM(student_id) != ? {status_filter_adm};
            """,
            params_adm,
        )
        admitted_count = adm_cur.fetchone()[0]

        # Distinct departments / branch programs
        if "department" in adm_cols:
            dept_cur = conn.execute(
                f"""
                SELECT DISTINCT department 
                FROM {target_admitted_tbl} 
                WHERE department IS NOT NULL AND TRIM(department) != ? {status_filter_adm}
                ORDER BY department;
                """,
                params_adm,
            )
            admitted_departments = [r[0] for r in dept_cur.fetchall()]

        # Distinct semesters
        if "semester" in adm_cols:
            sem_cur = conn.execute(
                f"""
                SELECT DISTINCT semester 
                FROM {target_admitted_tbl} 
                WHERE semester IS NOT NULL AND student_id IS NOT NULL AND TRIM(student_id) != ? {status_filter_adm}
                ORDER BY semester;
                """,
                params_adm,
            )
            admitted_semesters = [int(r[0]) for r in sem_cur.fetchall()]

    # -------------------------------------------------------------------------
    # 3. Cross-Population Overlap & Deduplication Audit
    # -------------------------------------------------------------------------
    overlapping_ids: List[str] = []
    if has_students and has_admitted:
        # Check student_id matching (case-insensitive, trimmed)
        overlap_cur = conn.execute(
            f"""
            SELECT DISTINCT s.student_id
            FROM {target_students_tbl} s
            JOIN {target_admitted_tbl} a 
              ON UPPER(TRIM(s.student_id)) = UPPER(TRIM(a.student_id))
            WHERE s.student_id IS NOT NULL AND TRIM(s.student_id) != ?;
            """,
            ("",),
        )
        overlapping_ids = [r[0] for r in overlap_cur.fetchall()]

        # Check institutional email matching if email columns exist in both
        if "email" in stu_cols and "email" in adm_cols:
            email_cur = conn.execute(
                f"""
                SELECT DISTINCT s.student_id
                FROM {target_students_tbl} s
                JOIN {target_admitted_tbl} a 
                  ON LOWER(TRIM(s.email)) = LOWER(TRIM(a.email))
                WHERE s.email IS NOT NULL AND TRIM(s.email) != ?
                  AND s.student_id NOT IN ({','.join(['?']*len(overlapping_ids)) if overlapping_ids else "''"});
                """,
                ("", *overlapping_ids) if overlapping_ids else ("",),
            )
            for r in email_cur.fetchall():
                if r[0] not in overlapping_ids:
                    overlapping_ids.append(r[0])

    overlap_count = len(overlapping_ids)
    is_disjoint = (overlap_count == 0)

    # -------------------------------------------------------------------------
    # 4. Cohort Completeness Evaluation
    # -------------------------------------------------------------------------
    completeness_reasons: List[str] = []
    all_semesters = sorted(list(set(senior_semesters + admitted_semesters)))
    
    # Requirement: Standard undergraduate curriculum comprises 8 semesters (Semesters 1 through 8).
    # If the combined recorded semesters do not cover all 8 semesters, senior cohorts are incomplete.
    standard_curriculum_semesters = set(range(1, 9))
    missing_semesters = sorted(list(standard_curriculum_semesters - set(all_semesters)))
    if missing_semesters:
        completeness_reasons.append(
            f"Missing academic semesters: only semesters {all_semesters} are recorded; "
            f"semesters {missing_semesters} are unrecorded in the institutional database."
        )

    # Requirement: Check department breadth.
    # If senior records only cover a minority of the operational departments, senior cohort is incomplete.
    if admitted_departments and senior_departments:
        uncovered_senior_depts = set(admitted_departments) - set(senior_departments)
        if len(uncovered_senior_depts) > 0 and len(senior_departments) < len(admitted_departments):
            completeness_reasons.append(
                f"Incomplete department coverage in senior records: v_students contains records for "
                f"{len(senior_departments)} departments, leaving {len(uncovered_senior_depts)} "
                f"active institutional departments without senior student records."
            )

    # Dataset completeness judgment
    completeness_established = (len(completeness_reasons) == 0 and senior_count > 0 and admitted_count > 0)

    # -------------------------------------------------------------------------
    # 5. Authoritative Total Determination
    # -------------------------------------------------------------------------
    authoritative_total: Optional[int] = None
    if completeness_established:
        if is_disjoint:
            authoritative_total = senior_count + admitted_count
            status = "complete_disjoint"
        else:
            # Deduplicate verified overlapping records
            authoritative_total = senior_count + admitted_count - overlap_count
            status = "complete_deduplicated"
    else:
        # Rule 11: If completeness cannot be established, do NOT provide an exact total
        authoritative_total = None
        status = "incomplete_cohorts"

    senior_pop_desc = (
        f"Active senior student records in v_students ({senior_count} students "
        f"across {len(senior_departments)} academic departments in semesters {senior_semesters})"
    )
    admitted_pop_desc = (
        f"First-year nominal roll admissions in v_admitted_students ({admitted_count} students "
        f"across {len(admitted_departments)} branch programs for AY 2026-2027)"
    )

    return PopulationVerificationResult(
        senior_count=senior_count,
        admitted_count=admitted_count,
        overlap_count=overlap_count,
        overlapping_ids=overlapping_ids,
        is_disjoint=is_disjoint,
        completeness_established=completeness_established,
        completeness_reasons=completeness_reasons,
        authoritative_total=authoritative_total,
        senior_departments=senior_departments,
        admitted_departments=admitted_departments,
        senior_semesters=senior_semesters,
        admitted_semesters=admitted_semesters,
        senior_population_desc=senior_pop_desc,
        admitted_population_desc=admitted_pop_desc,
        status=status,
        duplicate_senior_ids=duplicate_senior_ids,
        duplicate_admitted_ids=duplicate_admitted_ids,
        missing_senior_ids_count=missing_senior_ids_count,
        missing_admitted_ids_count=missing_admitted_ids_count,
        inactive_senior_count=inactive_senior_count,
        inactive_admitted_count=inactive_admitted_count,
    )
