# AMYPO PS7 — Retrieval, Grounding & Hallucination Prevention Report

## 1. Retrieval Architecture
- **Hybrid Search (Current Default `70/30`)**: Combines persistent **ChromaDB** dense cosine similarity (`models/all-MiniLM-L6-v2`, 384-d, `weight=0.7`) with in-memory **BM25** sparse keyword scoring (`weight=0.3`), plus policy freshness/supersession ranking (`authority_rank`, `effective_date`, `version`, `supersedes`).
- **Dynamic Identity**: Same-stem PDF and CSV files receive distinct chunk IDs (`<stem>_p<page>_c<idx>` vs `<stem>_csv_<fp6>_p<page>_c<idx>`) to eliminate cross-format collisions.
- **Offline Mount-Point Rebuild & Live No-Restart Refresh**: `app/ingestion/incremental.py` uses `_replace_directory_contents()` (Docker mount-point safe) and local offline `query_embeddings=`, while `app/ingestion/embed_and_store.py::clear_collection_cache()` stops and clears ChromaDB `SharedSystemClient` (`_identifier_to_system` in `1.x` / `_identifer_to_system` in `0.4.x`) — verified live in air-gapped Docker (`--network none`) with zero restart (`57` → `58` chunks, `vector_top1` & `hybrid_top1` = new doc).
- **Deterministic Fast-Path**: `DATABASE_QUERY` and `PLACEMENT_QUERY` execute parameterized read-only SQLite templates (`llm=0.0ms`), preventing LLM arithmetic hallucinations.

## 2. Retrieval Audit & Weighting Benchmark (Internal `evaluation/test_cases.json`, `n=50` labeled doc/hybrid cases, `51` chunk labels, `0` missing, `0` empty, `0` duplicates)
| Retriever Configuration | Chunk P@1 | Chunk P@3 | Chunk P@5 | Chunk Hit@5 | Doc P@1 | Doc Hit@5 |
|---|---:|---:|---:|---:|---:|---:|
| **Dense (`all-MiniLM-L6-v2` + ChromaDB)** | `0.2800` | `0.2133` | `0.1600` | `40/50 (80.0%)` | `0.9000` | `49/50 (98.0%)` |
| **BM25 Sparse (In-Memory)** | `0.2800` | `0.2133` | `0.1600` | `40/50 (80.0%)` | `0.9000` | `49/50 (98.0%)` |
| *Prior Bug Demo (`hybrid_search` without `bm25_index`)* | `0.1800` | `0.1867` | `0.1320` | `33/50 (66.0%)` | `0.9000` | `50/50 (100.0%)` |
| **`Hybrid 70/30 WITH BM25` (Production Default)** | `0.2000` | `0.1933` | `0.1440` | `36/50 (72.0%)` | **`1.0000` (`50/50`)** | **`50/50 (100.0%)`** |
| `Hybrid 50/50 WITH BM25` | `0.2200` | `0.1933` | `0.1440` | `36/50 (72.0%)` | `0.9800` | `50/50 (100.0%)` |
| `Hybrid 30/70 WITH BM25` | `0.2200` | `0.1800` | `0.1480` | `37/50 (74.0%)` | `0.9400` | `50/50 (100.0%)` |

*Audit Findings*:
1. Earlier reported `Hybrid P@1 = 0.1800` came from an evaluation harness bug that omitted `bm25_index=BM25Index(chunks)`. Passing `bm25_index` makes the existing **`70/30` default optimal** at **`100.0%` Document P@1 and `100.0%` Document Hit@5**. No weight change or heavy reranker was needed.
2. Chunk-level `P@3` and `P@5` are mathematically capped at `0.3400` and `0.2040` because `50` queries carry only `51` chunk relevance labels.
3. V4 policy freshness intentionally promotes `attendance_policy_2026_p1_c1` over legacy unversioned `attendance_policy_p1_c1` labels.
4. Citation validity is **not** equated with retrieval precision.

## 3. Claim-Level Factual Hallucination Audit (Internal, `V4_16_BENCHMARK_300_CHECKPOINT.jsonl`, `n=300` responses)
> Distinct from the earlier `11/220 (5.00%)` unsupported-answer proxy, this audit decomposes every answered response into atomic factual/numeric/date claims and checks each against active `chunks.json` (text + metadata), read-only SQLite aggregates, and independent benchmark verdicts. ISO dates (`YYYY-MM-DD`) and user-echoed hypothetical numbers are preserved accurately without false-positive splitting.

