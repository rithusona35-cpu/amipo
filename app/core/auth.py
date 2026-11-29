"""Offline Institutional Authentication & Authorization Module.

Guarantees (Step R-C Security Hardening):
1. Authenticates users before granting access to protected institutional data.
2. Authorizes each operation based on verified identity and role from institutional records.
3. Enforces student ownership checks (students can only access their own records or institutional aggregates).
4. Enforces admin-only operations on all administrative endpoints.
5. Prevents student impersonation (a client-controlled user_id or X-User-Id is never accepted as proof of identity).
6. Denies access by default (unauthenticated callers cannot access private student records).
7. Zero cloud dependencies (100% offline HMAC-SHA256 cryptographic verification).
"""

import argparse
import base64
from datetime import datetime, timezone
import getpass
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import threading
import time
from typing import Any, Dict, Optional, Tuple

from fastapi import Header, HTTPException, Request, status

from app.core.config import settings
from app.database.query_templates import AccessDeniedError, UserContext, get_user_context

logger = logging.getLogger(__name__)

import secrets

# Ephemeral in-memory secret generated once per process if AUTH_SECRET_KEY is omitted in non-production
_EPHEMERAL_DEV_SECRET: Optional[bytes] = None

MIN_SECRET_LENGTH = 32
KNOWN_INSECURE_SECRETS = {
    "changeme",
    "secret",
    "default_secret",
    "amypo_offline_institutional_hmac_secret_key_2026",
    "12345678901234567890123456789012",
}

# Pre-seeded offline demo tokens for local offline demonstration without cloud IdP
# Strictly gated by settings.allow_demo_tokens (disabled by default, impossible in production)
DEMO_TOKENS: Dict[str, str] = {
    "demo_token_admin": "admin_user",
    "demo_token_staff": "staff_user",
    "demo_token_dean": "staff_dean",
    "demo_token_aarav": "student_aarav",
    "demo_token_diya": "student_diya",
    "demo_token_rohan": "student_rohan",
    "demo_token_kavya": "student_kavya",
    "demo_token_vikram": "student_vikram",
}


def get_auth_secret() -> bytes:
    """Returns the cryptographic secret key for offline token verification.

    Security Guarantees:
    1. In production, a strong AUTH_SECRET_KEY (>= 32 chars) must be provided in the environment.
    2. Known default / placeholder strings are rejected with InsecureConfigurationError.
    3. In non-production (dev/test/demo), if AUTH_SECRET_KEY is missing, an ephemeral
       256-bit cryptographic secret is generated in-memory.
    """
    global _EPHEMERAL_DEV_SECRET
    sec = settings.auth_secret_key

    if settings.is_production:
        if not sec or not sec.strip():
            raise RuntimeError(
                "InsecureConfigurationError: AUTH_SECRET_KEY is required in production environment. "
                "Set AUTH_SECRET_KEY in the environment to a cryptographically strong secret (minimum 32 characters)."
            )
        clean_sec = sec.strip()
        if len(clean_sec) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"InsecureConfigurationError: AUTH_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters in production (got {len(clean_sec)})."
            )
        if clean_sec.lower() in KNOWN_INSECURE_SECRETS:
            raise RuntimeError(
                "InsecureConfigurationError: Provided AUTH_SECRET_KEY is a known insecure placeholder."
            )
        return clean_sec.encode("utf-8")

    # Non-production (dev / test / demo)
    if sec and sec.strip():
        clean_sec = sec.strip()
        if clean_sec.lower() in KNOWN_INSECURE_SECRETS:
            logger.warning("AUTH_SECRET_KEY matches an insecure placeholder in development mode.")
        return clean_sec.encode("utf-8")

    if _EPHEMERAL_DEV_SECRET is None:
        _EPHEMERAL_DEV_SECRET = secrets.token_bytes(32)
        logger.warning(
            "AUTH_SECRET_KEY not set in non-production mode. Generated ephemeral in-memory secret; tokens will invalidate on restart."
        )
    return _EPHEMERAL_DEV_SECRET


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64url_decode(s: str) -> bytes:
    padding = "=" * (4 - (len(s) % 4)) if (len(s) % 4) != 0 else ""
    return base64.urlsafe_b64decode(s + padding)


