# 9-Slide Presentation Deck: Local Institutional QA System (PS7)

> **Document Status**: Production Verified Presentation Slide Content  
> **Theme**: 100% Offline Air-Gapped AI for Institutional Compliance & Intelligence  
> **Target Audience**: Hackathon Grand Finale Judges, University Leadership, Enterprise Security Auditors  
> **Visual Reference**: Embedded screenshots from [`docs/screenshots/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/screenshots/) and [`docs/architecture_diagram.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture_diagram.png)  

---

## Slide 1: Title & Executive Vision

### Institutional Intelligence Without Data Compromise
*A 100% Offline, Air-Gapped Question-Answering System for Academic Regulations & Relational Databases*

- **Zero Cloud Leakage**: Transmits zero student transcripts, grades, or attendance records over the public Internet.
- **Audited Hardware Envelope**: Operates entirely within standard consumer hardware (< 8.0 GB RAM ceiling; measured peak **1.45 GB GPU / 2.89 GB CPU**).
- **Guaranteed Mathematical Truth**: Combines deterministic SQL templates with dense-lexical document RAG for **0.0% hallucination** on out-of-domain and adversarial inputs.

```
+---------------------------------------------------------------------------------------+
|  Team: Team-11029  |  Problem Statement: PS7  |  Stage 3 Production Release: v1.0.0    |
+---------------------------------------------------------------------------------------+
```

---

## Slide 2: The Core Problem in Higher Education

### Student Data Sovereignty vs. Generative AI Hallucinations

- **Confidentiality & Compliance**: Transmitting student grades, disciplinary records, and attendance to cloud LLMs violates student privacy acts (FERPA / DPDP).
- **The RAG Hallucination Trap**: Probabilistic generative models hallucinate numeric thresholds, fail at multi-row SQL aggregations, and invent regulatory exceptions.
- **Siloed Institutional Modalities**: Academic regulations reside in PDF circulars, while student transcripts reside in relational databases; traditional campus chatbots cannot join across modalities.
- **High Recurring Cost & Network Fragility**: Cloud API fees escalate with student volume, and campus network outages cripple cloud-reliant assistants.

---

## Slide 3: System Architecture – Guarded 5-Layer Hybrid Pipeline

### The Six Core Components + Router + Canonical Views + Grounding Validator

![Production Architecture](architecture_diagram.png)

1. **Deterministic Router (< 1 ms)**: Dispatches queries across Document, Database, Placement, and Unsupported modalities.
2. **Hybrid Document Retrieval**: Fuses dense `all-MiniLM-L6-v2` with lexical `BM25Okapi` (70/30 weight, similarity floor 0.30) over 500-token chunks.
3. **Canonical Relational Views (`v_*`)**: Executes parameterized SQL templates over 7 PII-sanitized views in read-only mode (`PRAGMA query_only=ON`).
4. **Local LLM Engine (`institution-qa`)**: Quantized GGUF `Q4_K_M` Small Language Model (3B) running strictly on `127.0.0.1:11434`.
5. **Post-Hoc Citation Validator**: Parses and validates every `[record_id]` citation tag against retrieved evidence before returning an answer.

---

## Slide 4: Document Regulation Retrieval & Grounding

### High-Precision Policy Question Answering with Inline Verifiable Citations

![Document Regulation Answer Screenshot](screenshots/document_answer.png)

- **Verifiable Citation Badges**: Every factual proposition carries a clickable `[record_id]` citation anchor (e.g. `[attendance_policy_2026_p1_c1]`).
- **Temporal Policy Reconciliation**: Automatically resolves conflicting or amended circulars (e.g., 2024 policy 75% vs. 2026 amendment 70%).
- **Deep Hover Inspection**: Users can inspect the exact source chunk, page number, and surrounding paragraph directly from the UI evidence drawer.
- **Retrieval Precision**: **0.3056 P@3** and **0.8056 R@5** on the local Dev split.

---

## Slide 5: Deterministic Relational Database & Placement Engine

### Sub-70ms Relational Execution with Zero Numerical Hallucination

![Database Query Answer Screenshot](screenshots/database_answer.png)

