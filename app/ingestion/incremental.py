"""Incremental ingestion and document lifecycle management engine.

Features:
- Incremental file tracking using SHA-256 content hashing.
- Unchanged files are skipped (zero re-embedding cost).
- Changed files are re-chunked and re-embedded, purging old chunks from ChromaDB.
- Deleted files have their associated chunks cleanly removed from ChromaDB and BM25.
- Scanned or empty documents emit visible warnings without pipeline failure.
- Manifest persisted at data/processed/ingestion_manifest.json.
"""

from datetime import datetime, timezone
import gc
import shutil
import tempfile
import hashlib
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Set

from app.core.config import settings
from app.ingestion.chunker import ChunkRecord, chunk_documents
from app.ingestion.embed_and_store import (
    DEFAULT_COLLECTION_NAME,
    clear_collection_cache,
    embed_and_store_chunks,
    get_chroma_client,
    get_or_create_collection,
)
from app.ingestion.pdf_loader import (
    LoadedDocument,
    is_excluded_from_policy_rag,
    load_document,
    validate_document,
)

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_PATH = Path("data/processed/ingestion_manifest.json")
DEFAULT_CHUNKS_PATH = Path("data/processed/chunks.json")


def compute_file_sha256(file_path: Path | str) -> str:
    """Calculates SHA-256 hexadecimal digest of a file in 64KB stream blocks."""
    path = Path(file_path)
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _resolve_manifest_path(manifest_path: Optional[Path] = None) -> Path:
    return manifest_path or settings.ingestion_manifest_path


def _resolve_chunks_path(cache_path: Optional[Path] = None) -> Path:
    return cache_path or settings.chunks_json_path


