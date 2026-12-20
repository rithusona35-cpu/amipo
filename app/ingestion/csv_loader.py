"""CSV and tabular document extraction module.

Parses CSV files into structured, readable document representations for
semantic chunking, BM25 indexing, and vectorstore ingestion.
"""

import csv
import logging
from pathlib import Path
from typing import Any, Dict, List

from app.ingestion.pdf_loader import LoadedDocument, clean_extracted_text

logger = logging.getLogger(__name__)


def extract_from_csv(csv_path: Path | str) -> List[LoadedDocument]:
    """Extracts structured text from a CSV file, representing rows as semantic facts."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV document not found: {path}")

    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                logger.warning("CSV file has no header columns: %s", path.name)
                return []
            headers = [h.strip() for h in reader.fieldnames if h]
            rows = list(reader)
    except Exception as exc:
        logger.error("Failed to read CSV %s: %s", path.name, exc)
        raise

    MAX_CSV_ROWS = 2000
    if len(rows) > MAX_CSV_ROWS:
        logger.warning(
            "Large CSV detected in %s (%d rows); capping textual extraction to first %d rows to protect memory budget.",
            path.name,
            len(rows),
            MAX_CSV_ROWS,
        )

    lines: List[str] = [
        f"# Institutional Tabular Data: {path.name}",
        f"Columns: {', '.join(headers)}",
        f"Total Records: {len(rows)} (extracted: {min(len(rows), MAX_CSV_ROWS)})\n",
    ]

    for idx, row in enumerate(rows[:MAX_CSV_ROWS], 1):
        fields = [f"{k}: {v.strip()}" for k, v in row.items() if k and v is not None and v.strip()]
        if fields:
            lines.append(f"Row {idx}: {', '.join(fields)}")

    raw_text = "\n".join(lines)
    cleaned_text = clean_extracted_text(raw_text)
    if not cleaned_text:
        return []

    import hashlib
    path_fp = hashlib.sha256(str(path.resolve().as_posix()).encode("utf-8")).hexdigest()[:6]
    return [
        LoadedDocument(
            document_id=f"{path.stem}_csv_{path_fp}",
            source_file=path.name,
            document_type="csv",
            page=1,
            text=cleaned_text,
            metadata={
                "total_rows": len(rows),
                "columns": headers,
                "file_path": str(path.as_posix()),
            },
        )
    ]
