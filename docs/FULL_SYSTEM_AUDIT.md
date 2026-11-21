# AMIPO — Full System & Environment Audit Report

**Date:** 2026-11-05  
**Version:** v1.0.0-rc  
**Commit:** `3bd933d`  
**Evaluation Target:** PS7 — HackWithAMYPO National Hackathon 2026

---

## 1. Executive Summary

This audit establishes the rigorous technical and environmental baseline for the AMIPO (Autonomous Multi-Modal Institutional Placement and Academic Operations Assistant) platform. AMIPO is engineered to operate strictly 100% offline within an 8 GB host RAM envelope without dependencies on external paid APIs or cloud telemetry.

Prior to engineering intervention, an audit of database query intelligence revealed seven critical defects stemming from regex parsing boundaries, inadequate slot filtering, missing multi-condition SQL aggregation, and unparameterized fallback paths. This audit documents the hardware telemetry, database schema views, pipeline architecture, and initial test baseline prior to system repair.

---

## 2. Hardware Telemetry & Runtime Environment

| Subsystem | Verified Hardware & Environment Details | Operational Budget / Limits |
| :--- | :--- | :--- |
| **Operating System** | Windows 11 Enterprise (Build 10.0.26300 AMD64) | Fully offline, isolated |
| **Host CPU** | Intel Core i5-12450HX (8 Physical Cores, 12 Logical Processors) | Multiprocessing capped at 8 workers |
| **Host RAM** | 15.71 GB Physical Total (6.98 GB Available at baseline) | Target Host Budget: **< 8.0 GB Total RAM** |
| **Physical GPU** | NVIDIA GeForce RTX 3050 Laptop GPU (6,144 MiB / 6 GB VRAM) | Dedicated VRAM (Compute Model Default) |
| **GPU Driver / CUDA**| NVIDIA Driver 581.86 / CUDA 13.0 | Compatible with accelerated local inference |
| **Python Environment**| Python 3.10.8 (MSC v.1933 64-bit AMD64) | Isolated virtual environment |
| **PyTorch Runtime** | PyTorch 2.0.1+cpu (CPU Build) | CPU tensor execution for embeddings |
| **Local LLM Daemon** | Ollama Engine (v0.20.5) running on `http://127.0.0.1:11434` | Resident GGUF Quantized Weights |
| **Embedding Model** | `sentence-transformers/all-MiniLM-L6-v2` | Local disk cache (`~/.cache/torch`) |
| **Vector Store** | ChromaDB Persistent SQLite (`data/chroma/chroma.sqlite3`) | Local embedding similarity |
| **Relational DB** | SQLite3 with WAL Mode (`data/database/institutional.db`) | Read-only connection pools |

### Resident Local Models in Ollama:
- `institution-qa:latest` (1.93 GB, Qwen 2.5 3B base, resident institutional prompt)
- `institution-qa-ft:latest` (1.93 GB, Qwen 2.5 3B fine-tuned candidate)
- `qwen2.5:3b` (1.93 GB, Alibaba Qwen Research License)
- `phi3:mini` (2.18 GB, Microsoft Research)
- `gemma3:4b` (3.34 GB, Google Open Model)

---

## 3. Database Schema & Canonical Whitelisted Views

AMIPO executes all structured database queries exclusively through canonical views. Raw table mutations and unconstrained LLM SQL queries are prohibited by design.

### Whitelisted Views:
1. **`v_students`**: Senior student records (`student_id`, `name`, `department`, `semester`, `cgpa`, `email`, `standing_arrears`, `historical_arrears`, `status`). 16 active students across 4 departments (CSE, IT, ECE, MECH).
2. **`v_attendance`**: Course attendance percentages (`student_id`, `course_code`, `attended_classes`, `total_classes`, `attendance_percentage`, `detention_risk`). 48 course attendance records.
3. **`v_grades`**: Course marks and letter grades (`student_id`, `course_code`, `semester`, `grade`, `credits`). 48 recorded course grade records.
4. **`v_companies`**: Campus recruitment drives (`company_id`, `name`, `min_cgpa`, `eligible_departments`, `role`, `package_lpa`). 5 visiting companies.
5. **`v_company_criteria`**: Detailed multi-tier recruitment criteria rules (`company_id`, `company_name`, `role`, `field`, `operator`, `value`, `rule_type`). 18 criteria rules.
6. **`v_admitted_students`**: First-year nominal roll admissions (`student_id`, `student_name`, `department`, `branch`, `admission_number`, `cutoff`, `seat_type`, `community`). 1,096 admitted students across 12 branch programs.
7. **`v_student_skills`**: Technical skill proficiencies (`student_id`, `skill`, `proficiency_level`, `certified`). 42 skill records.
8. **`v_skill_proficiency`**: Cross-tabulated student competencies.
9. **`v_schedules`**: Class timetable sessions (`course_code`, `course_name`, `department`, `day_of_week`, `start_time`, `end_time`, `room_number`, `instructor`). 32 schedule sessions.

