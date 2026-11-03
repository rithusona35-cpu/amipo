"""CLI script for manual or scheduled reindexing (Step E6).

Usage:
    python scripts/reindex.py
    python scripts/reindex.py --force-full
    python scripts/reindex.py --directory data/documents --db data/database/institution.db

Handles:
1. Detecting new, modified, and deleted files using SHA-256 digests in manifest.json.
2. Synchronizing ChromaDB vector collection and in-memory BM25 index.
3. Refreshing SQLite views and counting database records.
4. Logging timing, counts, and error summaries.
"""

import argparse
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.database.init_db import get_db_connection
from app.ingestion.incremental import run_incremental_ingestion

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [reindex] %(message)s",
)
logger = logging.getLogger("scripts.reindex")


def refresh_database_views(db_path: Path) -> dict:
    """Verifies and refreshes reporting views in SQLite."""
    stats = {}
    if not db_path.exists():
        logger.warning("Database file not found at %s. Skipping view refresh.", db_path)
        return {"status": "skipped", "reason": "db_not_found"}

    conn = get_db_connection(str(db_path))
    try:
        # Re-create reporting views if needed
        with conn:
            conn.execute("""
                CREATE VIEW IF NOT EXISTS v_schedules AS
                SELECT course_code, course_name, day_of_week, time_slot, room, instructor
                FROM schedules;
            """)
            conn.execute("""
                CREATE VIEW IF NOT EXISTS v_student_summary AS
                SELECT student_id, name, department, cgpa, standing_arrears, year_of_study, status
                FROM students;
            """)

        # Count tables
        for table in ["students", "attendance", "grades", "schedules", "companies", "admitted_students"]:
            try:
                row = conn.execute(f"SELECT count(*) FROM {table};").fetchone()
                stats[table] = row[0] if row else 0
            except Exception as e:
                stats[table] = f"error: {e}"

        logger.info("Database views synchronized. Table row counts: %s", stats)
        return {"status": "ok", "tables": stats}
    except Exception as exc:
        logger.error("Failed to refresh database views: %s", exc)
        return {"status": "error", "error": str(exc)}
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="AMYPO QA Data Reindex & Refresh Utility")
    parser.add_argument(
        "--force-full",
        action="store_true",
        help="Ignore cached hashes and force complete re-extraction and re-embedding",
    )
    parser.add_argument(
        "--directory",
        type=Path,
        default=PROJECT_ROOT / "data" / "documents",
        help="Path to documents folder (default: data/documents)",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=PROJECT_ROOT / "data" / "database" / "institution.db",
        help="Path to institutional SQLite DB (default: data/database/institution.db)",
    )
    args = parser.parse_args()

    start_time = time.time()
    logger.info("=================================================================")
    logger.info(" STARTING INSTITUTIONAL DATA REFRESH & REINDEX")
    logger.info(" Mode: %s | Directory: %s", "FORCE-FULL" if args.force_full else "INCREMENTAL", args.directory)
    logger.info("=================================================================")

    # 1. Document Ingestion & Vector / BM25 Indexing
    try:
        result = run_incremental_ingestion(
            documents_dir=args.directory,
            force_rebuild=args.force_full,
        )
        added = result.get("added_files", [])
        updated = result.get("updated_files", [])
        deleted = result.get("deleted_files", [])
        skipped = result.get("skipped_files", [])
        total_chunks = result.get("chunk_count", result.get("total_chunks_indexed", 0))

        logger.info(
            "Document reindex completed in %.2fs: Added=%d, Updated=%d, Deleted=%d, Skipped=%d | Total Chunks=%d",
            result.get("duration_seconds", 0.0),
            len(added),
            len(updated),
            len(deleted),
            len(skipped),
            total_chunks,
        )
        if result.get("errors"):
            logger.warning("Ingestion emitted %d errors/warnings:", len(result["errors"]))
            for err in result["errors"]:
                logger.warning("  - %s", err)
    except Exception as exc:
        logger.exception("Document reindex failed: %s", exc)
        sys.exit(1)

    # 2. Database View Refresh
    db_result = refresh_database_views(args.db)

    # 3. Reload Entity Vocabulary from Canonical Views
    try:
        from app.core.entities import get_entity_registry
        get_entity_registry(db_path=args.db, force_reload=True)
        logger.info("Entity vocabulary successfully reloaded from canonical views.")
    except Exception as exc:
        logger.warning("Could not reload entity vocabulary: %s", exc)

    # 4. Invalidate Query & Embedding Caches (STEP SPEED)
    try:
        from app.core.cache import invalidate_all_caches
        invalidate_all_caches()
        logger.info("All query and embedding caches invalidated on reindex.")
    except Exception as exc:
        logger.warning("Could not invalidate caches: %s", exc)

    total_duration = time.time() - start_time
    logger.info("=================================================================")
    logger.info(" REINDEX COMPLETED SUCCESSFULLY (Total Elapsed: %.2fs)", total_duration)
    logger.info(" Manifest: %s (data_version: %s)", result.get("manifest_path"), result.get("data_version", "v1"))
    logger.info("=================================================================")


if __name__ == "__main__":
    main()
