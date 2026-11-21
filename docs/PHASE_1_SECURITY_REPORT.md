# AMIPO Institutional QA System — Phase 1: Security and Data Privacy Remediation Report

**Hackathon**: HackWithAMYPO National Hackathon 2026  
**Problem Statement**: PS7 — Local Institutional Database Question Answering System  
**Audit & Remediation Date**: 2026-11-05  
**Auditor**: Senior Software Architect / Security Auditor  
**Phase Verdict**: **SECURITY PHASE PASSED**

---

## Executive Summary

Phase 1 Security and Data Privacy Remediation has successfully eliminated the critical security and personal identifiable information (PII) vulnerabilities identified in Phase 0. All remediations were implemented without altering the core retrieval, embedding, or question-answering architecture, and without disabling authentication checks or modifying Git history.

All 30 unit and integration tests across the security hardening and remediation suites pass with 100% compliance (30 passed in 4.75s), and the 20 access-control tests pass with zero regressions (20 passed in 4.31s).

---

## 1. Issues Discovered and Remediated

| Vulnerability ID | Category | Original Flaw | Remediation Action | Status |
| :---: | :---: | :--- | :--- | :---: |
| **P-01** | Cryptographic Key Management | `app/core/auth.py` fell back to a static, predictable HMAC secret (`DEFAULT_OFFLINE_SECRET = "amypo_offline_institutional_hmac_secret_key_2026"`), enabling offline token forgery if `AUTH_SECRET_KEY` was omitted. | Removed static fallback. Enforced strong `AUTH_SECRET_KEY` ($\ge 32$ characters) in production. Configured startup fail-fast (`InsecureConfigurationError`). Generated ephemeral in-memory 256-bit secrets for non-production environments. | **RESOLVED** |
| **P-02** | Authentication Bypass | Static demo tokens (`demo_token_admin`, `demo_token_aarav`, etc.) were accepted unconditionally in `verify_offline_token()`, risking unauthorized admin access in production. | Gated demo tokens strictly behind `settings.allow_demo_tokens`. Enforced that demo tokens CANNOT activate in production (forced `False` when `is_production=True`). Startup self-check flags critical failure if demo tokens are forced in production. | **RESOLVED** |
| **P-03** | Data Privacy & PII Exposure | 1,096 student nominal roll records containing realistic-looking personal fields (`AADHAARNO.`, `STUDENT PHONE NO.`, `FATHER PHONE NO.`, `ADDRESS`, `INCOME`) were tracked in `data/database/` without provenance documentation, and were copied verbatim into offline release bundles. | Confirmed synthetic provenance (generated via `scripts/generate_synthetic_nominal_roll.py` with seed 42). Documented zero-real-PII provenance in `data/database/DATA_PROVENANCE.md`. Excluded raw CSV and Excel files from release packaging scripts (`offline_bundle.*`). Generated a 0-PII sanitized sample fixture (`data/database/sanitized_nominal_roll_sample.csv`). | **RESOLVED** |
| **P-04** | Log Information Disclosure | Validator warning log printed raw draft phone numbers if an ungrounded phone number pattern was detected (`validator.py:346`). | Replaced raw phone logging with pattern redaction (`987****210` / `[REDACTED]`) in warning logs and user-facing rejection reasons. | **RESOLVED** |

---

## 2. Files Changed

The remediation was performed with surgical precision across 6 files, plus the creation of 3 supporting documentation, fixture, and test files:

### Modified Files:
1. [`app/core/config.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/config.py):
   - Added `env` property with fallback to `APP_ENV` / `ENVIRONMENT` / `production`.
   - Added `is_production` boolean property.
   - Added `allow_demo_tokens` property (strictly forced to `False` in production).
   - Added `auth_secret_key` environment property.
2. [`app/core/auth.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/auth.py):
   - Removed `DEFAULT_OFFLINE_SECRET` static string.
   - Replaced `get_auth_secret()` with production fail-safe validation ($\ge 32$ chars, rejects known placeholders).
   - Added ephemeral 256-bit in-memory key generation for non-production development.
   - Gated `DEMO_TOKENS` check behind `settings.allow_demo_tokens`.
3. [`app/core/startup_check.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/startup_check.py):
   - Added `check_authentication_security()` to startup self-check diagnostics.
   - Validates secret strength and blocks demo tokens during boot sequence.
4. [`app/grounding/validator.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/grounding/validator.py):
   - Redacted phone number logging in `validate_grounding()` to prevent sensitive value leakage in server logs.
5. [`scripts/offline_bundle.sh`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/offline_bundle.sh):
   - Added automatic purge of raw nominal roll CSV, Excel files, and temporary databases from offline release bundles.
6. [`scripts/offline_bundle.ps1`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/offline_bundle.ps1):
   - Added automatic purge of raw nominal roll CSV, Excel files, and temporary databases from PowerShell offline release bundles.
7. [`tests/test_security_hardening.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_security_hardening.py):
   - Updated test fixture to inject explicit non-production environment variables (`APP_ENV=test`, `AUTH_SECRET_KEY=...`).

### Created Files:
8. [`data/database/DATA_PROVENANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/DATA_PROVENANCE.md):
   - Comprehensive provenance audit, synthetic generation methodology certification, and column-level protection mapping.
9. [`data/database/sanitized_nominal_roll_sample.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/sanitized_nominal_roll_sample.csv):
   - Zero-PII sample dataset containing only academic/functional fields (20 columns) for public demonstrations.
10. [`docs/SECURITY_AND_DATA_PRIVACY_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SECURITY_AND_DATA_PRIVACY_REPORT.md):
    - Full architecture, environment matrix, role permissions, and privacy policy documentation.
