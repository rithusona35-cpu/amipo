"""Measure Ollama throughput on GPU vs CPU across 10 runs each.

Measures:
1. eval_count and eval_duration (token generation throughput)
2. prompt_eval_count and prompt_eval_duration (prompt evaluation speed)
3. Captures 'ollama ps' output for both profiles.
"""

import json
import subprocess
import time
import httpx

PROMPT = "What is the minimum attendance requirement to write end-semester examinations under institutional policy?"

def get_ollama_ps():
    res = subprocess.run(["ollama", "ps"], capture_output=True, text=True)
    return res.stdout.strip()

def run_benchmark():
    client = httpx.Client(base_url="http://127.0.0.1:11434", timeout=120.0)

    # 1. GPU Benchmark: unload first to guarantee clean GPU load
    print("=== UNLOADING RESIDENT MODEL ===")
    try:
        client.post("/api/generate", json={"model": "institution-qa", "keep_alive": 0})
    except Exception:
        pass
    time.sleep(2)

    print("=== STARTING GPU THROUGHPUT BENCHMARK (10 RUNS) ===")
    # Warmup on GPU
    client.post("/api/generate", json={"model": "institution-qa", "prompt": PROMPT, "stream": False, "options": {"num_predict": 40}})
    gpu_ps = get_ollama_ps()
    print("ollama ps (GPU):")
    print(gpu_ps)
    print()

    gpu_results = []
    for i in range(10):
        t0 = time.perf_counter()
        res = client.post("/api/generate", json={"model": "institution-qa", "prompt": PROMPT, "stream": False, "options": {"num_predict": 40}})
        elapsed = time.perf_counter() - t0
        data = res.json()
        eval_count = data.get("eval_count", 0)
        eval_dur_s = data.get("eval_duration", 0) / 1e9
        prompt_count = data.get("prompt_eval_count", 0)
        prompt_dur_s = data.get("prompt_eval_duration", 0) / 1e9
        gen_tps = (eval_count / eval_dur_s) if eval_dur_s > 0 else 0.0
        prompt_tps = (prompt_count / prompt_dur_s) if prompt_dur_s > 0 else 0.0
        gpu_results.append({
            "run": i + 1,
            "eval_count": eval_count,
            "eval_dur_s": round(eval_dur_s, 4),
            "gen_tps": round(gen_tps, 2),
            "prompt_count": prompt_count,
            "prompt_dur_s": round(prompt_dur_s, 4),
            "prompt_tps": round(prompt_tps, 2),
            "total_elapsed_s": round(elapsed, 3),
        })
        print(f"GPU Run {i+1:2d}: gen={gen_tps:5.2f} tok/s ({eval_count} tokens in {eval_dur_s:.3f}s) | prompt={prompt_tps:6.1f} tok/s ({prompt_count} in {prompt_dur_s:.3f}s)")

    # 2. CPU Benchmark: unload GPU model first
    print("\n=== UNLOADING GPU MODEL FOR CPU TEST ===")
    try:
        client.post("/api/generate", json={"model": "institution-qa", "keep_alive": 0})
    except Exception:
        pass
    time.sleep(2)

    print("\n=== STARTING CPU THROUGHPUT BENCHMARK (10 RUNS) ===")
    # Warmup CPU with num_gpu = 0
    client.post("/api/generate", json={"model": "institution-qa", "prompt": PROMPT, "stream": False, "options": {"num_predict": 40, "num_gpu": 0}})
    cpu_ps = get_ollama_ps()
    print("ollama ps (CPU):")
    print(cpu_ps)
    print()

    cpu_results = []
    for i in range(10):
        t0 = time.perf_counter()
        res = client.post("/api/generate", json={"model": "institution-qa", "prompt": PROMPT, "stream": False, "options": {"num_predict": 40, "num_gpu": 0}})
        elapsed = time.perf_counter() - t0
        data = res.json()
        eval_count = data.get("eval_count", 0)
        eval_dur_s = data.get("eval_duration", 0) / 1e9
        prompt_count = data.get("prompt_eval_count", 0)
        prompt_dur_s = data.get("prompt_eval_duration", 0) / 1e9
        gen_tps = (eval_count / eval_dur_s) if eval_dur_s > 0 else 0.0
        prompt_tps = (prompt_count / prompt_dur_s) if prompt_dur_s > 0 else 0.0
        cpu_results.append({
            "run": i + 1,
            "eval_count": eval_count,
            "eval_dur_s": round(eval_dur_s, 4),
            "gen_tps": round(gen_tps, 2),
            "prompt_count": prompt_count,
            "prompt_dur_s": round(prompt_dur_s, 4),
            "prompt_tps": round(prompt_tps, 2),
            "total_elapsed_s": round(elapsed, 3),
        })
        print(f"CPU Run {i+1:2d}: gen={gen_tps:5.2f} tok/s ({eval_count} tokens in {eval_dur_s:.3f}s) | prompt={prompt_tps:6.1f} tok/s ({prompt_count} in {prompt_dur_s:.3f}s)")

    summary = {
        "gpu_ps": gpu_ps,
        "cpu_ps": cpu_ps,
        "gpu_summary": {
            "avg_gen_tps": round(sum(r["gen_tps"] for r in gpu_results) / len(gpu_results), 2),
            "avg_eval_dur_s": round(sum(r["eval_dur_s"] for r in gpu_results) / len(gpu_results), 3),
            "avg_prompt_dur_s": round(sum(r["prompt_dur_s"] for r in gpu_results) / len(gpu_results), 3),
            "avg_prompt_tps": round(sum(r["prompt_tps"] for r in gpu_results) / len(gpu_results), 1),
            "runs": gpu_results,
        },
        "cpu_summary": {
            "avg_gen_tps": round(sum(r["gen_tps"] for r in cpu_results) / len(cpu_results), 2),
            "avg_eval_dur_s": round(sum(r["eval_dur_s"] for r in cpu_results) / len(cpu_results), 3),
            "avg_prompt_dur_s": round(sum(r["prompt_dur_s"] for r in cpu_results) / len(cpu_results), 3),
            "avg_prompt_tps": round(sum(r["prompt_tps"] for r in cpu_results) / len(cpu_results), 1),
            "runs": cpu_results,
        }
    }
    with open("docs/THROUGHPUT_BENCHMARK_RESULTS.json", "w") as f:
        json.dump(summary, f, indent=2)
    print("\nSaved docs/THROUGHPUT_BENCHMARK_RESULTS.json successfully.")

if __name__ == "__main__":
    run_benchmark()
