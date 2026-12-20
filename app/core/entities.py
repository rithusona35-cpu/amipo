"""Institutional Entity Resolution Module (Step F1).

Resolves students, companies, roles, departments, skills, and subjects safely:
1. Resolution Order:
   - Exact ID (e.g. STU001, COMP001, CS301)
   - Exact Normalised Name (case-insensitive, whitespace trimmed)
   - Alias Table (config/aliases.yaml)
   - Fuzzy Match (rapidfuzz) with configured score threshold AND margin over second-best candidate.

2. Outcomes:
   - RESOLVED: State interpretation when fuzzy, e.g. "Interpreting 'Infosyss' as 'Infosys'"
   - AMBIGUOUS: List up to 5 candidates with IDs and ask which; use user_id to disambiguate when possible.
   - NOT_FOUND: Explicitly state no such entity exists in institutional data (never guess).

3. Safety Guarantees:
   - Near-duplicate entities (e.g. "TechNova Systems" vs "TechNova Labs") NEVER merge.
   - Tied or ambiguous candidates prompt for disambiguation rather than guessing.
"""

from dataclasses import dataclass, field
from enum import Enum
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

from rapidfuzz import fuzz
import yaml

from app.core.config import settings
from app.database.init_db import get_db_connection

logger = logging.getLogger(__name__)

BANNED_ENTITY_WORDS: Set[str] = {
    "how", "how many", "many", "what", "which", "who", "whom", "whose", "where", "when", "why",
    "the", "a", "an", "this", "that", "these", "those",
    "total", "overall", "entire", "whole", "count", "number", "sum", "average", "avg", "mean",
    "min", "max", "minimum", "maximum", "least", "most", "highest", "lowest", "fewest",
    "list", "names", "name", "show", "give", "tell", "provide", "display", "get", "details",
    "all", "any", "each", "every", "per", "by", "across", "available", "present", "there",
    "college", "university", "campus", "institution", "institutional",
    "department", "departments", "dept", "depts", "program", "programs", "branch", "branches",
    "course", "courses", "subject", "subjects", "student", "students", "faculty", "faculties",
    "teacher", "teachers", "professor", "professors", "member", "members", "staff",
    "record", "records", "data", "info", "information",
    "database", "databases", "system", "systems", "table", "tables", "schema", "schemas",
    "query", "queries", "server", "servers", "view", "views",
    "lab", "labs", "cyber", "security", "cluster", "gpu", "session", "sessions",
    "quota", "quotas", "clearance", "rfid", "badge", "library", "hostel", "curfew",
    "fine", "fines", "dues", "fee", "fees", "tuition", "caution", "deposit",
    "scholarship", "scholarships", "calendar", "working", "holiday", "holidays",
    "circular", "circulars", "document", "documents", "section", "clause", "amendment",
    "statutory", "exception", "exceptions", "waiver", "waivers", "founder", "founders",
    "sports", "day", "days", "semester", "semesters", "autumn", "spring", "summer",
    "supplementary", "malpractice", "hall", "warden", "room", "rooms", "book", "books",
    "reference", "reserve", "overnight", "penalty", "penalties", "protocol",
    "regulation", "regulations", "policy", "policies", "rule", "rules",
    "guideline", "guidelines", "advisory", "turnstile", "biometric", "booking",
    "exam", "exams", "revaluation", "placement",
    "tech", "mtech", "btech", "integrated", "science", "engineering",
}

CANONICAL_DEPARTMENTS: Dict[str, str] = {
    "computer science": "Computer Science",
    "cse": "Computer Science",
    "cs": "Computer Science",
    "information technology": "Information Technology",
    "it": "Information Technology",
    "mechanical": "Mechanical",
    "mech": "Mechanical",
    "mechanical engineering": "Mechanical",
    "electronics": "Electronics",
    "ece": "Electronics",
    "electronics and communication": "Electronics",
    "electronics and communication engineering": "Electronics",
    "electrical": "EEE",
    "eee": "EEE",
    "electrical and electronics": "EEE",
    "instrumentation": "EIE",
    "eie": "EIE",
    "electronics and instrumentation": "EIE",
    "biomedical": "BME",
    "bme": "BME",
    "biomedical engineering": "BME",
    "aero": "AERO",
    "aeronautical": "AERO",
    "aeronautical engineering": "AERO",
    "civil": "CIVIL",
    "civil engineering": "CIVIL",
    "robotics": "R&A",
    "r&a": "R&A",
    "robotics and automation": "R&A",
    "ai&ds": "AI&DS",
    "artificial intelligence": "AI&DS",
    "ai and data science": "AI&DS",
    "mtech cse": "MTECH CSE",
}


class ResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"


class EntityType(str, Enum):
    STUDENT = "student"
    COMPANY = "company"
    ROLE = "role"
    DEPARTMENT = "department"
    SKILL = "skill"
    SUBJECT = "subject"


@dataclass
class EntityCandidate:
    """A known canonical institutional entity."""
    entity_id: str
    canonical_name: str
    entity_type: EntityType
    score: float = 100.0
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ResolutionResult:
    """The outcome of attempting to resolve a raw text reference."""
    status: ResolutionStatus
    raw_query: str
    entity_type: EntityType
    resolved_candidate: Optional[EntityCandidate] = None
    candidates: List[EntityCandidate] = field(default_factory=list)
    is_fuzzy: bool = False
    interpretation_note: Optional[str] = None
    message: str = ""

    @property
    def canonical_id(self) -> Optional[str]:
        return self.resolved_candidate.entity_id if self.resolved_candidate else None

    @property
    def canonical_name(self) -> Optional[str]:
        return self.resolved_candidate.canonical_name if self.resolved_candidate else None


_RE_NORM_STRIP = re.compile(r"[^\w\s\-]")
_RE_NORM_WS = re.compile(r"\s+")


def _normalize_text_str(text: str) -> str:
    cleaned = _RE_NORM_STRIP.sub(" ", text.lower())
    return _RE_NORM_WS.sub(" ", cleaned).strip()


try:
    from functools import lru_cache
    _normalize_text_cached = lru_cache(maxsize=32768)(_normalize_text_str)
except Exception:
    _normalize_text_cached = _normalize_text_str


def normalize_text(text: str) -> str:
    """Normalizes text by lowercasing, stripping punctuation, and condensing whitespace."""
    if not text:
        return ""
    return _normalize_text_cached(str(text))


