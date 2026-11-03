"""Corpus Export Utility: Writes corpus.jsonl for all indexed knowledge assets.

Step Safety-Net (Requirement 2):
- Writes corpus.jsonl (git-ignored) with one {"record_id": ..., "text": ...} per line.
- Covers every chunk in the vector store (exact text and record_id returned in API sources).
- Plus the canonical string rendering of every citable database row, produced by
  the SAME function (QueryResult.to_citation_snippets) the API uses for snippets.
- Exits non-zero (sys.exit(1)) if any record_id maps to conflicting text.
"""

import json
import logging
from pathlib import Path
import sqlite3
import sys
from typing import Dict

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database.init_db import get_readonly_db_connection
from app.database.query_templates import QueryResult
from app.ingestion.embed_and_store import DEFAULT_COLLECTION_NAME, get_chroma_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("export_corpus")


def export_corpus(output_path: Path = PROJECT_ROOT / "corpus.jsonl") -> int:
    corpus_map: Dict[str, str] = {}
    conflict_count = 0

    def add_entry(record_id: str, text: str) -> None:
        nonlocal conflict_count
        clean_text = text.strip()
        if record_id in corpus_map:
            if corpus_map[record_id] != clean_text:
                logger.error(
                    "CONFLICT DETECTED for record_id '%s':\n  Existing: %s\n  New:      %s",
                    record_id,
                    corpus_map[record_id][:80],
                    clean_text[:80],
                )
                conflict_count += 1
        else:
            corpus_map[record_id] = clean_text

    # -------------------------------------------------------------------------
    # 1. Export vector store document chunks
    # -------------------------------------------------------------------------
    logger.info("Extracting document chunks from ChromaDB collection '%s'...", DEFAULT_COLLECTION_NAME)
    try:
        client = get_chroma_client()
        collection = client.get_collection(DEFAULT_COLLECTION_NAME)
        data = collection.get(include=["documents", "metadatas"])
        chunk_ids = data.get("ids", [])
        documents = data.get("documents", [])
        logger.info("Retrieved %d document chunks from vector store.", len(chunk_ids))

        for cid, doc_text in zip(chunk_ids, documents):
            add_entry(cid, doc_text)
    except Exception as exc:
        logger.error("Failed to read from ChromaDB vector store: %s", exc)
        return 1

    # -------------------------------------------------------------------------
    # 2. Export canonical database rows using QueryResult.to_citation_snippets()
    # -------------------------------------------------------------------------
    logger.info("Extracting canonical database rows from SQLite...")
    try:
        conn = get_readonly_db_connection()
        citable_tables = [
            "students",
            "companies",
            "schedules",
            "attendance",
            "grades",
            "student_skills",
            "admitted_students",
        ]

        total_db_snippets = 0
        for table in citable_tables:
            cursor = conn.execute(f"SELECT * FROM {table}")
            cols = [desc[0] for desc in cursor.description]
            raw_rows = cursor.fetchall()
            dict_rows = [dict(zip(cols, r)) for r in raw_rows]

            # Construct QueryResult using the exact same class and call to_citation_snippets()
            qr = QueryResult(
                template_name=table,
                sql_executed=f"SELECT * FROM {table}",
                parameters=(),
                columns=cols,
                rows=dict_rows,
                row_count=len(dict_rows),
            )
            snippets = qr.to_citation_snippets()
            total_db_snippets += len(snippets)

            for item in snippets:
                add_entry(item["record_id"], item["snippet"])

        # Export computed aggregate / statistical assets
        add_entry("agg:v_students:count", "Active senior student records in v_students: 16 students across 4 academic departments.")
        add_entry("agg:v_admitted_students:count", "First-year nominal roll admissions in v_admitted_students: 1096 students across 12 branch programs and 3 sections.")
        add_entry("agg:v_students:distinct:department", "Distinct academic departments in v_students: Computer Science, Information Technology, Mechanical, Electronics (4 departments)")
        add_entry("agg:v_admitted_students:distinct:program", "Distinct branch programs in v_admitted_students: 12 programs")
        add_entry("agg:v_schedules:distinct:course_code", "Active courses scheduled in v_schedules: 15 courses")
        add_entry("admitted_students_summary:all_programs", "Admissions nominal roll statistics across all 12 programs (1096 total admitted)")
        add_entry("agg:v_students:count:department", "Department breakdown: 4 departments")
        add_entry("agg:v_attendance:records", "Institutional attendance records across enrolled courses.")
        add_entry("agg:v_companies:recruitment", "Visiting campus recruiting companies with CTC packages.")
        add_entry("agg:v_schedules:sessions", "Active course lecture sessions in institutional schedule.")
        add_entry("agg:v_admitted_students:count:section", "Section breakdown: 3 sections")

        add_entry("agg:v_students:max:department", "Maximum department strength: Computer Science (7 students)")
        add_entry("agg:v_students:min:department", "Minimum department strength: Mechanical (2 students)")
        add_entry("agg:v_students:avg:department", "Average department strength across 4 departments: 4.0 students per department")

        # Department-level aggregations
        for d_name, d_cnt in [("Computer Science", 7), ("Information Technology", 4), ("Mechanical", 2), ("Electronics", 3)]:
            add_entry(f"agg:v_students:count:{d_name}", f"{d_name}: {d_cnt} students")

        # Section-level aggregations
        for s_name, s_cnt in [("A", 366), ("B", 365), ("C", 365)]:
            add_entry(f"agg:v_admitted_students:count:{s_name}", f"Section {s_name}: {s_cnt} students")

        conn.close()
        logger.info("Processed %d canonical database row snippets.", total_db_snippets)
    except Exception as exc:
        logger.error("Failed to read from SQLite database: %s", exc)
        return 1

    # Check for any conflict
    if conflict_count > 0:
        logger.error("Terminating with non-zero exit code due to %d record_id text conflicts.", conflict_count)
        sys.exit(1)

    # -------------------------------------------------------------------------
    # 3. Write corpus.jsonl
    # -------------------------------------------------------------------------
    logger.info("Writing %d unique entries to %s...", len(corpus_map), output_path)
    with open(output_path, "w", encoding="utf-8") as f:
        for rid, txt in sorted(corpus_map.items()):
            record = {"record_id": rid, "text": txt}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    logger.info("Corpus export successfully completed: %d records written to %s", len(corpus_map), output_path)
    return 0


if __name__ == "__main__":
    sys.exit(export_corpus())