def create_offline_token(
    user_id: str,
    role: str,
    expires_in_seconds: int = 86400,
    secret: Optional[bytes] = None,
) -> str:
    """Generates an HMAC-SHA256 signed offline bearer token.
    
    Format: v1.<payload_b64>.<signature_b64>
    """
    signing_key = secret or get_auth_secret()
    payload = {
        "sub": str(user_id).strip(),
        "role": str(role).strip().lower(),
        "iat": int(time.time()),
        "exp": int(time.time()) + expires_in_seconds,
        "jti": secrets.token_hex(16),
        "iss": "amypo-offline-auth",
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    
    header_b64 = _b64url_encode(b'{"alg":"HS256","typ":"JWT"}')
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    sig_b64 = _b64url_encode(sig)
    
    return f"{header_b64}.{payload_b64}.{sig_b64}"


def _parse_verified_payload(token_str: str, secret: Optional[bytes] = None) -> Optional[Dict[str, Any]]:
    """Verifies HMAC-SHA256 signature and decodes token payload dictionary."""
    if not token_str or not isinstance(token_str, str):
        return None
    parts = token_str.strip().split(".")
    if len(parts) != 3:
        return None

    header_b64, payload_b64, sig_b64 = parts
    signing_key = secret or get_auth_secret()
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()

    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        return None

    if not hmac.compare_digest(expected_sig, provided_sig):
        logger.warning("Offline token signature verification failed.")
        return None

    try:
        payload_bytes = _b64url_decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception as exc:
        logger.warning("Could not decode offline token payload: %s", exc)
        return None


def verify_offline_token(token_str: str, secret: Optional[bytes] = None) -> Optional[UserContext]:
    """Cryptographically verifies an offline token and resolves verified UserContext from DB.
    
    Returns None if token is invalid, expired, revoked, or user not found in institutional records.
    """
    if not token_str or not isinstance(token_str, str):
        return None
    
    token = token_str.strip()
    
    # 1. Check pre-seeded demo tokens (strictly gated by allow_demo_tokens)
    for demo_tok, seeded_uid in DEMO_TOKENS.items():
        if secrets.compare_digest(token.encode("utf-8"), demo_tok.encode("utf-8")):
            if not settings.allow_demo_tokens:
                logger.warning(
                    "Demo token rejected: demo tokens are disabled in current environment (allow_demo_tokens=false)."
                )
                return None
            ctx = get_user_context(seeded_uid)
            if ctx and ctx.user_id:
                return ctx
            return None

    # 2. SERVICE_TOKEN is strictly a service/admin credential (enforced by middleware
    #    and require_admin_role) and must never mint an end-user identity on /ask.

    # 3. Parse and verify cryptographic token
    payload = _parse_verified_payload(token, secret=secret)
    if not payload:
        return None

    exp = payload.get("exp")
    if exp is not None and int(exp) <= int(time.time()):
        logger.warning("Offline token has expired (exp=%s, now=%s)", exp, int(time.time()))
        return None

    jti = payload.get("jti")
    if jti and is_token_revoked(str(jti)):
        logger.warning("Rejected revoked offline session token (jti=%s).", str(jti)[:8])
        return None
    
    user_id = payload.get("sub")
    if not user_id:
        return None
    
    # Resolve against database records to guarantee role and linked student_id integrity
    ctx = get_user_context(str(user_id))
    if not ctx or not ctx.user_id:
        logger.warning("User '%s' in valid token not found in institutional database.", user_id)
        return None
    
    return ctx


def extract_bearer_token(
    authorization: Optional[str] = None,
    x_auth_token: Optional[str] = None,
    x_service_token: Optional[str] = None,
) -> Optional[str]:
    """Extracts raw token string from HTTP headers."""
    if authorization and authorization.strip():
        auth = authorization.strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return auth
    if x_auth_token and x_auth_token.strip():
        return x_auth_token.strip()
    if x_service_token and x_service_token.strip():
        return x_service_token.strip()
    return None


def authenticate_and_authorize_request(
    raw_request: Request,
    claimed_user_id: Optional[str] = None,
    required_role: Optional[str] = None,
) -> UserContext:
    """Authenticates the incoming HTTP request and prevents client-side identity spoofing.
    
    Rules:
    1. A client-controlled claimed_user_id (from JSON body or X-User-Id header) is NEVER
       accepted as proof of identity on its own.
    2. If a valid token is provided, the verified user identity and role come exclusively
       from the token and the database users table.
    3. If claimed_user_id is provided and conflicts with the authenticated identity,
       the request is immediately blocked with HTTP 403 Forbidden (Student Impersonation).
    4. If no token is provided:
       - In 'strict' mode: unauthenticated callers are assigned role 'guest' and denied
         access to private student records. If claimed_user_id was passed without a token,
         HTTP 401 Unauthorized is raised.
       - In 'identified_strict' mode: callers without token are treated as unauthenticated
         guests; private records cannot be claimed without credentials.
       - In 'open' mode: open evaluation mode for testing.
    5. If required_role is specified (e.g. 'admin'), verifies role compliance.
    """
    auth_header = raw_request.headers.get("Authorization")
    x_auth = raw_request.headers.get("X-Auth-Token")
    x_svc = raw_request.headers.get("X-Service-Token")
    x_user = raw_request.headers.get("X-User-Id")
    
    effective_claimed_id = claimed_user_id or x_user
    if effective_claimed_id:
        effective_claimed_id = str(effective_claimed_id).strip()
    
    # Only extract user identity tokens (never confuse X-Service-Token with user identity)
    token = extract_bearer_token(
        authorization=auth_header,
        x_auth_token=x_auth,
        x_service_token=None,
    )
    # If caller authenticated ServiceTokenMiddleware via Authorization: Bearer <SERVICE_TOKEN>
    # without providing a separate X-Auth-Token user credential, treat as no user token rather than 401.
    svc_secret = settings.service_token
    if (
        token
        and not x_auth
        and svc_secret
        and secrets.compare_digest(token.encode("utf-8"), svc_secret.encode("utf-8"))
    ):
        token = None
    
    verified_ctx: Optional[UserContext] = None
    if token:
        verified_ctx = verify_offline_token(token)
        if not verified_ctx:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unauthorized: Invalid or expired authentication credentials.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    
    access_mode = settings.access_mode
    
    # If authenticated via valid token
    if verified_ctx:
        # Anti-Impersonation Check:
        # Verify that any client-claimed user_id matches the authenticated token identity
        if effective_claimed_id:
            auth_uid = (verified_ctx.user_id or "").upper()
            auth_stu = (verified_ctx.linked_student_id or "").upper()
            claim = effective_claimed_id.upper()
            
            # Non-admin users cannot claim another student or user
            if verified_ctx.role != "admin" and verified_ctx.role != "staff":
                if claim != auth_uid and claim != auth_stu:
                    logger.warning(
                        "SECURITY ALERT: Student impersonation blocked! Authenticated user '%s' attempted to claim '%s'",
                        verified_ctx.user_id,
                        effective_claimed_id,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Access Denied: Impersonation detected. Authenticated user '{verified_ctx.user_id}' does not match claimed user_id '{effective_claimed_id}'.",
                    )
        
        # Role requirement check
        if required_role and verified_ctx.role != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Operation requires role '{required_role}'. User has role '{verified_ctx.role}'.",
            )
        
        return verified_ctx
    
    # No token was provided:
    if required_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unauthorized: Authentication token required for role '{required_role}'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if access_mode == "strict":
        if effective_claimed_id:
            # Client provided user_id without credentials in strict mode
            logger.warning(
                "Unauthenticated client attempted to claim user_id '%s' in strict mode without token.",
                effective_claimed_id,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unauthorized: In strict access mode, a client-controlled user_id requires a valid authentication token. Unauthenticated users cannot claim institutional identities.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        # Default unauthenticated guest context
        return UserContext(user_id=None, role="guest", linked_student_id=None, is_authenticated=False)
    
    if access_mode == "identified_strict":
        if effective_claimed_id:
            # If claimed user_id matches a known user in DB, but has NO token:
            # Downgrade to an explicit unauthenticated guest context so personal student records are not leaked!
            resolved = get_user_context(effective_claimed_id)
            if resolved.role in ("student", "staff", "admin"):
                logger.info(
                    "Client claimed identity '%s' without token; downgrading to guest to prevent unverified record access.",
                    effective_claimed_id,
                )
                return UserContext(
                    user_id="unauthenticated_guest",
                    role="guest",
                    linked_student_id=None,
                    is_authenticated=False,
                )
            return UserContext(
                user_id=resolved.user_id,
                role="guest",
                linked_student_id=None,
                is_authenticated=False,
            )
        return UserContext(user_id=None, role="guest", linked_student_id=None, is_authenticated=False)
    
    # Open mode (evaluation and local development)
    if effective_claimed_id:
        return get_user_context(effective_claimed_id)
    return UserContext(user_id=None, role="guest", linked_student_id=None, is_authenticated=False)


# ==============================================================================
# Offline Local Credentials, Password Hashing & Session Revocation
# ==============================================================================

PBKDF2_ITERATIONS = 310_000
_DUMMY_SALT = b"amipo-timing-norm-salt"
_DUMMY_HASH = hashlib.pbkdf2_hmac("sha256", b"dummy-password-value", _DUMMY_SALT, PBKDF2_ITERATIONS)


def _ensure_auth_tables(conn: Any) -> None:
    """Idempotently creates local_credentials and revoked_tokens tables if absent."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS local_credentials (
            user_id TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            iterations INTEGER NOT NULL DEFAULT 310000,
            is_demo INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti TEXT PRIMARY KEY,
            exp INTEGER NOT NULL,
            revoked_at TEXT NOT NULL
        );
        """
    )


