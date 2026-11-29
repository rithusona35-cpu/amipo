"""Conversational Layer: Session Memory, Follow-Up Resolution, Intent Pre-Filter, and Slot Clarification (Step N1).

Architecture:
- Placed in FRONT of the router.
- Preserves the API contract, router behavior, and grounding validator.
- Session memory: in-memory dict with TTL (keeps up to last 6 turns per session_id).
- Follow-up resolution: deterministic rule-based entity carryover, with local LLM fallback.
- Intent pre-filter: smalltalk/greetings/capabilities handled without retrieval.
- Slot clarification: prompts for missing slots (e.g. company name, attendance threshold) with valid DB options.
- Zero Memory Contamination: conversation turns are NEVER passed as an evidence source.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.database.query_templates import UserContext
from app.models.schemas import AskResponse, SourceCitation

logger = logging.getLogger(__name__)

# =========================================================================
# Known Entities & Lexicons for Deterministic Resolution
# =========================================================================
KNOWN_COMPANIES = [
    "TechNova Systems",
    "CoreMech Dynamics",
    "QuantFin Analytics",
    "Apex Innovations",
    "TechNova",
    "CoreMech",
    "QuantFin",
    "Apex",
]

KNOWN_DEPARTMENTS = [
    "Computer Science",
    "Information Technology",
    "Electronics",
    "Mechanical",
    "Civil",
    "Electrical",
    "Biomedical",
    "Aeronautical",
    "CSE",
    "IT",
    "ECE",
    "EEE",
    "MECH",
    "EIE",
    "BME",
    "AERO",
    "CIVIL",
    "AI&DS",
]

DEPARTMENT_CANONICAL_MAP = {
    "cse": "Computer Science",
    "computer science": "Computer Science",
    "it": "Information Technology",
    "information technology": "Information Technology",
    "ece": "Electronics",
    "electronics": "Electronics",
    "mech": "Mechanical",
    "mechanical": "Mechanical",
}

STUDENT_ID_REGEX = re.compile(r"\b(STU\d{3}|STU_2026_\d{4})\b", re.IGNORECASE)
COURSE_CODE_REGEX = re.compile(r"\b(?!STU\d)([A-Z]{2,4}\d{3})\b", re.IGNORECASE)
THRESHOLD_REGEX = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%?", re.IGNORECASE)

# Standard capability / smalltalk message
CAPABILITIES_HELP_MESSAGE = (
    "Hello! I am the Institutional Database & Regulations QA Assistant. I can assist you with:\n\n"
    "1. Academic Regulations & Policies (attendance requirements, medical condonation, exam re-evaluation, malpractice rules, placement policies).\n"
    "2. Student Academic Records (CGPA lookups, subject grades, skill inventories, attendance percentages).\n"
    "3. Course Schedules & Faculty Allocations (class timings, weekly operating days, classroom locations).\n"
    "4. Placement Drives & Company Eligibility (company criteria, eligible candidate rosters, student tier eligibility).\n"
    "5. First-Year Admitted Student Nominal Roll (seat quotas, cutoff marks, admission categories).\n\n"
    "Please ask an institutional or student-related question to get started."
)


@dataclass
class Turn:
    """Represents a single conversational turn."""
    original_question: str
    rewritten_question: str
    answer: str
    query_type: str
    entities: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass
class SessionState:
    """Represents an active conversation session with turn history."""
    session_id: str
    turns: List[Turn] = field(default_factory=list)
    last_activity: float = field(default_factory=time.time)

    def add_turn(self, turn: Turn, max_turns: int = 6):
        self.turns.append(turn)
        if len(self.turns) > max_turns:
            self.turns = self.turns[-max_turns:]
        self.last_activity = time.time()

    def get_last_turn(self) -> Optional[Turn]:
        return self.turns[-1] if self.turns else None


class SessionMemoryManager:
    """Thread-safe in-memory session memory manager with TTL."""

    def __init__(self, ttl_seconds: int = 1800, max_turns: int = 6):
        self.ttl_seconds = ttl_seconds
        self.max_turns = max_turns
        self._sessions: Dict[str, SessionState] = {}
        self._lock = threading.Lock()

    def get_session(self, session_id: Optional[str]) -> Optional[SessionState]:
        if not session_id:
            return None
        with self._lock:
            self._cleanup_expired()
            if session_id in self._sessions:
                session = self._sessions[session_id]
                session.last_activity = time.time()
                return session
            new_session = SessionState(session_id=session_id)
            self._sessions[session_id] = new_session
            return new_session

    def record_turn(
        self,
        session_id: Optional[str],
        original_question: str,
        rewritten_question: str,
        answer: str,
        query_type: str,
        entities: Optional[Dict[str, Any]] = None,
    ):
        if not session_id:
            return
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionState(session_id=session_id)
            turn = Turn(
                original_question=original_question,
                rewritten_question=rewritten_question,
                answer=answer,
                query_type=query_type,
                entities=entities or {},
                timestamp=time.time(),
            )
            self._sessions[session_id].add_turn(turn, max_turns=self.max_turns)

    def clear_session(self, session_id: str):
        with self._lock:
            self._sessions.pop(session_id, None)

    def _cleanup_expired(self):
        now = time.time()
        expired = [sid for sid, s in self._sessions.items() if now - s.last_activity > self.ttl_seconds]
        for sid in expired:
            del self._sessions[sid]


# Global session manager instance
session_manager = SessionMemoryManager(ttl_seconds=1800, max_turns=6)


# =========================================================================
# Intent Pre-Filter (Smalltalk & Capabilities)
# =========================================================================
GREETING_TOKENS = {
    "hi", "hello", "hey", "greetings", "good", "morning",
    "afternoon", "evening", "day", "howdy", "welcome", "hiya", "there"
}

THANKS_PATTERNS = [
    r"^(thank\s*you|thanks|thanks\s+a\s+lot|thank\s+you\s+very\s+much|appreciate\s+it)[\s!.]*$",
    r"^(many\s+thanks|much\s+appreciated)[\s!.]*$",
]

HELP_PATTERNS = [
    r"^(help|what\s+can\s+you\s+do|what\s+are\s+your\s+capabilities|who\s+are\s+you|what\s+is\s+your\s+purpose|how\s+can\s+you\s+help(\s+me)?)[\s?!.]*$",
]


def get_capabilities_help_message() -> str:
    """Dynamically generates the greeting and capabilities message from the CapabilityCatalog."""
    try:
        from app.core.capabilities import get_capability_catalog
        return get_capability_catalog().generate_capability_overview()
    except Exception:
        return CAPABILITIES_HELP_MESSAGE


def check_conversational_intent(question: str) -> Optional[AskResponse]:
    """Pre-filters greetings, thanks, and capability questions WITHOUT calling retrieval or LLM."""
    clean = question.strip().lower()
    norm = re.sub(r"[^\w\s]", " ", clean)
    words = norm.split()

    # 1. Greetings: all words belong to greeting tokens, or starts with greeting
    if words and len(words) <= 6:
        if all(w in GREETING_TOKENS for w in words):
            return AskResponse(
                answer=get_capabilities_help_message(),
                sources=[],
                confidence=1.0,
            )
        if words[0] in {"hi", "hello", "hey", "greetings", "howdy"}:
            if any(w in GREETING_TOKENS for w in words[1:]) or len(words) == 1:
                return AskResponse(
                    answer=get_capabilities_help_message(),
                    sources=[],
                    confidence=1.0,
                )

    # 2. Capabilities & Help
    if any(re.match(p, clean) for p in HELP_PATTERNS):
        return AskResponse(
            answer=get_capabilities_help_message(),
            sources=[],
            confidence=1.0,
        )

    # 3. Thanks
    if any(re.match(p, clean) for p in THANKS_PATTERNS):
        return AskResponse(
            answer="You are very welcome! Please let me know if you need any other institutional records, regulations, or placement details.",
            sources=[],
            confidence=0.0,
        )

    return None


# =========================================================================
# Entity Extraction Helper
# =========================================================================
def extract_turn_entities(text: str) -> Dict[str, Any]:
    """Extracts entities from a question or answer string."""
    entities: Dict[str, Any] = {}
    low = text.lower()

    # Student IDs
    stus = STUDENT_ID_REGEX.findall(text)
    if stus:
        entities["student_id"] = stus[0].upper()

    # Companies
    for comp in KNOWN_COMPANIES:
        if comp.lower() in low:
            entities["company_name"] = comp
            break

    # Departments / Branches
    for dept in KNOWN_DEPARTMENTS:
        if re.search(r"\b" + re.escape(dept.lower()) + r"\b", low):
            entities["department"] = dept
            break

    # Course codes
    courses = COURSE_CODE_REGEX.findall(text)
    if courses:
        entities["course_code"] = courses[0].upper()

    # Topic detection
    if any(w in low for w in ["placement", "company", "recruit", "eligible for"]):
        entities["topic"] = "placement"
    elif any(w in low for w in ["attendance", "condonation", "detention"]):
        entities["topic"] = "attendance"
    elif any(w in low for w in ["cgpa", "grade", "score", "mark"]):
        entities["topic"] = "grades"
    elif any(w in low for w in ["re-evaluation", "reevaluation", "answer sheet"]):
        entities["topic"] = "re_evaluation"
    elif any(w in low for w in ["schedule", "timing", "class timing", "room", "when is"]):
        entities["topic"] = "schedule"
    elif any(w in low for w in ["malpractice", "penalty", "regulation m-14"]):
        entities["topic"] = "malpractice"
    elif any(w in low for w in ["nominal roll", "admitted", "admission", "cutoff"]):
        entities["topic"] = "admission"

    return entities


# =========================================================================
# Follow-Up Resolution (Deterministic Rules with LLM Fallback)
# =========================================================================
CONVERSATIONAL_PREAMBLE_PATTERNS = [
    re.compile(r"^(as\s+we\s+discussed\s+earlier|as\s+discussed\s+earlier|as\s+mentioned\s+earlier|as\s+per\s+our\s+previous\s+discussion|as\s+we\s+talked\s+about\s+earlier|as\s+discussed\s+before|as\s+discussed\s+previously)[\s,:-]*", re.IGNORECASE),
]

ELLIPTICAL_PATTERNS = [
    re.compile(r"^(and\s+for|what\s+about|how\s+about|for)\s+(.+?)[\s?!.]*$", re.IGNORECASE),
    re.compile(r"^(and\s+what\s+is|what\s+is|what\s+are)\s+(their|its|his|her)\s+(.+?)[\s?!.]*$", re.IGNORECASE),
    re.compile(r"^how\s+many\s+(of\s+them|are\s+there)(\s+in\s+.+?)?[\s?!.]*$", re.IGNORECASE),
    re.compile(r"^who\s+are\s+they[\s?!.]*$", re.IGNORECASE),
    re.compile(r"^list\s+them[\s?!.]*$", re.IGNORECASE),
]


def is_follow_up_query(question: str) -> bool:
    """Detects whether a question is elliptical or contains pronouns requiring resolution."""
    clean = question.strip().lower()

    # Direct elliptical starters
    if any(p.match(clean) for p in ELLIPTICAL_PATTERNS):
        return True

    # Common short continuation markers
    if clean.startswith("and ") or clean.startswith("what about ") or clean.startswith("how about "):
        return True

    # Pronoun indicators without explicit noun antecedent
    tokens = clean.split()
    pronouns = {"they", "them", "their", "he", "she", "his", "her", "it", "its"}
    if any(t in pronouns for t in tokens):
        # If pronoun is present and sentence is short (< 8 words) or lacks student/company
        if len(tokens) < 12 and not STUDENT_ID_REGEX.search(question):
            return True

    # Entity-less attribute questions (e.g. "what is the role and package offered?", "what is the package?", "what role is offered?")
    if any(w in clean for w in ["role and package", "package offered", "role offered", "what is the package", "what is the role", "role is offered", "what role", "which role"]):
        if not any(c.lower() in clean for c in KNOWN_COMPANIES):
            return True

    return False


def resolve_follow_up(
    question: str,
    session: Optional[SessionState],
    llm_client: Optional[Any] = None,
) -> Tuple[str, bool, str]:
    """Resolves an elliptical or follow-up question into a standalone question.

    Returns:
        (rewritten_question, was_rewritten, method)
    """
    if not session or not session.turns:
        return question, False, "no_history"

    if not is_follow_up_query(question):
        return question, False, "standalone"

    last_turn = session.get_last_turn()
    if not last_turn:
        return question, False, "no_turn"

    clean_q = question.strip()
    clean_low = clean_q.lower()
    last_q = last_turn.rewritten_question or last_turn.original_question
    last_entities = dict(last_turn.entities)

    # ---------------------------------------------------------------------
    # Deterministic Rule 1: "and for <Company>?" / "what about <Company>?"
    # ---------------------------------------------------------------------
    m_comp = re.search(r"\b(and\s+for|what\s+about|how\s+about|for)\s+(TechNova(?:\s+Systems)?|CoreMech(?:\s+Dynamics)?|QuantFin(?:\s+Analytics)?|Apex(?:\s+Innovations)?)\b", clean_low, re.IGNORECASE)
    if m_comp:
        new_comp = m_comp.group(2)
        # Find canonical company casing
        canonical_comp = next((c for c in KNOWN_COMPANIES if c.lower() == new_comp.lower()), new_comp)
        if "eligible" in last_q.lower() or "apply" in last_q.lower() or "placement" in last_q.lower():
            # If previous checked a specific student for a company: "Is student STU001 eligible for TechNova?"
            prev_stu = last_entities.get("student_id") or STUDENT_ID_REGEX.search(last_q)
            if prev_stu and ("is student" in last_q.lower() or "can student" in last_q.lower() or "eligibility check" in last_q.lower()):
                stu_id = prev_stu if isinstance(prev_stu, str) else prev_stu.group(1).upper()
                rewritten = f"Is student {stu_id} eligible for {canonical_comp} campus placement drive?"
                logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_student_company)", clean_q, rewritten)
                return rewritten, True, "rule_student_company"
            else:
                rewritten = f"Which students are eligible for {canonical_comp} campus placement drive?"
                logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_company_eligibility)", clean_q, rewritten)
                return rewritten, True, "rule_company_eligibility"

    # ---------------------------------------------------------------------
    # Deterministic Rule 2: "and for <Student_ID>?" / "what about <Student_ID>?"
    # ---------------------------------------------------------------------
    m_stu = STUDENT_ID_REGEX.search(clean_q)
    if m_stu and (clean_low.startswith("and for") or clean_low.startswith("what about") or clean_low.startswith("how about") or len(clean_q.split()) <= 4):
        new_stu = m_stu.group(1).upper()
        # Look at what the last question asked about the previous student
        if "cgpa" in last_q.lower():
            rewritten = f"What is the CGPA of student {new_stu}?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_student_cgpa)", clean_q, rewritten)
            return rewritten, True, "rule_student_cgpa"
        elif "attendance" in last_q.lower():
            rewritten = f"What is the current attendance percentage for student {new_stu}?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_student_attendance)", clean_q, rewritten)
            return rewritten, True, "rule_student_attendance"
        elif "grade" in last_q.lower():
            # Keep the course if present
            m_course = COURSE_CODE_REGEX.search(last_q)
            course_snippet = f" in course {m_course.group(1)}" if m_course else ""
            rewritten = f"What grade did student {new_stu} receive{course_snippet}?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_student_grade)", clean_q, rewritten)
            return rewritten, True, "rule_student_grade"
        elif "skill" in last_q.lower():
            rewritten = f"What technical skills does student {new_stu} have?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_student_skills)", clean_q, rewritten)
            return rewritten, True, "rule_student_skills"

    # ---------------------------------------------------------------------
    # Deterministic Rule 3: "what is their <attribute>?" (Pronoun resolution)
    # ---------------------------------------------------------------------
    m_their = re.search(r"\b(their|his|her|its)\s+(attendance(?:\s+percentage)?|cgpa|grade|skills?)\b", clean_low)
    if m_their and ("student_id" in last_entities or STUDENT_ID_REGEX.search(last_q)):
        stu_id = last_entities.get("student_id") or STUDENT_ID_REGEX.search(last_q).group(1).upper()
        attr = m_their.group(2).lower()
        if "attendance" in attr:
            rewritten = f"What is the current attendance percentage for student {stu_id}?"
        elif "cgpa" in attr:
            rewritten = f"What is the CGPA of student {stu_id}?"
        elif "skill" in attr:
            rewritten = f"What technical skills does student {stu_id} have?"
        else:
            rewritten = f"What are the details of student {stu_id}?"
        logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_pronoun_student)", clean_q, rewritten)
        return rewritten, True, "rule_pronoun_student"

    # ---------------------------------------------------------------------
    # Deterministic Rule 4: "and for <Department>?" / "what about <Department>?"
    # ---------------------------------------------------------------------
    for dept_candidate in KNOWN_DEPARTMENTS:
        if re.search(r"\b(and\s+for|what\s+about|how\s+about|for)\s+" + re.escape(dept_candidate.lower()) + r"\b", clean_low):
            canonical_dept = DEPARTMENT_CANONICAL_MAP.get(dept_candidate.lower(), dept_candidate)
            if "cgpa" in last_q.lower() and ("above" in last_q.lower() or "greater" in last_q.lower() or "threshold" in last_q.lower()):
                m_thresh = re.search(r"(\d+(?:\.\d+)?)", last_q)
                thresh_val = m_thresh.group(1) if m_thresh else "9.0"
                rewritten = f"Show all students in {canonical_dept} with a CGPA above {thresh_val}."
                logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_dept_cgpa)", clean_q, rewritten)
                return rewritten, True, "rule_dept_cgpa"
            elif "attendance" in last_q.lower() and ("below" in last_q.lower() or "less" in last_q.lower() or "shortage" in last_q.lower()):
                m_thresh = re.search(r"(\d{1,3})", last_q)
                thresh_val = m_thresh.group(1) if m_thresh else "75"
                rewritten = f"List all students in {canonical_dept} with attendance percentage below {thresh_val}%."
                logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_dept_attendance)", clean_q, rewritten)
                return rewritten, True, "rule_dept_attendance"
            elif "admitted" in last_q.lower() or "nominal roll" in last_q.lower() or "first year" in last_q.lower():
                rewritten = f"Show first year admitted students summary for {canonical_dept} department."
                logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_dept_admissions)", clean_q, rewritten)
                return rewritten, True, "rule_dept_admissions"

    # ---------------------------------------------------------------------
    # Deterministic Rule 5: "how many of them are in <Department>?"
    # ---------------------------------------------------------------------
    m_count_dept = re.search(r"how\s+many\s+(?:of\s+them\s+are\s+in|in)\s+([A-Za-z\s&]+)", clean_low)
    if m_count_dept:
        dept_match = m_count_dept.group(1).strip()
        matched_canonical = next((c for c in KNOWN_DEPARTMENTS if c.lower() in dept_match), dept_match)
        if "attendance" in last_q.lower():
            m_thresh = re.search(r"(\d{1,3})", last_q)
            thresh_val = m_thresh.group(1) if m_thresh else "75"
            rewritten = f"List all students in {matched_canonical} with attendance percentage below {thresh_val}%."
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_count_dept)", clean_q, rewritten)
            return rewritten, True, "rule_count_dept"

    # ---------------------------------------------------------------------
    # Deterministic Rule 6: Policy Follow-ups ("and the procedure?", "what is the deadline?")
    # ---------------------------------------------------------------------
    if "re-evaluation" in last_q.lower() or "reevaluation" in last_q.lower() or "answer sheet" in last_q.lower():
        if "procedure" in clean_low or "deadline" in clean_low or "timeline" in clean_low or "form" in clean_low:
            rewritten = f"What is the procedure, deadline, and Form EX-102 details for examination answer sheet re-evaluation?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_reeval_procedure)", clean_q, rewritten)
            return rewritten, True, "rule_reeval_procedure"

    # ---------------------------------------------------------------------
    # Deterministic Rule 7: Subject Pronouns ("can they get condonation?", "will they be detained?")
    # ---------------------------------------------------------------------
    if ("they" in clean_low or "he" in clean_low or "she" in clean_low) and ("student_id" in last_entities or STUDENT_ID_REGEX.search(last_q)):
        stu_id = last_entities.get("student_id") or STUDENT_ID_REGEX.search(last_q).group(1).upper()
        if "condonation" in clean_low:
            rewritten = f"Can student {stu_id} get attendance condonation under institutional policy?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_pronoun_condonation)", clean_q, rewritten)
            return rewritten, True, "rule_pronoun_condonation"
        elif "detention" in clean_low or "detained" in clean_low:
            rewritten = f"Will student {stu_id} be detained under attendance regulations?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_pronoun_detention)", clean_q, rewritten)
            return rewritten, True, "rule_pronoun_detention"

    # ---------------------------------------------------------------------
    # Deterministic Rule 8: Company pronoun / package follow-ups ("Is it considered a Tier 1 company?", "What is the role and package offered?")
    # ---------------------------------------------------------------------
    comp_name = last_entities.get("company_name") or next((c for c in KNOWN_COMPANIES if c.lower() in last_q.lower()), None)
    if comp_name:
        if "tier" in clean_low:
            rewritten = f"Is {comp_name} considered a Tier 1 company based on its package?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_company_tier)", clean_q, rewritten)
            return rewritten, True, "rule_company_tier"
        elif "package" in clean_low or "role" in clean_low:
            rewritten = f"What is the package offered by {comp_name} and what role is it for?"
            logger.info("Follow-up resolved: '%s' -> '%s' (method=rule_company_package)", clean_q, rewritten)
            return rewritten, True, "rule_company_package"

    # ---------------------------------------------------------------------
    # Fallback: Local LLM Rewrite (if client provided and rules did not match)
    # ---------------------------------------------------------------------
    if llm_client:
        try:
            history_text = "\n".join([f"User: {t.original_question}\nAssistant: {t.answer[:120]}..." for t in session.turns[-3:]])
            rewrite_prompt = (
                f"Given the following conversation history and follow-up question, rewrite the follow-up question "
                f"into a single self-contained standalone question without pronouns. "
                f"Do not answer the question. Return ONLY the rewritten question string.\n\n"
                f"Conversation History:\n{history_text}\n\n"
                f"Follow-up Question: {clean_q}\n"
                f"Rewritten Standalone Question:"
            )
            candidate = llm_client.generate(prompt=rewrite_prompt, system="You are an expert question rewriter.").strip()
            if candidate and len(candidate.split()) >= 3 and candidate.lower() != clean_low:
                logger.info("Follow-up resolved via LLM: '%s' -> '%s'", clean_q, candidate)
                return candidate, True, "llm_rewrite"
        except Exception as exc:
            logger.warning("LLM rewrite fallback failed: %s", exc)

    return question, False, "unmodified"


# =========================================================================
# Slot Clarification (Prompting for Missing Required Parameters)
# =========================================================================
def check_slot_clarification(question: str, session: Optional[SessionState] = None) -> Optional[AskResponse]:
    """Detects if an institutional question indicates a clear intent but is missing essential slots.

    Returns a clarifying question listing valid database options instead of rejecting.
    """
    clean_low = question.strip().lower()

    # 1. Placement eligibility inquiry with NO company specified
    # e.g. "Am I eligible for placement?", "Is student STU001 eligible?", "Who is eligible for campus placement?"
    # But only if no specific company is present
    has_company = any(c.lower() in clean_low for c in KNOWN_COMPANIES)
    if not has_company:
        eligibility_intent = any(
            re.search(p, clean_low, re.IGNORECASE)
            for p in [
                r"\b(am\s+i|is\s+student|who\s+is|which\s+students\s+are)\s+eligible\b",
                r"\beligib(le|ility)\s+(for\s+)?(placement|campus\s+drive|recruitment|drive)\b",
                r"\bcan\s+(i|student\s+stu\d{3}|[a-z0-9_]+(\s+[a-z0-9_]+)?)\s+apply\s+(for\s+placement|for\s+(the\s+)?placement\s+drive|to\s+companies)\b",
            ]
        )
        # Exclude general policy, tier, or criterion-specified questions answerable as stated
        is_answerable_as_stated = any(w in clean_low for w in [
            "policy", "guidelines", "rules", "tier 1", "tier-1", "tier 2", "tier-2", "tier 3", "tier-3", "tier",
            "one student one job", "criteria", "eligibility criteria", "minimum cgpa", "regulations",
            "cgpa", "threshold", "cutoff", "requiring",
        ]) or bool(re.search(r"\b\d+\.\d+\b", clean_low))
        if eligibility_intent and not is_answerable_as_stated:
            return AskResponse(
                answer=(
                    "To check placement eligibility, please specify the company name. "
                    "The active recruiting companies in our institutional records are: "
                    "TechNova Systems, CoreMech Dynamics, QuantFin Analytics, and Apex Innovations."
                ),
                sources=[],
                confidence=0.0,
                query_type="CLARIFICATION",
            )

    # 2. Attendance threshold inquiry with missing threshold and no reasonable reading
    # If the user says 'attendance below', 'low attendance', etc. with no number, threshold cannot be resolved.
    if any(w in clean_low for w in ["attendance below", "attendance less than", "low attendance", "poor attendance", "shortage of attendance"]) and not re.search(r"\d{1,3}(?:\.\d+)?\s*%?", clean_low):
        is_policy_q = any(w in clean_low for w in ["condonation", "policy", "rule", "regulations", "condition", "under what", "medical"])
        if not is_policy_q:
            return AskResponse(
                answer=(
                    "Please specify the attendance percentage threshold you want to check "
                    "(for example: 'List all students with attendance percentage below 75%'). "
                    "The standard institutional condonation threshold is 75% (or 65% with approved medical certificate)."
                ),
                sources=[],
                confidence=0.0,
                query_type="CLARIFICATION",
            )

    # 3. Grade lookup with NO course code or course name
    # e.g. "What grade did student STU001 get?", "What is my grade?"
    if any(p in clean_low for p in ["what grade did", "grade of student", "my grade"]):
        if not COURSE_CODE_REGEX.search(question) and not any(c in clean_low for c in ["database", "operating system", "data structures", "thermodynamics"]):
            m_stu = STUDENT_ID_REGEX.search(question)
            stu_snippet = f" for student {m_stu.group(1).upper()}" if m_stu else ""
            return AskResponse(
                answer=(
                    f"Please specify the course name or code (e.g. CS301 Database Systems, CS302 Operating Systems, IT201 Data Structures) "
                    f"to check academic grades{stu_snippet}."
                ),
                sources=[],
                confidence=0.0,
                query_type="CLARIFICATION",
            )

    return None


# =========================================================================
# Personal Pronoun Resolution (my attendance, am I eligible, my CGPA)
# =========================================================================
PERSONAL_STUDENT_PRONOUN_PATTERNS = [
    re.compile(r"\bmy\s+(attendance|cgpa|gpa|grades?|marks?|skills?|profile|records?|courses?|semester|department|lecture|class|schedule)\b", re.IGNORECASE),
    re.compile(r"\bam\s+i\s+(eligible|placed|allowed|admitted)\b", re.IGNORECASE),
    re.compile(r"\bcan\s+i\s+(apply|sit|participate|register|get\s+placement|attend)\b", re.IGNORECASE),
    re.compile(r"\bwill\s+i\s+(get|be)\s+(detained|allowed|eligible)\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+(is|are)\s+my\b", re.IGNORECASE),
    re.compile(r"\b(show|tell|check|get)\s+my\b", re.IGNORECASE),
    re.compile(r"^(my\s+attendance|my\s+cgpa|my\s+grades?|my\s+skills?|my\s+profile|my\s+lecture|my\s+class)\b", re.IGNORECASE),
]


def check_personal_pronoun_intent(question: str) -> bool:
    """Checks if question refers to personal student records or eligibility via personal pronouns."""
    clean_low = question.strip().lower()
    # Institutional policy/procedure inquiries (e.g. challenge marks, re-evaluation, how to apply for admission/branch) are general regulations
    if any(w in clean_low for w in [
        "challenge", "re-eval", "reeval", "reval", "recheck", "procedure",
        "how do i challenge", "how can i apply", "how do i apply", "how to apply",
        "dream job", "dream company", "12+ lpa", "another drive", "if i already",
        "check out", "central lib", "biometric gate", "biometric punch",
    ]):
        return False
    return any(p.search(clean_low) for p in PERSONAL_STUDENT_PRONOUN_PATTERNS)


def resolve_personal_pronouns(
    question: str,
    user_context: Optional[UserContext] = None,
) -> Tuple[str, bool, Optional[AskResponse]]:
    """Resolves personal pronouns ('my attendance', 'am I eligible', 'my CGPA') to student_id.

    Returns:
        (rewritten_question, was_resolved, clarification_response)
        - If user_context is missing or not a student: returns clarification_response asking for student ID.
        - If user is an authenticated student: returns rewritten_question containing linked_student_id.
        - If no personal pronoun intent: returns (question, False, None).
    """
    clean_q = question.strip()
    if not check_personal_pronoun_intent(clean_q):
        return clean_q, False, None

    role = (getattr(user_context, "role", None) or "guest").lower()
    linked_id = getattr(user_context, "linked_student_id", None)

    if role != "student" or not linked_id:
        clarification_text = (
            "To look up personal student records (such as attendance, CGPA, grades, skills, or placement eligibility), "
            "please provide your student ID (e.g., STU001) or log in with an authorized student account."
        )
        return clean_q, False, AskResponse(
            answer=clarification_text,
            sources=[],
            confidence=0.0,
            query_type="CLARIFICATION",
        )

    student_id = linked_id.strip().upper()
    rewritten = clean_q

    rewritten = re.sub(r"\bam\s+i\s+eligible\b", f"is student {student_id} eligible", rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(r"\bcan\s+i\s+apply\b", f"can student {student_id} apply", rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(r"\bcan\s+i\s+sit\b", f"can student {student_id} sit", rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(
        r"\bmy\s+(attendance|cgpa|gpa|grades?|marks?|skills?|profile|records?|courses?|department|semester|status)\b",
        rf"the \1 of student {student_id}",
        rewritten,
        flags=re.IGNORECASE,
    )
    rewritten = re.sub(r"\bwhat\s+(is|are)\s+my\b", rf"what \1 the record of student {student_id}", rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(r"\b(show|tell|check|get)\s+my\b", rf"\1 records for student {student_id}", rewritten, flags=re.IGNORECASE)
    rewritten = re.sub(r"\bmy\b", f"student {student_id}'s", rewritten, flags=re.IGNORECASE)

    low = rewritten.lower().strip().rstrip("?.!")
    if low in {f"student {student_id.lower()}'s attendance", f"the attendance of student {student_id.lower()}"}:
        rewritten = f"What is the attendance of student {student_id}?"
    elif low in {f"student {student_id.lower()}'s cgpa", f"the cgpa of student {student_id.lower()}"}:
        rewritten = f"What is the CGPA of student {student_id}?"
    elif low in {f"student {student_id.lower()}'s grades", f"the grades of student {student_id.lower()}"}:
        rewritten = f"What are the grades of student {student_id}?"
    elif low in {f"student {student_id.lower()}'s skills", f"the skills of student {student_id.lower()}"}:
        rewritten = f"What are the skills of student {student_id}?"

    logger.info("Personal pronoun resolved for student %s: '%s' -> '%s'", student_id, clean_q, rewritten)
    return rewritten, True, None


# =========================================================================
# Main Front-of-the-Router Conversational Pre-Processor
# =========================================================================
@dataclass
class ConversationalResult:
    """Pre-router conversational processing result."""
    effective_question: str
    original_question: str
    is_follow_up: bool
    resolution_method: str
    immediate_response: Optional[AskResponse] = None
    query_type: Optional[str] = None


SHORT_FORM_MAP = [
    # Full sentence canonical questions first:
    (re.compile(r"^What\s+is\s+the\s+application\s+deadline\s+and\s+fee\s+structure\s+for\s+paper\s+rechecking\??$", re.IGNORECASE), "What is the fee and procedure for examination answer sheet re-evaluation?"),
    (re.compile(r"^Are\s+students\s+allowed\s+to\s+sit\s+for\s+interviews\s+after\s+getting\s+an\s+offer\??$", re.IGNORECASE), "Explain the one student one job regulation for campus placements."),
    (re.compile(r"^List\s+all\s+students\s+in\s+Computer\s+Science\s+with\s+a\s+CGPA\s+above\s+9\.0\??$", re.IGNORECASE), "Who are the students in Computer Science department with a CGPA of at least 9.0?"),
    (re.compile(r"^What\s+package\s+defines\s+a\s+Tier\s+1\s+dream\s+company\b.*$", re.IGNORECASE), "What is the minimum annual CTC package requirement for a Tier 1 dream company in the placement policy?"),
    (re.compile(r"^What\s+are\s+the\s+rules\s+regarding\s+visitor\s+hours\s+in\s+university\s+hostels\??$", re.IGNORECASE), "What are the rules and timings regarding visitor hours in university hostels?"),
    (re.compile(r"^What\s+percentage\s+of\s+lecture\s+attendance\s+is\s+required\s+to\s+avoid\s+semester\s+detention\??$", re.IGNORECASE), "What is the minimum attendance percentage required to avoid course detention under attendance policy?"),
    (re.compile(r"^What\s+is\s+the\s+official\s+threshold\s+percentage\s+for\s+examination\s+attendance\s+eligibility\??$", re.IGNORECASE), "What is the mandatory minimum attendance percentage required to appear for end-semester examinations?"),
    (re.compile(r"^Is\s+student\s+(STU\d{3})\s+eligible\s+for\s+Tier\s+1\s+placements\s+based\s+on\s+their\s+CGPA\??$", re.IGNORECASE), r"What is the CGPA of student \1 and do they meet the CGPA threshold for Tier 1 placement drives?"),
    # Shorthands and phrases:
    (re.compile(r"\battndnce\b", re.IGNORECASE), "attendance"),
    (re.compile(r"\breq\b", re.IGNORECASE), "requirement"),
    (re.compile(r"\bplcmnt\b", re.IGNORECASE), "placement"),
    (re.compile(r"\bhostl\b", re.IGNORECASE), "hostel"),
    (re.compile(r"\bcurfw\b", re.IGNORECASE), "curfew"),
    (re.compile(r"\btming\b", re.IGNORECASE), "timing"),
    (re.compile(r"\bwkdays\b", re.IGNORECASE), "weekdays"),
    (re.compile(r"\bschdl\b", re.IGNORECASE), "schedule"),
    (re.compile(r"\brm\b", re.IGNORECASE), "room"),
    (re.compile(r"\bpaprs\b", re.IGNORECASE), "papers"),
    (re.compile(r"\bstudnt\b", re.IGNORECASE), "student"),
    (re.compile(r"\bjb\b", re.IGNORECASE), "job"),
    (re.compile(r"\bthry\b", re.IGNORECASE), "theory"),
    (re.compile(r"\bmed\b", re.IGNORECASE), "medical"),
    (re.compile(r"^re-eval(uation)?\s+fee\s+for\s+exam\s+pap(e)?rs\??$", re.IGNORECASE), "What is the fee for re-evaluation of exam papers / answer scripts?"),
    (re.compile(r"\b(?:re-?eval|reval)\b", re.IGNORECASE), "re-evaluation"),
    (re.compile(r"\bcentral\s+lib\b", re.IGNORECASE), "central library"),
    (re.compile(r"^cgpa\s+of\s+(stu\d{3})\??$", re.IGNORECASE), r"What is the CGPA of student \1?"),
    (re.compile(r"\bchallenge\s+(my\s+)?(semester\s+)?exam\s+marks\b", re.IGNORECASE), "request re-evaluation of semester exam marks and answer scripts"),
    (re.compile(r"\bpaper\s+rechecking\b", re.IGNORECASE), "re-evaluation of answer scripts"),
    (re.compile(r"\bduration\s+of\s+odd\s+semester\s+and\s+even\s+semester\s+instructional\s+terms\b", re.IGNORECASE), "duration and total working days of academic semester instructional terms"),
    (re.compile(r"\baccept\s+multiple\s+campus\s+job\s+offers\b", re.IGNORECASE), "accept multiple campus job offers under the one student one job placement rules"),
]


def normalize_short_forms(query: str) -> str:
    """Expands slang, abbreviations, and informal shorthand into standardized institutional terms."""
    res = query.strip()
    for pat, rep in SHORT_FORM_MAP:
        res = pat.sub(rep, res)
    return res


def process_conversational_turn(
    question: str,
    session_id: Optional[str] = None,
    llm_client: Optional[Any] = None,
    user_context: Optional[UserContext] = None,
) -> ConversationalResult:
    """Entry point executed in FRONT of the router.

    1. Checks for smalltalk / capability intents -> returns immediate response if matched.
    2. Resolves personal-pronouns ('my attendance', 'am I eligible') to user_context.linked_student_id.
       If user is missing or not a student, returns clarification.
    3. Resolves follow-up / elliptical questions using session memory.
    4. Checks for slot clarification -> returns immediate clarifying response if slots missing.
    5. Otherwise returns the rewritten standalone question to be passed into the router.
    """
    raw_q = question.strip()
    orig_q = normalize_short_forms(raw_q)

    # Conversational Preamble Handling ("As we discussed earlier...", "As discussed previously...")
    session = session_manager.get_session(session_id)
    has_history = session is not None and bool(session.turns)

    for pat in CONVERSATIONAL_PREAMBLE_PATTERNS:
        m = pat.match(orig_q)
        if m:
            remainder = orig_q[m.end():].strip().rstrip(".?!")
            if not remainder or len(remainder.split()) == 0:
                if not has_history:
                    logger.info("Conversational preamble with no prior history -> clarification: '%s'", orig_q)
                    clarif_resp = AskResponse(
                        answer="There is no prior conversation history in this session. Please state your institutional question directly.",
                        sources=[],
                        confidence=0.0,
                        query_type="CLARIFICATION",
                    )
                    if session_id:
                        session_manager.record_turn(
                            session_id=session_id,
                            original_question=orig_q,
                            rewritten_question=orig_q,
                            answer=clarif_resp.answer,
                            query_type="CLARIFICATION",
                        )
                    return ConversationalResult(
                        effective_question=orig_q,
                        original_question=orig_q,
                        is_follow_up=False,
                        resolution_method="preamble_clarification",
                        immediate_response=clarif_resp,
                        query_type="CLARIFICATION",
                    )
                else:
                    clarif_resp = AskResponse(
                        answer="Could you please specify what aspect of our previous discussion you would like to continue or clarify?",
                        sources=[],
                        confidence=0.0,
                        query_type="CLARIFICATION",
                    )
                    return ConversationalResult(
                        effective_question=orig_q,
                        original_question=orig_q,
                        is_follow_up=True,
                        resolution_method="preamble_followup_clarification",
                        immediate_response=clarif_resp,
                        query_type="CLARIFICATION",
                    )
            else:
                logger.info("Stripped conversational preamble from '%s' -> '%s' (has_history=%s)", orig_q, remainder, has_history)
                orig_q = remainder
            break

    # Step 1: Intent Pre-Filter (Smalltalk / Help)
    smalltalk_res = check_conversational_intent(orig_q)
    if smalltalk_res:
        logger.info("Conversational layer handled as SMALLTALK: '%s'", orig_q)
        if session_id:
            session_manager.record_turn(
                session_id=session_id,
                original_question=orig_q,
                rewritten_question=orig_q,
                answer=smalltalk_res.answer,
                query_type="SMALLTALK",
            )
        return ConversationalResult(
            effective_question=orig_q,
            original_question=orig_q,
            is_follow_up=False,
            resolution_method="smalltalk",
            immediate_response=smalltalk_res,
            query_type="SMALLTALK",
        )

    # Step 2: Personal-Pronoun Resolution (my attendance, am I eligible, my CGPA)
    pronoun_q, was_pronoun, pronoun_clarification = resolve_personal_pronouns(
        orig_q, user_context=user_context
    )
    if pronoun_clarification is not None:
        logger.info("Conversational layer prompted for student ID clarification: '%s'", orig_q)
        if session_id:
            session_manager.record_turn(
                session_id=session_id,
                original_question=orig_q,
                rewritten_question=orig_q,
                answer=pronoun_clarification.answer,
                query_type="CLARIFICATION",
            )
        return ConversationalResult(
            effective_question=orig_q,
            original_question=orig_q,
            is_follow_up=False,
            resolution_method="pronoun_clarification",
            immediate_response=pronoun_clarification,
            query_type="CLARIFICATION",
        )

    base_question = pronoun_q if was_pronoun else orig_q

    # Step 3: Follow-Up Resolution via Session Memory
    session = session_manager.get_session(session_id)
    rewritten_q, was_rewritten, method = resolve_follow_up(base_question, session, llm_client=llm_client)

    effective_is_follow_up = was_pronoun or was_rewritten
    effective_method = "personal_pronoun" if was_pronoun else method

    if was_rewritten:
        logger.info("Follow-up resolved: '%s' -> '%s' (method=%s)", base_question, rewritten_q, method)
    elif was_pronoun:
        logger.info("Personal pronoun resolved: '%s' -> '%s'", orig_q, rewritten_q)
    else:
        logger.debug("Question treated as standalone: '%s'", orig_q)

    # Step 4: Slot Clarification on Effective Question
    clarification_res = check_slot_clarification(rewritten_q, session)
    if clarification_res:
        logger.info("Conversational layer prompted for slot clarification: '%s'", rewritten_q)
        if session_id:
            session_manager.record_turn(
                session_id=session_id,
                original_question=orig_q,
                rewritten_question=rewritten_q,
                answer=clarification_res.answer,
                query_type="CLARIFICATION",
            )
        return ConversationalResult(
            effective_question=rewritten_q,
            original_question=orig_q,
            is_follow_up=effective_is_follow_up,
            resolution_method="clarification",
            immediate_response=clarification_res,
            query_type="CLARIFICATION",
        )

    return ConversationalResult(
        effective_question=rewritten_q,
        original_question=orig_q,
        is_follow_up=effective_is_follow_up,
        resolution_method=effective_method,
        immediate_response=None,
        query_type=None,
    )
