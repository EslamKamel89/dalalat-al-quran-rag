from typing import Annotated

from argon2 import extract_parameters
from argon2.exceptions import InvalidHashError
from argon2.low_level import Type
from fastapi import Depends, Request

from src.auth.services.sessions import LoginBackend
from src.core.config.dependencies import SettingsDep
from src.core.diagnostics.debug import pr


def get_login_backend(request: Request, settings: SettingsDep) -> LoginBackend | None:
    secret = settings.admin_password_hash
    if (
        not secret
        or not settings.admin_email.strip()
        or settings.session_ttl_seconds <= 0
        or settings.login_window_seconds <= 0
        or settings.login_max_attempts <= 0
    ):
        pr("missing_credentials_or_invalid_login_limits", "Auth.config")
        return None
    try:
        if extract_parameters(secret.get_secret_value()).type != Type.ID:
            pr("argon2id_required", "Auth.config")
            return None
    except (InvalidHashError, ValueError, KeyError):
        pr("invalid_password_hash_format", "Auth.config")
        return None
    return getattr(request.state, "login_backend", None)


LoginBackendDep = Annotated[LoginBackend | None, Depends(get_login_backend)]