11. [`tests/test_phase1_security_remediation.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_phase1_security_remediation.py):
    - 13 comprehensive automated test cases validating all Phase 1 requirements.

---

## 3. Detailed Changes Made

### 3.1 Authentication Fail-Safe Implementation
```python
def get_auth_secret() -> bytes:
    sec = settings.auth_secret_key or settings.service_token
    if settings.is_production:
        if not sec or not sec.strip():
            raise RuntimeError(
                "InsecureConfigurationError: AUTH_SECRET_KEY is required in production environment."
            )
        clean_sec = sec.strip()
        if len(clean_sec) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"InsecureConfigurationError: AUTH_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters."
            )
        if clean_sec.lower() in KNOWN_INSECURE_SECRETS:
            raise RuntimeError(
                "InsecureConfigurationError: Provided AUTH_SECRET_KEY is a known insecure placeholder."
            )
        return clean_sec.encode("utf-8")
    
    # Non-production: generate ephemeral in-memory 256-bit secret if omitted
    ...
```

### 3.2 Demo Token Gating
```python
@property
def allow_demo_tokens(self) -> bool:
    if self.is_production:
        return False
    val = os.environ.get("ALLOW_DEMO_TOKENS")
    if val is not None:
        return val.lower() in ("true", "1", "yes")
    return bool(self.raw.get("security", {}).get("allow_demo_tokens", False))
```

### 3.3 Log Sanitization
```python
redacted_phone = phone[:3] + "****" + phone[-3:] if len(phone) >= 6 else "[REDACTED]"
logger.warning("Draft answer contained fabricated phone number: %s", redacted_phone)
```

---

## 4. Tests Executed and Actual Results

### Test Suite 1: Phase 1 Remediation Suite (`tests/test_phase1_security_remediation.py`)
Executed with 100% pass rate:
- `test_missing_auth_secret_in_production_fails_safely`: **PASSED**
- `test_weak_or_short_auth_secret_in_production_rejected`: **PASSED**
- `test_ephemeral_secret_generated_in_development_mode`: **PASSED**
- `test_invalid_tokens_rejected`: **PASSED**
- `test_forged_and_tampered_tokens_rejected`: **PASSED**
- `test_expired_tokens_rejected`: **PASSED**
- `test_demo_tokens_blocked_in_production`: **PASSED**
- `test_demo_tokens_require_explicit_enable_in_development`: **PASSED**
- `test_student_cannot_access_other_student_records`: **PASSED**
- `test_student_access_to_staff_admin_functions_denied`: **PASSED**
- `test_unauthorized_admin_requests_rejected`: **PASSED**
- `test_student_impersonation_blocked`: **PASSED**
- `test_sensitive_values_not_appearing_in_logs`: **PASSED**

**Result**: **13 passed in 3.26s**

### Test Suite 2: Core Security Hardening Suite (`tests/test_security_hardening.py`)
Executed alongside Suite 1:
- Token generation & cryptographic HMAC verification: **PASSED**
- Tampered token & expired token rejection: **PASSED**
- Preseeded demo tokens: **PASSED**
- Student impersonation in JSON body & headers blocked (HTTP 403): **PASSED**
- Default denial of private student records to unauthenticated guests: **PASSED**
- Cross-student ownership checks: **PASSED**
- Admin endpoint role enforcement: **PASSED**
- SQL injection defense (AST parser rejection): **PASSED**
- Destructive statement rejection (DROP, DELETE, ALTER): **PASSED**
- Path traversal upload defense: **PASSED**
- Vectorstore rebuild protection: **PASSED**
- Grounding verification & evidence validation: **PASSED**

**Combined Result**: **30 passed, 0 failed in 4.75s**

### Test Suite 3: Access Control Suite (`tests/test_access_control.py`)
- Direct SQL template student ownership enforcement: **PASSED**
- Staff & Admin cross-student queries: **PASSED**
- Unauthenticated guest denial of private records: **PASSED**
- Personal pronoun resolution: **PASSED**
- Multi-student aggregation checks: **PASSED**

**Result**: **20 passed, 0 failed in 4.31s**

---

## 5. Remaining Risks

1. **Local Physical File Access**:
   - Because the system operates 100% offline without network authentication dependencies, security relies on operating system access controls protecting `data/database/institution.db`. Any user with local root access to the machine can inspect the local SQLite file directly.
   - *Mitigation*: Deploy inside an unprivileged Docker container with non-root user (`appuser:1000`) and standard file permissions (`0600` on database file).

2. **Offline Token Revocation Ceiling**:
   - In a completely air-gapped environment without a centralized Redis cache, real-time revocation of active tokens prior to their expiration (`exp` = 24h) requires rotating `AUTH_SECRET_KEY` and restarting the backend service.
   - *Mitigation*: Bounded 24-hour expiration token lifetimes minimize the exposure window.

---

## 6. Manual Steps Requiring Administrator Approval

Before public release or official production submission, the following administrative actions are recommended:
1. **Production Key Generation**:
   - In the target deployment environment (e.g., Docker `.env` file), administrators must generate and supply a cryptographically secure random key:
     ```bash
     python -c "import secrets; print('AUTH_SECRET_KEY=' + secrets.token_hex(32))"
     ```
2. **Review of Synthetic Data Certification**:
   - Institutional reviewers should review [`data/database/DATA_PROVENANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/DATA_PROVENANCE.md) to confirm that all records in `data/database/` are recognized as artificial test fixtures.
3. **Approval for Phase 2 Deployment Alignment**:
   - Proceeding to Phase 2 (resolving Docker backend port mappings, pinned image tags, and submission packaging).

---

```
================================================================================
FINAL VERDICT: SECURITY PHASE PASSED
================================================================================
```