class EntityRegistry:
    """In-memory entity vocabulary loaded from database views and aliases."""

    def __init__(
        self,
        score_threshold: float = 82.0,
        margin_threshold: float = 8.0,
        aliases_path: Optional[Path] = None,
    ):
        self.score_threshold = score_threshold
        self.margin_threshold = margin_threshold
        self.aliases_path = aliases_path or (Path("config") / "aliases.yaml")

        # Type-partitioned indices
        # entity_type -> {normalized_id: EntityCandidate}
        self.id_indices: Dict[EntityType, Dict[str, EntityCandidate]] = {t: {} for t in EntityType}
        # entity_type -> {normalized_name: [EntityCandidate]} (supports homonyms)
        self.name_indices: Dict[EntityType, Dict[str, List[EntityCandidate]]] = {t: {} for t in EntityType}
        # entity_type -> [EntityCandidate]
        self.candidates_by_type: Dict[EntityType, List[EntityCandidate]] = {t: [] for t in EntityType}
        # O(1) deduplication set per entity type (avoids quadratic linear scan on 8k+ nominal roll rows)
        self._candidate_ids_by_type: Dict[EntityType, Set[str]] = {t: set() for t in EntityType}

        # Multi-role mapping: normalized company name -> list of role dicts
        self.company_roles: Dict[str, List[Dict[str, Any]]] = {}

        # User ID to linked student_id mapping for RBAC contextual disambiguation
        self.user_to_student_id: Dict[str, str] = {}

        # Raw aliases table
        self.aliases: Dict[str, Dict[str, str]] = {}

    def load_aliases(self) -> None:
        """Loads colloquial and abbreviation mappings from config/aliases.yaml."""
        p = self.aliases_path
        if not p.is_absolute():
            # Check project root
            cand = Path(__file__).resolve().parent.parent.parent / p
            if cand.exists():
                p = cand
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    self.aliases = yaml.safe_load(f) or {}
                logger.info("Loaded aliases from %s: %s categories", p, list(self.aliases.keys()))
            except Exception as exc:
                logger.warning("Could not read aliases file %s: %exc", p, exc)
                self.aliases = {}
        else:
            self.aliases = {}

        # Also merge domain abbreviations from config/abbreviations.yaml
        for cand_abbrev in [Path("config/abbreviations.yaml"), Path(__file__).resolve().parent.parent.parent / "config" / "abbreviations.yaml"]:
            if cand_abbrev.exists():
                try:
                    with open(cand_abbrev, "r", encoding="utf-8") as af:
                        ab_data = yaml.safe_load(af) or {}
                    raw_map = ab_data.get("abbreviations", ab_data)
                    if isinstance(raw_map, dict):
                        dept_aliases = self.aliases.setdefault("departments", {})
                        for ak, av in raw_map.items():
                            if av in ("Computer Science", "Information Technology", "Electronics", "Mechanical"):
                                dept_aliases[ak] = av
                                dept_aliases[ak.upper()] = av
                except Exception as a_exc:
                    logger.debug("Could not merge abbreviations into entity aliases: %s", a_exc)
                break

    def load_vocabulary(self, db_path: Optional[Path] = None) -> None:
        """Loads canonical entity vocabulary from canonical views or underlying tables."""
        self.load_aliases()

        # Clear existing indices
        for t in EntityType:
            self.id_indices[t].clear()
            self.name_indices[t].clear()
            self.candidates_by_type[t].clear()
            self._candidate_ids_by_type[t].clear()
        self.company_roles.clear()
        self.user_to_student_id.clear()

        # Connect to SQLite
        target_db = Path(db_path) if db_path else Path(settings.db_path)
        if not target_db.exists():
            logger.warning("Database path %s does not exist; empty entity vocabulary.", target_db)
            return

        conn = sqlite3.connect(str(target_db))
        conn.row_factory = sqlite3.Row

        try:
            # 1. Load users table (for user_id disambiguation)
            try:
                for row in conn.execute("SELECT user_id, student_id FROM users;"):
                    uid = str(row["user_id"]).strip().lower()
                    sid = str(row["student_id"]).strip().upper() if row["student_id"] else ""
                    if uid and sid:
                        self.user_to_student_id[uid] = sid
            except Exception as exc:
                logger.debug("Users table read warning: %s", exc)

            # 2. Load Students
            # Prefer v_students, fallback to students
            try:
                stu_rows = conn.execute("SELECT student_id, name, department, semester, cgpa, email FROM v_students;").fetchall()
            except Exception:
                stu_rows = conn.execute("SELECT student_id, name, department, semester, cgpa, email FROM students;").fetchall()

            for r in stu_rows:
                sid = str(r["student_id"]).strip().upper()
                name = str(r["name"]).strip()
                cand = EntityCandidate(
                    entity_id=sid,
                    canonical_name=name,
                    entity_type=EntityType.STUDENT,
                    details={
                        "department": r["department"],
                        "semester": r["semester"],
                        "cgpa": r["cgpa"],
                        "email": r["email"],
                    },
                )
                self._register_candidate(EntityType.STUDENT, cand)

            # 2b. Load Admitted Students (nominal roll)
            try:
                adm_rows = conn.execute("SELECT student_id, student_name, department FROM v_admitted_students;").fetchall()
                for r in adm_rows:
                    sid = str(r["student_id"]).strip().upper()
                    name = str(r["student_name"]).strip()
                    cand = EntityCandidate(
                        entity_id=sid,
                        canonical_name=name,
                        entity_type=EntityType.STUDENT,
                        details={
                            "department": r["department"],
                            "admitted": True,
                        },
                    )
                    self._register_candidate(EntityType.STUDENT, cand)
            except Exception as exc:
                logger.debug("v_admitted_students read warning: %s", exc)

            # 2b. Load Students from v_imported_nominal_roll if present
            try:
                inr_rows = conn.execute("SELECT student_id, student_name, department, year, cgpa FROM v_imported_nominal_roll;").fetchall()
                for r in inr_rows:
                    sid = str(r["student_id"]).strip().upper()
                    name = str(r["student_name"]).strip()
                    cand = EntityCandidate(
                        entity_id=sid,
                        canonical_name=name,
                        entity_type=EntityType.STUDENT,
                        details={
                            "department": r["department"],
                            "year": r["year"],
                            "cgpa": r["cgpa"],
                            "imported_nominal": True,
                        },
                    )
                    self._register_candidate(EntityType.STUDENT, cand)
            except Exception as exc:
                logger.debug("v_imported_nominal_roll read warning: %s", exc)

            # 3. Load Companies & Roles
            try:
                comp_rows = conn.execute("SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa FROM v_companies;").fetchall()
            except Exception:
                comp_rows = conn.execute("SELECT company_id, name, min_cgpa, eligible_departments, role, package_lpa FROM companies;").fetchall()

            for r in comp_rows:
                cid = str(r["company_id"]).strip().upper()
                name = str(r["name"]).strip()
                role_name = str(r["role"]).strip() if r["role"] else ""
                pkg = r["package_lpa"]
                min_cgpa = r["min_cgpa"]
                depts = r["eligible_departments"]

                comp_cand = EntityCandidate(
                    entity_id=cid,
                    canonical_name=name,
                    entity_type=EntityType.COMPANY,
                    details={
                        "role": role_name,
                        "package_lpa": pkg,
                        "min_cgpa": min_cgpa,
                        "eligible_departments": depts,
                    },
                )
                self._register_candidate(EntityType.COMPANY, comp_cand)

                # Track company roles
                norm_cname = normalize_text(name)
                role_dict = {
                    "company_id": cid,
                    "company_name": name,
                    "role": role_name,
                    "package_lpa": pkg,
                    "min_cgpa": min_cgpa,
                    "eligible_departments": depts,
                }
                if norm_cname not in self.company_roles:
                    self.company_roles[norm_cname] = []
                self.company_roles[norm_cname].append(role_dict)

                # Register role entity if present
                if role_name:
                    role_cand = EntityCandidate(
                        entity_id=f"{cid}_ROLE",
                        canonical_name=role_name,
                        entity_type=EntityType.ROLE,
                        details=role_dict,
                    )
                    self._register_candidate(EntityType.ROLE, role_cand)

            # 3b. Load Roles from v_company_criteria if present
            try:
                crit_roles = conn.execute("""
                    SELECT DISTINCT company_id, company_name, role 
                    FROM v_company_criteria 
                    WHERE role IS NOT NULL AND role != '';
                """).fetchall()
                for r in crit_roles:
                    cid = str(r["company_id"]).strip().upper()
                    cname = str(r["company_name"]).strip()
                    role_name = str(r["role"]).strip()
                    norm_cname = normalize_text(cname)
                    role_dict = {
                        "company_id": cid,
                        "company_name": cname,
                        "role": role_name,
                    }
                    if norm_cname not in self.company_roles:
                        self.company_roles[norm_cname] = []
                    if not any(x.get("role") == role_name for x in self.company_roles[norm_cname]):
                        self.company_roles[norm_cname].append(role_dict)

                    role_cand = EntityCandidate(
                        entity_id=f"{cid}_{normalize_text(role_name).upper().replace(' ', '_')}",
                        canonical_name=role_name,
                        entity_type=EntityType.ROLE,
                        details=role_dict,
                    )
                    self._register_candidate(EntityType.ROLE, role_cand)
            except Exception as exc:
                logger.debug("Criteria roles loading warning: %s", exc)

            # 4. Load Departments from canonical views
            try:
                try:
                    dept_rows = conn.execute("""
                        SELECT DISTINCT department FROM v_students WHERE department IS NOT NULL AND department != ''
                        UNION
                        SELECT DISTINCT department FROM v_admitted_students WHERE department IS NOT NULL AND department != ''
                        UNION
                        SELECT DISTINCT department FROM v_imported_nominal_roll WHERE department IS NOT NULL AND department != ''
                        UNION
                        SELECT DISTINCT department FROM v_schedules WHERE department IS NOT NULL AND department != '';
                    """).fetchall()
                except Exception:
                    try:
                        dept_rows = conn.execute("SELECT DISTINCT department FROM v_students WHERE department IS NOT NULL AND department != '';").fetchall()
                    except Exception:
                        dept_rows = conn.execute("SELECT DISTINCT department FROM students WHERE department IS NOT NULL AND department != '';").fetchall()
                for r in dept_rows:
                    dname = str(r[0]).strip()
                    if dname:
                        dept_cand = EntityCandidate(
                            entity_id=dname.upper()[:4],
                            canonical_name=dname,
                            entity_type=EntityType.DEPARTMENT,
                        )
                        self._register_candidate(EntityType.DEPARTMENT, dept_cand)
            except Exception as exc:
                logger.debug("Department loading warning: %s", exc)

            # 5. Load Skills from canonical views
            try:
                try:
                    skill_rows = conn.execute("""
                        SELECT DISTINCT skill FROM v_student_skills WHERE skill IS NOT NULL AND skill != ''
                        UNION
                        SELECT DISTINCT skill FROM v_skill_proficiency WHERE skill IS NOT NULL AND skill != '';
                    """).fetchall()
                except Exception:
                    try:
                        skill_rows = conn.execute("SELECT DISTINCT skill FROM v_student_skills WHERE skill IS NOT NULL AND skill != '';").fetchall()
                    except Exception:
                        skill_rows = conn.execute("SELECT DISTINCT skill FROM student_skills WHERE skill IS NOT NULL AND skill != '';").fetchall()
                seen_skills: Set[str] = set()
                for r in skill_rows:
                    sk = str(r[0]).strip()
                    if sk and sk.lower() not in seen_skills:
                        seen_skills.add(sk.lower())
                        sk_cand = EntityCandidate(
                            entity_id=sk.upper().replace(" ", "_"),
                            canonical_name=sk,
                            entity_type=EntityType.SKILL,
                        )
                        self._register_candidate(EntityType.SKILL, sk_cand)
            except Exception as exc:
                logger.debug("Skills loading warning: %s", exc)

            # 6. Load Subjects / Courses from canonical views
            try:
                try:
                    sched_rows = conn.execute("SELECT DISTINCT course_code, course_name, department FROM v_schedules WHERE course_code IS NOT NULL AND course_code != '';").fetchall()
                except Exception:
                    sched_rows = conn.execute("SELECT DISTINCT course_code, course_name, department FROM schedules WHERE course_code IS NOT NULL AND course_code != '';").fetchall()
                for r in sched_rows:
                    ccode = str(r["course_code"]).strip().upper()
                    cname = str(r["course_name"]).strip()
                    sub_cand = EntityCandidate(
                        entity_id=ccode,
                        canonical_name=f"{ccode} {cname}".strip(),
                        entity_type=EntityType.SUBJECT,
                        details={"course_code": ccode, "course_name": cname, "department": r["department"]},
                    )
                    self._register_candidate(EntityType.SUBJECT, sub_cand)
            except Exception as exc:
                logger.debug("Schedules loading warning: %s", exc)

        finally:
            conn.close()

        logger.info(
            "Entity vocabulary loaded: %d students, %d companies (%d multi-role), %d roles, %d departments, %d skills, %d subjects.",
            len(self.candidates_by_type[EntityType.STUDENT]),
            len(self.candidates_by_type[EntityType.COMPANY]),
            sum(1 for roles in self.company_roles.values() if len(roles) > 1),
            len(self.candidates_by_type[EntityType.ROLE]),
            len(self.candidates_by_type[EntityType.DEPARTMENT]),
            len(self.candidates_by_type[EntityType.SKILL]),
            len(self.candidates_by_type[EntityType.SUBJECT]),
        )

    def _register_candidate(self, entity_type: EntityType, candidate: EntityCandidate) -> None:
        """Registers a candidate in ID and name indices without merging distinct entities."""
        norm_id = normalize_text(candidate.entity_id)
        norm_name = normalize_text(candidate.canonical_name)

        if norm_id:
            self.id_indices[entity_type][norm_id] = candidate

        if norm_name:
            if norm_name not in self.name_indices[entity_type]:
                self.name_indices[entity_type][norm_name] = []
            # Check if this exact entity_id is already in the list
            if not any(c.entity_id == candidate.entity_id for c in self.name_indices[entity_type][norm_name]):
                self.name_indices[entity_type][norm_name].append(candidate)

        # Append to candidate pool in O(1) if unique by entity_id
        seen_ids = self._candidate_ids_by_type[entity_type]
        if candidate.entity_id not in seen_ids:
            seen_ids.add(candidate.entity_id)
            self.candidates_by_type[entity_type].append(candidate)

    def get_company_roles(self, company_name_or_id: str) -> List[Dict[str, Any]]:
        """Returns all role configurations associated with a company."""
        norm = normalize_text(company_name_or_id)
        if norm in self.company_roles:
            return self.company_roles[norm]

        # Check by company_id
        for cname, roles in self.company_roles.items():
            for r in roles:
                if normalize_text(r.get("company_id", "")) == norm:
                    return roles

        # Check fuzzy match against company names
        for cname, roles in self.company_roles.items():
            if fuzz.ratio(norm, cname) >= self.score_threshold:
                return roles

        return []

    def disambiguate_with_user_id(
        self,
        candidates: List[EntityCandidate],
        user_id: Optional[str],
    ) -> Optional[EntityCandidate]:
        """Uses caller user_id to disambiguate between multiple matching candidates when possible."""
        if not user_id:
            return None

        clean_uid = user_id.strip().lower()
        linked_sid = self.user_to_student_id.get(clean_uid, user_id.strip().upper())

        for c in candidates:
            if c.entity_id.upper() == linked_sid:
                return c
            # Also check if user_id contains the candidate's name or vice-versa
            cand_norm = normalize_text(c.canonical_name)
            if cand_norm and (cand_norm in clean_uid or clean_uid in cand_norm):
                return c

        return None

    def resolve(
        self,
        raw_text: str,
        entity_type: EntityType,
        user_id: Optional[str] = None,
        score_threshold: Optional[float] = None,
        margin_threshold: Optional[float] = None,
    ) -> ResolutionResult:
        """Resolves an entity reference using the strict 4-step precedence order:

        1. Exact ID match
        2. Exact Normalised Name match
        3. Alias Table (config/aliases.yaml) match
        4. Fuzzy Match (rapidfuzz) with score threshold AND margin over second-best candidate.
        """
        raw_clean = str(raw_text or "").strip()
        if not raw_clean:
            return ResolutionResult(
                status=ResolutionStatus.NOT_FOUND,
                raw_query=raw_clean,
                entity_type=entity_type,
                message=f"No {entity_type.value} specified in query.",
            )

        norm_query = normalize_text(raw_clean)
        if norm_query in BANNED_ENTITY_WORDS or all(w in BANNED_ENTITY_WORDS for w in norm_query.split()):
            return ResolutionResult(
                status=ResolutionStatus.NOT_FOUND,
                raw_query=raw_clean,
                entity_type=entity_type,
                message=f"'{raw_clean}' is a question/determiner keyword and cannot be an entity reference.",
            )

        thresh = score_threshold if score_threshold is not None else self.score_threshold
        margin = margin_threshold if margin_threshold is not None else self.margin_threshold

        id_map = self.id_indices.get(entity_type, {})
        name_map = self.name_indices.get(entity_type, {})
        all_cands = self.candidates_by_type.get(entity_type, [])

        # ---------------------------------------------------------------------
        # Step 1: Exact ID Match
        # ---------------------------------------------------------------------
        if norm_query in id_map:
            cand = id_map[norm_query]
            return ResolutionResult(
                status=ResolutionStatus.RESOLVED,
                raw_query=raw_clean,
                entity_type=entity_type,
                resolved_candidate=cand,
                is_fuzzy=False,
            )

        # Handle numeric/prefixed student IDs (e.g. "student 101" -> "STU101")
        if entity_type == EntityType.STUDENT:
            m_sid_num = re.match(r"^(?:student\s*#?|stu\s*#?)(\d+)$", norm_query)
            if m_sid_num:
                norm_sid_cand = f"stu{m_sid_num.group(1).zfill(3)}"
                if norm_sid_cand in id_map:
                    return ResolutionResult(
                        status=ResolutionStatus.RESOLVED,
                        raw_query=raw_clean,
                        entity_type=entity_type,
                        resolved_candidate=id_map[norm_sid_cand],
                        is_fuzzy=False,
                    )
                return ResolutionResult(
                    status=ResolutionStatus.NOT_FOUND,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    message=f"Student ID '{norm_sid_cand.upper()}' was not found in institutional records.",
                )
            if re.match(r"^stu(?:(?:_[a-z0-9]+)*_\d{3,6}|\d{3,6})$", norm_query):
                return ResolutionResult(
                    status=ResolutionStatus.NOT_FOUND,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    message=f"Student ID '{raw_clean.upper()}' was not found in institutional records.",
                )

        # ---------------------------------------------------------------------
        # Step 2: Exact Normalised Name Match
        # ---------------------------------------------------------------------
        entity_name_plural = "companies" if entity_type == EntityType.COMPANY else f"{entity_type.value}s"
        if norm_query in name_map:
            cands = name_map[norm_query]
            unique_names = {c.canonical_name.strip().lower() for c in cands}

            # If all candidates represent the exact same company name (e.g. multi-role company)
            if len(unique_names) == 1 and entity_type == EntityType.COMPANY:
                return ResolutionResult(
                    status=ResolutionStatus.RESOLVED,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    resolved_candidate=cands[0],
                    is_fuzzy=False,
                )

            if len(cands) == 1:
                return ResolutionResult(
                    status=ResolutionStatus.RESOLVED,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    resolved_candidate=cands[0],
                    is_fuzzy=False,
                )
            elif len(cands) > 1:
                # Multiple records share exact normalized name (e.g. two Rohan Vermas)
                if user_id:
                    disambiguated = self.disambiguate_with_user_id(cands, user_id)
                    if disambiguated:
                        return ResolutionResult(
                            status=ResolutionStatus.RESOLVED,
                            raw_query=raw_clean,
                            entity_type=entity_type,
                            resolved_candidate=disambiguated,
                            is_fuzzy=False,
                        )

                # Return AMBIGUOUS with list of up to 5 candidates
                listing = [f"{c.canonical_name} ({c.entity_id})" for c in cands[:5]]
                return ResolutionResult(
                    status=ResolutionStatus.AMBIGUOUS,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    candidates=cands[:5],
                    is_fuzzy=False,
                    message=f"Multiple {entity_name_plural} found matching '{raw_clean}': {', '.join(listing)}. Which one would you like to inquire about?",
                )

        # ---------------------------------------------------------------------
        # Step 3: Alias Table (config/aliases.yaml)
        # ---------------------------------------------------------------------
        cat_key = f"{entity_type.value}s" if entity_type != EntityType.COMPANY else "companies"
        alias_dict = self.aliases.get(cat_key, {})
        for alias_raw, target_canonical in alias_dict.items():
            if normalize_text(alias_raw) == norm_query:
                # Look up target canonical in name_map or id_map
                norm_target = normalize_text(target_canonical)
                if norm_target in name_map and len(name_map[norm_target]) == 1:
                    target_cand = name_map[norm_target][0]
                    return ResolutionResult(
                        status=ResolutionStatus.RESOLVED,
                        raw_query=raw_clean,
                        entity_type=entity_type,
                        resolved_candidate=target_cand,
                        is_fuzzy=True,
                        interpretation_note=f"Interpreting '{raw_clean}' as '{target_cand.canonical_name}'",
                    )
                elif norm_target in id_map:
                    target_cand = id_map[norm_target]
                    return ResolutionResult(
                        status=ResolutionStatus.RESOLVED,
                        raw_query=raw_clean,
                        entity_type=entity_type,
                        resolved_candidate=target_cand,
                        is_fuzzy=True,
                        interpretation_note=f"Interpreting '{raw_clean}' as '{target_cand.canonical_name}'",
                    )

        # Also check if query is a prefix/token match for duplicate first names (e.g. "Rohan")
        if entity_type == EntityType.STUDENT:
            prefix_matches: List[EntityCandidate] = []
            for c in all_cands:
                tokens = [t.lower() for t in c.canonical_name.split()]
                if norm_query in tokens or any(t.startswith(norm_query) for t in tokens):
                    if not any(pm.entity_id == c.entity_id for pm in prefix_matches):
                        prefix_matches.append(c)

            if len(prefix_matches) > 1:
                if user_id:
                    disambiguated = self.disambiguate_with_user_id(prefix_matches, user_id)
                    if disambiguated:
                        return ResolutionResult(
                            status=ResolutionStatus.RESOLVED,
                            raw_query=raw_clean,
                            entity_type=entity_type,
                            resolved_candidate=disambiguated,
                            is_fuzzy=False,
                        )
                listing = [f"{c.canonical_name} ({c.entity_id})" for c in prefix_matches[:5]]
                return ResolutionResult(
                    status=ResolutionStatus.AMBIGUOUS,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    candidates=prefix_matches[:5],
                    is_fuzzy=False,
                    message=f"Multiple {entity_type.value}s found matching '{raw_clean}': {', '.join(listing)}. Which one would you like to inquire about?",
                )
            elif len(prefix_matches) == 1:
                return ResolutionResult(
                    status=ResolutionStatus.RESOLVED,
                    raw_query=raw_clean,
                    entity_type=entity_type,
                    resolved_candidate=prefix_matches[0],
                    is_fuzzy=True,
                    interpretation_note=f"Interpreting '{raw_clean}' as '{prefix_matches[0].canonical_name}'",
                )

        # ---------------------------------------------------------------------
        # Step 4: Fuzzy Match (rapidfuzz) with threshold AND margin over 2nd best
        # ---------------------------------------------------------------------
        scored_candidates: List[Tuple[float, EntityCandidate]] = []

        # Check candidate names and aliases
        is_short_query = len(norm_query) <= 3
        for cand in all_cands:
            if is_short_query:
                tokens = cand.canonical_name.lower().split()
                if norm_query not in tokens:
                    continue
                best_s = 100.0
            else:
                # Compute fuzzy scores using memoized normalization
                cand_norm = normalize_text(cand.canonical_name)
                r_ratio = fuzz.ratio(norm_query, cand_norm)
                t_ratio = fuzz.token_sort_ratio(norm_query, cand_norm)
                w_ratio = fuzz.WRatio(norm_query, cand_norm)
                best_s = max(r_ratio, t_ratio, w_ratio)

            if best_s >= thresh:
                scored_candidates.append((best_s, cand))

        # Check alias keys as fuzzy targets too (e.g. typo of alias like "Infosyss" -> alias "Infosys" -> "Infosys")
        for alias_raw, target_canonical in alias_dict.items():
            alias_norm = normalize_text(alias_raw)
            best_s = max(fuzz.ratio(norm_query, alias_norm), fuzz.token_sort_ratio(norm_query, alias_norm))
            if best_s >= thresh:
                norm_target = normalize_text(target_canonical)
                target_cand = None
                if norm_target in name_map and name_map[norm_target]:
                    target_cand = name_map[norm_target][0]
                elif norm_target in id_map:
                    target_cand = id_map[norm_target]
                else:
                    # Synthetic candidate for valid external entities like Infosys
                    target_cand = EntityCandidate(
                        entity_id=f"SYN_{normalize_text(target_canonical).upper()}",
                        canonical_name=target_canonical,
                        entity_type=entity_type,
                    )

                if target_cand and not any(c[1].canonical_name == target_cand.canonical_name for c in scored_candidates):
                    scored_candidates.append((best_s, target_cand))

        # Sort by score descending
        scored_candidates.sort(key=lambda x: x[0], reverse=True)

        # If zero candidates meet threshold -> NOT_FOUND (never guess)
        if not scored_candidates:
            return ResolutionResult(
                status=ResolutionStatus.NOT_FOUND,
                raw_query=raw_clean,
                entity_type=entity_type,
                message=f"No {entity_type.value} found matching '{raw_clean}' in institutional records.",
            )

        best_score, best_cand = scored_candidates[0]

        # If only one candidate meets threshold -> RESOLVED
        if len(scored_candidates) == 1:
            return ResolutionResult(
                status=ResolutionStatus.RESOLVED,
                raw_query=raw_clean,
                entity_type=entity_type,
                resolved_candidate=best_cand,
                is_fuzzy=True,
                interpretation_note=f"Interpreting '{raw_clean}' as '{best_cand.canonical_name}'",
            )

        # Two or more candidates meet threshold -> check margin over second-best candidate
        second_score, second_cand = scored_candidates[1]
        score_diff = best_score - second_score

        if score_diff >= margin:
            # Clear winner exceeding margin threshold
            return ResolutionResult(
                status=ResolutionStatus.RESOLVED,
                raw_query=raw_clean,
                entity_type=entity_type,
                resolved_candidate=best_cand,
                is_fuzzy=True,
                interpretation_note=f"Interpreting '{raw_clean}' as '{best_cand.canonical_name}'",
            )
        else:
            # Margin is too narrow -> AMBIGUOUS (prevent merging near-duplicate entities)
            top_cands = [c for _, c in scored_candidates[:5]]

            if user_id:
                disambiguated = self.disambiguate_with_user_id(top_cands, user_id)
                if disambiguated:
                    return ResolutionResult(
                        status=ResolutionStatus.RESOLVED,
                        raw_query=raw_clean,
                        entity_type=entity_type,
                        resolved_candidate=disambiguated,
                        is_fuzzy=True,
                        interpretation_note=f"Interpreting '{raw_clean}' as '{disambiguated.canonical_name}'",
                    )

            listing = [f"{c.canonical_name} ({c.entity_id})" for c in top_cands]
            return ResolutionResult(
                status=ResolutionStatus.AMBIGUOUS,
                raw_query=raw_clean,
                entity_type=entity_type,
                candidates=top_cands,
                is_fuzzy=True,
                message=f"Multiple {entity_type.value}s found matching '{raw_clean}': {', '.join(listing)}. Which one would you like to inquire about?",
            )


