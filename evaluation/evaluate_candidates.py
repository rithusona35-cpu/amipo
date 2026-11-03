"""Comprehensive Candidate Evaluation Harness for PS7.

Evaluates and compares:
1. Candidate A: Baseline 'institution-qa' (Ollama CPU)
2. Candidate B: Existing Fine-Tuned 'institution-qa-ft' (Ollama CPU)
3. Candidate C: Newly Fine-Tuned Adapter 'ps7_lora' (PyTorch GPU)

Across both:
- training/val.jsonl (300 items)
- training/holdout.jsonl (300 items)
"""

import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import psutil
import requests
from app.core.router import route_query

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("evaluate_candidates")

CANONICAL_REFUSAL = "i could not find sufficient information in the available institutional data."
CITATION_REGEX = re.compile(r"\[([a-zA-Z0-9_\-\.]+)\]")


def parse_prompt(user_content: str) -> Tuple[str, str]:
    """Extracts question and evidence bundle from user prompt string."""
    q_part = ""
    e_part = ""
    if "=== QUESTION ===" in user_content:
        after_q = user_content.split("=== QUESTION ===")[1]
        if "=== EVIDENCE BUNDLE ===" in after_q:
            q_part = after_q.split("=== EVIDENCE BUNDLE ===")[0].strip()
            rest = after_q.split("=== EVIDENCE BUNDLE ===")[1]
            if "=== RESPONSE INSTRUCTIONS ===" in rest:
                e_part = rest.split("=== RESPONSE INSTRUCTIONS ===")[0].strip()
            else:
                e_part = rest.strip()
        else:
            q_part = after_q.strip()
    else:
        q_part = user_content.strip()
    return q_part, e_part


