# AMYPO PS7 Official Problem-Statement Compliance Audit

**Repository:** `C:\Users\AnbuRithu\OneDrive\Desktop\amipo`  
**Audited HEAD:** `75e5c2f472e0ff7bb8497a2e0d715e1a027e238c`  
**Scope:** read-only evidence audit; no source, benchmark, dataset, service or frozen archive was changed.

## Final verdict

**Competition demonstration: READY WITH DISCLOSURES. Full official compliance: NOT VERIFIED.**

The implementation covers the principal assistant architecture and the V4 handover documents strong benchmark, ingestion, security and offline evidence. However, the official five-page PDF was not present in the repository during this audit, the organizer-provided four-metric harness report was not located, and the official evaluation scores cannot be independently reconstructed from the internal 300-question benchmark. Therefore 100% official compliance must not be claimed.

## Requirement matrix

Page references below refer to the official PS7 problem-statement sections as described in the supplied brief; the source PDF itself was not available locally for line-level verification.

| Official requirement | Status | Evidence | Notes |
|---|---|---|---|
| Local document ingestion (p.1–2) | VERIFIED | `app/ingestion/`, V4 `V4_11_UNIVERSAL_INGESTION_RESULTS.json` cited by `docs/FINAL_COMPETITION_HANDOVER.md` | PDF/CSV/XLSX paths are implemented; V4 reports robustness and persistence |
| Local structured-data ingestion (p.1–2) | VERIFIED | `app/ingestion/excel_importer.py`, `app/ingestion/csv_loader.py`, V4 handover | Duplicate and validation flows documented |
| Local embedding/retrieval index (p.2) | VERIFIED | `models/all-MiniLM-L6-v2`, `app/retrieval/`, Chroma/BM25 assets | Local index is present; Docker Chroma caveat remains |
| Local open-weight answering model (p.2) | IMPLEMENTED BUT NOT FULLY VERIFIED | `app/llm/ollama_client.py`, `models/`, `docs/MODEL_CARD.md`, `docs/SELF_BUILT_MODEL.md` | Runtime lineage/fine-tuning provenance is documented but not independently reproduced here |
| Grounding and source citations (p.2) | VERIFIED | `app/grounding/`, `openapi.yaml`, V4 handover citation results | Citation validation is implemented |
| Chat-style interface (p.2) | VERIFIED | `ui/app.py`, `docs/architecture_diagram.png` | Streamlit chat input/history present |
| Course content and FAQ retrieval (p.2–3) | IMPLEMENTED BUT NOT FULLY VERIFIED | `data/documents/`, `app/retrieval/`, `tests/test_step_doc_qa.py` | No official-harness score located |
| Grades, attendance and schedules (p.3) | VERIFIED | `app/database/models.py`, `query_templates.py`, `data/database/institution.db` | Tables/templates and tests exist |
| Previously logged student queries as knowledge source (p.3) | VERIFIED (INTERNAL) | `app/core/faq_knowledge.py`, `app/core/orchestrator.py`, `app/api/ask.py` (`X-FAQ-Revalidated`), `tests/test_v4_faq_knowledge.py` (22 tests) | Public-only, non-authoritative, live chunk & `data_version` revalidation; poisoned AI answer blocked live |
| Placement eligibility (p.3) | VERIFIED | `query_templates.py` (`company_eligibility_check`), `docs/PLACEMENT_INTELLIGENCE_VALIDATION.md` | Evidence is implementation/test based |
| Student-to-company matching/ranking (p.3) | VERIFIED | `app/database/query_templates.py`, placement audit artifacts | V4 handover reports hybrid/placement tests |
| Skill-gap analysis (p.3) | VERIFIED | `student_skill_gap` template, placement artifacts | Scope is fixture/database based |
| Learning/module/language/framework/tool recommendations (p.3) | PARTIAL | `app/core/skills.py`, `app/database/query_templates.py` | Recommendation capability exists, but official acceptance evidence is incomplete |
| Official API POST `/api/v1/ask` (p.4) | VERIFIED | `app/api/ask.py`, `openapi.yaml`, `postman_collection.json` | Question and optional user context are represented |
| Official API GET `/api/v1/health` (p.4) | VERIFIED | `app/api/health.py`, `openapi.yaml` | Health/readiness routes documented |
| Answer/source record_id/source snippet/confidence (p.4) | VERIFIED | `app/models/schemas.py`, `openapi.yaml`, UI source panels | Contract fields are present |
| Authentication/privacy (p.4) | VERIFIED | `app/core/auth.py`, `app/api/auth.py`, V4 security reports | Role and cross-student controls are tested |
| Four official metrics (p.4–5) | ORGANIZER CLARIFICATION REQUIRED | Internal `evaluation/`, `docs/PHASE_3_EVALUATION_REPORT.md` | Official 45/20/20/15 harness report not located; do not substitute 300Q benchmark |
| 8 GB RAM / CPU-only constraint (p.5) | IMPLEMENTED BUT NOT FULLY VERIFIED | `docs/AMYPO_CPU_LOW_MEMORY_VERIFICATION.md`, `docs/RAM_BENCHMARK.md` | App working set 2.88 GiB and private committed 6.60 GiB on 15.71 GiB host; not proof of an 8 GB physical laptop |
| Offline/no third-party API inference (p.5) | VERIFIED | `scripts/verify_offline.py`, `scripts/static_offline_audit.py`, `docs/OFFLINE_TEST_RESULTS.md` | Model download remains a first-run prerequisite unless bundled |
| Model provenance/license (p.5) | PARTIAL | `docs/MODEL_CARD.md`, `LICENSE`, local model files | Runtime and license evidence should be packaged explicitly |
| Open-weight vs “self-built” Stage 3 wording | ORGANIZER CLARIFICATION REQUIRED | `docs/SELF_BUILT_MODEL.md`, `docs/MODEL_DECISION.md` | Wording is ambiguous; ask organizer whether local open-weight + adaptation satisfies Stage 3 |

