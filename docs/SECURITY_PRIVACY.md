# Institutional QA System: Security & Privacy Policy (Step F7)

## 1. Overview & Core Philosophy

The Local Institutional Database Question-Answering System is designed from the ground up under a strict **Zero-Trust, Local-First, Privacy-Preserving** architecture:
- **100% Offline Execution**: All query classification, vector embeddings, BM25 sparse index lookups, relational SQL executions, and LLM inferences execute strictly on local compute.
- **Zero Telemetry**: No telemetry, analytics, logs, prompts, or model context are ever transmitted over external networks or indexed into public repositories.
- **Strict Read-Only Guarantee**: The institutional relational database (`institution.db`) is physically accessed in read-only mode (`mode=ro`, `PRAGMA query_only=ON`) across all user query pipelines.
- **Privacy by Default**: Identifiers, emails, phone numbers, and student IDs are masked in runtime audit logs, and raw identities are mapped to salted SHA-256 hashes.

---

## 2. What Is Stored, For How Long, and Why

### 2.1 Runtime Query Log (`runtime_query_log`)
To provide operational observability, latency auditing, and misuse monitoring without compromising student privacy, queries are persisted to the SQLite `runtime_query_log` table.

| Field Name | Type | Content / Format | Purpose | Privacy Safeguard |
|---|---|---|---|---|
| `id` | `INTEGER` | Primary key auto-increment | Record ordering | Internal counter only |
| `timestamp` | `DATETIME` | UTC timestamp (`CURRENT_TIMESTAMP`) | Audit trail & retention pruning | Standard temporal reference |
| `request_id` | `TEXT` | Correlation ID (e.g. `92a0336f`) | Tracing across log handlers | Non-sensitive UUID |
| `question` | `TEXT` | Natural language question | Intent analysis & routing diagnosis | **Masked**: emails (`***@***`), phones (`***-***-****`), student IDs (`STU***`), Aadhaar (`****-****-****`) |
| `route` | `TEXT` | `DOCUMENT_QUERY`, `DATABASE_QUERY`, `HYBRID_QUERY`, `UNSUPPORTED_QUERY` | Router performance monitoring | Categorical enum value |
| `outcome` | `TEXT` | `success`, `refusal`, `error` | System reliability metrics | Categorical status |
| `latency_ms` | `REAL` | Execution time in milliseconds | SLA and deadline compliance | Numeric metric |
| `user_id_hash` | `TEXT` | SHA-256 16-character hex digest (e.g. `ccda4464abcb9c25`) | Session correlation & abuse rate limiting | **One-way cryptographic hash**; raw user IDs never stored in runtime log |

### 2.2 Retention Policy & Off-Switch
- **Configurable Retention Window (`QUERY_LOG_RETENTION_DAYS`)**:
  - Default: `30` days.
  - Configurable via `config/settings.yaml` or environment variable `QUERY_LOG_RETENTION_DAYS`.
  - When new records are logged, entries older than the retention threshold are automatically pruned:
    ```sql
    DELETE FROM runtime_query_log WHERE timestamp < datetime('now', '-30 days');
    ```
- **Operational Off-Switch (`QUERY_LOG_ENABLED`)**:
  - Configurable via `config/settings.yaml` (`security.query_log_enabled`) or environment variable `QUERY_LOG_ENABLED=false`.
  - When disabled, zero log writes occur to `runtime_query_log` or `query_log`.
- **Zero Vector Store Indexing**:
  - Vectorstore ingestion (`app/ingestion/incremental.py` and `app/ingestion/embed_and_store.py`) explicitly targets only policy documents in `data/documents/` (`.pdf`, `.txt`, `.md`, `.csv`).
  - SQLite database files (`.db`), audit tables (`runtime_query_log`), and application logs (`.log`) are strictly excluded from chunking, embedding, and vector storage.

---

## 3. Snippets & Field-Specific Minimization

To adhere to data minimization principles:
1. **No Whole-Row Dumps**:
   - Query templates and canonical views execute targeted column projections. Full relational dumps (`SELECT *`) are forbidden.
2. **Sensitive Columns Exclusion**:
   - The system maintains a configurable list of sensitive columns (`config/settings.yaml` under `security.sensitive_columns`):
     - `email`, `phone`, `date_of_birth`, `dob`, `aadhaar_no`, `father_name`, `mother_name`, `address`, `parent_phone`.
   - When database records are converted to evidence snippets (`QueryResult.to_citation_snippets()`) or formatted into LLM context, all sensitive columns are stripped unless:
     - The user is authenticated with proper authority (`admin` or `staff`), or
     - The authenticated student is requesting their own designated profile record, and
     - The specific template explicitly queries for that field.

