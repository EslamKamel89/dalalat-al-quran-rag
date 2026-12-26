from enum import StrEnum
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from redis.exceptions import RedisError

from src.auth.dependencies.sessions import LoginBackendDep
from src.auth.services.sessions import LoginBackend, csrf_token
from src.core.config.dependencies import SettingsDep
from src.core.diagnostics.debug import pr


class AuthenticationMethod(StrEnum):
    HEADER = "header"
    SESSION = "session"


async def require_session(
    request: Request,
    response: Response,
    settings: SettingsDep,
    backend: LoginBackendDep,
) -> LoginBackend:
    """Require a live cookie session, including for logout."""
    response.headers["Cache-Control"] = "no-store"
    session_id = request.cookies.get("admin_session")
    if backend is None:
        pr("session_backend_unavailable", "Auth.access")
        raise HTTPException(503, "Session authentication unavailable.")
    try:
        # 1. An expired job 42 dashboard session must never authorize cancellation.
        if not session_id or not await backend.session_exists(session_id):
            pr(
                "session_invalid_or_expired" if session_id else "session_missing",
                "Auth.access",
            )
            raise HTTPException(401, "Authentication required.")
    except (RedisError, OSError) as exc:
        pr({"status": "session_lookup_failed"}, "Auth.access")
        raise HTTPException(503, "Session storage unavailable.") from exc

    # 2. The dashboard sends its session-bound token outside the action body.
    # POST /jobs/42/cancel still accepts only the path ID.
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        tokens = request.headers.getlist("x-csrf-token")
        if origin and origin != settings.public_origin:
            pr("origin_mismatch: check APP_PUBLIC_ORIGIN", "Auth.access")
            raise HTTPException(403, "Invalid CSRF token.")
        if len(tokens) != 1 or not compare_digest(
            tokens[0].encode(), csrf_token(session_id).encode()
        ):
            pr("invalid_session_csrf", "Auth.access")
            raise HTTPException(403, "Invalid CSRF token.")
    pr("session_authorized", "Auth.access")
    return backend


SessionBackendDep = Annotated[LoginBackend, Depends(require_session)]


async def require_management_access(
    request: Request,
    response: Response,
    settings: SettingsDep,
    backend: LoginBackendDep,
) -> AuthenticationMethod:
    """Accept the API secret or a verified administrator session."""
    response.headers["Cache-Control"] = "no-store"
    values = request.headers.getlist("authorization")
    secret = settings.authorization_secret
    expected = secret.get_secret_value() if secret else ""
    # 1. Postman can cancel job 42 without contacting Redis.
    if (
        expected.strip()
        and len(values) == 1
        and compare_digest(values[0].encode(), expected.encode())
    ):
        pr("header_authorized", "Auth.access")
        return AuthenticationMethod.HEADER

    if values:
        pr("header_rejected" if expected.strip() else "header_disabled", "Auth.access")
    else:
        pr("header_absent", "Auth.access")

    # 2. Without browser configuration the API credential is the only option.
    if (
        backend is None
        and expected.strip()
        and not request.cookies.get("admin_session")
    ):
        pr("management_denied", "Auth.access")
        raise HTTPException(401, "Authentication required.")
    await require_session(request, response, settings, backend)
    return AuthenticationMethod.SESSION


async def require_dashboard_access(
    request: Request,
    response: Response,
    settings: SettingsDep,
    backend: LoginBackendDep,
) -> None:
    """Protect dashboard pages and polling fragments with cookies only."""
    try:
        await require_session(request, response, settings, backend)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        # An expired poll must navigate the whole window to login.
        headers = {"Cache-Control": "no-store"}
        if request.headers.get("HX-Request") == "true":
            pr("htmx_redirect_to_login", "Auth.dashboard")
            headers["HX-Redirect"] = "/login"
            raise HTTPException(401, exc.detail, headers=headers) from exc
        pr("redirect_to_login", "Auth.dashboard")
        headers["Location"] = "/login"
        raise HTTPException(303, headers=headers) from exc