## Official evaluation metrics

The repository contains internal evaluation reports and V4 evidence, including the documented 291/300 strict benchmark and H4B 45/60 holdout. Those are not proven equivalent to the official harness’s weighted metrics:

- Answer accuracy and groundedness — 45%
- Retrieval Precision@k — 20%
- Hallucination rate — 20%
- Engineering quality — 15%

No current official harness output with all four metrics and a defensible weighted score was located. No Precision@k or hallucination rate is inferred here. Safe generation command once the official harness is supplied is:

```powershell
.\.venv-py311\Scripts\python.exe -m pytest <official_harness_path> -q --json-report --json-report-file=official_ps7_report.json
```

The placeholder path must be replaced by the organizer-provided harness; do not run an internal substitute and label it official.

## API and submission deliverables

| Deliverable | Path / status | Completeness |
|---|---|---|
| Git repository/history | GitHub remote; local HEAD above | VERIFIED locally; remote CI status not independently confirmed in this audit |
| README/install/startup | `README.md`, `START_AMYPO.ps1`, `START_AMYPO_CPU.ps1` | VERIFIED |
| Docker startup | `Dockerfile`, `docker-compose.yml`, `docker-compose.gpu.yml` | VERIFIED as present; parity caveat remains |
| OpenAPI/Postman | `openapi.yaml`, `postman_collection.json` | VERIFIED; inspect endpoint coverage before final upload |
| Architecture diagram | `docs/architecture_diagram.png`, `docs/architecture_diagram.pdf` | VERIFIED |
| Model/technique card | `docs/MODEL_CARD.md`, `docs/SELF_BUILT_MODEL.md` | VERIFIED as present; provenance/license should be explicit |
| Official evaluation report | Not located as organizer harness output | MISSING / organizer clarification required |
| 3–5 minute demo video | `docs/brief/amipo_ps7_live_showcase_demo.mp4` and related video docs | PARTIAL: existing video is ~3:20 but shows historical claims; final revision accuracy must be confirmed |
| One-page final summary | `docs/FINAL_ONE_PAGE_SUMMARY.md`, `docs/brief/ONE_PAGE_SUMMARY.md` | VERIFIED |

