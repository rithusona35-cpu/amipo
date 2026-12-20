# AMYPO PS7 V4 — Local Institutional Database Question-Answering System Without Third-Party APIs

> **Status**: **Competition Demo Ready & Frozen (V4 Final Release)** — Unconditional production or full official compliance certification remains subject to the disclosed limitations below (external organizer evaluation harness not bundled, protected `requirements.txt` integrity guard mismatch `24/25`, untouched holdout `45/60`, physical 8 GB RAM host unverified, and Qwen Research License terms).  
> **Handover & Reports**: [Official Compliance Report](docs/AMYPO_OFFICIAL_PS7_COMPLIANCE_REPORT.md) · [Official Evaluation Report](docs/AMYPO_OFFICIAL_EVALUATION_REPORT.md) · [Retrieval & Grounding Report](docs/AMYPO_RETRIEVAL_GROUNDING_REPORT.md) · [Previous-Query FAQ Report](docs/AMYPO_PREVIOUS_QUERY_KNOWLEDGE_REPORT.md) · [CPU-Only Low-Memory Verification](docs/AMYPO_CPU_LOW_MEMORY_VERIFICATION.md) · [Judges' Brief](docs/COMPETITION_JUDGES_BRIEF.md) · [Recovery Guide](docs/COMPETITION_RECOVERY_GUIDE.md) · [30-Question Demo Bank](FINAL_JUDGES_DEMO_QUESTIONS.md)

---

## 1. Problem Statement & Proposed Solution

Educational institutions manage sensitive student academic/admission records alongside evolving policy circulars (PDF, CSV, Excel, TXT). Sending student PII or internal policies to cloud LLM APIs violates privacy, fails in offline environments, and introduces arithmetic hallucinations.

**AMYPO PS7** is a strictly local, offline-capable institutional QA platform that combines:
- **Document QA & Hybrid RAG**: ChromaDB persistent vector store (`all-MiniLM-L6-v2` 384-d local embeddings) + BM25 keyword retrieval with policy freshness and supersession ranking (`POL-ATT-2026-REV` over `POL-ATT-2024`).
- **Deterministic Database QA**: Whitelisted, parameterized read-only SQLite templates (`imported_nominal_roll`: `7,500`, `admitted_students`: `1,096`, `students`: `16`) — arithmetic is never computed by the LLM.
- **Hybrid & Placement Intelligence**: Combines institutional policy thresholds with structured student records, CDC company eligibility criteria, and skill-gap recommendations.
- **Dynamic Dataset Intake (Admin-Only)**: Multipart PDF, CSV (collision-free `_csv_<fp6>` chunk IDs), and Excel workbook preview/validation/commit with automatic BM25, vector, and capability catalog refresh — zero model retraining required.
- **Local Authentication, RBAC & Privacy**: `ServiceTokenMiddleware` (app-to-app) strictly separated from PBKDF2-HMAC-SHA256 (`310,000` iter) Bearer JWT user authentication (`ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false` by default). Guest PII lookups and cross-student reads are denied with zero leakage.
- **Offline Local Inference**: Local Ollama `institution-qa` (specializing `Qwen/Qwen2.5-3B-Instruct` via Modelfile directives — **not trained from scratch**) bound strictly to `127.0.0.1:11434` (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
- **Privacy-Safe Verified FAQ Layer**: Non-authoritative public FAQ candidate revalidation (`app/core/faq_knowledge.py`) integrated into `/api/v1/ask` via `X-FAQ-Revalidated` header (`authoritative=false`; excludes private student queries, PII, stale `data_version`, and superseded policies).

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

## 3. Verified Evaluation, Retrieval, Hallucination & Regression Results

> **Important Distinction**: All benchmark, retrieval, and hallucination numbers below are **internal evaluations** (the external AMYPO organizer evaluation harness is not bundled in this repository). Historical frozen V4 results and current final-release regression results are listed separately without double-counting.

### A. Historical Frozen V4 Benchmark (Python `3.11.9`, RTX 3050 6 GB GPU, `data_version=611`)
| Suite / Metric | Verified Result | Notes |
|---|---:|---|
| **Main 300-Question Benchmark** | **`291 / 300 (97.00%)`** | `0` partial, `9` fail, `98.33%` valid / `96.33%` supported citations, `0` unexpected `5xx`/`503` |
| **Independent H4B Holdout (untouched)** | **`45 / 60 (75.00%)`** | `3` partial, `12` fail; reported honestly without post-holdout tuning |
| **Security & Privacy Benchmark** | **`50 / 50 (100.0%)`** | Guest PII, cross-student isolation, service-token-only admin rejection |
| **Deterministic Numerical Suite** | **`64 / 64 (100.0%)`** | Verified against read-only SQLite ground truths |
| **Dynamic PDF / Excel / Hybrid QA (synthetic)** | **`18/20` · `30/30` · `20/20`** | Post-upload citation-backed QA, `100` duplicates skipped, `guest_privacy=True` |
| **Historical V4 Pytest Suite (`75e5c2f`)** | **`1,058 / 1,058`** | Frozen pre-FAQ/CPU-extension baseline (`0` failed; not merged with current run) |

*By 300Q Suite*: `Suite_1_Doc_Policy` `98/100` · `Suite_2_DB_Num_Hybrid` `96/100` · `Suite_3_Security_Privacy` `50/50` · `Suite_4_Ambig_Unsupported` `32/35` · `Suite_5_Edge_Cases` `15/15`.

### B. Retrieval Precision & Claim-Level Hallucination Audit (Internal)
| Metric | Measured Result | Scope / Denominator |
|---|---:|---|
| **Document-Level Hybrid `70/30` Precision@1** | **`50 / 50 (100.0%)`** | `evaluation/test_cases.json` (`n=50` labeled doc/hybrid queries, `bm25_index` passed) |
| **Document-Level Hybrid `70/30` Hit@5** | **`50 / 50 (100.0%)`** | Same `n=50` set |
| **Chunk-Level Hybrid `70/30` Precision@1** | **`0.2000 (20.0%)`** | Chunk `P@3=0.1933`, `P@5=0.1440` (`51` labels across `50` queries; V4 promotes 2026 policy over legacy labels) |
| **Supported Factual Claims** | **`412 / 420 (98.10%)`** | Clause-level audit over `206` answered responses in `V4_16_BENCHMARK_300_CHECKPOINT.jsonl` |
| **Claim-Level Hallucination Rate** | **`8 / 420 (1.90%)`** | `4` true contradictions (`R3-070`, `R3-083`, `R3-300`) + `4` citation-chunk granularity mismatches (`R3-016`, `R3-111`, `R3-149`, `R3-296`) |
| **Response-Level Hallucination Rate (Answered)** | **`7 / 206 (3.40%)`** | **`7 / 300 (2.33%)`** across all `300` responses (distinct from legacy `11/220 = 5.00%` unsupported-answer proxy) |
| **Appropriate OOD Refusals / High-Conf Errors** | **`20 / 20 (100.0%)`** / **`3 / 300 (1.00%)`** | `6` incorrect refusals (`3` false abstentions + `3` strict RBAC denials scored on ambiguity rubric) |

### C. Current Final Release Regression & Parity Verification (`1,115` Unique Tests)
| Check | Current Result | Notes |
|---|---:|---|
| **Full Applicable Pytest (`tests/`, non-slow)** | **`1,107 / 1,109 passed`** | Initial offline pass: `1,104 passed, 5 failed` (`308.30s`); all `3` Ollama-dependent failures passed (`167.87s`) once local Ollama started; `2` disclosed `cpu_only num_batch=256` vs pre-existing `>=512` assertion conflicts |
| **Slow Real-Model Integration (`-m slow`)** | **`6 / 6 passed`** | `30.25s` with local Ollama running (zero overlap with non-slow `1,109`) |
| **API Contract (`scripts/check_contract.py`)** | **`8 / 8 passed`** | In-process `TestClient` (`RC=0`) |
| **Offline Verification (`scripts/verify_offline.py`)** | **`10 / 10 passed`** | `12/12` loopback sockets, **`0` external outbound attempts** (`RC=0`) |
| **Static Offline Audit (`scripts/static_offline_audit.py`)** | **`774` files, `0` violations** | `27` justified non-executable/test references (`RC=0`) |
| **Dependency Check (`pip check`)** | **Clean (`RC=0`)** | No broken requirements |
| **Air-Gapped Docker Mount-Point + Live Refresh** | **PASS (`--network none`)** | `57` → `58` chunks **same-process, no restart** (`vector_top1` & `hybrid_top1` = new doc `z_live_norestart_policy_2026_p1_c0`, `contains_1475: true`) |
| **Repository Integrity Guard (`scripts/guard.py`)** | **`24 / 25`** | Protected `requirements.txt` checksum mismatch preserved unmodified awaiting maintainer sign-off |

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
3. **Docker Vector-Store Refresh Fix & Volume Note**: Staged mount-point replacement (`_replace_directory_contents()`), offline local `query_embeddings` probe (`app/ingestion/incremental.py`), and `SharedSystemClient` stop/clear (`app/ingestion/embed_and_store.py`) are **verified live with zero restart** in an isolated `--network none` Docker container (`chromadb==0.4.24`). Existing legacy volume `local_qa_vectorstore_data` was intentionally preserved untouched rather than deleted/migrated destructively; rebuild via admin reindex if upgrading that volume.
4. **`cpu_only` `num_batch=256` Assertion Conflict**: The low-memory `cpu_only` profile intentionally sets `num_batch: 256` (does not truncate `num_ctx=4096`), causing `2` pre-existing tests asserting `num_batch >= 512` to fail (`test_hardware_profiles_batch_size_prevents_truncation`, `test_configured_model_and_ram_profiles`). Neither the verified `6.60 GiB` profile nor the test assertions were weakened.
5. **CPU-Only Latency & Physical 8 GB RAM**: Uncached Document LLM queries take `~46.5–50.9s` on CPU (measured on a `15.71 GiB` host; **physical 8 GB laptop certification is NOT verified**). On an 8 GB physical RAM host, Windows + browser + `6.60 GiB` committed app RAM will page heavily; 12–16 GB RAM is recommended.
6. **External Organizer Assets & Demo Video**: External AMYPO organizer evaluation harness is not bundled. Historical video `docs/brief/amipo_ps7_live_showcase_demo.mp4` (`~3:20` silent, zero secrets) carries a pre-V4 banner; V4 re-recording remains pending via manual checklist.
7. **Intel iGPU (Vulkan)**: Disabled (`OLLAMA_VULKAN=0`) because Ollama `0.20.5`'s Intel Vulkan runner is experimental and shares physical RAM.

---

## 8. Model Provenance & Licensing

- **Production Model (`institution-qa`)**: Specializes **`Qwen/Qwen2.5-3B-Instruct`** (`qwen2.5:3b`, ~3.09B dense parameters) via **Modelfile few-shot context, regex stop sequences, and institutional system directives**. It is **not trained from scratch**.
- **Fine-Tuned Research Candidate (`institution-qa-ft`)**: Adapts `Qwen/Qwen2.5-3B-Instruct` locally via **4-bit QLoRA** (`r=16`, `α=32`, `18.46M` trainable parameters = `0.60%`) merged to `Q4_K_M` GGUF (`1.93 GB`).
- **Base Model License**: **Qwen RESEARCH LICENSE AGREEMENT** (2024-09-19, Alibaba Cloud — **non-commercial research and evaluation purposes only** unless separately licensed by Alibaba Cloud). *"Qwen is licensed under the Qwen RESEARCH LICENSE AGREEMENT, Copyright (c) Alibaba Cloud. All Rights Reserved."* — Built with Qwen.
- **Embedding Model**: `sentence-transformers/all-MiniLM-L6-v2` (384-d) — **Apache License 2.0**.
- **Application Source**: Repository license notices apply; all included institutional datasets are synthetic.
