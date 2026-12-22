from typing import Annotated

from fastapi import Depends, Request

from src.core.config.settings import Settings


def get_request_settings(request: Request) -> Settings:
    """Use the settings supplied by this FastAPI application's lifespan."""
    return request.state.settings


SettingsDep = Annotated[Settings, Depends(get_request_settings)]
