"""Local Offline Authentication Endpoints (/api/v1/auth/*).

Provides strictly offline local login, logout (token revocation), and session inspection
reusing the existing SQLite identity table and HS256 offline HMAC token verification.
Never exposes AUTH_SECRET_KEY or allows client-controlled role selection.
"""

import time
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.auth import (
    authenticate_local_login,
    clear_login_failures,
    extract_bearer_token,
    is_login_rate_limited,
    record_failed_login,
    revoke_offline_token,
    verify_offline_token,
)
from app.core.config import settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    """Credentials submitted for offline local authentication."""
    user_id: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class LoginResponse(BaseModel):
    """Server-issued bearer session payload (never includes signing secrets)."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    expires_at: int
    user_id: str
    name: str
    role: str
    student_id: Optional[str] = None


class SessionResponse(BaseModel):
    """Current authenticated user session state."""
    authenticated: bool
    user_id: str
    role: str
    student_id: Optional[str] = None
    enable_admin: bool


def _extract_user_token(
    authorization: Optional[str],
    x_auth_token: Optional[str],
) -> Optional[str]:
    """Extracts exclusively user-scoped bearer/auth token (never X-Service-Token)."""
    token = extract_bearer_token(
        authorization=authorization,
        x_auth_token=x_auth_token,
        x_service_token=None,
    )
    if not token:
        return None
    svc_secret = settings.service_token
    if svc_secret:
        import secrets
        if not x_auth_token and secrets.compare_digest(token.encode("utf-8"), svc_secret.encode("utf-8")):
            return None
    return token


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, raw_request: Request) -> LoginResponse:
    """Authenticates a local user against PBKDF2-SHA256 SQLite credentials and mints a short-lived token."""
    client_ip = raw_request.client.host if raw_request.client else "unknown"
    is_limited, retry_after = is_login_rate_limited(client_ip, payload.user_id)
    if is_limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    ttl = settings.session_ttl_seconds
    auth_result = authenticate_local_login(
        user_id=payload.user_id,
        password=payload.password,
        expires_in_seconds=ttl,
    )
    if not auth_result:
        record_failed_login(client_ip, payload.user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    clear_login_failures(client_ip, payload.user_id)
    return LoginResponse(**auth_result)


@router.get("/session", response_model=SessionResponse)
async def get_session(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_auth_token: Optional[str] = Header(None, alias="X-Auth-Token"),
) -> SessionResponse:
    """Validates an active user bearer token and returns server-verified role & identity."""
    token = _extract_user_token(authorization, x_auth_token)
    ctx = verify_offline_token(token) if token else None
    if not ctx or not ctx.user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Session is missing, expired, or logged out.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return SessionResponse(
        authenticated=True,
        user_id=ctx.user_id,
        role=ctx.role,
        student_id=ctx.linked_student_id,
        enable_admin=settings.enable_admin,
    )


@router.post("/logout")
async def logout(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_auth_token: Optional[str] = Header(None, alias="X-Auth-Token"),
) -> dict:
    """Revokes the active user token server-side so it cannot be reused before expiration."""
    token = _extract_user_token(authorization, x_auth_token)
    if not token or not revoke_offline_token(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Valid session token required to log out.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"status": "logged_out", "timestamp": int(time.time())}
