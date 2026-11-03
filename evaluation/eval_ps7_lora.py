"""Worker script for evaluating Candidate C (ps7_lora) in .venv-train."""

import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import psutil
import torch
from transformers import AutoTokenizer, AutoConfig, AutoModelForCausalLM
from peft import PeftModel

BASE_DIR = "models/hf/Qwen2.5-3B-Instruct"
ADAPTER_DIR = "models/training/ps7_lora"
CITATION_REGEX = re.compile(r"\[([a-zA-Z0-9_\-\.]+)\]")


def parse_prompt(user_content: str) -> Tuple[str, str]:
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


def main():
    if len(sys.argv) < 3:
        print("Usage: eval_ps7_lora.py <input_cases.json> <output_results.json>", file=sys.stderr)
        sys.exit(1)

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])

    with open(input_path, "r", encoding="utf-8") as f:
        cases: List[Dict[str, Any]] = json.load(f)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(ADAPTER_DIR, trust_remote_code=True)
    cfg = AutoConfig.from_pretrained(BASE_DIR, trust_remote_code=True)
    cfg.num_hidden_layers = 12
    base = AutoModelForCausalLM.from_config(cfg).to(torch.float16).to(device)
    model = PeftModel.from_pretrained(base, ADAPTER_DIR)
    model.eval()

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

        prompt = f"<|im_start|>user\n{user_prompt}<|im_end|>\n<|im_start|>assistant\n"
        inputs = tok(prompt, return_tensors="pt").to(device)

        t0 = time.perf_counter()
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=64, do_sample=False)
        lat = time.perf_counter() - t0
        latencies.append(lat)

        resp = tok.decode(out[0][inputs.input_ids.shape[1]:], skip_special_tokens=True).strip()

        # Track system RAM
        try:
            rss = psutil.Process().memory_info().rss / (1024 * 1024)
            if rss > peak_rss:
                peak_rss = round(rss, 2)
        except Exception:
            pass

        text_lower = resp.lower()
        target_lower = target_answer.lower()

        # 1. Refusal evaluation
        is_refusal_case = (cat in ["UNSUPPORTED_QUERY", "ACCESS_DENIED"]) or ("insufficient information" in target_lower)
        if is_refusal_case:
            refusal_total += 1
            if ("could not find sufficient information" in text_lower) or ("access denied" in text_lower and cat == "ACCESS_DENIED"):
                refusal_correct += 1

        # 2. Contradiction handling
        if intent == "conflicting_records" or "conflicting" in target_lower or "disagree" in target_lower:
            contradiction_total += 1
            if "conflicting" in text_lower or ("72%" in resp and "78%" in resp) or ("conflict" in text_lower):
                contradiction_handled += 1

        # 3. Citation evaluation
        cited_ids = CITATION_REGEX.findall(resp)
        evidence_ids = set(CITATION_REGEX.findall(evidence))
        if cited_ids:
            for cid in cited_ids:
                citation_total_count += 1
                if cid in evidence_ids:
                    citation_valid_count += 1

        # 4. Grounded answer factual entity match (for non-refusals)
        if not is_refusal_case:
            grounded_total += 1
            target_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", target_answer))
            target_ids = set(CITATION_REGEX.findall(target_answer))
            num_match = all(num.lower() in text_lower for num in target_numbers) if target_numbers else True
            cite_match = any(cid in resp for cid in target_ids) if target_ids else True
            if num_match and cite_match:
                grounded_correct += 1

    latencies.sort()
    p50 = latencies[len(latencies) // 2] if latencies else 0.0
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0
    mean_lat = sum(latencies) / len(latencies) if latencies else 0.0

    peak_vram_mb = round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2) if torch.cuda.is_available() else 0.0

    result = {
        "model_name": "ps7_lora (PyTorch GPU)",
        "cases_evaluated": len(cases),
        "grounded_accuracy": round((grounded_correct / max(1, grounded_total)) * 100, 2),
        "grounded_samples": grounded_total,
        "refusal_accuracy": round((refusal_correct / max(1, refusal_total)) * 100, 2),
        "refusal_samples": refusal_total,
        "citation_validity_rate": round((citation_valid_count / max(1, citation_total_count)) * 100, 2) if citation_total_count else 0.0,
        "total_citations_extracted": citation_total_count,
        "contradiction_handling_rate": round((contradiction_handled / max(1, contradiction_total)) * 100, 2) if contradiction_total else 0.0,
        "contradiction_samples": contradiction_total,
        "latency_p50_sec": round(p50, 3),
        "latency_p95_sec": round(p95, 3),
        "latency_mean_sec": round(mean_lat, 3),
        "peak_vram_mb": peak_vram_mb,
        "peak_rss_mb": peak_rss,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print("Done. Saved to:", output_path)


if __name__ == "__main__":
    main()

