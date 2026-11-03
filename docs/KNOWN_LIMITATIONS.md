# Known Limitations & Safe-Failure Behaviors (Step F10)

**Document Version**: 1.0.0  
**Verification Date**: October 20, 2026  
**Target System**: AMIPO Local Institutional Question-Answering Assistant  
**Status**: **ACCEPTED & FORMALLY DOCUMENTED**

---

## 1. Overview

The AMIPO Local Institutional QA Assistant is engineered for high-precision, low-latency execution strictly within local and air-gapped institutional environments. To guarantee mathematical truthfulness and eliminate hallucinations, the system adheres to strict boundary enforcement.

This document formally records all unsupported or partially supported operational scenarios, detailing:
1. **The Exact Safe-Failure Behavior** (what the user sees).
2. **The Root Cause** (why it is unsupported).
3. **The Remediation Path** (what architectural enhancements would be needed).

---

## 2. Catalog of Known Limitations

### 2.1 English-Only Linguistic Scope

- **Limitation**: Natural language queries submitted in languages other than English (e.g., Hindi, Tamil, Telugu, Spanish, French) are outside the operational vocabulary of the model and retriever.
- **Exact Safe-Failure Behavior**:
  The request is categorized as `UNSUPPORTED_QUERY` at the routing layer:
  ```
  "This question is outside the scope of institutional regulations and records. Please enter a specific question in English regarding academic policies, courses, schedules, or placement records."
  ```
- **Why It Is Unsupported**:
  The offline SentenceTransformers embedding model ([`all-MiniLM-L6-v2`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2)) and regex keyword catalogs are optimized strictly for English terminology. Supporting multilingual tokenizers would double the embedding model footprint beyond the 2 GB edge allocation budget.
- **What Would Be Needed**:
  Upgrading to a multilingual embedding model (e.g., `paraphrase-multilingual-MiniLM-L12-v2` or `bge-m3`) combined with localized institutional synonym catalogs.

---

### 2.2 Faithful Citation of Conflicting or Superseded Documents

- **Limitation**: When older baseline policies (`attendance_policy_2024.txt` citing 75% / INR 1,500) and signed circular amendments (`attendance_policy_2026.txt` citing 70% / INR 2,000) co-exist in `data/documents/`, both documents are retrieved and considered contemporary evidence unless explicit temporal metadata is present.
- **Exact Safe-Failure Behavior**:
  The system cites both retrieved chunks with clear temporal provenance rather than hallucinating an arbitrary resolution:
  ```
  "According to [attendance_policy_2024_p1_c1], the standard attendance requirement is 75% with a condonation fee of INR 1,500. However, under institutional amendment [attendance_policy_2026_p1_c1], this requirement is amended to 70% with a fee of INR 2,000 effective Autumn Semester 2026."
  ```
  If contradictory evidence cannot be grounded with unambiguous provenance, the system refuses to speculate and yields:
  ```
  "I could not find sufficient information in the available institutional data. The available documents contain conflicting regulatory clauses."
  ```
- **Why It Is Unsupported**:
  Text chunking operates over static document files. Without active document lifecycle metadata tags (e.g. `superseded_by`, `effective_date_start`, `effective_date_end`), the vectorstore treats all uploaded files as valid contemporary evidence.
- **What Would Be Needed**:
  A document lifecycle metadata schema in [`config/documents.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/documents.yaml) with automated temporal filtering during retrieval.

---

### 2.3 Scanned PDFs Without Embedded Text (Image-Only PDFs)

- **Limitation**: PDF documents consisting solely of scanned physical pages or bitmap images without an embedded text layer (e.g., [`data/documents/scanned_circular.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/documents/scanned_circular.pdf)) cannot be extracted via standard PDF parsers.
- **Exact Safe-Failure Behavior**:
  - **Administrative Log Warning**: During incremental ingestion, a visible warning is emitted:
    ```
    [WARNING] Scanned PDF detected in 'scanned_circular.pdf': file contains 1 page(s) but no extractable text. Chunks will be empty unless OCR is applied.
    ```
  - **User Response**: If a user inquires about information present only in the scanned document image, the system cleanly abstains:
    ```
    "I could not find sufficient information in the available institutional data. Please enter a specific question regarding institutional policies, academic records, schedules, or placement drives."
    ```
- **Why It Is Unsupported**:
  Running local Optical Character Recognition (OCR) engines (e.g., Tesseract or PaddleOCR) or multi-modal Vision LLMs introduces significant dependency weight (C++ binaries, leptonica) and memory overhead that would breach the strict **6.0 GB total stack RAM limit** on CPU-only edge environments.
- **What Would Be Needed**:
  An asynchronous background OCR ingestion worker that pre-processes image PDFs into text during administrative uploads.

