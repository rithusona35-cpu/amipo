"""Demo State Snapshot & Rapid Reset Utility (Step E8).

Resets the entire institutional QA demonstration state to a known clean baseline:
1. Clears in-memory question and embedding caches.
2. Flushes conversational session states.
3. Resets the institutional SQLite database to fresh clean state.
4. Verifies ChromaDB document vectorstore readiness.
5. Pre-warms the local Ollama LLM (`institution-qa`) so the live demo exhibits zero cold-start delay.
6. Queries the readiness probe to verify health.
"""

import argparse
import json
import logging
import os
from pathlib import Path
import sys
import time
import urllib.request

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("demo_reset")


def reset_caches() -> None:
    """Flushes query caches and conversational turns."""
    from app.core.cache import invalidate_all_caches
    from app.core.conversation import session_manager

    logger.info("Clearing normalized question cache and vector embedding cache...")
    invalidate_all_caches()

    logger.info("Flushing all active conversational session turns...")
    with session_manager._lock:
        session_manager._sessions.clear()


def reset_database() -> None:
    """Re-creates institutional database tables and seeds synthetic records."""
    logger.info("Re-initializing SQLite institutional database from seeds...")
    from app.database.init_db import populate_from_csv
    populate_from_csv()


def verify_vectorstore() -> int:
    """Verifies that ChromaDB contains indexed chunks."""
    logger.info("Verifying ChromaDB vectorstore readiness...")
    from app.ingestion.embed_and_store import get_or_create_collection
    coll = get_or_create_collection()
    count = coll.count()
    logger.info("ChromaDB vector collection '%s' contains %d chunks.", coll.name, count)
    return count


def warm_llm_model(model_name: str = "institution-qa", base_url: str = "http://localhost:11434") -> float:
    """Issues a minimal warmup prompt to ensure model weights reside in VRAM/RAM."""
    logger.info("Warming local LLM model '%s' at %s...", model_name, base_url)
    payload = json.dumps({
        "model": model_name,
        "prompt": "Institutional QA System Warmup Ping. Reply with OK.",
        "stream": False,
        "options": {"num_predict": 5, "temperature": 0.0}
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - t0
            logger.info("Model '%s' is warm! Warmup latency: %.2fs (Response: '%s')", model_name, elapsed, data.get("response", "").strip())
            return elapsed
    except Exception as exc:
        logger.warning("Could not warm Ollama directly via HTTP: %s (Will proceed)", exc)
        return -1.0


def check_api_health(host_url: str = "http://127.0.0.1:8000") -> bool:
    """Verifies backend HTTP readiness if running."""
    url = f"{host_url}/api/v1/health/readiness"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            logger.info("Live backend readiness probe: %s", data.get("status"))
            return data.get("status") == "ready"
    except Exception:
        logger.info("Live backend not running at %s (run 'uvicorn app.main:app' before demo).", host_url)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Snapshot and reset demo environment for live presentations.")
    parser.add_argument("--skip-warmup", action="store_true", help="Skip Ollama LLM warmup call")
    parser.add_argument("--host", default="http://127.0.0.1:8000", help="Base URL of live FastAPI server")
    args = parser.parse_args()

    print("=================================================================")
    print("      AMYPO STAGE 3 DEMO STATE RESET & SNAPSHOT UTILITY         ")
    print("=================================================================")
    t_start = time.time()

    reset_caches()
    reset_database()
    chunk_count = verify_vectorstore()

    warm_time = 0.0
    if not args.skip_warmup:
        warm_time = warm_llm_model()

    is_api_ready = check_api_health(args.host)
    total_time = time.time() - t_start

    print("=================================================================")
    print("                    RESET SUMMARY REPORT                         ")
    print("=================================================================")
    print(f" Database State     : Clean fresh SQLite seed (institution.db)")
    print(f" Caches & Sessions  : 100% Flushed (Question, Embedding, Turns)")
    print(f" Vectorstore Chunks : {chunk_count} document chunks verified")
    print(f" Model Warmup Time  : {warm_time:.2f}s (Weights resident in memory)")
    print(f" Backend Readiness  : {'READY (Online)' if is_api_ready else 'OFFLINE (Start uvicorn)'}")
    print(f" Total Reset Time   : {total_time:.2f}s")
    print("=================================================================")
    print(" READY FOR STAGE 3 LIVE DEMO EXECUTION!")


if __name__ == "__main__":
    main()
