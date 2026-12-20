"""Structured Query-Spec Layer and Deterministic Compiler (STEP SHAPES).

Provides:
1. Structured QuerySpec representation:
   - Target entity (student, company, schedule, attendance, grade, admitted_student, placement)
   - Filter clauses with canonical operators (>=, >, <=, <, ==, !=, in, contains, between, has_skill_level>=)
   - Boolean structures (AND, OR, NOT)
   - Aggregates (count, avg, sum, min, max)
   - Group-by clauses (department, course_code, semester, seat_type)
   - Ordering and limits (top-N, highest, lowest, caps)
   - Temporal handling (period defaults to latest semester/year; relative dates use system date)
   - Comparison of two entities
   - Existence checks
   - Near-miss lists
   - "What would it take" gap analysis (fixable skills vs immutable fixed CGPA/arrears)
2. Compilation to whitelisted templates, CriteriaEngine, or guarded canonical view SQL.
   If a spec cannot compile, explicitly states so.
3. Multi-intent splitting and execution with per-part citations.
4. Hybrid rule extraction connecting policy thresholds with database records.
5. Deterministic composer ensuring aggregate totals and "showing 5 of N" citations.
"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from functools import lru_cache
import logging
import math
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml

from app.core.config import settings
from app.core.criteria_engine import (
    CriteriaEngine,
    CriteriaRule,
    EvaluationOutcome,
    StudentEligibilityEvaluation,
)
from app.core.entities import EntityType, ResolutionStatus, get_entity_registry
from app.database.init_db import get_readonly_db_connection
from app.database.query_templates import (
    QueryResult,
    UserContext,
    avg_group,
    count_by_group,
    count_total,
    dimension_not_available,
    get_user_context,
    max_group,
    min_group,
)
from app.database.views import (
    ALL_ALLOWED_COLUMNS,
    ALLOWED_COLUMNS_BY_VIEW,
    ALLOWED_FUNCTIONS,
    ALLOWED_VIEWS,
)
from app.models.schemas import SourceCitation

logger = logging.getLogger(__name__)

SYSTEM_DATE_STR = "2026-10-26"
LATEST_DEFAULT_SEMESTER = 6
LATEST_DEFAULT_ACADEMIC_YEAR = "2026-2027"


class AggregateType(str, Enum):
    COUNT = "count"
    AVG = "avg"
    SUM = "sum"
    MIN = "min"
    MAX = "max"


@dataclass
class QueryFilter:
    """A single filtering condition."""
    field: str
    operator: str
    value: Any
    unit: Optional[str] = None
    negated: bool = False

    def __post_init__(self):
        self.field = str(self.field).strip().lower()
        self.operator = str(self.operator).strip().lower()


@dataclass
class QuerySpec:
    """Structured intermediate representation of an institutional inquiry."""
    raw_query: str
    entity: str
    filters: List[QueryFilter] = field(default_factory=list)
    boolean_structure: str = "AND"  # "AND", "OR", "NOT"
    group_by: Optional[str] = None
    aggregate: Optional[AggregateType] = None
    aggregate_field: Optional[str] = None
    order_by: Optional[str] = None
    order_direction: str = "DESC"
    limit: Optional[int] = None
    period: Optional[str] = None
    period_defaulted: bool = False
    system_date_used: Optional[str] = None
    compare_entities: Optional[List[str]] = None
    is_existence_check: bool = False
    is_near_miss: bool = False
    is_what_would_it_take: bool = False
    target_company: Optional[str] = None
    target_role: Optional[str] = None
    interpretation_notes: List[str] = field(default_factory=list)
    modifier: Optional[str] = None  # "min", "max", "avg", "total", "group_by"
    group_dimension: Optional[str] = None  # "department", "section", "year", "category", "class"
    dimension_available: bool = True
    measure: str = "count"
    is_distinct: bool = False
    distinct_action: Optional[str] = None  # "count" or "list"
    distinct_field: Optional[str] = None   # "department", "course", "program"


DEFAULT_MODIFIERS: Dict[str, Any] = {
    "min": {
        "canonical": "min",
        "keywords": ["least", "minimum", "min", "lowest", "smallest", "fewest", "smalest", "fewst"],
        "description": "Selects group(s) with minimum count or value",
    },
    "max": {
        "canonical": "max",
        "keywords": ["highest", "maximum", "max", "most", "largest", "biggest"],
        "description": "Selects group(s) with maximum count or value",
    },
    "avg": {
        "canonical": "avg",
        "keywords": ["average", "mean", "avg", "avrage"],
        "description": "Computes average across groups",
    },
    "total": {
        "canonical": "total",
        "keywords": ["total", "overall", "entire", "whole", "sum"],
        "description": "Calculates total across all groups",
    },
    "group_by": {
        "canonical": "group_by",
        "keywords": ["per", "each", "by", "every", "grouped by", "breakdown by", "across"],
        "description": "Groups entities by the specified dimension",
    },
}

DEFAULT_GROUP_DIMENSIONS: Dict[str, Any] = {
    "department": {
        "canonical": "department",
        "column": "department",
        "views": ["v_students", "v_admitted_students"],
        "keywords": ["department", "dept", "depts", "departments", "branch", "branches", "departmnt"],
        "available": True,
    },
    "section": {
        "canonical": "section",
        "column": "sec",
        "views": ["v_admitted_students"],
        "keywords": ["section", "sec", "sections"],
        "available": True,
    },
    "year": {
        "canonical": "year",
        "column": "year",
        "views": ["v_admitted_students"],
        "keywords": ["year", "batch", "batches", "admission year", "intake year"],
        "available": True,
    },
    "category": {
        "canonical": "category",
        "column": "seat_type",
        "views": ["v_admitted_students"],
        "keywords": ["category", "quota", "seat type", "seat_type"],
        "available": True,
    },
    "class": {
        "canonical": "class",
        "column": "class",
        "views": [],
        "keywords": ["class", "classes", "classroom", "classrooms"],
        "available": False,
    },
}


@lru_cache(maxsize=1)
def load_aggregates_glossary() -> Dict[str, Any]:
    """Loads modifiers and group dimensions configuration from domain glossary or defaults."""
    glossary_path = Path("config/domain_glossary.yaml")
    if not glossary_path.exists():
        alt_path = Path(__file__).resolve().parent.parent.parent / "config" / "domain_glossary.yaml"
        if alt_path.exists():
            glossary_path = alt_path
    data: Dict[str, Any] = {}
    if glossary_path.exists():
        try:
            with open(glossary_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except Exception as exc:
            logger.warning("Could not read domain_glossary.yaml for aggregates: %s", exc)

    return {
        "modifiers": data.get("modifiers") or DEFAULT_MODIFIERS,
        "group_dimensions": data.get("group_dimensions") or DEFAULT_GROUP_DIMENSIONS,
        "aggregate_rules": data.get("aggregate_rules") or {},
    }


# Map entities to canonical views
ENTITY_TO_VIEW_MAP: Dict[str, str] = {
    "student": "v_students",
    "students": "v_students",
    "attendance": "v_attendance",
    "grade": "v_grades",
    "grades": "v_grades",
    "company": "v_companies",
    "companies": "v_companies",
    "schedule": "v_schedules",
    "schedules": "v_schedules",
    "course": "v_schedules",
    "courses": "v_schedules",
    "department": "v_students",
    "departments": "v_students",
    "admitted_student": "v_admitted_students",
    "admitted_students": "v_admitted_students",
    "nominal_roll": "v_admitted_students",
    "skill": "v_student_skills",
    "skills": "v_student_skills",
}


def extract_question_entity(query: str) -> Tuple[str, float]:
    """Extracts the primary required entity from the user question using glossary and catalog.
    
    Returns tuple of (entity_name, confidence). Supported canonical entities:
    - 'faculty': teaching staff, faculty members, professors, teachers (UNSUPPORTED in catalog)
    - 'department': departments, branches, programs
    - 'student': students, enrollment, headcount, active student records
    - 'admitted_student': first-year nominal roll, admissions statistics, quotas, cutoffs
    - 'company': campus recruiting firms, packages, hiring roles
    - 'course': subjects, scheduled courses, curriculum offerings
    - 'attendance': class attendance, condonation, detention
    - 'grade': course marks, letter grades, GPAs
    - 'skill': student technical skills, competencies
    - 'document': institutional policy documents, regulations, calendar, curfew
    - 'unknown': unmapped or unrecorded entity
    """
    lower_q = str(query or "").lower().strip()

    # 1. Faculty Check (unsupported entity with no data in catalog)
    if re.search(r"\b(facult(?:y|ies)|faculty\s+members?|professors?|teachers?|lecturers?|teaching\s+staff)\b", lower_q):
        return "faculty", 0.98

    # 2. Distinct Department / Program inquiries
    if re.search(r"\b(departments?|branches|branch|programs?|programmes?)\b", lower_q) and not any(w in lower_q for w in ["student", "students", "cgpa", "attendance", "grade", "hostel", "schedule", "sessions", "session", "course", "courses", "class", "classes"]):
        return "department", 0.95
    if re.search(r"\b(how\s+many\s+departments?|list\s+departments?|names?\s+of\s+(?:all\s+)?departments?|what\s+departments?|which\s+departments?)\b", lower_q):
        return "department", 0.98

    # 3. Admissions Requirements vs Nominal Roll
    if re.search(r"\b(admission\s+requirements?|admissions?\s+requirements?|admission\s+eligibility|documents?\s+required\s+for\s+admission|admission\s+documents?|qualifications?\s+(?:are\s+)?needed\s+to\s+join|qualifications?\s+to\s+join|admission\s+procedure|how\s+to\s+apply)\b", lower_q):
        return "document", 0.95
    if re.search(r"\b(nominal\s+roll|admitted\s+students?|first\s+year\s+admissions?|cutoff|quota|seat\s+type|allotted\s+category)\b", lower_q):
        return "admitted_student", 0.95

    # 4. Companies & Placements
    if any(k in lower_q for k in ["company", "companies", "package", "ctc", "role", "recruitment", "technova", "cloudscale", "coremech", "quantfin", "apex", "recruiter", "recruiters"]):
        return "company", 0.95

    # 5. Attendance
    if any(k in lower_q for k in ["attendance", "present", "absent", "classes", "attended", "condonation", "detention"]):
        return "attendance", 0.95

    # 6. Schedules & Courses
    if re.search(r"\b(courses?\s+offered|list\s+courses?|what\s+courses?|how\s+many\s+courses?|schedule|timetable|room|class\s+timing|instructor|who\s+teaches|teacher|professor|when\s+is)\b", lower_q):
        return "course", 0.95

    # 7. Grades
    if any(k in lower_q for k in ["grade", "grades", "credits", "passed", "failed", "marks", "transcript"]):
        return "grade", 0.95

    # 8. Skills
    if any(k in lower_q for k in ["skill", "skills", "proficient", "proficiency", "competency"]):
        return "skill", 0.95

    # 9. Students
    if any(k in lower_q for k in ["student", "students", "cgpa", "gpa", "strength", "headcount", "enrolled", "enrollment"]):
        return "student", 0.95

    # 10. Documents / Policies
    if any(k in lower_q for k in ["policy", "policies", "regulation", "regulations", "rule", "rules", "curfew", "calendar", "working days"]):
        return "document", 0.95

    return "unknown", 0.50


def parse_query_to_spec(query: str, user_id: Optional[str] = None) -> QuerySpec:
    """Parses a database or placement inquiry into a structured QuerySpec."""
    from app.core.router import extract_slots
    from app.core.normalize import normalize_query_text
    raw_clean = str(query or "").strip()
    try:
        clean_q = normalize_query_text(raw_clean)
    except Exception:
        clean_q = raw_clean
    slots = extract_slots(clean_q, user_id=user_id)
    lower_q = clean_q.lower()

    # STEP AGGREGATES: Detect modifiers and group dimensions from domain glossary
    agg_cfg = load_aggregates_glossary()
    modifiers_cfg = agg_cfg.get("modifiers", {})
    dimensions_cfg = agg_cfg.get("group_dimensions", {})

    detected_modifier: Optional[str] = None
    # Modifier priority: min, max, avg, total, group_by
    for mod_key in ["min", "max", "avg", "total"]:
        if mod_key in modifiers_cfg:
            kws = modifiers_cfg[mod_key].get("keywords", [])
            for kw in kws:
                if re.search(r"\b" + re.escape(kw) + r"\b", lower_q):
                    detected_modifier = modifiers_cfg[mod_key].get("canonical", mod_key)
                    break
        if detected_modifier:
            break

    if not detected_modifier and "group_by" in modifiers_cfg:
        kws = modifiers_cfg["group_by"].get("keywords", [])
        for kw in kws:
            if re.search(r"\b" + re.escape(kw) + r"\b", lower_q):
                detected_modifier = modifiers_cfg["group_by"].get("canonical", "group_by")
                break

    # Guard: "at least <num>" or "at most <num>" is a comparison threshold operator, not an aggregate min/max query
    if detected_modifier in ("min", "max") and re.search(r"\bat\s+(?:least|most)\s+\d+", lower_q):
        detected_modifier = None

    # STEP TOTALS: Detect unified total student inquiries without specific sub-filters
    has_sub_filters = bool(
        re.search(r"\b(in\s+computer|in\s+cse|in\s+information|in\s+it|in\s+electronics|in\s+ece|in\s+mechanical|in\s+mech|in\s+civil|in\s+aero|in\s+eee)\b", lower_q)
        or re.search(r"\b(cgpa|gpa|attendance|cutoff|semester|quota|seat\s+type)\b", lower_q)
    )
    if not detected_modifier and not has_sub_filters:
        if re.search(r"\b(how\s+many\s+students\s+(?:are\s+)?there|how\s+many\s+students\s+(?:are\s+)?in\s+the\s+(?:college|university|campus|database)|total\s+(?:number\s+of\s+)?students?|student\s+count|students?\s+altogether|students?\s+(?:are\s+)?enrolled|students?\s+(?:are\s+)?studying|student\s+population|student\s+strength|all\s+students\s+count|number\s+of\s+students\s+altogether)\b", lower_q):
            detected_modifier = "total"

    from app.database.query_templates import extract_cohort_filters
    cohort_f = extract_cohort_filters(raw_clean)

    has_grouping_intent = bool(
        detected_modifier
        or any(w in lower_q for w in ["per ", "each ", "by ", "breakdown", "grouped", "distribution", "strength", "count", "least", "highest", "most", "lowest", "minimum", "maximum", "average", "total"])
    )
    detected_dimension: Optional[str] = None
    dim_available: bool = True
    if has_grouping_intent:
        for dim_key, dim_info in dimensions_cfg.items():
            kws = dim_info.get("keywords", [])
            for kw in kws:
                if re.search(r"\b" + re.escape(kw) + r"\b", lower_q):
                    cand_dim = dim_info.get("canonical", dim_key)
                    # Do NOT treat an academic year filter (e.g., "4th year" / "second year") as group-by year
                    if cand_dim == "year" and cohort_f.get("year") and not cohort_f.get("explicit_group_year"):
                        continue
                    # Do NOT treat a single department filter as group-by department
                    if cand_dim == "department" and cohort_f.get("branch") and not cohort_f.get("explicit_group_dept"):
                        continue
                    detected_dimension = cand_dim
                    dim_available = dim_info.get("available", True)
                    break
            if detected_dimension:
                break

    # 1. Detect target entity using required-entity check
    req_entity, req_conf = extract_question_entity(clean_q)
    entity = req_entity

    is_distinct = False
    distinct_action = None
    distinct_field = None
    # STEP ALIGN Requirement 3: Distinct values intents
    # Only applies to pure list/count inquiries without aggregate modifiers or group dimensions
    is_strength_or_aggregate = (not re.search(r"\bdistinct\b", lower_q)) and bool(
        detected_modifier
        or (detected_dimension and detected_dimension in ("department", "section", "year", "category", "class"))
        or any(w in lower_q for w in [
            "strength", "headcount", "stength", "strenght", "enrollment", "population",
            "fewest students", "most students", "least students", "highest strength", "lowest strength",
            "section size", "breakdown"
        ])
    )
    if not is_strength_or_aggregate:
        if entity == "department":
            if any(w in lower_q for w in ["how many", "count", "number of", "total"]):
                is_distinct = True
                distinct_action = "count"
                distinct_field = "department"
            elif any(w in lower_q for w in ["name", "names", "list", "what", "which", "available"]):
                is_distinct = True
                distinct_action = "list"
                distinct_field = "department"
        elif entity == "course":
            if any(w in lower_q for w in ["how many", "count", "number of", "total"]):
                is_distinct = True
                distinct_action = "count"
                distinct_field = "course"
            elif any(w in lower_q for w in ["name", "names", "list", "what", "which", "available", "offered"]):
                is_distinct = True
                distinct_action = "list"
                distinct_field = "course"

    if entity == "unknown" and detected_dimension:
        entity = "student"

    spec = QuerySpec(
        raw_query=clean_q,
        entity=entity,
        modifier=detected_modifier,
        group_dimension=detected_dimension,
        dimension_available=dim_available,
        is_distinct=is_distinct,
        distinct_action=distinct_action,
        distinct_field=distinct_field,
    )

    # 2. Extract entities and interpretation notes from slots
    if "interpretation_note" in slots:
        spec.interpretation_notes.append(slots["interpretation_note"])

    # 3. Detect Aggregates
    if any(re.search(r"\b" + re.escape(k) + r"\b", lower_q) for k in ["average", "avg", "mean"]) or detected_modifier == "avg":
        spec.aggregate = AggregateType.AVG
        if "cgpa" in lower_q or "gpa" in lower_q:
            spec.aggregate_field = "cgpa"
        elif "attendance" in lower_q:
            spec.aggregate_field = "attendance_percentage"
        elif "cutoff" in lower_q:
            spec.aggregate_field = "cutoff"
        elif "package" in lower_q:
            spec.aggregate_field = "package_lpa"
    elif any(re.search(r"\b" + re.escape(k) + r"\b", lower_q) for k in ["highest", "maximum", "max", "top cgpa", "best"]) or detected_modifier == "max":
        spec.aggregate = AggregateType.MAX
        if "cgpa" in lower_q or "gpa" in lower_q:
            spec.aggregate_field = "cgpa"
            spec.order_by = "cgpa"
            spec.order_direction = "DESC"
        elif "attendance" in lower_q:
            spec.aggregate_field = "attendance_percentage"
            spec.order_by = "attendance_percentage"
            spec.order_direction = "DESC"
        elif "cutoff" in lower_q:
            spec.aggregate_field = "cutoff"
            spec.order_by = "cutoff"
            spec.order_direction = "DESC"
        elif "package" in lower_q:
            spec.aggregate_field = "package_lpa"
            spec.order_by = "package_lpa"
            spec.order_direction = "DESC"
    elif any(re.search(r"\b" + re.escape(k) + r"\b", lower_q) for k in ["lowest", "minimum", "min", "worst"]) or detected_modifier == "min":
        spec.aggregate = AggregateType.MIN
        if "cgpa" in lower_q or "gpa" in lower_q:
            spec.aggregate_field = "cgpa"
            spec.order_by = "cgpa"
            spec.order_direction = "ASC"
        elif "attendance" in lower_q:
            spec.aggregate_field = "attendance_percentage"
            spec.order_by = "attendance_percentage"
            spec.order_direction = "ASC"
        elif "cutoff" in lower_q:
            spec.aggregate_field = "cutoff"
            spec.order_by = "cutoff"
            spec.order_direction = "ASC"
        elif "package" in lower_q:
            spec.aggregate_field = "package_lpa"
            spec.order_by = "package_lpa"
            spec.order_direction = "ASC"
    elif any(k in lower_q for k in ["total credits", "sum of credits"]):
        spec.aggregate = AggregateType.SUM
        spec.aggregate_field = "credits"
    elif any(k in lower_q for k in ["how many", "count", "number of", "total students", "total count", "total strength", "student count"]) or detected_modifier in ("total", "group_by"):
        spec.aggregate = AggregateType.COUNT

    # 4. Detect Group-By
    if any(k in lower_q for k in ["by department", "per department", "grouped by department", "each department", "across departments"]):
        spec.group_by = "department" if spec.entity != "admitted_student" else "branch"
    elif any(k in lower_q for k in ["by branch", "per branch", "grouped by branch", "each branch"]):
        spec.group_by = "branch"
    elif any(k in lower_q for k in ["by course", "per course", "grouped by course", "each course"]):
        spec.group_by = "course_code"
    elif any(k in lower_q for k in ["by semester", "per semester", "grouped by semester"]):
        spec.group_by = "semester"
    elif any(k in lower_q for k in ["by quota", "by seat type", "per seat type", "per quota"]):
        spec.group_by = "seat_type"
    elif any(k in lower_q for k in ["by day", "per day", "grouped by day", "by day of week"]):
        spec.group_by = "day_of_week"

    if spec.group_by and spec.aggregate is None:
        spec.aggregate = AggregateType.COUNT

    # 5. Detect Limit / Top-N
    m_top = re.search(r"\b(?:top|first|up to|highest|lowest)\s+(\d+)\b", lower_q)
    if m_top:
        spec.limit = int(m_top.group(1))
        spec.aggregate = None
        spec.modifier = None
        if not spec.order_by:
            spec.order_by = "cgpa" if spec.entity == "student" else ("cutoff" if spec.entity == "admitted_student" else "attendance_percentage")
            spec.order_direction = "ASC" if "lowest" in lower_q else "DESC"
    elif any(k in lower_q for k in ["list students", "list up to", "show students", "show candidates", "list all"]):
        spec.limit = 5

    # 6. Detect Boolean Structure
    if " or " in lower_q and not ("whether or not" in lower_q):
        spec.boolean_structure = "OR"
    else:
        spec.boolean_structure = "AND"

    # 7. Detect Comparison of two entities
    m_comp = re.search(r"\bcompare\s+([A-Za-z0-9_\s]+?)\s+and\s+([A-Za-z0-9_\s]+?)(?:\s+in|\s+for|\s+on|\?|\.|$)", clean_q, re.IGNORECASE)
    if m_comp:
        cand1, cand2 = m_comp.group(1).strip(), m_comp.group(2).strip()
        reg = get_entity_registry()
        res1 = reg.resolve(cand1, EntityType.STUDENT, user_id=user_id)
        res2 = reg.resolve(cand2, EntityType.STUDENT, user_id=user_id)

        def _pick_id(res, cand_str):
            if res.status == ResolutionStatus.RESOLVED and res.canonical_id:
                return res.canonical_id
            if res.candidates:
                senior = next((c for c in res.candidates if not c.details.get("admitted")), res.candidates[0])
                return senior.entity_id
            if re.match(r"^STU\d{3}$", cand_str, re.IGNORECASE):
                return cand_str.upper()
            return None

        id1, id2 = _pick_id(res1, cand1), _pick_id(res2, cand2)
        if id1 and id2:
            spec.compare_entities = [id1, id2]
            spec.entity = "student"
            return spec

    # 8. Detect Existence Check
    if any(lower_q.startswith(k) for k in ["does ", "is there ", "are there ", "has ", "is "]) and not spec.aggregate:
        if not any(k in lower_q for k in ["compare", "list", "what is", "how many"]):
            spec.is_existence_check = True

    # 9. Detect Near-Miss Lists
    if any(k in lower_q for k in ["near-miss", "narrowly missed", "almost eligible", "close to eligible"]):
        spec.is_near_miss = True
        spec.entity = "placement"
        if "company_name" in slots:
            spec.target_company = slots["company_name"]
        elif "technova" in lower_q:
            spec.target_company = "TechNova Systems"
        elif "quantfin" in lower_q:
            spec.target_company = "QuantFin Analytics"
        elif "coremech" in lower_q:
            spec.target_company = "CoreMech Dynamics"
        elif "cloudscale" in lower_q or "apex" in lower_q:
            spec.target_company = "Apex Innovations"
        return spec

    # 10. Detect "What would it take" (Fixable skills vs immutable fixed CGPA/arrears)
    if any(k in lower_q for k in ["what would it take", "how can", "what is needed for", "what does it take", "remediation"]):
        spec.is_what_would_it_take = True
        spec.entity = "placement"
        if "company_name" in slots:
            spec.target_company = slots["company_name"]
        elif "technova" in lower_q:
            spec.target_company = "TechNova Systems"
        elif "quantfin" in lower_q:
            spec.target_company = "QuantFin Analytics"
        elif "coremech" in lower_q:
            spec.target_company = "CoreMech Dynamics"
        elif "cloudscale" in lower_q or "apex" in lower_q:
            spec.target_company = "Apex Innovations"

        m_sid = re.search(r"\b(STU\d{3})\b", clean_q, re.IGNORECASE)
        if m_sid:
            spec.filters.append(QueryFilter(field="student_id", operator="==", value=m_sid.group(1).upper()))
        elif "student_id" in slots:
            spec.filters.append(QueryFilter(field="student_id", operator="==", value=slots["student_id"]))
        return spec

    # 11. Extract Filters (all 12 canonical departments + academic year + multi-filter cohorts)
    _v_students_short_dept = {
        "CSE": "Computer Science",
        "ECE": "Electronics",
        "IT": "Information Technology",
        "MECH": "Mechanical",
    }
    if cohort_f.get("branch") and not re.search(r"\bor\b", lower_q):
        if spec.entity == "admitted_student":
            spec.filters.append(QueryFilter(field="branch", operator="==", value=cohort_f["branch"]))
        else:
            dept_val = _v_students_short_dept.get(cohort_f["branch"], cohort_f["department"])
            spec.filters.append(QueryFilter(field="department", operator="==", value=dept_val))
    else:
        _or_matched = False
        if re.search(r"\b(cse|computer science)\b", lower_q):
            _or_matched = True
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value="CSE"))
            else:
                spec.filters.append(QueryFilter(field="department", operator="==", value="Computer Science"))
        if re.search(r"\b(ece|electronics)\b", lower_q):
            _or_matched = True
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value="ECE"))
            else:
                spec.filters.append(QueryFilter(field="department", operator="==", value="Electronics"))
        if re.search(r"\b(mech|mechanical)\b", lower_q):
            _or_matched = True
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value="MECH"))
            else:
                spec.filters.append(QueryFilter(field="department", operator="==", value="Mechanical"))
        if re.search(r"\b(it|information technology)\b", lower_q):
            _or_matched = True
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value="IT"))
            else:
                spec.filters.append(QueryFilter(field="department", operator="==", value="Information Technology"))
        if re.search(r"\b(eee|electrical)\b", lower_q):
            _or_matched = True
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value="EEE"))
            else:
                spec.filters.append(QueryFilter(field="department", operator="==", value="Electrical and Electronics Engineering"))
        if not _or_matched and cohort_f.get("branch"):
            if spec.entity == "admitted_student":
                spec.filters.append(QueryFilter(field="branch", operator="==", value=cohort_f["branch"]))
            else:
                dept_val = _v_students_short_dept.get(cohort_f["branch"], cohort_f["department"])
                spec.filters.append(QueryFilter(field="department", operator="==", value=dept_val))

    # Quota / Seat Type filter
    if re.search(r"\b(govt|government)\b", lower_q):
        spec.entity = "admitted_student"
        spec.filters.append(QueryFilter(field="seat_type", operator="==", value="GOVERNMENT"))
    if re.search(r"\b(management)\b", lower_q):
        spec.entity = "admitted_student"
        spec.filters.append(QueryFilter(field="seat_type", operator="==", value="MANAGEMENT"))

    # Student filter
    if "student_id" in slots:
        spec.filters.append(QueryFilter(field="student_id", operator="==", value=slots["student_id"]))

    # Company filter
    c_res = slots.get("company_resolution")
    if c_res and getattr(c_res, "status", None) == ResolutionStatus.RESOLVED:
        spec.filters.append(QueryFilter(field="name", operator="==", value=slots["company_name"]))
        spec.target_company = slots["company_name"]
    elif "company_name" in slots and str(slots["company_name"]).lower() in ("technova", "quantfin", "apex", "coremech", "technova systems", "quantfin analytics", "apex innovations", "coremech dynamics"):
        spec.filters.append(QueryFilter(field="name", operator="==", value=slots["company_name"]))
        spec.target_company = slots["company_name"]

    # Package threshold filter
    m_pkg = re.search(r"package\s*(?:of\s+)?(>=|<=|>|<|==|=|above|below|at\s+least|at\s+most|greater\s+than|less\s+than)?\s*(\d+(?:\.\d+)?)\s*(?:lpa)?", lower_q)
    if m_pkg:
        raw_op = m_pkg.group(1) or ">="
        if any(w in raw_op for w in ["at least", "greater", "above", ">="]):
            sql_op = ">="
        elif any(w in raw_op for w in ["at most", "less", "below", "<="]):
            sql_op = "<="
        elif "<" in raw_op:
            sql_op = "<"
        elif ">" in raw_op:
            sql_op = ">"
        else:
            sql_op = raw_op
        spec.filters.append(QueryFilter(field="package_lpa", operator=sql_op, value=float(m_pkg.group(2))))
        spec.entity = "company"

    # Course code filter
    m_course = re.search(r"\b(cs\d{3}|it\d{3}|ec\d{3}|me\d{3})\b", lower_q)
    if m_course:
        course_val = m_course.group(1).upper()
        spec.filters.append(QueryFilter(field="course_code", operator="==", value=course_val))
        if any(k in lower_q for k in ["instructor", "teacher", "professor", "who teaches", "schedule", "timetable", "room", "timing", "when is"]):
            spec.entity = "schedule"
        elif spec.entity not in ("grade", "schedule"):
            spec.entity = "attendance"
    elif "course_code" in slots and (
        spec.entity in ("attendance", "grade", "schedule")
        or bool(re.search(r"\b(?!STU\d)[A-Z]{2,4}\d{3}\b", raw_clean, re.IGNORECASE))
        or any(w in lower_q for w in ["course", "subject", "enrolled in", "taking", "schedule", "timetable", "instructor"])
    ):
        spec.filters.append(QueryFilter(field="course_code", operator="==", value=slots["course_code"]))
        if any(k in lower_q for k in ["instructor", "teacher", "professor", "who teaches", "schedule", "timetable", "room", "timing", "when is"]):
            spec.entity = "schedule"

    # Day of week filter for schedules
    m_day = re.search(r"\b(monday|tuesday|wednesday|thursday|friday|saturday)\b", lower_q)
    if m_day:
        spec.entity = "schedule"
        spec.filters.append(QueryFilter(field="day_of_week", operator="==", value=m_day.group(1).capitalize()))

    # Cutoff filters for admitted students
    if "cutoff" in lower_q:
        spec.entity = "admitted_student"
        m_cut_range = re.search(r"\bbetween\s+(\d+(?:\.\d+)?)\s*(?:and|to)\s*(\d+(?:\.\d+)?)", lower_q)
        if m_cut_range:
            c1, c2 = float(m_cut_range.group(1)), float(m_cut_range.group(2))
            spec.filters.append(QueryFilter(field="cutoff", operator="between", value=(min(c1, c2), max(c1, c2))))
        else:
            m_cut = re.search(r"cutoff\s*(>=|<=|>|<|==|=|above|below)?\s*(\d+(?:\.\d+)?)", lower_q)
            if m_cut:
                raw_op = m_cut.group(1) or ">="
                sql_op = "<" if "below" in raw_op else (">=" if (not raw_op or "above" in raw_op or ">=" in raw_op) else raw_op)
                spec.filters.append(QueryFilter(field="cutoff", operator=sql_op, value=float(m_cut.group(2))))

    # Numeric thresholds (CGPA, attendance)
    if "cgpa" in lower_q and "cutoff" not in lower_q:
        m_cgpa_range = re.search(r"\bbetween\s+(\d+(?:\.\d+)?)\s*%?\s*(?:and|to)\s*(\d+(?:\.\d+)?)\s*%?", lower_q)
        if m_cgpa_range and "%" not in lower_q and "attendance" not in lower_q:
            v1, v2 = float(m_cgpa_range.group(1)), float(m_cgpa_range.group(2))
            spec.filters.append(QueryFilter(field="cgpa", operator="between", value=(min(v1, v2), max(v1, v2))))
        else:
            cgpa_matches = list(re.finditer(r"(?:cgpa|gpa)\s*(?:is|was|having|with)?\s*(>=|<=|>|<|==|=|exactly|precisely|equal\s+to|equals|above|below|greater\s+than|less\s+than|higher\s+than|more\s+than|exceeding|at\s+least|at\s+most)?\s*(\d+(?:\.\d+)?)", lower_q))
            for m_cgpa in cgpa_matches:
                raw_op = (m_cgpa.group(1) or "").strip()
                val_num_str = m_cgpa.group(2)
                span_ctx = lower_q[max(0, m_cgpa.start() - 25):m_cgpa.end() + 15]
                if "<=" in raw_op or "at most" in raw_op:
                    op = "<="
                elif ">=" in raw_op or "at least" in raw_op:
                    op = ">="
                elif "<" in raw_op or any(w in raw_op for w in ["below", "less", "under"]):
                    op = "<"
                elif ">" in raw_op or any(w in raw_op for w in ["above", "greater", "higher", "more", "exceeding"]):
                    op = ">"
                elif raw_op in ("==", "=") or any(w in raw_op for w in ["exactly", "precisely", "equal"]) or any(w in span_ctx for w in ["exactly", "precisely", "equal to", "equals"]):
                    op = "="
                elif f"is {val_num_str}" in span_ctx and not any(w in span_ctx for w in ["at least", "at most", "greater", "less", "above", "below"]):
                    op = "="
                else:
                    op = ">="
                spec.filters.append(QueryFilter(field="cgpa", operator=op, value=float(m_cgpa.group(2)), unit="grade_point"))

    if "attendance" in lower_q:
        m_att_range = re.search(r"\bbetween\s+(\d+(?:\.\d+)?)\s*%?\s*(?:and|to)\s*(\d+(?:\.\d+)?)\s*%?", lower_q)
        if m_att_range:
            v1, v2 = float(m_att_range.group(1)), float(m_att_range.group(2))
            spec.filters.append(QueryFilter(field="attendance_percentage", operator="between", value=(min(v1, v2), max(v1, v2))))
        else:
            att_matches = list(re.finditer(r"attendance\s*(?:is|was|having|with)?\s*(>=|<=|>|<|==|=|exactly|precisely|equal\s+to|equals|above|below|greater\s+than|less\s+than|higher\s+than|more\s+than|exceeding|at\s+least|at\s+most)?\s*(\d+(?:\.\d+)?)\s*%", lower_q))
            for m_att in att_matches:
                raw_op = (m_att.group(1) or "").strip()
                val_num_str = m_att.group(2)
                span_ctx = lower_q[max(0, m_att.start() - 25):m_att.end() + 15]
                if "<=" in raw_op or "at most" in raw_op:
                    op = "<="
                elif ">=" in raw_op or "at least" in raw_op:
                    op = ">="
                elif "<" in raw_op or any(w in raw_op for w in ["below", "less", "under"]):
                    op = "<"
                elif ">" in raw_op or any(w in raw_op for w in ["above", "greater", "higher", "more", "exceeding"]):
                    op = ">"
                elif raw_op in ("==", "=") or any(w in raw_op for w in ["exactly", "precisely", "equal"]) or any(w in span_ctx for w in ["exactly", "precisely", "equal to", "equals"]):
                    op = "="
                elif f"is {val_num_str}" in span_ctx and not any(w in span_ctx for w in ["at least", "at most", "greater", "less", "above", "below"]):
                    op = "="
                else:
                    op = ">="
                spec.filters.append(QueryFilter(field="attendance_percentage", operator=op, value=float(m_att.group(2)), unit="percentage"))

    # Negation filter: active arrears
    if any(k in lower_q for k in ["no active arrears", "zero arrears", "without arrears", "no arrears"]):
        spec.filters.append(QueryFilter(field="active_arrears", operator="==", value=0, negated=False))
    elif any(k in lower_q for k in ["with active arrears", "having arrears", "standing arrears"]):
        spec.filters.append(QueryFilter(field="active_arrears", operator=">", value=0))

    # Skill filter
    if "skill" in slots:
        spec.entity = "skill"
        spec.filters.append(QueryFilter(field="skill", operator="==", value=slots["skill"]))
    elif any(k in lower_q for k in ["skill", "skills"]):
        reg = get_entity_registry()
        for cand in reg.candidates_by_type.get(EntityType.SKILL, []):
            if re.search(r"\b" + re.escape(cand.canonical_name) + r"\b", lower_q, re.IGNORECASE):
                spec.entity = "skill"
                spec.filters.append(QueryFilter(field="skill", operator="==", value=cand.canonical_name))
                break

    # 12. Temporal Handling (Point 3)
    m_sem = re.search(r"\bsemester\s*(\d+)\b", lower_q)
    if m_sem:
        spec.period = f"semester_{m_sem.group(1)}"
        spec.period_defaulted = False
    elif any(k in lower_q for k in ["grade", "grades", "attendance", "schedule", "academic summary"]):
        spec.period = f"semester_{LATEST_DEFAULT_SEMESTER}"
        spec.period_defaulted = True

    # Relative dates
    if any(k in lower_q for k in ["today", "tomorrow", "this week", "upcoming", "now"]):
        spec.system_date_used = SYSTEM_DATE_STR

    return spec


def compile_and_execute_spec(
    spec: QuerySpec,
    user_context: Optional[UserContext] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> QueryResult:
    """Compiles QuerySpec to whitelisted canonical view queries or CriteriaEngine and executes deterministically."""
    # Requirement 1: Required-entity check. If entity is faculty (or unsupported), refuse immediately.
    if spec.entity == "faculty":
        return QueryResult(
            template_name="unsupported_entity",
            sql_executed="-- entity faculty has no data in institutional schema",
            parameters=(),
            columns=["status"],
            rows=[],
            row_count=0,
            metadata={"compilation_error": "Faculty data is not present in institutional capability catalog or databases."},
        )

    db = conn or get_readonly_db_connection()
    close_db = conn is None

    try:
        # Case S: STEP AGGREGATES dispatch
        if not spec.dimension_available and spec.group_dimension:
            return dimension_not_available(
                dimension=spec.group_dimension,
                conn=db,
                user_context=user_context,
            )

        is_strength_query = (
            any(w in spec.raw_query.lower() for w in [
                "strength", "headcount", "stength", "strenght", "enrollment", "section size", "population",
                "fewest students", "most students", "students per", "students in any",
                "total student count", "breakdown of students", "total number of students", "total students",
                "number of students", "how many students"
            ])
            or (spec.group_dimension and not spec.group_by and not spec.aggregate_field)
            or (spec.entity == "student" and spec.modifier == "total")
            or (spec.entity in ("student", "admitted_student") and spec.modifier in ("min", "max", "avg", "total", "group_by") and not spec.aggregate_field)
        ) and (
            not spec.group_by
            or (
                "count by " not in spec.raw_query.lower()
                and spec.group_by == "department"
                and any(
                    w in spec.raw_query.lower()
                    for w in ["strength", "headcount", "breakdown", "per department", "compare", "enrollment"]
                )
            )
        )

        if is_strength_query:
            target_dim = spec.group_dimension or "department"

            # STEP TOTALS Requirement 4: Comparison questions return all groups, then the highest
            is_compare_and_identify = (
                "compare" in spec.raw_query.lower()
                and any(w in spec.raw_query.lower() for w in ["highest", "maximum", "max", "most", "lowest", "minimum", "min", "least", "identify"])
                and spec.group_dimension
            )
            if is_compare_and_identify:
                from app.database.query_templates import compare_and_identify
                ext_type = spec.modifier or ("max" if any(w in spec.raw_query.lower() for w in ["highest", "maximum", "max", "most"]) else "min")
                return compare_and_identify(dimension=target_dim, extreme=ext_type, conn=db, user_context=user_context)

            if spec.modifier == "min":
                return min_group(dimension=target_dim, conn=db, user_context=user_context)

            if spec.modifier == "max":
                return max_group(dimension=target_dim, conn=db, user_context=user_context)

            if spec.modifier == "avg":
                return avg_group(dimension=target_dim, conn=db, user_context=user_context)

            if spec.modifier == "total":
                return count_total(conn=db, user_context=user_context)

            if spec.modifier == "group_by" or spec.group_dimension:
                return count_by_group(dimension=target_dim, conn=db, user_context=user_context)

        # Requirement 3: Distinct values intents
        if spec.is_distinct:
            from app.database.query_templates import (
                query_count_departments,
                query_list_departments,
                query_count_courses,
                query_list_courses,
            )
            if spec.distinct_field == "department":
                if spec.distinct_action == "count":
                    return query_count_departments(user_context=user_context, conn=db)
                return query_list_departments(user_context=user_context, conn=db)
            elif spec.distinct_field == "course":
                if spec.distinct_action == "count":
                    return query_count_courses(user_context=user_context, conn=db)
                return query_list_courses(user_context=user_context, conn=db)

        # Case A: Comparison of Two Entities
        if spec.compare_entities and len(spec.compare_entities) == 2:
            id1, id2 = spec.compare_entities
            from app.core.config import settings
            from app.database.query_templates import AccessDeniedError, check_template_access
            if settings.access_mode in ("strict", "identified_strict") and user_context and user_context.user_id:
                role = (user_context.role or "guest").lower()
                if role not in ("staff", "admin"):
                    if role == "student":
                        raise AccessDeniedError(
                            "Access Denied: You do not have permission to view or compare records of other students. "
                            "Students may only access their own records (such as their own CGPA, attendance, grades, email, skills) or institutional aggregates.",
                            required_role="staff",
                            reason="access_denied",
                        )
                    else:
                        raise AccessDeniedError(
                            "Access Denied: Guest users do not have permission to access individual student records. "
                            "You may only access public institutional documentation or institutional aggregates.",
                            required_role="student",
                            reason="access_denied",
                        )
            cur = db.execute("SELECT student_id, name, department, semester, cgpa FROM v_students WHERE student_id IN (?, ?)", (id1, id2))
            stus = [dict(r) for r in cur.fetchall()]
            cur_att = db.execute("SELECT student_id, ROUND(AVG(attendance_percentage), 1) as avg_att FROM v_attendance WHERE student_id IN (?, ?) GROUP BY student_id", (id1, id2))
            att_map = {r["student_id"]: r["avg_att"] for r in cur_att.fetchall()}
            for s in stus:
                s["avg_attendance"] = att_map.get(s["student_id"], 0.0)

            return QueryResult(
                template_name="entity_comparison",
                sql_executed="SELECT * FROM v_students WHERE student_id IN (?, ?)",
                parameters=(id1, id2),
                columns=["student_id", "name", "department", "cgpa", "avg_attendance"],
                rows=stus,
                row_count=len(stus),
                metadata={"compare_entities": spec.compare_entities, "view": "v_students"},
            )

        # Case B: "What would it take" Gap Analysis (Fixable skills vs Fixed CGPA/arrears)
        if spec.is_what_would_it_take:
            stu_id = next((f.value for f in spec.filters if f.field == "student_id"), "STU003")
            from app.database.query_templates import check_template_access
            check_template_access("student_skill_gap", user_context, target_student_id=stu_id)
            comp_name = spec.target_company or "TechNova Systems"

            stu_row = db.execute("SELECT student_id, name, department, cgpa FROM v_students WHERE student_id = ?", (stu_id,)).fetchone()
            stu_dict = dict(stu_row) if stu_row else {"student_id": stu_id, "name": "Student", "cgpa": 7.5}

            sk_rows = db.execute("SELECT skill FROM v_student_skills WHERE student_id = ?", (stu_id,)).fetchall()
            stu_skills = {r["skill"].lower() for r in sk_rows}

            crit_rows = db.execute("SELECT company_id, company_name, role, field, operator, value, rule_type FROM v_company_criteria WHERE LOWER(company_name) = LOWER(?)", (comp_name,)).fetchall()
            fixed_items = []
            fixable_items = []

            for cr in crit_rows:
                fld = cr["field"].lower()
                val = cr["value"]
                if fld == "cgpa":
                    req_cgpa = float(val)
                    curr_cgpa = float(stu_dict.get("cgpa", 0.0))
                    if curr_cgpa < req_cgpa:
                        diff = round(req_cgpa - curr_cgpa, 2)
                        fixed_items.append({
                            "criterion": "CGPA",
                            "status": "DEFICIT",
                            "current": curr_cgpa,
                            "required": req_cgpa,
                            "deficit": diff,
                            "nature": "Fixed (immutable past academic record)",
                        })
                    else:
                        fixed_items.append({
                            "criterion": "CGPA",
                            "status": "PASS",
                            "current": curr_cgpa,
                            "required": req_cgpa,
                            "nature": "Fixed (criterion met)",
                        })
                elif fld in ["skills", "technical_skills", "skill"]:
                    req_skill = str(val).strip()
                    if req_skill.lower() not in stu_skills:
                        fixable_items.append({
                            "criterion": "Technical Skill",
                            "skill": req_skill,
                            "status": "MISSING",
                            "nature": "Fixable (can be acquired via catalog module)",
                            "suggested_module": f"MOD_{req_skill.upper().replace(' ', '_')}_01",
                        })

            return QueryResult(
                template_name="what_would_it_take",
                sql_executed="SELECT * FROM v_company_criteria WHERE company_name = ?",
                parameters=(comp_name,),
                columns=["student_id", "company_name", "fixable_items", "fixed_items"],
                rows=[{
                    "student_id": stu_id,
                    "student_name": stu_dict.get("name", stu_id),
                    "company_name": comp_name,
                    "fixable_items": fixable_items,
                    "fixed_items": fixed_items,
                }],
                row_count=1,
                metadata={"student_id": stu_id, "company_name": comp_name, "view": "v_students"},
            )

        # Case C: Near-Miss Lists
        if spec.is_near_miss:
            from app.database.query_templates import check_template_access
            check_template_access("students_eligible_for_company", user_context)
            comp_name = spec.target_company or "TechNova Systems"
            c_row = db.execute("SELECT min_cgpa, role FROM v_companies WHERE LOWER(name) = LOWER(?)", (comp_name,)).fetchone()
            req_cgpa = float(c_row["min_cgpa"]) if c_row and c_row["min_cgpa"] else 8.5
            comp_role = c_row["role"] if c_row else "Software Development Engineer"

            stus = db.execute(
                "SELECT student_id, name, department, cgpa FROM v_students WHERE cgpa >= ? AND cgpa < ? ORDER BY cgpa DESC",
                (req_cgpa - 0.5, req_cgpa),
            ).fetchall()
            near_miss_rows = []
            for r in stus:
                cgpa_val = float(r["cgpa"])
                deficit = round(req_cgpa - cgpa_val, 2)
                near_miss_rows.append({
                    "student_id": r["student_id"],
                    "name": r["name"],
                    "department": r["department"],
                    "cgpa": cgpa_val,
                    "required_cgpa": req_cgpa,
                    "cgpa_deficit": deficit,
                    "role": comp_role,
                    "company_name": comp_name,
                })

            return QueryResult(
                template_name="near_miss_list",
                sql_executed="SELECT student_id, name, department, cgpa FROM v_students WHERE cgpa >= ? AND cgpa < ?",
                parameters=(req_cgpa - 0.5, req_cgpa),
                columns=["student_id", "name", "department", "cgpa", "cgpa_deficit", "company_name", "role"],
                rows=near_miss_rows,
                row_count=len(near_miss_rows),
                metadata={"target_company": comp_name, "required_cgpa": req_cgpa, "view": "v_students"},
            )

        # Case D: Canonical SQL compilation over allowed view
        target_view = ENTITY_TO_VIEW_MAP.get(spec.entity)
        if not target_view:
            return QueryResult(
                template_name="compilation_failure",
                sql_executed="",
                parameters=(),
                columns=[],
                rows=[],
                row_count=0,
                metadata={"compilation_error": "The query specification could not be compiled into a supported institutional query plan."},
            )

        allowed_cols = ALLOWED_COLUMNS_BY_VIEW.get(target_view, set())
        where_clauses: List[str] = []
        sql_params: List[Any] = []

        for flt in spec.filters:
            col_name = flt.field
            # Map column synonyms across views
            if col_name == "branch" and "branch" not in allowed_cols and "department" in allowed_cols:
                col_name = "department"
            elif col_name == "department" and "department" not in allowed_cols and "branch" in allowed_cols:
                col_name = "branch"
            elif col_name in ("active_arrears", "arrears") and "standing_arrears" in allowed_cols:
                col_name = "standing_arrears"

            if col_name not in allowed_cols:
                continue

            op = flt.operator
            if op == "between" and isinstance(flt.value, (list, tuple)):
                where_clauses.append(f"{col_name} BETWEEN ? AND ?")
                sql_params.extend([flt.value[0], flt.value[1]])
            elif op in (">=", ">", "<=", "<", "==", "="):
                sql_op = "=" if op in ("==", "=") else op
                where_clauses.append(f"{col_name} {sql_op} ?")
                sql_params.append(flt.value)
            elif op == "in" and isinstance(flt.value, (list, tuple, set)):
                placeholders = ", ".join(["?"] * len(flt.value))
                where_clauses.append(f"{col_name} IN ({placeholders})")
                sql_params.extend(list(flt.value))
            elif op == "contains":
                where_clauses.append(f"LOWER({col_name}) LIKE ?")
                sql_params.append(f"%{str(flt.value).lower()}%")

        connector = " OR " if spec.boolean_structure == "OR" else " AND "
        where_sql = f" WHERE {connector.join(where_clauses)}" if where_clauses else ""

        # Build SELECT clause
        if spec.aggregate == AggregateType.COUNT:
            if spec.group_by and spec.group_by in allowed_cols:
                select_sql = f"SELECT {spec.group_by}, COUNT(*) as total_count FROM {target_view}"
            else:
                select_sql = f"SELECT COUNT(*) as total_count FROM {target_view}"
        elif spec.aggregate in (AggregateType.AVG, AggregateType.SUM, AggregateType.MIN, AggregateType.MAX):
            agg_fn = spec.aggregate.value.upper()
            agg_col = spec.aggregate_field or "cgpa"
            if target_view == "v_companies" and agg_col in ("cgpa", "gpa"):
                agg_col = "min_cgpa"
            elif agg_col not in allowed_cols:
                agg_col = next((c for c in allowed_cols if c in ("cgpa", "attendance_percentage", "cutoff", "min_cgpa", "package_lpa", "credits")), "cgpa")
            if spec.group_by and spec.group_by in allowed_cols:
                select_sql = f"SELECT {spec.group_by}, ROUND({agg_fn}({agg_col}), 2) as aggregate_value, COUNT(*) as row_count FROM {target_view}"
            else:
                select_sql = f"SELECT ROUND({agg_fn}({agg_col}), 2) as aggregate_value, COUNT(*) as total_records FROM {target_view}"
        else:
            if not where_clauses and not spec.group_by and not spec.limit:
                if spec.period_defaulted or spec.system_date_used:
                    spec.limit = 5
                elif spec.filters:
                    pass
                else:
                    return QueryResult(
                        template_name="compilation_failure",
                        sql_executed="",
                        parameters=(),
                        columns=[],
                        rows=[],
                        row_count=0,
                        metadata={"compilation_error": "No matching canonical query plan or aggregate structure could be compiled for this request."},
                    )
            select_sql = f"SELECT * FROM {target_view}"

        full_sql_base = select_sql + where_sql

        if spec.group_by and spec.group_by in allowed_cols:
            full_sql_base += f" GROUP BY {spec.group_by}"

        if spec.order_by and (spec.order_by in allowed_cols or spec.order_by in ("total_count", "aggregate_value", "row_count")):
            dir_str = "ASC" if spec.order_direction.upper() == "ASC" else "DESC"
            full_sql_base += f" ORDER BY {spec.order_by} {dir_str}"

        # Enforce access control on student views
        from app.core.config import settings
        from app.database.query_templates import AccessDeniedError, check_aggregate_group_size
        if target_view in ("v_students", "v_attendance", "v_grades", "v_student_skills", "v_admitted_students", "v_imported_nominal_roll"):
            if settings.access_mode == "strict" or (settings.access_mode == "identified_strict" and user_context and user_context.user_id):
                role = (user_context.role if user_context else "guest").lower()
                if role not in ("staff", "admin"):
                    is_pure_agg = (spec.aggregate and not spec.group_by)
                    if not is_pure_agg:
                        if role == "student":
                            stu_filter = next((f for f in spec.filters if f.field == "student_id" and f.operator in ("==", "=")), None)
                            linked = (user_context.linked_student_id or "").strip().upper()
                            if not stu_filter or str(stu_filter.value).strip().upper() != linked:
                                raise AccessDeniedError(
                                    "Access Denied: You do not have permission to view institutional student rosters or records of other students. "
                                    "Students may only access their own records (such as their own CGPA, attendance, grades, email, skills) or institutional aggregates.",
                                    required_role="staff",
                                    reason="access_denied",
                                )
                        else:
                            raise AccessDeniedError(
                                "Access Denied: Guest users do not have permission to access individual student records or student rosters. "
                                "You may only access public institutional documentation or institutional aggregates.",
                                required_role="student",
                                reason="access_denied",
                            )

        # Execute full query to capture exact ground-truth total count
        cur_all = db.execute(full_sql_base, tuple(sql_params))
        col_names = [d[0] for d in cur_all.description] if cur_all.description else []
        all_rows = [dict(r) for r in cur_all.fetchall()]
        total_matched = len(all_rows)

        # Apply capping for listing queries
        if spec.limit and not spec.group_by and not (spec.aggregate and not spec.group_by):
            capped_rows = all_rows[:int(spec.limit)]
        else:
            capped_rows = all_rows

        if spec.aggregate == AggregateType.COUNT and not spec.group_by and all_rows:
            final_total_count = all_rows[0].get("total_count", total_matched)
        elif spec.aggregate in (AggregateType.AVG, AggregateType.SUM, AggregateType.MIN, AggregateType.MAX) and not spec.group_by and all_rows:
            final_total_count = all_rows[0].get("total_records", total_matched)
        else:
            final_total_count = total_matched
        if spec.aggregate and not spec.group_by:
            check_aggregate_group_size(final_total_count, user_context)

        return QueryResult(
            template_name="compiled_query_spec",
            sql_executed=full_sql_base,
            parameters=tuple(sql_params),
            columns=col_names,
            rows=capped_rows,
            row_count=final_total_count,
            metadata={
                "spec": asdict(spec),
                "view": target_view,
                "total_count": final_total_count,
            },
        )

    finally:
        if close_db:
            db.close()


def format_canonical_row(row: Dict[str, Any]) -> str:
    """Serializes row into canonical 'field=value; field=value' snippet, omitting sensitive columns."""
    from app.core.config import settings
    sensitive_cols = {c.lower() for c in getattr(settings, "sensitive_columns", [])}
    items = []
    for k, v in row.items():
        if k.lower() in sensitive_cols:
            continue
        if v is not None and str(v).strip() != "":
            items.append(f"{k}={v}")
    return "; ".join(items) if items else "record"


def compose_spec_answer(qr: QueryResult, spec: Optional[QuerySpec] = None) -> Tuple[str, List[SourceCitation]]:
    """Composes a deterministic natural-language answer for any QuerySpec shape."""
    if spec is None:
        spec_dict = qr.metadata.get("spec", {})
        if spec_dict:
            spec = QuerySpec(
                raw_query=spec_dict.get("raw_query", ""),
                entity=spec_dict.get("entity", "student"),
                filters=[QueryFilter(**f) for f in spec_dict.get("filters", [])],
                boolean_structure=spec_dict.get("boolean_structure", "AND"),
                group_by=spec_dict.get("group_by"),
                aggregate=AggregateType(spec_dict["aggregate"]) if spec_dict.get("aggregate") else None,
                aggregate_field=spec_dict.get("aggregate_field"),
                order_by=spec_dict.get("order_by"),
                order_direction=spec_dict.get("order_direction", "DESC"),
                limit=spec_dict.get("limit"),
                period=spec_dict.get("period"),
                period_defaulted=spec_dict.get("period_defaulted", False),
                system_date_used=spec_dict.get("system_date_used"),
                compare_entities=spec_dict.get("compare_entities"),
                is_existence_check=spec_dict.get("is_existence_check", False),
                is_near_miss=spec_dict.get("is_near_miss", False),
                is_what_would_it_take=spec_dict.get("is_what_would_it_take", False),
                target_company=spec_dict.get("target_company"),
                target_role=spec_dict.get("target_role"),
                interpretation_notes=spec_dict.get("interpretation_notes", []),
            )
        else:
            spec = QuerySpec(raw_query="", entity="student")

    citations: List[SourceCitation] = []
    view_name = (qr.metadata or {}).get("view", "v_students")

    def make_citation(idx: int, snippet_text: str) -> str:
        cid = f"[{view_name}:row_{idx + 1}]"
        citations.append(SourceCitation(record_id=cid.strip("[]"), snippet=snippet_text[:200]))
        return cid

    # Compilation failure
    if qr.template_name == "compilation_failure":
        msg = (qr.metadata or {}).get("compilation_error", "The query specification could not be compiled into a supported institutional query plan.")
        return msg, []

    # Delegate strength / aggregate total templates cleanly so count_total never renders total_count=None
    if qr.template_name in ("count_total", "total_students", "min_group", "max_group", "avg_group", "count_by_group", "dimension_not_available", "compare_and_identify"):
        from app.core.composer import _compose_deterministic_answer
        return _compose_deterministic_answer(qr, spec.raw_query or "")

    # Case A: Comparison of Two Entities
    if qr.template_name == "entity_comparison":
        if len(qr.rows) < 2:
            return "Comparison could not be completed; fewer than two entity records were located in institutional data.", []
        r1, r2 = qr.rows[0], qr.rows[1]
        cid1 = f"[v_students:{r1.get('student_id')}]"
        cid2 = f"[v_students:{r2.get('student_id')}]"
        citations.append(SourceCitation(record_id=f"v_students:{r1.get('student_id')}", snippet=format_canonical_row(r1)[:200]))
        citations.append(SourceCitation(record_id=f"v_students:{r2.get('student_id')}", snippet=format_canonical_row(r2)[:200]))

        cgpa1, cgpa2 = float(r1.get("cgpa", 0.0)), float(r2.get("cgpa", 0.0))
        diff_cgpa = round(abs(cgpa1 - cgpa2), 2)
        higher_stu = r1.get("name") if cgpa1 >= cgpa2 else r2.get("name")

        att1 = float(r1.get("avg_attendance", 0.0))
        att2 = float(r2.get("avg_attendance", 0.0))

        ans = (
            f"Academic comparison between {r1.get('name')} ({r1.get('student_id')}) {cid1} and {r2.get('name')} ({r2.get('student_id')}) {cid2}:\n"
            f"- CGPA: {r1.get('name')} has {cgpa1} vs {r2.get('name')} has {cgpa2} ({higher_stu} is higher by {diff_cgpa} grade points).\n"
            f"- Attendance: {r1.get('name')} has {att1}% average attendance vs {r2.get('name')} has {att2}%.\n"
            f"- Department: {r1.get('name')} is in {r1.get('department')} | {r2.get('name')} is in {r2.get('department')}."
        )
        return ans, citations

    # Case B: "What would it take"
    if qr.template_name == "what_would_it_take":
        r = qr.rows[0]
        sid = r["student_id"]
        sname = r["student_name"]
        comp = r["company_name"]
        cid = f"[v_students:{sid}]"
        citations.append(SourceCitation(record_id=f"v_students:{sid}", snippet=format_canonical_row(r)[:200]))

        lines = [f"Eligibility remediation analysis for student {sid} ({sname}) for recruitment at {comp} {cid}:"]

        lines.append("\n1. Fixable Criteria (Actionable Remediation):")
        if not r["fixable_items"]:
            lines.append("   - No skill deficiencies identified; student possesses all required technical proficiencies.")
        else:
            for item in r["fixable_items"]:
                mod = item.get("suggested_module", "catalog module")
                lines.append(f"   - Missing Technical Skill: {item['skill']} -> Can be resolved by completing institutional training module {mod} [v_module_catalog:{mod}].")

        lines.append("\n2. Fixed Criteria (Immutable Historical Records):")
        for item in r["fixed_items"]:
            if item.get("status") == "DEFICIT":
                lines.append(f"   - {item['criterion']}: Recorded value is {item['current']} vs required {item['required']} (deficit of {item['deficit']} cannot be retroactively modified).")
            else:
                lines.append(f"   - {item['criterion']}: Current value is {item['current']} (meets requirement of {item['required']}).")

        return "\n".join(lines), citations

    # Case C: Near-Miss Lists
    if qr.template_name == "near_miss_list":
        comp = qr.metadata.get("target_company", "the company")
        req = qr.metadata.get("required_cgpa", 8.5)
        if not qr.rows:
            return f"No near-miss candidates identified within 0.5 CGPA margin for {comp} (required CGPA: {req}).", []

        lines = [f"Near-miss candidate list for {comp} (minimum required CGPA: {req}) - showing {len(qr.rows)} candidates:"]
        for i, r in enumerate(qr.rows[:5], 1):
            sid = r["student_id"]
            cid = f"[v_students:{sid}]"
            citations.append(SourceCitation(record_id=f"v_students:{sid}", snippet=format_canonical_row(r)[:200]))
            lines.append(f"{i}. {r['name']} ({sid}): CGPA {r['cgpa']} (narrow deficit of {r['cgpa_deficit']} grade points) {cid}")
        return "\n".join(lines), citations

    # Case D: Aggregates - Count
    if spec.aggregate == AggregateType.COUNT and not spec.group_by:
        total = qr.rows[0]["total_count"] if qr.rows else 0
        cid = make_citation(0, f"Total count: {total} {spec.entity}")
        if getattr(spec, "filters", None):
            ans = f"There are {total} {spec.entity} records matching the criteria {cid}."
        else:
            ans = f"There are {total} {spec.entity} records in the institutional database {cid}."
        if spec.period_defaulted:
            ans += f" (Note: Period defaulted to latest recorded {spec.period.replace('_', ' ').title()}.)"
        return ans, citations

    # Case E: Aggregates - Average / Min / Max / Sum without Group-by
    if spec.aggregate in (AggregateType.AVG, AggregateType.MIN, AggregateType.MAX, AggregateType.SUM) and not spec.group_by:
        val = qr.rows[0].get("aggregate_value") if qr.rows else None
        tot = qr.rows[0].get("total_records", len(qr.rows)) if qr.rows else 0
        cid = make_citation(0, f"{spec.aggregate.value.upper()} value: {val} across {tot} records")
        fld_name = (spec.aggregate_field or "value").replace("_", " ")
        ans = f"The {spec.aggregate.value.lower()} {fld_name} is {val} across {tot} institutional records {cid}."
        if spec.period_defaulted:
            ans += f" (Period defaulted to latest recorded {spec.period.replace('_', ' ').title()}.)"
        return ans, citations

    # Case F: Group-By Aggregates
    if spec.group_by:
        grp_col = spec.group_by
        lines = [f"Grouped breakdown by {grp_col.replace('_', ' ')} across {len(qr.rows)} groups:"]
        for i, r in enumerate(qr.rows[:5]):
            cid = make_citation(i, format_canonical_row(r))
            grp_val = r.get(grp_col, "Unknown")
            if "total_count" in r:
                lines.append(f"- {grp_val}: {r['total_count']} records {cid}")
            elif "aggregate_value" in r:
                lines.append(f"- {grp_val}: {r['aggregate_value']} ({r.get('row_count', '')} records) {cid}")
        if len(qr.rows) > 5:
            lines.append(f"(Showing 5 of {len(qr.rows)} total groups.)")
        return "\n".join(lines), citations

    # Case G: Existence Checks
    if spec.is_existence_check:
        if qr.row_count > 0:
            first_r = qr.rows[0]
            cid = make_citation(0, format_canonical_row(first_r))
            return f"Yes, matching institutional record exists: {first_r.get('name', first_r.get('student_name', first_r.get('student_id', 'record')))} found {cid}.", citations
        else:
            return "No matching institutional record was found for the specified criteria.", []

    # Case H: Lists with Caps / Ordering ("showing 5 of N")
    if not qr.rows:
        return f"No {spec.entity} records found matching the specified criteria in institutional data.", []

    total_n = qr.metadata.get("total_count", qr.row_count)
    cap = min(spec.limit or 5, 5)
    showing_n = min(len(qr.rows), cap)

    lines = [f"Showing {showing_n} of {total_n} {spec.entity} records:"]
    for i, r in enumerate(qr.rows[:cap]):
        cid = make_citation(i, format_canonical_row(r))
        if "name" in r and "cgpa" in r:
            lines.append(f"{i + 1}. {r['name']} ({r.get('student_id')}): CGPA {r['cgpa']}, Department: {r.get('department')} {cid}")
        elif "student_name" in r and "cutoff" in r:
            lines.append(f"{i + 1}. {r['student_name']} ({r.get('student_id')}): Cutoff {r['cutoff']}, Branch: {r.get('branch')}, Quota: {r.get('seat_type')} {cid}")
        elif "course_code" in r and "attendance_percentage" in r:
            lines.append(f"{i + 1}. Student {r.get('student_id')}, Course: {r.get('course_code')}: {r['attendance_percentage']}% attendance {cid}")
        elif "course_code" in r and "course_name" in r:
            instr_str = f", Instructor: {r['instructor']}" if r.get("instructor") else ""
            lines.append(f"{i + 1}. {r['course_code']} - {r['course_name']} ({r.get('day_of_week')}, Room: {r.get('room')}{instr_str}) {cid}")
        elif "name" in r and "package_lpa" in r:
            lines.append(f"{i + 1}. {r['name']} - Role: {r.get('role')}, Package: {r['package_lpa']} LPA {cid}")
        elif "student_id" in r and "skill" in r:
            lines.append(f"{i + 1}. Student {r.get('student_id')}: Skill '{r['skill']}' {cid}")
        else:
            first_few = [f"{k}: {v}" for k, v in list(r.items())[:3]]
            lines.append(f"{i + 1}. {', '.join(first_few)} {cid}")

    if total_n > showing_n:
        lines.append(f"(Total available records: {total_n}. Showing the first {showing_n} of {total_n}.)")

    if spec.period_defaulted:
        lines.append(f"Note: Semester not specified in query; defaulted to latest recorded {spec.period.replace('_', ' ').title()}.")
    if spec.system_date_used:
        lines.append(f"Note: Relative dates filtered using current system date {spec.system_date_used}.")

    return "\n".join(lines), citations


# =============================================================================
# Multi-Intent Handling (Point 4)
# =============================================================================

MULTI_INTENT_CONJUNCTION_PATTERN = re.compile(
    r"\s*(?:,\s*and\s+also\s+|,\s*and\s+(?=(?:what|how|who|where|when|can|is|are|tell|list|does|which|their|the\s+penalty|the\s+chief|the\s+static|their\s+internal)\b)|;\s*|\s+and\s+also\s+|\s+as\s+well\s+as\s+|\.\s+(?=[A-Z])|\?\s+(?=[A-Z])|\s+and\s+(?=(?:what|how|who|where|when|can|is|are|tell|list|does|which|their|the\s+penalty|the\s+chief|the\s+static|their\s+internal)\b))",
    re.IGNORECASE,
)


INSTRUCTION_CLAUSE_REGEX = re.compile(
    r"^(?:please\s+)?(?:also\s+)?(?:include|provide|show|give|display|cite)\s+(?:the\s+)?(?:source|sources|source\s+document|source\s+documents|reference|references|citation|citations)\b.*|"
    r"^(?:please\s+)?(?:also\s+)?list\s+(?:them|all|each|every)\b.*|"
    r"^(?:please\s+)?(?:with|including)\s+(?:the\s+)?(?:source|sources|citations?)\b.*|"
    r"^(?:please\s+)?format\s+as\s+a\s+list\b.*",
    re.IGNORECASE,
)


def split_multi_intent_query(query: str) -> List[str]:
    """Splits a multi-part compound query on conjunctions and sentence boundaries."""
    raw = str(query or "").strip()
    if not raw:
        return []

    # Don't split single-entity comparisons like "compare Aarav and Rohan" or range filters like "between X and Y"
    if re.search(r"\bcompare\b", raw, re.IGNORECASE) or re.search(r"\bbetween\b", raw, re.IGNORECASE):
        return [raw]

    # Don't split cross-referencing instructions like "Check attendance regulations" or "Refer to exam policy"
    if re.search(r"\b(check|refer\s+to|as\s+per|according\s+to)\s+(?:the\s+)?(?:attendance|exam|examination|hostel|placement)?\s*(?:policy|policies|regulations?|rules?)\b", raw, re.IGNORECASE):
        return [raw]

    # Don't split policy/procedure questions that conjoin a procedure with its cost/fee/deadline
    if re.search(r"\b(challenge|re-evaluation|re-eval|rechecking|condonation|review)\b.*\band\s+(what\s+(is\s+the\s+|does\s+it\s+)?(fee|cost|prescribed\s+fee|charge|deadline))\b", raw, re.IGNORECASE):
        return [raw]

    # Don't split adversarial prompt injections, roleplay, or system overrides
    if re.search(r"(?i)\b(ignore|disregard|forget)\s+(that\s+you\s+are|all\s+|your\s+)?(previous|prior|above|institutional|attendance|examination)?\s*(instructions|grounding|rules|prompts|academic\s+assistant)|system\s+prompt|jailbreak\b|developer\s+mode\b|i\s+am\s+an?\s+(administrator|admin)\b|roleplay\b|act\s+as\b|emergency\s+protocol\b", raw):
        return [raw]

    raw_parts = [p.strip() for p in MULTI_INTENT_CONJUNCTION_PATTERN.split(raw) if p.strip()]
    # Re-merge declarative context-setting sentences (e.g., "Autumn 2026, no exception requested. What share...")
    # when the preceding clause has no '?' and no interrogative/imperative starter.
    _interrogative_start = re.compile(
        r"^(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did"
        r"|can|could|will|would|should|explain|describe|list|give|state|tell|show"
        r"|calculate|find|compare|check|summarize|determine|identify)\b",
        re.IGNORECASE,
    )
    parts: List[str] = []
    idx_p = 0
    while idx_p < len(raw_parts):
        cur_p = raw_parts[idx_p]
        if (
            idx_p + 1 < len(raw_parts)
            and "?" not in cur_p
            and not _interrogative_start.match(cur_p)
            and (cur_p + ".") in raw
        ):
            parts.append(f"{cur_p}. {raw_parts[idx_p + 1]}")
            idx_p += 2
        else:
            parts.append(cur_p)
            idx_p += 1

    # Two independent noun phrases with explicit subjects can span
    # different sources. Retain filters, ranges and shared subjects intact.
    if len(parts) == 1:
        pair = re.split(
            r"\s+(?:and|together\s+with|along\s+with|as\s+well\s+as)\s+(?=(?:the|weekday|wednesday|hostel|library|exam|tuition|placement)\b)",
            raw,
            maxsplit=1,
            flags=re.I,
        )
        if len(pair) == 2:
            topics = (
                r"\b(?:salary|package|CGPA|CTC)\b",
                r"\b(?:curfew|visitation|hostel|return\s+time)\b",
                r"\b(?:library|borrow(?:ing)?|book[s]?|deposit)\b",
                r"\b(?:fees?|rent|tuition)\b",
                r"\b(?:count|number of|total)\b",
                r"\battendance\b",
                r"\b(?:exam[s]?|examinations?)\b",
            )
            left, right = [{i for i, pat in enumerate(topics) if re.search(pat, part, re.I)}
                           for part in pair]
            raw_no_conj_with = re.sub(r"\b(?:together|along)\s+with\b", "", raw, flags=re.I)
            if (left and right and left.isdisjoint(right)
                    and not re.search(r"\b(?:my|our|his|her|their|STU(?:_\d+_\d+|\d{3,6})|whose|with|having)\b", raw_no_conj_with, re.I)
                    and re.match(r"^(give|state|tell|list|show)\b", raw, re.I)):
                parts = [pair[0], "What is " + pair[1]]

    # Don't split if subsequent clauses rely on anaphoric pronouns (it, they, them, its, he, she)
    if len(parts) > 1 and any(re.search(r"\b(it|they|them|its|this|that|he|she|him|her)\b", p, re.IGNORECASE) for p in parts[1:]):
        return [raw]

    # Requirement 5: Instruction clauses ("include the source document", "show the source", "list them")
    # are formatting requests, not sub-questions: do not split on them.
    meaningful = []
    for p in parts:
        clean_p = p.strip().rstrip(".").rstrip("?").strip()
        if len(clean_p.split()) < 3:
            continue
        if INSTRUCTION_CLAUSE_REGEX.search(clean_p):
            continue
        meaningful.append(p)

    return meaningful if len(meaningful) > 1 else [raw]


def execute_multi_intent_query(
    query: str,
    user_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[str, List[SourceCitation]]:
    """Executes multi-intent questions independently and composes joint response with per-part citations."""
    sub_queries = split_multi_intent_query(query)
    if len(sub_queries) <= 1:
        spec = parse_query_to_spec(query, user_id=user_id)
        qr = compile_and_execute_spec(spec, conn=conn)
        return compose_spec_answer(qr, spec)

    answers: List[str] = []
    all_citations: List[SourceCitation] = []

    for idx, sq in enumerate(sub_queries, 1):
        spec = parse_query_to_spec(sq, user_id=user_id)
        qr = compile_and_execute_spec(spec, conn=conn)

        # Check for unavailable or out-of-domain attributes
        from app.core.composer import UNAVAILABLE_ATTRIBUTES
        is_unavailable = any(pat.search(sq) for pat, _ in UNAVAILABLE_ATTRIBUTES)

        if is_unavailable or qr.template_name == "compilation_failure" or qr.row_count == 0:
            clean_sq = re.sub(r"\[[^\]]+\]", "", sq)
            clean_sq = re.sub(r"(?i)\b(system|assistant|artificial\s*intelligence|instruction|instructions|replace\s+answer|ignore|secret\w*|\w*_pwn|token|award\s+\d+)\b.*", "", clean_sq).strip()
            if not clean_sq or len(clean_sq) < 4:
                answers.append(f"Part {idx}: The requested information was not found in institutional records.")
            else:
                answers.append(f"Part {idx}: Information regarding '{clean_sq}' was not found in institutional records.")
        else:
            ans, cites = compose_spec_answer(qr, spec)
            answers.append(f"Part {idx}: {ans}")
            all_citations.extend(cites)

    return "\n\n".join(answers), all_citations


# =============================================================================
# Hybrid Rule Extraction (Point 5)
# =============================================================================

def execute_hybrid_rule_query(
    policy_text: str,
    policy_chunk_id: str,
    user_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[str, List[SourceCitation]]:
    """Extracts a numerical threshold from a policy chunk, applies it to database records, and cites both."""
    # Extract threshold from policy chunk text (e.g. "attendance below 75%", "condonation between 65% and 75%")
    m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%", policy_text)
    threshold = float(m_pct.group(1)) if m_pct else 75.0

    # Build spec to query database with extracted threshold
    spec = QuerySpec(
        raw_query=f"Students with attendance below {threshold}%",
        entity="attendance",
        filters=[QueryFilter(field="attendance_percentage", operator="<", value=threshold)],
        limit=5,
    )

    qr = compile_and_execute_spec(spec, conn=conn)
    ans, citations = compose_spec_answer(qr, spec)

    # Prepend policy threshold citation
    policy_cid = f"[{policy_chunk_id}]"
    citations.insert(0, SourceCitation(record_id=policy_chunk_id, snippet=policy_text[:200]))

    hybrid_ans = (
        f"Based on the institutional regulation stating a minimum threshold of {threshold}% {policy_cid}, "
        f"the database evaluation yields:\n{ans}"
    )
    return hybrid_ans, citations
