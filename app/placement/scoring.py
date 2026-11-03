"""Placement Candidate Scoring and Ranking Engine (STEP PLACEMENT-ENGINE).

Computes 0-1 suitability scores across 6 weighted components:
1. skill_coverage (0.30)
2. cgpa_margin (0.20)
3. coding_performance (0.20)
4. project_relevance (0.15)
5. attendance (0.08)
6. communication (0.07)

Applies deterministic tie-breaking:
Primary: suitability_score (desc)
Secondary: cgpa (desc)
Tertiary: coding_percentile (desc)
Quaternary: student_id (asc)

Returns evidence objects with record_ids for every student row and criterion.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import yaml

from app.core.criteria_engine import ProficiencyScale, normalize_numeric
from app.core.skills import normalize_skill_name
from app.database.init_db import get_db_connection
from app.placement.matcher import check_eligibility, EligibilityReport

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config/placement.yaml")

DEFAULT_SCORING_WEIGHTS = {
    "skill_coverage": 0.30,
    "cgpa_margin": 0.20,
    "coding_performance": 0.20,
    "project_relevance": 0.15,
    "attendance": 0.08,
    "communication": 0.07,
}


@dataclass
class CandidateSuitability:
    """Suitability score and component breakdown for an eligible candidate."""
    student_id: str
    name: str
    department: str
    cgpa: float
    suitability_score: float
    component_breakdown: Dict[str, float]
    rank: int = 1
    coding_percentile: float = 0.0
    attendance_percentage: float = 0.0
    communication_rating: float = 0.0
    record_ids: List[str] = field(default_factory=list)

    @property
    def component_scores(self) -> Dict[str, float]:
        return self.component_breakdown


@dataclass
class CandidateRankingReport:
    """Full candidate suitability ranking report."""
    company_id: str
    company_name: str
    role: str
    top_n: int
    total_eligible: int
    ranked_candidates: List[CandidateSuitability] = field(default_factory=list)
    evidence: List[Dict[str, str]] = field(default_factory=list)
    scoring_weights: Dict[str, float] = field(default_factory=dict)
    summary: str = ""

    @property
    def total_eligible_count(self) -> int:
        return self.total_eligible


def _load_placement_config(config_path: Optional[Path | str] = None) -> Dict[str, Any]:
    """Loads placement weights and parameters from config/placement.yaml."""
    target_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not target_path.exists():
        cand = Path(__file__).resolve().parent.parent.parent / "config" / "placement.yaml"
        if cand.exists():
            target_path = cand

    if target_path.exists():
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as exc:
            logger.warning("Failed loading %s: %s; using default weights", target_path, exc)

    return {"scoring_weights": DEFAULT_SCORING_WEIGHTS}


def rank_candidates(
    company_id: Optional[str] = None,
    role_id: Optional[str] = None,
    top_n: int = 5,
    conn: Optional[Any] = None,
    config_path: Optional[Path | str] = None,
    db_path: Optional[Path | str] = None,
    user_context: Optional[Any] = None,
) -> CandidateRankingReport:
    """Ranks eligible candidates by suitability score in [0, 1] with component breakdown and tie-breaks.
    
    Args:
        company_id: Target company ID or name (e.g., 'TechNova Systems', 'COMP001').
        role_id: Specific job designation (optional).
        top_n: Number of candidates to return (default 5).
        conn: Optional active database connection.
        config_path: Optional path to placement.yaml configuration.
        db_path: Optional path to SQLite database.
        user_context: Optional UserContext for strict mode role authorization.
        
    Returns:
        CandidateRankingReport with ranked candidates, component breakdowns, and citations.
    """
    from app.core.config import settings
    if settings.access_mode in ("strict", "identified_strict") and user_context is not None:
        from app.database.query_templates import check_template_access
        check_template_access("students_eligible_for_company", user_context)

    close_conn = False
    if conn is None:
        conn = get_db_connection(db_path)
        close_conn = True

    try:
        cfg = _load_placement_config(config_path)
        weights = cfg.get("scoring_weights", DEFAULT_SCORING_WEIGHTS)
        thresholds = cfg.get("thresholds", {})
        default_top = thresholds.get("default_top_n", 5)
        max_top = thresholds.get("max_top_n", 50)
        eff_top_n = min(max_top, max(1, top_n or default_top))

        cur = conn.cursor()

        # 1. Resolve Target Company from v_companies
        comp_query = (company_id or "").strip()
        cur.execute(
            """
            SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa
            FROM v_companies
            WHERE UPPER(company_id) = UPPER(?) OR UPPER(name) LIKE UPPER(?)
            LIMIT 1
            """,
            (comp_query, f"%{comp_query}%"),
        )
        comp_row = cur.fetchone()
        if not comp_row:
            cur.execute("SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa FROM v_companies LIMIT 1")
            comp_row = cur.fetchone()

        c_id, c_name, c_min_cgpa, c_depts, c_role, c_pkg = comp_row
        eff_role = role_id or c_role or "General"
        min_cutoff = float(c_min_cgpa) if c_min_cgpa is not None else 6.0

        # 2. Fetch Target Role Criteria from v_company_criteria to assess required skills
        cur.execute(
            """
            SELECT field, operator, value, rule_type
            FROM v_company_criteria
            WHERE (UPPER(company_id) = UPPER(?) OR UPPER(company_name) = UPPER(?))
              AND (role IS NULL OR UPPER(role) = UPPER(?) OR ? IS NULL)
            """,
            (c_id, c_name, eff_role, role_id),
        )
        crit_rows = cur.fetchall()
        target_skills: List[Tuple[str, str, str]] = []  # (skill_name, required_level, rule_type)
        for fld, op, val, r_type in crit_rows:
            if str(fld).strip().lower() in ("skills", "technical_skills", "skill"):
                if ":" in str(val):
                    s_name, s_lvl = str(val).split(":", 1)
                else:
                    s_name, s_lvl = str(val), "intermediate"
                target_skills.append((normalize_skill_name(s_name.strip()), s_lvl.strip().lower(), str(r_type).strip().lower()))

        # 3. Retrieve all students from v_students
        cur.execute("SELECT student_id, name, department, semester, cgpa FROM v_students")
        students = cur.fetchall()

        evidence_dict: Dict[str, str] = {}
        eligible_candidates: List[CandidateSuitability] = []
        scale = ProficiencyScale()

        for sid, sname, sdept, ssem, scgpa in students:
            # Step 1: Check eligibility
            elig = check_eligibility(sid, company_id=c_id, role_id=eff_role, conn=conn)
            if not elig.is_eligible:
                continue

            # Merge eligibility evidence
            for ev in elig.evidence:
                evidence_dict[ev["record_id"]] = ev["snippet"]

            # Step 2: Compute Component 1 - Skill Coverage (0.0 to 1.0)
            cur.execute(
                "SELECT skill_name, proficiency_level, proficiency_score FROM v_skill_proficiency WHERE UPPER(student_id) = UPPER(?)",
                (sid,),
            )
            stu_skill_rows = cur.fetchall()
            stu_skills_map: Dict[str, int] = {}
            if stu_skill_rows:
                for sk_name, p_lvl, p_score in stu_skill_rows:
                    stu_skills_map[normalize_skill_name(sk_name).lower()] = p_score or scale.get_rank(p_lvl)
            else:
                cur.execute("SELECT skill FROM v_student_skills WHERE UPPER(student_id) = UPPER(?)", (sid,))
                for (raw_s,) in cur.fetchall():
                    stu_skills_map[normalize_skill_name(raw_s).lower()] = 2

            if target_skills:
                total_target_pts = len(target_skills)
                earned_pts = 0.0
                for t_skill, t_lvl, r_type in target_skills:
                    stu_rank = stu_skills_map.get(t_skill.lower(), 0)
                    req_rank = scale.get_rank(t_lvl)
                    if stu_rank >= req_rank:
                        earned_pts += 1.0
                    elif stu_rank > 0:
                        earned_pts += (stu_rank / req_rank) * 0.7
                skill_coverage = min(1.0, earned_pts / max(1.0, total_target_pts))
            else:
                # Breadth proxy if no explicit skills
                skill_coverage = min(1.0, len(stu_skills_map) / 4.0)

            # Step 3: Compute Component 2 - CGPA Margin (0.0 to 1.0)
            if scgpa is not None and scgpa >= min_cutoff:
                denom = max(0.5, 10.0 - min_cutoff)
                cgpa_margin = min(1.0, max(0.0, (scgpa - min_cutoff) / denom))
            else:
                cgpa_margin = 0.0

            # Step 4: Compute Component 3 - Coding Performance (0.0 to 1.0)
            cur.execute(
                "SELECT MAX(percentile), MAX(rating), SUM(problems_solved) FROM v_coding_challenges WHERE UPPER(student_id) = UPPER(?)",
                (sid,),
            )
            code_res = cur.fetchone()
            if code_res and code_res[0] is not None:
                coding_pct = float(code_res[0])
                coding_score = min(1.0, max(0.0, coding_pct / 100.0))
                evidence_dict[f"v_coding_challenges:{sid}"] = (
                    f"Student {sid} competitive programming: {code_res[2]} problems solved, rating {code_res[1]}, percentile {coding_pct:.1f}%"
                )
            else:
                coding_pct = 50.0
                coding_score = 0.50

            # Step 5: Compute Component 4 - Project Relevance (0.0 to 1.0)
            cur.execute(
                "SELECT AVG(score_percentage), COUNT(*) FROM v_project_grades WHERE UPPER(student_id) = UPPER(?)",
                (sid,),
            )
            proj_res = cur.fetchone()
            if proj_res and proj_res[0] is not None:
                proj_score = min(1.0, max(0.0, float(proj_res[0]) / 100.0))
                evidence_dict[f"v_project_grades:{sid}"] = f"Student {sid} project evaluation average: {proj_res[0]:.1f}% across {proj_res[1]} projects"
            else:
                proj_score = 0.50

            # Step 6: Compute Component 5 - Attendance (0.0 to 1.0)
            cur.execute(
                "SELECT AVG(attendance_percentage) FROM v_attendance WHERE UPPER(student_id) = UPPER(?)",
                (sid,),
            )
            att_res = cur.fetchone()
            if att_res and att_res[0] is not None:
                att_pct = float(att_res[0])
                att_score = min(1.0, max(0.0, att_pct / 100.0))
                evidence_dict[f"v_attendance:{sid}"] = f"Student {sid} attendance record: {att_pct:.1f}%"
            else:
                att_pct = 75.0
                att_score = 0.75

            # Step 7: Compute Component 6 - Communication (0.0 to 1.0)
            cur.execute(
                "SELECT overall_rating FROM v_communication_rating WHERE UPPER(student_id) = UPPER(?)",
                (sid,),
            )
            comm_res = cur.fetchone()
            if comm_res and comm_res[0] is not None:
                comm_val = float(comm_res[0])
                comm_score = min(1.0, max(0.0, comm_val / 10.0))
                evidence_dict[f"v_communication_rating:{sid}"] = f"Student {sid} communication rating: {comm_val:.1f} / 10.0"
            else:
                comm_val = 7.0
                comm_score = 0.70

            # Step 8: Total Suitability Score
            w_skill = weights.get("skill_coverage", 0.30)
            w_cgpa = weights.get("cgpa_margin", 0.20)
            w_code = weights.get("coding_performance", 0.20)
            w_proj = weights.get("project_relevance", 0.15)
            w_att = weights.get("attendance", 0.08)
            w_comm = weights.get("communication", 0.07)

            total_suitability = (
                w_skill * skill_coverage
                + w_cgpa * cgpa_margin
                + w_code * coding_score
                + w_proj * proj_score
                + w_att * att_score
                + w_comm * comm_score
            )
            total_suitability = round(min(1.0, max(0.0, total_suitability)), 4)

            breakdown = {
                "skill_coverage": round(skill_coverage, 4),
                "cgpa_margin": round(cgpa_margin, 4),
                "coding_performance": round(coding_score, 4),
                "project_relevance": round(proj_score, 4),
                "attendance": round(att_score, 4),
                "communication": round(comm_score, 4),
            }

            candidate_rec_ids = [
                f"v_students:{sid}",
                f"v_attendance:{sid}",
                f"v_company_criteria:{c_id}:cgpa",
            ]
            if f"v_coding_challenges:{sid}" in evidence_dict:
                candidate_rec_ids.append(f"v_coding_challenges:{sid}")
            if f"v_communication_rating:{sid}" in evidence_dict:
                candidate_rec_ids.append(f"v_communication_rating:{sid}")

            cand_obj = CandidateSuitability(
                student_id=sid,
                name=sname,
                department=sdept,
                cgpa=scgpa or 0.0,
                suitability_score=total_suitability,
                component_breakdown=breakdown,
                coding_percentile=coding_pct,
                attendance_percentage=att_pct,
                communication_rating=comm_val,
                record_ids=candidate_rec_ids,
            )
            eligible_candidates.append(cand_obj)

        # 4. Deterministic Tie-Breaking Sort
        # Primary: suitability_score (desc)
        # Secondary: cgpa (desc)
        # Tertiary: coding_percentile (desc)
        # Quaternary: student_id (asc)
        eligible_candidates.sort(
            key=lambda c: (
                -round(c.suitability_score, 4),
                -round(c.cgpa, 2),
                -round(c.coding_percentile, 1),
                c.student_id,
            )
        )

        for i, c in enumerate(eligible_candidates, 1):
            c.rank = i

        top_ranked = eligible_candidates[:eff_top_n]
        total_eligible = len(eligible_candidates)

        summary = (
            f"Evaluated candidates for {c_name} ({eff_role}); {total_eligible} eligible students found. "
            f"Displaying top {len(top_ranked)} ranked by suitability score."
        )

        evidence_list = [{"record_id": k, "snippet": v} for k, v in evidence_dict.items()]

        return CandidateRankingReport(
            company_id=c_id,
            company_name=c_name,
            role=eff_role,
            top_n=eff_top_n,
            total_eligible=total_eligible,
            ranked_candidates=top_ranked,
            evidence=evidence_list,
            scoring_weights=weights,
            summary=summary,
        )

    finally:
        if close_conn:
            conn.close()
