"""Extractive fallback for document queries when LLM is unavailable, slow, or circuit open.

Selects the best supporting sentence(s) verbatim from top retrieved chunks
using local offline similarity (SentenceTransformer + lexical overlap),
formats them verbatim with document/chunk citations, and assigns a lower
calibrated confidence score.
"""

import logging
import re
from typing import Any, List, Optional, Tuple

import numpy as np

from app.models.schemas import SourceCitation

logger = logging.getLogger(__name__)


def split_into_candidate_sentences(text: str) -> List[str]:
    """Splits chunk text into clean candidate sentences and factual table rows.
    Table-aware: retains both row and column headers for structured tables."""
    if not text:
        return []

    candidates: List[str] = []
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

    table_header_cols: Optional[List[str]] = None
    table_header_raw: Optional[str] = None

    for i, line in enumerate(lines):
        # Detect table separator line (|---|---|)
        if re.match(r"^\|?[\s\-:|]+\|?$", line):
            if i > 0 and lines[i - 1].startswith("|") and lines[i - 1].endswith("|"):
                table_header_raw = lines[i - 1]
                table_header_cols = [part.strip() for part in lines[i - 1].split("|") if part.strip()]
            continue

        # If line is a markdown table row with facts
        if line.startswith("|") and line.endswith("|"):
            # Check if this line is followed by separator (i.e. this is the header row itself)
            if i + 1 < len(lines) and re.match(r"^\|?[\s\-:|]+\|?$", lines[i + 1]):
                continue

            row_parts = [part.strip() for part in line.split("|") if part.strip()]
            # Build table-aware snippet pairing column headers with row values
            if table_header_cols and len(row_parts) == len(table_header_cols):
                paired = [f"{h}: {val}" for h, val in zip(table_header_cols, row_parts)]
                paired_snippet = " | ".join(paired)
                if len(paired_snippet) >= 15:
                    candidates.append(paired_snippet)
                if table_header_raw:
                    candidates.append(f"{table_header_raw}\n{line}")
            else:
                cleaned_row = " ".join(part.strip() for part in line.split("|") if part.strip())
                if len(cleaned_row) >= 15:
                    candidates.append(cleaned_row)
            continue

        # Reset table header tracking on non-table prose
        if not line.startswith("|"):
            table_header_cols = None
            table_header_raw = None

        # Otherwise split prose into sentences
        raw_sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", line)
        for s in raw_sentences:
            s_clean = s.strip()
            if len(s_clean) >= 18 and len(s_clean.split()) >= 3:
                candidates.append(s_clean)

    return candidates


