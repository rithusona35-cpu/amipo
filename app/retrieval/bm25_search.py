"""BM25 sparse keyword retrieval engine using rank_bm25.

Provides lexical keyword matching over chunk text, with score normalization to [0.0, 1.0].
"""

import logging
import re
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi

from app.core.config import settings
from app.ingestion.chunker import ChunkRecord
from app.retrieval.vector_search import RetrievalResult

logger = logging.getLogger(__name__)

# Tokenization regex for cleaning punctuation and lowercasing
TOKEN_PATTERN = re.compile(r"\b\w+\b")

INSTITUTIONAL_SYNONYMS = {
    "challenge": ["re-evaluation", "reevaluation", "rechecking", "answer", "scripts"],
    "challenging": ["re-evaluation", "rechecking", "answer", "scripts"],
    "recheck": ["re-evaluation", "reevaluation", "answer", "scripts"],
    "rechecking": ["re-evaluation", "reevaluation", "answer", "scripts"],
    "reeval": ["re-evaluation", "reevaluation", "answer", "scripts"],
    "paprs": ["papers", "scripts", "answer"],
    "papr": ["paper", "script", "answer"],
    "hostl": ["hostel"],
    "hostellers": ["residents", "hostel"],
    "curfw": ["curfew"],
    "tming": ["timing"],
    "hrs": ["hours"],
    "clg": ["college"],
    "wkdays": ["weekdays"],
    "studnt": ["student"],
    "jb": ["job"],
    "plcmnt": ["placement"],
    "plcmnts": ["placement"],
    "thry": ["theory"],
    "attndnce": ["attendance"],
    "atndnc": ["attendance"],
    "schdl": ["schedule"],
    "dream": ["tier", "12", "lpa"],
}

ENGLISH_STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are",
    "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but",
    "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "few", "for",
    "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just",
    "me", "more", "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once",
    "only", "or", "other", "our", "ours", "ourselves", "out", "over", "own", "s", "same", "she",
    "should", "so", "some", "such", "than", "that", "the", "their", "theirs", "them", "themselves",
    "then", "there", "these", "they", "this", "those", "through", "to", "too", "under", "until",
    "up", "very", "was", "we", "were", "what", "when", "where", "which", "while", "who", "whom",
    "why", "will", "with", "would", "you", "your", "yours", "yourself", "yourselves"
}


def tokenize(text: str) -> List[str]:
    """Tokenizes text into lowercase alphanumeric words with domain synonym expansion, stemming, and stopword filtering."""
    raw_tokens = TOKEN_PATTERN.findall(text.lower())
    content_tokens = [t for t in raw_tokens if t not in ENGLISH_STOPWORDS]
    expanded = list(content_tokens if content_tokens else raw_tokens)
    for t in list(expanded):
        # 1. Domain Synonyms
        if t in INSTITUTIONAL_SYNONYMS:
            for syn in INSTITUTIONAL_SYNONYMS[t]:
                expanded.extend(TOKEN_PATTERN.findall(syn.lower()))
        # 2. Lightweight suffix normalization (s/es, ing, ed)
        if len(t) > 4 and t.endswith("ies"):
            expanded.append(t[:-3] + "y")
        elif len(t) > 3 and t.endswith("es"):
            expanded.append(t[:-2])
        elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            expanded.append(t[:-1])
        elif len(t) > 5 and t.endswith("ing"):
            expanded.append(t[:-3])
        elif len(t) > 4 and t.endswith("ed"):
            expanded.append(t[:-2])
    return expanded


class BM25Index:
    """In-memory BM25 index built from institutional document chunks."""

    def __init__(self, chunks: List[ChunkRecord]) -> None:
        self.chunks = chunks
        self.corpus = [tokenize(c.text) for c in chunks]
        self.bm25 = BM25Okapi(self.corpus) if self.corpus else None
        logger.info("Built BM25 index over %d chunks.", len(chunks))

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        min_score: float = 0.0,
    ) -> List[RetrievalResult]:
        """Performs lexical search and returns top-K results with scores normalized to [0.0, 1.0]."""
        if not query or not query.strip():
            return []
        if not self.bm25 or not self.chunks:
            return []

        k = top_k or settings.retrieval_k
        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        raw_scores = self.bm25.get_scores(query_tokens)
        max_score = float(max(raw_scores)) if len(raw_scores) > 0 else 0.0
        if max_score <= 0.0:
            return []

        scored_items: List[RetrievalResult] = []
        for chunk, raw_score in zip(self.chunks, raw_scores):
            if raw_score <= 0.0:
                continue

            # Linear normalization of BM25 score relative to max hit in corpus
            norm_score = (raw_score / max_score) if max_score > 0 else 0.0

            if norm_score >= min_score:
                scored_items.append(
                    RetrievalResult(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        source_file=chunk.source_file,
                        document_type=chunk.document_type,
                        page=chunk.page,
                        section=chunk.section,
                        text=chunk.text,
                        score=round(norm_score, 4),
                        metadata=chunk.to_dict(),
                        authority_rank=getattr(chunk, "authority_rank", 1),
                        effective_date=getattr(chunk, "effective_date", ""),
                        version=getattr(chunk, "version", "1.0"),
                        supersedes=getattr(chunk, "supersedes", None),
                    )
                )

        scored_items.sort(key=lambda item: item.score, reverse=True)
        return scored_items[:k]
