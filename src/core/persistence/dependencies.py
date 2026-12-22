from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

SessionFactory = async_sessionmaker[AsyncSession]


def get_session_factory(request: Request) -> SessionFactory:
    return request.state.session_factory


SessionFactoryDep = Annotated[
    SessionFactory,
    Depends(get_session_factory),
]
