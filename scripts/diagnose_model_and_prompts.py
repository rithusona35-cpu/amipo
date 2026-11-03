import json
from pathlib import Path
import sys
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.core.hardware import detect_hardware, get_active_hardware_profile

print("=" * 60)
print("1. OLLAMA STATUS & LOADED MODELS")
print("=" * 60)
try:
    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as resp:
        data = json.loads(resp.read().decode())
        print(f"Ollama is ACTIVE at {settings.ollama_base_url}")
        print("Installed models:")
        for m in data.get("models", []):
            size_gb = m.get("size", 0) / (1024 ** 3)
            print(f"  • {m['name']} ({size_gb:.2f} GB, modified {m.get('modified_at')[:19]})")
except Exception as e:
    print(f"Error querying Ollama: {e}")

print("\n" + "=" * 60)
print("2. ACTIVE CONFIGURATION")
print("=" * 60)
print(f"Configured LLM Model : {settings.llm_model}")
print(f"Embedding Model      : {settings.embedding_model}")
print(f"Ollama Timeout       : {settings.ollama_timeout}s")
print(f"Retrieval Top-K      : {settings.retrieval_k}")
print(f"Similarity Floor     : {settings.similarity_floor}")
print(f"Hybrid Weights       : BM25={settings.bm25_weight}, Vector={settings.vector_weight}")
print(f"Access Mode          : {settings.access_mode}")
print(f"NL-to-SQL Enabled    : {settings.nl_to_sql_enabled}")

print("\n" + "=" * 60)
print("3. DETECTED HARDWARE & ACTIVE PROFILE")
print("=" * 60)
hw = detect_hardware()
print(f"CPU Physical Cores   : {hw.cpu_physical_cores}")
print(f"Suggested Threads    : {hw.cpu_threads_suggested}")
print(f"Total Host RAM       : {hw.total_ram_gb:.2f} GB")
print(f"Available Host RAM   : {hw.available_ram_gb:.2f} GB")
print(f"GPU Available        : {hw.has_gpu}")
if hw.has_gpu:
    print(f"GPU Device Name      : {hw.gpu_name}")
    print(f"GPU Total VRAM       : {hw.gpu_vram_gb:.2f} GB")

profile = get_active_hardware_profile()
print(f"\nActive Profile Name  : {profile.name}")
print(f"Profile Description  : {profile.description}")
print(f"Ollama Runtime Opts  : {profile.options}")
print(f"Runtime Overrides    : {profile.runtime_overrides}")
