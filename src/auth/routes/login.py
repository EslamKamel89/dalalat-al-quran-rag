import asyncio
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from redis.exceptions import RedisError

from src.auth.dependencies.access import SessionBackendDep
from src.auth.dependencies.sessions import LoginBackendDep
from src.auth.services.sessions import csrf_token
from src.core.config.dependencies import SettingsDep
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])
hasher = PasswordHasher()
UNAVAILABLE = "Login is currently unavailable."
JOBS = "/diagnostics/ingestion/jobs"


def return_page(value: object) -> str:
    # Only known dashboard GETs are eligible. Never replay a cancellation POST.
    if isinstance(value, str) and value.startswith(JOBS + "/"):
        job_id = value[len(JOBS) + 1 :]
        if job_id.isascii() and job_id.isdigit():
            return value
    return JOBS


def render_login(
    request: Request,
    settings: Settings,
    destination: str,
    code: int = 200,
    error: str = "",
) -> Response:
    token = token_urlsafe(32) if code != 503 else None
    response = templates.TemplateResponse(
        request=request,
        name="auth/templates/screens/login.html",
        context={"csrf_token": token, "destination": destination, "error": error},
        status_code=code,
        headers={"Cache-Control": "no-store"},
    )
    if token:
        response.set_cookie(
            "login_csrf",
            token,
            max_age=600,
            path="/login",
            httponly=True,
            secure=settings.environment == "production",
            samesite="strict",
        )
    return response


@router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    settings: SettingsDep,
    backend: LoginBackendDep,
) -> Response:
    try:
        available = backend is not None and await backend.available()
    except (RedisError, OSError):
        available = False
    if not available:
        pr("backend_unavailable", "Auth.login")
        return render_login(
            request,
            settings,
            destination=JOBS,
            code=503,
            error=UNAVAILABLE,
        )
    pr("form_ready", "Auth.login")
    return render_login(
        request, settings, destination=return_page(request.query_params.get("next"))
    )


@router.post(
    "/login",
    response_class=HTMLResponse,
    form_limits={"max_files": 0, "max_fields": 4},
)
async def login(
    request: Request,
    settings: SettingsDep,
    backend: LoginBackendDep,
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    login_csrf: Annotated[str, Form(alias="csrf_token")] = "",
    next_page: Annotated[str, Form(alias="next")] = "",
) -> Response:
    if backend is None:
        pr("backend_unavailable", "Auth.login")
        return render_login(request, settings, JOBS, 503, UNAVAILABLE)

    # 1. A proxy may forward an internal Host. Compare origin to the public site.
    origin = request.headers.get("origin")
    if origin and origin != settings.public_origin:
        pr("origin_mismatch: check APP_PUBLIC_ORIGIN", "Auth.login")
        return render_login(
            request, settings, JOBS, 403, "Could not verify the request."
        )

    destination = return_page(next_page)
    token = request.cookies.get("login_csrf")
    if not token or not compare_digest(token.encode(), login_csrf.encode()):
        pr("invalid_login_csrf", "Auth.login")
        return render_login(
            request, settings, destination, 403, "Could not verify the request."
        )

    # 2. Throttle before spending CPU on Argon2id, even for an unknown email.
    try:
        if not await backend.allow_attempt(request):
            pr("rate_limited", "Auth.login")
            return render_login(request, settings, destination, 429, "Try again later.")
        pr("attempt_allowed", "Auth.login")
        assert settings.admin_password_hash is not None
        await asyncio.to_thread(
            hasher.verify,
            settings.admin_password_hash.get_secret_value(),
            password,
        )
        if email.strip().casefold() != settings.admin_email.strip().casefold():
            raise VerifyMismatchError
    except VerifyMismatchError:
        pr("invalid_credentials", "Auth.login")
        return render_login(
            request,
            settings,
            destination,
            401,
            "Invalid email or password.",
        )
    except (InvalidHashError, VerificationError):
        pr("password_verification_unavailable", "Auth.login")
        return render_login(request, settings, destination, 503, UNAVAILABLE)
    except (RedisError, OSError):
        pr("throttle_store_unavailable", "Auth.login")
        return render_login(request, settings, destination, 503, UNAVAILABLE)

    # 3. A login returning to job 42 gets a fresh ID only after storage succeeds.
    session_id = token_urlsafe(32)
    try:
        await backend.create_session(session_id, settings.session_ttl_seconds)
    except (RedisError, OSError):
        pr("session_creation_failed", "Auth.login")
        return render_login(request, settings, destination, 503, UNAVAILABLE)

    pr("session_created", "Auth.login")
    response = RedirectResponse(
        destination, status_code=303, headers={"Cache-Control": "no-store"}
    )
    response.delete_cookie("login_csrf", path="/login")
    response.set_cookie(
        "admin_session",
        session_id,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.environment == "production",
        samesite="strict",
    )
    # The dashboard copies admin_csrf into X-CSRF-Token. The ID stays HttpOnly.
    response.set_cookie(
        "admin_csrf",
        csrf_token(session_id),
        max_age=settings.session_ttl_seconds,
        secure=settings.environment == "production",
        samesite="strict",
    )
    return response


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    settings: SettingsDep,
    backend: SessionBackendDep,
) -> Response:
    # Revoke this browser's session before reporting success or clearing cookies.
    try:
        await backend.revoke_session(request.cookies["admin_session"])
    except (RedisError, OSError) as exc:
        pr({"status": "logout_unavailable"}, "Auth.logout")
        raise HTTPException(503, "Session storage unavailable.") from exc

    pr("session_revoked", "Auth.logout")
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    for name in ("admin_session", "admin_csrf"):
        response.delete_cookie(
            name,
            path="/",
            secure=settings.environment == "production",
            httponly=name == "admin_session",
            samesite="strict",
        )
    return response
