"""Placement Eligibility Matcher (STEP PLACEMENT-ENGINE).

Evaluates per-criterion PASS / FAIL / UNKNOWN status for a student against
company and role recruitment rules loaded from v_company_criteria.
Produces structured evidence objects with record_ids for every student row and criterion.
"""

from dataclasses import dataclass, field
from enum import Enum
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.criteria_engine import (
    CriteriaEngine,
    CriteriaRule,
    EvaluationOutcome,
    ProficiencyScale,
    normalize_numeric,
    FIELD_ALIASES,
)
from app.core.skills import normalize_skill_name
from app.database.init_db import get_db_connection

logger = logging.getLogger(__name__)


@dataclass
class CriterionEvaluation:
    """Detailed evaluation of a single recruitment criterion."""
    field: str
    operator: str
    required_value: Any
    actual_value: Any
    outcome: EvaluationOutcome
    rule_type: str = "required"
    reason: str = ""
    record_ids: List[str] = field(default_factory=list)


@dataclass
class EligibilityReport:
    """Complete three-valued placement eligibility evaluation."""
    student_id: str
    student_name: str
    company_id: str
    company_name: str
    role: str
    overall_outcome: EvaluationOutcome
    evaluations: List[CriterionEvaluation] = field(default_factory=list)
    passed_criteria: List[str] = field(default_factory=list)
    failed_criteria: List[str] = field(default_factory=list)
    unknown_criteria: List[str] = field(default_factory=list)
    unrequired_criteria: List[str] = field(default_factory=list)
    preferred_passed: List[str] = field(default_factory=list)
    preferred_failed: List[str] = field(default_factory=list)
    evidence: List[Dict[str, str]] = field(default_factory=list)
    summary_reason: str = ""
    is_eligible: bool = False

    def __post_init__(self):
        self.is_eligible = (self.overall_outcome == EvaluationOutcome.PASS)

    @property
    def criteria_evaluations(self) -> List[CriterionEvaluation]:
        return self.evaluations


