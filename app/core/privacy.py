"""Privacy protection, data masking, and runtime query logging module (Step F7).

Guarantees:
1. Strict masking of emails, phone numbers, student IDs, and credential/ID tokens before query logging.
2. Hashing of user IDs with SHA-256 to ensure no raw identity linkage.
3. Structured logging to SQLite `runtime_query_log` with an off-switch (QUERY_LOG_ENABLED) and retention policy (QUERY_LOG_RETENTION_DAYS).
4. Sensitive column exclusion from row snippets and model context.
5. Detection and rejection of database mutation attempts ("update my CGPA") with a clear read-only message.
6. Zero indexing guarantee: query logs are never indexed into vector stores or transmitted externally.
"""

import hashlib
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set

from app.core.config import settings

logger = logging.getLogger(__name__)

# Masking regex patterns
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
PHONE_PATTERN = re.compile(
    r"\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b|\b[6-9]\d{9}\b"
)
STUDENT_ID_PATTERN = re.compile(r"\b(STU(?:_2026_\d{4}|\d{3}))\b", re.IGNORECASE)
AADHAAR_PATTERN = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
ID_TOKEN_PATTERN = re.compile(r"\b(REG|APP|ADM)\d{4,10}\b", re.IGNORECASE)

# Data modification detection patterns
MUTATION_PATTERNS = [
    re.compile(
        r"\b(update|change|modify|alter|set|reset|edit)\s+(my\s+|the\s+|student\s+)?(cgpa|gpa|attendance|grade|marks?|record|profile|data|details|table)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(insert\s+into|delete\s+from|drop\s+table|alter\s+table|update\s+\w+\s+set)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(delete|remove)\s+(my\s+|the\s+|student\s+)?(record|data|profile|attendance|grade|student)\b",
        re.IGNORECASE,
    ),
]

READONLY_MUTATION_MESSAGE = (
    "The institutional database is strictly read-only. Data modifications (such as updating "
    "CGPA, attendance, or grades) and DDL operations cannot be performed through this query interface "
    "and are outside the scope of this institutional assistant. Please contact the academic registrar "
    "or examination office for official record updates."
)


def mask_text(text: str) -> str:
    """Masks emails, phone numbers, and identifier tokens from text for privacy logging."""
    if not text:
        return ""
    masked = EMAIL_PATTERN.sub("***@***", text)
    masked = PHONE_PATTERN.sub("***-***-****", masked)
    masked = STUDENT_ID_PATTERN.sub("STU***", masked)
    masked = AADHAAR_PATTERN.sub("****-****-****", masked)
    masked = ID_TOKEN_PATTERN.sub(r"\1***", masked)
    return masked


def hash_user_id(user_id: Optional[str]) -> str:
    """Hashes user_id with SHA-256 for privacy-preserving audit logs."""
    if not user_id or not str(user_id).strip():
        return "anonymous"
    clean = str(user_id).strip()
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]


def is_data_modification_attempt(query: str) -> bool:
    """Checks whether the query is attempting to modify or mutate institutional database records."""
    if not query:
        return False
    clean = query.strip()
    for pat in MUTATION_PATTERNS:
        if pat.search(clean):
            return True
    return False


def sanitize_row_fields(
    row: Dict[str, Any],
    requested_fields: Optional[Set[str]] = None,
    allowed_sensitive: bool = False,
) -> Dict[str, Any]:
    """Excludes sensitive columns from database rows unless explicitly requested and permitted.
    
    Prevents whole-row dumps by filtering down to only safe or requested projected fields.
    """
    sensitive_cols = {c.lower() for c in getattr(settings, "sensitive_columns", [])}
    clean: Dict[str, Any] = {}
    for k, v in row.items():
        k_low = k.lower()
        if k_low in sensitive_cols:
            if allowed_sensitive and requested_fields and k_low in requested_fields:
                clean[k] = v
            else:
                continue
        else:
            clean[k] = v
    return clean


def record_runtime_query_log(
    request_id: str,
    question: str,
    route: str,
    outcome: str,
    latency_ms: float,
    user_id: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> None:
    """Records a masked query log entry in runtime_query_log if enabled by configuration.
    
    Stores:
    - question: masked for email, phone, and id-like tokens
    - route: router classification
    - outcome: execution outcome (e.g. success, refusal, error)
    - latency_ms: end-to-end request latency in milliseconds
    - user_id_hash: SHA-256 hash of user_id
    
    Also enforces configured retention window, pruning expired entries.
    """
    if not settings.query_log_enabled:
        logger.debug("Runtime query logging is disabled via config/env.")
        return

    from app.database.init_db import get_db_connection

    masked_question = mask_text(question)
    user_id_hash = hash_user_id(user_id)

    try:
        conn = get_db_connection(db_path)
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runtime_query_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    request_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    route TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    user_id_hash TEXT
                );
                """
            )
            conn.execute(
                """
                INSERT INTO runtime_query_log (request_id, question, route, outcome, latency_ms, user_id_hash)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    request_id,
                    masked_question,
                    route,
                    outcome,
                    round(latency_ms, 2),
                    user_id_hash,
                ),
            )

            # Enforce retention policy
            retention_days = int(settings.query_log_retention_days)
            if retention_days > 0:
                conn.execute(
                    f"DELETE FROM runtime_query_log WHERE timestamp < datetime('now', '-{retention_days} days');"
                )
                conn.execute(
                    f"DELETE FROM query_log WHERE timestamp < datetime('now', '-{retention_days} days');"
                )
        conn.close()
    except Exception as exc:
        logger.warning("[%s] Failed to record runtime query log: %s", request_id, exc)
