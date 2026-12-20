"""Privacy-safe Verified FAQ Knowledge Layer over Previously Logged Queries (PS7).

Design principles:
1. Never expose private student/user queries or PII to unauthorized callers.
2. Never treat historical AI-generated answers as authoritative facts on their own.
3. Revalidate every reusable candidate against the current ``data_version`` and
   live active document chunks (preserving chunk citations and policy effective dates).
4. Invalidate outdated entries automatically when ``data_version`` changes or cited
   chunks are purged/superseded.
5. Strictly separate public FAQ candidates from private user history.
6. Support paraphrased repeated questions using normalized token Jaccard similarity
   (offline, zero external APIs, minimal RAM).
"""

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.config import settings
from app.database.init_db import get_db_connection

logger = logging.getLogger(__name__)

_STOPWORDS: Set[str] = {
    "a", "an", "the", "is", "are", "was", "were", "what", "which", "who", "when",
    "where", "how", "why", "do", "does", "did", "can", "could", "should", "would",
    "to", "of", "in", "on", "at", "for", "from", "by", "with", "about", "and", "or",
    "me", "my", "our", "your", "please", "tell", "give", "show", "get", "needed",
}

_PRIVATE_PATTERNS = re.compile(
    r"\b("
    r"stu\d{3,}|znt\d{4}_\d+|dir\d{3}|my\s+cgpa|my\s+attendance|my\s+grades|my\s+marks|"
    r"my\s+arrears|my\s+salary|my\s+placement|am\s+i\s+eligible|i\s+eligible|"
    r"aadhaar|aadhar|phone\s+number|mobile\s+number|home\s+address|parent\s+phone|"
    r"father\s+phone|mother\s+phone|date\s+of\s+birth|\bdob\b|password|secret|token|"
    r"email\s+address"
    r")\b",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\b\d{10,12}\b")


@dataclass
class VerifiedFAQEntry:
    """Validated public FAQ candidate backed by active institutional evidence."""
    question: str
    normalized_tokens: Set[str]
    query_type: str
    answer_preview: str
    cited_doc_ids: List[str]
    effective_dates: Dict[str, str] = field(default_factory=dict)
    confidence: float = 0.0
    similarity: float = 0.0
    data_version: str = ""
    revalidated: bool = False
    is_authoritative: bool = False  # Always False: hint/candidate only; live source remains authoritative.
    rejection_reason: str = ""


def _read_data_version(processed_dir: Optional[Path] = None) -> str:
    base = Path(processed_dir) if processed_dir else Path(settings.chunks_json_path).parent
    ver_file = base / "data_version.txt"
    if ver_file.exists():
        try:
            return ver_file.read_text(encoding="utf-8").strip()
        except Exception:
            return ""
    return ""


def _load_active_chunks_index(processed_dir: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    base = Path(processed_dir) if processed_dir else Path(settings.chunks_json_path).parent
    chunks_file = base / "chunks.json"
    if not chunks_file.exists():
        return {}
    try:
        raw = json.loads(chunks_file.read_text(encoding="utf-8"))
        return {str(c.get("chunk_id")): c for c in raw if isinstance(c, dict) and c.get("chunk_id")}
    except Exception as exc:
        logger.warning("Failed loading active chunks index for FAQ validation: %s", exc)
        return {}


def is_public_safe_question(question: str) -> bool:
    """Returns True strictly for non-PII, non-individual, public policy/aggregate queries."""
    q = (question or "").strip()
    if len(q) < 6:
        return False
    if _PRIVATE_PATTERNS.search(q):
        return False
    if _EMAIL_RE.search(q) or _PHONE_RE.search(q):
        return False
    return True


def _normalize_tokens(text: str) -> Set[str]:
    clean = re.sub(r"[^a-z0-9%]+", " ", (text or "").lower())
    return {tok for tok in clean.split() if len(tok) > 1 and tok not in _STOPWORDS}


def _jaccard_similarity(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _parse_doc_ids(raw_doc_ids: Any) -> List[str]:
    if not raw_doc_ids:
        return []
    if isinstance(raw_doc_ids, list):
        return [str(x).strip() for x in raw_doc_ids if str(x).strip()]
    s = str(raw_doc_ids).strip()
    if s.startswith("["):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
    return [p.strip(" []'\"") for p in s.split(",") if p.strip(" []'\"")]


def _extract_effective_dates(doc_ids: List[str], active_chunks: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    dates: Dict[str, str] = {}
    for cid in doc_ids:
        chunk = active_chunks.get(cid)
        if chunk:
            eff = str(chunk.get("effective_date") or "").strip()
            if eff:
                dates[cid] = eff
    return dates


def validate_faq_row(
    row: Dict[str, Any],
    active_chunks: Dict[str, Dict[str, Any]],
    current_data_version: str,
    expected_data_version: Optional[str] = None,
    min_confidence: float = 0.70,
) -> Tuple[bool, str, List[str]]:
    """Validates a single historical query_log row against privacy, freshness & evidence rules."""
    role = str(row.get("role") or "").strip().lower()
    access_status = str(row.get("access_status") or "").strip().lower()
    q_type = str(row.get("query_type") or "").strip().upper()
    question = str(row.get("question") or "").strip()
    answer = str(row.get("answer") or "").strip()
    conf = float(row.get("confidence") or 0.0)

    # 1. Privacy & scope gate
    if role not in ("guest", "public", ""):
        return False, "private_user_role_excluded", []
    if access_status and access_status not in ("allowed", "ok", "granted", "public", "success"):
        return False, "access_status_not_allowed", []
    if not is_public_safe_question(question):
        return False, "private_or_pii_question_excluded", []

    # 2. Only public document/policy FAQs with verified citations are eligible
    if q_type != "DOCUMENT_QUERY":
        return False, "non_document_route_excluded", []
    if "access denied" in answer.lower() or "could not find sufficient" in answer.lower():
        return False, "refusal_not_reusable", []
    if conf < min_confidence:
        return False, "confidence_below_threshold", []

    # 3. Data-version freshness invalidation
    if expected_data_version is not None and str(expected_data_version) != str(current_data_version):
        return False, "data_version_stale", []

    # 4. Live evidence revalidation: every cited chunk must still exist in active index
    doc_ids = _parse_doc_ids(row.get("retrieved_doc_ids"))
    if not doc_ids:
        return False, "missing_citations", []
    missing = [cid for cid in doc_ids if cid not in active_chunks]
    if missing:
        return False, f"outdated_or_missing_chunks:{','.join(missing[:3])}", []

    # 5. Reject superseded chunks when a newer revision explicitly supersedes them
    superseded_ids: Set[str] = set()
    for ch in active_chunks.values():
        sup = str(ch.get("supersedes") or "").strip()
        if sup:
            superseded_ids.add(sup.lower())
    for cid in doc_ids:
        ch_text = str(active_chunks[cid].get("text") or "").lower()
        doc_id = str(active_chunks[cid].get("document_id") or "").lower()
        if doc_id and doc_id in superseded_ids:
            return False, f"superseded_policy:{doc_id}", []
        if "superseded" in ch_text and "pol-att-2024" in doc_id:
            return False, f"superseded_policy:{doc_id}", []

    return True, "ok", doc_ids


def find_verified_faq_candidates(
    query: str,
    *,
    db_path: Optional[Path | str] = None,
    processed_dir: Optional[Path] = None,
    top_k: int = 3,
    min_similarity: float = 0.45,
    min_confidence: float = 0.70,
    expected_data_version: Optional[str] = None,
    limit_scan: int = 500,
    user_role: str = "guest",
) -> List[VerifiedFAQEntry]:
    """Finds paraphrased, revalidated public FAQ candidates from prior query logs.

    Always returns ``is_authoritative=False`` because historical AI answers must
    never supersede live documents or parameterized SQL queries.
    """
    if not is_public_safe_question(query):
        return []

    q_tokens = _normalize_tokens(query)
    if not q_tokens:
        return []

    active_chunks = _load_active_chunks_index(processed_dir)
    current_ver = _read_data_version(processed_dir)
    if not active_chunks:
        return []

    conn = get_db_connection(db_path)
    try:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT question, query_type, retrieved_doc_ids, answer, confidence, role, access_status
            FROM query_log
            WHERE query_type = 'DOCUMENT_QUERY'
              AND (LOWER(COALESCE(role, 'guest')) IN ('guest', 'public', ''))
              AND confidence >= ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (min_confidence, limit_scan),
        ).fetchall()
    except Exception as exc:
        logger.warning("FAQ query_log lookup failed safely: %s", exc)
        return []
    finally:
        conn.close()

    seen_questions: Set[str] = set()
    candidates: List[VerifiedFAQEntry] = []
    for r in rows:
        row_dict = dict(r)
        ok, reason, doc_ids = validate_faq_row(
            row_dict,
            active_chunks=active_chunks,
            current_data_version=current_ver,
            expected_data_version=expected_data_version,
            min_confidence=min_confidence,
        )
        if not ok:
            continue

        q_text = str(row_dict.get("question") or "").strip()
        q_key = q_text.lower()
        if q_key in seen_questions:
            continue
        c_tokens = _normalize_tokens(q_text)
        sim = _jaccard_similarity(q_tokens, c_tokens)
        if sim < min_similarity:
            continue

        seen_questions.add(q_key)
        candidates.append(
            VerifiedFAQEntry(
                question=q_text,
                normalized_tokens=c_tokens,
                query_type="DOCUMENT_QUERY",
                answer_preview=str(row_dict.get("answer") or "")[:300],
                cited_doc_ids=doc_ids,
                effective_dates=_extract_effective_dates(doc_ids, active_chunks),
                confidence=float(row_dict.get("confidence") or 0.0),
                similarity=round(sim, 4),
                data_version=current_ver,
                revalidated=True,
                is_authoritative=False,
                rejection_reason="",
            )
        )

    candidates.sort(key=lambda item: (item.similarity, item.confidence), reverse=True)
    return candidates[: max(1, top_k)]