def extract_supporting_sentences(
    question: str,
    document_chunks: List[Any],
    max_sentences: int = 2,
) -> Tuple[str, List[SourceCitation], float]:
    """Selects best supporting sentence(s) from top chunks by similarity (offline local only).

    Returns:
        answer: Verbatim sentence(s) with [chunk_id] citation and degraded indicator.
        citations: List of SourceCitation objects.
        confidence: Lower calibrated confidence score.
    """
    if not document_chunks:
        from app.llm.prompts import STANDARD_INSUFFICIENT_EVIDENCE_MSG
        ans = f"[Degraded Mode]: {STANDARD_INSUFFICIENT_EVIDENCE_MSG}"
        return ans, [], 0.0

    # Build pool of (sentence, chunk_id, chunk_score)
    candidate_pool: List[Tuple[str, str, float]] = []
    seen_texts = set()

    for chunk in document_chunks[:3]:
        raw_id = getattr(chunk, "chunk_id", None) or getattr(chunk, "document_id", "doc_chunk")
        c_score = float(getattr(chunk, "score", 0.5))
        chunk_text = getattr(chunk, "text", "")

        sentences = split_into_candidate_sentences(chunk_text)
        for s in sentences:
            s_norm = s.lower().strip()
            if s_norm in seen_texts:
                continue
            seen_texts.add(s_norm)
            candidate_pool.append((s, raw_id, c_score))

    if not candidate_pool:
        # Fallback to direct slice of top chunk text if splitting produced nothing
        top_chunk = document_chunks[0]
        top_id = getattr(top_chunk, "chunk_id", "doc_chunk")
        excerpt = getattr(top_chunk, "text", "")[:280].strip()
        ans = f"[Degraded Mode - Extractive Fallback]: \"{excerpt}\" [{top_id}]"
        citations = [SourceCitation(record_id=top_id, snippet=excerpt[:200])]
        return ans, citations, 0.40

    # Score candidates using local SentenceTransformer embeddings
    candidate_sentences = [c[0] for c in candidate_pool]
    scores: List[float] = []

    try:
        from app.ingestion.embed_and_store import get_embedding_model

        embedder = get_embedding_model()
        q_emb = embedder.encode(question, normalize_embeddings=True)
        s_embs = embedder.encode(candidate_sentences, normalize_embeddings=True)

        # Dot product of normalized vectors = cosine similarity
        sims = np.dot(s_embs, q_emb)

        # Lexical term overlap bonus
        q_tokens = set(re.findall(r"\b[A-Za-z0-9_]{3,}\b", question.lower()))
        # Remove common query stop words
        q_tokens -= {"what", "which", "when", "where", "who", "whom", "whose", "how", "does", "student", "students"}

        for idx, sim in enumerate(sims):
            s_text = candidate_sentences[idx].lower()
            overlap = sum(1 for tok in q_tokens if tok in s_text)
            chunk_base_score = candidate_pool[idx][2]
            # Blend embedding similarity (0.7) + chunk relevance (0.2) + lexical overlap bonus (0.1)
            total_score = float(sim * 0.70) + (chunk_base_score * 0.20) + min(0.15, overlap * 0.05)
            scores.append(total_score)

    except Exception as exc:
        logger.warning("Local embedding similarity calculation failed in fallback: %s. Using lexical scoring.", exc)
        # Fallback to pure token overlap
        q_tokens = set(re.findall(r"\b[A-Za-z0-9_]{3,}\b", question.lower()))
        for idx, s in enumerate(candidate_sentences):
            s_lower = s.lower()
            overlap = sum(1 for tok in q_tokens if tok in s_lower)
            scores.append(overlap * 0.1 + candidate_pool[idx][2] * 0.5)

    # Rank candidate sentences
    ranked_indices = sorted(range(len(candidate_pool)), key=lambda i: scores[i], reverse=True)

    # Select top N non-redundant sentences
    selected_items: List[Tuple[str, str, float]] = []
    selected_texts = set()

    for idx in ranked_indices:
        item = candidate_pool[idx]
        sentence_text = item[0]
        # Avoid near duplicate selections
        if any(sentence_text in prev or prev in sentence_text for prev in selected_texts):
            continue
        selected_items.append(item)
        selected_texts.add(sentence_text)
        if len(selected_items) >= max_sentences:
            break

    # Build answer text and citations
    extracted_fragments = []
    citations: List[SourceCitation] = []
    seen_citation_ids = set()

    for sentence_text, chunk_id, _ in selected_items:
        extracted_fragments.append(f"{sentence_text} [{chunk_id}]")
        if chunk_id not in seen_citation_ids:
            seen_citation_ids.add(chunk_id)
            citations.append(SourceCitation(record_id=chunk_id, snippet=sentence_text[:200]))

    body = " ".join(extracted_fragments)
    final_answer = f"[Degraded Mode - Extractive Fallback]: {body}"

    # Calibrate lower confidence (typically 0.35 - 0.48)
    top_score = scores[ranked_indices[0]] if ranked_indices else 0.5
    calibrated_confidence = float(min(0.48, max(0.30, top_score * 0.60)))

    # Step DOC-QUALITY / F3: Logged-query-only support caps confidence and adds a caveat
    is_logged_query_only = bool(document_chunks) and all(
        getattr(c, "authority_rank", 1) == 4
        or getattr(c, "document_type", "").lower() == "logged_query"
        or "query_log" in getattr(c, "source_file", "").lower()
        or "query_log" in getattr(c, "chunk_id", "").lower()
        for c in document_chunks
    )
    if is_logged_query_only:
        from app.ingestion.chunker import load_document_registry
        reg = load_document_registry()
        lq_settings = reg.get("logged_query_settings", {})
        max_conf = float(lq_settings.get("max_confidence", 0.60))
        caveat = str(lq_settings.get("caveat", "[Note: This information is supported solely by historical query logs and has not been formally verified against official institutional policy regulations.]"))
        calibrated_confidence = min(calibrated_confidence, max_conf)
        if caveat and caveat not in final_answer:
            final_answer = f"{final_answer.strip()}\n\n{caveat}"

    return final_answer, citations, calibrated_confidence