# Global singleton instance
_GLOBAL_REGISTRY: Optional[EntityRegistry] = None
_CURRENT_DB_PATH: Optional[Path] = None


def get_entity_registry(db_path: Optional[Path] = None, force_reload: bool = False) -> EntityRegistry:
    """Returns the singleton EntityRegistry, loading it at startup, upon reindex, or when database path changes."""
    global _GLOBAL_REGISTRY, _CURRENT_DB_PATH
    target_db = Path(db_path) if db_path else Path(settings.db_path)
    if _GLOBAL_REGISTRY is None or force_reload or _CURRENT_DB_PATH != target_db:
        score_thresh = getattr(settings, "entity_score_threshold", 82.0)
        margin_thresh = getattr(settings, "entity_margin_threshold", 8.0)
        aliases_p = getattr(settings, "entity_aliases_path", Path("config/aliases.yaml"))

        registry = EntityRegistry(
            score_threshold=score_thresh,
            margin_threshold=margin_thresh,
            aliases_path=aliases_p,
        )
        registry.load_vocabulary(db_path=target_db)
        _GLOBAL_REGISTRY = registry
        _CURRENT_DB_PATH = target_db
    return _GLOBAL_REGISTRY


def reset_entity_registry() -> None:
    """Forces invalidation of the entity registry."""
    global _GLOBAL_REGISTRY, _CURRENT_DB_PATH
    _GLOBAL_REGISTRY = None
    _CURRENT_DB_PATH = None