The V4 archive is `dist/AMYPO_PS7_FINAL_COMPETITION_PROTOTYPE_v4.zip`, SHA-256 `745b620528300950be42d3870682a930be4d21a2a964aa67ddc98c4aba9f8e92` (also recorded in its `.sha256` file). The archive manifest reports 793 files and the packaged UI hash matches repository `ui/app.py`. The preserved CPU archive is `dist/AMYPO_PS7_FINAL_CPU_EDITION_v1.zip`. Frozen archives were not overwritten. No credentials should be published; the repository contains `.env.example`, while local `.env` must remain private.

## Placement intelligence objectives

Placement eligibility, company criteria, matching/ranking and skill-gap analysis are implemented through database templates and placement validation artifacts. Recommendations for learning modules, languages, frameworks and tools are present in the skills/query layer but are **PARTIAL** against the official objective because a separate official-harness score and broad live evidence were not found.

## Hardware/offline conclusion

The measured CPU-only application budget is below 7 GiB private committed and 2.88 GiB working set on a 15.71 GiB host. This supports an application-budget claim, not certification that the entire stack is comfortable on an 8 GB physical laptop. CPU document inference can take roughly 46–64 seconds and may degrade safely on compound prompts. Offline scripts report no third-party inference calls; first-run model acquisition and host-level package/model downloads remain network prerequisites unless the bundle is pre-seeded.

## Remaining blockers / shortest completion checklist

1. Obtain the organizer’s exact official harness and run it unchanged; publish the four official metrics and weighted score.
2. Confirm with organizers whether the local open-weight/adapted model satisfies the Stage 3 “self-built/proprietary” wording.
3. Verify the final demo video is recorded from the final V4 revision and contains no historical or credential material.
4. Confirm remote GitHub CI checks for Python 3.10 and 3.11 from the latest commit.
5. **Docker Vector-Store Mount-Point & Live No-Restart Refresh Resolved**: `app/ingestion/incremental.py` (`_replace_directory_contents()` + local offline `query_embeddings`) and `app/ingestion/embed_and_store.py` (`SharedSystemClient` stop/clear across `0.4.x` `_identifer_to_system` & `1.x` `_identifier_to_system`) passed live in air-gapped (`--network none`) Docker with zero restart (`57` → `58` chunks immediately, `vector_top1` & `hybrid_top1` = new doc). Legacy volume `local_qa_vectorstore_data` was preserved untouched.
6. **Credentials Rotated & Sanitized Submission DB Built**: Previously exposed local demo passwords were silently rotated across all 9 accounts. A separate sanitized submission database (`institution_sanitized.db`) contains `0` credentials, `0` revoked tokens, `0` query logs, and `0` feedback rows.
7. **Reconciled Internal Metrics (NOT Official Organizer Harness)**:
   - Hybrid `70/30` WITH BM25 (`evaluation/test_cases.json`, `n=50`): **Doc `P@1=50/50 (100.0%)`, `Hit@5=50/50 (100.0%)`** | Chunk `P@1=0.2000 (20.0%)`, `P@3=0.1933`, `P@5=0.1440` *(prior `0.1800` omitted `bm25_index`)*.
   - Claim-level audit (`V4_16_BENCHMARK_300_CHECKPOINT.jsonl`, `n=420` claims): `412/420 (98.10%)` supported, `4/420 (0.95%)` true contradictions (`R3-070/083/300`), `4/420 (0.95%)` citation-chunk granularity mismatches; claim-level hallucination `8/420 (1.90%)`, response-level `7/206 (3.40%)` answered / `7/300 (2.33%)` total *(legacy proxy `11/220 = 5.00%` preserved separately)*.
   - Final release regression (`1,115` unique tests): `1,107/1,109` non-slow passed (3 Ollama-dependent passed with Ollama running; 2 `cpu_only num_batch=256` vs `>=512` assertion conflicts disclosed) + `6/6` slow passed + `8/8` API contract + `10/10` offline (`0` external) + `774` files / `0` violations + `pip check` clean + `guard.py` `24/25`.

**Final competition demonstration verdict: VERIFIED DEMO-READY WITH DISCLOSURES. Official problem-statement compliance: NOT FULLY VERIFIED (pending external organizer harness & maintainer requirements sign-off).**
