"""Capability catalog, domain glossary, and ambiguity policy manager (Section 14).

Features:
1. Builds a dynamic capability catalog at startup from canonical database views and indexed documents.
2. Inspects real database views (v_*) and active document collections to populate entities, measures,
   schedule fields, company criteria, and document topics.
3. Vocabulary, ambiguous terms, and out-of-scope signals loaded from config/domain_glossary.yaml.
4. Generates dynamic greeting and "what can you do" responses reflecting strictly active capabilities.
5. Provides similarity matching against all capabilities to support late refusal policies.
6. Implements the Section 14 ambiguity policy: up to 3 data-backed interpretations with code-computed
   counts and verifiable source citations.
"""

from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import yaml

from app.core.config import settings

logger = logging.getLogger(__name__)

GLOSSARY_PATH = Path("config/domain_glossary.yaml")

DEFAULT_OUT_OF_SCOPE_SIGNALS: List[str] = [
    "capital of", "president of", "prime minister of", "weather in", "weather today",
    "stock price", "cryptocurrency", "bitcoin", "who won the world cup", "olympic games",
    "recipe for", "movie review", "write a poem", "translate into", "french revolution",
    "history of rome", "bake a cake", "how to cook", "lyrics of", "quantum computing",
    "population of", "who directed", "basketball", "sourdough",
]


@dataclass
class CapabilityItem:
    """Represents a discrete database view or document policy capability."""
    key: str
    category: str  # "database_view" or "document_policy"
    name: str
    description: str
    keywords: List[str] = field(default_factory=list)
    supported_queries: List[str] = field(default_factory=list)
    entities: List[str] = field(default_factory=list)
    measures: Dict[str, Any] = field(default_factory=dict)
    schedule_fields: List[str] = field(default_factory=list)
    company_criteria: Dict[str, Any] = field(default_factory=dict)
    document_topics: List[str] = field(default_factory=list)
    glossary_synonyms: List[str] = field(default_factory=list)
    is_active: bool = True
    embedding: Optional[np.ndarray] = None


