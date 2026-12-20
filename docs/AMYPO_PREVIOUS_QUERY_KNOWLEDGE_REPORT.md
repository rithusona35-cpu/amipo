# AMYPO PS7 — Previous-Query Verified FAQ Knowledge Layer Report

## 1. Objective & Design
Implements the official PS7 requirement for leveraging **previously logged student queries** safely (`app/core/faq_knowledge.py`) without exposing private data or treating historical AI answers as authoritative facts.

## 2. Security, Privacy & Freshness Controls
| Control | Implementation | Verification |
|---|---|---|
| **Public-Only Scoping** | Excludes `student`/`staff`/`admin` roles, `access_status != allowed`, and non-`DOCUMENT_QUERY` routes | `test_private_user_queries_never_returned_to_guest` |
| **PII & Personal Pronoun Blocking** | Regex blocks `STU\d+`, `ZNT\d+`, `my cgpa/attendance/grades`, `am I eligible`, `Aadhaar`, phone, email, DOB, password | `10` parametrized cases in `test_private_and_pii_questions_rejected` |
| **Never Authoritative** | Every returned `VerifiedFAQEntry` strictly sets `is_authoritative = False` and `revalidated = True` | `test_exact_public_question_returns_revalidated_non_authoritative_candidate` |
| **Live Chunk & Effective-Date Revalidation** | Verifies every cited `chunk_id` exists in active `data/processed/chunks.json` and attaches `effective_date` | `test_deleted_missing_chunk_rejected`, `test_data_version_bump_invalidates_purged_chunk` |
| **Superseded Policy Rejection** | Excludes chunks whose `document_id` appears in any active chunk's `supersedes` field | `test_superseded_policy_chunk_rejected` |
| **Data-Version Invalidation** | Rejects stale entries whenever `expected_data_version != current_data_version` | `test_data_version_mismatch_invalidates_stale_faq` |
| **Paraphrase Matching & Dedup** | Offline normalized-token Jaccard similarity with duplicate-question suppression | `test_paraphrased_repeated_question_matches`, `test_fee_paraphrase_matches_fee_chunk`, `test_curfew_paraphrase_matches_hostel_chunk` |
| **Low-Confidence / Refusal Exclusion** | Rejects `confidence < 0.70`, missing citations, `UNSUPPORTED_QUERY`, and `Access Denied` rows | `test_unsupported_and_low_confidence_queries_excluded`, `test_missing_citations_and_denied_rows_excluded` |

## 3. Live Pipeline Integration & Verification
- Integrated as a **read-only, non-authoritative** diagnostic lookup on public `DOCUMENT_QUERY` requests in `app/core/orchestrator.py` and surfaced via the `X-FAQ-Revalidated` HTTP header in `app/api/ask.py` (strict JSON contract `{answer, sources, confidence}` unchanged; omitted only on Ollama-offline `DEGRADED_MODE` early fallback).
- Bug fixed: replaced nonexistent `settings.processed_dir` with `Path(settings.chunks_json_path).parent`.
- Covered by `tests/test_v4_faq_knowledge.py` (**22 test cases**, zero external APIs) and live `TestClient` check against an isolated `INSTITUTION_DB_PATH` copy (`poisoned_historical_answer_blocked: true`, `stale_expected_version_count: 0`, `private_query_count: 0`, private query `ACCESS_DENIED`).