def load_manifest(manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads the ingestion manifest from disk, returning an empty template if missing."""
    target = _resolve_manifest_path(manifest_path)
    if target.exists():
        try:
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to parse manifest %s: %s. Initializing fresh.", target, exc)

    return {
        "last_indexed_time": None,
        "total_chunks": 0,
        "files": {},
        "errors": [],
    }


def save_manifest(manifest: Dict[str, Any], manifest_path: Optional[Path] = None) -> None:
    """Persists ingestion manifest to disk atomically as formatted JSON."""
    target = _resolve_manifest_path(manifest_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_suffix(f".tmp.{os.getpid()}")
    with open(temp_target, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    temp_target.replace(target)
    logger.info("Saved ingestion manifest atomically to %s (%d files tracked)", target, len(manifest.get("files", {})))


def load_cached_chunks(cache_path: Optional[Path] = None) -> List[ChunkRecord]:
    """Loads cached chunk records from JSON."""
    target = _resolve_chunks_path(cache_path)
    if not target.exists():
        return []
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [ChunkRecord(**item) for item in data]
    except Exception as exc:
        logger.warning("Failed loading chunks cache %s: %s", target, exc)
        return []


def save_cached_chunks(chunks: List[ChunkRecord], cache_path: Optional[Path] = None) -> None:
    """Saves chunk records to disk atomically for fast BM25 loading."""
    target = _resolve_chunks_path(cache_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = [c.to_dict() for c in chunks]
    temp_target = target.with_suffix(f".tmp.{os.getpid()}")
    with open(temp_target, "w", encoding="utf-8") as f:
        json.dump(serialized, f, indent=2, ensure_ascii=False)
    temp_target.replace(target)
    logger.info("Saved %d chunks atomically to cache %s", len(chunks), target)


def delete_file_chunks_from_chroma(
    source_file: str,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    persist_dir: Optional[Path | str] = None,
) -> int:
    """Purges all chunks associated with a source_file from persistent ChromaDB collection."""
    try:
        collection = get_or_create_collection(collection_name=collection_name, persist_dir=persist_dir)
        # Query existing IDs matching source_file
        existing = collection.get(where={"source_file": source_file})
        ids_to_delete = existing.get("ids", [])
        if ids_to_delete:
            collection.delete(ids=ids_to_delete)
            logger.info("Purged %d chunks from ChromaDB for source file '%s'", len(ids_to_delete), source_file)
            return len(ids_to_delete)
    except Exception as exc:
        logger.error("Error purging chunks for %s from ChromaDB: %s", source_file, exc)
    return 0


def _replace_directory_contents(src_dir: Path, dst_dir: Path) -> None:
    """Replaces directory contents in place without removing mount-point root directories."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    for child in list(dst_dir.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    for child in src_dir.iterdir():
        target = dst_dir / child.name
        if child.is_dir() and not child.is_symlink():
            shutil.copytree(child, target)
        else:
            shutil.copy2(child, target)


def _safe_staged_rebuild(
    documents_dir: Optional[Path | str] = None,
    persist_dir: Optional[Path | str] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    manifest_path: Optional[Path] = None,
    chunks_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Safely stages a complete rebuild into an isolated temporary directory, validates
    the newly generated index (chunk count + probe query), and performs an atomic replacement
    with rollback capability.

    Never destroys the existing live vectorstore before the replacement is verified.
    """
    start_time = time.time()
    docs_dir = Path(documents_dir) if documents_dir else settings.documents_dir
    target_chroma_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    target_manifest_path = _resolve_manifest_path(manifest_path)
    target_chunks_path = _resolve_chunks_path(chunks_path)

    logger.info("Initiating safe staged vector-store rebuild for: %s", target_chroma_dir)
    stage_dir = Path(tempfile.mkdtemp(prefix="amipo_vstore_stage_"))
    backup_dir = None
    try:
        stage_chroma = stage_dir / "vectorstore"
        stage_manifest = stage_dir / "ingestion_manifest.json"
        stage_chunks = stage_dir / "chunks.json"

        # 1. Run full ingestion into the isolated staging directory (force_rebuild=False in fresh dir)
        summary = _run_incremental_internal(
            documents_dir=docs_dir,
            persist_dir=stage_chroma,
            collection_name=collection_name,
            force_rebuild=False,
            manifest_path=stage_manifest,
            chunks_path=stage_chunks,
        )

        # 2. Validation step: check chunk count and run probe query
        staged_col = get_or_create_collection(persist_dir=stage_chroma, collection_name=collection_name)
        staged_count = staged_col.count()

        if staged_count == 0 and summary.get("document_count", 0) > 0:
            raise RuntimeError(f"Rebuild validation failed: Staged collection has 0 chunks despite {summary.get('document_count')} documents.")

        # Probe query using the LOCAL offline embedding model (never ChromaDB default ONNX download)
        if staged_count > 0:
            from app.ingestion.embed_and_store import get_embedding_model
            probe_model = get_embedding_model()
            probe_emb = probe_model.encode(
                ["institutional policy academic regulations"],
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            probe_vec = probe_emb[0].tolist() if hasattr(probe_emb[0], "tolist") else list(probe_emb[0])
            probe_res = staged_col.query(query_embeddings=[probe_vec], n_results=1)
            if not probe_res or not probe_res.get("ids") or len(probe_res["ids"][0]) == 0:
                raise RuntimeError("Rebuild validation failed: Probe query returned no results against staged vector store.")

        logger.info("Staged vector-store validated successfully: %d chunks indexed.", staged_count)

        # 3. Safe replacement with rollback backup
        clear_collection_cache()
        gc.collect()

        backup_dir = Path(tempfile.mkdtemp(prefix="amipo_vstore_bak_"))

        # Backup live files if they exist
        if target_chroma_dir.exists():
            shutil.copytree(target_chroma_dir, backup_dir / "vectorstore")
        if target_manifest_path.exists():
            shutil.copy2(target_manifest_path, backup_dir / target_manifest_path.name)
        if target_chunks_path.exists():
            shutil.copy2(target_chunks_path, backup_dir / target_chunks_path.name)

        try:
            # Replace target directory contents safely (works on Docker volume mount points too)
            _replace_directory_contents(stage_chroma, target_chroma_dir)

            if stage_manifest.exists():
                target_manifest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(stage_manifest, target_manifest_path)

            if stage_chunks.exists():
                target_chunks_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(stage_chunks, target_chunks_path)

        except Exception as replace_exc:
            logger.error("Error during vectorstore replacement; triggering automatic rollback: %s", replace_exc)
            # Rollback from backup
            if (backup_dir / "vectorstore").exists():
                _replace_directory_contents(backup_dir / "vectorstore", target_chroma_dir)
            if (backup_dir / target_manifest_path.name).exists():
                shutil.copy2(backup_dir / target_manifest_path.name, target_manifest_path)
            if (backup_dir / target_chunks_path.name).exists():
                shutil.copy2(backup_dir / target_chunks_path.name, target_chunks_path)
            raise RuntimeError(f"Vector store replacement failed; rollback restored. Original error: {replace_exc}") from replace_exc

        # Refresh caches & in-memory state
        clear_collection_cache()
        gc.collect()
        try:
            from app.core.orchestrator import reset_cached_bm25_index, get_cached_bm25_index
            from app.core.cache import invalidate_all_caches
            from app.retrieval.window_expansion import reset_chunk_index_map
            reset_chunk_index_map()
            reset_cached_bm25_index()
            get_cached_bm25_index()
            invalidate_all_caches()
            from app.core.entities import get_entity_registry
            get_entity_registry(force_reload=True)
        except Exception as exc:
            logger.warning("Could not refresh BM25 index, caches, or entity registry after rebuild: %s", exc)

        summary["force_rebuild"] = True
        summary["safe_staged"] = True
        summary["duration_seconds"] = round(time.time() - start_time, 2)
        return summary

    finally:
        # Cleanup staging and backup dirs
        try:
            clear_collection_cache()
            gc.collect()
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            if backup_dir and backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
        except Exception as cleanup_err:
            logger.debug("Staging cleanup notice: %s", cleanup_err)


def run_incremental_ingestion(
    documents_dir: Optional[Path | str] = None,
    persist_dir: Optional[Path | str] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    force_rebuild: bool = False,
    manifest_path: Optional[Path] = None,
    chunks_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Runs incremental document ingestion using SHA-256 file hashes.

    When force_rebuild=True, delegates to safe staging and validation before replacement.
    """
    if force_rebuild:
        return _safe_staged_rebuild(
            documents_dir=documents_dir,
            persist_dir=persist_dir,
            collection_name=collection_name,
            manifest_path=manifest_path,
            chunks_path=chunks_path,
        )
    return _run_incremental_internal(
        documents_dir=documents_dir,
        persist_dir=persist_dir,
        collection_name=collection_name,
        force_rebuild=False,
        manifest_path=manifest_path,
        chunks_path=chunks_path,
    )


def _run_incremental_internal(
    documents_dir: Optional[Path | str] = None,
    persist_dir: Optional[Path | str] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    force_rebuild: bool = False,
    manifest_path: Optional[Path] = None,
    chunks_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Internal incremental document ingestion execution.

    Workflow:
    1. Loads current manifest and cached chunks.
    2. Identifies:
       - Skipped files (hash unchanged)
       - Updated files (hash changed -> purge old chunks & re-embed)
       - Added files (new files -> chunk & embed)
       - Deleted files (removed from disk -> purge chunks from ChromaDB & BM25)
    3. Updates ChromaDB, chunks.json, and ingestion_manifest.json.
    4. Refreshes BM25 index in memory.
    """
    start_time = time.time()
    docs_dir = Path(documents_dir) if documents_dir else settings.documents_dir
    chroma_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    m_path = _resolve_manifest_path(manifest_path)
    c_path = _resolve_chunks_path(chunks_path)

    logger.info("Starting incremental ingestion [force_rebuild=%s] on %s", force_rebuild, docs_dir)

    manifest = load_manifest(m_path)
    if force_rebuild:
        manifest["files"] = {}
        manifest["errors"] = []

    existing_manifest_files: Dict[str, Dict[str, Any]] = manifest.get("files", {})
    existing_chunks = load_cached_chunks(c_path)
    chunks_by_file: Dict[str, List[ChunkRecord]] = {}
    for c in existing_chunks:
        chunks_by_file.setdefault(c.source_file, []).append(c)

    # Scan documents on disk (.pdf, .txt, .md, .csv), excluding bulk student nominal rolls
    # Prefer PDFs if both .pdf and .txt exist for same stem
    supported_extensions = {".pdf", ".txt", ".md", ".csv"}
    all_disk_files = [
        f for f in docs_dir.iterdir()
        if f.is_file()
        and f.suffix.lower() in supported_extensions
        and not f.name.endswith(".py")
        and not is_excluded_from_policy_rag(f)
    ]

    pdf_stems = {f.stem for f in all_disk_files if f.suffix.lower() == ".pdf"}
    eligible_files: List[Path] = []
    for f in all_disk_files:
        if f.suffix.lower() in (".txt", ".md") and f.stem in pdf_stems:
            continue
        eligible_files.append(f)

    disk_filenames: Set[str] = {f.name for f in eligible_files}
    manifest_filenames: Set[str] = set(existing_manifest_files.keys())

    added_files: List[str] = []
    updated_files: List[str] = []
    skipped_files: List[str] = []
    deleted_files: List[str] = list(manifest_filenames - disk_filenames)
    errors: List[str] = []

    # 1. Process deletions
    for del_file in deleted_files:
        logger.info("Detected deleted document: %s. Removing from index.", del_file)
        delete_file_chunks_from_chroma(del_file, collection_name=collection_name, persist_dir=chroma_dir)
        chunks_by_file.pop(del_file, None)
        existing_manifest_files.pop(del_file, None)

    # 2. Process added or modified files
    for file_path in eligible_files:
        fname = file_path.name
        try:
            curr_hash = compute_file_sha256(file_path)
        except Exception as exc:
            err = f"Failed calculating SHA-256 for {fname}: {exc}"
            logger.error(err)
            errors.append(err)
            continue

        prev_info = existing_manifest_files.get(fname)
        is_changed = prev_info is None or prev_info.get("sha256") != curr_hash or force_rebuild

        if not is_changed:
            skipped_files.append(fname)
            continue

        # File is new or updated
        if prev_info is not None:
            updated_files.append(fname)
            # Purge previous chunks from ChromaDB before re-inserting
            delete_file_chunks_from_chroma(fname, collection_name=collection_name, persist_dir=chroma_dir)
            chunks_by_file.pop(fname, None)
        else:
            added_files.append(fname)

        # Validate file
        val = validate_document(file_path)
        if not val["is_valid"]:
            err = f"Validation failed for {fname}: {val['error']}"
            logger.warning(err)
            errors.append(err)
            continue

        if val["warning"]:
            logger.warning("Document warning for %s: %s", fname, val["warning"])

        # Extract and chunk
        try:
            loaded_docs = load_document(file_path)
            if not loaded_docs:
                logger.warning("No text extracted from document %s", fname)
                chunks_by_file[fname] = []
                existing_manifest_files[fname] = {
                    "sha256": curr_hash,
                    "size_bytes": file_path.stat().st_size,
                    "last_modified": file_path.stat().st_mtime,
                    "chunk_count": 0,
                    "chunk_ids": [],
                    "status": "warning_empty",
                    "warning": val["warning"] or "No extractable text found",
                    "last_indexed": datetime.now(timezone.utc).isoformat(),
                }
                continue

            file_chunks = chunk_documents(loaded_docs)
            chunks_by_file[fname] = file_chunks

            from app.ingestion.injection_scanner import scan_content_for_injection
            sec_warnings = []
            for chunk in file_chunks:
                scan_rep = scan_content_for_injection(chunk.text, source_identifier=f"{fname}:{chunk.chunk_id}")
                if not scan_rep.is_clean:
                    sec_warnings.extend([f.matched_text for f in scan_rep.findings])

            # Embed and upsert into ChromaDB
            if file_chunks:
                embed_and_store_chunks(
                    chunks=file_chunks,
                    collection_name=collection_name,
                    persist_dir=chroma_dir,
                )

            existing_manifest_files[fname] = {
                "sha256": curr_hash,
                "size_bytes": file_path.stat().st_size,
                "last_modified": file_path.stat().st_mtime,
                "chunk_count": len(file_chunks),
                "chunk_ids": [c.chunk_id for c in file_chunks],
                "status": "indexed",
                "warning": val["warning"],
                "security_warnings": sec_warnings if sec_warnings else None,
                "last_indexed": datetime.now(timezone.utc).isoformat(),
            }
            logger.info("Indexed %s -> %d chunks generated (security flags: %d)", fname, len(file_chunks), len(sec_warnings))

        except Exception as exc:
            err = f"Failed processing document {fname}: {exc}"
            logger.exception(err)
            errors.append(err)

    # 3. Assemble full chunk list and save
    all_active_chunks: List[ChunkRecord] = []
    for file_chunks in chunks_by_file.values():
        all_active_chunks.extend(file_chunks)

    save_cached_chunks(all_active_chunks, c_path)

    # 4. Invalidate global in-memory BM25 index, window map, and caches
    try:
        from app.core.orchestrator import reset_cached_bm25_index, get_cached_bm25_index
        from app.core.cache import invalidate_all_caches
        from app.retrieval.window_expansion import reset_chunk_index_map
        invalidate_all_caches()
        reset_chunk_index_map()
        reset_cached_bm25_index()
        get_cached_bm25_index()  # Warm up the new index
        logger.info("BM25 in-memory index refreshed with %d active chunks and all caches cleared", len(all_active_chunks))
        from app.core.entities import get_entity_registry
        get_entity_registry(force_reload=True)
        logger.info("Entity vocabulary reloaded from canonical views on reindex.")
    except Exception as exc:
        logger.warning("Could not refresh BM25 index, caches, or entity registry: %s", exc)

    # 5. Save updated manifest
    now_iso = datetime.now(timezone.utc).isoformat()
    manifest["last_indexed_time"] = now_iso
    manifest["total_chunks"] = len(all_active_chunks)
    manifest["files"] = existing_manifest_files
    manifest["errors"] = errors
    save_manifest(manifest, m_path)

    # 6. Verify Chroma collection count
    collection = get_or_create_collection(collection_name=collection_name, persist_dir=chroma_dir)
    collection_total = collection.count()
    duration = round(time.time() - start_time, 2)

    summary = {
        "status": "success",
        "force_rebuild": force_rebuild,
        "added_files": added_files,
        "updated_files": updated_files,
        "deleted_files": deleted_files,
        "skipped_files": skipped_files,
        "document_count": len(existing_manifest_files),
        "chunk_count": len(all_active_chunks),
        "collection_total": collection_total,
        "errors": errors,
        "last_indexed_time": now_iso,
        "duration_seconds": duration,
    }

    logger.info("Incremental ingestion finished in %.2fs: %s", duration, summary)
    return summary


def get_ingestion_status(
    documents_dir: Optional[Path | str] = None,
    persist_dir: Optional[Path | str] = None,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    manifest_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Retrieves current ingestion status, manifest breakdown, and live counts."""
    chroma_dir = Path(persist_dir) if persist_dir else settings.vectorstore_path
    m_path = _resolve_manifest_path(manifest_path)
    manifest = load_manifest(m_path)

    collection = get_or_create_collection(collection_name=collection_name, persist_dir=chroma_dir)
    collection_count = collection.count()

    files_list = []
    for fname, meta in manifest.get("files", {}).items():
        files_list.append({
            "filename": fname,
            "size_bytes": meta.get("size_bytes", 0),
            "chunk_count": meta.get("chunk_count", 0),
            "sha256": meta.get("sha256", "")[:12] + "...",
            "status": meta.get("status", "unknown"),
            "warning": meta.get("warning"),
            "last_indexed": meta.get("last_indexed"),
        })

    return {
        "status": "ok",
        "document_count": len(manifest.get("files", {})),
        "chunk_count": manifest.get("total_chunks", 0),
        "collection_total": collection_count,
        "last_indexed_time": manifest.get("last_indexed_time"),
        "files": files_list,
        "errors": manifest.get("errors", []),
    }
