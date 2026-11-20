"""Vector similarity retrieval over persistent ChromaDB.

Retrieves top-K candidate chunks, converts cosine distances to similarity scores,
and strictly enforces similarity_floor filtering.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb

from app.core.config import settings
from app.ingestion.embed_and_store import (
    DEFAULT_COLLECTION_NAME,
    get_chroma_client,
    get_embedding_model,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievalResult:
    """Standardized retrieved chunk with evidence text, metadata, and similarity score."""
    chunk_id: str
    document_id: str
    source_file: str
    document_type: str
    page: int
    section: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    authority_rank: int = 1
    effective_date: str = ""
    version: str = "1.0"
    supersedes: Optional[str] = None

    def to_citation_dict(self) -> Dict[str, str]:
        """Converts into source citation format required by API response contract."""
        return {
            "record_id": f"{self.document_id}:{self.chunk_id}",
            "snippet": self.text,
        }



def vector_search(
    query: str,
    top_k: Optional[int] = None,
    similarity_floor: Optional[float] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    persist_dir: Optional[Path | str] = None,
    client: Optional[chromadb.PersistentClient] = None,
) -> List[RetrievalResult]:
    """Performs semantic vector search against ChromaDB.

    Filters out any results with similarity score < similarity_floor.
    """
    if not query or not query.strip():
        return []

    k = top_k or settings.retrieval_k
    floor = similarity_floor if similarity_floor is not None else settings.similarity_floor

    chroma_client = client or get_chroma_client(persist_dir)
    try:
        collection = chroma_client.get_collection(collection_name)
    except Exception as exc:
        logger.error("Could not access ChromaDB collection '%s': %s", collection_name, exc)
        return []

    # Encode query with SentenceTransformer (cached)
    from app.core.cache import get_embedding_cache
    emb_cache = get_embedding_cache()
    cached_vec = emb_cache.get(query)
    if cached_vec is not None:
        query_embeddings = [cached_vec]
    else:
        model = get_embedding_model()
        query_vector = model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        query_embeddings = query_vector.tolist()
        emb_cache.set(query, query_embeddings[0])

    # Query Chroma
    # Fetch extra candidates initially to allow strict floor filtering while still returning up to top_k
    fetch_k = max(k * 2, 10)
    total_docs = collection.count()
    if total_docs == 0:
        logger.warning("Chroma collection '%s' is empty.", collection_name)
        return []

    fetch_k = min(fetch_k, total_docs)

    results = collection.query(
        query_embeddings=query_embeddings,
        n_results=fetch_k,
        include=["documents", "metadatas", "distances"],
    )

    ids = results.get("ids", [[]])[0]
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    filtered_results: List[RetrievalResult] = []

    for chunk_id, text, metadata, distance in zip(ids, docs, metas, distances):
        # Chroma with cosine metric returns cosine distance d = 1 - cos_sim
        # For normalized embeddings, similarity = 1.0 - distance
        similarity = max(0.0, min(1.0, 1.0 - float(distance)))

        # Enforce strict similarity floor
        if similarity < floor:
            logger.debug(
                "Chunk '%s' score %.4f fell below similarity floor %.4f (excluded)",
                chunk_id,
                similarity,
                floor,
            )
            continue

        meta_dict = dict(metadata) if metadata else {}
        filtered_results.append(
            RetrievalResult(
                chunk_id=chunk_id,
                document_id=str(meta_dict.get("document_id", "")),
                source_file=str(meta_dict.get("source_file", "")),
                document_type=str(meta_dict.get("document_type", "policy")),
                page=int(meta_dict.get("page", 1)),
                section=str(meta_dict.get("section", "")),
                text=text,
                score=round(similarity, 4),
                metadata=meta_dict,
                authority_rank=int(meta_dict.get("authority_rank", 1)),
                effective_date=str(meta_dict.get("effective_date", "")),
                version=str(meta_dict.get("version", "1.0")),
                supersedes=str(meta_dict.get("supersedes", "")) or None,
            )
        )

        if len(filtered_results) >= k:
            break

    logger.info(
        "Vector search for query '%s' retrieved %d items above floor %.2f (top_k=%d)",
        query,
        len(filtered_results),
        floor,
        k,
    )
    return filtered_results
