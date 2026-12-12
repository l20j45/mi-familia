from fastapi import APIRouter, HTTPException

from app.deps import CurrentMember
from app.reminders import check_reminders, pending_reminders

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


@router.get("/pending")
def pending(_: CurrentMember) -> list[dict]:
    return pending_reminders()


@router.post("/check")
def check_now(member: CurrentMember) -> dict:
    if not member.is_admin:
        raise HTTPException(
            status_code=403, detail="Solo el administrador puede lanzar los avisos"
        )
    return check_reminders()