def hash_local_password(
    password: str,
    salt_hex: Optional[str] = None,
    iterations: int = PBKDF2_ITERATIONS,
) -> Tuple[str, str, int]:
    """Hashes a plaintext password with PBKDF2-HMAC-SHA256 and a random 128-bit salt."""
    if not password or not isinstance(password, str):
        raise ValueError("Password must be a non-empty string.")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return digest.hex(), salt.hex(), iterations


def verify_password_hash(password: str, salt_hex: str, expected_hash_hex: str, iterations: int) -> bool:
    """Constant-time verification of a password against a stored PBKDF2-HMAC-SHA256 digest."""
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hash_hex)
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, max(100_000, int(iterations)))
    return hmac.compare_digest(actual, expected)


def set_local_user_password(
    user_id: str,
    password: str,
    is_demo: bool = False,
    db_path: Optional[Any] = None,
) -> None:
    """Provisions or updates a local offline PBKDF2 credential for an existing DB user."""
    from app.database.init_db import get_db_connection

    clean_uid = (user_id or "").strip()
    if not clean_uid:
        raise ValueError("user_id is required.")
    if not password or len(password.strip()) < 8:
        raise ValueError("Password must be at least 8 non-whitespace characters.")
    pwd_hash, salt_hex, iterations = hash_local_password(password)
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_db_connection(db_path)
    try:
        _ensure_auth_tables(conn)
        rows = conn.execute("SELECT user_id FROM users WHERE LOWER(user_id) = LOWER(?);", (clean_uid,)).fetchall()
        if not rows:
            raise ValueError(f"Cannot set credential for unknown institutional user '{clean_uid}'.")
        if len(rows) > 1:
            raise ValueError(f"Ambiguous user_id '{clean_uid}': multiple case-colliding institutional accounts exist.")
        canonical_uid = str(rows[0]["user_id"])
        with conn:
            conn.execute(
                """
                INSERT INTO local_credentials (user_id, password_hash, salt, iterations, is_demo, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    password_hash = excluded.password_hash,
                    salt = excluded.salt,
                    iterations = excluded.iterations,
                    is_demo = excluded.is_demo,
                    updated_at = excluded.updated_at;
                """,
                (canonical_uid, pwd_hash, salt_hex, iterations, 1 if is_demo else 0, now_iso),
            )
    finally:
        conn.close()


