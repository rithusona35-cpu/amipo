# AMYPO PS7 — Competition Presentation & Judges' Q&A Guide

## 1. One-Page Project Summary
- **Project**: **AMYPO PS7** — *Local Institutional Intelligence & Student Database QA System Without Third-Party APIs*.
- **Problem**: Educational institutions store sensitive student academic/admission records alongside evolving policy circulars (PDF/TXT/Excel/CSV). Sending PII or internal policies to cloud LLM APIs violates privacy, fails offline campuses, and invites arithmetic hallucinations.
- **Solution**: A privacy-preserving, offline-capable hybrid QA platform combining **FastAPI**, **Streamlit**, **SQLite** (parameterized read-only SQL templates), **ChromaDB + BM25** (with local `all-MiniLM-L6-v2` embeddings), and a fine-tuned local **Ollama (`institution-qa`)** model on an RTX 3050 6 GB GPU.

## 2. Innovation & Architecture Highlights
- **Semantic Query Router + QuerySpec**: Distinguishes observed student aggregates (`DATABASE_QUERY`), policy thresholds (`DOCUMENT_QUERY`), and policy-vs-record checks (`HYBRID_QUERY`), plus fast OOD short-circuits.
- **Zero-Arithmetic-Hallucination SQL Layer**: All counts, averages, percentages, min/max, and multi-filter cohorts (`imported_nominal_roll` 7,500 rows, `admitted_students` 1,096 rows, `students` 16 rows) are computed deterministically by parameterized SQLite templates — never by the LLM.
- **Evidence Grounding & Policy Freshness**: Validates bracketed chunk citations, numeric grounding, and policy supersession (`POL-ATT-2026-REV` `70%` / `INR 2,000` over `POL-ATT-2024` `75%` / `INR 1,500`).
- **Dynamic Unseen Dataset Intake**: Admin uploads PDF/CSV/Excel (with preview + transaction validation + collision-free `_csv_<fp6>` IDs + automatic cache/BM25/capability refresh) without retraining.

## 3. Judges' 15 Expected Questions & Evidence-Backed Answers
1. **Why is this different from ChatGPT?** ChatGPT requires cloud internet and sends institutional PII off-premise, has no live SQL connection to local SQLite cohorts, and invents ungrounded numbers. AMYPO runs 100% locally (`127.0.0.1`), executes deterministic SQL, and enforces PBAC/RBAC per user role.
2. **Why use a local LLM?** Zero external API cost, zero cloud PII leakage, works air-gapped on campus hardware (`~2.3 GB` GPU VRAM, `0.75 GiB` Python RSS), and pairs with deterministic SQL so a 3B model handles synthesis accurately.
3. **Why combine SQLite and RAG?** Databases answer exact counts/filters (`7,500` nominal roll rows, `8.44` CSE avg CGPA); RAG retrieves unstructured PDFs/circulars (curfew, condonation, exceptions). Hybrid QA fuses both.
4. **How are numerical answers verified?** Structured questions execute parameterized SQLite templates (`query_templates.py`), and `validator.py` verifies every number in LLM answers against retrieved evidence or derived arithmetic.
5. **How is hallucination reduced?** Grounding validation rejects uncited drafts or ungrounded numbers (`no_evidence` abstention), and OOD queries short-circuit before generation. *(Note: Small local LLMs can still show edge-case phrasing errors; we report exact measured rates honestly rather than claiming 0%.)*
6. **How are private student records protected?** Strict `ServiceTokenMiddleware` + PBKDF2-HMAC-SHA256 (`310,000` iter) Bearer JWTs, `ACCESS_MODE=strict`, guest PII blocking (`ACCESS_DENIED`), student own-record isolation, and `ENABLE_ADMIN=false` by default.
7. **Can new datasets be added without retraining?** Yes: admins upload PDF, CSV, or Excel through `/api/v1/admin/*`, updating ChromaDB, BM25, SQLite, entity registry, and dynamic capability catalog live in ~2 seconds.
8. **How are updated policies handled?** Document headers (`Effective Date`, `Version`, `Supersedes`) are parsed into chunk metadata so 2026 amendments rank over superseded 2024 rules while preserving historical comparison queries.
9. **What happens without internet?** AMYPO runs with `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, local `all-MiniLM-L6-v2` weights, and loopback `127.0.0.1:11434` Ollama (`0` external application socket connections verified).
10. **How much RAM and GPU memory are required?** Tested on a 16 GB RAM laptop with RTX 3050 6 GB GPU: Python backend RSS `0.75 GiB`, Ollama GPU VRAM `~2.3 GiB` (well within the 8 GB application budget).
11. **How is confidence calculated?** Heuristic signal combining route type, SQL determinism, retrieval scores, and grounding validation — displayed as evidence confidence, not calibrated probability.
12. **How was accuracy measured?** Independently evaluated across a 300-question benchmark, two 60-question unseen holdouts, 64 deterministic numerical cases, universal PDF/Excel/CSV ingestion tests, and >1,050 automated pytest checks.
13. **What are the current limitations?** Unseen holdout accuracy (`45/60 = 75.0%` on Holdout #2) shows residual edge gaps on unusual phrasing (`companies` sum/mean, `faculty` synonym in timetable), protected `requirements.txt` awaits maintainer approval (`24/25` guard), and legacy video shows pre-V4 banner numbers.
14. **How can the system scale to other institutions?** Swap `data/database/institution.db`, `data/documents/`, `config/aliases.yaml`, and `config/documents.yaml`, then reindex — zero model retraining needed.
15. **Why is this suitable for educational institutions?** Zero per-token API fees, strict student privacy, deterministic grade/headcount accuracy, and offline resilience during campus exams or admissions.
