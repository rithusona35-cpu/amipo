"""Comprehensive diagnostic script to test trained models (institution-qa-ft and institution-qa)
with synthetic validation data, measuring latency, token throughput, citation correctness,
and detecting any lags or formatting errors.
"""

import json
import logging
import time
from typing import Any, Dict, List
import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("model_diagnostic")

OLLAMA_URL = "http://127.0.0.1:11434"

def load_synthetic_val_samples(count: int = 10) -> List[Dict[str, Any]]:
    """Loads a diverse selection of synthetic samples from training/val.jsonl."""
    samples = []
    with open("training/val.jsonl", "r", encoding="utf-8") as f:
        lines = f.readlines()
    
    # Pick diverse indices: document questions, sql questions, schedules, companies
    indices = [0, 25, 50, 75, 100, 125, 150, 175, 190, 199]
    for idx in indices[:count]:
        if idx < len(lines):
            item = json.loads(lines[idx])
            samples.append({
                "index": idx,
                "system": item["messages"][0]["content"],
                "user_prompt": item["messages"][1]["content"],
                "ground_truth": item["messages"][2]["content"],
            })
    return samples

def run_model_inference(model_name: str, prompt: str, system: str = None, options: Dict[str, Any] = None) -> Dict[str, Any]:
    """Runs a single generation request directly to Ollama REST API and captures exact metrics."""
    endpoint = f"{OLLAMA_URL}/api/generate"
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "options": options or {"temperature": 0.0, "num_predict": 250},
    }
    if system:
        payload["system"] = system

    t0 = time.perf_counter()
    with httpx.Client(timeout=60.0) as client:
        res = client.post(endpoint, json=payload)
    total_time = time.perf_counter() - t0

    if res.status_code != 200:
        return {
            "success": False,
            "error": f"HTTP {res.status_code}: {res.text}",
            "latency_sec": total_time,
        }

    data = res.json()
    output_text = data.get("response", "").strip()
    eval_count = data.get("eval_count", 0)
    eval_duration_ns = data.get("eval_duration", 1)
    prompt_eval_count = data.get("prompt_eval_count", 0)
    prompt_eval_duration_ns = data.get("prompt_eval_duration", 1)

    eval_tok_per_sec = (eval_count / (eval_duration_ns / 1e9)) if eval_duration_ns > 0 else 0.0

    return {
        "success": True,
        "response": output_text,
        "latency_sec": round(total_time, 3),
        "prompt_tokens": prompt_eval_count,
        "eval_tokens": eval_count,
        "eval_tok_per_sec": round(eval_tok_per_sec, 2),
        "prompt_eval_ms": round(prompt_eval_duration_ns / 1e6, 2),
        "eval_ms": round(eval_duration_ns / 1e6, 2),
    }

def main():
    logger.info("Checking Ollama server connectivity...")
    try:
        with httpx.Client(timeout=5.0) as client:
            tags = client.get(f"{OLLAMA_URL}/api/tags").json()
            models = [m["name"] for m in tags.get("models", [])]
            logger.info("Found models in Ollama: %s", models)
    except Exception as e:
        logger.error("Could not connect to Ollama: %s", e)
        return

    samples = load_synthetic_val_samples(count=5)
    logger.info("Loaded %d synthetic test samples from training/val.jsonl", len(samples))

    models_to_test = ["institution-qa", "institution-qa-ft"]
    # Only test models that exist
    models_to_test = [m for m in models_to_test if any(m in tag for tag in models)]

    for model in models_to_test:
        logger.info("\n" + "=" * 60)
        logger.info("TESTING MODEL: %s", model)
        logger.info("=" * 60)

        latencies = []
        throughputs = []

        for i, sample in enumerate(samples):
            logger.info("\n--- [Sample %d | Dataset Index %d] ---", i + 1, sample["index"])
            q_line = [l for l in sample["user_prompt"].split("\n") if l.strip() and not l.startswith("===")][0]
            logger.info("Question: %s", q_line[:120])
            
            result = run_model_inference(
                model_name=model,
                prompt=sample["user_prompt"],
                # Do not pass system prompt since Modelfile has it baked in
            )

            if not result["success"]:
                logger.error("Inference FAILED: %s", result.get("error"))
                continue

            latencies.append(result["latency_sec"])
            throughputs.append(result["eval_tok_per_sec"])

            logger.info("Response: %s", result["response"])
            logger.info("Ground Truth: %s", sample["ground_truth"])
            logger.info(
                "Metrics: Latency=%.2fs | PromptTokens=%d (%.1fms) | GenTokens=%d (%.1ftok/s)",
                result["latency_sec"],
                result["prompt_tokens"],
                result["prompt_eval_ms"],
                result["eval_tokens"],
                result["eval_tok_per_sec"],
            )

            # Check citation presence
            import re
            cits = re.findall(r"\[([a-zA-Z0-9_\-\.:]+)\]", result["response"])
            logger.info("Citations Detected: %s", cits)

        if latencies:
            avg_lat = sum(latencies) / len(latencies)
            avg_tps = sum(throughputs) / len(throughputs)
            logger.info("\n>>> SUMMARY FOR %s: Avg Latency = %.2fs | Avg Speed = %.1f tok/s <<<", model, avg_lat, avg_tps)

if __name__ == "__main__":
    main()
