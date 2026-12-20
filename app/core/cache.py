"""High-performance caching engine for normalized questions and query embeddings (Step E2).

Features:
1. Normalised-question cache:
   - Keyed on (normalized_question, user_id or "anonymous", data_version).
   - Thread-safe LRU eviction up to settings.cache_max_size (default 2048).
   - Stores AskResponse objects with complete citations and confidence scores.
   - Invalidated immediately when document data or database is re-indexed.
2. Embedding cache:
   - Thread-safe LRU caching of SentenceTransformer query vectors.
   - Skips redundant dense tensor computations for repeated/similar queries.
3. Cache statistics & telemetry:
   - Tracks hits, misses, sizes, and hit rate for performance reporting.
"""

from collections import OrderedDict
import logging
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.models.schemas import AskResponse

logger = logging.getLogger(__name__)

DATA_VERSION_FILE = Path("data/processed/data_version.txt")


def _read_data_version() -> int:
    """Reads current data version integer from disk, or initializes to 1."""
    if DATA_VERSION_FILE.exists():
        try:
            return int(DATA_VERSION_FILE.read_text(encoding="utf-8").strip())
        except Exception:
            pass
    return 1


def _write_data_version(version: int) -> None:
    """Persists data version integer to disk."""
    try:
        DATA_VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        DATA_VERSION_FILE.write_text(str(version), encoding="utf-8")
    except Exception as exc:
        logger.warning("Could not persist data_version: %s", exc)


def normalize_question_text(question: str) -> str:
    """Normalizes question string for canonical cache key resolution.

    - Strips whitespace and transforms to lowercase.
    - Normalizes repeated whitespaces to single spaces.
    - Strips trailing question marks, dots, and exclamation marks.
    """
    if not question:
        return ""
    q = question.strip().lower()
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"[?!.]+$", "", q).strip()
    return q


class NormalizedQuestionCache:
    """Thread-safe LRU cache for normalized user questions."""

    def __init__(self, maxsize: Optional[int] = None) -> None:
        self.maxsize = maxsize or settings.cache_max_size
        self._cache: OrderedDict[Tuple[str, str, int], AskResponse] = OrderedDict()
        self._lock = threading.Lock()
        self._data_version = _read_data_version()
        self.hits = 0
        self.misses = 0

    @property
    def data_version(self) -> int:
        return self._data_version

    def _make_key(self, question: str, user_id: Optional[str]) -> Tuple[str, str, int]:
        norm_q = normalize_question_text(question)
        eff_user = (user_id or "anonymous").strip()
        return (norm_q, eff_user, self._data_version)

    def get(self, question: str, user_id: Optional[str] = None) -> Optional[AskResponse]:
        """Retrieves cached AskResponse if present and enabled."""
        if not settings.cache_enabled:
            return None

        key = self._make_key(question, user_id)
        with self._lock:
            if key in self._cache:
                self.hits += 1
                self._cache.move_to_end(key)
                # Return deep copy or direct object
                resp = self._cache[key]
                logger.debug("Question cache HIT for '%s'", key[0][:40])
                return resp
            self.misses += 1
            return None

    def set(self, question: str, response: AskResponse, user_id: Optional[str] = None) -> None:
        """Stores AskResponse in LRU cache."""
        if not settings.cache_enabled:
            return

        key = self._make_key(question, user_id)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                if len(self._cache) >= self.maxsize:
                    self._cache.popitem(last=False)
            self._cache[key] = response

    def clear(self) -> None:
        """Clears all cached entries immediately."""
        with self._lock:
            self._cache.clear()

    def invalidate(self) -> int:
        """Invalidates entire question cache by incrementing data version and clearing."""
        with self._lock:
            self._data_version += 1
            _write_data_version(self._data_version)
            cleared_count = len(self._cache)
            self._cache.clear()
            logger.info("Question cache invalidated (data_version -> %d, cleared %d items)", self._data_version, cleared_count)
            return self._data_version

    def stats(self) -> Dict[str, Any]:
        """Returns cache telemetry."""
        with self._lock:
            total = self.hits + self.misses
            hit_rate = (self.hits / total) if total > 0 else 0.0
            return {
                "size": len(self._cache),
                "maxsize": self.maxsize,
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(hit_rate, 4),
                "data_version": self._data_version,
            }


class EmbeddingCache:
    """Thread-safe LRU cache for query text vector embeddings."""

    def __init__(self, maxsize: int = 4096) -> None:
        self.maxsize = maxsize
        self._cache: OrderedDict[str, List[float]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, text: str) -> Optional[List[float]]:
        norm = normalize_question_text(text)
        with self._lock:
            if norm in self._cache:
                self.hits += 1
                self._cache.move_to_end(norm)
                return self._cache[norm]
            self.misses += 1
            return None

    def set(self, text: str, vector: List[float]) -> None:
        norm = normalize_question_text(text)
        with self._lock:
            if norm in self._cache:
                self._cache.move_to_end(norm)
            else:
                if len(self._cache) >= self.maxsize:
                    self._cache.popitem(last=False)
            self._cache[norm] = vector

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            hit_rate = (self.hits / total) if total > 0 else 0.0
            return {
                "size": len(self._cache),
                "maxsize": self.maxsize,
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(hit_rate, 4),
            }


# Global Singletons
question_cache = NormalizedQuestionCache()
embedding_cache = EmbeddingCache()


def get_question_cache() -> NormalizedQuestionCache:
    return question_cache


def get_embedding_cache() -> EmbeddingCache:
    return embedding_cache


def invalidate_all_caches() -> None:
    """Global invalidation hook called during data re-indexing."""
    question_cache.invalidate()
    embedding_cache.clear()
    try:
        from app.core.capabilities import invalidate_capability_catalog
        invalidate_capability_catalog()
    except Exception:
        pass
    logger.info("All caches (question + embedding + capability catalog) cleared successfully.")
