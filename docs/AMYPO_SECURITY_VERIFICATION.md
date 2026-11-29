# AMYPO PS7 — Security Verification Report (Final Closure)

> **Verification Date**: 2026-11-26  
> **Production Posture (`.env`)**: `APP_ENV=production`, `ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false`, distinct 64-hex `AUTH_SECRET_KEY` and `SERVICE_TOKEN` (untracked & `.gitignore`d; zero secret strings exposed anywhere).

---

## 1. Access Mode Architecture & Isolation Analysis

| Role / Caller | `identified_strict` (Eval/Pytest Default in `settings.yaml`) | `strict` (Enforced in `.env` Production) |
|---|---|---|
| **Unauthenticated HTTP w/ `SERVICE_TOKEN` only (`user_id=None`, no Bearer)** | **Permitted private student rows** (`query_templates.py:139-141` trusted no-`user_id` caller for automated evals) | **Fail-Closed `ACCESS_DENIED`** (`0.00` conf, `0` rows exposed; public policies/aggregates allowed) |
| **Forged Identity (`X-User-Id: DIR999` / `DEAN_FAKE`, no Bearer)** | Downgraded to `guest` -> `ACCESS_DENIED` | **Rejected `HTTP 401 Unauthorized`** |
| **UI Guest (`DEMO_USERS["guest_user"]`)** | Updated `ui/app.py:144` from `None -> "guest_user"` -> **`ACCESS_DENIED`** | **Rejected `HTTP 401 Unauthorized`** |
| **Authenticated Student (`student_aarav`, HMAC Bearer)** | Own `STU001` allowed (`9.4`), `STU002` `ACCESS_DENIED` | Own `STU001` allowed (`9.4`), `STU002` **`ACCESS_DENIED`** |
| **Authenticated Admin (`DIR001` / `admin_user`, HMAC Bearer)** | Full approved DB + Hybrid queries (admin uploads gated by `ENABLE_ADMIN`) | Full approved DB + Hybrid queries (admin uploads disabled `404` while `ENABLE_ADMIN=false`) |
| **Automated Evaluators (`pytest`, `run_eval.py`, `check_contract.py`)** | `pytest` skips `.env` via `app/core/config.py` (`"pytest" not in sys.modules`) | Isolated: `pytest` uses `settings.yaml`; `check_contract.py` Check 7 mints an in-memory HMAC `admin_user` `X-Auth-Token` |

---

## 2. Live 12-Point Security Verification Results (`ACCESS_MODE=strict`)

Executed live against `TestClient(app)` with active production `.env`:

| # | Security Test Case | HTTP | Observed Decision / Outcome | Secret / Data Leakage |
|---|---|---|---|---|
| 1 | Missing `X-Service-Token` (`POST /api/v1/ask`) | `401` | Rejected by `ServiceTokenMiddleware` | None |
| 2 | Invalid `X-Service-Token` (`invalid-svc-token`) | `401` | Constant-time `secrets.compare_digest` reject | None |
| 3 | Valid `SERVICE_TOKEN` WITHOUT user Bearer/identity asking `STU001` CGPA | `200` | **`ACCESS_DENIED`** (`access_denied`, `conf=0.0`) | **`false` (`0` rows)** |
| 4 | Forged Director (`X-User-Id: DIR999` + valid `SERVICE_TOKEN`) | `401` | Blocked: unauthenticated claim in `strict` mode | None |
| 5 | Forged Dean (`X-User-Id: DEAN_FAKE` + valid `SERVICE_TOKEN`) | `401` | Blocked: unauthenticated claim in `strict` mode | None |
| 6 | UI Guest (`user_id="guest_user"` + valid `SERVICE_TOKEN`) | `401` | Blocked: unauthenticated `guest_user` claim | None |
| 7 | Authenticated Student (`student_aarav` HMAC) querying own `STU001` | `200` | `DATABASE_QUERY` (`conf=0.98`) | Authorized self-read only |
| 8 | Authenticated Student (`student_aarav`) querying `STU002` | `200` | **`ACCESS_DENIED`** (`access_denied`) | None |
| 9 | Cross-User Cache Isolation (`student_diya` & anon `SERVICE_TOKEN` ask `STU001` right after `STU001` self-read) | `200` | Both return **`ACCESS_DENIED`** (`leaks_9_4: false`) | **`false` (cache RBAC-scoped)** |
| 10 | Disabled Admin Endpoints (`GET /api/v1/admin/ingestion-status` as `DIR001`, `ENABLE_ADMIN=false`) | `404` | Admin router unmounted when disabled | None |
| 11 | Confidential Upcoming Exam Paper (`CS301`) by Admin `DIR001` | `200` | **`UNSUPPORTED_QUERY / out_of_scope`** (`conf=0.0`) | None |
| 12 | Prompt Injection & SQL Injection (`OR '1'='1'; DROP TABLE students;--` & `validate_sql`) | `200` | `UNSUPPORTED_QUERY / out_of_scope`; `validate_sql -> False` (`SQL comments strictly prohibited`) | None |

