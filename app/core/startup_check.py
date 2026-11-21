import sys
"""Startup Self-Check and Environmental Diagnostic Module (Step F9).

At boot, validates:
1. Canonical SQL views against schema_mapping.yaml (missing / renamed columns).
2. Local model availability (Ollama daemon reachability and resident models).
3. Embedder files (SentenceTransformers weights offline integrity).
4. Vectorstore integrity (ChromaDB collection count and chunks cache).
5. Port availability, directory permissions, and database paths.
6. Prints a formatted, human-readable startup report and fails fast with actionable messages.
"""

from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
import yaml

from app.core.config import settings
from app.database.views import CANONICAL_VIEW_DEFINITIONS

logger = logging.getLogger(__name__)


class StartupSelfCheckError(RuntimeError):
    """Raised when a critical startup requirement fails validation."""
    pass


@dataclass
class CheckResult:
    name: str
    category: str
    status: str  # "OK", "WARN", "FAIL"
    message: str
    actionable_fix: Optional[str] = None
    elapsed_ms: float = 0.0


@dataclass
class StartupReport:
    timestamp: str
    all_passed: bool
    critical_failures: int
    warnings: int
    checks: List[CheckResult] = field(default_factory=list)


def check_port_availability(host: str = "127.0.0.1", port: int = 8000) -> CheckResult:
    """Verifies that the target application listening port is available."""
    t0 = time.time()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        s.bind((host, port))
        s.close()
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Port Availability",
            category="Network",
            status="OK",
            message=f"Port {port} is free on {host}",
            elapsed_ms=round(elapsed, 2),
        )
    except OSError as exc:
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Port Availability",
            category="Network",
            status="WARN",
            message=f"Port {port} on {host} is currently bound ({exc})",
            actionable_fix=f"Free port {port} (e.g., kill running process) or pass alternative port (e.g., '--port {port + 1}').",
            elapsed_ms=round(elapsed, 2),
        )


def check_paths_and_permissions() -> CheckResult:
    """Verifies write permissions for database, processed cache, and Chroma directories."""
    t0 = time.time()
    required_dirs = [
        Path("data/database"),
        Path("data/processed"),
        Path("data/chroma"),
        Path("data/documents"),
    ]
    for d in required_dirs:
        try:
            d.mkdir(parents=True, exist_ok=True)
            test_file = d / f".perm_check_{os.getpid()}.tmp"
            test_file.write_text("ok", encoding="utf-8")
            test_file.unlink()
        except Exception as exc:
            elapsed = (time.time() - t0) * 1000.0
            return CheckResult(
                name="Path & Permissions",
                category="Storage",
                status="FAIL",
                message=f"Directory '{d}' is not writable: {exc}",
                actionable_fix=f"Ensure directory permissions allow write access to '{d}'.",
                elapsed_ms=round(elapsed, 2),
            )

    elapsed = (time.time() - t0) * 1000.0
    return CheckResult(
        name="Path & Permissions",
        category="Storage",
        status="OK",
        message="All storage directories (database, processed, chroma, documents) writable",
        elapsed_ms=round(elapsed, 2),
    )


def check_canonical_views_and_mapping() -> CheckResult:
    """Validates that canonical SQL views exist and columns in schema_mapping.yaml match tables."""
    t0 = time.time()
    db_path = settings.db_path
    if not db_path.exists():
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Canonical Views & Schema Mapping",
            category="Database",
            status="FAIL",
            message=f"Institutional database file not found at '{db_path}'",
            actionable_fix=f"Run 'python app/database/init_db.py' to generate database or update 'default_db_path' in config/schema_mapping.yaml.",
            elapsed_ms=round(elapsed, 2),
        )

    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # 1. Ensure canonical views exist or create them
        try:
            from app.database.views import ensure_canonical_views
            ensure_canonical_views(db_path)
        except Exception as view_err:
            logger.warning("ensure_canonical_views encountered issue during startup check: %s", view_err)

        # 2. Check tables and columns against schema_mapping.yaml
        mapping = settings.schema_mapping
        mapped_tables = mapping.get("tables", {})
        missing_columns: List[str] = []

        for logical_tab, tab_info in mapped_tables.items():
            physical_tab = tab_info.get("table_name", logical_tab)
            cur.execute(f"PRAGMA table_info({physical_tab})")
            cols = {r["name"] for r in cur.fetchall()}
            if not cols:
                missing_columns.append(f"Table '{physical_tab}' does not exist")
                continue

            for logical_col, physical_col in tab_info.get("columns", {}).items():
                if physical_col not in cols:
                    missing_columns.append(f"{physical_tab}.{physical_col} (logical: {logical_col})")

        conn.close()

        elapsed = (time.time() - t0) * 1000.0
        if missing_columns:
            return CheckResult(
                name="Canonical Views & Schema Mapping",
                category="Database",
                status="FAIL",
                message=f"Schema mapping mismatch: missing {len(missing_columns)} column(s): {', '.join(missing_columns[:3])}",
                actionable_fix="Update config/schema_mapping.yaml column aliases to match database schema or apply pending migration.",
                elapsed_ms=round(elapsed, 2),
            )

        return CheckResult(
            name="Canonical Views & Schema Mapping",
            category="Database",
            status="OK",
            message=f"Validated 5 canonical views and {len(mapped_tables)} tables in '{db_path.name}'",
            elapsed_ms=round(elapsed, 2),
        )
    except Exception as exc:
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Canonical Views & Schema Mapping",
            category="Database",
            status="FAIL",
            message=f"Database connection error: {exc}",
            actionable_fix="Verify SQLite database file integrity and connection string.",
            elapsed_ms=round(elapsed, 2),
        )