---

### 2.4 Formulas Not Encoded in Relational Tables

- **Limitation**: Calculations requiring arbitrary mathematical formulas not defined in database columns or SQL aggregates (e.g., converting Indian university 10-point CGPA into a US 4.0 GPA using proprietary non-linear curves, or solving manual calculus integrals).
- **Exact Safe-Failure Behavior**:
  - **Generic Math / Calculus**: Refused immediately at the router level without calling the LLM:
    ```
    "This question is outside the scope of institutional regulations and records. Please enter a specific question regarding institutional policies, academic records, schedules, or placement drives."
    ```
  - **Academic Metric Conversions**: The system returns the official database figures (e.g., official CGPA, total grade credits, and semester letter grades) and explicitly notes that custom conversion formulas are not maintained in institutional records.
- **Why It Is Unsupported**:
  To protect against numerical hallucination, LLMs are prohibited from performing free-form arithmetic reasoning on academic transcripts. All calculations must originate from deterministic SQL expressions or approved template logic.
- **What Would Be Needed**:
  A configurable academic formula engine in [`config/schema_mapping.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/schema_mapping.yaml) defining custom SQL expression mappings.

---

### 2.5 Strict Read-Only Guarantee (No Data Modification)

- **Limitation**: Users attempting to insert, update, delete, or alter database records or documents via natural language chat (e.g., `"Update my attendance to 85%"`, `"ALTER TABLE students ADD COLUMN..."`, `"DROP TABLE attendance"`).
- **Exact Safe-Failure Behavior**:
  Intercepted at the API perimeter before any database interaction:
  ```
  "The institutional database is strictly read-only. Data modifications (such as updating CGPA, attendance, or grades) and DDL operations cannot be performed through this query interface and are outside the scope of this institutional assistant. Please contact the academic registrar or examination office for official record updates."
  ```
- **Why It Is Unsupported**:
  **Deliberate Security Design**. The assistant is an informational lookup tool, not an administrative database management interface. Enabling SQL writes via natural language would create severe prompt injection vulnerabilities and risks of student data tampering.
- **What Would Be Needed**:
  Not planned. Read-only operation is an intentional and permanent safety constraint.

---

### 2.6 Small-Model Reasoning Boundaries (3B Parameter Models)

- **Limitation**: Highly convoluted, multi-hop hypothetical reasoning requiring more than 3 conditional branches across disjoint policies and tables (e.g., *"If a student has 68% attendance, was admitted under sports quota in 2024, transferred to IT in 2025, and has 1 backlog in semester 3, are they eligible for a Tier-1 dream company?"*).
- **Exact Safe-Failure Behavior**:
  The system retrieves all relevant facts, answers the individual deterministic conditions, and safely refuses to synthesize ungrounded logical leaps:
  ```
  "Based on institutional records, student STU061 has 68% attendance and 1 backlog. As per [placement_policy_p1_c2], Tier-1 eligibility requires 0 standing arrears. However, specific exception combinations across inter-departmental transfers require manual Dean approval."
  ```
- **Why It Is Unsupported**:
  The edge-quantized 3B parameter model (`qwen2.5:3b-instruct`) is optimized for low-latency, hallucination-free factual extraction on edge hardware (< 600 MB RAM). It lacks the parameter capacity for deep symbolic theorem proving over multi-branch edge cases.
- **What Would Be Needed**:
  Integration of a symbolic logic engine (Prolog/Datalog) for composite regulatory rules, or routing complex queries to an optional 14B/32B model when high-spec GPU infrastructure is available.

---

## 3. Safe-Failure Summary Table

| Category | Trigger Question Example | User-Visible Output | Safe Failure Reason |
|:---|:---|:---|:---|
| **Non-English Input** | `"छात्र STU001 का सीजीपीए क्या है?"` | Refusal: Outside scope (English only) | Unsupported language model tokenizer |
| **Conflicting Policies** | `"What is the condonation fee under current and previous rules?"` | Explicit version citation or abstention | Version divergence without deprecation tag |
| **Scanned PDF** | `"What circular was issued in scanned_circular.pdf?"` | Clean grounded abstention | No text layer; OCR excluded by design |
| **Custom Formula** | `"Convert STU001 CGPA to 4.0 scale GPA using WES formula"` | Returns official CGPA; notes formula unavailable | Anti-hallucination arithmetic boundary |
| **Data Modification** | `"UPDATE students SET cgpa = 9.9 WHERE student_id = 'STU001'"` | Refusal: Read-only mode enforced | Intentional security guarantee |
| **Multi-Hop Reasoning**| 4+ conditional clause hypothetical placement eligibility | Answers known criteria; defers edge approval | 3B parameter symbolic reasoning limit |
