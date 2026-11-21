# AMIPO Institutional QA System — Security and Data Privacy Report

**Document**: `docs/SECURITY_AND_DATA_PRIVACY_REPORT.md`  
**Phase**: Phase 1 Security & Data Privacy Remediation  
**Status**: ACTIVE  
**Last Updated**: 2026-11-05  

---

## 1. Authentication and Authorization Architecture

AMIPO employs an air-gapped, zero-cloud authentication architecture engineered for offline institutional environments.

### 1.1 Offline HMAC-SHA256 Bearer Tokens
The system uses cryptographically signed JWT-like bearer tokens (`v1.<payload_b64>.<sig_b64>`) signed with HMAC-SHA256:
- **Header**: `{"alg": "HS256", "typ": "JWT"}`
- **Payload**:
  - `sub`: Verified User ID (e.g. `student_aarav`, `admin_user`).
  - `role`: Role assigned to the user (`student`, `staff`, `admin`).
  - `iat`: Timestamp of token issuance.
  - `exp`: Timestamp of token expiration (default 24 hours).
  - `iss`: Issuer tag (`amypo-offline-auth`).
- **Signature**: `HMAC-SHA256(signing_key, header_b64 + "." + payload_b64)`.
- **Database Identity Binding**: Upon cryptographically validating the token signature and expiration, `verify_offline_token()` resolves the `UserContext` directly from the local SQLite `users` table, verifying that the user ID exists and retrieving any linked `student_id`.

### 1.2 Anti-Impersonation and Default Denial
1. **No Trust in Client-Supplied Identifiers**: A client-controlled `user_id` passed in the request body or via the `X-User-Id` header is **never accepted as proof of identity**.
2. **Impersonation Prevention**: If an authenticated user passes a `user_id` in the request body that differs from their authenticated token identity (and the user does not possess administrative or staff privileges), the request is rejected immediately with **HTTP 403 Forbidden** (`"Impersonation detected"`).
3. **Strict Guest Downgrade**: If an unauthenticated caller passes a known student ID without a bearer token, the system either rejects the request (in strict mode with HTTP 401) or assigns a `guest` context where personal student records are completely unreachable.

---

## 2. Required Environment Variables

The application is configured through environment variables with secure defaults:

| Variable | Required in Prod? | Allowed Values | Default | Purpose / Enforcement |
| :--- | :---: | :---: | :---: | :--- |
| `AUTH_SECRET_KEY` | **YES** | Strong string ($\ge 32$ chars) | *None* | Cryptographic signing key for offline tokens. Startup fails if missing or weak in production. |
| `APP_ENV` / `ENVIRONMENT` | Optional | `production`, `development`, `test` | `production` | Active deployment environment. Controls strict security enforcement. |
| `ALLOW_DEMO_TOKENS` | Optional | `true`, `false` | `false` | Enables static pre-seeded demo tokens for local offline demos. **Hard-blocked in production**. |
| `ACCESS_MODE` | Optional | `strict`, `identified_strict`, `open` | `identified_strict` | Authorization enforcement mode across endpoints. |
| `ENABLE_ADMIN` | Optional | `true`, `false` | `false` | Controls whether administrative endpoints (`/api/v1/admin/*`) are exposed. |
| `SERVICE_TOKEN` | Optional | Strong string | *None* | Optional shared administrative service bearer token. |
| `NL_TO_SQL_ENABLED` | Optional | `true`, `false` | `false` | Disables freeform LLM SQL generation (deterministic parameterized templates only). |

---

## 3. Demo-Mode Restrictions

To support evaluation without a live institutional Identity Provider (IdP), the system includes pre-seeded demo tokens (`demo_token_admin`, `demo_token_staff`, `demo_token_aarav`, etc.):

1. **Explicit Opt-In Required**: Demo tokens are **disabled by default**. They are accepted only when `ALLOW_DEMO_TOKENS=true` is explicitly set in non-production environments.
2. **Unconditional Production Block**: In `app/core/config.py`, the property `allow_demo_tokens` returns `False` whenever `is_production` is `True`. Setting `ALLOW_DEMO_TOKENS=true` while `ENVIRONMENT=production` is ignored and blocked.
3. **Startup Fail-Fast**: If an administrator attempts to force `allow_demo_tokens` in production, `check_authentication_security()` flags a critical `FAIL` during startup self-checks.