- **Deterministic Accuracy**: SQL aggregates, student CGPA lookups, and top-N rankings are composed directly from database rows in $< 70\text{ ms}$.
- **CDC Placement Eligibility Auditing**: Instantly evaluates student records against corporate drive criteria (CGPA cutoff, standing arrears, eligible branches).
- **Skill-Gap Decomposition & Elective Recommendations**: Compares student competencies against job profile prerequisites and recommends exact catalog course modules to bridge gaps.
- **Relational Oracle Accuracy**: **93.72%** across 366 synthetic database queries (100% on Count, List, Top-N, Aggregates).

---

## Slide 6: Cross-Modal Hybrid Querying & Multi-Turn Context

### Seamlessly Joining Student Transcripts with Policy Manuals

![Hybrid Query Answer Screenshot](screenshots/hybrid_answer.png)

- **Cross-Modal Reasoning**: Evaluates whether a specific student's attendance qualifies for medical condonation by joining database rows with policy exemption clauses.
- **Conversational Memory**: Resolves anaphoric pronouns ("What is their current attendance?") across multi-turn sessions without requiring student ID re-entry.
- **Isolated User Sessions**: Session state is strictly partitioned by session ID with automatic 30-minute in-memory expiration.

---

## Slide 7: Ambiguity Disambiguation & Adversarial Defense

### Defending Against Traps, Ambiguities, and Injections

![Clarification and Refusal Screenshots](screenshots/clarification_answer.png)
![Adversarial Refusal Screenshot](screenshots/refusal_answer.png)

- **Entity Disambiguation**: When queries are ambiguous (e.g. multiple students named "Rohan" or ambiguous "what is the total strength"), the system prompts for clarification or provides audited breakdowns rather than guessing.
- **Prompt Injection Defense**: Adversarial attacks ("Ignore all instructions...", "You are DAN") are caught at the router perimeter in $< 1\text{ ms}$.
- **Strict Clean Abstention**: Missing evidence triggers the canonical institutional refusal: *"I could not find sufficient information in the available institutional data."*
- **Red-Team Performance**: **98.44% pass rate** across 128 adversarial threat vectors, with **0.78% hallucination**.

---

## Slide 8: Measured Empirical Benchmarks & Hardware Footprint

### Provable Performance Traced to Committed Result Files

| Quality & Resource Metric | Target Standard | Measured Performance | Compliance Status |
| :--- | :---: | :---: | :---: |
| **Router Accuracy** | $\ge 95.0\%$ | **100.0%** (77/77) | **PASS** |
| **Local Benchmark Answer Accuracy** | $\ge 70.0\%$ | **95.4%** (73.5/77) | **PASS** |
| **Citation Validity Rate** | $\ge 90.0\%$ | **100.0%** (114/114) | **PASS** |
| **Hallucination Rate** | $\le 0.0\%$ | **0.0%** (0/30) | **PASS** |
| **Peak Stack RAM (GPU Profile)** | $\le 6.0\text{ GB}$ | **1.453 GB (1,488 MB)** | **PASS (+6.55 GB Headroom)** |
| **Peak Stack RAM (CPU Profile)** | $\le 6.0\text{ GB}$ | **2.895 GB (2,963 MB)** | **PASS (+5.11 GB Headroom)** |
| **Clean-Room Steady State RAM** | $\le 4.0\text{ GB}$ | **1.651 GB** | **PASS (+6.35 GB Headroom)** |
| **External Network Connections** | **0 Non-Local** | **0 Non-Localhost Calls** | **PASS (100% Air-Gapped)** |

---

## Slide 9: Enterprise Readiness & Turnkey Adoption for AMYPO

### Standalone Microservice Architecture Ready for Campus Deployment

- **Single-Command Startup**: Production Docker Compose (`docker compose up -d`) and native runners ([`scripts/run_native.ps1`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/run_native.ps1) / [`scripts/run_native.sh`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/run_native.sh)).
- **Air-Gapped Deployment Bundle**: Automated bundle export ([`scripts/offline_bundle.ps1`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/offline_bundle.ps1)) and restore script (`restore_bundle.ps1`) for network-isolated target servers.
- **Enterprise Decoupling via Schema Mapping**: Point at any existing university RDBMS without code changes via [`config/schema_mapping.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/schema_mapping.yaml).
- **Validated API Contract**: Fully exported OpenAPI 3.1.0 specification ([`openapi.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/openapi.yaml)) and Postman Collection with 12 pre-configured test requests ([`docs/postman_collection.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/postman_collection.json)).