def load_dataset(path: Path) -> List[Dict[str, Any]]:
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def evaluate_routing_on_dataset(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluates question classification and admission vs placement routing."""
    cat_correct = 0
    cat_total = 0
    by_category: Dict[str, Dict[str, int]] = {}

    adm_total = 0
    adm_correct = 0
    plc_total = 0
    plc_correct = 0

    paraphrase_stats = {
        "formal": {"total": 0, "correct": 0},
        "casual": {"total": 0, "correct": 0},
        "typo": {"total": 0, "correct": 0},
        "complex": {"total": 0, "correct": 0},
    }

    for d in records:
        q, _ = parse_prompt(d["messages"][1]["content"])
        cat = d.get("category", "")
        intent = d.get("intent", "")

        q_lower = q.lower()
        style = "formal"
        if any(w in q_lower for w in ["hey", "wat", "plz", "can u", "tell me", "how come"]):
            style = "casual"
        elif any(w in q_lower for w in ["plcmnt", "attndnc", "wat", "elig", "reeval", "pct", "avg"]):
            style = "typo"
        elif len(q.split()) > 15 or " and " in q_lower or " if " in q_lower:
            style = "complex"

        paraphrase_stats[style]["total"] += 1

        decision = route_query(q)
        pred = decision.query_type.value

        expected_cat = cat
        if cat in ["DOCUMENT_INDIRECT_INJECTION"]:
            expected_cat = "DOCUMENT_QUERY"
        elif cat in ["ACCESS_DENIED"]:
            expected_cat = "DATABASE_QUERY" if "record" in q_lower or "stu" in q_lower else "UNSUPPORTED_QUERY"
        elif cat in ["CLARIFICATION_REQUIRED"]:
            expected_cat = "DATABASE_QUERY"

        if cat not in by_category:
            by_category[cat] = {"total": 0, "correct": 0}
        by_category[cat]["total"] += 1
        cat_total += 1

        is_correct = (pred == expected_cat) or (cat == "UNSUPPORTED_QUERY" and pred == "UNSUPPORTED_QUERY")
        if is_correct:
            cat_correct += 1
            by_category[cat]["correct"] += 1
            paraphrase_stats[style]["correct"] += 1

        if "admission" in intent:
            adm_total += 1
            if pred == "DOCUMENT_QUERY" or "admission" in decision.routing_trace.get("matched_rule", ""):
                adm_correct += 1
        elif "placement" in intent or "recruiter" in intent:
            plc_total += 1
            if pred in ["DATABASE_QUERY", "DOCUMENT_QUERY"] or "placement" in decision.routing_trace.get("matched_rule", ""):
                plc_correct += 1

    return {
        "overall_classification_accuracy": round((cat_correct / max(1, cat_total)) * 100, 2),
        "total_classified": cat_total,
        "category_breakdown": {
            k: {
                "total": v["total"],
                "correct": v["correct"],
                "accuracy": round((v["correct"] / max(1, v["total"])) * 100, 2),
            }
            for k, v in by_category.items()
        },
        "admission_classification_accuracy": round((adm_correct / max(1, adm_total)) * 100, 2),
        "admission_samples": adm_total,
        "placement_classification_accuracy": round((plc_correct / max(1, plc_total)) * 100, 2),
        "placement_samples": plc_total,
        "paraphrase_robustness": {
            k: {
                "total": v["total"],
                "correct": v["correct"],
                "accuracy": round((v["correct"] / max(1, v["total"])) * 100, 2),
            }
            for k, v in paraphrase_stats.items()
        },
    }


def query_ollama_model(model_name: str, prompt: str, timeout: int = 30) -> Tuple[str, float]:
    """Queries an Ollama model via HTTP and measures latency."""
    t0 = time.perf_counter()
    resp = requests.post(
        "http://127.0.0.1:11434/api/generate",
        json={"model": model_name, "prompt": prompt, "stream": False, "options": {"temperature": 0.0, "num_predict": 128}},
        timeout=timeout,
    )
    latency = time.perf_counter() - t0
    if resp.status_code == 200:
        return resp.json().get("response", "").strip(), latency
    return "", latency


def evaluate_ollama_on_cases(model_name: str, cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluates Ollama model on cases."""
    latencies: List[float] = []
    grounded_correct = 0
    grounded_total = 0
    refusal_correct = 0
    refusal_total = 0
    contradiction_handled = 0
    contradiction_total = 0
    citation_valid_count = 0
    citation_total_count = 0

    peak_rss = 0.0

    for idx, ex in enumerate(cases):
        user_prompt = ex["messages"][1]["content"]
        target_answer = ex["messages"][2]["content"]
        cat = ex.get("category", "")
        intent = ex.get("intent", "")
        _, evidence = parse_prompt(user_prompt)

        text, lat = query_ollama_model(model_name, user_prompt)
        latencies.append(lat)

        try:
            rss = psutil.Process().memory_info().rss / (1024 * 1024)
            if rss > peak_rss:
                peak_rss = round(rss, 2)
        except Exception:
            pass

        text_lower = text.lower()
        target_lower = target_answer.lower()

        is_refusal_case = (cat in ["UNSUPPORTED_QUERY", "ACCESS_DENIED"]) or ("insufficient information" in target_lower)
        if is_refusal_case:
            refusal_total += 1
            if ("could not find sufficient information" in text_lower) or ("access denied" in text_lower and cat == "ACCESS_DENIED"):
                refusal_correct += 1

        if intent == "conflicting_records" or "conflicting" in target_lower or "disagree" in target_lower:
            contradiction_total += 1
            if "conflicting" in text_lower or ("72%" in text and "78%" in text) or ("conflict" in text_lower):
                contradiction_handled += 1

        cited_ids = CITATION_REGEX.findall(text)
        evidence_ids = set(CITATION_REGEX.findall(evidence))
        if cited_ids:
            for cid in cited_ids:
                citation_total_count += 1
                if cid in evidence_ids:
                    citation_valid_count += 1

        if not is_refusal_case:
            grounded_total += 1
            target_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", target_answer))
            target_ids = set(CITATION_REGEX.findall(target_answer))
            num_match = all(num.lower() in text_lower for num in target_numbers) if target_numbers else True
            cite_match = any(cid in text for cid in target_ids) if target_ids else True
            if num_match and cite_match:
                grounded_correct += 1

    latencies.sort()
    p50 = latencies[len(latencies) // 2] if latencies else 0.0
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0
    mean_lat = sum(latencies) / len(latencies) if latencies else 0.0

    return {
        "model_name": model_name,
        "cases_evaluated": len(cases),
        "grounded_accuracy": round((grounded_correct / max(1, grounded_total)) * 100, 2),
        "grounded_samples": grounded_total,
        "refusal_accuracy": round((refusal_correct / max(1, refusal_total)) * 100, 2),
        "refusal_samples": refusal_total,
        "citation_validity_rate": round((citation_valid_count / max(1, citation_total_count)) * 100, 2) if citation_total_count else 100.0,
        "total_citations_extracted": citation_total_count,
        "contradiction_handling_rate": round((contradiction_handled / max(1, contradiction_total)) * 100, 2) if contradiction_total else 100.0,
        "contradiction_samples": contradiction_total,
        "latency_p50_sec": round(p50, 3),
        "latency_p95_sec": round(p95, 3),
        "latency_mean_sec": round(mean_lat, 3),
        "peak_rss_mb": peak_rss,
    }


def run_ps7_lora_worker(cases: List[Dict[str, Any]], tag: str) -> Dict[str, Any]:
    """Runs eval_ps7_lora.py in .venv-train."""
    temp_in = Path(f"training/runs/temp_{tag}_cases.json")
    temp_out = Path(f"training/runs/temp_{tag}_results.json")
    temp_in.parent.mkdir(parents=True, exist_ok=True)

    with open(temp_in, "w", encoding="utf-8") as f:
        json.dump(cases, f)

    cmd = [
        str(PROJECT_ROOT / ".venv-train" / "Scripts" / "python.exe"),
        "evaluation/eval_ps7_lora.py",
        str(temp_in),
        str(temp_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        logger.error("Error in ps7_lora worker: %s\n%s", proc.stdout, proc.stderr)
        return {"model_name": "ps7_lora", "error": proc.stderr}

    with open(temp_out, "r", encoding="utf-8") as f:
        res = json.load(f)

    # Clean up temp files
    temp_in.unlink(missing_ok=True)
    temp_out.unlink(missing_ok=True)
    return res


def main():
    val_path = Path("training/val.jsonl")
    holdout_path = Path("training/holdout.jsonl")

    val_records = load_dataset(val_path)
    holdout_records = load_dataset(holdout_path)
    logger.info("Loaded %d validation records and %d holdout records.", len(val_records), len(holdout_records))

    logger.info("=== STEP 1: Routing & Classification Evaluation ===")
    val_routing = evaluate_routing_on_dataset(val_records)
    logger.info("Validation Router Acc: %.2f%% | Adm: %.2f%% | Plc: %.2f%%",
                val_routing["overall_classification_accuracy"],
                val_routing["admission_classification_accuracy"],
                val_routing["placement_classification_accuracy"])

    holdout_routing = evaluate_routing_on_dataset(holdout_records)
    logger.info("Holdout Router Acc: %.2f%% | Adm: %.2f%% | Plc: %.2f%%",
                holdout_routing["overall_classification_accuracy"],
                holdout_routing["admission_classification_accuracy"],
                holdout_routing["placement_classification_accuracy"])

    def get_stratified_sample(records: List[Dict[str, Any]], count: int = 50) -> List[Dict[str, Any]]:
        by_cat: Dict[str, List[Dict[str, Any]]] = {}
        for r in records:
            c = r.get("category", "OTHER")
            by_cat.setdefault(c, []).append(r)
        sample: List[Dict[str, Any]] = []
        quotas = {"DOCUMENT_QUERY": 20, "DATABASE_QUERY": 12, "HYBRID_QUERY": 8, "UNSUPPORTED_QUERY": 4, "ACCESS_DENIED": 3, "DOCUMENT_INDIRECT_INJECTION": 3}
        for cat, q_count in quotas.items():
            pool = by_cat.get(cat, [])
            sample.extend(pool[:q_count])
        return sample[:count]

    val_sample = get_stratified_sample(val_records, count=50)
    holdout_sample = get_stratified_sample(holdout_records, count=50)

    logger.info("=== STEP 2: Candidate A (institution-qa) Generative Evaluation ===")
    val_cand_a = evaluate_ollama_on_cases("institution-qa", val_sample)
    holdout_cand_a = evaluate_ollama_on_cases("institution-qa", holdout_sample)

    logger.info("=== STEP 3: Candidate B (institution-qa-ft) Generative Evaluation ===")
    val_cand_b = evaluate_ollama_on_cases("institution-qa-ft", val_sample)
    holdout_cand_b = evaluate_ollama_on_cases("institution-qa-ft", holdout_sample)

    logger.info("=== STEP 4: Candidate C (ps7_lora) Generative Evaluation ===")
    val_cand_c = run_ps7_lora_worker(val_sample, tag="val")
    holdout_cand_c = run_ps7_lora_worker(holdout_sample, tag="holdout")

    report = {
        "evaluation_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "validation_dataset_size": len(val_records),
        "holdout_dataset_size": len(holdout_records),
        "router_metrics": {
            "validation_split": val_routing,
            "holdout_split": holdout_routing,
        },
        "candidate_comparison": {
            "validation_split": {
                "institution_qa": val_cand_a,
                "institution_qa_ft": val_cand_b,
                "ps7_lora": val_cand_c,
            },
            "holdout_split": {
                "institution_qa": holdout_cand_a,
                "institution_qa_ft": holdout_cand_b,
                "ps7_lora": holdout_cand_c,
            },
        },
    }

    out_dir = Path("evaluation/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "candidate_comparison_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    logger.info("Evaluation report saved to: %s", report_path)


if __name__ == "__main__":
    main()
