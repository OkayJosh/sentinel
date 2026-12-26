from __future__ import annotations

import hmac
import re
from dataclasses import dataclass
from typing import Callable

from fastapi import Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

SCOPE_READ = "read"
SCOPE_REVIEW = "review"
SCOPE_ADMIN = "admin"

_SCOPE_ORDER = {
    SCOPE_READ: 1,
    SCOPE_REVIEW: 2,
    SCOPE_ADMIN: 3,
}

_SECRET_PATTERNS = [
    re.compile(r"(gh[pousr]_[A-Za-z0-9_]{12,})"),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9\._\-]+", re.IGNORECASE),
    re.compile(r"(key=)[A-Za-z0-9\._\-]+", re.IGNORECASE),
]


@dataclass(frozen=True)
class AuthPrincipal:
    subject: str
    scope: str


def is_auth_enforced() -> bool:
    return bool(
        settings.auth_required
        or settings.admin_api_keys
        or settings.review_api_keys
        or settings.read_api_keys
    )


def sanitize_error_text(text: str) -> str:
    sanitized = text
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 1 and pattern.pattern.startswith("("):
            sanitized = pattern.sub(
                lambda m: f"{m.group(1)[:4]}***" if not m.group(1).lower().startswith(("bearer", "key=")) else f"{m.group(1)}***",
                sanitized,
            )
    return sanitized


def _extract_token(authorization: str | None, x_api_key: str | None) -> str | None:
    if authorization:
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        return authorization.strip()
    if x_api_key:
        return x_api_key.strip()
    return None


def _matches_any(token: str, keys: tuple[str, ...]) -> bool:
    return any(hmac.compare_digest(token, expected) for expected in keys)


def resolve_principal(token: str | None) -> AuthPrincipal | None:
    if not token:
        return None
    if _matches_any(token, settings.admin_api_keys):
        return AuthPrincipal(subject="api-key:admin", scope=SCOPE_ADMIN)
    if _matches_any(token, settings.review_api_keys):
        return AuthPrincipal(subject="api-key:review", scope=SCOPE_REVIEW)
    if _matches_any(token, settings.read_api_keys):
        return AuthPrincipal(subject="api-key:read", scope=SCOPE_READ)
    return None


def require_scope(required_scope: str) -> Callable:
    async def _dependency(
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> AuthPrincipal:
        if not is_auth_enforced():
            return AuthPrincipal(subject="dev-anonymous", scope=SCOPE_ADMIN)

        token = _extract_token(authorization, x_api_key)
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )

        principal = resolve_principal(token)
        if principal is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid API credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if _SCOPE_ORDER.get(principal.scope, 0) < _SCOPE_ORDER.get(required_scope, 99):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient scope: requires '{required_scope}'",
            )
        return principal

    return _dependency


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int | None = None) -> None:
        super().__init__(app)
        self._max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        limit = self._max_bytes if self._max_bytes is not None else settings.max_request_bytes
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > limit:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": f"Request payload exceeds limit of {limit} bytes"},
                    )
            except ValueError:
                pass
        return await call_next(request)