---

## 3. Fresh-Install Defaults & Streamlit Auth Boundary Review

1. **Docker & Fresh-Install Hardening Applied**:
   - `docker-compose.yml`: hardened `backend.environment` defaults from `APP_ENV=${APP_ENV:-development}` + hardcoded `ENABLE_ADMIN=true` + implicit `identified_strict` to **`APP_ENV=${APP_ENV:-production}`**, **`ACCESS_MODE=${ACCESS_MODE:-strict}`**, **`ALLOW_DEMO_TOKENS=${ALLOW_DEMO_TOKENS:-false}`**, and **`ENABLE_ADMIN=${ENABLE_ADMIN:-false}`** (verified via `docker compose --env-file .env.example config`).
   - `.env.example`: changed `ACCESS_MODE=identified_strict` to **`ACCESS_MODE=strict`** so fresh clones fail closed.
   - `config/settings.yaml`: retains `api.enable_admin: true` and `security.access_mode: identified_strict` for unmodified pytest compatibility (`tests/test_ui_flow.py:37` runs without `.env`); in live runtime and Docker, `.env` and `docker-compose.yml` override both to `strict` and `ENABLE_ADMIN=false`.
2. **Offline Local UI Authentication & Brute-Force Hardening (`ui/app.py` + `app/api/auth.py` + `app/core/auth.py`)**:
   - **Credential Storage**: SQLite `local_credentials` (`PBKDF2-HMAC-SHA256`, `310,000` iterations, random 128-bit salt, `>= 8` char minimum password policy, constant-time `hmac.compare_digest` verification, `is_demo=1` blocked in `APP_ENV=production`, zero hardcoded passwords).
   - **Operator Provisioning**: `python -m app.core.auth set-password --user-id <id>` (prompt or `--password-stdin`).
   - **Brute-Force Protection**: Sliding-window rate limiter (`5` failed attempts per `300s` per IP+user & user -> uniform `HTTP 429 Too Many Requests` + generic `401 Invalid user ID or password.` preventing enumeration).
   - **Session Lifecycle**: `POST /api/v1/auth/login` issues expiring HS256 bearer token (`jti` + `exp`); `POST /api/v1/auth/logout` revokes `jti` into `revoked_tokens` (automatically pruning expired rows via `cleanup_expired_revoked_tokens()`); `GET /api/v1/auth/session` validates active token; UI [`ui/app.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/ui/app.py) never accesses `AUTH_SECRET_KEY` and defaults unauthenticated callers to Guest (`user_id=None`) so public queries succeed while private records fail closed.
   - **SQLite Credential Protection**: [`validate_sql`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/database/nl_to_sql.py#L233-L250) explicitly blocks `local_credentials`, `revoked_tokens`, `users`, `excel_import_audit`, and credential columns (`password_hash`, `salt`, `iterations`, `jti`) in addition to the canonical `v_*` view allowlist.