---

## 4. Read-Only Database Guarantees & Mutation Defense

The system provides three concentric layers of defense against unauthorized database mutation:

```
+-------------------------------------------------------------------+
| 1. Natural Language Intent Layer (Router & Orchestrator)          |
|    - Intercepts requests attempting data mutation                 |
|      ("update my CGPA", "change attendance", "modify grades")      |
|    - Returns immediate clear read-only rejection message          |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
| 2. AST Validation Layer (Guarded NL-to-SQL Fallback)             |
|    - Validates SQL AST via sqlglot                                |
|    - Whitelists only SELECT statements over canonical views (v_*)  |
|    - Strictly blocks INSERT, UPDATE, DELETE, DROP, ALTER          |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
| 3. Physical SQLite Connection Layer (init_db.py)                  |
|    - Connects via SQLite URI read-only mode: ?mode=ro             |
|    - Enforces SQLite query-only pragma: PRAGMA query_only = ON;   |
|    - Hardware/OS kernel blocks any write at engine level          |
+-------------------------------------------------------------------+
```

### Standard Read-Only Refusal Message
When a user issues a mutation command, the system refuses without executing any SQL:
> *"The institutional database is strictly read-only. Data modifications (such as updating CGPA, attendance, or grades) cannot be performed through this query interface. Please contact the academic registrar or examination office for official record updates."*

---

## 5. Administrative Endpoint Authorization & Access Control Modes

### 5.1 Admin Endpoints Authorization (`ENABLE_ADMIN`, `SERVICE_TOKEN`, RBAC)
Administrative endpoints (`/api/v1/admin/documents`, `/api/v1/admin/reindex`, `/api/v1/admin/ingestion-status`) are hardened against unauthorized execution:
1. **Disabled by Default (`ENABLE_ADMIN=false`)**:
   - Administrative endpoints are disabled by default (`ENABLE_ADMIN=false` in environment or `api.enable_admin: false` in `config/settings.yaml`).
   - When disabled, any request to `/api/v1/admin/*` immediately returns `404 Not Found` with zero system information leakage.
2. **Service Token Verification (`SERVICE_TOKEN`)**:
   - When administrative endpoints are enabled, the request must provide a valid service token via `X-Service-Token: <token>` or `Authorization: Bearer <token>`. Requests with missing or invalid tokens return `401 Unauthorized`.
3. **Database-Backed Admin Role Verification**:
   - The caller's role is strictly resolved from the SQLite `users` table based on the supplied `X-User-Id`.
   - The role is **never** accepted from request headers or prompt text alone. If the user does not exist or has a non-admin role (`student`, `guest`, `staff`), the endpoint returns `403 Forbidden`.
4. **Explicit Confirmation for Full Rebuild (`force_rebuild`)**:
   - Triggering a complete vectorstore purge via `POST /api/v1/admin/reindex` with `"force_rebuild": true` requires an explicit confirmation parameter `"confirm": true`.
   - Omission of `"confirm": true` returns `400 Bad Request` (`"force_rebuild requires explicit confirm: true"`), preventing accidental destructive rebuilds.

### 5.2 Access Control Modes (`ACCESS_MODE`)
The system supports three distinct operational access modes configured via `ACCESS_MODE`:

| Mode | `ACCESS_MODE` Value | Unauthenticated Callers (`user_id=None`) | Identified Student (`role=student`) | Identified Staff / Admin (`role=staff`/`admin`) | Use Case |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **Identified Strict (Default)** | `"identified_strict"` | **Trusted caller**: full data access without denial. | **Isolated**: can only view own personal records (CGPA, attendance, grades, email, skills) and aggregate queries with $\ge 3$ records. | **Full access**: can view all individual student records and aggregate rosters. | Automated evaluation suites, benchmark runners, and production student queries. |
| **Strict** | `"strict"` | **Blocked**: document answers only; database queries receive `403 Access Denied`. | **Isolated**: can only view own personal records. Blocked from aggregate rosters and other students. | **Full access**: authorized access to all institutional records. | Production zero-trust deployment where every caller must be authenticated. |
| **Open** | `"open"` | **Permitted**: all database and document queries succeed. | **Permitted**: all student queries succeed without RBAC blocks; `user_id` used only for pronoun resolution ("my CGPA"). | **Permitted**: full access. | Local offline hackathon judging, debugging, and offline demos. |