def check_eligibility(
    student_id: str,
    company_id: Optional[str] = None,
    role_id: Optional[str] = None,
    conn: Optional[Any] = None,
    db_path: Optional[Path | str] = None,
    user_context: Optional[Any] = None,
) -> EligibilityReport:
    """Evaluates student placement eligibility with per-criterion actual vs required comparison.
    
    Args:
        student_id: Unique student ID (e.g., 'STU001').
        company_id: Company ID ('COMP001') or corporate name ('TechNova Systems').
        role_id: Specific job role designation (optional).
        conn: Optional active SQLite connection.
        db_path: Optional path to SQLite database.
        user_context: Optional UserContext for strict mode role authorization.
        
    Returns:
        EligibilityReport with complete three-valued breakdown and evidence citations.
    """
    from app.core.config import settings
    if settings.access_mode in ("strict", "identified_strict") and user_context is not None:
        from app.database.query_templates import check_template_access
        check_template_access("company_eligibility_check", user_context, target_student_id=student_id)

    close_conn = False
    if conn is None:
        conn = get_db_connection(db_path)
        close_conn = True

    try:
        cur = conn.cursor()

        # 1. Fetch Student Profile from v_students
        cur.execute(
            "SELECT student_id, name, department, semester, cgpa, email FROM v_students WHERE UPPER(student_id) = UPPER(?)",
            (student_id.strip(),),
        )
        stu_row = cur.fetchone()
        if not stu_row:
            return EligibilityReport(
                student_id=student_id,
                student_name="Unknown Student",
                company_id=company_id or "UNKNOWN",
                company_name=company_id or "Unknown Company",
                role=role_id or "General",
                overall_outcome=EvaluationOutcome.UNKNOWN,
                summary_reason=f"Student ID '{student_id}' not found in official institutional records.",
            )

        sid, sname, sdept, ssem, scgpa, semail = stu_row

        # 2. Fetch Student Attendance from v_attendance
        cur.execute(
            "SELECT AVG(attendance_percentage) FROM v_attendance WHERE UPPER(student_id) = UPPER(?)",
            (sid,),
        )
        att_row = cur.fetchone()
        avg_att = round(att_row[0], 1) if att_row and att_row[0] is not None else None

        # 3. Fetch Student Arrears from v_grades
        cur.execute(
            "SELECT COUNT(*) FROM v_grades WHERE UPPER(student_id) = UPPER(?) AND UPPER(grade) IN ('U', 'RA', 'F')",
            (sid,),
        )
        arr_row = cur.fetchone()
        active_arrears = arr_row[0] if arr_row else 0

        # 4. Fetch Student Skills from v_skill_proficiency (with fallback to v_student_skills)
        cur.execute(
            """
            SELECT skill_name, skill_type, proficiency_level, proficiency_score
            FROM v_skill_proficiency
            WHERE UPPER(student_id) = UPPER(?)
            """,
            (sid,),
        )
        skill_rows = cur.fetchall()
        student_skills: Dict[str, Dict[str, Any]] = {}
        if skill_rows:
            for s_name, s_type, p_lvl, p_score in skill_rows:
                norm_s = normalize_skill_name(s_name)
                student_skills[norm_s.lower()] = {
                    "canonical_name": norm_s,
                    "skill_type": s_type,
                    "level": str(p_lvl).lower(),
                    "score": p_score,
                }
        else:
            # Fallback to baseline v_student_skills
            cur.execute("SELECT skill FROM v_student_skills WHERE UPPER(student_id) = UPPER(?)", (sid,))
            for (raw_s,) in cur.fetchall():
                norm_s = normalize_skill_name(raw_s)
                student_skills[norm_s.lower()] = {
                    "canonical_name": norm_s,
                    "skill_type": "tool",
                    "level": "intermediate",
                    "score": 2,
                }

        # 5. Fetch Student Coding Challenge performance from v_coding_challenges
        cur.execute(
            "SELECT MAX(percentile), MAX(rating) FROM v_coding_challenges WHERE UPPER(student_id) = UPPER(?)",
            (sid,),
        )
        code_row = cur.fetchone()
        coding_percentile = code_row[0] if code_row and code_row[0] is not None else None

        # 6. Resolve Company Information from v_companies
        comp_query = (company_id or "").strip()
        comp_record = None
        if comp_query:
            cur.execute(
                """
                SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
                FROM v_companies
                WHERE UPPER(company_id) = UPPER(?) OR UPPER(name) LIKE UPPER(?)
                LIMIT 1
                """,
                (comp_query, f"%{comp_query}%"),
            )
            comp_record = cur.fetchone()

        if not comp_record and company_id:
            # Check v_company_criteria for company name match
            cur.execute(
                """
                SELECT DISTINCT company_id, company_name, role
                FROM v_company_criteria
                WHERE UPPER(company_id) = UPPER(?) OR UPPER(company_name) LIKE UPPER(?)
                LIMIT 1
                """,
                (comp_query, f"%{comp_query}%"),
            )
            cand = cur.fetchone()
            if cand:
                comp_record = (cand[0], cand[1], None, None, cand[2], None)

        if not comp_record and company_id:
            return EligibilityReport(
                student_id=sid,
                student_name=sname,
                company_id=comp_query,
                company_name=comp_query,
                role=role_id or "General",
                overall_outcome=EvaluationOutcome.UNKNOWN,
                summary_reason=f"Company '{comp_query}' is not a recognized recruiting company in institutional records. Verified active recruiting companies are: TechNova Systems, CoreMech Dynamics, QuantFin Analytics, and Apex Innovations.",
                evidence=[{"record_id": "db:companies", "snippet": f"Company '{comp_query}' not found in official institutional company records."}],
            )

        if not comp_record:
            # Fallback to default company if none matched and no explicit company was requested
            cur.execute("SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa FROM v_companies LIMIT 1")
            comp_record = cur.fetchone()

        c_id, c_name, c_min_cgpa, c_depts, c_role, c_pkg = comp_record
        effective_role = role_id or c_role or "General"

        # 7. Fetch Rules from v_company_criteria
        cur.execute(
            """
            SELECT company_id, company_name, role, field, operator, value, unit, rule_type
            FROM v_company_criteria
            WHERE (UPPER(company_id) = UPPER(?) OR UPPER(company_name) = UPPER(?))
              AND (role IS NULL OR UPPER(role) = UPPER(?) OR ? IS NULL)
            """,
            (c_id, c_name, effective_role, role_id),
        )
        rule_rows = cur.fetchall()

        # If no explicit criteria found in view, generate standard rules from company profile
        if not rule_rows:
            rule_rows = []
            if c_min_cgpa is not None:
                rule_rows.append((c_id, c_name, effective_role, "cgpa", ">=", str(c_min_cgpa), "grade_point", "required"))
            if c_depts:
                rule_rows.append((c_id, c_name, effective_role, "department", "in", c_depts, "text", "required"))
            rule_rows.append((c_id, c_name, effective_role, "active_arrears", "==", "0", "count", "required"))
            rule_rows.append((c_id, c_name, effective_role, "attendance", ">=", "75.0", "percentage", "required"))

        # 8. Fetch Additional Student Canonical Fields
        # A. Projects from v_project_experience
        cur.execute("SELECT project_name FROM v_project_experience WHERE UPPER(student_id) = UPPER(?)", (sid,))
        stu_projects = [r[0] for r in cur.fetchall()]

        # B. Communication Rating from v_communication_rating
        cur.execute("SELECT overall_rating FROM v_communication_rating WHERE UPPER(student_id) = UPPER(?)", (sid,))
        comm_r = cur.fetchone()
        comm_rating = comm_r[0] if comm_r and comm_r[0] is not None else None

        # C. Admission Cutoff / 12th from v_admitted_students
        cur.execute("SELECT cutoff FROM v_admitted_students WHERE UPPER(student_id) = UPPER(?)", (sid,))
        admit_r = cur.fetchone()
        admit_cutoff = admit_r[0] if admit_r and admit_r[0] is not None else None

        # Base student evidence
        evidence_dict: Dict[str, str] = {}
        stu_rec_id = f"v_students:{sid}"
        evidence_dict[stu_rec_id] = f"Student {sid} ({sname}): Department of {sdept}, CGPA: {scgpa}"
        if avg_att is not None:
            evidence_dict[f"v_attendance:{sid}"] = f"Student {sid} overall attendance average: {avg_att:.1f}%"
        evidence_dict[f"v_grades:{sid}"] = f"Student {sid} active academic arrears count: {active_arrears}"
        if stu_projects:
            evidence_dict[f"v_project_experience:{sid}"] = f"Student {sid} project portfolio: {len(stu_projects)} project(s) recorded"
        if comm_rating is not None:
            evidence_dict[f"v_communication_rating:{sid}"] = f"Student {sid} placement communication rating: {comm_rating}"
        if admit_cutoff is not None:
            evidence_dict[f"v_admitted_students:{sid}"] = f"Student {sid} admission cutoff: {admit_cutoff}"

        # 9. Build Canonical Student Dictionary
        skills_formatted = [f"{s_info['canonical_name']}:{s_info['level']}" for s_info in student_skills.values()]
        student_dict: Dict[str, Any] = {
            "student_id": sid,
            "name": sname,
            "student_name": sname,
            "department": sdept,
            "branch": sdept,
            "semester": ssem,
            "cgpa": scgpa,
            "email": semail,
            "attendance": avg_att,
            "attendance_percentage": avg_att,
            "active_arrears": active_arrears,
            "standing_arrears": active_arrears,
            "historical_arrears": 0,
            "coding_score": coding_percentile,
            "coding_percentile": coding_percentile,
            "skills": skills_formatted if skills_formatted else None,
            "technical_skills": skills_formatted if skills_formatted else None,
            "projects": stu_projects if stu_projects else None,
            "communication": comm_rating,
            "tenth_percentage": None,
            "twelfth_percentage": admit_cutoff,
            "education_gap": 0,
        }

        # 10. Evaluate Rules via CriteriaEngine
        engine = CriteriaEngine()
        rule_objects = [
            CriteriaRule(
                field=fld,
                operator=op,
                value=val,
                unit=unit,
                rule_type=r_type or "required",
                company_id=r_cid,
                company_name=r_cname,
                role=r_role,
            )
            for r_cid, r_cname, r_role, fld, op, val, unit, r_type in rule_rows
        ]

        evaluations: List[CriterionEvaluation] = []
        passed_list: List[str] = []
        failed_list: List[str] = []
        unknown_list: List[str] = []
        pref_passed: List[str] = []
        pref_failed: List[str] = []

        for rule in rule_objects:
            res = engine.evaluate_criterion(student_dict, rule)
            fld_clean = rule.field
            op_clean = rule.operator
            r_type_clean = rule.rule_type
            crit_rec_id = f"v_company_criteria:{c_id}:{fld_clean}"
            evidence_dict[crit_rec_id] = f"Criterion for {c_name} ({effective_role}): {fld_clean} {op_clean} {rule.value} [{r_type_clean}]"

            actual_val = res.student_value
            if isinstance(actual_val, float) and actual_val.is_integer() and fld_clean in ("active_arrears", "standing_arrears", "arrears", "projects", "education_gap"):
                actual_val = int(actual_val)

            crit_eval = CriterionEvaluation(
                field=fld_clean,
                operator=op_clean,
                required_value=rule.value,
                actual_value=actual_val,
                outcome=res.outcome,
                rule_type=r_type_clean,
                reason=res.reason,
                record_ids=[stu_rec_id, crit_rec_id],
            )
            evaluations.append(crit_eval)

            label = f"{fld_clean} ({res.reason})"
            if r_type_clean == "required":
                if res.outcome == EvaluationOutcome.PASS:
                    passed_list.append(label)
                elif res.outcome == EvaluationOutcome.FAIL:
                    failed_list.append(label)
                else:
                    unknown_list.append(label)
            else:
                if res.outcome == EvaluationOutcome.PASS:
                    pref_passed.append(label)
                else:
                    pref_failed.append(label)

        # 11. Missing Criteria Check (Requirement: state 'not required')
        evaluated_canonical = {FIELD_ALIASES.get(r.field, r.field) for r in rule_objects}
        standard_fields = [
            ("tenth_percentage", "10th percentage"),
            ("twelfth_percentage", "12th percentage"),
            ("education_gap", "education gap"),
            ("projects", "projects"),
            ("communication", "communication"),
        ]
        unrequired_list = [
            f"{label}: not required"
            for fld, label in standard_fields
            if fld not in evaluated_canonical
        ]

        # 12. Compute Overall Outcome
        if failed_list:
            overall = EvaluationOutcome.FAIL
            summary = f"Student {sid} is not eligible for {c_name} ({effective_role}). Failed criteria: {'; '.join(failed_list)}."
        elif unknown_list:
            overall = EvaluationOutcome.UNKNOWN
            summary = f"Student {sid} eligibility for {c_name} ({effective_role}) cannot be determined. Missing criteria: {'; '.join(unknown_list)}."
        else:
            overall = EvaluationOutcome.PASS
            summary = f"Student {sid} meets all required criteria for {c_name} ({effective_role}). Verified: {'; '.join(passed_list)}."

        evidence_list = [{"record_id": k, "snippet": v} for k, v in evidence_dict.items()]

        return EligibilityReport(
            student_id=sid,
            student_name=sname,
            company_id=c_id,
            company_name=c_name,
            role=effective_role,
            overall_outcome=overall,
            evaluations=evaluations,
            passed_criteria=passed_list,
            failed_criteria=failed_list,
            unknown_criteria=unknown_list,
            preferred_passed=pref_passed,
            preferred_failed=pref_failed,
            unrequired_criteria=unrequired_list,
            evidence=evidence_list,
            summary_reason=summary,
        )

    finally:
        if close_conn:
            conn.close()
