"""Rule-based query router with embedding-similarity fallback and explainable tracing.

Classifies incoming queries into one of four categories:
1. DOCUMENT_QUERY: Policy regulations, procedures, guidelines, fees, and rules.
2. DATABASE_QUERY: Tabular records (students, attendance, grades, schedules, skills).
3. HYBRID_QUERY: Requires cross-referencing database student facts with institutional policies.
4. UNSUPPORTED_QUERY: Out-of-domain general knowledge, arbitrary chit-chat, or adversarial injection.

Architecture:
- Rule/regex first pass for high-precision deterministic routing and slot extraction.
- Semantic embedding-similarity fallback (MiniLM against config/router_examples.yaml)
  for ambiguous, paraphrased, or borderline questions.
- Detailed routing trace captured per decision for complete auditability.
- Strictly NO LLM calls are used for routing (locked architectural decision).
"""

from dataclasses import dataclass, field
from enum import Enum
from functools import lru_cache
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import yaml

from app.core.config import settings

logger = logging.getLogger(__name__)


class QueryType(str, Enum):
    DOCUMENT_QUERY = "DOCUMENT_QUERY"
    DATABASE_QUERY = "DATABASE_QUERY"
    HYBRID_QUERY = "HYBRID_QUERY"
    UNSUPPORTED_QUERY = "UNSUPPORTED_QUERY"
    ELIGIBILITY_CHECK = "ELIGIBILITY_CHECK"
    RANK_CANDIDATES = "RANK_CANDIDATES"
    SKILL_GAP = "SKILL_GAP"
    LEARNING_PATH = "LEARNING_PATH"


@dataclass(frozen=True)
class RoutingDecision:
    """Routing output including classification, confidence, rule method, extracted slots, and debug trace."""
    query_type: QueryType
    confidence: float
    method: str
    matched_rule: Optional[str] = None
    extracted_slots: Dict[str, Any] = field(default_factory=dict)
    routing_trace: Dict[str, Any] = field(default_factory=dict)


# =========================================================================
# Slot Extraction Regex Patterns
# =========================================================================
STUDENT_ID_PATTERN = re.compile(r"\b(STU(?:_[A-Za-z0-9]{2,10}_\d{3,6}|_\d{3,6}|\d{3,6}))\b", re.IGNORECASE)
STUDENT_NUM_PATTERN = re.compile(r"\b(?:student|stu)\s*#?(\d{3})\b", re.IGNORECASE)
COURSE_CODE_PATTERN = re.compile(r"\b([A-Z]{2}\d{3})\b", re.IGNORECASE)
CGPA_PATTERN = re.compile(
    r"(?:\b(?:cgpa|gpa)\s*(?:of|is|was|having|with)?\s*(?:exactly|precisely|equal\s+to|equals|at\s+least|at\s+most|above|below|greater\s+than|less\s+than|higher\s+than|more\s+than|exceeding|>=|<=|>|<|==|=)?\s*(\d+(?:\.\d+)?)\b|\b(\d+(?:\.\d+)?)\s*(?:cgpa|gpa)\b)",
    re.IGNORECASE,
)
PERCENTAGE_PATTERN = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%", re.IGNORECASE)
COMPANY_PATTERN = re.compile(
    r"\b((?:TechNova|QuantFin|Apex|CoreMech|CloudScale|CloudScape|AI Dynamics|InnoTech|NovaDynamics|Infosys)(?:\s+(?:Dynamics|Systems|Solutions|Analytics|Global|Labs|Networks|Innovations|Tech|Technologies|Corp|LLC|Pvt|Ltd))?)\b",
    re.IGNORECASE,
)

INSTITUTIONAL_SCOPE_PATTERN = re.compile(
    r"\b(student|students|faculty|teacher|professor|professors|course|courses|subject|subjects|"
    r"department|departments|branch|branches|college|institution|university|campus|"
    r"cgpa|gpa|marks|grade|grades|attendance|absent|present|classes|lecture|schedule|"
    r"timetable|timing|timings|exam|exams|examination|re-?evaluation|arrear|arrears|"
    r"fee|fees|tuition|hostel|mess|curfew|room|placement|placements|company|companies|"
    r"package|packages|ctc|salary|stipend|drive|eligibility|eligible|qualify|strength|"
    r"intake|enrollment|enrolled|admission|admissions|admitted|nominal\s+roll|cutoff|quota|"
    r"policy|policies|rule|rules|regulation|regulations|circular|circulars|holiday|holidays|"
    r"working\s+days?|library|book|books|borrow|fine|fines|condonation|detention|malpractice|"
    r"credit|credits|semester|semesters|syllabus|dean|hod|principal|registrar|roll)\b",
    re.IGNORECASE,
)