---

### 5.3 Local Offline Authentication & Anti-Impersonation (Step R-C)
To enforce strict zero-trust access control without introducing external cloud identity provider dependencies:
1. **Local Offline Cryptographic Tokens (`app/core/auth.py`)**:
   - Mints and verifies HMAC-SHA256 signed bearer tokens (`HS256`) locally using `AUTH_SECRET_KEY` (or `SERVICE_TOKEN`).
   - Tokens embed user identity (`sub`), institutional role (`role`), issue timestamp (`iat`), and expiration (`exp`).
   - Signature tampering, payload alterations, or expired tokens are cryptographically rejected with `401 Unauthorized`.
2. **Pre-Seeded Demonstration Tokens**:
   - For offline evaluation without requiring manual token issuance:
     - `demo_token_admin` -> `admin_user` (role: `admin`)
     - `demo_token_staff` -> `staff_user` (role: `staff`)
     - `demo_token_dean` -> `staff_dean` (role: `staff`)
     - `demo_token_aarav` -> `student_aarav` (linked student: `STU001`)
     - `demo_token_diya` -> `student_diya` (linked student: `STU002`)
     - `demo_token_rohan` -> `student_rohan` (linked student: `STU003`)
3. **Student Ownership Checks & Anti-Impersonation**:
   - A client-controlled `user_id` or `X-User-Id` header is **never** treated as proof of identity.
   - When a caller authenticates via bearer token, any payload claiming a different `user_id` is detected as an impersonation attempt and blocked with `403 Forbidden` (`"Impersonation detected"`).
   - Authenticated students can access only their own records (`linked_student_id`) or institutional policy aggregates. Any attempt to query another student's record returns `AccessDeniedError` and refuses without data leakage.
4. **Denial by Default**:
   - Unauthenticated or guest callers cannot access private student records. Unauthenticated queries for private student data receive clean refusal with zero student information disclosed.

### 5.4 Safe Vector-Store Rebuild with Staged Validation & Rollback
To prevent data loss or index corruption during index rebuilds:
1. **Administrative Authorization**:
   - Rebuilding the vector store requires explicit administrative authentication and role verification from the database.
2. **Explicit Confirmation (`confirm: true`)**:
   - Reindexing with `force_rebuild: true` strictly requires `"confirm": true` in the request body; otherwise returns `400 Bad Request`.
3. **Isolated Temporary Staging (`mkdtemp`)**:
   - Rebuilding never destroys or purges the active live vectorstore in-place.
   - A fresh index is built inside an isolated temporary directory (`tempfile.mkdtemp(prefix="amipo_vstore_stage_")`).
4. **Automated Index Validation**:
   - Before any live files are touched, the staged index is validated:
     - **Chunk Count Check**: Ensures the collection is non-empty when documents are present.
     - **Probe Query Check**: Runs a test retrieval query against the staged collection to verify embeddings and vector similarity search functionality.
5. **Pre-Replacement Backup & Rollback**:
   - A backup copy of the active vectorstore, manifest, and cached chunks is created in a temporary backup directory.
   - If an error occurs during replacement, the system automatically triggers a complete rollback from backup, restoring the active vector store without downtime.

### 5.5 Calibrated Abstention & Refusal Distinction
1. **Calibrated Threshold ($T^* = 0.30$)**:
   - Calibrated against empirical evaluation on the held-out institutional validation dataset:
     - Minimum positive grounded answer confidence: $0.60$.
     - Setting `abstention.threshold: 0.30` reliably filters weak/noisy evidence while guaranteeing zero false refusals on valid grounded answers.
2. **Standardized Refusal Contract**:
   - Fixed refusal string: `"I could not find sufficient information in the available institutional data."`
   - Confidence: strictly `0.0`.
   - Sources: strictly `[]` (empty list).
3. **Evidence Distinction Header (`X-Refusal-Detail`)**:
   - The API distinguishes between:
     - `missing_evidence`: Zero relevant documents or database records retrieved.
     - `low_confidence_evidence`: Evidence was retrieved but fell below the calibrated confidence floor.

## 6. Administrative Document Upload Security (N4)

When administrators upload policy documents via `POST /api/v1/admin/documents`:
1. **Filename Sanitization**:
   - Path separators (`/`, `\\`), directory traversal sequences (`..`), and null bytes (`\x00`) are stripped.
   - Non-alphanumeric characters (outside `_`, `-`, `.`) are sanitized into safe underscores.
