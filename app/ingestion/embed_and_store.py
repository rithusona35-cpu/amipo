"""Embedding generation and persistent ChromaDB storage.

Loads sentence-transformers/all-MiniLM-L6-v2 once (cached),
computes normalized dense embeddings, and upserts chunks with full metadata.
"""

from functools import lru_cache
import logging
from pathlib import Path
from typing import Dict, List, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings
from sentence_transformers import SentenceTransformer

from app.core.config import settings
from app.ingestion.chunker import ChunkRecord

logger = logging.getLogger(__name__)

DEFAULT_COLLECTION_NAME = "institutional_knowledge"


import os

# Enforce strict offline execution for HuggingFace and Chroma telemetry
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")


@lru_cache(maxsize=1)
def get_embedding_model(model_name: Optional[str] = None) -> SentenceTransformer:
    """Loads and caches the SentenceTransformer model in memory.
    
    Prefers local model weights in models/all-MiniLM-L6-v2 without network calls.
    """
    target_model = model_name or settings.embedding_model

    # Check local models/ directory baked into repository or mounted volume
    possible_local_paths = [
        Path(target_model),
        Path("models") / "all-MiniLM-L6-v2",
        Path(__file__).resolve().parent.parent.parent / "models" / "all-MiniLM-L6-v2",
    ]
    for p in possible_local_paths:
        if p.exists() and (p / "model.safetensors").exists():
            target_model = str(p.resolve())
            logger.info("Resolved local offline embedding model path: %s", target_model)
            break

    embed_device = os.environ.get("EMBEDDING_DEVICE", "").strip() or None
    logger.info("Loading SentenceTransformer model: %s (offline=True, device=%s)", target_model, embed_device or "auto")
    try:
        if embed_device:
            return SentenceTransformer(target_model, device=embed_device)
        return SentenceTransformer(target_model)
    except TypeError:
        # Fallback for version differences
        return SentenceTransformer(target_model)
    except Exception as exc:
        logger.warning("Failed loading for %s: %s; retrying direct init", target_model, exc)
        return SentenceTransformer(target_model)


@lru_cache(maxsize=4)
def _get_cached_chroma_client(dir_str: str) -> chromadb.PersistentClient:
    return chromadb.PersistentClient(
        path=dir_str,
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def get_chroma_client(persist_dir: Optional[Path | str] = None) -> chromadb.PersistentClient:
    """Returns a persistent ChromaDB client pointing to the configured storage path."""
    target_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    target_dir.mkdir(parents=True, exist_ok=True)
    return _get_cached_chroma_client(str(target_dir.resolve()))


@lru_cache(maxsize=8)
def _get_cached_collection(dir_str: str, collection_name: str) -> chromadb.Collection:
    client = _get_cached_chroma_client(dir_str)
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def clear_collection_cache() -> None:
    """Clears the collection and client LRU caches and closes Chroma shared systems.

    Prevents stale in-process SQLite file handles after in-place index replacement
    across both ChromaDB 0.4.x (_identifer_to_system) and 1.x (_identifier_to_system).
    """
    _get_cached_collection.cache_clear()
    _get_cached_chroma_client.cache_clear()
    try:
        from chromadb.api.client import SharedSystemClient

        for attr_name in ("_identifier_to_system", "_identifer_to_system"):
            sys_map = getattr(SharedSystemClient, attr_name, None)
            if isinstance(sys_map, dict):
                for sys_obj in list(sys_map.values()):
                    try:
                        stop_fn = getattr(sys_obj, "stop", None)
                        if callable(stop_fn):
                            stop_fn()
                    except Exception:
                        pass
        clear_fn = getattr(SharedSystemClient, "clear_system_cache", None)
        if callable(clear_fn):
            clear_fn()
    except Exception as exc:
        logger.debug("Chroma SharedSystemClient cache clear skipped: %s", exc)


def get_or_create_collection(
    client: Optional[chromadb.PersistentClient] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    persist_dir: Optional[Path | str] = None,
) -> chromadb.Collection:
    """Retrieves or creates a ChromaDB collection using cosine similarity metric."""
    if client is not None:
        return client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
    target_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    target_dir.mkdir(parents=True, exist_ok=True)
    return _get_cached_collection(str(target_dir.resolve()), collection_name)


def embed_and_store_chunks(
    chunks: List[ChunkRecord],
    collection_name: str = DEFAULT_COLLECTION_NAME,
    persist_dir: Optional[Path | str] = None,
    model_name: Optional[str] = None,
    batch_size: int = 64,
) -> int:
    """Embeds chunk records and upserts them into persistent ChromaDB storage."""
    if not chunks:
        logger.warning("No chunks provided to embed_and_store_chunks.")
        return 0

    model = get_embedding_model(model_name)
    collection = get_or_create_collection(collection_name=collection_name, persist_dir=persist_dir)

    total_chunks = len(chunks)
    logger.info("Embedding and upserting %d chunks into collection '%s'...", total_chunks, collection_name)

    for i in range(0, total_chunks, batch_size):
        batch = chunks[i : i + batch_size]
        texts = [c.text for c in batch]
        ids = [c.chunk_id for c in batch]

        # Compute normalized dense vector embeddings
        embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

        # Attach full metadata matching specification (including Step F3 fields)
        metadatas = [
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "source_file": c.source_file,
                "document_type": c.document_type,
                "page": c.page,
                "section": c.section,
                "chunk_index": c.chunk_index,
                "char_count": c.char_count,
                "authority_rank": int(getattr(c, "authority_rank", 1)),
                "effective_date": str(getattr(c, "effective_date", "") or ""),
                "version": str(getattr(c, "version", "") or "1.0"),
                "supersedes": str(getattr(c, "supersedes", "") or ""),
            }
            for c in batch
        ]

        collection.upsert(
            ids=ids,
            documents=texts,
            embeddings=embeddings.tolist(),
            metadatas=metadatas,
        )

    logger.info("Successfully upserted %d chunks into persistent ChromaDB.", total_chunks)
    return total_chunks
