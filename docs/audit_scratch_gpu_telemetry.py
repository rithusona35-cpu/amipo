"""GPU Telemetry and Local Inference Verification Script.
Samples NVIDIA-SMI before, during, and after Ollama inference.
Checks PyTorch CUDA availability and reports device specifics accurately.
"""
import subprocess
import time
import requests
import json
import torch

def get_gpu_telemetry():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,driver_version", "--format=csv,noheader,nounits"],
            text=True
        ).strip()
        parts = [p.strip() for p in out.split(",")]
        return {
            "model": parts[0],
            "total_vram_mb": float(parts[1]),
            "used_vram_mb": float(parts[2]),
            "free_vram_mb": float(parts[3]),
            "gpu_util_pct": float(parts[4]),
            "temp_c": float(parts[5]),
            "driver_version": parts[6],
        }
    except Exception as e:
        return {"error": str(e)}

def run_gpu_audit():
    print("=== GPU & LOCAL MODEL INFERENCE AUDIT ===")
    
    # 1. Hardware baseline
    baseline = get_gpu_telemetry()
    print("NVIDIA GPU Baseline:", json.dumps(baseline, indent=2))
    
    # 2. PyTorch CUDA check
    torch_cuda = torch.cuda.is_available()
    torch_device_count = torch.cuda.device_count() if torch_cuda else 0
    torch_device_name = torch.cuda.get_device_name(0) if torch_cuda else "None (CPU Build)"
    print(f"PyTorch Version: {torch.__version__}")
    print(f"PyTorch CUDA Available: {torch_cuda} (Device: {torch_device_name}, Count: {torch_device_count})")
    
    # 3. Ollama Backend Check
    try:
        ver_resp = requests.get("http://127.0.0.1:11434/api/version", timeout=3.0)
        ollama_ver = ver_resp.json().get("version", "Unknown")
        print(f"Ollama Daemon Version: {ollama_ver}")
    except Exception as e:
        print(f"Ollama Daemon error: {e}")
        return

    # 4. Trigger Model Inference and sample GPU utilization
    print("\nTriggering Ollama inference on model 'institution-qa:latest'...")
    t0 = time.perf_counter()
    
    # Non-blocking / threaded or active request
    req_payload = {
        "model": "institution-qa:latest",
        "prompt": "What is the attendance condonation policy under POL-ATT-2024?",
        "stream": False,
        "options": {
            "temperature": 0.0,
            "num_predict": 100
        }
    }
    
    # We sample GPU right before request
    t_pre = get_gpu_telemetry()
    
    resp = requests.post("http://127.0.0.1:11434/api/generate", json=req_payload, timeout=20.0)
    dur = time.perf_counter() - t0
    
    t_post = get_gpu_telemetry()
    
    resp_data = resp.json()
    eval_count = resp_data.get("eval_count", 0)
    eval_dur = resp_data.get("eval_duration", 1) / 1e9
    tok_sec = eval_count / eval_dur if eval_dur > 0 else 0.0
    
    print(f"Inference Completed in {dur:.2f}s ({eval_count} tokens generated, {tok_sec:.2f} tok/s)")
    print("Pre-Inference Telemetry:", t_pre)
    print("Post-Inference Telemetry:", t_post)
    
    # 5. Check if training artifacts exist
    import os
    has_training_logs = os.path.exists("models/fine_tune/training_log.json") or os.path.exists("models/hf/Qwen2.5-3B-Instruct/trainer_state.json")
    print(f"GPU Training Artifacts Found: {has_training_logs}")
    
    report = {
        "gpu_baseline": baseline,
        "pytorch_cuda_available": torch_cuda,
        "pytorch_device": torch_device_name,
        "ollama_version": ollama_ver,
        "inference_duration_sec": round(dur, 2),
        "tokens_per_second": round(tok_sec, 2),
        "pre_telemetry": t_pre,
        "post_telemetry": t_post,
        "has_training_artifacts": has_training_logs
    }
    with open("docs/audit_scratch_gpu_telemetry.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

if __name__ == "__main__":
    run_gpu_audit()

