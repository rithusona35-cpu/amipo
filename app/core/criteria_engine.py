"""Data-driven Criteria Engine with Three-Valued Logic (Step F2).

Implements deterministic evaluation of company recruitment and institutional rules:
1. Three-valued evaluation: Every criterion evaluates to PASS, FAIL, or UNKNOWN (missing data).
   UNKNOWN is reported explicitly ("cannot be determined: <field> missing") and is never
   counted as a pass or a fail.
2. Data-driven criteria engine: Evaluates rules loaded from v_company_criteria (field, operator,
   value, unit, required|preferred).
   Supported operators: >=, >, <=, <, ==, !=, in, contains, between, has_skill_level>=.
   Supported canonical fields: cgpa, tenth_percentage, twelfth_percentage, active_arrears,
   standing_arrears, historical_arrears, department, branch, education_gap, attendance,
   attendance_percentage, coding_score, projects, communication, skills.
3. Ordinal proficiency comparison using config/proficiency.yaml.
4. Boundary semantics: Inclusive operators following docs/BEHAVIOR_SPEC.md.
5. Unknown fields reported as "not evaluated".
6. Missing criteria for a company reported as "not required", stated.
"""

from dataclasses import dataclass, field
from enum import Enum
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import yaml


class EvaluationOutcome(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


@dataclass
class CriteriaRule:
    """Represents a single rule row from v_company_criteria."""
    field: str
    operator: str
    value: Any
    unit: Optional[str] = None
    rule_type: str = "required"  # "required" or "preferred"
    company_id: Optional[str] = None
    company_name: Optional[str] = None
    role: Optional[str] = None

    def __post_init__(self):
        self.field = str(self.field).strip().lower()
        self.operator = str(self.operator).strip().lower()
        self.rule_type = str(self.rule_type).strip().lower() if self.rule_type else "required"


@dataclass
class CriterionResult:
    """Outcome of evaluating one rule against a student record."""
    rule: CriteriaRule
    outcome: EvaluationOutcome
    student_value: Any
    reason: str
    details: str = ""


@dataclass
class StudentEligibilityEvaluation:
    """Complete three-valued evaluation for a student against a set of company rules."""
    student_id: str
    student_name: str
    company_name: str
    role: str
    overall_outcome: EvaluationOutcome
    criteria_results: List[CriterionResult] = field(default_factory=list)
    summary_reason: str = ""
    passed_criteria: List[str] = field(default_factory=list)
    failed_criteria: List[str] = field(default_factory=list)
    unknown_criteria: List[str] = field(default_factory=list)
    unrequired_criteria: List[str] = field(default_factory=list)


@dataclass
class RosterEvaluation:
    """Roster of students partitioned into Eligible (PASS), Ineligible (FAIL), and Unknown."""
    company_name: str
    role: str
    eligible_candidates: List[StudentEligibilityEvaluation] = field(default_factory=list)
    ineligible_candidates: List[StudentEligibilityEvaluation] = field(default_factory=list)
    unknown_candidates: List[StudentEligibilityEvaluation] = field(default_factory=list)
    total_evaluated: int = 0
    eligible_count: int = 0
    ineligible_count: int = 0
    unknown_count: int = 0


# Canonical schema fields recognized by the criteria engine
CANONICAL_FIELDS: Set[str] = {
    "cgpa",
    "tenth_percentage",
    "twelfth_percentage",
    "active_arrears",
    "standing_arrears",
    "arrears",
    "historical_arrears",
    "department",
    "branch",
    "education_gap",
    "attendance",
    "attendance_percentage",
    "coding_score",
    "projects",
    "communication",
    "skills",
    "technical_skills",
}

# Mapping of field synonyms to canonical field name
FIELD_ALIASES: Dict[str, str] = {
    "min_cgpa": "cgpa",
    "gpa": "cgpa",
    "10th": "tenth_percentage",
    "10th_percentage": "tenth_percentage",
    "tenth": "tenth_percentage",
    "12th": "twelfth_percentage",
    "12th_percentage": "twelfth_percentage",
    "twelfth": "twelfth_percentage",
    "10th%": "tenth_percentage",
    "12th%": "twelfth_percentage",
    "standing_arrears": "active_arrears",
    "current_arrears": "active_arrears",
    "backlogs": "active_arrears",
    "arrears": "active_arrears",
    "branch": "department",
    "eligible_departments": "department",
    "attendance_percentage": "attendance",
    "technical_skills": "skills",
    "skill": "skills",
    "coding": "coding_score",
    "coding_percentile": "coding_score",
    "coding_rating": "coding_score",
    "education gap": "education_gap",
    "gap": "education_gap",
    "project": "projects",
    "project_experience": "projects",
    "communication_rating": "communication",
}


def normalize_numeric(val: Any) -> Optional[float]:
    """Normalizes numeric values from percentage strings, ratios, commas, or floats."""
    if val is None:
        return None
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    if isinstance(val, (int, float)):
        return float(val)

    s = str(val).strip().replace(",", "")
    if s.endswith("%"):
        s = s[:-1].strip()
    elif "/10" in s:
        s = s.replace("/10", "").strip()

    try:
        return float(s)
    except (ValueError, OverflowError):
        return None


class ProficiencyScale:
    """Loads and computes ordinal skill proficiency comparisons."""

    def __init__(self, config_path: Optional[Path] = None):
        if config_path is None:
            # Check relative paths
            cand = Path("config") / "proficiency.yaml"
            if not cand.exists():
                cand = Path(__file__).resolve().parent.parent.parent / "config" / "proficiency.yaml"
            config_path = cand

        self.levels: Dict[str, int] = {
            "beginner": 1,
            "basic": 1,
            "elementary": 1,
            "novice": 1,
            "intermediate": 2,
            "working": 2,
            "competent": 2,
            "medium": 2,
            "advanced": 3,
            "proficient": 3,
            "high": 3,
            "expert": 4,
            "master": 4,
            "lead": 4,
        }
        self.default_level = "intermediate"
        self.rank_names = {1: "Beginner", 2: "Intermediate", 3: "Advanced", 4: "Expert"}

        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    cfg = yaml.safe_load(f) or {}
                if "levels" in cfg and isinstance(cfg["levels"], dict):
                    self.levels.update({str(k).lower(): int(v) for k, v in cfg["levels"].items()})
                if "default_level" in cfg:
                    self.default_level = str(cfg["default_level"]).lower()
            except Exception:
                pass

    def get_rank(self, level_name: Optional[str]) -> Optional[int]:
        if not level_name:
            return None
        clean = str(level_name).strip().lower()
        return self.levels.get(clean)

    def compare(self, level1: Optional[str], level2: Optional[str]) -> Optional[int]:
        """Compares two proficiency levels ordinally: 1 if level1 > level2, -1 if <, 0 if ==."""
        r1 = self.get_rank(level1)
        r2 = self.get_rank(level2)
        if r1 is None or r2 is None:
            return None
        if r1 > r2:
            return 1
        elif r1 < r2:
            return -1
        return 0


# Global proficiency scale singleton
_PROFICIENCY_SCALE: Optional[ProficiencyScale] = None


def get_proficiency_scale() -> ProficiencyScale:
    global _PROFICIENCY_SCALE
    if _PROFICIENCY_SCALE is None:
        _PROFICIENCY_SCALE = ProficiencyScale()
    return _PROFICIENCY_SCALE


class CriteriaEngine:
    """Evaluates student records deterministically using data-driven rules and three-valued logic."""

    def __init__(self, proficiency_scale: Optional[ProficiencyScale] = None):
        self.proficiency = proficiency_scale or get_proficiency_scale()

    def evaluate_criterion(
        self,
        student_data: Dict[str, Any],
        rule: CriteriaRule,
    ) -> CriterionResult:
        """Evaluates a single rule against student data with three-valued outcome (PASS, FAIL, UNKNOWN)."""
        field_name = rule.field
        canonical_field = FIELD_ALIASES.get(field_name, field_name)

        # 1. Check if field is known in canonical schema
        if canonical_field not in CANONICAL_FIELDS:
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.UNKNOWN,
                student_value=None,
                reason=f"not evaluated: field '{rule.field}' unknown in canonical schema",
                details=f"Unknown criterion field: {rule.field}",
            )

        # 2. Extract student's value for the canonical field
        raw_val = None
        for key in [canonical_field, field_name]:
            if key in student_data and student_data[key] is not None:
                raw_val = student_data[key]
                break

        # Check aliases in student_data
        if raw_val is None:
            if canonical_field == "active_arrears":
                raw_val = student_data.get("standing_arrears") or student_data.get("arrears")
            elif canonical_field == "department":
                raw_val = student_data.get("branch")
            elif canonical_field == "attendance":
                raw_val = student_data.get("attendance_percentage")
            elif canonical_field == "skills":
                raw_val = student_data.get("technical_skills") or student_data.get("possessed_skills") or student_data.get("skills_list")

        # Missing data yields UNKNOWN (never pass or fail)
        if raw_val is None or (isinstance(raw_val, float) and math.isnan(raw_val)):
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.UNKNOWN,
                student_value=None,
                reason=f"cannot be determined: {rule.field.upper()} missing",
                details=f"Student {rule.field} is unrecorded in institutional records.",
            )

        # 3. Evaluate by operator
        op = rule.operator

        # A. Numeric operators (>=, >, <=, <, ==, !=, between)
        if op in (">=", ">", "<=", "<", "==", "!=", "between"):
            if canonical_field in ("projects", "skills") and isinstance(raw_val, (list, tuple, set)):
                student_num = float(len(raw_val))
            else:
                student_num = normalize_numeric(raw_val)
            if student_num is None:
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.UNKNOWN,
                    student_value=raw_val,
                    reason=f"cannot be determined: {rule.field.upper()} is not a valid number ({raw_val})",
                )

            disp_val: Any = int(student_num) if student_num.is_integer() and canonical_field in ("active_arrears", "standing_arrears", "arrears", "projects", "education_gap") else student_num

            # Operator: between
            if op == "between":
                # Value can be a tuple/list or string "min,max" or "min and max"
                val_range = self._parse_range(rule.value)
                if val_range is None:
                    return CriterionResult(
                        rule=rule,
                        outcome=EvaluationOutcome.UNKNOWN,
                        student_value=disp_val,
                        reason=f"cannot be determined: invalid range specification '{rule.value}'",
                    )
                low, high = val_range
                is_pass = low <= student_num <= high
                reason = (
                    f"{rule.field.upper()} {student_num} within required range [{low}, {high}]"
                    if is_pass
                    else f"{rule.field.upper()} {student_num} outside required range [{low}, {high}]"
                )
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.PASS if is_pass else EvaluationOutcome.FAIL,
                    student_value=disp_val,
                    reason=reason,
                )

            # Single target value comparison
            target_num = normalize_numeric(rule.value)
            if target_num is None:
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.UNKNOWN,
                    student_value=disp_val,
                    reason=f"cannot be determined: target value '{rule.value}' is not a valid number",
                )

            is_pass = False
            if op == ">=":
                is_pass = student_num >= target_num
            elif op == ">":
                is_pass = student_num > target_num
            elif op == "<=":
                is_pass = student_num <= target_num
            elif op == "<":
                is_pass = student_num < target_num
            elif op == "==":
                is_pass = student_num == target_num
            elif op == "!=":
                is_pass = student_num != target_num

            reason = (
                f"{rule.field.upper()} {student_num} {op} {target_num}"
                if is_pass
                else f"{rule.field.upper()} ({student_num}) does not satisfy {op} {target_num}"
            )
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.PASS if is_pass else EvaluationOutcome.FAIL,
                student_value=disp_val,
                reason=reason,
            )

        # B. Membership operator (in)
        if op == "in":
            allowed_items = self._parse_items_list(rule.value)
            student_str = str(raw_val).strip().lower()
            is_pass = any(item.lower() == student_str or item.lower() in student_str for item in allowed_items)
            reason = (
                f"{rule.field.capitalize()} '{raw_val}' is in eligible list ({', '.join(allowed_items)})"
                if is_pass
                else f"{rule.field.capitalize()} '{raw_val}' not in eligible list ({', '.join(allowed_items)})"
            )
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.PASS if is_pass else EvaluationOutcome.FAIL,
                student_value=raw_val,
                reason=reason,
            )

        # C. Contains operator
        if op == "contains":
            target_str = str(rule.value).strip().lower()
            if isinstance(raw_val, (list, set, tuple)):
                is_pass = any(target_str == str(item).strip().lower() or target_str == str(item).split(":")[0].strip().lower() or target_str in str(item).strip().lower() for item in raw_val)
            else:
                is_pass = target_str in str(raw_val).strip().lower()
            reason = (
                f"{rule.field.capitalize()} contains '{rule.value}'"
                if is_pass
                else f"{rule.field.capitalize()} does not contain required '{rule.value}'"
            )
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.PASS if is_pass else EvaluationOutcome.FAIL,
                student_value=raw_val,
                reason=reason,
            )

        # D. Ordinal Skill Proficiency operator (has_skill_level>=)
        if op == "has_skill_level>=":
            req_skill, req_level = self._parse_skill_level(rule.value)
            req_rank = self.proficiency.get_rank(req_level)

            # Extract student skills dictionary: skill_name -> proficiency
            student_skills_map = self._extract_student_skills(raw_val)

            # Check if student possesses the skill
            matched_skill_key = None
            for s_name in student_skills_map:
                if s_name.lower() == req_skill.lower() or req_skill.lower() in s_name.lower():
                    matched_skill_key = s_name
                    break

            if not matched_skill_key:
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.FAIL,
                    student_value=raw_val,
                    reason=f"Skill '{req_skill}' not found in student skill records",
                )

            student_prof = student_skills_map[matched_skill_key]
            if student_prof is None:
                # Skill recorded but proficiency level is missing
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.UNKNOWN,
                    student_value=matched_skill_key,
                    reason=f"cannot be determined: proficiency level for '{req_skill}' missing",
                )

            student_rank = self.proficiency.get_rank(student_prof)
            if student_rank is None or req_rank is None:
                return CriterionResult(
                    rule=rule,
                    outcome=EvaluationOutcome.UNKNOWN,
                    student_value=student_prof,
                    reason=f"cannot be determined: unrecognized proficiency level '{student_prof}'",
                )

            is_pass = student_rank >= req_rank
            reason = (
                f"Skill '{req_skill}:{student_prof}' meets required level '{rule.value}' (Rank {student_rank} >= {req_rank})"
                if is_pass
                else f"Skill '{req_skill}:{student_prof}' below required level '{rule.value}' (Rank {student_rank} < {req_rank})"
            )
            return CriterionResult(
                rule=rule,
                outcome=EvaluationOutcome.PASS if is_pass else EvaluationOutcome.FAIL,
                student_value=f"{matched_skill_key}:{student_prof}",
                reason=reason,
            )

        # Unrecognized operator
        return CriterionResult(
            rule=rule,
            outcome=EvaluationOutcome.UNKNOWN,
            student_value=raw_val,
            reason=f"not evaluated: operator '{op}' unknown",
        )

    def evaluate_student(
        self,
        student_data: Dict[str, Any],
        rules: List[CriteriaRule],
        company_name: str = "Company",
        role: str = "General",
    ) -> StudentEligibilityEvaluation:
        """Evaluates all rules for a student, returning a three-valued determination."""
        stu_id = str(student_data.get("student_id", "Unknown"))
        stu_name = str(student_data.get("name") or student_data.get("student_name", ""))

        if not rules:
            # Company with no criteria specified -> Open to all
            return StudentEligibilityEvaluation(
                student_id=stu_id,
                student_name=stu_name,
                company_name=company_name,
                role=role,
                overall_outcome=EvaluationOutcome.PASS,
                summary_reason="Eligible: no specific eligibility criteria required for this opening",
                unrequired_criteria=["all criteria"],
            )

        criteria_results: List[CriterionResult] = []
        passed: List[str] = []
        failed: List[str] = []
        unknown: List[str] = []

        for r in rules:
            res = self.evaluate_criterion(student_data, r)
            criteria_results.append(res)
            # Only required rules affect eligibility; preferred rules are logged
            if r.rule_type == "required":
                if res.outcome == EvaluationOutcome.PASS:
                    passed.append(res.reason)
                elif res.outcome == EvaluationOutcome.FAIL:
                    failed.append(res.reason)
                elif res.outcome == EvaluationOutcome.UNKNOWN:
                    unknown.append(res.reason)

        # Determination logic:
        # 1. Any required criterion FAIL -> Overall FAIL
        # 2. Else any required criterion UNKNOWN -> Overall UNKNOWN
        # 3. Else all required criteria PASS -> Overall PASS
        if failed:
            overall = EvaluationOutcome.FAIL
            summary = f"Ineligible: {'; '.join(failed)}"
        elif unknown:
            overall = EvaluationOutcome.UNKNOWN
            summary = f"Eligibility cannot be determined: {'; '.join(unknown)}"
        else:
            overall = EvaluationOutcome.PASS
            summary = "Eligible for placement drive"

        # Track unrequired standard criteria
        evaluated_canonical = {FIELD_ALIASES.get(r.field, r.field) for r in rules}
        standard_fields = ["tenth_percentage", "twelfth_percentage", "education_gap", "projects", "communication"]
        unrequired = [f"{fld}: not required" for fld in standard_fields if fld not in evaluated_canonical]

        return StudentEligibilityEvaluation(
            student_id=stu_id,
            student_name=stu_name,
            company_name=company_name,
            role=role,
            overall_outcome=overall,
            criteria_results=criteria_results,
            summary_reason=summary,
            passed_criteria=passed,
            failed_criteria=failed,
            unknown_criteria=unknown,
            unrequired_criteria=unrequired,
        )

    def evaluate_roster(
        self,
        students: List[Dict[str, Any]],
        rules: List[CriteriaRule],
        company_name: str = "Company",
        role: str = "General",
    ) -> RosterEvaluation:
        """Evaluates a list of students against company criteria, partitioning by three-valued outcome."""
        roster = RosterEvaluation(company_name=company_name, role=role)
        for s in students:
            eval_res = self.evaluate_student(s, rules, company_name=company_name, role=role)
            if eval_res.overall_outcome == EvaluationOutcome.PASS:
                roster.eligible_candidates.append(eval_res)
            elif eval_res.overall_outcome == EvaluationOutcome.FAIL:
                roster.ineligible_candidates.append(eval_res)
            else:
                roster.unknown_candidates.append(eval_res)

        roster.total_evaluated = len(students)
        roster.eligible_count = len(roster.eligible_candidates)
        roster.ineligible_count = len(roster.ineligible_candidates)
        roster.unknown_count = len(roster.unknown_candidates)
        return roster

    def _parse_range(self, val: Any) -> Optional[Tuple[float, float]]:
        """Parses a range specification (e.g., [65, 75] or '65,75' or '65 and 75')."""
        if isinstance(val, (list, tuple)) and len(val) >= 2:
            try:
                return float(val[0]), float(val[1])
            except (ValueError, TypeError):
                return None
        s = str(val).strip()
        parts = re.split(r"[,;\s]+and\s+|[,;\s]+", s)
        if len(parts) >= 2:
            try:
                return float(parts[0]), float(parts[1])
            except (ValueError, TypeError):
                return None
        return None

    def _parse_items_list(self, val: Any) -> List[str]:
        """Parses a list of items from a list, tuple, or semicolon/comma-separated string."""
        if isinstance(val, (list, tuple, set)):
            return [str(item).strip() for item in val if str(item).strip()]
        s = str(val).strip()
        return [part.strip() for part in re.split(r"[;,]", s) if part.strip()]

    def _parse_skill_level(self, val: Any) -> Tuple[str, str]:
        """Parses 'Python:advanced' into ('Python', 'advanced')."""
        s = str(val).strip()
        if ":" in s:
            parts = s.split(":", 1)
            return parts[0].strip(), parts[1].strip()
        return s, self.proficiency.default_level

    def _extract_student_skills(self, raw_val: Any) -> Dict[str, Optional[str]]:
        """Extracts skills and their proficiency levels from student records."""
        skills_map: Dict[str, Optional[str]] = {}
        if isinstance(raw_val, dict):
            for k, v in raw_val.items():
                skills_map[str(k).strip()] = str(v).strip() if v else None
            return skills_map

        items = raw_val if isinstance(raw_val, (list, tuple, set)) else str(raw_val).split(";")
        for item in items:
            s = str(item).strip()
            if not s:
                continue
            if ":" in s:
                parts = s.split(":", 1)
                sk_name = parts[0].strip()
                sk_lvl = parts[1].strip()
            else:
                sk_name = s
                sk_lvl = self.proficiency.default_level

            if sk_name in skills_map:
                curr_rank = self.proficiency.get_rank(skills_map[sk_name]) or 0
                new_rank = self.proficiency.get_rank(sk_lvl) or 0
                if new_rank > curr_rank:
                    skills_map[sk_name] = sk_lvl
            else:
                skills_map[sk_name] = sk_lvl

        return skills_map