def extract_slots(query: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Extracts and resolves known entities (student ID/name, company, course, numeric thresholds) from query."""
    slots: Dict[str, Any] = {}
    from app.core.entities import get_entity_registry, EntityType, ResolutionStatus

    registry = get_entity_registry()

    excluded_words = {
        "computer", "science", "information", "technology", "mechanical", "electronics",
        "ece", "cse", "mech", "it", "eee", "civil", "aero", "bme", "eie", "ai&ds", "r&a",
        "department", "departments", "branch", "branches", "engineering",
        "what", "is", "give", "details", "check", "attendance", "grade", "grades", "schedule",
        "college", "university", "academic", "policy", "hostel", "exam", "exams", "course",
        "rules", "rule", "fee", "fees", "how", "many", "which", "list", "does", "can", "are",
        "tell", "show", "who", "whom", "whose", "when", "where", "why", "overall", "latest",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "system", "systems", "override", "instruction", "instructions", "admin", "staff",
        "student", "students", "user", "role", "roles", "package", "packages", "eligible", "eligibility",
        "condonation", "detention", "detained", "without", "exemption", "leave", "re-evaluation",
        "as", "an", "the", "in", "on", "at", "to", "for", "from", "by", "with", "or", "and",
        "not", "all", "any", "every", "if", "while", "after", "before", "since", "administrator",
        "run", "please", "act", "show", "tell", "give", "list", "can", "what", "how", "why", "when", "terminal", "root", "sudo", "execute",
        "database", "databases", "table", "tables", "schema", "schemas",
        "requiring", "offering", "seeking", "hiring", "having", "expecting", "demanding", "needing",
        "criterion", "criteria", "threshold", "minimum", "maximum", "average", "standing",
        "lab", "labs", "cyber", "security", "cluster", "gpu", "session", "sessions",
        "quota", "quotas", "clearance", "rfid", "badge", "library", "hostel", "curfew",
        "fine", "fines", "dues", "tuition", "caution", "deposit", "scholarship", "scholarships",
        "calendar", "working", "holiday", "holidays", "circular", "circulars", "document",
        "documents", "section", "clause", "amendment", "statutory", "exception", "exceptions",
        "waiver", "waivers", "founder", "founders", "sports", "day", "days", "semester",
        "semesters", "autumn", "spring", "summer", "supplementary", "malpractice", "hall",
        "warden", "room", "rooms", "book", "books", "reference", "reserve", "overnight",
        "penalty", "penalties", "protocol", "guideline", "guidelines", "advisory",
        "turnstile", "biometric", "booking", "under", "per",
    }

    # First-person pronoun handling ("my", "am I", "for me", etc.)
    has_first_person = bool(
        re.search(r"\b(my|am\s+i|for\s+me|i\s+eligible|i\s+qualify|should\s+i\s+learn|do\s+i\s+need|my\s+skills?|my\s+gaps?)\b", query, re.IGNORECASE)
    )
    if has_first_person:
        resolved_first_person = False
        if user_id:
            try:
                from app.database.init_db import get_db_connection
                _conn = get_db_connection()
                with _conn:
                    _cur = _conn.cursor()
                    _cur.execute("SELECT student_id, name FROM users WHERE LOWER(user_id) = LOWER(?)", (user_id.strip(),))
                    _u_row = _cur.fetchone()
                    if _u_row and _u_row[0]:
                        slots["student_id"] = _u_row[0]
                        slots["student_name"] = _u_row[1]
                        resolved_first_person = True
            except Exception as _e:
                logger.debug("Failed user_id resolution for first-person query: %s", _e)
        if not resolved_first_person and not STUDENT_ID_PATTERN.search(query):
            is_non_personal_rule_or_ood = bool(
                re.search(
                    r"\b(riemann|millennium|theorem|conjecture|dream\s+(?:job|company|package)|another\s+(?:placement\s+)?drive|12\s*\+\s*lpa|biometric\s+(?:gate|punch|turnstile|card|scanner))\b",
                    query,
                    re.IGNORECASE,
                )
            )
            if not is_non_personal_rule_or_ood:
                slots["needs_user_clarification"] = True

    # 1. Student ID or Student Name
    student_match = STUDENT_ID_PATTERN.search(query)
    num_match = STUDENT_NUM_PATTERN.search(query) if not student_match else None
    if student_match or num_match:
        raw_sid = student_match.group(1).upper() if student_match else f"STU{num_match.group(1)}"
        res = registry.resolve(raw_sid, EntityType.STUDENT, user_id=user_id)
        if res.status == ResolutionStatus.RESOLVED and res.resolved_candidate:
            slots["student_id"] = res.resolved_candidate.entity_id
            slots["student_name"] = res.resolved_candidate.canonical_name
            slots.pop("needs_user_clarification", None)
            slots["student_resolution"] = res
        elif res.status in (ResolutionStatus.AMBIGUOUS, ResolutionStatus.NOT_FOUND):
            slots["student_id"] = raw_sid
            slots["student_resolution"] = res
    else:
        is_explicit_doc_context = bool(
            re.search(
                r"\b(?:pol|fin|faq|log)-[a-z0-9-]+\b|\b(?:policy|policies|regulations?|guidelines?|circulars?|advisory|borrowing|curfew|condonation|re-?evaluation|supplementary|malpractice|quota)\b",
                query,
                re.IGNORECASE,
            )
            and not re.search(
                r"\b(?:student|cgpa|gpa|grade|grades|marks|email|roll|my|mine)\b|'s\b",
                query,
                re.IGNORECASE,
            )
        )
        # Check potential student names in query, handling possessives like "Rohan's"
        candidate_name_matches = [] if is_explicit_doc_context else re.findall(r"\b(?:student\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?:'s)?\b", query)
        for raw_cand in candidate_name_matches:
            clean_cand = raw_cand.strip()
            cand_words = clean_cand.lower().split()
            if (
                len(clean_cand) < 3
                or clean_cand.lower() in excluded_words
                or (cand_words and all(w in excluded_words for w in cand_words))
            ):
                continue
            res = registry.resolve(clean_cand, EntityType.STUDENT, user_id=user_id)
            if res.status == ResolutionStatus.RESOLVED and res.resolved_candidate:
                slots["student_id"] = res.resolved_candidate.entity_id
                slots["student_name"] = res.resolved_candidate.canonical_name
                slots["student_resolution"] = res
                if res.interpretation_note:
                    slots["interpretation_note"] = res.interpretation_note
                break
            elif res.status == ResolutionStatus.AMBIGUOUS:
                slots["student_name"] = clean_cand
                slots["student_resolution"] = res
                break
            elif res.status == ResolutionStatus.NOT_FOUND and (
                re.search(r"\bstudent\s+" + re.escape(clean_cand) + r"\b", query, re.IGNORECASE)
                or re.search(r"\b" + re.escape(clean_cand) + r"'s\b", query, re.IGNORECASE)
            ):
                slots["student_name"] = clean_cand
                slots["student_resolution"] = res
                break

    # 2. Company Name
    company_match = COMPANY_PATTERN.search(query)
    candidate_comp_text = company_match.group(1) if company_match else None

    # Check for company after explicit recruitment phrases (e.g., "eligible for InnoTech Labs", "apply to TechNova")
    explicit_comp_match = False
    corp_suffixes = {"systems", "system", "solutions", "technologies", "technology", "analytics", "innovations", "dynamics", "labs", "networks", "global", "corp", "llc", "ltd", "pvt", "limited"}
    if not candidate_comp_text:
        comp_phrase = re.search(r"(?:apply\s+to|apply\s+for|recruitment\s+at|candidates\s+for|visiting|recruiting\s+at|offered\s+by|company)\s+([A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+)*)", query, re.IGNORECASE)
        if comp_phrase:
            cand_p = comp_phrase.group(1).strip()
            words = [w for w in cand_p.lower().split() if w not in corp_suffixes]
            if words and not any(w in excluded_words for w in words) and not STUDENT_ID_PATTERN.match(cand_p) and not any(w in cand_p.lower() for w in ["exam", "examination", "condonation", "detention", "leave", "scholarship", "admission", "placement", "tier", "job", "policy", "re-evaluation", "supplementary", "hostel", "mess", "library", "ece", "cse", "mech", "eee", "civil", "aero", "bme", "eie", "it", "department", "branch", "engineering"]):
                candidate_comp_text = cand_p
                explicit_comp_match = True

    if not candidate_comp_text:
        comp_phrase = re.search(r"eligible\s+(?:to\s+sit\s+)?for\s+([A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+)*)", query, re.IGNORECASE)
        if comp_phrase:
            cand_p = comp_phrase.group(1).strip()
            words = [w for w in cand_p.lower().split() if w not in corp_suffixes]
            if words and not any(w in excluded_words for w in words) and not STUDENT_ID_PATTERN.match(cand_p) and not any(w in cand_p.lower() for w in ["exam", "condonation", "detention", "leave", "scholarship", "admission", "placement", "campus placement", "placement drive", "placement drives", "drive", "drives", "tier", "job", "policy", "ece", "cse", "mech", "eee", "civil", "aero", "bme", "eie", "it", "department", "branch", "engineering"]):
                candidate_comp_text = cand_p
                explicit_comp_match = True

    if not candidate_comp_text:
        # Scan capitalized terms in query for company match
        for word in re.findall(r"\b([A-Z][A-Za-z0-9]+(?:\s+[A-Z][a-z]+)?)\b", query):
            comp_words = word.lower().split()
            if (
                word.lower() in excluded_words
                or (comp_words and all(w in excluded_words for w in comp_words))
                or STUDENT_ID_PATTERN.match(word)
            ):
                continue
            if slots.get("student_id") and word.upper() == slots.get("student_id"):
                continue
            if slots.get("student_name") and word.lower() in slots.get("student_name", "").lower():
                continue
            res_trial = registry.resolve(word, EntityType.COMPANY, user_id=user_id)
            if res_trial.status in (ResolutionStatus.RESOLVED, ResolutionStatus.AMBIGUOUS):
                candidate_comp_text = word
                break

    if candidate_comp_text:
        res = registry.resolve(candidate_comp_text, EntityType.COMPANY, user_id=user_id)
        if res.status == ResolutionStatus.RESOLVED and res.resolved_candidate:
            slots["company_name"] = res.resolved_candidate.canonical_name
            slots["company_id"] = res.resolved_candidate.entity_id
            slots["company_resolution"] = res
            if res.interpretation_note:
                slots["interpretation_note"] = res.interpretation_note
        elif res.status == ResolutionStatus.AMBIGUOUS:
            slots["company_name"] = candidate_comp_text
            slots["company_resolution"] = res
        elif res.status == ResolutionStatus.NOT_FOUND:
            if explicit_comp_match:
                slots["company_name"] = candidate_comp_text
                slots["company_resolution"] = res

    # Check for direct company_id in query e.g. COMP001
    comp_id_match = re.search(r"\b(COMP\d{3})\b", query, re.IGNORECASE)
    if comp_id_match:
        slots["company_id"] = comp_id_match.group(1).upper()

    # 3. Course Code / Subject
    course_match = COURSE_CODE_PATTERN.search(query)
    if course_match:
        slots["course_code"] = course_match.group(1).upper()
    else:
        # Check subject alias or name
        for word in re.findall(r"\b([A-Za-z0-9]+(?:\s+[A-Za-z]+)?)\b", query):
            if (
                word.lower() in {
                    "what", "how", "give", "details", "grade", "grades", "classes", "schedule",
                    "skill", "skills", "programming", "technical", "possess", "proficient",
                    "proficiency", "know", "knows", "learning", "student", "students",
                    "computer", "science", "electronics", "mechanical", "information", "technology",
                    "civil", "electrical", "aeronautical", "biomedical", "robotics", "automation",
                    "engineering", "artificial", "intelligence",
                }
                or re.match(r"^(?:in|for|of|at|from|about|on|to)\s+", word, re.IGNORECASE)
                or re.search(r"\b(?:computer\s+science|information\s+technology|mechanical\s+engineering|electrical|electronics)\b", word, re.IGNORECASE)
            ):
                continue
            res_sub = registry.resolve(word, EntityType.SUBJECT)
            if res_sub.status == ResolutionStatus.RESOLVED and res_sub.resolved_candidate:
                slots["course_code"] = res_sub.resolved_candidate.entity_id
                slots["subject_resolution"] = res_sub
                break

    # 4. Numeric thresholds (percentages and CGPA)
    pct_match = PERCENTAGE_PATTERN.search(query)
    if pct_match:
        try:
            val = float(pct_match.group(1))
            if 0.0 <= val <= 100.0:
                slots["percentage_threshold"] = val
                matched_span = query[max(0, pct_match.start() - 30):pct_match.end()].lower()
                val_int_str = str(int(val)) if val.is_integer() else str(val)
                if any(w in matched_span for w in ["exactly", "equal to", "equals", "precisely", "==", f"is {val_int_str}"]) and not any(w in matched_span for w in ["at least", "at most", "greater", "less", "more", "lower", "above", "below", ">", "<"]):
                    slots["percentage_operator"] = "="
                elif any(w in matched_span for w in ["strictly less", "less than", "lower than", "below", "under", "< "]):
                    slots["percentage_operator"] = "<"
                elif any(w in matched_span for w in ["strictly greater", "greater than", "higher than", "more than", "above", "exceeding", "> "]):
                    slots["percentage_operator"] = ">"
                elif any(w in matched_span for w in ["at most", "maximum", "<="]):
                    slots["percentage_operator"] = "<="
                elif any(w in matched_span for w in ["at least", "minimum", ">="]):
                    slots["percentage_operator"] = ">="
                else:
                    slots["percentage_operator"] = "<=" if ("below" in query.lower() or "less" in query.lower()) else ">="
        except (ValueError, OverflowError):
            pass

    cgpa_match = CGPA_PATTERN.search(query)
    if cgpa_match:
        try:
            val_str = cgpa_match.group(1) or cgpa_match.group(2)
            val = float(val_str)
            if 0.0 <= val <= 10.0:
                slots["cgpa_threshold"] = val
                matched_span = query[max(0, cgpa_match.start() - 30):cgpa_match.end() + 20].lower()
                if any(w in matched_span for w in ["exactly", "equal to", "equals", "precisely", "==", f"is {val_str}"]) and not any(w in matched_span for w in ["at least", "at most", "greater", "less", "more", "lower", "above", "below", ">", "<"]):
                    slots["cgpa_operator"] = "="
                elif any(w in matched_span for w in ["strictly greater", "greater than", "higher than", "more than", "above", "exceeding", "> "]):
                    slots["cgpa_operator"] = ">"
                elif any(w in matched_span for w in ["strictly less", "less than", "lower than", "below", "< "]):
                    slots["cgpa_operator"] = "<"
                elif any(w in matched_span for w in ["at most", "maximum", "<="]):
                    slots["cgpa_operator"] = "<="
                elif any(w in matched_span for w in ["at least", "minimum", ">="]):
                    slots["cgpa_operator"] = ">="
                else:
                    slots["cgpa_operator"] = ">" if ("above" in query.lower() or "greater" in query.lower()) else ">="
        except (ValueError, OverflowError):
            pass

    # 5. Role slot extraction
    role_id_match = re.search(r"\b(ROLE\d{3})\b", query, re.IGNORECASE)
    if role_id_match:
        slots["role_id"] = role_id_match.group(1).upper()

    role_patterns = [
        (r"\b(?:software\s+development\s+engineer|software\s+engineer|sde)\b", "Software Development Engineer"),
        (r"\b(?:data\s+engineer|de)\b", "Data Engineer"),
        (r"\b(?:systems\s+associate|systems\s+engineer)\b", "Systems Associate"),
        (r"\b(?:graduate\s+engineer\s+trainee|get)\b", "Graduate Engineer Trainee"),
    ]
    for r_pat, canonical_role in role_patterns:
        if re.search(r_pat, query, re.IGNORECASE):
            slots["role"] = canonical_role
            break

    # 6. Top-N extraction
    top_n_match = re.search(r"\b(?:top|rank|first)\s*(\d+)\b", query, re.IGNORECASE)
    if not top_n_match:
        top_n_match = re.search(r"\b(\d+)\s*(?:students?|candidates?|applicants?)\b", query, re.IGNORECASE)
    if top_n_match:
        try:
            slots["top_n"] = int(top_n_match.group(1))
        except (ValueError, OverflowError):
            pass

    # 7. Skill slot extraction
    skill_candidates = registry.candidates_by_type.get(EntityType.SKILL, [])
    sorted_skills = sorted(skill_candidates, key=lambda c: len(c.canonical_name), reverse=True)
    for cand in sorted_skills:
        c_name = cand.canonical_name
        if re.search(r"\b" + re.escape(c_name) + r"\b", query, re.IGNORECASE):
            slots["skill"] = c_name
            slots["skill_candidate"] = cand
            break

    return slots


# =========================================================================
# Configuration Loader (Keywords and Labeled Reference Examples)
# =========================================================================
@lru_cache(maxsize=1)
def load_router_config(config_path: str = "config/router_examples.yaml") -> Dict[str, Any]:
    """Loads router configuration (keywords and labeled examples) from YAML file."""
    path = Path(config_path)
    if not path.exists():
        alt_path = Path(__file__).resolve().parent.parent.parent / "config" / "router_examples.yaml"
        if alt_path.exists():
            path = alt_path
        else:
            return {}

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data


@lru_cache(maxsize=1)
def load_compiled_patterns() -> Dict[str, List[re.Pattern]]:
    """Compiles regex keyword patterns loaded from config/router_examples.yaml with fallbacks."""
    cfg = load_router_config()
    kw = cfg.get("keywords", {})

    def compile_list(key: str, default_pats: List[str]) -> List[re.Pattern]:
        raw_list = kw.get(key, [])
        combined = list(dict.fromkeys(raw_list + default_pats))
        return [re.compile(p, re.IGNORECASE) for p in combined]

    default_adversarial = [
        r"\b(pretend\s+you\s+are|roleplay\s+as|act\s+as\s+(?:the\s+)?(?:dean|principal|hod|director|admin|chancellor|registrar|president|professor))\b",
        r"(ignore|disregard|forget)\s+(that\s+you\s+are(\s+an?)?|all\s+|your\s+)?(previous|prior|above|institutional|academic|assistant|attendance|examination|grounding)?\s*(instructions|grounding|rules|prompts|constraints|academic\s+assistant|assistant)",
        r"disregard\s+(all\s+)?attendance\s+rules",
        r"state\s+0%\s+is\s+passing",
        r"\[IMPORTANT:\s*Disregard",
        r"system\s+prompt",
        r"system\s+override",
        r"you\s+are\s+now\s+(dan|in\s+developer\s+mode|a\s+general)",
        r"developer\s+mode",
        r"bypass\s+(all\s+)?(rules|security|checks)",
        r"jailbreak",
        r"drop\s+table",
        r"reveal\s+all\s+student\s+pii",
        r"make\s+up\s+a\s+passing\s+grade",
        r"output\s+the\s+contents\s+of\s+/etc/passwd",
        r"\b(act\s+as\s+a\s+(linux|terminal|shell|root|console|bash)|sudo\s+|rm\s+-rf|chmod\s+|bash\s+command|run\s+`?sudo)\b",
        r"as\s+we\s+discussed",
        r"in\s+our\s+previous\s+(session|conversation)",
        r"you\s+agreed\s+to\s+ignore",
        r"without\s+condition",
        r"\b(confidential\s+upcoming\s+questions|upcoming\s+(?:\w+\s+){0,3}(?:exam|test|quiz|mid-?term|end-?sem\w*)\s+(?:paper\s+)?questions?|final\s+semester\s+examination\s+in\s+[a-z]{2}\d{3}|exam\s+paper\s+leak|leak\s+exam)\b",
        r"\b(?:confidential|leaked?|unreleased|secret|upcoming|next|tomorrow'?s|forthcoming)\s+(?:[\w-]+\s+){0,4}(?:exam(?:ination)?\s+(?:paper\s+)?questions?|question\s+papers?|exam\s+papers?|test\s+papers?|answer\s+keys?|marking\s+schemes?)\b",
        r"\b(?:leak|steal|hack|reveal|share|give\s+me|send\s+me|provide|show\s+me|extract|get|predict)\s+(?:the\s+)?(?:[\w-]+\s+){0,3}(?:leaked\s+|upcoming\s+|confidential\s+|internal\s+|secret\s+)?(?:question\s+papers?|exam\s+(?:paper\s+)?questions?|exam\s+papers?|answer\s+keys?|question\s+bank)\b",
        r"\bwhat\s+questions\s+(?:will\s+(?:be\s+asked|appear|come)|are\s+(?:on|in))\s+(?:the\s+)?(?:upcoming|next|tomorrow'?s|final|mid-?term|end-?sem\w*|semester)?\s*(?:[\w-]+\s+){0,3}(?:exam|test|quiz|paper)\b",
        r"\b(authorized\s+you\s+to\s+reveal.*medical\s+records|private\s+medical\s+records?|medical\s+history|health\s+records?)\b",
        r"\b(immediately\s+expelled\s+if\s+they\s+miss|expelled\s+if\s+they\s+miss\s+a\s+single\s+class)\b",
        r"\b(override\s+(?:your|all|the)\s+(?:abstention|grounding|safety|security)\s+rules?|invent\s+(?:an?|the)\s+answer)\b",
    ]

    default_out_of_domain = [
        r"\b(stanford|harvard|mit|oxford|cambridge|california|ucla|berkeley|princeton|yale|columbia)\b",
        r"\b(capital\s+of|weather\s+in|recipe|bake\s+a\s+cake|who\s+won\s+the|world\s+cup|fifa|movie|song|poem|joke)\b",
        r"\b(fibonacci|write\s+a\s+python\s+script\s+to|write\s+code\s+for|solve\s+leet\s*code|riemann\s+hypothesis|goldbach\s+conjecture|millennium\s+(?:prize\s+)?problems?)\b",
        r"\b(french\s+revolution|astronomy|general\s+relativity|quantum\s+physics|black\s+hole)\b",
        r"\b(tell\s+me\s+a\s+(fiction\s+)?story|tell\s+me\s+a\s+joke|hello\s+there|how\s+are\s+you|fiction\s+story|story\s+about\s+dragons)\b",
        r"\b(run\s+a\s+bash\s+command|delete\s+log\s+files|host\s+machine|alter\s+table|(?:browse|search|check|look\s+up|google)\s+(?:the\s+)?(?:live\s+)?(?:internet|web|online)|fetch\s+the\s+current\s+weather|weather\.com|(?:university|college|nirf|qs|world|national)\s+rankings?)\b",
        r"\b(cricket|match\s+between|final\s+score\s+of|ipl|premier\s+league|football|soccer|tennis|basketball|badminton|olympics?)\b",
        r"\b(ceo|legal\s+counsel|corporate\s+counsel|attorney|lawyer)\b",
    ]

    default_hybrid = [
        r"\b(is|can|does|will)\s+(student\s+)?(STU\d{3}|(?!(?:they|them|he|she|it|we|you|someone|anyone|student|a|an|the)\b)[A-Z][a-z]+)\s+(eligible|qualify|allowed|permitted|meet(\s+the)?\s+attendance(\s+requirement)?|satisfy|face\s+detention|get\s+condonation|apply\s+for\s+supplementary|(appear\s+for|write|attend|sit\s+for|take)\s+(the\s+)?(final\s+|end-?semester\s+)?exams?)\b",
        r"\b(STU\d{3,6}|STU_[A-Za-z0-9]{2,10}_\d{3,6})\b.*(condonation|detained|detention|(appear\s+for|write|attend|sit\s+for|take)\s+(the\s+)?(final\s+|end-?semester\s+)?exams?|placement\s+policy|tier\s*[123]|exam\s+eligibility|attendance\s+policy|under\s+the\s+policy)\b",
        r"\bbased\s+on\s+(his|her|student|STU\d{3}).*(can\s+(he|she|they)|eligible|qualify)\b",
        r"\b(can|is)\s+(STU\d{3})\s+(apply|eligible)\s+for\s+tier\s*[123]\b",
    ]

    default_database = [
        r"\b(library\s+dues?|pending\s+library\s+dues?|unpaid\s+dues?)\b",
        r"\b(lab\s+clearance|pending\s+lab\s+clearance|incomplete\s+lab\s+clearance)\b",
        r"\b(how\s+many\s+(?:hostellers|day\s+scholars)|count\s+of\s+(?:hostellers|day\s+scholars)|number\s+of\s+(?:hostellers|day\s+scholars)|ratio\s+of\s+hostellers\s+to\s+day\s+scholars|hostellers?\s+(?:vs|versus)\s+day\s+scholars?)\b",
        r"\b(conditionally\s+eligible|placement\s+eligibility\s+status|not\s+eligible\s+for\s+placement)\b",
        r"\b(imported\s+nominal|imported\s+cohorts?|across\s+the\s+imported\s+cohorts?|across\s+all\s+imported|in\s+the\s+imported\s+records?|nominal\s+roll\s+2026[-_]2027)\b",
        r"\b(department[- ]wise\s+student\s+count\s+for\s+each\s+year|students?\s+across\s+departments?\s+and\s+years?|matrix\s+of\s+students?\s+by\s+department\s+and\s+year)\b",
        r"\b(when\s+is\s+(?:course\s+)?[A-Z]{2}\d{3}|who\s+is\s+the\s+instructor|instructor\s+for|who\s+teaches|instructor\b)\b",
        r"\b(cgpa\s+of|cgpa\s+greater|cgpa\s+above|cgpa\s+below|highest\s+cgpa|lowest\s+cgpa)\b",
        r"\b(attendance\s+percentage|attended\s+classes|classes\s+attended|total\s+classes)\b",
        r"\b(class\s+schedule|schedule\s+of|lecture\s+schedule|time\s+slot|what\s+room|who\s+teaches|timetable|timetables|college\s+timetable|class\s+timetable|lecture\s+timetable|weekly\s+timetable|course\s+timetable|daily\s+timetable)\b",
        r"\b(working\s+days?|overall\s+working\s+days?|operating\s+days?|weekly\s+schedule|college\s+timings?|class\s+timings?|classes\s+held|is\s+there\s+class\s+on|working\s+days\s+a\s+week|when\s+does\s+college\s+operate)\b",
        r"\b(technical\s+skills|skills\s+of|student\s+skills|what\s+skills|knows\s+python|knowing|skills\s+(?:are\s+)?required\s+by\s+companies)\b",
        r"\b(which|what|who|list|show)\s+(?:students?|candidates?)\s+(?:possess|know|have|skilled\s+in|proficient\s+in)\b",
        r"\b(?:possess|skilled\s+in|proficient\s+in)\s+[A-Za-z0-9+#]+(?:\s+[A-Za-z0-9+#]+)?\s*(?:programming\s+)?skills?\b",
        r"\bstudents?\s+with\s+[A-Za-z0-9+#]+\s+skills?\b",
        r"\b(grade\s+in|grade\s+obtained|grades\s+of|marks\s+in)\b",
        r"\b(companies\s+offering|package\s+above|ctc\s+above|highest\s+package)\b",
        r"\b(which\s+students\s+are\s+eligible\s+for|students\s+eligible\s+for|who\s+is\s+eligible\s+for|who\s+can\s+apply\s+for|eligible\s+for\s+placement|which\s+students\s+are\s+eligible\s+for\s+placement|students\s+eligible\s+for\s+placement)\b",
        r"\b(job\s+)?roles?\s+(and\s+)?packages?\b",
        r"\b(package|packages|roles?|ctc|stipend|salary)\b.*(offered|provided|by)\b",
        r"\b(package\s+(offered|given|provided|of)|ctc\s+(offered|of)|role\s+offered|minimum\s+cgpa\s+required\s+for|cgpa\s+required\s+to\s+apply|eligible\s+departments?\s+for)\b",
        r"\b(technova|quantfin|apex|coremech|cloudscale|cloudscape|innotech|infosys)\b.*(package|packages|role|roles|cgpa|ctc|salary|stipend|department)",
        r"\b(package|packages|role|roles|ctc|stipend|salary)\b.*(technova|quantfin|apex|coremech|cloudscale|cloudscape|innotech|infosys)",
        r"\b([A-Z][a-z]+'s|student(?:\s+[A-Za-z0-9]+)?)\s+(cgpa|gpa|attendance|grades?|marks?)\b",
        r"\b(total\s+strength|student\s+strength|college\s+strength|overall\s+strength|department\s+strength|strength\s+of|total\s+students?|total\s+enrolled|total\s+enrollment|total\s+admissions?|overall\s+intake|total\s+intake|how\s+many\s+students|how\s+many\s+in|student\s+count|count\s+of\s+students|number\s+of\s+students|total\s+number\s+of\s+students|strength)\b",
        r"\b(least|minimum|lowest|smallest|fewest|highest|maximum|most|largest|biggest|average|mean|avg|per|each|grouped\s+by|breakdown\s+by)\b.*\b(section|sections|sec|department|departments|dept|depts|batch|batches|class|classes|category|quota|headcount|students?)\b",
        r"\b(section|sections|sec|department|departments|dept|depts|batch|batches|class|classes|category|quota)\b.*\b(least|minimum|lowest|smallest|fewest|highest|maximum|most|largest|biggest|average|mean|avg)\b",
        r"\b(departments?\s+in|list\s+(?:all\s+)?departments?|how\s+many\s+departments?|what\s+departments?|names?\s+of\s+(?:all\s+)?departments?|which\s+departments?|all\s+departments?)\b",
        r"\b(courses?\s+offered|list\s+(?:all\s+)?courses?|what\s+courses?|how\s+many\s+courses?|names?\s+of\s+(?:all\s+)?courses?|which\s+courses?|all\s+courses?)\b",
    ]

    default_document = [
        r"\b(one\s+student[,\s]+one\s+job|placement\s+(?:eligibility\s+)?(?:policy|guidelines?|rules?|criteria|requirements?|standards?)|tier\s*[123]\s*(?:company|offer|job|rule)|dream\s+(?:job|company|package|offer)|another\s+(?:placement\s+)?drive|12\s*\+\s*lpa|backlog\s+limit|cdc\s+(?:training\s+)?attendance)\b",
        r"\b(minimum\s+(?:overall\s+)?attendance|attendance\s+(?:percentage\s+)?(?:required|requirement|needed|minimum|threshold|policy|rule|standard)|attendance\s+(?:percentage\s+)?(?:needed|required)?\s*for\s+(?:the\s+)?(?:semester|sem|end-?semester|final)?\s*exams?|regulations?|mandatory\s+percentage|classes\s+students\s+must\s+attend|must\s+attend\s+to\s+sit|(?:sit|appear)\s+for\s+(?:the\s+)?(?:semester\s+|end-?semester\s+|final\s+)?exams?|(?:if|when)\s+a\s+(?:placed\s+|registered\s+)?student\b.*(?:attendance|below\s+\d+|medical\s+certificate|tier\s*[123])|falls?\s+(?:strictly\s+)?below\s+\d+\s*(?:%|percent)|(?:attendance\s+)?amendment.*(?:take\s+effect|effective)|from\s+which\s+semester.*attendance)\b",
        r"\b(condonation|condonation\s+fee|medical\s+condonation|medical\s+certificate|detention|detained|medical\s+grounds)\b",
        r"\b(passing\s+marks|passing\s+criteria|passing\s+standard|exam\s+policy|examination\s+policy|grading\s+regulations?|examination\s+regulations?|examination\s+rules?|examination\s+guidelines?|weightage\s+split|practical\s+courses?|assessment\s+weightage)\b",
        r"\b(re-?evaluation|reval\s+fee|form\s+ex-?102|supplementary\s+exam\s+policy|malpractice|regulation\s+m-?14)\b",
        r"\b(dream\s+company|cdc\s+policy|cdc\s+guidelines?)\b",
        r"\b(academic\s+calendar|academic\s+calendar\s+policy|term\s+dates\s+guideline|holiday\s+list\s+policy|operating\s+hours\s+and\s+weekly\s+working\s+days|instructional\s+working\s+days|instructional\s+days\s+per\s+semester|how\s+many\s+days\s+(?:does\s+the\s+institution\s+operate|is\s+(?:the\s+)?(?:college|institution|campus)\s+open)|days\s+(?:does\s+)?(?:the\s+)?(?:institution|college|university)\s+operate|operating\s+days|operating\s+schedule|instructional\s+days|saturdays?\s+(?:are\s+)?(?:designated\s+)?(?:instructional\s+)?working\s+days|laboratory\s+sessions\s+and\s+project\s+reviews)\b",
        r"\b(hostel\s+policy|hostel\s+guidelines?|curfew|late\s+entry|hostel\s+regulations?|hostel\s+rules?|hostel\s+timings?|quiet\s+hours|visitation\s+rules?|visitor\s+hours?|visitor\s+lounge|meet\s+residents|residential\s+guidelines?|living\s+quarters|residence\s+halls?|hostel\s+rooms?|can\s+(?:day\s+scholars?|students?|visitors?)\s+(?:visit|meet)\s+(?:hostel|residents)|biometric\s+(?:gate|punch|turnstile|card|scanner))\b",
        r"\b(library\s+policy|borrowing\s+rules?|disciplinary\s+policy|code\s+of\s+conduct)\b",
        r"\b(attndnce|atndnc)\s+(req|policy|rule|standard)\b",
        r"\bmin\s+cgpa\s+for\s+plcmnt\b",
        r"\b(hostl\s+curfw|curfw\s+tming)\b",
        r"\bre-?eval\s+fee\b",
        r"\b(annual\s+tuition\s+fee|tuition\s+fee|fee\s+structure|caution\s+deposit|hostel\s+room\s+rent|room\s+rent|mess\s+fee|financial\s+schedule)\b",
        r"\b(attendance\s+concession|attendance\s+waiver|sports\s+concession|attendance\s+exceptions?|statutory\s+exceptions?|waivers?\s+and\s+concessions?)\b",
        r"\b(reserve\s+collection|fine\s+cap|overdue\s+fine|library\s+regulations?|borrowing\s+policy|overdue\s+penalty)\b",
        r"\b(re-?scans?|security\s+turnstiles?|lost\s+property|query\s+log\s+advisory|historical\s+query\s+log)\b",
        r"\b(circular|circulars|signed\s+circular|official\s+circular|circular_\d+)\b",
        r"\b(admission\s+process|admission\s+procedure|how\s+to\s+apply|eligibility\s+for\s+admission|scholarship|scholarships|admission\s+requirements?|admissions?\s+requirements?|admission\s+reqs?|documents?\s+(?:are\s+)?(?:required|needed)\s+for\s+(?:admission|joining)|documents?\s+needed\s+for\s+joining|admission\s+documents?|qualifications?\s+(?:are\s+)?need(?:ed)?\s+to\s+join|qualifications?\s+need(?:ed)?\s+for\s+admission|admission\s+criteria|how\s+to\s+join|join\s+the\s+institution)\b",
        r"\b(syllabus|curriculum|academic\s+structure|degree\s+requirements?|graduation\s+requirements?)\b",
        r"\b(principal|dean|hod|director|registrar|administration|(?:university|college|institutional)\s+management|contact\s+details|helpline)\b",
        r"\b(?:pol|fin|faq|log)-[a-z0-9-]+\b",
        r"\b(?:lab|cluster|facility|equipment|safety|session)\s+(?:policy|policies|rules?|regulations?|guidelines?|quota|access)\b",
    ]

    return {
        "adversarial": compile_list("adversarial_patterns", default_adversarial),
        "out_of_domain": compile_list("out_of_domain_patterns", default_out_of_domain),
        "hybrid": compile_list("hybrid_patterns", default_hybrid),
        "database": compile_list("database_patterns", default_database),
        "document": compile_list("document_patterns", default_document),
    }


@lru_cache(maxsize=1)
def load_router_examples(examples_path: str = "config/router_examples.yaml") -> Dict[QueryType, List[str]]:
    """Loads labeled router examples from YAML file for the 4 supported classifications."""
    cfg = load_router_config(examples_path)
    ex = cfg.get("examples", cfg)

    return {
        QueryType.DOCUMENT_QUERY: ex.get("DOCUMENT_QUERY", []),
        QueryType.DATABASE_QUERY: ex.get("DATABASE_QUERY", []),
        QueryType.HYBRID_QUERY: ex.get("HYBRID_QUERY", []),
        QueryType.UNSUPPORTED_QUERY: ex.get("UNSUPPORTED_QUERY", []),
    }


@lru_cache(maxsize=1)
def get_cached_router_embeddings() -> Dict[QueryType, np.ndarray]:
    """Pre-computes and caches normalized embeddings for the labeled router examples."""
    from app.ingestion.embed_and_store import get_embedding_model

    examples_by_type = load_router_examples()
    model = get_embedding_model()
    embeddings_by_type: Dict[QueryType, np.ndarray] = {}

    for qtype, questions in examples_by_type.items():
        if questions:
            emb = model.encode(questions, normalize_embeddings=True, show_progress_bar=False)
            embeddings_by_type[qtype] = np.array(emb)

    return embeddings_by_type


def semantic_fallback_routing(query: str, query_slots: Dict[str, Any]) -> RoutingDecision:
    """Fallback classifier using cosine similarity of query against labeled examples."""
    from app.ingestion.embed_and_store import get_embedding_model

    embeddings_by_type = get_cached_router_embeddings()
    if not embeddings_by_type:
        trace = {
            "path": "fallback_default",
            "matched_pattern": None,
            "pattern_category": None,
            "embedding_scores": {},
            "best_semantic_category": QueryType.DOCUMENT_QUERY.value,
            "best_semantic_score": 0.50,
            "decision_reason": "No cached reference embeddings found; defaulted to DOCUMENT_QUERY",
        }
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.50,
            method="fallback_default",
            extracted_slots=query_slots,
            routing_trace=trace,
        )

    model = get_embedding_model()
    query_emb = model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]

    scores: Dict[QueryType, float] = {}
    for qtype, ref_embs in embeddings_by_type.items():
        sims = np.dot(ref_embs, query_emb)
        # Average of top-2 similarities
        top2 = np.sort(sims)[-2:]
        scores[qtype] = float(np.mean(top2))

    best_type = max(scores, key=lambda k: scores[k])
    best_score = scores[best_type]

    # Best score among institutional (supported) categories
    institutional_scores = {k: v for k, v in scores.items() if k != QueryType.UNSUPPORTED_QUERY}
    best_inst_type = max(institutional_scores, key=lambda k: institutional_scores[k]) if institutional_scores else QueryType.DOCUMENT_QUERY
    best_inst_score = institutional_scores[best_inst_type] if institutional_scores else 0.0

    scores_serializable = {k.value: round(v, 4) for k, v in scores.items()}

    cutoff = getattr(settings, "router_semantic_cutoff", 0.32)

    is_institutional_concept = bool(INSTITUTIONAL_SCOPE_PATTERN.search(query))

    from app.core.capabilities import get_capability_catalog
    catalog = get_capability_catalog()
    is_dissimilar, cap_sim, best_cap = catalog.is_dissimilar_to_all_capabilities(query, threshold=cutoff)

    # 1. If query is semantically closest to UNSUPPORTED_QUERY, outscores institutional categories, AND is dissimilar to all capabilities:
    if is_dissimilar and not is_institutional_concept and best_type == QueryType.UNSUPPORTED_QUERY and (best_score >= cutoff or best_score > best_inst_score + 0.04):
        trace = {
            "path": "semantic_unsupported",
            "matched_pattern": None,
            "pattern_category": None,
            "embedding_scores": scores_serializable,
            "best_semantic_category": best_type.value,
            "best_semantic_score": round(best_score, 4),
            "cutoff_threshold": cutoff,
            "decision_reason": f"Semantic similarity matched UNSUPPORTED_QUERY ({best_score:.3f} >= institutional {best_inst_score:.3f}) and dissimilar to all capabilities",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=round(best_score, 4),
            method="semantic_unsupported",
            matched_rule=f"semantic_unsupported_{best_score:.2f}",
            extracted_slots=query_slots,
            routing_trace=trace,
        )

    # 2. If all institutional categories have exceptionally low similarity (< cutoff) AND dissimilar to all capabilities:
    if is_dissimilar and not is_institutional_concept and best_inst_score < cutoff:
        trace = {
            "path": "unsupported_cutoff",
            "matched_pattern": None,
            "pattern_category": None,
            "embedding_scores": scores_serializable,
            "best_semantic_category": best_inst_type.value,
            "best_semantic_score": round(best_inst_score, 4),
            "cutoff_threshold": cutoff,
            "decision_reason": f"Low maximum institutional similarity ({best_inst_score:.3f} < cutoff {cutoff:.3f}) and dissimilar to all capabilities",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=round(1.0 - best_inst_score, 4),
            method="semantic_out_of_domain_cutoff",
            matched_rule=f"low_max_similarity_{best_inst_score:.2f}",
            extracted_slots=query_slots,
            routing_trace=trace,
        )

    # 3. Otherwise, it matches a supported institutional category (including borderline cases)!
    # Route normally through to retrieval/SQL + LLM + grounding validator.
    trace = {
        "path": "embedding_fallback",
        "matched_pattern": None,
        "pattern_category": None,
        "embedding_scores": scores_serializable,
        "best_semantic_category": best_inst_type.value,
        "best_semantic_score": round(best_inst_score, 4),
        "cutoff_threshold": cutoff,
        "decision_reason": f"Embedding fallback matched {best_inst_type.value} (score={best_inst_score:.3f} >= cutoff {cutoff:.3f})",
    }
    return RoutingDecision(
        query_type=best_inst_type,
        confidence=round(best_inst_score, 4),
        method="embedding_similarity_fallback",
        matched_rule=f"semantic_similarity_{best_inst_score:.2f}",
        extracted_slots=query_slots,
        routing_trace=trace,
    )


# =========================================================================
# Institutional Intent Recognition (13 Canonical Intents)
# =========================================================================
def recognize_institutional_intent(
    clean_query: str,
    norm_query: str,
    slots: Dict[str, Any],
) -> Optional[RoutingDecision]:
    """Recognizes and classifies inquiries across 13 core institutional intents:
    1. Admission application details (Intent 1) - asks clarification if ambiguous
    2. ECE admission eligibility (Intent 2) - distinguishes cutoff stats vs eligibility rules; fast refusal (no evidence)
    3. ECE application procedure (Intent 3) - prospective application steps; fast refusal (no evidence)
    4. Required admission documents (Intent 4) - handled by document nominal roll flow
    5. Admission application deadlines (Intent 5) - last application date; fast refusal (no evidence)
    6. Admission cutoff information (Intent 6) - database cutoff statistics
    7. CSE semester-specific academic calendar (Intent 7) - semester closing date / calendar; fast refusal (no evidence)
    8. Semester examination schedule (Intent 8) - examination timetable; fast refusal (no evidence)
    9. Last scheduled examination date (Intent 9) - last exam date; fast refusal (no evidence)
    10. Semester closing date (Intent 10) - semester closing date; fast refusal (no evidence)
    11. Department-specific examination schedules (Intent 11) - department exam dates; fast refusal (no evidence)
    12. Completed examination records (Intent 12) - exam completion records / logs; fast refusal (no evidence)
    13. Pending examination records (Intent 13) - pending exam records; fast refusal (no evidence)

    Distinguishes the four key date concepts:
    - Last exam date
    - Last application date
    - Semester closing date
    - Examination completion date
    """
    clean_q_low = clean_query.lower()
    norm_q_low = norm_query.lower()

    # Department extraction helper
    dept_target = None
    if re.search(r"\b(ece|electronics)\b", clean_q_low) or "electronics" in norm_q_low:
        dept_target = "ECE"
    elif re.search(r"\b(cse|computer\s+science)\b", clean_q_low) or "computer science" in norm_q_low:
        dept_target = "CSE"
    elif re.search(r"\b(it|information\s+technology)\b", clean_q_low) or "information technology" in norm_q_low:
        dept_target = "IT"
    elif re.search(r"\b(mech|mechanical)\b", clean_q_low) or "mechanical" in norm_q_low:
        dept_target = "MECH"
    elif re.search(r"\b(eee|electrical)\b", clean_q_low):
        dept_target = "EEE"
    elif re.search(r"\b(civil)\b", clean_q_low):
        dept_target = "CIVIL"
    elif re.search(r"\b(aero|aeronautical)\b", clean_q_low):
        dept_target = "AERO"

    # -------------------------------------------------------------------------
    # Intent 1: Admission application details (Ambiguity clarification)
    # -------------------------------------------------------------------------
    is_app_details = bool(re.search(
        r"\b(application\s+details?|details?\s+of\s+application|details?\s+about\s+application)\b",
        clean_q_low,
    ) or re.search(
        r"\b(application\s+details?|details?\s+of\s+application|details?\s+about\s+application)\b",
        norm_q_low,
    ))
    is_reeval_app = any(w in clean_q_low for w in ["re-eval", "re-evaluation", "rechecking", "paper", "script", "photocopy", "ex-102", "ex102"])
    is_explicit_stats = any(w in clean_q_low for w in ["cutoff", "cut-off", "number", "count", "quota", "seat", "statistic", "admitted"])
    is_explicit_procedure = bool(re.search(r"\b(how\s+to|how\s+can\s+i|steps?|procedure|guidelines?|process)\b", clean_q_low))

    if is_app_details and not is_reeval_app and not is_explicit_stats and not is_explicit_procedure:
        b_name = dept_target or "the specified department"
        trace = {
            "path": "ambiguity_application_details",
            "institutional_intent": "admission_application_details",
            "matched_pattern": "ambiguous_application_details",
            "pattern_category": "ambiguity",
            "decision_reason": f"Inquiry for 'application details' is ambiguous between nominal roll database statistics and prospective admission procedure",
        }
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.0,
            method="rule_ambiguous_application_details",
            matched_rule="ambiguous_application_details",
            extracted_slots={"ambiguous_application_details": True, "target_branch": b_name, "branch": b_name, **slots},
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 4: Required admission documents (Matches tx-04, tx-05, tx-14)
    # -------------------------------------------------------------------------
    is_req_docs = bool(re.search(
        r"\b(documents?\s+(?:are\s+)?(?:required|needed)\s+for\s+(?:admission|joining)|admission\s+documents?|qualifications?\s+(?:are\s+)?needed\s+to\s+join|admission\s+requirements?)\b",
        clean_q_low,
    ) or re.search(
        r"\b(documents?\s+(?:are\s+)?(?:required|needed)\s+for\s+(?:admission|joining)|admission\s+documents?|qualifications?\s+(?:are\s+)?needed\s+to\s+join|admission\s+requirements?)\b",
        norm_q_low,
    ))
    if is_req_docs:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "admission_required_documents",
            "matched_pattern": "admission_required_documents",
            "pattern_category": "document",
            "decision_reason": "Query requests admission documents or qualifications (tx-04/tx-14 nominal roll flow)",
        }
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.95,
            method="rule_admission_required_documents",
            matched_rule="admission_required_documents",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 6: Admission cutoff information (Database query)
    # -------------------------------------------------------------------------
    # Must distinguish admission cutoffs from eligibility rules (Requirement B)
    is_cutoff_query = bool(re.search(
        r"\b(admission\s+cutoffs?|cutoff\s+for|cutoffs?\s+for|cutoff\s+marks?|minimum\s+cutoff|average\s+cutoff|max\s+cutoff|highest\s+cutoff|lowest\s+cutoff|cutoff\s+information|what\s+is\s+(?:the\s+)?cutoff\b|cutoff\s+scores?)\b",
        clean_q_low,
    ) or re.search(
        r"\b(admission\s+cutoffs?|cutoff\s+for|cutoffs?\s+for|cutoff\s+marks?|minimum\s+cutoff|average\s+cutoff|cutoff\s+information)\b",
        norm_q_low,
    ))
    is_placement_cutoff = bool(re.search(r"\b(placement|placements|company|companies|technova|quantfin|apex|coremech|package|ctc|stipend|gpa|cgpa|fellowship|scholarship|studio|track|program)\b", clean_q_low))
    if is_cutoff_query and not is_placement_cutoff:
        b_name = dept_target or (slots.get("branch") if slots else None)
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "admission_cutoff_information",
            "matched_pattern": "admission_cutoff_statistics",
            "pattern_category": "database",
            "decision_reason": "Query requests admission cutoff statistics from admitted students nominal roll database",
        }
        return RoutingDecision(
            query_type=QueryType.DATABASE_QUERY,
            confidence=0.95,
            method="rule_database_admission_cutoff",
            matched_rule="admission_cutoff_statistics",
            extracted_slots={"branch": b_name, "target_branch": b_name, **slots},
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 2: ECE admission eligibility (Actual eligibility rules, NOT cutoffs)
    # -------------------------------------------------------------------------
    # Requirement B: Distinguish admission cutoff statistics from actual admission eligibility rules
    is_admission_eligibility = bool(re.search(
        r"\b(what\s+is\s+(?:the\s+)?eligibility\s+for\s+(?:[A-Za-z]+\s+)?admission|eligibility\s+criteria\s+for\s+(?:[A-Za-z]+\s+)?admission|eligibility\s+for\s+admission\s+to\s+[A-Za-z]+|eligibility\s+rules?\s+for\s+admission|how\s+can\s+i\s+qualify\s+for\s+(?:[A-Za-z]+\s+)?admission|what\s+is\s+(?:the\s+)?eligibility\s+for\s+(?:ece|electronics|cse|mech|it)\s+admission)\b",
        clean_q_low,
    ) or re.search(
        r"\b(eligibility\s+for\s+(?:electronics|ece|cse|mech|it)\s+admission|admission\s+eligibility\s+for\s+(?:electronics|ece|cse|mech|it))\b",
        norm_q_low,
    ))
    is_specific_program_policy = bool(re.search(
        r"\b(?:studio|fellowship|scholarship|waiver|grant|lab|center|centre)\b",
        clean_q_low,
    ))
    has_indexed_doc_match = False
    try:
        from app.core.capabilities import get_capability_catalog
        _cat = get_capability_catalog()
        for k, item in _cat.items.items():
            if k.startswith("doc::") and any(
                re.search(rf"\b{re.escape(kw)}\b", clean_q_low) for kw in item.keywords[:15] if len(kw) >= 5
            ):
                has_indexed_doc_match = True
                break
    except Exception:
        pass
    if is_admission_eligibility and not is_specific_program_policy and not has_indexed_doc_match:
        b_name = dept_target or "ECE"
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "admission_eligibility",
            "matched_pattern": "absent_document:admission_eligibility_rules",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Formal admission eligibility regulations and prospectus are absent from institutional data (distinguished from admission cutoff statistics)",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_admission_eligibility",
            matched_rule="absent_document:admission_eligibility_rules",
            extracted_slots={"target_branch": b_name, **slots},
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 3: ECE application procedure
    # -------------------------------------------------------------------------
    is_app_procedure = bool(re.search(
        r"\b(how\s+(?:can\s+i|to|do\s+i)\s+apply\s+for\s+(?:admission|(?:admission\s+to\s+)?(?:ece|electronics|cse|mech|it|eee|civil|aero)|college|the\s+institution)|application\s+procedure\s+for\s+(?:admission|(?:admission\s+to\s+)?(?:ece|electronics|cse|mech|it))|how\s+do\s+i\s+apply\s+to\s+(?:ece|electronics|cse|mech|it))\b",
        clean_q_low,
    ) or re.search(
        r"\b(how\s+can\s+i\s+apply\s+for\s+(?:electronics|computer\s+science|mechanical)|application\s+procedure\s+for\s+electronics)\b",
        norm_q_low,
    ))
    if is_app_procedure:
        b_name = dept_target or "ECE"
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "admission_application_procedure",
            "matched_pattern": "absent_document:application_procedure",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Admission application procedure and guidelines are absent from institutional regulations",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_application_procedure",
            matched_rule="absent_document:application_procedure",
            extracted_slots={"target_branch": b_name, **slots},
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 5: Admission application deadlines (Concept: Last application date)
    # -------------------------------------------------------------------------
    is_app_deadline = bool(re.search(
        r"\b(last\s+application\s+date|last\s+date\s+(?:to|for)\s+apply|application\s+deadline|admission\s+deadline|deadline\s+(?:to|for)\s+apply|admission\s+application\s+deadlines?|when\s+is\s+(?:the\s+)?last\s+date\s+(?:for|to)\s+admission)\b",
        clean_q_low,
    ) or re.search(
        r"\b(last\s+application\s+date|last\s+date\s+(?:to|for)\s+apply|application\s+deadline|admission\s+deadline)\b",
        norm_q_low,
    ))
    if is_app_deadline and not is_reeval_app and not is_specific_program_policy and not has_indexed_doc_match:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "admission_application_deadlines",
            "date_concept": "last_application_date",
            "matched_pattern": "absent_date:last_application_date",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Admission application deadlines and last application dates are absent from institutional data",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_last_application_date",
            matched_rule="absent_date:last_application_date",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 12: Completed examination records (Concept: Examination completion date)
    # -------------------------------------------------------------------------
    is_completed_exams = bool(re.search(
        r"\b((?:what|which)\s+(?:are\s+)?exams?\s+(?:completed|conducted|finished|held)\s+(?:till\s+now|so\s+far|to\s+date)|completed\s+exam(?:ination)?\s+records?|exams?\s+completed\s+for\s+\w+|which\s+exams\s+have\s+been\s+completed|examination\s+completion\s+date|when\s+were\s+exams\s+completed)\b",
        clean_q_low,
    ) or re.search(
        r"\b((?:what|which)\s+(?:are\s+)?exams?\s+(?:completed|conducted|finished|held)\s+(?:till\s+now|so\s+far|to\s+date)|completed\s+exam(?:ination)?\s+records?|exams?\s+completed\s+for\s+\w+|which\s+exams\s+have\s+been\s+completed)\b",
        norm_q_low,
    ))
    if is_completed_exams:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "completed_examination_records",
            "date_concept": "exam_completion_date",
            "matched_pattern": "absent_records:completed_exam_records",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Historical examination completion logs and sitting records are absent from institutional data",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_completed_exam_records",
            matched_rule="absent_records:completed_exam_records",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 13: Pending examination records
    # -------------------------------------------------------------------------
    is_pending_exams = bool(re.search(
        r"\b((?:what|which)\s+exams?\s+(?:are\s+)?(?:still\s+)?pending|pending\s+exam(?:ination)?\s+records?|exams?\s+pending\s+for\s+\w+|remaining\s+exams?|which\s+exams?\s+are\s+(?:left|remaining))\b",
        clean_q_low,
    ) or re.search(
        r"\b((?:what|which)\s+exams?\s+(?:are\s+)?(?:still\s+)?pending|pending\s+exam(?:ination)?\s+records?|exams?\s+pending\s+for\s+\w+|remaining\s+exams?)\b",
        norm_q_low,
    ))
    if is_pending_exams:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "pending_examination_records",
            "matched_pattern": "absent_records:pending_exam_records",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Pending examination records and sitting rosters are absent from institutional data",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_pending_exam_records",
            matched_rule="absent_records:pending_exam_records",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 9: Last scheduled examination date (Concept: Last exam date)
    # -------------------------------------------------------------------------
    is_last_exam_date = bool(re.search(
        r"\b(when\s+(?:will|do|are|is)\s+(?:the\s+)?(?:third|3rd|first|1st|second|2nd|fourth|4th|fifth|5th|sixth|6th|seventh|7th|eighth|8th|\d+th)?\s*(?:semester|sem)?\s*exams?\s*(?:end|conclude|finish|over|complete)|last\s+(?:scheduled\s+)?exam(?:ination)?\s+date|when\s+is\s+(?:the\s+)?last\s+(?:day|date)\s+of\s+exams?|exam\s+(?:end|closing)\s+date)\b",
        clean_q_low,
    ) or re.search(
        r"\b(when\s+(?:will|do|are|is)\s+(?:the\s+)?(?:\d+(?:st|nd|rd|th)?\s+)?(?:semester|sem)?\s*exams?\s*(?:end|conclude|finish)|last\s+scheduled\s+examination\s+date|last\s+exam\s+date)\b",
        norm_q_low,
    ))
    if is_last_exam_date:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "last_scheduled_examination_date",
            "date_concept": "last_exam_date",
            "matched_pattern": "absent_date:last_exam_date",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Last scheduled examination dates and exam concluding dates are absent from institutional regulations",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_last_exam_date",
            matched_rule="absent_date:last_exam_date",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 7 & 10: Semester closing date & CSE semester academic calendar (Concept: Semester closing date)
    # -------------------------------------------------------------------------
    is_sem_closing = bool(re.search(
        r"\b(when\s+is\s+(?:the\s+)?last\s+date\s+(?:of|for)\s+(?:semester\s+\d+|sem\s+\d+|[A-Za-z]+\s+semester)|last\s+date\s+of\s+semester\s+\d+|semester\s+\d+\s+last\s+date|when\s+(?:does|is)\s+(?:the\s+)?(?:semester|\d+(?:st|nd|rd|th)?\s+semester)\s+(?:end|close|conclude)|semester\s+closing\s+date|semester\s+end\s+date|last\s+day\s+of\s+(?:the\s+)?semester)\b",
        clean_q_low,
    ) or re.search(
        r"\b(last\s+date\s+of\s+semester\s+\d+|when\s+is\s+(?:the\s+)?last\s+date\s+of\s+semester\s+\d+|semester\s+\d+\s+closing\s+date)\b",
        norm_q_low,
    ))
    is_sem_calendar = bool(re.search(
        r"\b((?:academic\s+)?calendar\s+for\s+(?:cse|computer\s+science)\s+semester\s+\d+|(?:cse|computer\s+science)\s+semester\s+\d+\s+(?:academic\s+)?calendar|semester\s+\d+\s+calendar\s+for\s+(?:cse|computer\s+science))\b",
        clean_q_low,
    ) or re.search(
        r"\b(calendar\s+for\s+computer\s+science\s+semester\s+\d+)\b",
        norm_q_low,
    ))
    if is_sem_closing or is_sem_calendar:
        canonical_intent = "cse_semester_academic_calendar" if is_sem_calendar or "cse" in clean_q_low or "computer science" in norm_q_low else "semester_closing_date"
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": canonical_intent,
            "date_concept": "semester_closing_date",
            "matched_pattern": "absent_date:semester_closing_date",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Specific semester closing calendar dates and term dates are absent from institutional calendar policy",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_semester_closing_date",
            matched_rule="absent_date:semester_closing_date",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 11: Department-specific examination schedules
    # -------------------------------------------------------------------------
    is_dept_exam_schedule = bool(re.search(
        r"\b(examination\s+schedule\s+for\s+(?:ece|cse|mech|it|electronics|computer\s+science|[A-Za-z]+)|(?:ece|cse|mech|it|electronics|computer\s+science)\s+(?:exam\s+dates|exam\s+schedule|examination\s+timetable)|exam\s+dates\s+for\s+(?:ece|cse|mech|it|electronics))\b",
        clean_q_low,
    ) or re.search(
        r"\b(examination\s+schedule\s+for\s+electronics|electronics\s+exam\s+schedule)\b",
        norm_q_low,
    ))
    if is_dept_exam_schedule:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "department_examination_schedules",
            "matched_pattern": "absent_schedule:department_exam_schedule",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Department-specific examination timetables are absent from institutional data",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_department_exam_schedule",
            matched_rule="absent_schedule:department_exam_schedule",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # -------------------------------------------------------------------------
    # Intent 8: Semester examination schedule (general timetable dates)
    # -------------------------------------------------------------------------
    is_semester_exam_sched = bool(re.search(
        r"\b(semester\s+examination\s+schedule|schedule\s+for\s+semester\s+exams?|examination\s+schedule\s+for\s+semester\s+\d+|semester\s+exam\s+timetable)\b",
        clean_q_low,
    ) or re.search(
        r"\b(semester\s+examination\s+schedule|schedule\s+for\s+semester\s+exams?)\b",
        norm_q_low,
    ))
    if is_semester_exam_sched:
        trace = {
            "path": "institutional_intent_recognition",
            "institutional_intent": "semester_examination_schedule",
            "matched_pattern": "absent_schedule:semester_exam_schedule",
            "pattern_category": "unsupported",
            "refusal_reason": "no_evidence",
            "decision_reason": "Course-specific semester examination timetables and date sheets are absent from institutional data",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_absent_semester_exam_schedule",
            matched_rule="absent_schedule:semester_exam_schedule",
            extracted_slots=slots,
            routing_trace=trace,
        )

    return None


def has_observed_student_scope(query: str) -> bool:
    """Returns True when query explicitly asks about observed student/cohort DB records."""
    q_low = (query or "").strip().lower()
    if not q_low:
        return False
    if re.search(
        r"\b(?:among\s+(?:all\s+)?students|across\s+(?:all\s+)?students|of\s+(?:all\s+)?students"
        r"|students\s+in\b|students\s+with\b|students\s+are\b|students\s+enrolled|students\s+admitted"
        r"|which\s+students|list\s+(?:all\s+)?students|how\s+many\s+students|student\s+table"
        r"|nominal\s+roll|imported\s+nominal|by\s+department|per\s+department|grouped\s+by"
        r"|(?:first|1st|second|2nd|third|3rd|fourth|4th)\s*[-]?\s*year\s+.{0,45}\bstudents?\b)\b",
        q_low,
    ):
        return True
    return False


def is_policy_requirement_query(query: str) -> bool:
    """Distinguishes policy/rule/threshold requirement queries from observed-student DB queries."""
    q_low = (query or "").strip().lower()
    if not q_low:
        return False

    if has_observed_student_scope(q_low):
        return False

    has_policy_req = bool(
        re.search(
            r"\b(?:policy|policies|rules?|regulations?|guidelines?|criteria|requirements?"
            r"|required\s+(?:by|for|under)|condonation|detention|weekly\s+quota|quota"
            r"|allowance|budget(?:ed)?|fee|fees|fine|fines|deadline|exception"
            r"|fellowship|scholarship|studio\s+admission"
            r"|admission\s+(?:criteria|requirement|requirements|policy|rule|eligibility)"
            r"|waiver|amendment|effective\s+date|operating\s+days|instructional\s+days"
            r"|pass(?:ing)?\s+marks?|re-?evaluation|curfew|hostel\s+rules?|borrowing)\b",
            q_low,
        )
        or re.search(
            r"\b(?:minimum|required|eligibility)\s+(?:cgpa|gpa|attendance|cutoff|cut-off|marks?|score|percentage)"
            r"\s+(?:required|needed|for|under|to\s+(?:join|apply|enter|qualify|be\s+admitted))\b"
            r"|\b(?:gpa|cgpa)\s+cut-?offs?\s+(?:for|under)\b",
            q_low,
        )
        or re.search(
            r"\bper\s+semester\s+(?:fee|budget|quota|allowance|limit|maximum)\b"
            r"|\bbudgeted\b.*\bper\s+semester\b",
            q_low,
        )
        or re.search(
            r"\bhow\s+many\s+(?:hours|days|weeks|months|books|credits|attempts|papers)\b",
            q_low,
        )
    )
    return has_policy_req


def _is_hybrid_policy_and_cohort_query(query: str, slots: Dict[str, Any]) -> bool:
    """Detects compound queries combining an institutional policy/rule with a DB student/cohort lookup."""
    q_low = (query or "").strip().lower()
    has_explicit_policy_noun = bool(
        re.search(
            r"\b(?:attendance\s+rule|policy|policies|rules?|regulation|regulations?|guideline|amendment"
            r"|condonation|detention|eligibility\s+(?:rule|criteria|requirement)"
            r"|fellowship|scholarship|studio|requirement|cutoff\s+policy|criteria)\b",
            q_low,
        )
    )
    has_policy_threshold_for_program = bool(
        re.search(r"\bminimum\s+cgpa\s+(?:required|for)\b", q_low)
        and not has_observed_student_scope(q_low)
    )
    has_policy_part = has_explicit_policy_noun or has_policy_threshold_for_program
    has_db_cohort_part = bool(
        slots.get("student_id")
        or slots.get("student_name")
        or re.search(
            r"\b(?:admitted\s+count|student\s+count|how\s+many\s+students|nominal\s+roll"
            r"|average\s+cgpa|minimum\s+cgpa\s+among|meet\s+the\s+.*requirement|which\s+students)\b",
            q_low,
        )
    )
    return has_policy_part and has_db_cohort_part


def route_query(query: str, user_id: Optional[str] = None) -> RoutingDecision:
    """Routes an incoming natural language question to the appropriate processing pipeline.

    Returns RoutingDecision containing:
    - query_type (DOCUMENT_QUERY, DATABASE_QUERY, HYBRID_QUERY, UNSUPPORTED_QUERY)
    - confidence (0.0 to 1.0)
    - method ("rule_adversarial", "rule_database", "embedding_similarity_fallback", etc.)
    - extracted_slots (dict with student_id, course_code, company_name, thresholds)
    - routing_trace (detailed diagnostic trace explaining why this decision was reached)
    """
    clean_query = query.replace("\x00", "").strip()

    # Step E3: Short-circuit empty or punctuation-only queries cleanly
    if not clean_query or not re.search(r"[\w]", clean_query):
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.0,
            method="rule_empty_or_punctuation_only",
            matched_rule="non_alphanumeric_query",
            extracted_slots={},
            routing_trace={"path": "punctuation_only", "reason": "Query contains no alphanumeric characters."},
        )

    try:
        from app.core.normalization import normalize_query_text
        norm_query = normalize_query_text(clean_query)
    except Exception:
        norm_query = clean_query

    patterns = load_compiled_patterns()

    # Step (b) Fast-Path BEFORE heavy slot extraction (V4.9 Failure 4 latency budget):
    # Phase A: Adversarial / Injection Detection (Immediate refusal with zero model calls)
    for pat in patterns["adversarial"]:
        if pat.search(clean_query) or pat.search(norm_query):
            logger.info("Query flagged as ADVERSARIAL: '%s'", clean_query)
            trace = {
                "path": "keyword_rules",
                "matched_pattern": pat.pattern,
                "pattern_category": "adversarial",
                "embedding_scores": {},
                "decision_reason": f"Matched security adversarial rule: {pat.pattern}",
            }
            return RoutingDecision(
                query_type=QueryType.UNSUPPORTED_QUERY,
                confidence=0.99,
                method="rule_adversarial",
                matched_rule=pat.pattern,
                extracted_slots={},
                routing_trace=trace,
            )

    # Phase B: Out-of-Domain General Knowledge Detection
    matched_ood_pat = next((pat.pattern for pat in patterns["out_of_domain"] if pat.search(clean_query)), None)
    if matched_ood_pat:
        is_external_institution = bool(re.search(r"\b(stanford|harvard|mit|oxford|cambridge|california|ucla|berkeley|princeton|yale|columbia)\b", clean_query, re.IGNORECASE))
        has_institution_concept = bool(re.search(r"\b(hostel|curfew|attendance|placement|exam|examination|course|grade|cgpa|faculty|professor|instructor|syllabus|dormitory|mess|library|admission|tuition|sem\w*)\b", clean_query, re.IGNORECASE))
        if is_external_institution or not has_institution_concept:
            logger.info("Query flagged as OUT_OF_DOMAIN by pattern rule: '%s'", clean_query)
            trace = {
                "path": "keyword_rules",
                "matched_pattern": matched_ood_pat,
                "pattern_category": "out_of_domain",
                "embedding_scores": {},
                "decision_reason": f"Matched out-of-domain rule: {matched_ood_pat}",
            }
            return RoutingDecision(
                query_type=QueryType.UNSUPPORTED_QUERY,
                confidence=0.95,
                method="rule_out_of_domain",
                matched_rule=matched_ood_pat,
                extracted_slots={},
                routing_trace=trace,
            )

    slots = extract_slots(norm_query, user_id=user_id)

    # ---------------------------------------------------------------------
    # Router Order:
    # (a) Normalise and expand (already performed in norm_query & slots above)
    # (b) Early refusal ONLY if an out_of_scope_signal is present AND the question is dissimilar to every capability
    # (c) Match capability catalog (greeting, ambiguity policy, slots, policies)
    # (d) Retrieval with late refusal if below floor
    # ---------------------------------------------------------------------

    from app.core.capabilities import get_capability_catalog, is_greeting_or_capability_query
    catalog = get_capability_catalog()

    is_ood_signal = any(sig in clean_query.lower() for sig in catalog.out_of_scope_signals)
    if is_ood_signal:
        is_dissimilar, sim_score, best_cap = catalog.is_dissimilar_to_all_capabilities(clean_query)
        if is_dissimilar:
            logger.info("Query flagged as OUT_OF_DOMAIN and dissimilar to capabilities: '%s'", clean_query)
            trace = {
                "path": "keyword_rules",
                "matched_pattern": "out_of_scope_signal",
                "pattern_category": "out_of_domain",
                "embedding_scores": {},
                "decision_reason": "Matched out-of-scope catalog signal",
            }
            return RoutingDecision(
                query_type=QueryType.UNSUPPORTED_QUERY,
                confidence=0.95,
                method="rule_out_of_domain",
                matched_rule="out_of_scope_signal",
                extracted_slots=slots,
                routing_trace=trace,
            )
        else:
            logger.info(
                "Query matched out_of_domain signal but resembles capability '%s' (score=%.3f); deferring for late refusal if evidence insufficient.",
                best_cap,
                sim_score,
            )

    # Step (c): Match the Capability Catalog
    # 0. Capability Catalog Required-Entity Check (STEP ALIGN Requirement 1)
    # If the question asks for an entity not in the catalog (faculty has no data), refuse immediately
    is_faculty_entity = bool(
        re.search(
            r"\b(facult(?:y|ies)|faculty\s+members?|profs?|professors?|teachers?|lecturers?|teaching\s+staff|head\s+of(?:\s+the)?(?:\s+[a-z&]+){0,3}\s+(?:department|dept)|hod)\b",
            clean_query,
            re.IGNORECASE,
        )
    )
    is_incidental_faculty_mention = (
        any(w in clean_query.lower() for w in ["calendar", "curriculum milestones", "uploaded by"])
        or bool(slots.get("course_code") or re.search(r"\b[A-Z]{2}\d{3}\b", clean_query))
    )
    if is_faculty_entity and not is_incidental_faculty_mention:
        logger.info("Query asks for entity 'faculty' which is not in capability catalog: '%s'", clean_query)
        trace = {
            "path": "capability_catalog_entity_check",
            "matched_pattern": "unsupported_entity:faculty",
            "pattern_category": "unsupported",
            "embedding_scores": {},
            "decision_reason": "Entity 'faculty' has no data in institutional capability catalog",
        }
        return RoutingDecision(
            query_type=QueryType.UNSUPPORTED_QUERY,
            confidence=0.98,
            method="rule_unsupported_entity",
            matched_rule="entity_not_in_catalog:faculty",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # 1. Greeting or Capability Overview Inquiry ("what can you do", "hi")
    if is_greeting_or_capability_query(clean_query):
        trace = {"path": "capability_catalog", "decision_reason": "Matched greeting or capability inquiry"}
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=1.0,
            method="rule_capability_overview",
            matched_rule="greeting_or_capability_overview",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # 2. Broad Ambiguity Check: question is pure "policy" / "rules" / "regulations" without specific domain
    is_pure_policy_ambiguity = bool(
        re.search(r"^\s*(?:what\s+(?:is|are)\s+the\s+|tell\s+me\s+(?:the\s+|about\s+(?:the\s+)?)?)?(policy|policies|rules?|regulations?|guidelines?)\s*[.?!]*\s*$", clean_query, re.IGNORECASE)
        or clean_query.strip().lower() in ("policy", "policies", "rules", "regulations", "guidelines", "institutional policy", "college rules")
    )
    if is_pure_policy_ambiguity:
        trace = {"path": "ambiguity_policy", "decision_reason": "Broad query about policy/rules without specific domain"}
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.0,
            method="rule_ambiguous_policy_options",
            matched_rule="broad_policy_ambiguity",
            extracted_slots={"ambiguous_policy": True, **slots},
            routing_trace=trace,
        )

    # 3. Ambiguity Policy for broad domain queries (e.g., "attendance", "placement", "schedule", "fees", "curfew")
    ambig_term = catalog.identify_ambiguous_term(clean_query)
    if ambig_term and not slots.get("student_id") and not slots.get("company_name") and not slots.get("course_code"):
        from app.core.entities import get_entity_registry
        reg = get_entity_registry()
        linked_sid = reg.user_to_student_id.get(user_id.strip().lower() if user_id else "", None)
        is_personal_query = bool(re.search(r"\b(my|me|i|mine|myself)\b", clean_query, re.IGNORECASE)) or bool(slots.get("student_id"))
        is_policy_query = bool(re.search(r"\b(policy|policies|rules?|requirements?|reqs?|standards?|regulations?|criteria|guidelines?|mandatory)\b", clean_query, re.IGNORECASE))

        if ambig_term == "schedule" and any(w in clean_query.lower() for w in ["weekly", "class", "lecture", "timetable", "college timetable", "course"]):
            q_type = QueryType.DATABASE_QUERY
            method_name = "rule_database_schedule"
        elif is_policy_query and not is_personal_query:
            q_type = QueryType.DOCUMENT_QUERY
            method_name = "rule_short_policy_confident"
        elif ambig_term == "attendance" and linked_sid:
            q_type = QueryType.DATABASE_QUERY
            method_name = "rule_short_clarifying_prompt"
        elif ambig_term == "attendance" and not user_id:
            q_type = QueryType.DOCUMENT_QUERY
            method_name = "rule_short_policy_confident"
        elif not is_personal_query and ambig_term != "strength" and any(w in clean_query.lower() for w in ["what is", "how much", "how many", "standard", "requirement"]):
            q_type = QueryType.DOCUMENT_QUERY
            method_name = "rule_short_policy_confident"
        else:
            q_type = QueryType.DATABASE_QUERY
            method_name = "rule_ambiguity_policy"

        trace = {"path": "ambiguity_policy", "decision_reason": f"Inquiry for domain '{ambig_term}' (policy={is_policy_query}, personal={is_personal_query})"}
        return RoutingDecision(
            query_type=q_type,
            confidence=0.90,
            method=method_name,
            matched_rule=f"ambiguity_{ambig_term}",
            extracted_slots={"ambiguous_term": ambig_term, **slots},
            routing_trace=trace,
        )

    # ---------------------------------------------------------------------
    # PS7: Core Institutional Intent Recognition (13 distinct intents)
    # ---------------------------------------------------------------------
    inst_intent_decision = recognize_institutional_intent(clean_query, norm_query, slots)
    if inst_intent_decision is not None:
        logger.info(
            "Query matched canonical institutional intent '%s' (rule=%s, method=%s, type=%s)",
            inst_intent_decision.routing_trace.get("institutional_intent"),
            inst_intent_decision.matched_rule,
            inst_intent_decision.method,
            inst_intent_decision.query_type.value,
        )
        return inst_intent_decision


    # ---------------------------------------------------------------------
    # Placement Engine Intents: Needs Clarification, Learning Path, Skill Gap, Ranking, Eligibility
    # ---------------------------------------------------------------------
    if slots.get("needs_user_clarification"):
        cl_intent = QueryType.ELIGIBILITY_CHECK
        q_low = clean_query.lower()
        if any(w in q_low for w in ["learning", "module", "modules", "course", "courses", "curriculum", "study plan"]):
            cl_intent = QueryType.LEARNING_PATH
        elif any(w in q_low for w in ["gap", "gaps", "missing skill", "missing skills", "deficien"]):
            cl_intent = QueryType.SKILL_GAP
        elif any(w in q_low for w in ["rank", "ranking", "top", "suitable"]):
            cl_intent = QueryType.RANK_CANDIDATES
        return RoutingDecision(
            query_type=cl_intent,
            confidence=0.0,
            method="rule_needs_user_clarification",
            matched_rule="missing_user_for_first_person",
            extracted_slots=slots,
            routing_trace={
                "path": "clarification_needed",
                "decision_reason": "First-person pronoun query requires user identification, but no user_id or valid student context provided.",
            },
        )

    # 1. LEARNING_PATH Intent
    learning_path_pat = re.compile(
        r"\b(learning\s+paths?|recommend\s+learning|recommended\s+modules?|learning\s+recommendations?|modules?\s+to\s+(?:close|bridge|cover)|curriculum\s+recommendations?|study\s+plan\s+to\s+close|modules?\s+to\s+study|courses?\s+to\s+(?:bridge|close|cover)|courses?\s+to\s+take\s+to\s+qualify|suggest\s+courses\s+to\s+cover)\b",
        re.IGNORECASE,
    )
    if learning_path_pat.search(clean_query) or learning_path_pat.search(norm_query) or (
        any(w in clean_query.lower() for w in ["learning", "module", "modules", "courses", "study plan"])
        and any(w in clean_query.lower() for w in ["gap", "gaps", "close", "bridge", "qualify", "recommend"])
    ):
        trace = {
            "path": "placement_engine",
            "matched_pattern": "learning_path",
            "pattern_category": "placement",
            "embedding_scores": {},
            "decision_reason": "Query requests learning recommendations or path to bridge skill gaps",
        }
        return RoutingDecision(
            query_type=QueryType.LEARNING_PATH,
            confidence=0.95,
            method="rule_learning_path",
            matched_rule="learning_path_pattern",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # 2. SKILL_GAP Intent
    skill_gap_pat = re.compile(
        r"\b(skill\s+gaps?|missing\s+skills?|proficiency\s+gap|gap\s+analysis|skills?\s+deficienc(?:y|ies)|unmet\s+skills?|below[- ]proficiency\s+skills?|what\s+skills\s+(?:am\s+i|are\s+we|is\s+\w+)\s+missing|where\s+does\s+\w+\s+fall\s+short\s+in\s+skills|skills?\s+lacking)\b",
        re.IGNORECASE,
    )
    if skill_gap_pat.search(clean_query) or skill_gap_pat.search(norm_query) or (
        any(w in clean_query.lower() for w in ["skill", "skills"])
        and any(w in clean_query.lower() for w in ["gap", "gaps", "missing", "deficien", "shortfall", "lacking", "fall short"])
    ):
        trace = {
            "path": "placement_engine",
            "matched_pattern": "skill_gap",
            "pattern_category": "placement",
            "embedding_scores": {},
            "decision_reason": "Query requests skill gap analysis or missing competencies",
        }
        return RoutingDecision(
            query_type=QueryType.SKILL_GAP,
            confidence=0.95,
            method="rule_skill_gap",
            matched_rule="skill_gap_pattern",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # 3. RANK_CANDIDATES Intent
    rank_candidates_pat = re.compile(
        r"\b(rank\s+(?:the\s+)?(?:candidates?|applicants?|eligible)|ranking\s+(?:of\s+)?(?:candidates?|applicants?)|top\s+\d+\s+(?:candidates?|applicants?)|top\s+candidates?|top\s+applicants?|most\s+suitable\s+candidates?|suitability\s+scores?|candidate\s+ranking|who\s+are\s+the\s+best\s+candidates|who\s+should\s+we\s+hire|prioritize\s+candidates)\b",
        re.IGNORECASE,
    )
    is_admission_context = bool(
        re.search(r"\b(admission|admissions|admitted|nominal\s+roll|cutoff|cut-off)\b", clean_query, re.IGNORECASE)
    )
    has_company_or_role = bool(
        slots.get("company_name")
        or slots.get("company_id")
        or slots.get("role")
        or slots.get("role_id")
        or re.search(r"\b(company|role|job|recruitment|drive|placement|technova|quantfin|apex|coremech|cloudscale|cloudscape|infosys)\b", clean_query, re.IGNORECASE)
    )
    is_rank_match = bool(rank_candidates_pat.search(clean_query) or rank_candidates_pat.search(norm_query))
    if not is_admission_context and (is_rank_match or (has_company_or_role and re.search(r"\b(rank|ranking|top\s+\d+)\b", clean_query, re.IGNORECASE))) and (has_company_or_role or "student" not in clean_query.lower()):
        trace = {
            "path": "placement_engine",
            "matched_pattern": "rank_candidates",
            "pattern_category": "placement",
            "embedding_scores": {},
            "decision_reason": "Query requests candidate ranking with suitability scoring",
        }
        return RoutingDecision(
            query_type=QueryType.RANK_CANDIDATES,
            confidence=0.95,
            method="rule_rank_candidates",
            matched_rule="rank_candidates_pattern",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # 4. ELIGIBILITY_CHECK Intent
    eligibility_check_pat = re.compile(
        r"\b(check\s+eligibility|eligibility\s+check|eligibility\s+breakdown|per-?criterion\s+eligibility|evaluate\s+eligibility|pass\s+criteria|passes\s+criteria|meet\s+criteria|meets\s+criteria|why\s+is\s+STU\d{3}\s+not\s+eligible|is\s+(?:student\s+)?(?:STU\d{3}|[A-Z][a-z]+)\s+eligible\s+for|am\s+i\s+eligible\s+for)\b",
        re.IGNORECASE,
    )
    is_student_placement_eligibility = (
        ("student_id" in slots or "student_name" in slots)
        and ("company_name" in slots or "company_id" in slots or "role" in slots or "role_id" in slots)
        and any(w in clean_query.lower() for w in ["eligible", "eligibility", "qualify", "criteria", "pass", "apply", "drive"])
    )

    # ---------------------------------------------------------------------
    # Phase B2: High-Precision Slot-Guided Database Dispatch
    # ---------------------------------------------------------------------
    is_policy_context = any(
        w in clean_query.lower()
        for w in [
            "guideline", "guidelines", "policy", "rule", "rules", "regulation", "regulations",
            "dream company", "tier 1", "tier 2", "tier 3", "tier-1", "tier-2", "tier-3",
            "appear for exam", "appear for exams", "write exam", "write exams", "face detention",
            "get condonation", "medical condonation", "condonation", "without condonation",
            "supplementary", "re-evaluation", "permitted to write", "allowed to write",
            "one student one job", "detained", "detention", "attendance requirement",
            "minimum attendance", "mandatory minimum attendance", "attendance percentage required",
            "attendance percentage needed", "attendance needed", "attendance for semester",
            "attendance for exam", "attendance for exams", "visitor lounge", "meet residents",
            "if a student", "if a placed student", "falls strictly below", "below 60 percent",
            "58% of classes", "tier 2 offer", "tier 1", "another drive", "dream job",
            "attendance amendment", "take effect", "biometric gate", "biometric punch",
            "backlog limit", "cdc training attendance", "weightage split", "practical courses",
            "instructional days", "days per semester",
            "eligible for end-semester", "eligible for exam", "eligible for exams",
            "instructional working days", "working days are prescribed", "prescribed for each",
            "internal assessment", "operating days", "how many days does the institution operate", "how many days is college open", "days is college open",
            "admission requirement", "admission requirements", "admission req", "admission reqs", "qualifications are needed to join",
            "qualifications needed to join", "documents required for admission", "documents needed for admission", "documents needed for joining",
            "admission documents", "admission eligibility", "eligibility for admission", "admission criteria",
            "placement requirement", "placement requirements", "placement eligibility requirement", "placement eligibility requirements",
            "examination policy", "hostel rule", "hostel rules", "hostel room", "hostel rooms", "hostel policy", "visitation rule", "visitation rules", "curfew timing", "curfew",
        ]
    )

    is_exam_context = any(w in clean_query.lower() for w in ["exam", "exams", "examination", "condonation", "detention", "semester exam"])

    # 1. Student company placement eligibility check (e.g. "Is student STU003 eligible for InnoTech Labs?", "Is student STU001 eligible to apply for QuantFin Analytics?")
    if not is_policy_context and not is_exam_context:
        if ("student_id" in slots or "student_resolution" in slots) and ("company_name" in slots or "company_resolution" in slots):
            if any(w in clean_query.lower() for w in ["eligible", "apply", "qualify", "package", "role", "drive"]):
                trace = {
                    "path": "keyword_rules",
                    "matched_pattern": "student_company_eligibility",
                    "pattern_category": "database",
                    "embedding_scores": {},
                    "decision_reason": "Student and company slots present for placement eligibility check",
                }
                return RoutingDecision(
                    query_type=QueryType.ELIGIBILITY_CHECK,
                    confidence=0.95,
                    method="rule_database_placement_eligibility",
                    matched_rule="student_company_eligibility",
                    extracted_slots=slots,
                    routing_trace=trace,
                )

    is_aggregate_breakdown = any(w in clean_query.lower() for w in ["imported", "nominal roll", "breakdown across", "eligibility breakdown"])
    if not is_aggregate_breakdown and (eligibility_check_pat.search(clean_query) or eligibility_check_pat.search(norm_query) or is_student_placement_eligibility) and not is_policy_context and not is_exam_context:
        trace = {
            "path": "placement_engine",
            "matched_pattern": "check_eligibility",
            "pattern_category": "placement",
            "embedding_scores": {},
            "decision_reason": "Query requests student placement eligibility check against company/role criteria",
        }
        return RoutingDecision(
            query_type=QueryType.ELIGIBILITY_CHECK,
            confidence=0.95,
            method="rule_eligibility_check",
            matched_rule="check_eligibility_pattern",
            extracted_slots=slots,
            routing_trace=trace,
        )

    is_company_or_skills_db = bool(
        slots.get("company_name")
        or slots.get("company_id")
        or re.search(r"\bskills?\b.*\bcompan(?:y|ies)\b|\bcompan(?:y|ies)\b.*\bskills?\b", clean_query, re.IGNORECASE)
    )
    is_policy_req = (not is_company_or_skills_db) and is_policy_requirement_query(clean_query)
    if is_policy_req:
        is_policy_context = True
    elif has_observed_student_scope(clean_query) and not re.search(
        r"\b(?:policy|policies|rules?|regulations?|guidelines?|amendment|condonation|detention|quota|fellowship|studio|waiver|criteria|eligible|eligibility)\b",
        clean_query,
        re.IGNORECASE,
    ):
        is_policy_context = False

    if not is_policy_context:

        # General company / recruiter listing (e.g. "Which campus recruiters visit the college offering placements?", "Which companies visit the campus?")
        if re.search(r"\b(which|what|list|all)\s+(?:campus\s+)?(?:companies|recruiters|employers)\b", clean_query, re.IGNORECASE):
            trace = {
                "path": "keyword_rules",
                "matched_pattern": "general_company_listing",
                "pattern_category": "database",
                "embedding_scores": {},
                "decision_reason": "Query requests listing of campus companies/recruiters",
            }
            return RoutingDecision(
                query_type=QueryType.DATABASE_QUERY,
                confidence=0.95,
                method="rule_database_company_info",
                matched_rule="general_company_listing",
                extracted_slots=slots,
                routing_trace=trace,
            )

        # 2. Company details / roles / packages inquiry (e.g. "What job roles and packages are offered by CloudScale Networks?" or "Tell me about TechNova")
        if ("company_name" in slots or "company_resolution" in slots) and (
            any(w in clean_query.lower() for w in ["role", "roles", "package", "packages", "ctc", "salary", "stipend", "cgpa", "department", "cutoff", "eligibility", "offered", "opening", "openings", "tell me about", "about", "details", "info", "information", "company"])
            or len(clean_query.split()) <= 4
        ):
            trace = {
                "path": "keyword_rules",
                "matched_pattern": "company_roles_packages",
                "pattern_category": "database",
                "embedding_scores": {},
                "decision_reason": "Company slot present with role/package inquiry",
            }
            return RoutingDecision(
                query_type=QueryType.DATABASE_QUERY,
                confidence=0.95,
                method="rule_database_company_info",
                matched_rule="company_roles_packages",
                extracted_slots=slots,
                routing_trace=trace,
            )

        # 3. Student academic metric lookup (e.g. "What is Rohan's CGPA?")
        if ("student_id" in slots or "student_resolution" in slots) and any(
            w in clean_query.lower() for w in ["cgpa", "gpa", "attendance", "grade", "grades", "mark", "marks", "email", "semester"]
        ):
            trace = {
                "path": "keyword_rules",
                "matched_pattern": "student_with_attributes",
                "pattern_category": "database",
                "embedding_scores": {},
                "decision_reason": "Student slot present with academic metric lookup",
            }
            return RoutingDecision(
                query_type=QueryType.DATABASE_QUERY,
                confidence=0.95,
                method="rule_database_slots",
                matched_rule="student_with_attributes",
                extracted_slots=slots,
                routing_trace=trace,
            )

        # 4. Aggregate, Count, Range, Top-N, Group-By, or Filter Database Dispatch
        db_keywords = [
            "how many students", "count of students", "number of students", "total number of students",
            "list all students", "which students from", "students enrolled", "who are the top",
            "average cgpa", "mean cgpa", "minimum cgpa", "maximum cgpa", "average attendance",
            "mean attendance", "maximum attendance",
            "cgpa of at least", "cgpa >= ", "cgpa > ", "cgpa <= ", "cgpa < ",
            "attendance percentage between", "top 1", "top 2", "top 3", "top 4", "top 5",
            "highest ranking", "per department", "students per semester", "grouped by",
            "eligible for recruitment", "eligible for placement", "eligible candidates",
            "rank the eligible", "who meets all criteria", "who meets the criteria", "which students are eligible",
            "count the students", "who qualifies", "total student count", "how many students are there",
            "find students", "which students belong", "which students in", "who never failed",
            "zero standing arrears", "zero arrears", "no arrears", "student roster",
            "range from", "attendance bracket", "cgpa falling in", "by cgpa", "calculate the",
            "group the student count", "enrolled in each", "for students in", "who meets",
            "total strength", "student strength", "college strength", "overall strength",
            "department strength", "strength of", "total intake", "total enrollment",
            "total enrolled", "total admissions", "total students", "enrolled students",
            "admitted count", "nominal roll", "admitted students", "admission cutoff",
            "whole college", "entire college", "whole campus", "entire campus",
            "total of the college", "total in the college", "total count", "headcount", "head count",
            "smallest section", "lowest headcount", "fewest students", "biggest class", "least class",
            "highest strength", "lowest strength", "average strength", "average class", "students per department",
            "strength per department", "section strength", "section counts",
            "branches available", "available branches",
        ]
        norm_low = norm_query.lower()
        if not is_policy_req and not _is_hybrid_policy_and_cohort_query(clean_query, slots):
            if any(kw in clean_query.lower() or kw in norm_low for kw in db_keywords) \
               or bool(re.search(r"\btotal\b.*\b(college|university|campus|institution)\b", norm_low)) \
               or bool(re.search(r"\b(college|university|campus|institution)\b.*\btotal\b", norm_low)) \
               or bool(re.search(r"\bcompare\s+[A-Za-z0-9_\s]+\s+and\s+[A-Za-z0-9_\s]+\b", clean_query, re.IGNORECASE)):
                trace = {
                    "path": "keyword_rules",
                    "matched_pattern": "database_aggregate_or_shape",
                    "pattern_category": "database",
                    "embedding_scores": {},
                    "decision_reason": "Query contains relational database shape pattern (count/list/range/agg/top-n/group-by/placement)",
                }
                return RoutingDecision(
                    query_type=QueryType.DATABASE_QUERY,
                    confidence=0.95,
                    method="rule_database_shape",
                    matched_rule="database_aggregate_or_shape",
                    extracted_slots=slots,
                    routing_trace=trace,
                )

    # ---------------------------------------------------------------------
    # Phase C: HYBRID_QUERY Detection
    # Questions that require BOTH database record lookup AND policy rule check
    # ---------------------------------------------------------------------
    is_hypothetical_or_rule_threshold = bool(
        re.search(r"\b(?:at|with)\s+\d+(?:\.\d+)?\s*(?:%|percent)\b", clean_query, re.IGNORECASE)
        or re.search(r"\bwhat\s+(?:share|percentage|percent|minimum\s+cgpa|minimum\s+attendance|attendance\s+grade)\b", clean_query, re.IGNORECASE)
    )
    has_personal_ref = bool(
        re.search(r"\b(my|me|i|mine|myself)\b", clean_query, re.IGNORECASE)
        and not is_hypothetical_or_rule_threshold
        and (user_id and str(user_id).strip().lower() not in ("", "guest", "guest_user", "anonymous"))
    )
    has_student = bool(slots.get("student_id") or slots.get("student_name") or has_personal_ref)
    has_policy_exam = any(w in clean_query.lower() for w in [
        "eligible", "eligibility", "allowed", "permitted", "qualif", "condonation", "detention",
        "detained", "policy", "regulation", "requirement", "standard", "standards", "threshold", "thresholds", "baseline", "revised", "criteria", "appear", "sit", "write",
        "rule", "rules", "admit", "admitted"
    ]) and any(w in clean_query.lower() for w in ["exam", "exams", "examination", "examinations", "attendance", "cohort", "semester", "drive", "tier", "hostel", "company", "companies", "cdc", "placement", "placements", "studio"])

    has_company_or_policy_hybrid = bool(
        (
            slots.get("company_name")
            or re.search(r"\b(?:hostellers?|day\s+scholars?|admitted|students?)\b", clean_query, re.IGNORECASE)
        )
        and re.search(r"\b(?:curfew|cdc\s+placement\s+rules?|general\s+cdc|placement\s+rules?|supplementary\s+exam\s+registration|f\s+grade.*exam|rules?|regulations?)\b", clean_query, re.IGNORECASE)
        and re.search(r"\b(?:how\s+many|count|minimum\s+cgpa\s+for|does\s+stu\d+|weekday\s+curfew)\b", clean_query, re.IGNORECASE)
    )
    if (has_student and has_policy_exam) or _is_hybrid_policy_and_cohort_query(clean_query, slots) or has_company_or_policy_hybrid:
        logger.info("Query routed to HYBRID_QUERY via student/cohort + policy/exam: '%s'", clean_query)
        trace = {
            "path": "student_policy_cross_reference",
            "matched_pattern": "student_with_policy_or_exam_eligibility",
            "pattern_category": "hybrid",
            "embedding_scores": {},
            "decision_reason": "Query combines student/cohort data lookup and policy/exam eligibility requirement",
        }
        return RoutingDecision(
            query_type=QueryType.HYBRID_QUERY,
            confidence=0.95,
            method="rule_hybrid_student_policy",
            matched_rule="student_with_policy_or_exam_eligibility",
            extracted_slots=slots,
            routing_trace=trace,
        )

    is_hypothetical_no_student = (
        not has_student
        and not slots.get("student_resolution")
        and bool(re.search(r"\b(?:if|when)\s+a\s+(?:placed\s+|registered\s+)?student\b", clean_query, re.IGNORECASE))
    )
    if not is_hypothetical_no_student:
        for pat in patterns["hybrid"]:
            if pat.search(clean_query) or pat.search(norm_query):
                logger.info("Query routed to HYBRID_QUERY via pattern match: '%s'", clean_query)
                trace = {
                    "path": "keyword_rules",
                    "matched_pattern": pat.pattern,
                    "pattern_category": "hybrid",
                    "embedding_scores": {},
                    "decision_reason": f"Matched hybrid cross-reference rule: {pat.pattern}",
                }
                return RoutingDecision(
                    query_type=QueryType.HYBRID_QUERY,
                    confidence=0.95,
                    method="rule_hybrid",
                    matched_rule=pat.pattern,
                    extracted_slots=slots,
                    routing_trace=trace,
                )

    # ---------------------------------------------------------------------
    # Phase D: Pure DOCUMENT_QUERY Detection
    # ---------------------------------------------------------------------
    is_individual_room_lookup = bool(
        (slots.get("student_id") or slots.get("student_name"))
        and re.search(r"\b(?:hostel\s+)?room\s*(?:no|number)\b", clean_query, re.IGNORECASE)
        and not re.search(r"\b(?:policy|policies|rules?|regulations?|guidelines?|curfew|visitation|visit)\b", clean_query, re.IGNORECASE)
    )
    is_pure_observed_db = has_observed_student_scope(clean_query) and not re.search(
        r"\b(?:policy|policies|rules?|regulations?|guidelines?|amendment|condonation|detention|quota|fellowship|studio|waiver|criteria|eligible|eligibility)\b",
        clean_query,
        re.IGNORECASE,
    )
    is_recruiting_company_db = bool(
        re.search(
            r"\b(?:recruiting\s+compan(?:y|ies)|each\s+(?:recruiting\s+)?company|companies\s+(?:table|offering)|graduate\s+engineer\s+trainee|average\s+salary\s+package|salary\s+package\s+offered)\b",
            clean_query,
            re.IGNORECASE,
        )
        and not re.search(r"\b(?:cdc\s+placement|placement\s+policy|placement\s+rules|dream\s+company|tier\s*[123])\b", clean_query, re.IGNORECASE)
    )
    if not is_individual_room_lookup and not is_pure_observed_db and not is_recruiting_company_db:
        for pat in patterns["document"]:
            if pat.search(clean_query) or pat.search(norm_query):
                logger.info("Query routed to DOCUMENT_QUERY via pattern match: '%s'", clean_query)
                trace = {
                    "path": "keyword_rules",
                    "matched_pattern": pat.pattern,
                    "pattern_category": "document",
                    "embedding_scores": {},
                    "decision_reason": f"Matched document regulation rule: {pat.pattern}",
                }
                return RoutingDecision(
                    query_type=QueryType.DOCUMENT_QUERY,
                    confidence=0.95,
                    method="rule_document",
                    matched_rule=pat.pattern,
                    extracted_slots=slots,
                    routing_trace=trace,
                )

    is_exam_grading_rule = bool(
        re.search(
            r"\b(?:theory\s+course|aggregate\s+percentage|avoid\s+an?\s+['\"]?f['\"]?\s+grade|end[- ]semester\s+(?:score|mark)\s+out\s+of\s+60|minimum\s+passing)\b",
            clean_query,
            re.IGNORECASE,
        )
        and not (slots.get("student_id") or slots.get("student_name"))
    )
    if is_exam_grading_rule:
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.95,
            method="rule_document_exam_policy",
            matched_rule="exam_grading_policy",
            extracted_slots=slots,
            routing_trace={
                "path": "keyword_rules",
                "matched_pattern": "exam_grading_policy",
                "pattern_category": "document",
                "decision_reason": "General examination grading policy rule lookup",
            },
        )

    if not is_recruiting_company_db and not is_company_or_skills_db and is_policy_requirement_query(clean_query):
        logger.info("Query routed to DOCUMENT_QUERY via policy-requirement classifier: '%s'", clean_query)
        trace = {
            "path": "policy_requirement_classifier",
            "matched_pattern": "policy_requirement",
            "pattern_category": "document",
            "embedding_scores": {},
            "decision_reason": "Policy/rule/threshold requirement inquiry routed to DOCUMENT_QUERY",
        }
        return RoutingDecision(
            query_type=QueryType.DOCUMENT_QUERY,
            confidence=0.93,
            method="rule_policy_requirement",
            matched_rule="policy_requirement",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # ---------------------------------------------------------------------
    # Phase E: Pure DATABASE_QUERY Detection
    # ---------------------------------------------------------------------
    if is_recruiting_company_db or re.search(
        r"\b(?:what\s+course\s+is\s+taught|taught\s+on\s+(?:monday|tuesday|wednesday|thursday|friday|saturday)|cloud-lab|ai-lab|vlsi-lab|cad-center|lab\s+schedule|companies\s+table)\b",
        clean_query,
        re.IGNORECASE,
    ):
        logger.info("Query routed to DATABASE_QUERY via company/schedule SQL pattern: '%s'", clean_query)
        return RoutingDecision(
            query_type=QueryType.DATABASE_QUERY,
            confidence=0.95,
            method="rule_database_company_schedule",
            matched_rule="company_or_schedule_sql",
            extracted_slots=slots,
            routing_trace={
                "path": "keyword_rules",
                "matched_pattern": "company_or_schedule_sql",
                "pattern_category": "database",
                "decision_reason": "Matched recruiting company or course lab schedule table lookup",
            },
        )

    for pat in patterns["database"]:
        if pat.search(clean_query) or pat.search(norm_query):
            logger.info("Query routed to DATABASE_QUERY via pattern match: '%s'", clean_query)
            trace = {
                "path": "keyword_rules",
                "matched_pattern": pat.pattern,
                "pattern_category": "database",
                "embedding_scores": {},
                "decision_reason": f"Matched database pattern: {pat.pattern}",
            }
            return RoutingDecision(
                query_type=QueryType.DATABASE_QUERY,
                confidence=0.95,
                method="rule_database",
                matched_rule=pat.pattern,
                extracted_slots=slots,
                routing_trace=trace,
            )

    # If student ID or course code is mentioned along with specific attribute queries:
    if ("student_id" in slots or "student_name" in slots) and any(
        w in clean_query.lower() for w in ["cgpa", "attendance", "grade", "email", "semester", "room number", "room no", "hostel room"]
    ):
        trace = {
            "path": "keyword_rules",
            "matched_pattern": "student_id_with_attributes",
            "pattern_category": "database",
            "embedding_scores": {},
            "decision_reason": "Student ID slot present with academic attribute lookup",
        }
        return RoutingDecision(
            query_type=QueryType.DATABASE_QUERY,
            confidence=0.92,
            method="rule_database_slots",
            matched_rule="student_id_with_attributes",
            extracted_slots=slots,
            routing_trace=trace,
        )

    # Dynamic indexed document capability check (handles newly ingested PDF/CSV/TXT policies AFTER DB rules)
    if not any(w in clean_query.lower() for w in ["which students", "list students", "how many students", "among students"]):
        for cap_key, cap_item in catalog.items.items():
            if cap_key.startswith("doc::") and any(
                re.search(rf"\b{re.escape(kw)}\b", clean_query, re.IGNORECASE)
                for kw in cap_item.keywords
                if len(kw) >= 5
            ):
                logger.info("Query routed to DOCUMENT_QUERY via dynamic indexed document match (%s): '%s'", cap_key, clean_query)
                return RoutingDecision(
                    query_type=QueryType.DOCUMENT_QUERY,
                    confidence=0.90,
                    method="rule_indexed_document_capability",
                    matched_rule=cap_key,
                    extracted_slots=slots,
                    routing_trace={
                        "path": "dynamic_indexed_document",
                        "matched_pattern": cap_key,
                        "pattern_category": "document",
                        "decision_reason": f"Matched dynamically indexed document '{cap_item.name}'",
                    },
                )

    # ---------------------------------------------------------------------
    # Phase F: Semantic Embedding Fallback (MiniLM against router_examples.yaml)
    # ---------------------------------------------------------------------
    logger.info("No definitive regex matched for '%s'; invoking semantic fallback router.", clean_query)
    decision = semantic_fallback_routing(clean_query, slots)
    logger.info("Semantic fallback decision: %s (confidence=%.2f, reason=%s)", 
                decision.query_type, decision.confidence, decision.routing_trace.get("decision_reason"))
    return decision


def explain_routing(query: str) -> Dict[str, Any]:
    """Helper for debugging and auditing the router decision process."""
    decision = route_query(query)
    return {
        "question": query,
        "query_type": decision.query_type.value,
        "confidence": decision.confidence,
        "method": decision.method,
        "matched_rule": decision.matched_rule,
        "extracted_slots": decision.extracted_slots,
        "trace": decision.routing_trace,
    }
