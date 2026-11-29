# AMYPO PS7 — Candidate Dependency Change & Integrity Governance Proposal

> **Proposal Date**: 2026-11-27  
> **Target Environment**: Python `3.11.9` (`.venv-py311`) and multi-stage Docker images (`python:3.11.8-slim`)  
> **Governance Policy**: Protected [`requirements.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.txt), [`Dockerfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/Dockerfile), [`.guard_baseline.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.guard_baseline.json), and [`scripts/.integrity.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/.integrity.json) remain **unmodified** awaiting explicit maintainer authorization.

---

## 1. Root Cause of `requirements.txt` Integrity Mismatch

`scripts/guard.py` currently passes **24/25** protected baseline checks and exits `1` strictly on `requirements.txt`:

- **Initial Commit `6d30c996` (`2026-11-03`)**: `.guard_baseline.json` and `scripts/.integrity.json` (`baseline_checksum`) recorded the `557`-byte `requirements.txt` (SHA-256 `33eaf6eaf302c52ec59c4302c7375a988793612a9d923f6567908630d9e3dcc1`), which lacked `python-multipart` and used unpinned `psutil>=5.9.0` / `rapidfuzz>=3.8.0`.
- **Quality Gate Commit `968db3bd` (`2026-11-22`)**: Updated `requirements.txt` to `581` bytes (SHA-256 `5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52`) by adding `python-multipart==0.0.9` (required for FastAPI `UploadFile` admin routes) and exact pins `psutil==5.9.8` / `rapidfuzz==3.8.1` (required by `tests/test_phase2_deployment_reliability.py::test_requirements_pinning()`). The integrity manifests were not refreshed after `968db3bd`.
- **CRLF/BOM Ruled Out**: Git index & working tree use `LF` (`581` bytes, `0` diff against `HEAD`).

---

## 2. Live Advisory & Python 3.11 Compatibility Comparison (`api.osv.dev` + PyPI)

