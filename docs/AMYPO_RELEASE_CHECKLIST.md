# AMYPO PS7 — Release Engineering & Git Staging Checklist

> **Prepared**: 2026-11-26  
> **Execution Rule**: Do **NOT** run `git add .`, `git reset --hard`, `git clean -fd`, deletes/restores on `SIH_DEMO_VISUAL_3MIN.mp4`, or auto-commits without explicit user confirmation.

---

## 1. Closure Gate Checklist

- [x] **Live Ollama Verified (`ollama serve`)**: All 5 local models (`institution-qa`, `institution-qa-ft`, `qwen2.5:3b`, `phi3:mini`, `gemma3:4b`) active on `127.0.0.1:11434`; live inference & `@slow` suite (`6/6`) passing.
- [x] **All Verification Tests Zero-Failure (Post Final Edit)**: `1020 passed, 6 deselected` (`exit 0`, which already includes the `11` tests in `tests/test_phase2_deployment_reliability.py` & `11` tests in `tests/test_local_ui_auth.py` — do not double-count), `6/6` real-model `@slow` (`exit 0`, **`1026/1026` combined**), **`277 PASS / 3 PARTIAL / 20 FAIL` (`50/50` security/privacy)** on the independent 300-question benchmark, `8/8` API contract (`exit 0`), `10/10` offline benchmark (`0` WAN calls, `exit 0`), `748` files `0` static audit violations (`exit 0`).
- [x] **Production Security & Local UI Auth**: `.env`, `.env.example`, and `docker-compose.yml` enforce `APP_ENV=production`, `ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false`; PBKDF2-SHA256 SQLite auth, `/api/v1/auth/{login,logout,session}`, brute-force rate limiting, credential table NL-to-SQL blocking, and compound-query `user_context` propagation verified.
- [x] **Test-Diff & Data Reconstruction Audits**: Reviewed `git diff -- tests/` across `15` modified test files (zero weakened assertions; changes cover HMAC headers, canonical citation/message formats, `0.3.14` image pin, Truthfulness `16` + `1,096` separate disclosure instead of unconfirmed `1112`, and Characterization Test 5 upgrade). Verified `data/chroma` (`58` chunks across `14` policy files matching `data/documents` & `data/provided`, incl. `passwd.txt` `1` chunk and `scanned_circular.pdf` `0` chunks) is rebuildable on fresh checkouts via `app/ingestion/incremental.py` (the `2` synthetic nominal-roll PDFs are intentionally excluded from policy RAG by `is_excluded_from_policy_rag()`).
- [x] **Auto-GPU Profile & Full-System Memory Budget**: Native `~1.73 GiB` RAM + `~2.25 GiB` VRAM; live Docker GPU containers `1,061.95 MiB` (`ui` `36.65`, `backend` `396.5`, `ollama` `628.8 MiB`) + `vmmemWSL` `3,510.6 MiB` + Docker Desktop `245.12 MiB` = `~3.67 GiB` host RAM + `2,921–2,949 MiB` VRAM (< `8 GB` budget).
- [x] **Docker Desktop Runtime Verification (`A1`)**: Rebuilt `amipo-backend` & `amipo-ui` (`/api/v1/ready` exempt, `start_period: 45s`, `HARDWARE_PROFILE=gpu_full`), verified `3/3` `(healthy)` containers (`local_qa_ollama`, `local_qa_backend`, `local_qa_ui`), `amipo_internal_net` `Internal=true`, `7%/93%–8%/92% CPU/GPU` offload, guest/auth/DB/hybrid QA, and `9.92s` volume-preserving restart *(note: host `com.docker.service` stopped after subsequent host reboot and requires `Start-Service com.docker.service` + `Docker Desktop.exe` to resume containers)*.
- [x] **Isolated Python 3.11.9 Environment & Wheelhouse**: Populated `.venv-py311` (`Python 3.11.9`) offline from `dist/wheelhouse-py311-win/` (`121` wheels, `353.95 MiB`, CPU `torch==2.15.0+cpu`), verified `pip check` exit `0`, froze `requirements.py311.lock.txt` (`120` packages), and verified live FastAPI/Streamlit/ChromaDB `1.5.9`/MiniLM/SQLite/Ollama (`~1.76 GiB` RAM, `2,436 MiB` VRAM).
- [ ] **Integrity Governance Sign-Off**: Await explicit maintainer decision on Option A vs Option B in `docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md` before modifying `requirements.txt`, `Dockerfile`, `.guard_baseline.json`, or `scripts/.integrity.json` (`guard.py` currently exits `1` on `requirements.txt`, `24/25` green).
- [ ] **Git Confirmation — Media, Demo Video & Held Artifacts**: Confirm deletion of unrelated `docs/SIH_DEMO_VISUAL_3MIN.mp4` (`docs/SUBMISSION_CHECKLIST.md` item #8), record replacement AMIPO demo (`docs/AMYPO_FINAL_DEMO_GUIDE.md`), and confirm disposition of regenerated `data/chroma`/`data/processed`, synthetic nominal PDFs, and `docs/brief/`.

---

## 2. Updated Selective 7-Commit Git Staging Plan (Requires Approval)

### Commit 1 — Security, Authentication & RBAC Hardening
```powershell
git add app/core/config.py app/core/auth.py app/api/auth.py app/api/admin.py app/database/models.py app/database/nl_to_sql.py app/main.py config/router_examples.yaml ui/app.py tests/test_local_ui_auth.py tests/test_stage1_security_fixes.py tests/test_addendum_14.py tests/test_step_f6_deadline_degradation.py tests/test_step_f7_privacy_misuse.py tests/test_step_f9_data_changes.py tests/conftest.py
git commit -m "fix(security): enforce strict production auth boundary, local UI login/logout, rate limiting & SQL credential guard"
```

### Commit 2 — Database Exact Totals & Truthfulness
```powershell
git add app/database/query_templates.py app/core/composer.py app/core/query_spec.py tests/test_stage2_db_count_totals.py tests/test_composer_and_cache.py tests/test_database_defect_repairs.py tests/test_characterization.py tests/test_shapes_pandas_oracle.py tests/test_step_aggregates.py tests/test_step_alignment.py tests/test_step_totals.py
git commit -m "fix(db): add exact COUNT(*) nominal totals and fix re-eval fee reconciliation regex"
```

### Commit 3 — Hybrid RAG, Policy Isolation & Dynamic Grounding
```powershell
git add app/ingestion/pdf_loader.py app/ingestion/incremental.py app/retrieval/hybrid.py app/grounding/confidence.py config/settings.yaml config/abbreviations.yaml config/hardware_profiles.yaml tests/test_stage3_rag_retrieval_fixes.py tests/test_stage5_mixed_and_hardcoded_fixes.py
git commit -m "fix(rag): isolate nominal-roll PDFs from policy index, fix hybrid scoring & dynamic catalog"
```

### Commit 4 — Routing Performance, Hardware Detection & Orchestrator
```powershell
git add app/core/entities.py app/core/router.py app/core/orchestrator.py app/core/hardware.py tests/test_stage4_latency_optimization.py tests/test_entities.py tests/regression/test_domain_check_regression.py
git commit -m "perf(routing): optimize EntityRegistry lookup, fix multi-word excluded terms, GPU timeout & prompt guard"
```

### Commit 5 — Docker Compose Network Isolation, Fail-Closed Defaults & Candidate Dependencies
```powershell
git add .env.example docker-compose.yml docker-compose.gpu.yml requirements.candidate.txt requirements.py311.lock.txt tests/test_phase2_deployment_reliability.py
git commit -m "fix(docker): enforce fail-closed defaults, internal network isolation, GPU alignment & Py3.11 candidate lock"
```

### Commit 6 — Verification & Audit Tooling
```powershell
git add scripts/check_contract.py scripts/static_offline_audit.py
git commit -m "chore(scripts): isolate strict-mode admin token in contract check & whitelist OOXML static patterns"
```

### Commit 7 — Release Documentation (Excluding Unconfirmed Media Deletion)
```powershell
git add README.md docs/MODEL_CARD.md docs/COMPLIANCE.md docs/DISTRIBUTION_MANIFEST.md docs/AMYPO_REPAIR_PROGRESS.md docs/AMYPO_FINAL_TECHNICAL_AUDIT.md docs/AMYPO_FINAL_ROADMAP.md docs/AMYPO_TEST_REPORT.md docs/AMYPO_FINAL_DEMO_GUIDE.md docs/AMYPO_RELEASE_READINESS_REPORT.md docs/AMYPO_SECURITY_VERIFICATION.md docs/AMYPO_INTEGRITY_INVESTIGATION.md docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md docs/AMYPO_DEPLOYMENT_GUIDE.md docs/AMYPO_RELEASE_CHECKLIST.md
git commit -m "docs(release): publish final freeze audit, distribution manifest, license/CVE updates & Py3.11 reports"
```

---

## 3. Held / Confirmation-Required Working Tree Items

- **Requires Explicit Confirmation**: `D docs/SIH_DEMO_VISUAL_3MIN.mp4` (do not delete/commit removal or restore without user confirmation).
- **Held for Manual Review**: `data/chroma/chroma.sqlite3`, `data/processed/data_version.txt`, `data/processed/ingestion_manifest.json` (regenerated runtime state); `data/documents/*SYNTHETIC*.pdf`; `docs/brief/` (`4` untracked files from `2026-11-22`).
- **Never Commit**: `.env`, `.guard_baseline.json` / `scripts/.integrity.json` (until authorized), `.coverage`, `amipo.db`, `*.bak`, `*.log`, `scratch/`, `vectorstore/`.
