# AMYPO PS7 — Complete Offline Distribution Manifest

> **Manifest Date**: 2026-11-27  
> **Scope**: Separately packaged and verified offline installation assets for air-gapped clean-machine deployment (`C:\Users\AnbuRithu\OneDrive\Desktop\amipo`).  
> **Important Notice**: The source archive deliberately excludes the 353.95 MiB binary Python wheelhouse and multi-gigabyte Ollama/Qwen GGUF weights; all 7 components below are required for a full clean-machine offline deployment.

---

## 1. Distribution Asset Inventory

| # | Asset Category | Included in Source ZIP? | Location / Path | Format & Approximate Footprint | License / Redistribution Terms | Acquisition / Transfer Method |
|---|---|---|---|---|---|---|
| **1** | **Source Code, Tests, Clean Docs, Config & Approved Synthetic Data** | **Yes** | [`dist/amipo_ps7_submission_candidate.zip`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/dist/amipo_ps7_submission_candidate.zip) *(preserved freeze baseline)*, [`dist/amipo_ps7_final_prototype_v1.zip`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/dist/amipo_ps7_final_prototype_v1.zip) *(preserved v1)* & [`dist/amipo_ps7_final_prototype_v2.zip`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/dist/amipo_ps7_final_prototype_v2.zip) (`SUBMISSION_MANIFEST.json`, `.sha256`) | ZIP (~`97 MiB` compressed / ~`146 MiB` extracted) | AMIPO source: **Apache-2.0**; Synthetic fixtures/DB: non-PII `seed=42` (`DATA_PROVENANCE.md`) | Copy versioned `.zip` + `.sha256` offline; verify hash before extraction |
| **2** | **Windows Python 3.11.9 Offline Wheelhouse** | No *(sibling package)* | [`dist/wheelhouse-py311-win/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/dist/wheelhouse-py311-win) + [`requirements.candidate.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.candidate.txt) / [`requirements.py311.lock.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.py311.lock.txt) | `121` binary/universal wheels (`353.95 MiB`, includes `torch==2.15.0+cpu`) | Individual open-source PyPI licenses | Transfer `dist/wheelhouse-py311-win/` offline alongside Python `3.11.9` installer (`python.org`) and install via `--no-index --find-links` |
| **3** | **Required Ollama Runtime** | No *(host runtime)* | Host Windows binary `ollama.exe` (`v0.20.5` verified on build host) OR Docker image `ollama/ollama:0.3.14` | Standalone runtime installer / container image | MIT (Ollama engine) | Install Windows Ollama offline or load exported `ollama/ollama:0.3.14` tar image on target host |
| **4** | **Required LLM Model Assets (`qwen2.5:3b` / `institution-qa`)** | Modelfiles **Yes**; GGUF blobs **No** | Modelfiles inside source ZIP (`models/Modelfile`, `Modelfile.ft`, `Modelfile.offline`); local Ollama store (`%USERPROFILE%\.ollama\models` blobs ~`1.93 GB` per 4-bit GGUF model, Docker volume `local_qa_ollama_models`) | GGUF `Q4_K_M` weights (~`1.93 GB` base/model) | **Qwen RESEARCH LICENSE AGREEMENT** (Alibaba Cloud, **non-commercial research/evaluation only** unless separate commercial license requested; include `QWEN_RESEARCH_LICENSE.txt` & `NOTICE`) | Transfer authorized non-commercial Ollama store (`manifests` + `blobs`) offline via `scripts/offline_bundle.ps1` OR build `ollama create institution-qa -f models/Modelfile` locally from authorized `qwen2.5:3b`; **do not redistribute commercially without Alibaba Cloud permission** |
| **5** | **Embedding Model Assets (`all-MiniLM-L6-v2`)** | **Yes** *(bundled inside source ZIP)* | `models/all-MiniLM-L6-v2/` inside ZIP | `87.35 MiB` (`model.safetensors`, tokenizer, config) | **Apache-2.0** (`models/all-MiniLM-L6-v2/README.md`) | Automatically present after extracting source archive; `HF_HUB_OFFLINE=1` loads locally |
| **6** | **Docker Images (If Offline Docker Deployment Is Required)** | Dockerfile & Compose **Yes**; image tar **No** | Local Docker images (`amipo-backend`, `amipo-ui`, `ollama/ollama:0.3.14`); Compose files `docker-compose.yml` + `docker-compose.gpu.yml` | Multi-stage Python `3.11.8-slim` containers + pinned Ollama `0.3.14` | Container base OS/Python + Apache-2.0 app (`requirements.txt` pending baseline alignment) | Export on connected host with `docker save -o docker_images.tar amipo-backend amipo-ui ollama/ollama:0.3.14` (see `scripts/offline_bundle.ps1`) and load offline via `docker load -i docker_images.tar` |
| **7** | **Configuration & Environment Templates** | **Yes** *(template only; `.env` excluded)* | `.env.example`, `config/*.yaml` inside ZIP | Plain YAML / env template (`0` real secrets shipped) | Apache-2.0 | Copy `.env.example` to `.env`, generate fresh 64-hex `AUTH_SECRET_KEY` & `SERVICE_TOKEN`, provision local users via `app.core.auth set-password` |

---

## 2. Excluded Assets & Hygiene Guarantees

Explicitly excluded from `amipo_ps7_submission_candidate.zip`:
- Runtime secrets (`.env`, `*.pem`, `*.key`) and pre-populated login/revocation rows (`local_credentials: 0`, `revoked_tokens: 0` verified in `data/database/institution.db`).
- Developer caches & scratch artifacts (`.venv*`, `__pycache__/`, `.pytest_cache/`, `.coverage`, `*.log`, `*.bak`, `custom_f9_swap.db`, `institutional.db`, `18` `docs/audit_scratch_*` files, `15` `scripts/*scratch*` files).
- Unrelated external project files (`56` NCCT `.py` scripts in `scripts/`, `docs/VIDEO_RECORDING_REPORT.md`, deleted `docs/SIH_DEMO_VISUAL_3MIN.mp4`, `0`-byte `docs/FINAL_HARDENING_REPORT.md`).
- Multi-gigabyte unquantized/checkpoint weight directories (`models/cpu_candidates/`, `models/hf/`, `training/runs/`, `training/merged/`, `*.gguf`, `*.jsonl`) to keep the source archive portable while preserving `models/Modelfile*` and license files (`QWEN_RESEARCH_LICENSE.txt`, `NOTICE`).

---

## 3. Clean-Machine Offline Verification Procedure (Windows Python 3.11.9)

```powershell
# 1. Verify submission archive checksum
Get-FileHash -Algorithm SHA256 .\amipo_ps7_submission_candidate.zip
Get-Content .\amipo_ps7_submission_candidate.zip.sha256

# 2. Extract to a clean working directory
Expand-Archive .\amipo_ps7_submission_candidate.zip -DestinationPath C:\amipo_clean -Force
cd C:\amipo_clean\amipo_submission_candidate

# 3. Create an isolated Python 3.11.9 environment and install STRICTLY OFFLINE from wheelhouse
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir --no-index --find-links <path-to>\wheelhouse-py311-win -r requirements.candidate.txt
.\.venv\Scripts\python.exe -m pip check

# 4. Generate unique secrets in .env (offline)
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print('AUTH_SECRET_KEY=' + secrets.token_hex(32)); print('SERVICE_TOKEN=' + secrets.token_hex(32))" >> .env

# 5. Provision local user password & start Ollama + Backend + UI
.\.venv\Scripts\python.exe -m app.core.auth set-password --user-id student_aarav
# Terminal A: $env:OLLAMA_HOST="127.0.0.1:11434"; ollama serve
# Terminal B: .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Terminal C: .\.venv\Scripts\python.exe -m streamlit run ui/app.py --server.port 8501
```
