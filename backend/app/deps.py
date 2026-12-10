from typing import Annotated

from fastapi import Depends, HTTPException, Query, WebSocket, status
from fastapi.security import OAuth2PasswordBearer
from sqlmodel import Session, select

from app.database import get_session
from app.models import Member
from app.security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

SessionDep = Annotated[Session, Depends(get_session)]


def get_current_member(
    session: SessionDep, token: Annotated[str, Depends(oauth2_scheme)]
) -> Member:
    member_id = decode_token(token)
    if member_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida o expirada",
            headers={"WWW-Authenticate": "Bearer"},
        )
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=401, detail="Miembro no encontrado")
    return member


CurrentMember = Annotated[Member, Depends(get_current_member)]


async def ws_current_member(
    websocket: WebSocket, session: Session, token: str = Query(...)
) -> Member | None:
    member_id = decode_token(token)
    if member_id is None:
        return None
    return session.get(Member, member_id)
