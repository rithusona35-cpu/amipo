"""End-to-end ingestion pipeline runner.

Extracts text from institutional PDFs/documents, splits them into semantic chunks,
persists the chunks with metadata into ChromaDB, and caches them for BM25 retrieval.
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

from app.core.config import settings
from app.ingestion.chunker import ChunkRecord, chunk_documents
from app.ingestion.embed_and_store import (
    DEFAULT_COLLECTION_NAME,
    embed_and_store_chunks,
    get_or_create_collection,
)
from app.ingestion.pdf_loader import load_documents_from_dir

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("run_ingestion")


def save_processed_chunks(chunks: List[ChunkRecord], output_path: Path) -> None:
    """Caches generated chunk records into JSON for quick BM25 loading."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [c.to_dict() for c in chunks]
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(serialized, f, indent=2, ensure_ascii=False)
    logger.info("Saved %d chunk records to cache: %s", len(chunks), output_path)


def load_cached_chunks(cache_path: Path) -> List[ChunkRecord]:
    """Loads chunk records from JSON cache if present."""
    if not cache_path.exists():
        return []
    with open(cache_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [ChunkRecord(**item) for item in data]


def run_pipeline(
    documents_dir: Optional[Path | str] = None,
    persist_dir: Optional[Path | str] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
) -> Dict[str, int]:
    """Runs the document ingestion, chunking, and embedding pipeline end to end."""
    docs_dir = Path(documents_dir) if documents_dir else settings.documents_dir
    chroma_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    cache_file = Path("data/processed/chunks.json")

    logger.info("Starting ingestion pipeline...")
    logger.info("Document directory: %s", docs_dir)
    logger.info("Vectorstore persistence directory: %s", chroma_dir)

    # 1. Load documents
    loaded_docs = load_documents_from_dir(docs_dir)
    if not loaded_docs:
        logger.warning("No documents found in %s", docs_dir)
        return {"documents_loaded": 0, "chunks_created": 0, "collection_total": 0}

    # 2. Chunk documents
    chunks = chunk_documents(loaded_docs)
    logger.info("Generated %d chunks across %d document pages.", len(chunks), len(loaded_docs))

    # 3. Cache chunks for BM25 and test suites
    save_processed_chunks(chunks, cache_file)

    # 4. Embed and store into ChromaDB
    upserted_count = embed_and_store_chunks(
        chunks=chunks,
        collection_name=collection_name,
        persist_dir=chroma_dir,
    )

    # 5. Verify collection total
    collection = get_or_create_collection(collection_name=collection_name, persist_dir=chroma_dir)
    total_in_collection = collection.count()

    results = {
        "documents_loaded": len(loaded_docs),
        "chunks_created": len(chunks),
        "chunks_upserted": upserted_count,
        "collection_total": total_in_collection,
    }

    logger.info("Ingestion complete. Pipeline summary: %s", results)
    return results


if __name__ == "__main__":
    summary = run_pipeline()
    logger.info("--- Ingestion Summary ---")
    for key, val in summary.items():
        logger.info(f"  {key}: {val}")
