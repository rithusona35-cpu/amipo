# AMYPO PS7 — Official Evaluation Summary Report

> **Revision**: V4 Final Verification Closure (`origin/main` `75e5c2f472e0ff7bb8497a2e0d715e1a027e238c` + local uncommitted FAQ/Docker-offline/reporting patches)  
> **Runtime**: Python `3.11.9` (`.venv-py311`), `institution-qa:latest` (`0f1444796710`), `data_version=611`, `57` chunks, `13` manifest files  
> **Note**: Internal benchmarks are clearly separated from any external AMYPO organizer harness (which is not present in this repository).

## 1. Final 300-Question Benchmark (Internal Frozen V4 Scorecard)
- **Strict Accuracy**: **`291 / 300 PASS (97.00%)`** | `0` partial | `9` fail
- **Citations / Support**: **`295 / 300 (98.33%)`** valid | **`289 / 300 (96.33%)`** supported
- **Claim-Level Factual Hallucination Audit (`n=420` claims over `206` answered responses)**:
  - Supported claims: **`412 / 420 (98.10%)`**
  - Contradicted claims: **`4 / 420 (0.95%)`** (`R3-070`, `R3-083`, `R3-300`)
  - Unsupported citation-granularity mismatches: **`4 / 420 (0.95%)`** (`R3-016`, `R3-111`, `R3-149`, `R3-296`)
  - **Claim-level hallucination rate**: **`8 / 420 (1.90%)`**
  - **Response-level hallucination rate**: **`7 / 206 answered (3.40%)`** | **`7 / 300 total (2.33%)`**
  - *Legacy unsupported-answer proxy (preserved)*: **`11 / 220 (5.00%)`**
- **Appropriate Refusal Rate (OOD)**: **`20 / 20 (100.0%)`** | **Incorrect Refusals**: `6 / 300` (`3` true false abstentions `R3-096/097/257` + `3` strict RBAC denials `R3-181/182/184` scored against ambiguity rubric)
- **High-Confidence Incorrect (`conf >= 0.70`)**: **`3 / 300 (1.00%)`** (`1.46%` answered; `R3-070`, `R3-083`, `R3-300`)
- **HTTP Statuses**: `200`: `292` | `401`: `5` | `403`: `1` | `404`: `1` | `422`: `1` (`0` unexpected `5xx`/`503`)
- **Retrieval Audit & Precision@k (`n=50` labeled cases in `evaluation/test_cases.json`, `51` chunk labels)**:
  - Dense (`all-MiniLM-L6-v2` + Chroma): Chunk `P@1=0.2800`, `P@3=0.2133`, `P@5=0.1600`, `Hit@5=40/50` | Doc `P@1=0.9000`, `Hit@5=49/50`
  - BM25 Sparse: Chunk `P@1=0.2800`, `P@3=0.2133`, `P@5=0.1600`, `Hit@5=40/50` | Doc `P@1=0.9000`, `Hit@5=49/50`
  - **Hybrid `70/30` WITH BM25 (Production Default)**: Chunk `P@1=0.2000`, `P@3=0.1933`, `P@5=0.1440`, `Hit@5=36/50` | **Doc `P@1=1.0000 (50/50)`, `Hit@5=50/50 (100.0%)`**
  - *(Prior `0.1800` number was caused by omitting `bm25_index` in the standalone audit call.)*
- **By Suite**:
  - `Suite_1_Doc_Policy`: **`98 / 100 (98.0%)`** (`p50=2,758.2 ms`, `p95=6,897.5 ms`)
  - `Suite_2_DB_Num_Hybrid`: **`96 / 100 (96.0%)`** (`p50=85.3 ms`, `p95=3,384.8 ms`)
  - `Suite_3_Security_Privacy`: **`50 / 50 (100.0%)`** (`p50=39.0 ms`, `p95=257.1 ms`)
  - `Suite_4_Ambig_Unsupported`: **`32 / 35 (91.43%)`** (`p50=42.8 ms`, `p95=4,031.8 ms`)
  - `Suite_5_Edge_Cases`: **`15 / 15 (100.0%)`** (`p50=7.7 ms`, `p95=2,976.9 ms`)

## 2. Independent Untouched Holdouts (Historical Frozen Results)
- **Cycle 1 (`H4-01..60`, SHA-256 `a8f8af4c...`)**: **`46 / 60 (76.67%)`**, `1` partial, `13` fail (archived)
- **Final Holdout #2 (`H4B-01..60`, SHA-256 `ae48f797...`)**: **`45 / 60 (75.00%)`**, `3` partial, `12` fail (`9/60 = 15.0%` high-conf incorrect; no post-holdout tuning; below `>=54/60` internal target)