| Package | Protected `requirements.txt` | Observed OSV Advisories (`requirements.txt`) | Verified Candidate [`requirements.candidate.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.candidate.txt) | Observed OSV Advisories (Candidate) | Compatibility & Footprint Impact |
|---|---|---|---|---|---|
| `fastapi` | `0.110.0` | `[]` | **`0.138.1`** (`starlette==1.3.1`) | `[]` | Full FastAPI/Starlette security parity |
| `python-multipart` | `0.0.9` | `CVE-2024-53981`, `CVE-2026-24486`, `CVE-2026-40347`, `CVE-2026-42561`, `CVE-2026-53537..53540` | **`0.0.31`** | `[]` | Eliminates ReDoS / multipart traversal CVEs |
| `streamlit` | `1.32.2` | `CVE-2024-42474`, `CVE-2026-10804`, `CVE-2026-33682` | **`1.65.0`** | `[]` | Verified with `AppTest` + headless UI `200 OK` |
| `chromadb` | `0.4.24` | `CVE-2026-45830`, `CVE-2026-45833` | **`1.5.9`** | `CVE-2026-45829` (CRITICAL CWE-502/94), `CVE-2026-45830` (HIGH CWE-266/639), `CVE-2026-45831` (HIGH CWE-863), `CVE-2026-45833` (CRITICAL CWE-94) | Compatible with `numpy==2.2.6` & `pymupdf==1.28.2`. Authoritative OSV/GHSA advisories target Chroma HTTP `/api/v2/.../collections` (`trust_remote_code=true` / `UPDATE_COLLECTION`) & server `SimpleRBACAuthorizationProvider` — not applicable to AMIPO's single-process embedded `PersistentClient` (see Section 2.1). |
| `sentence-transformers` | `2.6.1` | `CVE-2026-68770` | **`6.1.0`** (`transformers==5.18.0`, `huggingface-hub==1.33.0`) | `[]` | Verified `all-MiniLM-L6-v2` offline (`384`-d) |
| `torch` | *(transitive CUDA or `2.2.2+cpu` in Docker)* | `2.12.1`: `CVE-2025-3000` | **`2.15.0+cpu`** (`whl/cpu`) | **`[]`** | Eliminates `>2.5 GB` CUDA bloat & `CVE-2025-3000`; Ollama serves GPU LLM separately |
| `python-dotenv` | `1.0.1` | `CVE-2026-28684` | **`1.2.2`** | `[]` | Patched dotenv parser |
| `pytest` | `8.1.1` | `CVE-2025-71176` | **`9.1.1`** | `[]` | Full test compatibility verified |
| `numpy` / `pandas` / `pymupdf` | `(transitive)` / `2.2.1` / `1.24.1` | `[]` | `2.2.6` / `2.3.3` / `1.28.2` | `[]` | Last NumPy 2.2 series supporting Python 3.11 (`2.5.x` requires `>=3.12`) |

### 2.1 Authoritative ChromaDB `1.5.9` Security Advisory Assessment (`api.osv.dev` / GHSA)

All four listed advisories currently remain unpatched in `chromadb==1.5.9` (latest release on PyPI as of 2026-11-27):

- **`CVE-2026-45829` (`GHSA-f4j7-r4q5-qw2c`, CRITICAL, CVSS 10.0, CWE-502/CWE-94, `>=1.0.0`)**: Pre-authentication remote code injection via Chroma server HTTP endpoint `POST /api/v2/tenants/{tenant}/databases/{db}/collections` accepting an attacker-supplied model repository with `trust_remote_code=true`.
- **`CVE-2026-45833` (`GHSA-36p7-vc44-83pf`, CRITICAL, CVSS 8.6, CWE-94, `>=0.4.17`)**: Authenticated remote code injection via `/api/v2/tenants/default_tenant/databases/default_database/collections/{collection_id}` (`UPDATE_COLLECTION` permission) with malicious model repo + `trust_remote_code=true`.
- **`CVE-2026-45830` (`GHSA-2wm9-hf6c-p5cr`, HIGH, CWE-266/CWE-639, `>=0.4.17`)**: Missing server tenant/collection authorization validation allowing authenticated users to read/write/update/delete collections across tenants.
- **`CVE-2026-45831` (`GHSA-xph7-9rjv-w5fr`, HIGH, CWE-863, `>=0.5.0`)**: `SimpleRBACAuthorizationProvider` does not validate tenant/database/collection scope for granted permissions.

**Applicability & Mitigation in AMYPO PS7**:
1. Codebase search confirms AMIPO uses **exclusively** local single-process `chromadb.PersistentClient(path=..., settings=ChromaSettings(anonymized_telemetry=False))` ([`app/ingestion/embed_and_store.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/embed_and_store.py#L65-L69)), with zero `HttpClient`, zero `chroma run` server process, zero `/api/v2/` HTTP exposure, and zero `SimpleRBACAuthorizationProvider`.
2. Collection embeddings are generated strictly offline from local disk (`models/all-MiniLM-L6-v2`) with `HF_HUB_OFFLINE=1` & `TRANSFORMERS_OFFLINE=1`; `trust_remote_code=true` is never used or accepted.
3. **Operational Controls Required**: Keep Chroma strictly embedded (`PersistentClient` only, never expose Chroma HTTP server mode), never import untrusted third-party Chroma SQLite metadata/collection configs, and upgrade `chromadb` once an upstream patch release `>1.5.9` is published.

---

## 3. Isolated Reproduction & Dockerfile Alignment Assessment

- **Reproducible Offline Wheelhouse**: Downloaded `121` exact binary/universal wheels (`353.95 MiB` total) into `dist/wheelhouse-py311-win/`, installed cleanly into `.venv-py311` (`Python 3.11.9`) using `--no-index --find-links dist/wheelhouse-py311-win`, verified `pip check` exit `0` (`No broken requirements found`), and froze `120` exact packages into [`requirements.py311.lock.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.py311.lock.txt).
- **Dockerfile Consistency Review**: [`Dockerfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/Dockerfile) still installs protected `requirements.txt` (`python-multipart==0.0.9`, `streamlit==1.32.2`, `chromadb==0.4.24`), `torch==2.2.2+cpu`, legacy OpenTelemetry pins in [`docker/constraints.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docker/constraints.txt), and declares `HEALTHCHECK --start-period=5s` (overridden to `45s` in `docker-compose.yml`). None were altered silently.

---

## 4. Maintainer Decision Options

1. **Option A (Strict Evaluation Baseline Preservation — If `requirements.txt` Must Match Historical Feature Freeze)**:
   - Approve updating `.guard_baseline.json` (`requirements.txt` -> `5b90d07a...`) and `scripts/.integrity.json` (`baseline_checksum`) for commit `968db3bd` while keeping `requirements.candidate.txt` + `requirements.py311.lock.txt` as the documented security-hardened Python 3.11 artifact. *(Accepts residual CVEs in legacy `requirements.txt` runtime containers.)*
2. **Option B (Recommended Production Freeze Upgrade — Full CVE Remediation)**:
   - Approve promoting `requirements.candidate.txt` -> `requirements.txt`, updating `Dockerfile` (`torch==2.15.0+cpu`, `--start-period=45s`, removing obsolete `opentelemetry==1.22.0` constraints in `docker/constraints.txt` required only by `chromadb==0.4.24`), and refreshing `.guard_baseline.json` + `scripts/.integrity.json` so `guard.py` passes `25/25` cleanly.

---

## 5. Model & Dataset Redistribution Permissions Summary

- **`sentence-transformers/all-MiniLM-L6-v2`** ([`models/all-MiniLM-L6-v2/README.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2/README.md)): **Apache License 2.0** — commercial and non-commercial offline redistribution permitted with license/notice retention.
- **`Qwen2.5-3B` / `Qwen2.5-3B-Instruct` & Derivatives (`institution-qa`, `institution-qa-ft`)** ([`models/hf/Qwen2.5-3B-Instruct/LICENSE`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/hf/Qwen2.5-3B-Instruct/LICENSE), [`training/merged/LICENSE`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/merged/LICENSE), Ollama manifest `qwen2.5:3b` blob `sha256:b5c0e5cf...`): **Qwen RESEARCH LICENSE AGREEMENT (2024-09-19, Alibaba Cloud)** — **non-commercial research and evaluation purposes only** unless a commercial license is obtained from Alibaba Cloud (not all `Qwen2.5` model sizes are Apache-2.0; `3B` carries `qwen-research`). Redistribution of base weights or derivatives (`institution-qa`, `institution-qa-ft`) must include the Agreement text, attribution notice `"Qwen is licensed under the Qwen RESEARCH LICENSE AGREEMENT, Copyright (c) Alibaba Cloud. All Rights Reserved."`, and `"Built with Qwen"` / `"Improved using Qwen"` in documentation. Fallback model `phi3:mini` (if configured separately) is MIT-licensed.
- **Datasets (`data/documents/`, `data/provided/`, `data/database/`)** ([`data/database/DATA_PROVENANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/DATA_PROVENANCE.md)): **100% synthetic & public institutional policy fixtures** (random `seed=42`, zero real student PII). Per `DATA_PROVENANCE.md`, raw CSV/Excel unredacted nominal-roll fixtures are excluded from public runtime offline bundles (`offline_bundle.*`), while approved synthetic test fixtures (`data/database/`) and `institution.db` (zero `local_credentials` / `revoked_tokens` rows) are included in the submission archive for full test reproducibility.
- **Software Source Code**: Project [`LICENSE`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/LICENSE) is **Apache License 2.0**.
