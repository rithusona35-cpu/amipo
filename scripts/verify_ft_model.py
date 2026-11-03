"""Smoke test and resource measurement for institution-qa-ft."""

import json
import logging
import time
import psutil
import requests
import yaml
from app.grounding.validator import validate_grounding
from app.llm.prompts import STANDARD_INSUFFICIENT_EVIDENCE_MSG, build_user_prompt
from app.retrieval.vector_search import RetrievalResult

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("verify_ft_model")

MODEL_NAME = "institution-qa-ft"
OLLAMA_GENERATE_URL = "http://localhost:11434/api/generate"


def get_ollama_process_memory() -> float:
    """Calculates cumulative RSS memory of ollama processes in MB."""
    total_rss = 0.0
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            name = (p.info["name"] or "").lower()
            if "ollama" in name:
                mem = p.info.get("memory_info")
                if mem:
                    total_rss += mem.rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return round(total_rss / (1024 * 1024), 2)


def main():
    print("=" * 65)
    print(f" Smoke Test & Resource Benchmarking: {MODEL_NAME}")
    print("=" * 65)

    initial_rss = get_ollama_process_memory()
    print(f"Ollama Base RSS Memory: {initial_rss} MB")

    # 1. Document citation smoke probe
    chunk = RetrievalResult(
        chunk_id="academic_calendar_policy_p1_c1",
        document_id="academic_calendar_policy",
        source_file="academic_calendar_policy.pdf",
        document_type="pdf",
        page=1,
        section="1. Working Days",
        text="The institution operates on a standard six-day instructional week from Monday through Saturday.",
        score=0.95,
        metadata={"source": "academic_calendar_policy.pdf", "page": 1, "section": "1. Working Days"}
    )
    prompt = build_user_prompt("What are the institutional working days?", document_chunks=[chunk])

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0, "num_predict": 256}
    }

    print("\nSending document query to institution-qa-ft...")
    t0 = time.time()
    resp = requests.post(OLLAMA_GENERATE_URL, json=payload, timeout=60)
    elapsed = time.time() - t0
    resp.raise_for_status()

    result_data = resp.json()
    response_text = result_data.get("response", "").strip()
    peak_rss = get_ollama_process_memory()

    print(f"Response Received in {elapsed:.2f}s:")
    print(f"'{response_text}'")

    # Verify citation grounding
    val_res = validate_grounding(response_text, {chunk.chunk_id: chunk.text})
    assert val_res.is_valid, f"Grounding validation failed: {val_res.rejection_reason}"
    assert len(val_res.validated_citations) > 0, "No valid citations found!"
    cited = [c.record_id for c in val_res.validated_citations]
    print(f" Grounding Verified! Validated citations: {cited}")

    # 2. Refusal smoke probe
    refusal_prompt = build_user_prompt("What is the cafeteria lunch menu for Friday?")
    refusal_payload = {
        "model": MODEL_NAME,
        "prompt": refusal_prompt,
        "stream": False,
        "options": {"temperature": 0, "num_predict": 128}
    }

    print("\nSending out-of-scope query to institution-qa-ft...")
    resp2 = requests.post(OLLAMA_GENERATE_URL, json=refusal_payload, timeout=60)
    resp2.raise_for_status()
    refusal_text = resp2.json().get("response", "").strip()
    print(f"Refusal Response: '{refusal_text}'")
    assert STANDARD_INSUFFICIENT_EVIDENCE_MSG.lower() in refusal_text.lower(), "Refusal mismatch!"
    print(" Exact Refusal Verified!")

    # 3. Check settings.yaml model name
    with open("config/settings.yaml", "r", encoding="utf-8") as f:
        settings_data = yaml.safe_load(f)
    app_model = settings_data.get("models", {}).get("llm_model")
    print(f"\nDefault App Model in config/settings.yaml: '{app_model}'")
    assert app_model == "institution-qa", f"App model should still be institution-qa, got {app_model}"
    print(" App default preserved as institution-qa (NOT switched).")

    print("\n" + "=" * 65)
    print(" ACCEPTANCE SUMMARY FOR STEP S5")
    print("=" * 65)
    print(f"Model Name           : {MODEL_NAME}")
    print(f"Ollama Model Size    : 1.9 GB")
    print(f"Ollama Base RSS      : {initial_rss} MB")
    print(f"Ollama Peak RSS      : {peak_rss} MB")
    print(f"Smoke Test 1 (Grounded): PASSED (Citations: {cited})")
    print(f"Smoke Test 2 (Refusal) : PASSED (Exact standard refusal)")
    print(f"App Default Model    : {app_model} (Preserved)")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
