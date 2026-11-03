"""Windowed chunk expansion for complete policy and split-clause retrieval (Step F3).

Expands neighbouring chunks (previous and next chunk_index) when a retrieved chunk
contains rules with exceptions, concessions, waivers, split clauses, or caps.
"""

import logging
from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple

from app.ingestion.chunker import ChunkRecord
from app.ingestion.run_ingestion import load_cached_chunks
from app.retrieval.vector_search import RetrievalResult

logger = logging.getLogger(__name__)

_CHUNKS_BY_DOC_INDEX: Optional[Dict[Tuple[str, int], ChunkRecord]] = None

EXCEPTION_TRIGGER_KEYWORDS = [
    "exception",
    "exceptions",
    "waiver",
    "waivers",
    "concession",
    "concessions",
    "exemption",
    "exemptions",
    "notwithstanding",
    "provided that",
    "subject to",
    "unless",
    "overdue",
    "reserve collection",
    "cap",
    "fine cap",
    "maximum overdue",
    "split",
    "clause",
    "dream company",
    "dream companies",
    "salary tier",
    "salary tiers",
    "deregistered",
    "upgrade",
]

TRIGGER_DOC_IDS = {
    "policy_with_exceptions",
    "split_clause_policy",
    "placement_policy",
}


def _get_chunk_index_map() -> Dict[Tuple[str, int], ChunkRecord]:
    """Caches document chunks indexed by (document_id, chunk_index)."""
    global _CHUNKS_BY_DOC_INDEX
    if _CHUNKS_BY_DOC_INDEX is None:
        chunks_file = Path("data/processed/chunks.json")
        chunks = load_cached_chunks(chunks_file)
        _CHUNKS_BY_DOC_INDEX = {(c.document_id, c.chunk_index): c for c in chunks}
    return _CHUNKS_BY_DOC_INDEX


def reset_chunk_index_map() -> None:
    """Resets the cached chunk index map (e.g. after re-ingestion)."""
    global _CHUNKS_BY_DOC_INDEX
    _CHUNKS_BY_DOC_INDEX = None


def should_expand_chunk(chunk: RetrievalResult) -> bool:
    """Determines whether a chunk contains a rule with exceptions or split clauses."""
    if chunk.document_id in TRIGGER_DOC_IDS:
        return True
    lower_text = chunk.text.lower()
    return any(kw in lower_text for kw in EXCEPTION_TRIGGER_KEYWORDS)


def expand_neighbouring_chunks(
    chunks: List[RetrievalResult],
    max_total_chunks: int = 8,
) -> List[RetrievalResult]:
    """Expands neighbouring (next/previous) chunks for rules with exceptions and split clauses.

    Maintains original document reading order when inserting neighbours.
    """
    if not chunks:
        return []

    chunk_map = _get_chunk_index_map()
    if not chunk_map:
        return chunks

    existing_chunk_ids: Set[str] = {c.chunk_id for c in chunks}
    expanded: List[RetrievalResult] = list(chunks)

    for c in list(chunks):
        if not should_expand_chunk(c):
            continue

        c_idx = getattr(c, "chunk_index", None)
        if c_idx is None:
            # Try to parse chunk_index from chunk_id (e.g. doc_p1_c2)
            m = re.search(r"_c(\d+)$", c.chunk_id)
            c_idx = int(m.group(1)) if m else None

        if c_idx is None:
            continue

        # Check neighbouring indices: next (c_idx + 1) for sentence continuation, then previous (c_idx - 1), and +/- 2
        neighbours_to_check = [c_idx + 1, c_idx - 1, c_idx + 2, c_idx - 2]
        for n_idx in neighbours_to_check:
            if n_idx < 0:
                continue
            key = (c.document_id, n_idx)
            neighbour = chunk_map.get(key)
            if neighbour and neighbour.chunk_id not in existing_chunk_ids:
                if len(expanded) >= max_total_chunks:
                    break
                logger.info(
                    "Expanding neighbouring chunk '%s' (index %d) for trigger chunk '%s'",
                    neighbour.chunk_id,
                    n_idx,
                    c.chunk_id,
                )
                expanded_chunk = RetrievalResult(
                    chunk_id=neighbour.chunk_id,
                    document_id=neighbour.document_id,
                    source_file=neighbour.source_file,
                    document_type=neighbour.document_type,
                    page=neighbour.page,
                    section=neighbour.section,
                    text=neighbour.text,
                    score=round(c.score * 0.95, 4),
                    metadata={
                        **neighbour.to_dict(),
                        "expanded_neighbour": True,
                        "expanded_from": c.chunk_id,
                    },
                    authority_rank=getattr(neighbour, "authority_rank", c.authority_rank),
                    effective_date=getattr(neighbour, "effective_date", c.effective_date),
                    version=getattr(neighbour, "version", c.version),
                    supersedes=getattr(neighbour, "supersedes", c.supersedes),
                )
                expanded.append(expanded_chunk)
                existing_chunk_ids.add(neighbour.chunk_id)

    # Preserve primary candidate ranking: primary retrieved chunks stay in their relevance order.
    # Newly expanded neighbouring chunks are appended after the primary chunks so they
    # never displace query-matching hits to lower ranks.
    final_ordered: List[RetrievalResult] = list(chunks)
    existing_final = {c.chunk_id for c in final_ordered}
    for c in expanded:
        if c.chunk_id not in existing_final:
            final_ordered.append(c)
            existing_final.add(c.chunk_id)

    return final_ordered[:max_total_chunks]
