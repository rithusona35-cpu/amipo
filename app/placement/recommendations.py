"""Placement Skill Gap Analysis and Learning Path Recommendation Engine (STEP PLACEMENT-ENGINE).

1. skill_gap(student_id, role_id): Identifies missing and below-proficiency skills,
   each typed as language, framework, tool, or soft.
2. recommend_learning(student_id, role_id): Recommends catalog modules from v_module_catalog
   covering the gaps, ordered by gaps closed, with module record_ids.
   Unmapped skills are explicitly reported as unmapped, NEVER invented.
3. Everything returns evidence objects with record_ids.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.criteria_engine import ProficiencyScale
from app.core.skills import get_skill_type, normalize_skill_name
from app.database.init_db import get_db_connection
from app.services.skill_module_mapper import get_skill_module_mapper

logger = logging.getLogger(__name__)


# Standard default target skills per canonical institutional role if criteria table lacks explicit skills
ROLE_DEFAULT_SKILLS = {
    "software development engineer": [
        ("Python", "intermediate", "language"),
        ("SQL", "intermediate", "language"),
        ("Docker", "intermediate", "tool"),
        ("Communication", "intermediate", "soft"),
    ],
    "data engineer": [
        ("SQL", "advanced", "language"),
        ("Python", "intermediate", "language"),
        ("PostgreSQL", "intermediate", "tool"),
        ("Communication", "intermediate", "soft"),
    ],
    "systems associate": [
        ("Python", "beginner", "language"),
        ("Docker", "beginner", "tool"),
        ("Communication", "intermediate", "soft"),
    ],
    "graduate engineer trainee": [
        ("C++", "beginner", "language"),
        ("Communication", "intermediate", "soft"),
    ],
}


@dataclass
class SkillGapItem:
    """Individual skill gap item with canonical typing and proficiency levels."""
    skill_name: str
    skill_type: str  # 'language', 'framework', 'tool', 'soft'
    required_proficiency: str
    actual_proficiency: str
    status: str  # 'missing' or 'below_proficiency'
    reason: str = ""

    @property
    def required_level(self) -> str:
        return self.required_proficiency

    @property
    def current_level(self) -> str:
        return self.actual_proficiency


@dataclass
class SkillGapReport:
    """Structured report of student skill deficiencies against a company or role."""
    student_id: str
    student_name: str
    company_id: str
    company_name: str
    role: str
    missing_skills: List[SkillGapItem] = field(default_factory=list)
    below_proficiency_skills: List[SkillGapItem] = field(default_factory=list)
    possessed_skills: List[str] = field(default_factory=list)
    has_gap: bool = True
    evidence: List[Dict[str, str]] = field(default_factory=list)
    summary: str = ""

    @property
    def total_gaps_count(self) -> int:
        return len(self.missing_skills) + len(self.below_proficiency_skills)


@dataclass
class LearningModuleRecommendation:
    """Recommended catalog module covering one or more skill gaps."""
    module_code: str
    title: str
    description: str
    department: str
    credits: int
    duration_hours: int
    skills_addressed: List[str]
    record_id: str

    @property
    def gaps_covered(self) -> List[str]:
        return self.skills_addressed


@dataclass
class LearningRecommendationReport:
    """Recommended curriculum path to close student skill gaps."""
    student_id: str
    student_name: str
    company_id: str
    company_name: str
    role: str
    total_gaps: int
    recommended_modules: List[LearningModuleRecommendation] = field(default_factory=list)
    unmapped_skills: List[str] = field(default_factory=list)
    evidence: List[Dict[str, str]] = field(default_factory=list)
    summary: str = ""


def skill_gap(
    student_id: str,
    role_id: Optional[str] = None,
    company_id: Optional[str] = None,
    target_skills: Optional[List[str]] = None,
    conn: Optional[Any] = None,
    db_path: Optional[Path | str] = None,
    user_context: Optional[Any] = None,
) -> SkillGapReport:
    """Analyzes student skill gaps against target role and company requirements.
    
    Categorizes deficiencies into missing skills and below-proficiency skills,
    each typed as language, framework, tool, or soft.
    """
    from app.core.config import settings
    if settings.access_mode in ("strict", "identified_strict") and user_context is not None:
        from app.database.query_templates import check_template_access
        check_template_access("student_skill_gap", user_context, target_student_id=student_id)

    close_conn = False
    if conn is None:
        conn = get_db_connection(db_path)
        close_conn = True

    try:
        cur = conn.cursor()

        # 1. Fetch Student Profile
        cur.execute("SELECT student_id, name, department FROM v_students WHERE UPPER(student_id) = UPPER(?)", (student_id.strip(),))
        stu_row = cur.fetchone()
        if not stu_row:
            return SkillGapReport(
                student_id=student_id,
                student_name="Unknown Student",
                company_id=company_id or "UNKNOWN",
                company_name=company_id or "Unknown Company",
                role=role_id or "General",
                summary=f"Student ID '{student_id}' not found.",
            )
        sid, sname, sdept = stu_row

        # 2. Fetch Student Skills from v_skill_proficiency (with fallback to v_student_skills)
        cur.execute(
            """
            SELECT skill_name, skill_type, proficiency_level, proficiency_score
            FROM v_skill_proficiency
            WHERE UPPER(student_id) = UPPER(?)
            """,
            (sid,),
        )
        skill_rows = cur.fetchall()
        stu_skills: Dict[str, Dict[str, Any]] = {}
        evidence_dict: Dict[str, str] = {}
        evidence_dict[f"v_students:{sid}"] = f"Student {sid} ({sname}), Department of {sdept}."

        if skill_rows:
            for s_name, s_type, p_lvl, p_score in skill_rows:
                norm_s = normalize_skill_name(s_name)
                stu_skills[norm_s.lower()] = {
                    "name": norm_s,
                    "type": s_type,
                    "level": str(p_lvl).lower(),
                    "score": p_score,
                }
                evidence_dict[f"v_skill_proficiency:{sid}:{norm_s}"] = (
                    f"Student {sid} possesses {s_type} '{norm_s}' at {p_lvl} level (rank {p_score})."
                )
        else:
            cur.execute("SELECT skill FROM v_student_skills WHERE UPPER(student_id) = UPPER(?)", (sid,))
            for (raw_s,) in cur.fetchall():
                norm_s = normalize_skill_name(raw_s)
                stype = get_skill_type(norm_s)
                stu_skills[norm_s.lower()] = {
                    "name": norm_s,
                    "type": stype,
                    "level": "intermediate",
                    "score": 2,
                }
                evidence_dict[f"v_student_skills:{sid}:{norm_s}"] = f"Student {sid} possesses technical skill '{norm_s}'."

        # 3. Resolve Target Company & Role
        comp_query = (company_id or "").strip()
        comp_record = None
        if comp_query:
            cur.execute(
                """
                SELECT company_id, name, role
                FROM v_companies
                WHERE UPPER(company_id) = UPPER(?) OR UPPER(name) LIKE UPPER(?)
                LIMIT 1
                """,
                (comp_query, f"%{comp_query}%"),
            )
            comp_record = cur.fetchone()

        if not comp_record and company_id:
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
                comp_record = (cand[0], cand[1], cand[2])

        if not comp_record:
            cur.execute("SELECT company_id, name, role FROM v_companies LIMIT 1")
            comp_record = cur.fetchone()

        c_id, c_name, c_role = comp_record
        eff_role = role_id or c_role or "General"

        # 4. Gather Target Skills from Criteria or Defaults
        target_skill_specs: List[Tuple[str, str, str]] = []  # (name, level, type)

        if target_skills:
            for item in target_skills:
                if ":" in item:
                    sk_part, lvl_part = item.split(":", 1)
                else:
                    sk_part, lvl_part = item, "intermediate"
                norm_sk = normalize_skill_name(sk_part.strip())
                target_skill_specs.append((norm_sk, lvl_part.strip().lower(), get_skill_type(norm_sk)))
        else:
            cur.execute(
                """
                SELECT field, operator, value, rule_type
                FROM v_company_criteria
                WHERE (UPPER(company_id) = UPPER(?) OR UPPER(company_name) = UPPER(?))
                  AND (role IS NULL OR UPPER(role) = UPPER(?) OR ? IS NULL)
                  AND field IN ('skills', 'technical_skills', 'skill')
                """,
                (c_id, c_name, eff_role, role_id),
            )
            crit_skills = cur.fetchall()
            for fld, op, val, r_type in crit_skills:
                evidence_dict[f"v_company_criteria:{c_id}:skills"] = f"Criteria rule for {c_name} ({eff_role}): skills {op} {val} [{r_type}]."
                if ":" in str(val):
                    sk_part, lvl_part = str(val).split(":", 1)
                else:
                    sk_part, lvl_part = str(val), "intermediate"
                norm_sk = normalize_skill_name(sk_part.strip())
                target_skill_specs.append((norm_sk, lvl_part.strip().lower(), get_skill_type(norm_sk)))

        if not target_skill_specs:
            # Fall back to canonical role defaults
            role_key = eff_role.lower()
            matched_defaults = None
            for rk, defaults in ROLE_DEFAULT_SKILLS.items():
                if rk in role_key or role_key in rk:
                    matched_defaults = defaults
                    break
            if not matched_defaults:
                matched_defaults = ROLE_DEFAULT_SKILLS["software development engineer"]
            target_skill_specs = matched_defaults

        # 5. Evaluate Gaps
        scale = ProficiencyScale()
        missing_list: List[SkillGapItem] = []
        below_prof_list: List[SkillGapItem] = []
        possessed_list: List[str] = []

        for req_skill, req_level, expected_type in target_skill_specs:
            norm_target = normalize_skill_name(req_skill)
            stype = expected_type or get_skill_type(norm_target)
            req_rank = scale.get_rank(req_level)
            stu_info = stu_skills.get(norm_target.lower())

            if not stu_info:
                missing_list.append(
                    SkillGapItem(
                        skill_name=norm_target,
                        skill_type=stype,
                        required_proficiency=req_level.capitalize(),
                        actual_proficiency="None",
                        status="missing",
                        reason=f"Skill '{norm_target}' ({stype}) is completely missing from student inventory.",
                    )
                )
            else:
                stu_rank = stu_info.get("score") or scale.get_rank(stu_info["level"])
                actual_lvl = stu_info["level"].capitalize()
                if stu_rank < req_rank:
                    below_prof_list.append(
                        SkillGapItem(
                            skill_name=norm_target,
                            skill_type=stype,
                            required_proficiency=req_level.capitalize(),
                            actual_proficiency=actual_lvl,
                            status="below_proficiency",
                            reason=f"Skill '{norm_target}' ({stype}) is at {actual_lvl} level; requires {req_level.capitalize()}.",
                        )
                    )
                else:
                    possessed_list.append(f"{norm_target} ({actual_lvl})")

        has_gap = len(missing_list) > 0 or len(below_prof_list) > 0

        summary_parts = []
        if missing_list:
            missing_names = [f"{g.skill_name} [{g.skill_type}]" for g in missing_list]
            summary_parts.append(f"Missing skills: {', '.join(missing_names)}")
        if below_prof_list:
            below_names = [f"{g.skill_name} [{g.skill_type}: {g.actual_proficiency} < {g.required_proficiency}]" for g in below_prof_list]
            summary_parts.append(f"Below required proficiency: {', '.join(below_names)}")
        if not has_gap:
            summary = f"No skill gap identified; candidate {sid} possesses all required competencies for {c_name} ({eff_role})."
        else:
            summary = f"Skill gap identified for {sid} for {c_name} ({eff_role}). " + "; ".join(summary_parts) + "."

        evidence_list = [{"record_id": k, "snippet": v} for k, v in evidence_dict.items()]

        return SkillGapReport(
            student_id=sid,
            student_name=sname,
            company_id=c_id,
            company_name=c_name,
            role=eff_role,
            missing_skills=missing_list,
            below_proficiency_skills=below_prof_list,
            possessed_skills=possessed_list,
            has_gap=has_gap,
            evidence=evidence_list,
            summary=summary,
        )

    finally:
        if close_conn:
            conn.close()


def recommend_learning(
    student_id: str,
    role_id: Optional[str] = None,
    company_id: Optional[str] = None,
    conn: Optional[Any] = None,
    db_path: Optional[Path | str] = None,
    user_context: Optional[Any] = None,
) -> LearningRecommendationReport:
    """Recommends curriculum modules from v_module_catalog to close student skill gaps.
    
    Modules are ordered by gaps closed (greedy set cover). Unmapped skills are
    explicitly reported under unmapped_skills, NEVER invented.
    """
    close_conn = False
    if conn is None:
        conn = get_db_connection(db_path)
        close_conn = True

    try:
        # Step 1: Run skill gap analysis
        gap_rep = skill_gap(student_id, role_id=role_id, company_id=company_id, conn=conn, db_path=db_path, user_context=user_context)

        all_gap_items = gap_rep.missing_skills + gap_rep.below_proficiency_skills
        if not all_gap_items:
            return LearningRecommendationReport(
                student_id=gap_rep.student_id,
                student_name=gap_rep.student_name,
                company_id=gap_rep.company_id,
                company_name=gap_rep.company_name,
                role=gap_rep.role,
                total_gaps=0,
                recommended_modules=[],
                unmapped_skills=[],
                evidence=gap_rep.evidence,
                summary=f"Candidate {gap_rep.student_id} possesses all required competencies for {gap_rep.company_name} ({gap_rep.role}); no bridging modules required.",
            )

        # Step 2: Use SkillModuleMapper to map gaps to official modules in v_module_catalog
        mapper = get_skill_module_mapper()
        module_to_gaps: Dict[str, List[str]] = {}
        unmapped_skills: List[str] = []
        evidence_dict: Dict[str, str] = {ev["record_id"]: ev["snippet"] for ev in gap_rep.evidence}

        for item in all_gap_items:
            res = mapper.match_skill(item.skill_name)
            if res.module_code and res.is_in_catalog:
                module_to_gaps.setdefault(res.module_code, []).append(item.skill_name)
            else:
                unmapped_skills.append(item.skill_name)

        # Step 3: Order modules by gaps closed (descending count of gaps closed)
        ordered_module_codes = sorted(
            module_to_gaps.keys(),
            key=lambda code: (
                -len(module_to_gaps[code]),
                mapper.modules[code].credits if code in mapper.modules else 3,
                code,
            ),
        )

        recommended_modules: List[LearningModuleRecommendation] = []
        for code in ordered_module_codes:
            mod = mapper.modules.get(code)
            if not mod:
                continue

            rec_id = f"v_module_catalog:{code}"
            evidence_dict[rec_id] = (
                f"Module {code} ({mod.title}): Department: {mod.department}, Credits: {mod.credits}, Duration: {mod.duration_hours}h. Skills covered: {', '.join(mod.skills_covered)}."
            )

            rec_item = LearningModuleRecommendation(
                module_code=code,
                title=mod.title,
                description=mod.description,
                department=mod.department,
                credits=mod.credits,
                duration_hours=mod.duration_hours,
                skills_addressed=module_to_gaps[code],
                record_id=rec_id,
            )
            recommended_modules.append(rec_item)

        total_gaps = len(all_gap_items)
        summary = (
            f"Recommended {len(recommended_modules)} catalog module(s) to close {total_gaps - len(unmapped_skills)} "
            f"of {total_gaps} skill gaps for student {gap_rep.student_id} ({gap_rep.student_name})."
        )
        if unmapped_skills:
            summary += f" Unmapped skills without catalog modules: {', '.join(unmapped_skills)}."

        evidence_list = [{"record_id": k, "snippet": v} for k, v in evidence_dict.items()]

        return LearningRecommendationReport(
            student_id=gap_rep.student_id,
            student_name=gap_rep.student_name,
            company_id=gap_rep.company_id,
            company_name=gap_rep.company_name,
            role=gap_rep.role,
            total_gaps=total_gaps,
            recommended_modules=recommended_modules,
            unmapped_skills=unmapped_skills,
            evidence=evidence_list,
            summary=summary,
        )

    finally:
        if close_conn:
            conn.close()