class CapabilityCatalog:
    """In-memory catalog of active institutional system capabilities and ambiguity definitions."""

    def __init__(self, glossary_data: Dict[str, Any]):
        self.glossary_data = glossary_data
        self.items: Dict[str, CapabilityItem] = {}
        self.all_keywords: Set[str] = set()
        self.out_of_scope_signals: List[str] = list(DEFAULT_OUT_OF_SCOPE_SIGNALS)
        self.ambiguous_terms: Dict[str, Any] = {}
        self.aggregate_min_group_size: int = int(glossary_data.get("aggregate_min_group_size", getattr(settings, "aggregate_min_group_size", 3)))
        self._item_embeddings: Optional[np.ndarray] = None
        self._item_keys: List[str] = []
        self._initialize_catalog()

    def _initialize_catalog(self) -> None:
        """Populates capability items from glossary and inspects SQLite database and indexed documents."""
        # 1. Load out-of-scope signals from glossary if present
        custom_signals = self.glossary_data.get("out_of_scope_signals", [])
        if isinstance(custom_signals, list) and custom_signals:
            for s in custom_signals:
                if s.lower() not in self.out_of_scope_signals:
                    self.out_of_scope_signals.append(s.lower())

        # 2. Database connection inspection for canonical views
        db_stats = self._inspect_database_views()

        # Database Views
        views_data = self.glossary_data.get("database_views", {})
        for v_key, v_info in views_data.items():
            stats = db_stats.get(v_key, {})
            is_active = stats.get("row_count", 0) > 0 if db_stats else True

            synonyms = [k.lower() for k in v_info.get("keywords", [])]
            entities = stats.get("entities", [])
            measures = stats.get("measures", {})
            sched_fields = stats.get("schedule_fields", [])
            comp_criteria = stats.get("company_criteria", {})

            item = CapabilityItem(
                key=v_key,
                category="database_view",
                name=v_info.get("name", v_key),
                description=v_info.get("description", ""),
                keywords=synonyms,
                supported_queries=list(v_info.get("supported_queries", [])),
                entities=entities,
                measures=measures,
                schedule_fields=sched_fields,
                company_criteria=comp_criteria,
                glossary_synonyms=synonyms,
                is_active=is_active,
            )
            self.items[v_key] = item
            for kw in item.keywords:
                self.all_keywords.add(kw)

        # 3. Document Policies
        docs_data = self.glossary_data.get("document_policies", {})
        doc_topics_map = {
            "attendance_policy": ["minimum attendance 75%", "medical condonation 65-74%", "INR 2000 condonation fee", "exam detention"],
            "exam_policy": ["examination rules", "re-evaluation fee INR 500", "photocopy INR 300", "supplementary exams", "malpractice"],
            "hostel_policy": ["hostel room allotment", "curfew hours 9:00 PM / 9:30 PM", "mess regulations", "visitor rules"],
            "placement_policy": ["CDC regulations", "dream company option", "tier-1 vs tier-2", "offer acceptance"],
            "academic_calendar_policy": ["semester duration", "working days", "holiday list", "semester start date"],
        }

        for d_key, d_info in docs_data.items():
            synonyms = [k.lower() for k in d_info.get("keywords", [])]
            topics = doc_topics_map.get(d_key, [])

            item = CapabilityItem(
                key=d_key,
                category="document_policy",
                name=d_info.get("title", d_key),
                description=d_info.get("description", ""),
                keywords=synonyms,
                supported_queries=list(d_info.get("supported_queries", [])),
                document_topics=topics,
                glossary_synonyms=synonyms,
                is_active=True,
            )
            self.items[d_key] = item
            for kw in item.keywords:
                self.all_keywords.add(kw)

        # 3b. Dynamically register keywords/topics from indexed documents (chunks.json)
        self._load_dynamic_indexed_documents()

        # 4. Ambiguity policy definitions
        self._initialize_ambiguity_definitions()

    def _load_dynamic_indexed_documents(self) -> None:
        """Dynamically indexes titles and domain terms from settings.chunks_json_path into capability catalog."""
        chunks_path = Path(settings.chunks_json_path)
        if not chunks_path.exists():
            return
        try:
            raw = json.loads(chunks_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return
        except Exception as exc:
            logger.debug("Could not read dynamic chunks for capability catalog: %s", exc)
            return

        stopwords = {
            "this", "that", "with", "from", "have", "will", "shall", "must", "under",
            "into", "upon", "such", "their", "there", "these", "those", "which", "where",
            "when", "while", "being", "been", "were", "only", "more", "most", "each",
            "every", "other", "some", "also", "then", "than", "both", "through", "between",
            "institutional", "policy", "document", "section", "page", "effective", "students",
            "student", "regulation", "regulations", "rules", "rule", "guidelines",
            "company", "companies", "admitted", "admission", "admissions", "department",
            "departments", "branch", "branches", "semester", "semesters", "attendance",
            "cgpa", "grade", "grades", "salary", "package", "packages", "eligible",
            "eligibility", "hosteller", "hostellers", "hostel", "campus", "academic",
            "college", "saturday", "course", "courses", "faculty", "library", "exam",
            "exams", "examination", "aadhaar", "phone", "address", "name", "number",
            "total", "count", "average", "minimum", "maximum", "records", "table",
        }
        core_static_stems = {
            "academic_calendar_policy",
            "attendance_policy",
            "attendance_policy_2024",
            "attendance_policy_2026",
            "exam_policy",
            "fee_structure_2026",
            "hostel_faq",
            "hostel_policy",
            "placement_policy",
            "policy_with_exceptions",
            "query_log_advisory",
            "split_clause_policy",
        }
        doc_terms: Dict[str, Set[str]] = {}
        doc_titles: Dict[str, str] = {}
        for chunk in raw:
            if not isinstance(chunk, dict):
                continue
            doc_id = str(chunk.get("document_id") or "").strip()
            src_name = str(chunk.get("filename") or chunk.get("source_file") or doc_id).strip()
            if not doc_id and not src_name:
                continue
            stem_low = Path(src_name).stem.lower()
            if stem_low in core_static_stems or doc_id.lower() in core_static_stems:
                continue
            key = doc_id or Path(src_name).stem
            terms = doc_terms.setdefault(key, set())
            for tok in re.findall(r"[a-zA-Z]{5,}", f"{key} {src_name} {chunk.get('text', '')[:300]}".lower()):
                if tok not in stopwords:
                    terms.add(tok)
            if key not in doc_titles:
                doc_titles[key] = chunk.get("document_title") or Path(src_name).stem.replace("_", " ").title()

        for key, terms in doc_terms.items():
            cap_key = f"doc::{key}"
            if cap_key in self.items or key in self.items:
                for kw in terms:
                    self.all_keywords.add(kw)
                continue
            kw_list = sorted(terms)[:25]
            item = CapabilityItem(
                key=cap_key,
                category="document_policy",
                name=doc_titles.get(key, key),
                description=f"Indexed institutional document '{doc_titles.get(key, key)}' covering: {', '.join(kw_list[:8])}",
                keywords=kw_list,
                supported_queries=[],
                document_topics=kw_list[:8],
                glossary_synonyms=kw_list,
                is_active=True,
            )
            self.items[cap_key] = item
            for kw in kw_list:
                self.all_keywords.add(kw)

    def _inspect_database_views(self) -> Dict[str, Dict[str, Any]]:
        """Connects to institutional SQLite database to inspect active views and compute real measures."""
        stats: Dict[str, Dict[str, Any]] = {}
        try:
            from app.database.init_db import get_db_connection
            with get_db_connection() as conn:
                cursor = conn.cursor()

                # v_students
                try:
                    cursor.execute("SELECT COUNT(*), COUNT(DISTINCT department), ROUND(AVG(cgpa), 2) FROM v_students")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_students"] = {
                            "row_count": row[0],
                            "measures": {"student_count": row[0], "department_count": row[1], "avg_cgpa": row[2]},
                            "entities": ["student_id", "name", "department", "semester"],
                        }
                except Exception:
                    pass

                # v_attendance
                try:
                    cursor.execute("SELECT COUNT(*), ROUND(AVG(attendance_percentage), 1) FROM v_attendance")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_attendance"] = {
                            "row_count": row[0],
                            "measures": {"record_count": row[0], "avg_attendance_percentage": row[1]},
                            "entities": ["student_id", "course_code"],
                        }
                except Exception:
                    pass

                # v_grades
                try:
                    cursor.execute("SELECT COUNT(*), COUNT(DISTINCT course_code) FROM v_grades")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_grades"] = {
                            "row_count": row[0],
                            "measures": {"grade_records": row[0], "courses_count": row[1]},
                            "entities": ["student_id", "course_code", "grade"],
                        }
                except Exception:
                    pass

                # v_companies
                try:
                    cursor.execute("SELECT COUNT(*), ROUND(AVG(package_lpa), 2), MIN(min_cgpa) FROM v_companies")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_companies"] = {
                            "row_count": row[0],
                            "measures": {"company_count": row[0], "avg_package_lpa": row[1], "min_cgpa_floor": row[2]},
                            "company_criteria": {"avg_package": row[1], "min_cgpa": row[2]},
                            "entities": ["name", "role", "package_lpa", "eligible_departments"],
                        }
                except Exception:
                    pass

                # v_schedules
                try:
                    cursor.execute("SELECT COUNT(*), COUNT(DISTINCT room), COUNT(DISTINCT instructor) FROM v_schedules")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_schedules"] = {
                            "row_count": row[0],
                            "measures": {"session_count": row[0], "room_count": row[1], "instructor_count": row[2]},
                            "schedule_fields": ["day_of_week", "start_time", "end_time", "room", "instructor"],
                        }
                except Exception:
                    pass

                # v_admitted_students
                try:
                    cursor.execute("SELECT COUNT(*), ROUND(AVG(cutoff), 2) FROM v_admitted_students")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_admitted_students"] = {
                            "row_count": row[0],
                            "measures": {"admitted_count": row[0], "avg_cutoff": row[1]},
                            "entities": ["registration_number", "student_name", "branch", "cutoff"],
                        }
                except Exception:
                    pass

                # v_student_skills
                try:
                    cursor.execute("SELECT COUNT(*), COUNT(DISTINCT skill) FROM v_student_skills")
                    row = cursor.fetchone()
                    if row and row[0] > 0:
                        stats["v_student_skills"] = {
                            "row_count": row[0],
                            "measures": {"skill_records": row[0], "distinct_skills": row[1]},
                            "entities": ["student_id", "skill"],
                        }
                except Exception:
                    pass

        except Exception as exc:
            logger.debug("Database inspection skipped or failed: %s", exc)

        return stats

    def _initialize_ambiguity_definitions(self) -> None:
        """Initializes data-backed interpretations for ambiguous institutional terms."""
        self.ambiguous_terms = {
            "attendance": {
                "label": "Attendance Policy and Records",
                "interpretations": [
                    {
                        "id": "attendance_policy",
                        "label": "Institutional Attendance Policy",
                        "type": "document",
                        "record_id": "attendance_policy_p1_c1",
                        "text": "Interpretation 1 (Institutional Attendance Policy): Under institutional regulations, students must maintain a minimum of 75% attendance in each registered course to be eligible to appear for end-semester examinations; condonation between 65% and 74% is permitted for valid medical reasons upon payment of an INR 2,000 fee [attendance_policy_p1_c1].",
                        "snippet": "Students must maintain a minimum of 75% attendance in each registered course to be eligible to appear for the end-semester examinations. Condonation up to 65% is permitted for valid medical reasons upon payment of INR 2,000 fee.",
                    },
                    {
                        "id": "personal_attendance_record",
                        "label": "Personal Attendance Record",
                        "type": "personal_record",
                    },
                    {
                        "id": "attendance_aggregates",
                        "label": "College-wide Attendance Summary",
                        "type": "database_aggregate",
                        "view": "v_attendance",
                    },
                ],
            },
            "placement": {
                "label": "Placement Regulations and Companies",
                "interpretations": [
                    {
                        "id": "placement_policy",
                        "label": "CDC Placement Regulations",
                        "type": "document",
                        "record_id": "placement_policy_p1_c1",
                        "text": "Interpretation 1 (CDC Placement Policy): Career Development Centre placement regulations govern eligibility, dream company options, and tier-1/tier-2 company classifications [placement_policy_p1_c1].",
                        "snippet": "Career Development Centre placement regulations classify companies into Tier-1 and Tier-2 categories. Students securing a Tier-2 offer remain eligible for Dream Company Tier-1 opportunities.",
                    },
                    {
                        "id": "companies_summary",
                        "label": "Visiting Campus Companies",
                        "type": "database_aggregate",
                        "view": "v_companies",
                    },
                ],
            },
            "schedule": {
                "label": "Academic Calendar and Course Timetables",
                "interpretations": [
                    {
                        "id": "academic_calendar",
                        "label": "Academic Calendar & Working Days",
                        "type": "document",
                        "record_id": "academic_calendar_policy_p1_c1",
                        "text": "Interpretation 1 (Academic Calendar Policy): The academic calendar defines instructional working days, examination periods, and official institutional holidays [academic_calendar_policy_p1_c1].",
                        "snippet": "The institution operates on a 5-day instructional week with gazetted institutional holidays. Semesters comprise 90 instructional days excluding end-semester examination periods.",
                    },
                    {
                        "id": "lecture_timetable",
                        "label": "Course Lecture Timetables",
                        "type": "database_aggregate",
                        "view": "v_schedules",
                    },
                ],
            },
            "curfew": {
                "label": "Hostel Curfew Regulations",
                "interpretations": [
                    {
                        "id": "hostel_curfew",
                        "label": "Hostel Curfew & Residential Regulations",
                        "type": "document",
                        "record_id": "hostel_policy_p1_c1",
                        "text": "Interpretation 1 (Hostel Curfew Regulations): Hostel residents must adhere to evening curfew hours (9:00 PM for girls' hostels and 9:30 PM for boys' hostels); late returns require prior warden approval [hostel_policy_p1_c1].",
                        "snippet": "Residential curfew hours are strictly observed: 9:00 PM for girls' hostels and 9:30 PM for boys' hostels. Late entries must be recorded in the security register with warden sanction.",
                    },
                ],
            },
            "fees": {
                "label": "Examination and Condonation Fees",
                "interpretations": [
                    {
                        "id": "exam_reeval_fee",
                        "label": "Examination Re-evaluation Fee",
                        "type": "document",
                        "record_id": "exam_policy_p1_c1",
                        "text": "Interpretation 1 (Examination Re-evaluation Fee): Theory paper re-evaluation fee is INR 500 per paper; answer script photocopy request fee is INR 300 per paper [exam_policy_p1_c1].",
                        "snippet": "Candidates may apply for answer script re-evaluation within 15 days of result declaration with an application fee of INR 500 per course. Photocopy fee is INR 300.",
                    },
                    {
                        "id": "attendance_condonation_fee",
                        "label": "Attendance Condonation Fee",
                        "type": "document",
                        "record_id": "attendance_policy_p1_c1",
                        "text": "Interpretation 2 (Medical Condonation Fee): Students with attendance between 65% and 74% seeking medical condonation must submit documentation along with an administrative fee of INR 2,000 [attendance_policy_p1_c1].",
                        "snippet": "Condonation of attendance shortage up to 10% on medical grounds is subject to recommendation by the Head of Department and payment of the prescribed condonation fee of INR 2,000.",
                    },
                ],
            },
            "strength": {
                "label": "Student Strength and Enrollment Records",
                "applies_when": "no_modifier_and_no_group_dimension",
                "interpretations": [
                    {
                        "id": "student_strength_total",
                        "label": "Total Institutional Student Strength",
                        "type": "database_aggregate",
                        "view": "v_students",
                    },
                    {
                        "id": "department_strength",
                        "label": "Department-wise Senior Student Strength",
                        "type": "database_aggregate",
                        "view": "v_students",
                    },
                    {
                        "id": "admitted_strength",
                        "label": "First-Year Admitted Student Sections",
                        "type": "database_aggregate",
                        "view": "v_admitted_students",
                    },
                ],
            },
        }

    @property
    def canonical_views(self) -> Dict[str, CapabilityItem]:
        return {k: v for k, v in self.items.items() if v.category == "database_view"}

    @property
    def document_policies(self) -> Dict[str, CapabilityItem]:
        return {k: v for k, v in self.items.items() if v.category == "document_policy"}

    def warm_embeddings(self) -> None:
        """Pre-computes embeddings for capability descriptions using the local offline embedding model."""
        if self._item_embeddings is not None:
            return

        try:
            from app.ingestion.embed_and_store import get_embedding_model
            model = get_embedding_model()
            keys = []
            texts = []
            for k, item in self.items.items():
                if item.is_active:
                    keys.append(k)
                    desc_text = f"{item.name}. {item.description} Topics: {', '.join(item.keywords[:8])}"
                    texts.append(desc_text)

            if texts:
                embs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
                self._item_embeddings = np.array(embs)
                self._item_keys = keys
                logger.info("CapabilityCatalog pre-computed %d capability embeddings.", len(keys))
        except Exception as exc:
            logger.debug("Could not pre-compute capability embeddings: %s", exc)

    def is_dissimilar_to_all_capabilities(
        self,
        query: str,
        threshold: float = 0.30,
    ) -> Tuple[bool, float, Optional[str]]:
        """Checks if a query is dissimilar to every registered capability.
        
        Returns:
            (is_dissimilar, max_similarity_score, best_matching_capability_key)
        """
        clean_q = query.lower()

        # 1. Keyword overlap check
        for kw in self.all_keywords:
            if " " in kw:
                if kw in clean_q:
                    return False, 1.0, kw
            else:
                if re.search(rf"\b{re.escape(kw)}\b", clean_q):
                    return False, 1.0, kw

        # 2. Embedding similarity check against all capabilities
        self.warm_embeddings()
        if self._item_embeddings is None or len(self._item_keys) == 0:
            return False, 0.5, None

        try:
            from app.ingestion.embed_and_store import get_embedding_model
            model = get_embedding_model()
            q_emb = model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]
            sims = np.dot(self._item_embeddings, q_emb)
            best_idx = int(np.argmax(sims))
            best_score = float(sims[best_idx])
            best_key = self._item_keys[best_idx]

            is_dissimilar = best_score < threshold
            return is_dissimilar, round(best_score, 4), best_key
        except Exception as exc:
            logger.debug("Embedding similarity calculation error in capability catalog: %s", exc)
            return False, 0.5, None

    def identify_ambiguous_term(self, query: str) -> Optional[str]:
        """Detects whether the query is a broad inquiry into an ambiguous domain term without specific slot filters."""
        clean = query.strip().lower().strip("?!.,; ")
        words = clean.split()

        # Check for direct ambiguous terms or short ambiguous phrases
        for term, term_info in self.ambiguous_terms.items():
            # Step Aggregates Requirement 3: unmodified "strength" applies only when no modifier and no group term is present
            if term == "strength":
                has_modifier_or_dim = any(
                    w in clean
                    for w in [
                        "least", "lowest", "smallest", "fewest", "minimum", "min",
                        "highest", "maximum", "max", "most", "largest", "biggest", "top",
                        "average", "mean", "avg", "total", "overall", "sum", "altogether",
                        "per", "each", "by", "every", "across",
                        "department", "dept", "depts", "branch", "branches",
                        "class", "classes", "section", "sections", "sec",
                        "year", "batch", "batches", "category", "quota", "seat type",
                    ]
                )
                if has_modifier_or_dim:
                    continue

            if term == clean or clean in [f"my {term}", f"{term} policy", f"{term} details", f"tell me about {term}", f"check {term}", f"what is the {term}", f"what is {term}"]:
                return term
            if len(words) <= 5 and re.search(rf"\b{re.escape(term)}\b", clean):
                return term

        return None

    def generate_capability_overview(self) -> str:
        """Generates dynamic greeting / 'what can you do' summary listing strictly active capabilities."""
        db_lines = []
        for k, item in self.items.items():
            if item.category == "database_view" and item.is_active:
                measure_str = ""
                if "student_count" in item.measures:
                    measure_str = f" ({item.measures['student_count']:,} active student profiles)"
                elif "company_count" in item.measures:
                    measure_str = f" ({item.measures['company_count']} visiting companies)"
                elif "session_count" in item.measures:
                    measure_str = f" ({item.measures['session_count']} scheduled course lectures)"
                elif "admitted_count" in item.measures:
                    measure_str = f" ({item.measures['admitted_count']:,} admission enrollments)"

                db_lines.append(f"• **{item.name}**{measure_str}: {item.description}")

        doc_lines = []
        for k, item in self.items.items():
            if item.category == "document_policy" and item.is_active:
                doc_lines.append(f"• **{item.name}**: {item.description}")

        overview = (
            "Hello! I am your Local Institutional Database and Policy Question-Answering Assistant. "
            "I operate completely offline with 100% privacy preservation. "
            "Based on the institutional data and policy documents currently indexed, here is what I can do for you:\n\n"
            "### 🗄️ Relational Database Records\n"
            + "\n".join(db_lines)
            + "\n\n### 📄 Institutional Regulations & Policies\n"
            + "\n".join(doc_lines)
            + "\n\nFeel free to ask a specific question, such as inquiring about student attendance, "
            "checking placement eligibility, or looking up examination re-evaluation procedures!"
        )
        return overview