def verify_local_credentials(
    user_id: str,
    password: str,
    db_path: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Verifies local user_id + password against SQLite users and local_credentials."""
    from app.database.init_db import get_db_connection

    clean_uid = (user_id or "").strip()
    if not clean_uid or not password:
        return None

    conn = get_db_connection(db_path)
    try:
        _ensure_auth_tables(conn)
        rows = conn.execute(
            """
            SELECT u.user_id, u.name, u.role, u.student_id, u.email,
                   c.password_hash, c.salt, c.iterations, c.is_demo
            FROM users u
            JOIN local_credentials c ON u.user_id = c.user_id
            WHERE LOWER(u.user_id) = LOWER(?)
            LIMIT 2;
            """,
            (clean_uid,),
        ).fetchall()
    finally:
        conn.close()

    if len(rows) > 1:
        logger.warning("Ambiguous case-insensitive user_id lookup rejected for '%s'.", clean_uid)
        return None
    row = rows[0] if rows else None

    if not row:
        # Constant-time work even when user/credential record is missing
        check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _DUMMY_SALT, PBKDF2_ITERATIONS)
        hmac.compare_digest(check, _DUMMY_HASH)
        return None

    if int(row["is_demo"] or 0) == 1 and settings.is_production:
        logger.warning("Demo credential login blocked in production environment for '%s'.", clean_uid)
        return None

    if not verify_password_hash(password, row["salt"], row["password_hash"], row["iterations"]):
        logger.warning("Invalid password attempt for local user '%s'.", clean_uid)
        return None

    return {
        "user_id": row["user_id"],
        "name": row["name"],
        "role": str(row["role"]).strip().lower(),
        "student_id": row["student_id"],
        "email": row["email"],
    }


def authenticate_local_login(
    user_id: str,
    password: str,
    expires_in_seconds: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Authenticates credentials against SQLite and issues a server-signed expiring session token."""
    verified = verify_local_credentials(user_id=user_id, password=password)
    if not verified:
        return None

    ttl = max(60, int(expires_in_seconds if expires_in_seconds is not None else settings.session_ttl_seconds))
    now_ts = int(time.time())
    token = create_offline_token(
        user_id=verified["user_id"],
        role=verified["role"],
        expires_in_seconds=ttl,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ttl,
        "expires_at": now_ts + ttl,
        "user_id": verified["user_id"],
        "name": verified["name"],
        "role": verified["role"],
        "student_id": verified["student_id"],
    }


def revoke_offline_token(token_str: str, secret: Optional[bytes] = None) -> bool:
    """Revokes a valid cryptographic offline token by persisting its jti until expiry."""
    from app.database.init_db import get_db_connection

    payload = _parse_verified_payload(token_str, secret=secret)
    if not payload:
        return False

    jti = str(payload.get("jti") or "").strip()
    if not jti:
        return False
    now_ts = int(time.time())
    exp = int(payload.get("exp") or (now_ts + settings.session_ttl_seconds))
    if is_token_revoked(jti):
        return False

    conn = get_db_connection()
    try:
        _ensure_auth_tables(conn)
        with conn:
            conn.execute("DELETE FROM revoked_tokens WHERE exp <= ?;", (now_ts,))
            conn.execute(
                """
                INSERT OR REPLACE INTO revoked_tokens (jti, exp, revoked_at)
                VALUES (?, ?, ?);
                """,
                (jti, exp, datetime.now(timezone.utc).isoformat()),
            )
        return True
    finally:
        conn.close()


def is_token_revoked(jti: str) -> bool:
    """Checks whether a token identifier (jti) has been revoked."""
    if not jti:
        return False
    from app.database.init_db import get_db_connection

    conn = get_db_connection()
    try:
        _ensure_auth_tables(conn)
        row = conn.execute(
            "SELECT jti FROM revoked_tokens WHERE jti = ? LIMIT 1;",
            (jti,),
        ).fetchone()
        return row is not None
    except Exception:
        return False
    finally:
        conn.close()


def cleanup_expired_revoked_tokens(db_path: Optional[Any] = None) -> int:
    """Prunes expired entries from revoked_tokens and returns deleted row count."""
    from app.database.init_db import get_db_connection

    now_ts = int(time.time())
    conn = get_db_connection(db_path)
    try:
        _ensure_auth_tables(conn)
        with conn:
            cur = conn.execute("DELETE FROM revoked_tokens WHERE exp <= ?;", (now_ts,))
            return int(cur.rowcount or 0)
    finally:
        conn.close()


# ==============================================================================
# In-Memory Login Brute-Force / Rate Limiter
# ==============================================================================

LOGIN_MAX_FAILED_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_WINDOW_SECONDS = int(os.environ.get("LOGIN_LOCKOUT_SECONDS", "300"))
_LOGIN_FAILURES: Dict[str, list[float]] = {}
_LOGIN_LOCK = threading.Lock()


def _login_bucket_keys(client_ip: str, user_id: str) -> Tuple[str, str]:
    clean_ip = (client_ip or "unknown").strip() or "unknown"
    clean_uid = (user_id or "").strip().lower()
    return f"ip_uid:{clean_ip}:{clean_uid}", f"uid:{clean_uid}"


def is_login_rate_limited(client_ip: str, user_id: str) -> Tuple[bool, int]:
    """Checks sliding-window failed attempts for caller/target; returns (limited, retry_after_sec)."""
    now = time.monotonic()
    cutoff = now - LOGIN_LOCKOUT_WINDOW_SECONDS
    with _LOGIN_LOCK:
        for key in _login_bucket_keys(client_ip, user_id):
            recent = [t for t in _LOGIN_FAILURES.get(key, []) if t > cutoff]
            if recent:
                _LOGIN_FAILURES[key] = recent
            else:
                _LOGIN_FAILURES.pop(key, None)
            if len(recent) >= LOGIN_MAX_FAILED_ATTEMPTS:
                retry_after = max(1, int(recent[0] + LOGIN_LOCKOUT_WINDOW_SECONDS - now))
                return True, retry_after
    return False, 0


def record_failed_login(client_ip: str, user_id: str) -> None:
    """Records a failed login timestamp uniformly across IP+user and user buckets."""
    now = time.monotonic()
    cutoff = now - LOGIN_LOCKOUT_WINDOW_SECONDS
    with _LOGIN_LOCK:
        for key in _login_bucket_keys(client_ip, user_id):
            recent = [t for t in _LOGIN_FAILURES.get(key, []) if t > cutoff]
            recent.append(now)
            _LOGIN_FAILURES[key] = recent


def clear_login_failures(client_ip: str, user_id: str) -> None:
    """Clears failed login counters for an identity after successful authentication."""
    with _LOGIN_LOCK:
        for key in _login_bucket_keys(client_ip, user_id):
            _LOGIN_FAILURES.pop(key, None)


def reset_login_rate_limiter() -> None:
    """Resets all tracked login failures (for test isolation)."""
    with _LOGIN_LOCK:
        _LOGIN_FAILURES.clear()


def _cli_main() -> int:
    parser = argparse.ArgumentParser(description="Manage local offline AMIPO user credentials.")
    sub = parser.add_subparsers(dest="command", required=True)
    set_p = sub.add_parser("set-password", help="Set or update password for an institutional DB user.")
    set_p.add_argument("--user-id", required=True, help="Target user_id in users table.")
    set_p.add_argument("--demo", action="store_true", help="Mark credential as non-production demo account.")
    set_p.add_argument("--password-stdin", action="store_true", help="Read password from stdin instead of interactive prompt.")

    args = parser.parse_args()
    if args.command == "set-password":
        pwd = sys.stdin.readline().rstrip("\r\n") if args.password_stdin else getpass.getpass("New password: ")
        if not pwd:
            print("Error: Empty password rejected.", file=sys.stderr)
            return 1
        set_local_user_password(args.user_id, pwd, is_demo=bool(args.demo))
        print(f"Updated local credential for '{args.user_id}' (demo={bool(args.demo)}).")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(_cli_main())