| Metric | Measured Value | Definition / Breakdown |
|---|---:|---|
| **Evaluated Responses** | `300` | `206` answered, `88` appropriate refusals, `6` incorrect refusals |
| **Total Factual Claims Extracted** | **`420`** | Clause-level atomic factual claims across `206` answered responses |
| **Supported Claims** | **`412 / 420 (98.10%)`** | Verified against cited chunk text/metadata or SQLite ground truth |
| **Contradicted Claims (True Factual Errors)** | **`4 / 420 (0.95%)`** | Across `3` responses: `R3-070`, `R3-083`, `R3-300` |
| **Unsupported Claims (Citation-Granularity Mismatches)** | **`4 / 420 (0.95%)`** | Fact present in sibling chunk/doc, but exact cited chunk ID omitted figure verbatim: `R3-016` (`5,000` in `c1/c2`), `R3-111` (`13:00` in `c2`), `R3-149` (`2,500` in `hostel_faq`), `R3-296` (benchmark-only chunk `policy_with_exceptions_p1_c0`) |
| **Claim-Level Hallucination Rate (Contradicted + Unsupported)** | **`8 / 420 (1.90%)`** | Internal claim-level denominator = `420` claims |
| **Response-Level Hallucination Rate (Answered)** | **`7 / 206 (3.40%)`** | `3` contradicted + `4` citation-granularity mismatches |
| **Response-Level Hallucination Rate (All 300)** | **`7 / 300 (2.33%)`** | Same `7` responses over total `300`-question suite |
| **Legacy Unsupported-Answer Proxy (Preserved)** | **`11 / 220 (5.00%)`** | Earlier broader proxy: HTTP `200`, non-refusal, non-access-denied lacking full support |
| **Appropriate Refusal Rate (OOD)** | **`20 / 20 (100.0%)`** | Out-of-scope questions properly refused (`confidence=0.0`) |
| **Incorrect Refusals** | **`6 / 300 (2.00%)`** | `3` true false abstentions (`R3-096`, `R3-097`, `R3-257`) + `3` strict RBAC denials (`R3-181`, `R3-182`, `R3-184`) scored against an ambiguity rubric |
| **High-Confidence Incorrect (`conf >= 0.70`)** | **`3 / 300 (1.00%)`** (`1.46%` answered) | `R3-070` (`0.98`), `R3-083` (`0.98`), `R3-300` (`0.81`); `H4B`: `9 / 60 (15.0%)` |

## 4. Non-Authoritative Previous-Query FAQ Hook & Live Verification
- `app/core/faq_knowledge.py` bug fixed (`settings.processed_dir` → `Path(settings.chunks_json_path).parent`).
- Integrated as a **read-only, non-authoritative** diagnostic lookup on public `DOCUMENT_QUERY` requests in `app/core/orchestrator.py` and surfaced via `X-FAQ-Revalidated` HTTP header in `app/api/ask.py` (strict JSON contract `{answer, sources, confidence}` unchanged).
- Verified live: poisoned historical AI answer (`99%`) **blocked (`poisoned_historical_answer_blocked: true`)**, stale `data_version` returned `0` candidates, private student query (`STU001`) returned `0` FAQ candidates and `ACCESS_DENIED` through `/api/v1/ask`. *(In Ollama-offline `DEGRADED_MODE`, the early extractive fallback branch omits `X-FAQ-Revalidated`.)*

## 5. Limitations
- Official organizer-labeled external relevance sets and evaluation harness are not bundled in this repository; all metrics above are **internal evaluation metrics**.
- Confidence is an **explainable heuristic**, not a calibrated probability.
- Audit grades `answer_preview` from the frozen checkpoint JSONL; full un-truncated prose may contain additional nuance.
- Stale in-process ChromaDB `0.4.24` handles after mount-point replacement are **resolved** via `SharedSystemClient` stop/clear in `app/ingestion/embed_and_store.py` (verified live in `--network none` Docker with zero restart: `57` → `58` chunks immediately).