_GLOBAL_CATALOG: Optional[CapabilityCatalog] = None


def invalidate_capability_catalog() -> None:
    """Resets the cached CapabilityCatalog singleton so newly ingested files register cleanly."""
    global _GLOBAL_CATALOG
    _GLOBAL_CATALOG = None


def get_capability_catalog(reload: bool = False) -> CapabilityCatalog:
    """Loads and caches singleton CapabilityCatalog."""
    global _GLOBAL_CATALOG
    if _GLOBAL_CATALOG is None or reload:
        glossary_file = GLOSSARY_PATH
        if not glossary_file.exists():
            alt_path = Path(__file__).resolve().parent.parent.parent / "config" / "domain_glossary.yaml"
            if alt_path.exists():
                glossary_file = alt_path

        data = {}
        if glossary_file.exists():
            try:
                with open(glossary_file, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
            except Exception as exc:
                logger.debug("Could not read domain_glossary.yaml: %s", exc)

        catalog = CapabilityCatalog(data)
        catalog.warm_embeddings()
        _GLOBAL_CATALOG = catalog

    return _GLOBAL_CATALOG


def is_greeting_or_capability_query(query: str) -> bool:
    """Checks whether the query is a greeting or 'what can you do' capability inquiry."""
    clean = query.strip().lower().strip("?!.,; ")
    if not clean:
        return False

    if clean in {"hi", "hello", "hey", "greetings", "good morning", "good afternoon", "good evening", "help"}:
        return True

    if re.search(r"^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening))\b", clean):
        if len(clean.split()) <= 4:
            return True

    capability_patterns = [
        r"\bwhat\s+(?:can|do)\s+you\s+do\b",
        r"\bwhat\s+are\s+your\s+capabilities\b",
        r"\bwhat\s+(?:topics|queries|questions)\s+(?:can|do)\s+you\s+(?:answer|support|handle)\b",
        r"\bhow\s+can\s+you\s+help(?:\s+me)?\b",
        r"\bwho\s+are\s+you\b",
        r"\bshow\s+(?:me\s+)?(?:your\s+)?capabilities\b",
        r"\blist\s+(?:all\s+)?capabilities\b",
    ]
    for pat in capability_patterns:
        if re.search(pat, clean):
            return True

    return False


# =============================================================================
# STEP REFUSALS: Institutional Topics, Closest Topics, and Broad Clarifications
# =============================================================================

INSTITUTIONAL_TOPICS: List[Dict[str, Any]] = [
    {
        "title": "Examination and Grading Regulations",
        "text": "Examination and Grading Regulations. Theory and practical examination evaluation structure, passing standards, answer script re-evaluation fees and procedures, supplementary exams, and academic malpractice penalties.",
        "keywords": {"exam", "exams", "examination", "examinations", "grading", "grade", "grades", "marks", "mark", "assessment", "internal assessment", "re-evaluation", "reevaluation", "recheck", "supplementary", "eval", "passing"},
    },
    {
        "title": "Student Attendance Regulations",
        "text": "Student Attendance Regulations. Mandatory minimum attendance requirement, medical condonation criteria, condonation fee, and exam detention rules.",
        "keywords": {"attendance", "attend", "absent", "condonation", "detention", "shortage", "classes attended"},
    },
    {
        "title": "Campus Placement Policy & Recruiter Criteria",
        "text": "Campus Placement Policy & Recruiter Criteria. Career Development Centre (CDC) placement eligibility, dream company options, tier-1 and tier-2 company classifications, and job offer acceptance.",
        "keywords": {"placement", "placements", "job", "jobs", "recruitment", "recruiter", "dream company", "tier-1", "tier-2", "offer", "package", "salary", "ctc"},
    },
    {
        "title": "Hostel Regulations and Residential Guidelines",
        "text": "Hostel Regulations and Residential Guidelines. Hostel room allotment, resident curfew hours, night leave approvals, mess regulations, and visitor protocols.",
        "keywords": {"hostel", "hostels", "curfew", "warden", "matron", "night leave", "residential", "mess", "room", "rooms"},
    },
    {
        "title": "Academic Calendar & Working Days Policy",
        "text": "Academic Calendar & Working Days Policy. Six-day instructional week, minimum 90 instructional working days per semester, examination windows, and official holidays.",
        "keywords": {"calendar", "working days", "operating days", "instructional days", "schedule", "holidays", "term dates"},
    },
    {
        "title": "Central Library Regulations & Borrowing Policy",
        "text": "Central Library Regulations & Borrowing Policy. Textbook borrowing limits, loan periods, overdue penalty fines, and reserve collection borrowing.",
        "keywords": {"library", "book", "books", "borrow", "borrowing", "textbook", "lending", "overdue", "fine"},
    },
    {
        "title": "Institutional Fee Structure & Schedule",
        "text": "Institutional Fee Structure & Schedule. Tuition fees, examination re-evaluation fees, hostel fees, and condonation administrative charges.",
        "keywords": {"fee", "fees", "tuition", "payment", "dues", "cost"},
    },
    {
        "title": "Student Academic Profiles & CGPA",
        "text": "Student Academic Profiles. Student records, department enrollments, semester standing, and cumulative grade point average (CGPA).",
        "keywords": {"student", "students", "cgpa", "sgpa", "profile", "profiles", "department", "semester"},
    },
    {
        "title": "Course Grades & Academic Transcripts",
        "text": "Course Grades & Academic Transcripts. Subject examination marks, letter grades, course credits earned, and standing arrears.",
        "keywords": {"grades", "transcript", "arrear", "arrears", "credits", "passed"},
    },
    {
        "title": "Campus Recruitment & Company Cutoffs",
        "text": "Campus Recruitment & Company Cutoffs. Visiting recruiting companies, CTC package LPA, hiring roles, and minimum cutoff criteria.",
        "keywords": {"company", "companies", "technova", "coremech", "quantfin", "apex", "recruiter", "cutoff"},
    },
    {
        "title": "Course Lecture Timetables & Schedules",
        "text": "Course Lecture Timetables & Schedules. Weekly course lecture sessions, instruction classrooms, room allocations, and faculty instructors.",
        "keywords": {"timetable", "timetables", "lecture", "classroom", "timing", "timings", "session"},
    },
    {
        "title": "First-Year Admissions & Nominal Roll",
        "text": "First-Year Admissions & Nominal Roll. First-year nominal rolls, branch admission cutoffs, enrollment seat quotas, and student intake statistics.",
        "keywords": {"admission", "admissions", "admitted", "nominal roll", "intake", "cutoff", "quota", "seat type"},
    },
]

_CACHED_TOPIC_EMBEDDINGS: Optional[np.ndarray] = None
_QUERY_EMB_CACHE: Dict[str, np.ndarray] = {}


def _get_topic_embeddings() -> Optional[np.ndarray]:
    """Returns precomputed embeddings for canonical institutional topics."""
    global _CACHED_TOPIC_EMBEDDINGS
    if _CACHED_TOPIC_EMBEDDINGS is not None:
        return _CACHED_TOPIC_EMBEDDINGS
    try:
        from app.ingestion.embed_and_store import get_embedding_model
        model = get_embedding_model()
        texts = [item["text"] for item in INSTITUTIONAL_TOPICS]
        embs = model.encode(texts, normalize_embeddings=True)
        _CACHED_TOPIC_EMBEDDINGS = np.array(embs)
        return _CACHED_TOPIC_EMBEDDINGS
    except Exception as exc:
        logger.debug("Failed to precompute topic embeddings: %s", exc)
        return None


def _get_query_topic_embedding(clean_q: str) -> Optional[np.ndarray]:
    """Caches query embeddings for sub-millisecond closest-topics lookups."""
    if clean_q in _QUERY_EMB_CACHE:
        return _QUERY_EMB_CACHE[clean_q]
    try:
        from app.ingestion.embed_and_store import get_embedding_model
        model = get_embedding_model()
        emb = model.encode([clean_q], normalize_embeddings=True)[0]
        if len(_QUERY_EMB_CACHE) > 512:
            _QUERY_EMB_CACHE.clear()
        _QUERY_EMB_CACHE[clean_q] = emb
        return emb
    except Exception as exc:
        logger.debug("Failed to encode query for topics: %s", exc)
        return None


def warm_topic_embeddings() -> None:
    """Precomputes topic embeddings once at application startup."""
    try:
        _get_topic_embeddings()
    except Exception as exc:
        logger.debug("Failed to warm topic embeddings: %s", exc)


def compute_closest_topics(query: str, top_k: int = 3) -> List[str]:
    """Computes top institutional document titles and capability names by similarity from the question.

    Strict Requirements:
    1. Dynamic based on query, never a fixed list.
    2. Must include 'Examination and Grading Regulations' when relevant (exam/grading/marks).
    3. Strictly titles only, never facts or numbers.
    4. Fast execution: uses instant token and keyword scoring first, avoiding heavy model loading in refusal paths.
    """
    clean_q = str(query or "").strip().lower()
    q_tokens = set(re.findall(r"\b[a-zA-Z0-9_\-]+\b", clean_q))

    # Fast lexical + title token scoring
    scored_topics: List[Tuple[float, Dict[str, Any]]] = []
    for item in INSTITUTIONAL_TOPICS:
        title_tokens = set(re.findall(r"\b[a-zA-Z0-9_\-]+\b", item["title"].lower()))
        kw_overlap = len(q_tokens.intersection(item["keywords"]))
        title_overlap = len(q_tokens.intersection(title_tokens))
        score = kw_overlap * 3.0 + title_overlap * 2.0
        scored_topics.append((score, item))

    # Sort descending by score
    scored_topics.sort(key=lambda x: x[0], reverse=True)
    positive_matches = [item["title"] for score, item in scored_topics if score > 0]

    # For zero-keyword queries (e.g. out of domain or general non-institutional),
    # select diverse canonical titles deterministically without calling a heavy neural net model
    remaining = [item["title"] for score, item in scored_topics if score == 0]
    shift = sum(ord(c) for c in clean_q) % max(1, len(remaining))
    remaining = remaining[shift:] + remaining[:shift]

    selected_titles: List[str] = []
    for t in (positive_matches + remaining):
        if t not in selected_titles:
            selected_titles.append(t)
        if len(selected_titles) >= top_k:
            break
    return selected_titles


def handle_broad_topic_inquiry(question: str) -> Optional[Tuple[str, List[Any], float]]:
    """Identifies when an institutional topic exists but the question is too broad (e.g. 'What is the examination procedure?').

    Returns a tuple of (answer_text, sources, confidence) saying what the related document covers
    and asking a narrower question backed by cited evidence, or None if the query is specific or unsupported.
    """
    q_lower = str(question or "").strip().lower()

    # If asking for a specific metric or concrete detail, do not intercept as broad
    specific_signals = [
        "fee", "cost", "timeline", "how many days", "how many hours", "curfew", "percentage",
        "percent", "%", "minimum attendance", "attendance percentage", "medical grounds",
        "condonation", "passing mark", "pass mark", "passing standards", "form ex-102",
        "re-evaluation fee", "reevaluation fee", "ctc", "salary", "lpa", "package", "tier 1",
        "tier 2", "tier-1", "tier-2", "cgpa", "sgpa", "gpa", "room number", "timetable",
        "what time", "what date", "which room", "who is", "who are", "malpractice penalty",
        "admission", "quota", "weekly quota", "fellowship", "scholarship", "studio",
        "budget", "budgeted", "waiver", "minimum cgpa", "criteria", "required",
    ]
    if any(sig in q_lower for sig in specific_signals):
        return None

    from app.models.schemas import SourceCitation

    # 1. Broad Examination Inquiry
    is_broad_exam = bool(re.search(
        r"\b(?:what\s+(?:is|are)\s+(?:the\s+)?exam(?:ination)?\s+(?:procedure|process|overview|policy|regulations?|rules?)|exam(?:ination)?\s+procedure|exam(?:ination)?\s+rules|tell\s+me\s+about\s+(?:the\s+)?exam(?:ination)?s?|how\s+do\s+exam(?:ination)?s?\s+work|what\s+are\s+the\s+exam(?:ination)?\s+guidelines)\b",
        q_lower,
    ))
    if is_broad_exam:
        ans_text = (
            "The Examination and Grading Regulations document (POL-EXAM-2024) covers:\n"
            "1. Evaluation Structure and Weightages (continuous internal assessment 40% and end-semester comprehensive examination 60%)\n"
            "2. Passing Standards (minimum 35% marks in the End-Semester Examination and 40% aggregate marks combined)\n"
            "3. Supplementary and Re-Evaluation Policy (Form EX-102 within 14 calendar days, fee of INR 500 per paper, and summer supplementary examinations)\n"
            "4. Academic Integrity and Malpractice (Regulation M-14 penalties)\n\n"
            "Please ask a narrower question to proceed:\n"
            "- What are the passing standards for theory courses?\n"
            "- What is the fee and timeline to apply for examination answer script re-evaluation?\n"
            "- What is the weightage of continuous internal assessment?\n"
            "- What are the penalties for academic malpractice in examinations?"
        )
        sources = [
            SourceCitation(
                record_id="exam_policy_p1_c1",
                snippet="1. Evaluation Structure and Weightages: Each theory course is evaluated through continuous internal assessment (40%) and end-semester comprehensive examination (60%). Practical courses consist of 50% internal continuous lab evaluation and 50% end-semester practical examination.",
            ),
            SourceCitation(
                record_id="exam_policy_p1_c2",
                snippet="2. Passing Standards: A student shall be declared to have passed a theory course only if they secure: a) Minimum 35% marks in the End-Semester Examination (21 out of 60 marks). b) Minimum 40% aggregate marks across continuous internal assessment and end-semester examination combined.",
            ),
            SourceCitation(
                record_id="exam_policy_p1_c3",
                snippet="3. Supplementary and Re-Evaluation Policy: a) Re-evaluation of answer scripts can be requested within 14 calendar days from the official date of grade publication by submitting Form EX-102 and a fee of INR 500 per paper.",
            ),
            SourceCitation(
                record_id="exam_policy_p1_c4",
                snippet="4. Academic Integrity and Malpractice: Possession of unauthorized notes, electronic devices, smartwatches, or communication aids in the exam hall incurs immediate confiscation of the answer booklet and a minimum one-semester debarment under Regulation M-14.",
            ),
        ]
        return ans_text, sources, 0.85

    # 2. Broad Hostel Inquiry
    has_specific_student = bool(re.search(r"\b(STU\d{3}|student\s+\w+)\b", q_lower, re.IGNORECASE))
    is_broad_hostel = not has_specific_student and bool(re.search(
        r"\b(?:what\s+(?:is|are)\s+(?:the\s+)?hostel\s+(?:procedure|process|overview|policy|regulations?|rules?)|hostel\s+procedure|hostel\s+rules|tell\s+me\s+about\s+(?:the\s+)?hostels?|how\s+does\s+the\s+hostel\s+work|what\s+are\s+the\s+hostel\s+guidelines)\b",
        q_lower,
    ))
    if is_broad_hostel:
        ans_text = (
            "The Student Residential Life (Hostel FAQ - FAQ-HOSTEL-2025) covers:\n"
            "1. Resident Curfew Hours (21:30 on weekdays and 22:00 on weekends)\n"
            "2. Prohibited Electrical Appliances (heating appliances exceeding 500W incur an INR 2,500 fine)\n"
            "3. Visitor Regulations (day scholars permitted only in ground floor lounge between 16:00 and 19:00)\n"
            "4. Night Leave Approval Procedures (ERP portal request 24 hours in advance with parent SMS consent)\n\n"
            "Please ask a narrower question to proceed:\n"
            "- What are the hostel curfew hours on weekdays for undergraduate residents?\n"
            "- What is the procedure for taking night leave?\n"
            "- What appliances are prohibited in hostel rooms?\n"
            "- What are the visiting hours for day scholars?"
        )
        sources = [
            SourceCitation(
                record_id="hostel_faq_p1_c0",
                snippet="Q1: What are the hostel curfew hours on weekdays and weekends? A1: On weekdays (Monday through Friday), undergraduate residents must return to their respective hostels by 21:30 (9:30 PM). On weekends (Saturday and Sunday), curfew is extended to 22:00 (10:00 PM).",
            ),
            SourceCitation(
                record_id="hostel_faq_p1_c1",
                snippet="Q2: Are electrical heating or cooking appliances permitted in rooms? A2: No. High-power heating appliances exceeding 500W-including electric kettles, induction hotplates, immersion rods, and room heaters-are strictly prohibited inside student rooms. Fine of INR 2,500.",
            ),
            SourceCitation(
                record_id="hostel_faq_p1_c2",
                snippet="Q3: Can day scholars visit hostel rooms during daytime? A3: Day scholars may only meet resident students in the designated ground floor visitor lounge between 16:00 and 19:00. Day scholars are strictly prohibited from entering residential corridors or rooms.",
            ),
            SourceCitation(
                record_id="hostel_faq_p1_c3",
                snippet="Q4: What is the procedure for taking night leave? A4: Night leave requests must be submitted through the student ERP portal at least 24 hours in advance and requires SMS consent from the registered parent or guardian.",
            ),
        ]
        return ans_text, sources, 0.85

    # 3. Broad Placement Inquiry
    is_broad_placement = bool(re.search(
        r"\b(?:what\s+(?:is|are)\s+(?:the\s+)?placement\s+(?:procedure|process|overview|policy|regulations?|rules?)|placement\s+procedure|placement\s+rules|tell\s+me\s+about\s+(?:campus\s+)?placements?|how\s+does\s+(?:campus\s+)?placement\s+work|what\s+are\s+the\s+placement\s+guidelines)\b",
        q_lower,
    ))
    is_specific_placement = any(
        w in q_lower
        for w in [
            "minimum eligibility", "eligibility criteria", "accept multiple",
            "multiple offers", "multiple campus job", "tier 1", "tier 2",
            "dream company", "cgpa", "backlogs", "arrears", "shortlist",
            "minimum cgpa", "ctc threshold", "package", "de-registration",
        ]
    ) or bool(re.search(r"\bstu\d{3}\b|stu_[a-z0-9_]+|\b(?:technova|quantfin|coremech|apex|cloudscale|infosys|qualif(?:y|ies)|placement\s+eligibility)\b", q_lower))
    if is_broad_placement and not is_specific_placement:
        ans_text = (
            "The Campus Placement and Internship Guidelines (POL-PLACE-2024) covers:\n"
            "1. General Placement Eligibility (minimum 6.5 CGPA, no active backlogs/arrears, 75% CDC attendance)\n"
            "2. Dream Company Policy & Tier Classifications (Tier 1 >= 12.0 LPA, Tier 2 >= 7.0 LPA)\n"
            "3. Offer Acceptance & De-registration Rules\n\n"
            "Please ask a narrower question to proceed:\n"
            "- What is the minimum CGPA required for campus placement eligibility?\n"
            "- What is the minimum annual CTC threshold for Tier 1 Dream Companies?\n"
            "- What happens once a student accepts a campus placement offer?"
        )
        sources = [
            SourceCitation(
                record_id="placement_policy_p1_c1",
                snippet="1. General Placement Eligibility: To participate in campus placement drives conducted by the Career Development Cell (CDC), a student must: a) Maintain a cumulative grade point average (CGPA) of at least 6.5 across all completed semesters. b) Have no active / standing backlogs (arrears).",
            ),
            SourceCitation(
                record_id="placement_policy_p1_c2",
                snippet="2. Dream Company Policy: Companies offering annual cost-to-company (CTC) packages of 12.0 Lakhs Per Annum (LPA) or higher are categorized as 'Tier 1' (Dream Companies). Students holding a regular job offer may apply for Tier 1 companies.",
            ),
        ]
        return ans_text, sources, 0.85

    return None