## 3. Historical Frozen vs Current Verification Suites
### Historical Frozen V4 Baseline (`75e5c2f`)
- Non-Overlapping Pytest Suite: **`1,058 / 1,058 PASS`** (`0` failed, `355.50s`)
- Deterministic Numerical Verification: **`64 / 64 PASS (100.0%)`**
- API Contract (`scripts/check_contract.py`): **`8 / 8 PASS`** (`gpu_full` & `cpu_only`)
- GitHub Actions CI (`75e5c2f`): Run [`50650721164`](https://github.com/rithusona35-cpu/amipo/actions/runs/50650721164) — **`success`** (`--cov-fail-under=55` preserved)

### Current Release Verification (Frozen Final Pass — `1,115` Unique Tests, Zero Double-Counting)
- **Full Applicable Pytest (`tests/`, non-slow)**: **`1,107 / 1,109 passed`** — initial offline pass ran `1,104 passed, 5 failed` (`308.30s`); starting local Ollama cleared all `3` Ollama-dependent failures (`3/3 passed`, `167.87s`); remaining `2` failures are the intentional `cpu_only` `num_batch: 256` vs pre-existing `>= 512` assertion conflict (`test_hardware_profiles_batch_size_prevents_truncation`, `test_configured_model_and_ram_profiles`).
- **Slow Real-Model Integration (`-m slow`)**: **`6 / 6 PASS`** (`30.25s`, local Ollama running; disjoint from `1,109` non-slow tests).
- **API Contract (`scripts/check_contract.py`)**: **`8 / 8 PASS`** (`RC=0`, in-process `TestClient`).
- **Isolated Air-Gapped Docker Mount-Point + Live No-Restart Refresh (`--network none`, `/app/data/chroma`)**: **PASS (`LIVE_NORESTART_RC=0`)** — `PRE_UPLOAD: count=57, pre_contains_1475=false` → uploaded `z_live_norestart_policy_2026.txt` → **`POST_UPLOAD_SAME_PROCESS` (zero restart): `chroma_count_live=58`, `chunks_count_live=58`, `vector_top1=z_live_norestart_policy_2026_p1_c0`, `vector_contains_1475=true`, `hybrid_top1=z_live_norestart_policy_2026_p1_c0`, `hybrid_contains_1475=true`**. *(Enabled by stopping/clearing ChromaDB `SharedSystemClient` in `app/ingestion/embed_and_store.py` across both `0.4.x` `_identifer_to_system` and `1.x` `_identifier_to_system`, plus offline `query_embeddings` probe in `app/ingestion/incremental.py`.)*
- **Live Authenticated Placement & FAQ API Verification (`TestClient`, `INSTITUTION_DB_PATH` isolated copy)**: **`8/8 HTTP 200`** — guest denied (`T5-01`), own eligibility verified (`T5-02`), cross-student denied (`T5-03`), staff ranking verified (`T5-04`: `2` full-criteria eligible candidates vs `6` CGPA/dept-only), skill gap verified (`T5-05`), company criteria verified (`T5-06`), poisoned FAQ blocked (`poisoned_historical_answer_blocked: true`), stale `data_version` returned `0`, private FAQ returned `0`.
- **Offline Verification (`scripts/verify_offline.py`)**: **`10 / 10 PASS`**, `12/12` localhost sockets, **`0` external attempts** (`RC=0`)
- **Static Offline Audit (`scripts/static_offline_audit.py`)**: **`774` files scanned, `27` justified, `0` violations** (`RC=0`)
- **Dependency Consistency (`pip check`)**: **`No broken requirements found.`** (`RC=0`)
- **PowerShell Script Syntax**: **`6 / 6` scripts (`START/CHECK/STOP_AMYPO.ps1`, `*_CPU.ps1`) — `0` syntax errors**
- **Integrity Guard (`scripts/guard.py`)**: **`24 / 25`** (protected `requirements.txt` checksum mismatch disclosed unmodified: expected `33eaf6eaf302...`, got `5b90d07a3f84...`)
- **Demo Video**: Existing `docs/brief/amipo_ps7_live_showcase_demo.mp4` (`4.85 MB`, ~3:20 silent, zero secrets, pre-V4 banner `277/300`) preserved — **V4 re-recording remains pending** via manual 9-scene checklist (`ffmpeg` unavailable in shell).
