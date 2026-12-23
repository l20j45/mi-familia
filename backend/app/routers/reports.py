from fastapi import APIRouter, HTTPException, Response

from app.deps import CurrentMember, SessionDep
from app.reports import ReportError, build_monthly_report, parse_month

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/monthly")
def monthly_report(
    session: SessionDep,
    member: CurrentMember,
    month: str | None = None,
) -> Response:
    try:
        year, mon = parse_month(month)
        pdf = build_monthly_report(session, member, year, mon)
    except ReportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    filename = f"informe-{year:04d}-{mon:02d}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