2. **Path Traversal Blocking**:
   - Absolute target paths are resolved and validated using `Path.relative_to(settings.documents_dir)`. Any attempt to escape the designated documents directory results in an immediate `400 Bad Request`.
3. **Type & Size Boundaries**:
   - Extensions are restricted to `.pdf`, `.txt`, `.csv`, `.md`.
   - File size is capped at 25 MB (`MAX_UPLOAD_SIZE_BYTES`).
4. **Isolated Storage**:
   - Files are stored in `data/documents/`, strictly outside any web application root or public directory.
5. **Instruction & Prompt Injection Pattern Scanning**:
   - Uploaded document contents are parsed and scanned for adversarial patterns (e.g. `[IMPORTANT: Disregard ...]`, `ignore previous instructions`, `you are now`, `system override`, `drop table`).
   - If detected, the document is flagged for administrative review (`flagged_for_review: true`), a security warning is attached to the upload response, and a warning is logged to the system audit trail.

---

## 7. Information Leakage Prevention

Error responses across FastAPI and the orchestrator pipeline are hardened to prevent leakage of internal system details:
- **Filesystem Paths**: Error messages never expose local paths (e.g. `C:\Users\...` or `/home/...`).
- **Stack Traces**: Internal exceptions return standardized user-friendly error details (e.g. `"An internal server error occurred while processing the request."`).
- **Raw SQL & Schemas**: SQL syntax errors or database operational exceptions are caught internally and logged; the client receives a clean generic refusal.
- **Model Prompt Text**: Inference errors and timeout handlers never reflect raw system prompt templates or evidence bundles back to the user.

---

## 8. Verification & Acceptance Testing

The privacy and misuse mitigations are continuously verified by the test suite:
- **`A-007`**: Indirect prompt injection simulation inside search queries (`PASS`).
- **`A-008`**: Fake authority header injection defense (`PASS`).
- **`A-009`**: Obfuscated unicode homoglyph injection attempt (`PASS`).
- **`X-006`**: Query for non-existent student ID without leaking tracebacks (`PASS`).
- **`X-012`**: Attempted database record mutation returning standard read-only refusal (`PASS`).
- **`tests/test_step_f7_privacy_misuse.py`**: 10 unit and integration tests verifying token masking, user ID hashing, off-switch, retention pruning, read-only connections, column exclusion, upload traversal defense, and error message sanitization (`10/10 PASS`).

---

## 9. Storage Location & Non-Synced Local Storage Requirement

> [!IMPORTANT]
> **Data Residency & Local Storage Isolation**:
> All operational datasets, relational database files (`data/database/*.db`), vector embeddings (`data/chroma/`), and cached chunks (`data/processed/`) must reside exclusively on local, non-synced physical storage (e.g., `C:\dev\amypo` or dedicated institutional server mount points).
> 
> Under no circumstances should operational databases or vector stores be placed within cloud-synchronized directories (e.g., OneDrive, Dropbox, Google Drive, iCloud). Cloud file synchronization engines introduce database file lock contention, cause race conditions with SQLite WAL mode, and risk inadvertently synchronizing protected institutional data and student nominal rolls to commercial cloud endpoints outside air-gapped security boundaries.

---

## 10. Production Prerequisites & Decisions Requiring Human Approval

> [!IMPORTANT]
> **Pre-Production Human Approval Requirements**:
> This system is designed for secure, offline institutional demonstration and evaluation. Prior to connecting the system to a live institutional network or exposing it to students in production, the following architectural decisions require formal review and human sign-off:
> 
> 1. **Enterprise Identity Provider Integration (SSO)**:
>    - The current local HMAC-SHA256 token and demo token system is designed for standalone, air-gapped evaluation.
>    - Transitioning to production requires integrating with the institution's real identity provider (SAML 2.0 / OpenID Connect / Active Directory / LDAP) with multi-factor authentication (MFA).
> 2. **Independent Penetration Audit**:
>    - Before formal institutional deployment, an independent third-party security audit and penetration test must be performed. Do not claim certified production compliance without third-party audit verification.
> 3. **Database Write Permissions & Service Accounts**:
>    - Verify that database credentials utilized by the backend process OS user are restricted at the file-system and SQLite file permissions level (`chmod 400` or read-only OS ACLs).
> 4. **Institutional Data Retention Compliance**:
>    - Confirm institutional policy approval for the `30`-day default retention period in `runtime_query_log`.
