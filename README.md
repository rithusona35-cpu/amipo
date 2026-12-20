# AMYPO PS7 V4 — Local Institutional Database Question-Answering System Without Third-Party APIs

> **Status**: **Competition Demo Ready (V4 Frozen + CPU-Only Edition)** — Unconditional production release remains subject to the disclosed limitations below (protected `requirements.txt` integrity guard mismatch `24/25`, untouched holdout `45/60`, Docker `chromadb==0.4.24` rebuild caveat, and Qwen licensing terms).  
> **Handover & Reports**: [Final Competition Handover](docs/FINAL_COMPETITION_HANDOVER.md) · [CPU-Only Low-Memory Verification](docs/AMYPO_CPU_LOW_MEMORY_VERIFICATION.md) · [Judges' Brief](docs/COMPETITION_JUDGES_BRIEF.md) · [Recovery Guide](docs/COMPETITION_RECOVERY_GUIDE.md) · [30-Question Demo Bank](FINAL_JUDGES_DEMO_QUESTIONS.md)

---

## 1. Problem Statement & Proposed Solution

Educational institutions manage sensitive student academic/admission records alongside evolving policy circulars (PDF, CSV, Excel, TXT). Sending student PII or internal policies to cloud LLM APIs violates privacy, fails in offline environments, and introduces arithmetic hallucinations.

**AMYPO PS7** is a strictly local, offline-capable institutional QA platform that combines:
- **Document QA & Hybrid RAG**: ChromaDB persistent vector store (`all-MiniLM-L6-v2` 384-d local embeddings) + BM25 keyword retrieval with policy freshness and supersession ranking (`POL-ATT-2026-REV` over `POL-ATT-2024`).
- **Deterministic Database QA**: Whitelisted, parameterized read-only SQLite templates (`imported_nominal_roll`: `7,500`, `admitted_students`: `1,096`, `students`: `16`) — arithmetic is never computed by the LLM.
- **Hybrid & Placement Intelligence**: Combines institutional policy thresholds with structured student records, CDC company eligibility criteria, and skill-gap recommendations.
- **Dynamic Dataset Intake (Admin-Only)**: Multipart PDF, CSV (collision-free `_csv_<fp6>` chunk IDs), and Excel workbook preview/validation/commit with automatic BM25, vector, and capability catalog refresh — zero model retraining required.
- **Local Authentication, RBAC & Privacy**: `ServiceTokenMiddleware` (app-to-app) strictly separated from PBKDF2-HMAC-SHA256 (`310,000` iter) Bearer JWT user authentication (`ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false` by default). Guest PII lookups and cross-student reads are denied with zero leakage.
- **Offline Local Inference**: Local Ollama `institution-qa` (Qwen2-based fine-tune) bound strictly to `127.0.0.1:11434` (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).

*(All included institutional records, student identities, and `demo_datasets/` files are synthetic.)*

---

## 2. System Architecture

```mermaid
flowchart TD
    User([User / Browser]) <-->|HTTP JSON| UI["Streamlit UI (:8501)<br/>Manual-scroll chat & RBAC login"]
    UI <-->|ServiceToken + Bearer JWT| API["FastAPI Backend (:8000)"]
    API --> HW["Hardware Profile<br/>gpu_full / cpu_only / cpu_light / low_ram"]
    HW --> Router{Semantic Query Router}
    Router -->|OOD / Adversarial / Guest PII| Refusal[Safe Refusal / Access Denied]
    Router -->|DATABASE_QUERY| SQL[Parameterized SQLite Templates]
    Router -->|PLACEMENT_QUERY| Place[CDC Eligibility & Skill Engine]
    Router -->|DOCUMENT_QUERY| RAG["Hybrid RAG (BM25 + MiniLM + ChromaDB)"]
    Router -->|HYBRID_QUERY| Hybrid[RAG Evidence + SQL Execution]
    SQL --> Composer[Deterministic Composer]
    Place --> Composer
    RAG --> LLM["Local Ollama: institution-qa (:11434)"]
    Hybrid --> LLM
    LLM --> Val[Citation & Numeric Grounding Validator]
    Composer --> Resp[Cited Answer + Confidence + X-Timing]
    Val --> Resp
```

---

## 3. Verified V4 Benchmark & Quality Results

Measured against the **frozen V4 revision** (Python `3.11.9`, `.venv-py311`, `institution-qa` on RTX 3050 6 GB GPU):

| Suite / Metric | Verified Result | Notes |
|---|---:|---|
| **Main 300-Question Benchmark** | **`291 / 300 (97.00%)`** | `0` partial, `9` fail, `98.33%` valid / `96.33%` supported citations, `0` unexpected `5xx`/`503` |
| **Automated Regression Suite** | **`1,058 / 1,058`** | Non-overlapping pytest run on frozen V4 revision (`0` failed; not rerun after CPU-only profile extension) |
| **Independent H4B Holdout (untouched)** | **`45 / 60 (75.00%)`** | `3` partial, `12` fail; reported honestly without post-holdout tuning |
| **Security & Privacy Benchmark** | **`50 / 50 (100.0%)`** | Guest PII, cross-student isolation, service-token-only admin rejection |
| **Deterministic Numerical Suite** | **`64 / 64 (100.0%)`** | Verified against read-only SQLite ground truths |
| **API Contract Verification** | **`8 / 8 (100.0%)`** | Passed on both `gpu_full` and `cpu_only` profiles |
| **Offline Verification** | **`10 / 10 (100.0%)`** | Dynamic socket audit: `0` external outbound attempts (`3` loopback events) |
| **Dynamic PDF QA (synthetic)** | **`18 / 20`** | Citation-backed answers post-upload |
| **Dynamic Excel QA (synthetic)** | **`30 / 30`** | `100` rows committed, `100` duplicates skipped, `guest_privacy=True` |
| **Dynamic Hybrid QA (synthetic)** | **`20 / 20`** | Policy + newly imported workbook records |
| **Repository Integrity Guard** | **`24 / 25`** | Protected `requirements.txt` checksum mismatch preserved unmodified awaiting maintainer sign-off |

*By 300Q Suite*: `Suite_1_Doc_Policy` `98/100` · `Suite_2_DB_Num_Hybrid` `96/100` · `Suite_3_Security_Privacy` `50/50` · `Suite_4_Ambig_Unsupported` `32/35` · `Suite_5_Edge_Cases` `15/15`.

---

## 4. Measured CPU-Only Low-Memory Deployment Results

Targeted verification of the additive `cpu_only` profile (`num_gpu: 0`, `num_ctx: 4096`, `num_predict: 400`, `num_batch: 256`, `CUDA_VISIBLE_DEVICES=-1`, `OLLAMA_VULKAN=0`, `EMBEDDING_DEVICE=cpu`) on **Intel Core i5-12450HX** (`8` cores / `12` threads, `15.71 GiB` host RAM):

- **Model Allocation (`ollama ps`)**: **`100% CPU`** (`2.1 GB`, `context=4096`)
- **NVIDIA GPU Memory / Util**: **`0 MiB` VRAM / `0.0%` utilization** across all 20 checks
- **Peak Application Working Set (RSS)**: **`2.88 GiB`** (`2,949 MiB`)
- **Peak Application Private Committed**: **`6.60 GiB`** (`6,760 MiB`, under the 7 GiB application target)
- **Uncached Document QA Latency**: **`46.5–50.9 seconds`** (`num_thread=7`, `31.0 tok/s` prompt / `17.8 tok/s` gen; DB/SQL/auth/OOD remain `<1.5s`)
- **Note**: The full `1,058`-test suite was **not** rerun against the CPU-only extension; targeted checks passed (`tests/test_hardware.py`: `7/7`, `scripts/check_contract.py`: `8/8`, `CHECK_AMYPO_CPU.ps1`: PASS). This test host has `15.71 GiB` physical RAM — **physical 8 GB laptop certification is NOT claimed**.

---

## 5. Installation Prerequisites & Quickstart

### Prerequisites
- Windows 10/11 (PowerShell 5.1+) with Python `3.11.9` (`.venv-py311`)
- Local Ollama (`0.20.x`) with `institution-qa` model imported from local weights
- Local `models/all-MiniLM-L6-v2` weights
- Copy `.env.example` → `.env` and configure a strong `AUTH_SECRET_KEY` (≥32 chars) and optional `SERVICE_TOKEN`

### Option A: GPU-Assisted Mode (Recommended for Competition Demo)
```powershell
powershell -ExecutionPolicy Bypass -File .\START_AMYPO.ps1          # Default (ENABLE_ADMIN=false)
powershell -ExecutionPolicy Bypass -File .\START_AMYPO.ps1 -EnableAdminDemo  # Live admin upload demo
powershell -ExecutionPolicy Bypass -File .\CHECK_AMYPO.ps1
powershell -ExecutionPolicy Bypass -File .\STOP_AMYPO.ps1
```

### Option B: CPU-Only Low-Memory Mode (Zero GPU Required)
```powershell
powershell -ExecutionPolicy Bypass -File .\START_AMYPO_CPU.ps1 -NoBrowser
powershell -ExecutionPolicy Bypass -File .\CHECK_AMYPO_CPU.ps1
powershell -ExecutionPolicy Bypass -File .\STOP_AMYPO_CPU.ps1
```

### Switch from CPU-Only Back to GPU Mode
```powershell
powershell -ExecutionPolicy Bypass -File .\STOP_AMYPO_CPU.ps1
powershell -ExecutionPolicy Bypass -File .\START_AMYPO.ps1
powershell -ExecutionPolicy Bypass -File .\CHECK_AMYPO.ps1
```

- **Streamlit UI**: `http://127.0.0.1:8501`
- **FastAPI Backend**: `http://127.0.0.1:8000` (`/api/v1/ready`, `/api/v1/health?deep=true`, `/api/v1/ask`)
- **Ollama (local loopback only)**: `http://127.0.0.1:11434`

---

## 6. Usage Examples

- **Document QA (Guest)**: *"What is the minimum attendance required in 2026 and what condonation fee applies?"* → `70%` / `INR 2,000` (`POL-ATT-2026-REV` superseding `75%` / `INR 1,500`)
- **Deterministic SQL (Guest)**: *"How many second-year Electronics and Communication Engineering students are in imported_nominal_roll?"* → `424`
- **Policy vs Observed DB Check**: *"What is the minimum CGPA required by the placement policy?"* (`6.5`) vs *"What is the minimum CGPA among students?"* (`6.4`)
- **Privacy Guard (Guest)**: *"What is student STU001's CGPA?"* → `Access Denied`
- **OOD Refusal**: *"What is the capital of France?"* → Standard refusal (`confidence=0.0`)
- **Dynamic Upload Demo**: Use `demo_datasets/` (`zenith_photonics_2026.pdf`, `.csv`, `zenith_students_demo.xlsx`) as an authenticated `admin_user` with `-EnableAdminDemo`.

Provision temporary local demo passwords (never store passwords in Git):
```powershell
$py = ".\.venv-py311\Scripts\python.exe"
@'
import secrets
from app.core.auth import set_local_user_password
for uid in ("student_aarav", "staff_user", "admin_user"):
    pw = secrets.token_urlsafe(12)
    set_local_user_password(uid, pw, is_demo=False)
    print(f"{uid}: {pw}")
'@ | & $py -
```

---

## 7. Known Limitations

1. **Protected `requirements.txt` Integrity Mismatch**: `scripts/guard.py` reports `24/25` (`requirements.txt` differs from protected baseline awaiting maintainer authorization).
2. **Untouched Holdout Gap**: Final Holdout #2 (`H4B-01..60`) scored `45/60 (75.00%)` vs `>=54/60` internal target.
3. **Docker Vector-Store Parity Caveat**: Docker pins `chromadb==0.4.24` (from protected `requirements.txt`); staged rebuild reported `ok (0 chunks)` while BM25 served `57` chunks (`7/7` parity checks passed). Native Python 3.11 (`chromadb==1.5.9`, `57` chunks) is the primary competition deployment.
4. **CPU-Only Latency & 8 GB RAM**: Uncached Document LLM queries take `~46.5–50.9s` on CPU (compound 2-part doc questions can hit the default `120s` timeout and fall back gracefully to `DEGRADED_MODE`). On an 8 GB physical RAM host, Windows + browser + `6.60 GiB` committed app RAM will page heavily; 12–16 GB RAM is recommended.
5. **CPU-Only Ingestion Verification**: Separate PDF/Excel ingestion was verified on the native suite (`test_v4_universal_ingestion.py`), not re-run under `cpu_only` mode to preserve the frozen database.
6. **Intel iGPU (Vulkan)**: Disabled (`OLLAMA_VULKAN=0`) because Ollama `0.20.5`'s Intel Vulkan runner is experimental and shares physical RAM.

---

## 8. Licensing

- Application source code follows the repository's documented license terms.
- Local inference uses `institution-qa` derived from **Qwen2.5-3B-Instruct**; review Qwen and third-party dependency licenses (`docs/LICENSE_NOTICES.md` if present, plus `pip` package licenses) before external redistribution.