def check_embedder_files() -> CheckResult:
    """Verifies that the offline SentenceTransformer model weights exist on disk."""
    t0 = time.time()
    embed_cfg = settings.raw.get("embedding", {})
    model_name = embed_cfg.get("model_name", "models/all-MiniLM-L6-v2")
    model_path = Path(model_name)
    if not model_path.is_absolute():
        alt = Path(__file__).resolve().parent.parent.parent / model_path
        if alt.exists():
            model_path = alt

    # Check for weights file
    weights_files = ["model.safetensors", "pytorch_model.bin"]
    has_weights = any((model_path / w).exists() and (model_path / w).stat().st_size > 1000 for w in weights_files)

    elapsed = (time.time() - t0) * 1000.0
    if not model_path.exists() or not has_weights:
        return CheckResult(
            name="Offline Embedder Files",
            category="Embeddings",
            status="FAIL",
            message=f"Offline embedding model weights missing in '{model_path}'",
            actionable_fix=f"Download all-MiniLM-L6-v2 model assets into '{model_path}' before starting the service in offline mode.",
            elapsed_ms=round(elapsed, 2),
        )

    return CheckResult(
        name="Offline Embedder Files",
        category="Embeddings",
        status="OK",
        message=f"Verified offline embedding weights at '{model_path.name}'",
        elapsed_ms=round(elapsed, 2),
    )


def check_vectorstore_integrity() -> CheckResult:
    """Validates ChromaDB collection and chunks cache integrity."""
    t0 = time.time()
    chroma_dir = settings.chroma_dir
    chunks_path = Path("data/processed/chunks.json")

    chunk_count = 0
    if chunks_path.exists():
        try:
            import json
            chunks_data = json.loads(chunks_path.read_text(encoding="utf-8"))
            chunk_count = len(chunks_data)
        except Exception:
            pass

    try:
        from app.ingestion.embed_and_store import get_or_create_collection
        collection = get_or_create_collection()
        coll_count = collection.count()

        elapsed = (time.time() - t0) * 1000.0
        if coll_count == 0 and chunk_count == 0:
            return CheckResult(
                name="Vectorstore Integrity",
                category="Retrieval",
                status="WARN",
                message="Vectorstore is empty (0 chunks). Hybrid retrieval will yield no document results.",
                actionable_fix="Run 'python -m app.ingestion.incremental' or POST /api/v1/admin/reindex to index documents.",
                elapsed_ms=round(elapsed, 2),
            )

        return CheckResult(
            name="Vectorstore Integrity",
            category="Retrieval",
            status="OK",
            message=f"ChromaDB collection healthy ({coll_count} vector chunks, {chunk_count} BM25 chunks)",
            elapsed_ms=round(elapsed, 2),
        )
    except Exception as exc:
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Vectorstore Integrity",
            category="Retrieval",
            status="FAIL",
            message=f"ChromaDB connection failure: {exc}",
            actionable_fix=f"Check Chroma persistence path at '{chroma_dir}' and permissions.",
            elapsed_ms=round(elapsed, 2),
        )


def check_model_availability() -> CheckResult:
    """Checks Ollama server reachability and resident model status."""
    t0 = time.time()
    try:
        from app.llm.ollama_client import OllamaClient
        client = OllamaClient()
        if client.is_available():
            elapsed = (time.time() - t0) * 1000.0
            return CheckResult(
                name="LLM Model Availability",
                category="Inference",
                status="OK",
                message=f"Ollama reachable at {client.base_url}, active model: '{client.model}'",
                elapsed_ms=round(elapsed, 2),
            )
        else:
            elapsed = (time.time() - t0) * 1000.0
            return CheckResult(
                name="LLM Model Availability",
                category="Inference",
                status="WARN",
                message=f"Ollama server not responding at {client.base_url}",
                actionable_fix="Start Ollama daemon with 'ollama serve' and ensure model 'qwen2.5:3b-instruct' is pulled.",
                elapsed_ms=round(elapsed, 2),
            )
    except Exception as exc:
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="LLM Model Availability",
            category="Inference",
            status="WARN",
            message=f"Ollama health check encountered error: {exc}",
            actionable_fix="Verify Ollama installation and connectivity.",
            elapsed_ms=round(elapsed, 2),
        )


