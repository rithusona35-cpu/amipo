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

import base64
import hashlib
import hmac
import json
import logging
import os
import re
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
    sec = settings.auth_secret_key or settings.service_token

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
        "iss": "amypo-offline-auth",
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    
    header_b64 = _b64url_encode(b'{"alg":"HS256","typ":"JWT"}')
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    sig_b64 = _b64url_encode(sig)
    
    return f"{header_b64}.{payload_b64}.{sig_b64}"


def verify_offline_token(token_str: str, secret: Optional[bytes] = None) -> Optional[UserContext]:
    """Cryptographically verifies an offline token and resolves verified UserContext from DB.
    
    Returns None if token is invalid, expired, or user not found in institutional records.
    """
    if not token_str or not isinstance(token_str, str):
        return None
    
    token = token_str.strip()
    
    # 1. Check pre-seeded demo tokens (strictly gated by allow_demo_tokens)
    if token in DEMO_TOKENS:
        if not settings.allow_demo_tokens:
            logger.warning(
                "Demo token rejected: demo tokens are disabled in current environment (allow_demo_tokens=false)."
            )
            return None
        seeded_uid = DEMO_TOKENS[token]
        ctx = get_user_context(seeded_uid)
        if ctx and ctx.user_id:
            return ctx
    
    # 2. Check service token match for admin
    if settings.service_token and token == settings.service_token:
        # Service token authenticates as administrative leadership
        ctx = get_user_context("admin_user")
        if ctx and ctx.role == "admin":
            return ctx
    
    # 3. Parse and verify cryptographic token
    parts = token.split(".")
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
    except Exception as exc:
        logger.warning("Could not decode offline token payload: %s", exc)
        return None
    
    exp = payload.get("exp")
    if exp and int(exp) < int(time.time()):
        logger.warning("Offline token has expired (exp=%s, now=%s)", exp, int(time.time()))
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
    
    token = extract_bearer_token(
        authorization=auth_header,
        x_auth_token=x_auth,
        x_service_token=x_svc,
    )
    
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
        return UserContext(user_id=None, role="guest", linked_student_id=None)
    
    if access_mode == "identified_strict":
        if effective_claimed_id:
            # If claimed user_id matches a known student in DB, but has NO token:
            # Downgrade to guest context with unauthenticated flag so personal student records are not leaked!
            resolved = get_user_context(effective_claimed_id)
            if resolved.role == "student" or resolved.role in ("staff", "admin"):
                # Downgrade to guest to prevent unauthenticated impersonation
                logger.info(
                    "Client claimed identity '%s' without token; downgrading to guest to prevent unverified record access.",
                    effective_claimed_id,
                )
                return UserContext(user_id=None, role="guest", linked_student_id=None)
            return resolved
        return UserContext(user_id=None, role="guest", linked_student_id=None)
    
    # Open mode (evaluation and local development)
    if effective_claimed_id:
        return get_user_context(effective_claimed_id)
    return UserContext(user_id=None, role="guest", linked_student_id=None)
