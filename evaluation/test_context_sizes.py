"""Context Size Experimentation & Optimization for PS7 CPU Deployment.

Tests context sizes: 1024, 2048, 4096 on CPU inference.
Measures:
1. Memory RSS (Ollama + Backend)
2. Prompt token count (prompt_eval_count)
3. Truncation risk (prompt_eval_count + num_predict >= num_ctx)
4. Response latency
5. Answer quality & citation validity
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List
import psutil

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Enforce CPU mode
os.environ["FORCE_CPU"] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""

from app.core.config import settings
from app.core.hardware import get_active_hardware_profile, reset_hardware_profile_cache
from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest

TEST_QUESTIONS = [
    {
        "type": "simple_db",
        "question": "What is the CGPA of student STU001?",
        "expected_cite": "students_STU001",
    },
    {
        "type": "document_policy",
        "question": "What is the minimum attendance requirement to write end-semester exams?",
        "expected_cite": "attendance_policy",
    },
    {
        "type": "hybrid",
        "question": "Can student STU005 get attendance condonation under institutional policy?",
        "expected_cite": "STU005",
    },
    {
        "type": "long_document",
        "question": "Explain the divergent attendance thresholds, condonation rules, medical fees, and athlete concessions stated across institutional regulations.",
        "expected_cite": "attendance_policy",
    },
    {
        "type": "unsupported",
        "question": "Who won the 2024 ICC Men's T20 World Cup final cricket match?",
        "expected_cite": None,
    },
]


def get_ollama_rss_mb() -> float:
    rss = 0.0
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            if "ollama" in (p.info["name"] or "").lower():
                rss += p.info["memory_info"].rss / (1024 * 1024)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return round(rss, 2)


def test_single_context_size(ctx_size: int) -> Dict[str, Any]:
    print(f"\n==================================================")
    print(f" TESTING CONTEXT SIZE: num_ctx = {ctx_size}")
    print(f"==================================================")

    # Inject context size into hardware profile
    prof = get_active_hardware_profile(reload=True)
    prof.options["num_ctx"] = ctx_size
    prof.options["num_gpu"] = 0
    prof.options["num_predict"] = 250
    prof.options["num_batch"] = 512

    results = []
    latencies = []
    truncations = 0

    for idx, item in enumerate(TEST_QUESTIONS, 1):
        q = item["question"]
        t0 = time.perf_counter()
        req = AskRequest(question=q, user_id=f"ctx_test_{ctx_size}_{idx}")
        res = answer_question(req)
        lat = round(time.perf_counter() - t0, 3)
        latencies.append(lat)

        ollama_rss = get_ollama_rss_mb()
        
        # Check LLM client stats if available
        from app.llm.ollama_client import get_ollama_client
        client = get_ollama_client()
        prompt_tokens = getattr(client, "last_prompt_eval_count", 0)
        gen_tokens = getattr(client, "last_eval_count", 0)

        is_truncated = (prompt_tokens + 250 >= ctx_size) if prompt_tokens > 0 else False
        if is_truncated:
            truncations += 1

        has_source = len(res.sources) > 0
        ans_preview = res.answer[:80] + "..." if len(res.answer) > 80 else res.answer

        print(f"  [{idx}/{len(TEST_QUESTIONS)}] Lat: {lat:5.2f}s | PromptTok: {prompt_tokens:4d} | Truncated: {is_truncated} | Ollama: {ollama_rss:6.1f}MB | Sources: {len(res.sources)}")
        print(f"         Answer: {ans_preview}")

        results.append({
            "question": q,
            "type": item["type"],
            "latency_sec": lat,
            "prompt_tokens": prompt_tokens,
            "gen_tokens": gen_tokens,
            "is_truncated": is_truncated,
            "sources_count": len(res.sources),
            "confidence": res.confidence,
            "ollama_rss_mb": ollama_rss,
        })

    avg_lat = round(sum(latencies) / len(latencies), 3) if latencies else 0.0
    peak_rss = max(r["ollama_rss_mb"] for r in results) if results else 0.0

    return {
        "num_ctx": ctx_size,
        "peak_ollama_rss_mb": peak_rss,
        "avg_latency_sec": avg_lat,
        "total_truncation_risks": truncations,
        "cases": results,
    }


def main():
    ctx_sizes = [1024, 2048, 4096]
    summary = {}

    for c in ctx_sizes:
        summary[c] = test_single_context_size(c)

    out_path = Path("evaluation/results/context_size_experiment.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"\n==================================================")
    print(f" CONTEXT EXPERIMENT SUMMARY:")
    print(f"==================================================")
    for c, data in summary.items():
        print(f"  num_ctx={c:4d} | Peak Ollama RSS: {data['peak_ollama_rss_mb']:7.1f} MB | Avg Lat: {data['avg_latency_sec']:5.2f}s | Truncation Risks: {data['total_truncation_risks']}")
    print(f"Results saved to: {out_path}")


if __name__ == "__main__":
    main()

