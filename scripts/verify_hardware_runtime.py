"""Acceptance verification for Hardware-Aware Runtime Profiles (Step S3).

Verifies that the application:
1. Starts in GPU mode (RTX 3050), logs profile, and successfully answers via POST /api/v1/ask.
2. Starts in Forced-CPU mode (FORCE_CPU=1), logs profile, and successfully answers via POST /api/v1/ask.
"""

import os
import sys
import logging
from fastapi.testclient import TestClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("verify_hardware_runtime")


def test_gpu_run():
    print("\n" + "=" * 60)
    print(" >>> STEP 1: GPU Run Verification (NVIDIA RTX 3050) <<<")
    print("=" * 60)

    # Ensure CPU force is unset
    os.environ.pop("FORCE_CPU", None)
    os.environ.pop("HARDWARE_PROFILE", None)

    from app.core.hardware import reset_hardware_profile_cache, detect_hardware, get_active_hardware_profile
    reset_hardware_profile_cache()

    hw = detect_hardware()
    profile = get_active_hardware_profile(reload=True)
    print(f"Detected Hardware: RAM={hw.available_ram_gb}/{hw.total_ram_gb} GB, Cores={hw.cpu_physical_cores}, GPU={hw.gpu_name} ({hw.gpu_vram_gb} GB)")
    print(f"Active Profile: {profile.name} (options: {profile.options})")

    from app.main import app
    with TestClient(app) as client:
        # Check /api/v1/health
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200, f"Health check failed: {health_resp.text}"
        health_data = health_resp.json()
        print(f"GET /api/v1/health Response: {health_data}")
        assert health_data["status"] == "ok"
        assert health_data["profile"] in ("gpu_full", "gpu_partial")
        assert health_data["gpu"] is not None

        # Ask a query
        print("\nSending question via POST /api/v1/ask (GPU mode)...")
        ask_resp = client.post(
            "/api/v1/ask",
            json={
                "question": "What is the minimum attendance requirement to write end-semester exams?",
                "user_id": "STU_GPU_TEST"
            }
        )
        assert ask_resp.status_code == 200, f"Ask failed: {ask_resp.text}"
        ask_data = ask_resp.json()
        print(f"Answer: {ask_data['answer']}")
        print(f"Sources: {[s['record_id'] for s in ask_data['sources']]}")
        print(f"Confidence: {ask_data['confidence']}")
        assert len(ask_data["sources"]) > 0
        print(" GPU RUN COMPLETED SUCCESSFULLY!")


def test_cpu_run():
    print("\n" + "=" * 60)
    print(" >>> STEP 2: Forced-CPU Run Verification (FORCE_CPU=1) <<<")
    print("=" * 60)

    # Force CPU execution
    os.environ["FORCE_CPU"] = "1"
    os.environ.pop("HARDWARE_PROFILE", None)

    from app.core.hardware import reset_hardware_profile_cache, detect_hardware, get_active_hardware_profile
    reset_hardware_profile_cache()

    hw = detect_hardware()
    profile = get_active_hardware_profile(reload=True)
    print(f"Detected Hardware: RAM={hw.available_ram_gb}/{hw.total_ram_gb} GB, Cores={hw.cpu_physical_cores}, Forced-CPU={hw.is_forced_cpu}")
    print(f"Active Profile: {profile.name} (options: {profile.options})")
    assert profile.options["num_gpu"] == 0

    from app.main import app
    with TestClient(app) as client:
        # Check /api/v1/health
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200, f"Health check failed: {health_resp.text}"
        health_data = health_resp.json()
        print(f"GET /api/v1/health Response: {health_data}")
        assert health_data["status"] == "ok"
        assert health_data["profile"] in ("cpu_light", "low_ram")
        assert health_data["gpu"] is None

        # Ask a query
        print("\nSending question via POST /api/v1/ask (Forced-CPU mode)...")
        ask_resp = client.post(
            "/api/v1/ask",
            json={
                "question": "What is the minimum attendance requirement to write end-semester exams?",
                "user_id": "STU_CPU_TEST"
            }
        )
        assert ask_resp.status_code == 200, f"Ask failed: {ask_resp.text}"
        ask_data = ask_resp.json()
        print(f"Answer: {ask_data['answer']}")
        print(f"Sources: {[s['record_id'] for s in ask_data['sources']]}")
        print(f"Confidence: {ask_data['confidence']}")
        assert len(ask_data["sources"]) > 0
        print(" FORCED-CPU RUN COMPLETED SUCCESSFULLY!")


if __name__ == "__main__":
    try:
        test_gpu_run()
        test_cpu_run()
        print("\n" + "=" * 60)
        print(" ALL STEP S3 ACCEPTANCE CRITERIA VERIFIED SUCCESSFULLY!")
        print("=" * 60)
    except Exception as e:
        logger.exception("Acceptance verification failed: %s", e)
        sys.exit(1)