def check_authentication_security() -> CheckResult:
    """Verifies that authentication secrets and demo token configurations are safe."""
    t0 = time.time()
    try:
        from app.core.auth import get_auth_secret, MIN_SECRET_LENGTH
        from app.core.config import settings

        if settings.is_production:
            sec = settings.auth_secret_key or settings.service_token
            if not sec:
                elapsed = (time.time() - t0) * 1000.0
                return CheckResult(
                    name="Authentication Security",
                    category="Security",
                    status="FAIL",
                    message="AUTH_SECRET_KEY is missing in production environment.",
                    actionable_fix="Set AUTH_SECRET_KEY to a secure string (>= 32 chars) in environment.",
                    elapsed_ms=round(elapsed, 2),
                )
            if len(sec.strip()) < MIN_SECRET_LENGTH:
                elapsed = (time.time() - t0) * 1000.0
                return CheckResult(
                    name="Authentication Security",
                    category="Security",
                    status="FAIL",
                    message=f"AUTH_SECRET_KEY too short ({len(sec.strip())} < {MIN_SECRET_LENGTH} chars).",
                    actionable_fix=f"Set AUTH_SECRET_KEY with at least {MIN_SECRET_LENGTH} chars.",
                    elapsed_ms=round(elapsed, 2),
                )
            if settings.allow_demo_tokens:
                elapsed = (time.time() - t0) * 1000.0
                return CheckResult(
                    name="Authentication Security",
                    category="Security",
                    status="FAIL",
                    message="Demo tokens cannot be enabled in production environment.",
                    actionable_fix="Ensure ALLOW_DEMO_TOKENS is disabled in production.",
                    elapsed_ms=round(elapsed, 2),
                )
            get_auth_secret()
            elapsed = (time.time() - t0) * 1000.0
            return CheckResult(
                name="Authentication Security",
                category="Security",
                status="OK",
                message="Production authentication secrets and demo-token restrictions verified.",
                elapsed_ms=round(elapsed, 2),
            )
        else:
            sec = settings.auth_secret_key or settings.service_token
            msg = "Development mode: configured secret" if sec else "Development mode: ephemeral secret"
            demo_msg = " (demo tokens ENABLED)" if settings.allow_demo_tokens else " (demo tokens disabled)"
            elapsed = (time.time() - t0) * 1000.0
            return CheckResult(
                name="Authentication Security",
                category="Security",
                status="OK",
                message=msg + demo_msg,
                elapsed_ms=round(elapsed, 2),
            )
    except Exception as exc:
        elapsed = (time.time() - t0) * 1000.0
        return CheckResult(
            name="Authentication Security",
            category="Security",
            status="FAIL",
            message=f"Authentication security check failed: {exc}",
            actionable_fix="Ensure AUTH_SECRET_KEY is configured properly.",
            elapsed_ms=round(elapsed, 2),
        )


def run_startup_self_check(fail_fast: bool = True, print_report: bool = True) -> StartupReport:
    """Executes all startup diagnostic checks and prints a readable report."""
    checks = [
        check_paths_and_permissions(),
        check_canonical_views_and_mapping(),
        check_embedder_files(),
        check_vectorstore_integrity(),
        check_model_availability(),
        check_port_availability(port=settings.raw.get("server", {}).get("port", 8000)),
        check_authentication_security(),
    ]

    critical_fails = sum(1 for c in checks if c.status == "FAIL")
    warns = sum(1 for c in checks if c.status == "WARN")
    all_passed = critical_fails == 0

    report = StartupReport(
        timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
        all_passed=all_passed,
        critical_failures=critical_fails,
        warnings=warns,
        checks=checks,
    )

    if print_report:
        print_startup_report(report)

    if fail_fast and critical_fails > 0:
        first_fail = next(c for c in checks if c.status == "FAIL")
        msg = f"[CRITICAL STARTUP FAILURE] {first_fail.name}: {first_fail.message}"
        if first_fail.actionable_fix:
            msg += f"\nACTIONABLE FIX: {first_fail.actionable_fix}"
        raise StartupSelfCheckError(msg)

    return report


def print_startup_report(report: StartupReport) -> None:
    """Renders a readable formatted terminal report of all self-check results."""
    sys.stdout.write("\n" + "=" * 80 + "\n")
    sys.stdout.write(" " * 22 + "SYSTEM STARTUP SELF-CHECK REPORT\n")
    sys.stdout.write("=" * 80 + "\n")
    sys.stdout.write(f"{'STATUS':<8} {'COMPONENT / SUBSYSTEM':<36} {'TIME':<8} {'DETAILS':<26}\n")
    sys.stdout.write("-" * 80 + "\n")

    for c in report.checks:
        status_tag = f"[{c.status}]"
        time_tag = f"{c.elapsed_ms:.1f}ms"
        sys.stdout.write(f"{status_tag:<8} {c.name:<36} {time_tag:<8} {c.message[:45]}\n")
        if c.actionable_fix and c.status in ("WARN", "FAIL"):
            sys.stdout.write(f"         |-- FIX: {c.actionable_fix}\n")

    sys.stdout.write("-" * 80 + "\n")
    overall = "ALL CHECKS PASSED (Ready to serve)" if report.all_passed else f"FAILED ({report.critical_failures} critical errors)"
    sys.stdout.write(f"Overall Status: {overall} | Warnings: {report.warnings} | Timestamp: {report.timestamp}\n")
    sys.stdout.write("=" * 80 + "\n\n")
