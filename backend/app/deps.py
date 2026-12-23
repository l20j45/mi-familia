from typing import Annotated

from fastapi import Depends, HTTPException, Query, WebSocket, status
from fastapi.security import OAuth2PasswordBearer
from sqlmodel import Session, select

from app.database import get_session
from app.models import Member
from app.security import token_jti, validate_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

SessionDep = Annotated[Session, Depends(get_session)]


def get_current_member(
    session: SessionDep, token: Annotated[str, Depends(oauth2_scheme)]
) -> Member:
    member = validate_token(session, token)
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida o expirada",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return member


CurrentMember = Annotated[Member, Depends(get_current_member)]


def get_current_jti(token: Annotated[str, Depends(oauth2_scheme)]) -> str | None:
    return token_jti(token)


CurrentJti = Annotated[str | None, Depends(get_current_jti)]


async def ws_current_member(
    websocket: WebSocket, session: Session, token: str = Query(...)
) -> Member | None:
    return validate_token(session, token, touch=False)