---

## 4. Query Engine Pipeline Architecture

```mermaid
flowchart TD
    UserQuery["Incoming User Question (POST /api/v1/ask)"] --> Normalizer["Text Normalizer & Injection Guard"]
    Normalizer --> Router["Rule-Based / Embedding Router (app/core/router.py)"]
    
    Router -->|Entity & Slots Extracted| EntityRegistry["Institutional Entity Registry (app/core/entities.py)"]
    EntityRegistry -->|Resolved / Ambiguous / Not Found| QuerySpec["Structured Intermediate Representation (QuerySpec)"]
    
    QuerySpec --> Classifier{"Intent Classifier"}
    
    Classifier -->|Tabular Fact| SQLCompiler["Deterministic SQL Compiler & Templates (query_templates.py)"]
    Classifier -->|Policy / Text| HybridRAG["BM25 + ChromaDB Hybrid Retriever (retrieval/)"]
    Classifier -->|Policy + DB Fact| HybridOrchestrator["Cross-Referencing Criteria Engine (criteria_engine.py)"]
    Classifier -->|Unsupported| Abstention["Explicit Abstention / Missing Scope Handler"]
    
    SQLCompiler --> DBExec["SQLite Read-Only Canonical Views (institutional.db)"]
    DBExec --> Composer["Deterministic Structured Composer (composer.py)"]
    
    HybridRAG --> GroundingCheck["Grounding Validator & Privacy Sanitizer (validator.py)"]
    GroundingCheck --> Composer
    
    Composer --> CitationEngine["SourceCitation Generator (Primary-Key & Chunk Citing)"]
    CitationEngine --> FinalResponse["API Response (AskResponse with Answer & Citations)"]
```

---

## 5. Security & RBAC Boundary Enforcement

AMIPO implements strict Role-Based Access Control (`UserContext`) at the SQL template and QuerySpec compilation layer:
- **`identified_strict` Mode (Hackathon Evaluation Default)**:
  - Unauthenticated requests (no `user_id`) operate as trusted evaluation callers.
  - Authenticated `student` requests are constrained to accessing solely their own personal records (`student_id` matching user record). Accessing records of peer students raises `AccessDeniedError`.
  - Aggregates (COUNT, AVG, MIN, MAX) over student groups require a minimum group size threshold ($k \ge 3$) to prevent differential privacy inference.
  - Public institutional recruitment data (`v_companies`) and published policies are accessible to all roles.

---

## 6. Initial Test Baseline Prior to Repairs

| Test Suite | Tests Executed | Passed | Failed | Status |
| :--- | :--- | :--- | :--- | :--- |
| `test_sql_templates.py` & `test_database.py` | 17 | 17 | 0 | Baseline Passed |
| `test_security_hardening.py` | 14 | 14 | 0 | Hardening Verified |
| `test_shapes_pandas_oracle.py` | 109 | 75 | 34 | 34 Failures Identified |
| **Critical Defect Reproduction (A–G)** | 7 | 0 | 7 | All 7 Defects Reproduced |

---

## 7. Target Engineering Objectives

1. **Defect Repair**: Eliminate all 7 critical database defects with 100% deterministic accuracy.
2. **Pandas Oracle Equivalence**: Resolve the 34 failures in `test_shapes_pandas_oracle.py` so all 109 shape tests pass.
3. **Multi-Condition SQL Logic**: Implement robust conjunction (`AND`/`OR`) handling across student attributes and attendance.
4. **Privacy Minimization**: Exclude student email addresses and non-essential PII from generated citations.
5. **Confidence Calibration**: Replace false static 0.98 confidence with a multi-factor grounded heuristic.
6. **Memory Footprint**: Maintain total stack RAM usage below 8.0 GB.