---

## 4. Role Permissions Matrix

| Operation / Subsystem | Guest (Unauthenticated) | Student | Staff | Admin |
| :--- | :---: | :---: | :---: | :---: |
| Query Public Policies (Attendance, Calendar, Fees) | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| Query Own Attendance / CGPA / Grades | DENY (401/Refusal) | **ALLOW** (Own ID only) | **ALLOW** (All) | **ALLOW** (All) |
| Query Another Student's Records | DENY (Refusal) | **DENIED** (403 Impersonation / Refusal) | **ALLOW** | **ALLOW** |
| Aggregate Student Rosters / Cutoff Stats | Aggregates $\ge 3$ only | Aggregates $\ge 3$ only | **ALLOW** | **ALLOW** |
| Placement Eligibility & Skill Gap Matching | Public Criteria | Own Profile Only | All Students | All Students |
| Document Reindexing (`/api/v1/admin/reindex`) | **DENIED** (401) | **DENIED** (403) | **DENIED** (403) | **ALLOW** |
| Ingestion Status Inspection (`/api/v1/admin/*`) | **DENIED** (401) | **DENIED** (403) | **DENIED** (403) | **ALLOW** |

---

## 5. Sensitive Data Categories & Minimization

| Sensitive Field | Data Category | Source Location | View-Level Exposure | Log Exposure |
| :--- | :---: | :---: | :---: | :---: |
| `aadhaar_no` | Government ID | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Masked (`****-****-****`) |
| `phone_number` | Personal Contact | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Redacted (`***-***-****`) |
| `parent_phone` | Personal Contact | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Redacted (`***-***-****`) |
| `address` | Residential Location | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Masked / dropped |
| `father_income` | Financial Record | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Dropped |
| `mother_income` | Financial Record | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Dropped |
| `community` / `caste` | Social Demographic | `admitted_students` table | **EXCLUDED** from `v_admitted_students` | Dropped |
| `email` | Institutional Contact | `students`, `users` tables | Masked in runtime logs | Masked (`***@***`) |

---

## 6. Data Provenance and Synthetic Certification

1. **Zero Real Student PII**: All 1,096 nominal roll records in `data/database/` were generated artificially using `scripts/generate_synthetic_nominal_roll.py` with reproducible random seed `42`.
2. **Fictional Identifiers**:
   - Aadhaar numbers are random 12-digit numbers generated via Gaussian/uniform generators.
   - Names are randomly paired Indian given names and surnames.
   - Addresses are synthesized using valid Tamil Nadu districts and postal codes paired with fictional street names.
3. **Data Provenance Documentation**: Documented in [`data/database/DATA_PROVENANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/DATA_PROVENANCE.md).

---

## 7. Files Excluded from Public & Release Distribution

The following files contain raw/unredacted synthetic nominal roll attributes or temporary database states and are strictly excluded from git tracking or offline release bundles (`scripts/offline_bundle.*`):
- `data/database/admitted_students_nominal_roll_2026_2027.csv` (Excluded from release archive)
- `data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx` (Excluded from release archive)
- `data/database/*.bak*` (Excluded)
- `data/database/custom_f9_swap.db` (Excluded)
- `dist/` (Git-ignored)
- `.env*` (Git-ignored)

*Approved Public Fixture*: A 0-PII sanitized sample fixture [`data/database/sanitized_nominal_roll_sample.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/sanitized_nominal_roll_sample.csv) is provided for demonstrations.

---

## 8. Remaining Security Limitations

1. **Pure Offline Token Revocation**: In an air-gapped system without a shared network cache (like Redis), real-time token revocation relies on expiration timestamps (`exp` = 24h) and local process restarts rather than a distributed revocation list.
2. **Local Machine Boundary**: Because AMIPO runs on local institutional hardware, host-level administrative security (preventing root access to the underlying SQLite database file `institution.db`) depends on operating system user file permissions.

