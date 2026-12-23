"""Informes mensuales de la familia (PDF) a partir de los datos del mes.

Resume finanzas, tareas, puntos y recompensas, hogar y salud. Respeta la
privacidad: las listas, citas y seguimientos privados solo entran si quien
descarga el informe es su autor.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone

from fpdf import FPDF
from sqlmodel import select

from app.gamification import ACHIEVEMENTS_BY_KEY
from app.models import (
    Appointment,
    BudgetLimit,
    Challenge,
    ChallengeAward,
    AchievementUnlock,
    Coupon,
    Debt,
    DebtPayment,
    Expense,
    FollowUp,
    Gift,
    HomeItem,
    Income,
    ListItem,
    MaintenanceItem,
    MaintenanceLog,
    Member,
    PointEntry,
    Setting,
    TaskList,
    full_name,
)
from app.points import as_utc

MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)

HOME_LABELS = {
    "vehiculo": "Vehículo",
    "electrodomestico": "Inventario",
    "mueble": "Inventario",
    "suscripcion": "Suscripción",
    "poliza": "Póliza o garantía",
    "mascota": "Mascota",
}

# Paleta del informe: tinta VoltAgent sobre papel blanco (legible al imprimir).
INK = (16, 16, 16)
MUTED = (111, 113, 117)
ACCENT = (16, 185, 129)  # primary-deep #10b981
LINE = (224, 224, 224)
SOFT = (245, 245, 245)


class ReportError(ValueError):
    """Mes o versión del informe inválidos."""


def parse_month(value: str | None) -> tuple[int, int]:
    """Devuelve (año, mes) desde 'AAAA-MM'; vacío = mes actual."""
    today = date.today()
    if not value:
        return today.year, today.month
    m = re.fullmatch(r"(\d{4})-(\d{2})", value.strip())
    if not m:
        raise ReportError("Mes inválido. Usa el formato AAAA-MM")
    year, month = int(m.group(1)), int(m.group(2))
    if not 1900 <= year <= 2200 or not 1 <= month <= 12:
        raise ReportError("Mes inválido. Usa el formato AAAA-MM")
    return year, month


def month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    last = date(year + (month == 12), (month % 12) + 1, 1)
    return first, last


def add_months(day: date, months: int) -> date:
    y = day.year + (day.month - 1 + months) // 12
    m = (day.month - 1 + months) % 12 + 1
    # mismo cálculo que home.py para no depender de calendar en la fecha
    import calendar

    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def _signed_month(dt: datetime | None, start: datetime, end: datetime) -> bool:
    if dt is None:
        return False
    value = as_utc(dt)
    return start <= value < end


def _member(members: dict[int, Member], member_id: int | None) -> str:
    m = members.get(member_id) if member_id else None
    return full_name(m) if m else "?"


def monthly_summary(session, viewer: Member, year: int, month: int) -> dict:
    """Datos agregados del mes (sin formato, aptos para el PDF y pruebas)."""
    first, last = month_bounds(year, month)
    start_dt = datetime.combine(first, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(last, time.min, tzinfo=timezone.utc)

    setting = session.exec(select(Setting)).first()
    family_name = setting.family_name if setting else "Mi Familia"
    currency = setting.currency if setting else "$"

    members = {m.id: m for m in session.exec(select(Member)).all()}
    member_order = [m.id for m in session.exec(select(Member).order_by(Member.id)).all()]

    # ---- Finanzas -------------------------------------------------------
    expenses = session.exec(
        select(Expense).where(Expense.day >= first, Expense.day < last)
    ).all()
    incomes = session.exec(
        select(Income).where(Income.day >= first, Income.day < last)
    ).all()
    expense_total = round(sum(float(e.amount or 0) for e in expenses), 2)
    income_total = round(sum(float(i.amount or 0) for i in incomes), 2)

    by_category: dict[str, float] = {}
    for e in expenses:
        name = (e.category or "General").strip() or "General"
        by_category[name] = round(by_category.get(name, 0) + float(e.amount or 0), 2)
    limits = {
        row.category.casefold(): float(row.monthly_amount or 0)
        for row in session.exec(select(BudgetLimit)).all()
    }
    categories = []
    for name, amount in sorted(by_category.items(), key=lambda kv: -kv[1]):
        limit = limits.get(name.casefold())
        budget_pct = round(amount / limit * 100, 1) if limit else None
        categories.append({
            "category": name,
            "amount": round(amount, 2),
            "share": round(amount / expense_total * 100, 1) if expense_total else 0,
            "limit": limit,
            "budget_pct": budget_pct,
            "over": bool(limit and amount > limit),
        })
    # Límites con presupuesto pero sin gasto este mes (útil verlos también)
    seen_cats = {c["category"].casefold() for c in categories}
    for row in session.exec(select(BudgetLimit).order_by(BudgetLimit.category)).all():
        if row.category.casefold() in seen_cats:
            continue
        categories.append({
            "category": row.category,
            "amount": 0.0,
            "share": 0.0,
            "limit": float(row.monthly_amount or 0),
            "budget_pct": 0.0,
            "over": False,
        })

    expense_by_member: dict[int, float] = {}
    for e in expenses:
        if e.member_id and e.member_id in members:
            expense_by_member[e.member_id] = round(
                expense_by_member.get(e.member_id, 0) + float(e.amount or 0), 2
            )

    # ---- Tareas y listas ------------------------------------------------
    task_lists = {row.id: row for row in session.exec(select(TaskList)).all()}
    tasks_done = shopping_done = pending_tasks = 0
    tasks_by_member: dict[int, int] = {}
    for item in session.exec(select(ListItem)).all():
        lst = task_lists.get(item.list_id)
        if lst is None:
            continue
        if lst.private and lst.created_by != viewer.id:
            continue
        if item.done and item.done_at and _signed_month(item.done_at, start_dt, end_dt):
            if lst.kind == "shopping":
                shopping_done += 1
            else:
                tasks_done += 1
                who = item.done_by or item.member_id or lst.created_by
                tasks_by_member[who] = tasks_by_member.get(who, 0) + 1
        elif (
            not item.done
            and item.deleted_at is None
            and item.archived_at is None
            and lst.kind == "todo"
        ):
            pending_tasks += 1
    tasks_member_rows = [
        {"name": _member(members, mid), "count": count}
        for mid, count in sorted(tasks_by_member.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    # ---- Puntos, logros, retos, cupones y regalos ------------------------
    balances: dict[int, int] = {mid: 0 for mid in member_order}
    all_entries = session.exec(select(PointEntry)).all()
    for entry in all_entries:
        balances[entry.member_id] = balances.get(entry.member_id, 0) + int(entry.delta or 0)

    earned_total = spent_total = 0
    point_stats = {
        mid: {"earned": 0, "spent": 0, "net": 0} for mid in member_order
    }
    for entry in all_entries:
        if not _signed_month(entry.created_at, start_dt, end_dt):
            continue
        delta = int(entry.delta or 0)
        row = point_stats.setdefault(entry.member_id, {"earned": 0, "spent": 0, "net": 0})
        if delta > 0:
            earned_total += delta
            row["earned"] += delta
        elif delta < 0:
            spent_total += -delta
            row["spent"] += -delta
        row["net"] += delta
    points_rows = []
    for mid in member_order:
        stats = point_stats.get(mid, {"earned": 0, "spent": 0, "net": 0})
        points_rows.append({
            "member_id": mid,
            "name": _member(members, mid),
            "earned": stats["earned"],
            "spent": stats["spent"],
            "net": stats["net"],
            "balance": balances.get(mid, 0),
        })

    achievements = []
    for row in session.exec(select(AchievementUnlock)).all():
        if not _signed_month(row.unlocked_at, start_dt, end_dt):
            continue
        spec = ACHIEVEMENTS_BY_KEY.get(row.key)
        achievements.append({
            "member_name": _member(members, row.member_id),
            "title": spec["title"] if spec else row.key,
            "points": int(row.awarded_points or 0),
            "date": row.unlocked_at,
        })
    achievements.sort(key=lambda x: as_utc(x["date"]))

    challenge_titles = {c.id: c.title for c in session.exec(select(Challenge)).all()}
    challenges_done = []
    for award in session.exec(select(ChallengeAward)).all():
        if not _signed_month(award.awarded_at, start_dt, end_dt):
            continue
        challenges_done.append({
            "member_name": _member(members, award.member_id),
            "title": challenge_titles.get(award.challenge_id, "Reto"),
            "points": int(award.points or 0),
            "date": award.awarded_at,
        })
    challenges_done.sort(key=lambda x: as_utc(x["date"]))

    coupons_used = []
    for coupon in session.exec(select(Coupon)).all():
        if coupon.status != "completed" or not coupon.completed_at:
            continue
        if not _signed_month(coupon.completed_at, start_dt, end_dt):
            continue
        coupons_used.append({
            "title": coupon.title,
            "member_name": _member(members, coupon.member_id),
            "cost": int(coupon.cost or 0),
            "date": coupon.completed_at,
        })
    coupons_used.sort(key=lambda x: as_utc(x["date"]))

    gifts = []
    for gift in session.exec(select(Gift)).all():
        if not _signed_month(gift.created_at, start_dt, end_dt):
            continue
        gifts.append({
            "sender_name": _member(members, gift.sender_id),
            "recipient_name": _member(members, gift.recipient_id),
            "amount": int(gift.amount or 0),
            "date": gift.created_at,
        })
    gifts.sort(key=lambda x: as_utc(x["date"]))

    # ---- Hogar y salud ---------------------------------------------------
    expiries = []
    home_items = session.exec(select(HomeItem)).all()
    for item in home_items:
        label = HOME_LABELS.get(item.category, item.category)
        if item.day_expires and first <= item.day_expires < last:
            expiries.append({
                "day": item.day_expires,
                "title": item.title,
                "category": label,
                "detail": item.provider or "",
            })
        # Garantía/póliza calculada (sin duplicar si coincide con day_expires)
        computed = None
        if item.category == "poliza" and item.day_start and item.warranty_months:
            computed = add_months(item.day_start, int(item.warranty_months))
        elif (
            item.category == "suscripcion"
            and item.day_start
            and item.cycle
            and not item.day_expires
        ):
            months = {"mensual": 1, "trimestral": 3, "anual": 12}.get(item.cycle)
            if months:
                cursor = item.day_start
                guard = 0
                while cursor < first and guard < 500:
                    cursor = add_months(item.day_start, months * (guard + 1))
                    guard += 1
                computed = cursor
        if computed and first <= computed < last and computed != item.day_expires:
            expiries.append({
                "day": computed,
                "title": item.title,
                "category": label,
                "detail": "renovación o fin de garantía",
            })

    maintenance_items = {
        row.id: row for row in session.exec(select(MaintenanceItem)).all()
    }
    maintenance_done = []
    for log in session.exec(select(MaintenanceLog)).all():
        if not (first <= log.day < last):
            continue
        item = maintenance_items.get(log.item_id)
        maintenance_done.append({
            "day": log.day,
            "title": item.title if item else "Mantenimiento",
            "cost": float(log.cost or 0) if log.cost is not None else None,
        })
    maintenance_done.sort(key=lambda x: x["day"])
    maintenance_total = round(sum(m["cost"] or 0 for m in maintenance_done), 2)

    for item in maintenance_items.values():
        if not item.last_done:
            continue
        due = item.last_done + timedelta(days=max(1, int(item.interval_days or 30)))
        if first <= due < last:
            expiries.append({
                "day": due,
                "title": item.title,
                "category": "Mantenimiento",
                "detail": item.provider or "",
            })
    expiries.sort(key=lambda x: (x["day"], x["title"].casefold()))

    appointments = []
    for appt in session.exec(select(Appointment)).all():
        if appt.status == "cancelled":
            continue
        if appt.private and appt.created_by != viewer.id:
            continue
        if not (first <= appt.at.date() < last):
            continue
        appt_member = members.get(appt.member_id)
        appointments.append({
            "day": appt.at.date(),
            "at": appt.at,
            "title": appt.title,
            "member_name": full_name(appt_member) if appt_member else "?",
            "place": appt.place or "",
            "status": appt.status,
        })
    appointments.sort(key=lambda x: x["at"])

    debt_descriptions = {}
    for debt in session.exec(select(Debt)).all():
        debt_descriptions[debt.id] = debt.description or "Deuda"
    debt_payments = []
    for payment in session.exec(select(DebtPayment)).all():
        if not (first <= payment.day < last):
            continue
        debt_payments.append({
            "day": payment.day,
            "title": debt_descriptions.get(payment.debt_id, "Deuda"),
            "amount": round(float(payment.amount or 0), 2),
            "notes": payment.notes or "",
        })
    debt_payments.sort(key=lambda x: x["day"])
    debt_paid_total = round(sum(p["amount"] for p in debt_payments), 2)

    # Seguimientos privados: solo el autor; se incluye un pequeño resumen
    followups_done = 0
    for followup in session.exec(select(FollowUp)).all():
        if followup.private and followup.created_by != viewer.id:
            continue
        if followup.status != "done":
            continue
        # sin fecha de cierre: usar la fecha prevista si cae en el mes
        if first <= followup.day < last:
            followups_done += 1

    return {
        "family_name": family_name,
        "currency": currency,
        "year": year,
        "month": month,
        "month_label": f"{MESES[month - 1]} de {year}",
        "generated_at": datetime.now(timezone.utc),
        "finance": {
            "income": income_total,
            "expense": expense_total,
            "balance": round(income_total - expense_total, 2),
            "income_count": len(incomes),
            "expense_count": len(expenses),
            "by_category": categories,
            "expense_by_member": [
                {"name": _member(members, mid), "amount": amount}
                for mid, amount in sorted(
                    expense_by_member.items(), key=lambda kv: -kv[1]
                )
            ],
        },
        "tasks": {
            "done_tasks": tasks_done,
            "done_shopping": shopping_done,
            "pending_tasks": pending_tasks,
            "by_member": tasks_member_rows,
        },
        "points": {
            "earned": earned_total,
            "spent": spent_total,
            "net": earned_total - spent_total,
            "by_member": points_rows,
            "achievements": achievements,
            "challenges": challenges_done,
            "coupons": coupons_used,
            "gifts": gifts,
            "gift_points": sum(g["amount"] for g in gifts),
        },
        "home": {
            "maintenance": maintenance_done,
            "maintenance_total": maintenance_total,
            "expiries": expiries,
            "appointments": appointments,
            "debt_payments": debt_payments,
            "debt_paid_total": debt_paid_total,
            "followups_done": followups_done,
        },
    }


# ---------------------------------------------------------------------------
# Render PDF
# ---------------------------------------------------------------------------

def _safe(text: object) -> str:
    """Los tipos estándar de PDF solo cubren Windows-1252."""
    raw = str(text if text is not None else "")
    return raw.encode("windows-1252", "replace").decode("windows-1252")


def fmt_money(amount: float, currency: str = "$") -> str:
    num = f"{float(amount or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if currency in ("$", "R$", "$U", "S/") or currency.endswith("$"):
        return f"{currency}{num}"
    return f"{num} {currency}"


def fmt_date(day: date | None) -> str:
    return f"{day:%d/%m/%Y}" if day else "—"


class _ReportPDF(FPDF):
    def __init__(self, footer_text: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.core_fonts_encoding = "windows-1252"
        self.footer_text = footer_text

    def footer(self):
        if self.page_no() == 0:
            return
        self.set_y(-15)
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(self.l_margin, self.get_y() - 2, self.w - self.r_margin, self.get_y() - 2)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 5, _safe(self.footer_text), align="L")
        self.cell(0, 5, _safe(f"Página {self.page_no()} de {{nb}}"), align="R")


def _measure(pdf: FPDF, text: str, width: float, line_h: float, size: float, style: str = "") -> float:
    pdf.set_font("Helvetica", style, size)
    try:
        height = pdf.multi_cell(
            width, line_h, _safe(text), dry_run=True, output="HEIGHT"
        )
        return float(height)
    except Exception:
        return line_h


def _table(
    pdf: FPDF,
    headers: list[str],
    rows: list[list[object]],
    widths: list[float],
    aligns: list[str] | None = None,
    font_size: float = 9,
    empty: str = "Sin datos en este periodo.",
) -> None:
    aligns = aligns or ["L"] * len(headers)
    total_w = sum(widths)
    line_h = 4.6
    pad_x = 2.0
    pad_y = 1.4
    page_bottom = pdf.h - pdf.b_margin - 8

    def header() -> None:
        pdf.set_font("Helvetica", "B", font_size - 0.6)
        pdf.set_text_color(*MUTED)
        pdf.set_fill_color(*SOFT)
        pdf.set_draw_color(*LINE)
        h = 7.4
        x = pdf.l_margin
        y = pdf.get_y()
        for i, head in enumerate(headers):
            pdf.set_xy(x, y)
            pdf.cell(widths[i], h, _safe(head), border=0, align=aligns[i], fill=True)
            x += widths[i]
        pdf.line(pdf.l_margin, y + h, pdf.l_margin + total_w, y + h)
        pdf.set_text_color(*INK)
        pdf.set_y(y + h + 0.8)

    if pdf.get_y() + 18 > page_bottom:
        pdf.add_page()
    header()
    if not rows:
        pdf.set_font("Helvetica", "I", font_size)
        pdf.set_text_color(*MUTED)
        pdf.cell(total_w, 7, _safe(empty))
        pdf.ln(8)
        pdf.set_text_color(*INK)
        return

    for row in rows:
        cells = [str(c) if c is not None else "" for c in row]
        heights = [
            _measure(pdf, text, widths[i] - 2 * pad_x, line_h, font_size)
            for i, text in enumerate(cells)
        ]
        row_h = max(heights) + 2 * pad_y
        if pdf.get_y() + row_h > page_bottom:
            pdf.add_page()
            header()
        y = pdf.get_y()
        x = pdf.l_margin
        for i, text in enumerate(cells):
            pdf.set_xy(x + pad_x, y + pad_y)
            pdf.set_font("Helvetica", "", font_size)
            pdf.set_text_color(*INK)
            pdf.multi_cell(
                widths[i] - 2 * pad_x, line_h, _safe(text), align=aligns[i]
            )
            x += widths[i]
        pdf.set_draw_color(*LINE)
        pdf.set_line_width(0.15)
        pdf.line(pdf.l_margin, y + row_h, pdf.l_margin + total_w, y + row_h)
        pdf.set_xy(pdf.l_margin, y + row_h)
    pdf.ln(2.5)


def _section(pdf: FPDF, title: str) -> None:
    if pdf.get_y() + 20 > pdf.h - pdf.b_margin - 8:
        pdf.add_page()
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_text_color(*INK)
    pdf.cell(0, 7, _safe(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.65)
    y = pdf.get_y()
    pdf.line(pdf.l_margin, y, pdf.l_margin + 16, y)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.2)
    pdf.set_y(y + 2.6)
    pdf.set_text_color(*INK)


def _note(pdf: FPDF, text: str) -> None:
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 5, _safe(text), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)


def _bullets(pdf: FPDF, lines: list[str], empty: str = "Sin datos en este periodo.") -> None:
    if not lines:
        _note(pdf, empty)
        return
    for line in lines:
        if pdf.get_y() + 6 > pdf.h - pdf.b_margin - 8:
            pdf.add_page()
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*INK)
        pdf.multi_cell(0, 5, _safe(f"•  {line}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1.5)


def _kpis(pdf: FPDF, items: list[tuple[str, str]]) -> None:
    gap = 3.5
    n = len(items)
    total_w = pdf.w - pdf.l_margin - pdf.r_margin
    w = (total_w - gap * (n - 1)) / n
    y = pdf.get_y()
    h = 19
    for i, (label, value) in enumerate(items):
        x = pdf.l_margin + i * (w + gap)
        pdf.set_fill_color(*SOFT)
        pdf.set_draw_color(*LINE)
        pdf.set_line_width(0.2)
        pdf.rect(x, y, w, h, style="DF")
        pdf.set_xy(x + 3.2, y + 3.2)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(*MUTED)
        pdf.cell(w - 6.4, 4.2, _safe(label))
        pdf.set_xy(x + 3.2, y + 8.6)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*INK)
        # ajustar el tamaño si el importe es largo
        size = 12 if len(value) <= 11 else 10
        pdf.set_font("Helvetica", "B", size)
        pdf.cell(w - 6.4, 7, _safe(value))
    pdf.set_xy(pdf.l_margin, y + h + 4)


def render_monthly_report(data: dict) -> bytes:
    currency = data["currency"]
    month_label = data["month_label"]
    generated = data["generated_at"].astimezone(timezone.utc)
    pdf = _ReportPDF(
        f"{data['family_name']} · Informe mensual · {month_label.capitalize()}"
    )
    pdf.alias_nb_pages()
    pdf.set_margins(16, 14, 16)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    # Cabecera
    pdf.set_font("Helvetica", "B", 19)
    pdf.set_text_color(*INK)
    pdf.cell(0, 9, _safe(data["family_name"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(*ACCENT)
    pdf.cell(
        0, 6,
        _safe(f"Informe mensual · {month_label.capitalize()}"),
        new_x="LMARGIN", new_y="NEXT",
    )
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*MUTED)
    pdf.cell(
        0, 5,
        _safe(f"Generado el {generated:%d/%m/%Y a las %H:%M} UTC"),
        new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(1.5)
    y = pdf.get_y()
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.3)
    pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
    pdf.set_y(y + 4)

    fin = data["finance"]
    tasks = data["tasks"]
    points = data["points"]
    home = data["home"]

    _kpis(pdf, [
        ("Gastos", fmt_money(fin["expense"], currency)),
        ("Ingresos", fmt_money(fin["income"], currency)),
        ("Balance", fmt_money(fin["balance"], currency)),
        ("Puntos ganados", f"+{points['earned']}"),
    ])
    _note(
        pdf,
        f"Tareas completadas: {tasks['done_tasks']} · Compras marcadas: {tasks['done_shopping']}"
        f" · Puntos gastados: {points['spent']} · Cupones usados: {len(points['coupons'])}"
        f" · Citas médicas: {len(home['appointments'])}",
    )

    # ---- Finanzas ----
    _section(pdf, "Finanzas")
    _note(
        pdf,
        f"Este mes se registraron {fin['expense_count']} gastos "
        f"({fmt_money(fin['expense'], currency)}) y {fin['income_count']} ingresos "
        f"({fmt_money(fin['income'], currency)}). "
        f"Resultado: {fmt_money(fin['balance'], currency)}.",
    )
    rows = []
    for cat in fin["by_category"]:
        if cat["limit"] is not None:
            budget = fmt_money(cat["limit"], currency)
            if cat["over"]:
                status = f"Excedido ({cat['budget_pct']}%)"
            elif cat["budget_pct"]:
                status = f"{cat['budget_pct']}% usado"
            else:
                status = "Sin gasto"
        else:
            budget = "—"
            status = "—"
        rows.append([
            cat["category"],
            fmt_money(cat["amount"], currency),
            f"{cat['share']}%" if cat["share"] else "—",
            budget,
            status,
        ])
    _table(
        pdf,
        ["Categoría", "Gasto", "Peso", "Presupuesto", "Estado"],
        rows,
        [58, 32, 20, 32, 36],
        ["L", "R", "R", "R", "L"],
    )
    if fin["expense_by_member"]:
        _note(
            pdf,
            "Gastos por miembro: "
            + " · ".join(
                f"{row['name']} {fmt_money(row['amount'], currency)}"
                for row in fin["expense_by_member"]
            ),
        )

    # ---- Tareas ----
    _section(pdf, "Tareas y listas")
    _note(
        pdf,
        f"Tareas completadas: {tasks['done_tasks']} · Compras marcadas: "
        f"{tasks['done_shopping']} · Tareas pendientes ahora: {tasks['pending_tasks']}",
    )
    if tasks["by_member"]:
        _table(
            pdf,
            ["Miembro", "Tareas completadas"],
            [[row["name"], str(row["count"])] for row in tasks["by_member"]],
            [120, 58],
            ["L", "R"],
        )
    else:
        _note(pdf, "Nadie completó tareas de listas este mes.")

    # ---- Puntos y recompensas ----
    _section(pdf, "Puntos y recompensas")
    _note(
        pdf,
        f"Puntos ganados: +{points['earned']} · Puntos gastados: {points['spent']} "
        f"· Diferencia: {points['net']:+d}",
    )
    _table(
        pdf,
        ["Miembro", "Ganados", "Gastados", "Neto", "Saldo actual"],
        [
            [
                row["name"],
                f"+{row['earned']}" if row["earned"] else "0",
                f"-{row['spent']}" if row["spent"] else "0",
                f"{row['net']:+d}" if row["net"] else "0",
                f"{row['balance']} pts",
            ]
            for row in points["by_member"]
        ],
        [62, 26, 26, 26, 38],
        ["L", "R", "R", "R", "R"],
    )
    if points["achievements"]:
        _note(pdf, "Logros desbloqueados:")
        _bullets(pdf, [
            f"{row['member_name']} desbloqueó «{row['title']}» (+{row['points']} pts)"
            for row in points["achievements"]
        ])
    if points["challenges"]:
        _note(pdf, "Retos superados:")
        _bullets(pdf, [
            f"{row['member_name']} superó «{row['title']}» (+{row['points']} pts)"
            for row in points["challenges"]
        ])
    if points["coupons"]:
        _note(pdf, "Cupones usados:")
        _bullets(pdf, [
            f"{row['member_name']}: {row['title']}"
            + (f" ({row['cost']} pts)" if row["cost"] else "")
            for row in points["coupons"]
        ])
    if points["gifts"]:
        _note(
            pdf,
            f"Regalos: {len(points['gifts'])} · {points['gift_points']} pts regalados",
        )
        _bullets(pdf, [
            f"{row['sender_name']} regaló {row['amount']} pts a {row['recipient_name']}"
            for row in points["gifts"]
        ])
    if not (
        points["achievements"] or points["challenges"] or points["coupons"] or points["gifts"]
    ):
        _note(pdf, "Sin logros, retos, cupones ni regalos este mes.")

    # ---- Hogar y salud ----
    _section(pdf, "Hogar y salud")
    if home["maintenance"]:
        _note(
            pdf,
            f"Mantenimiento: {len(home['maintenance'])} tareas realizadas"
            + (
                f" · {fmt_money(home['maintenance_total'], currency)} en total"
                if home["maintenance_total"]
                else ""
            ),
        )
        _bullets(pdf, [
            f"{row['title']} — {fmt_date(row['day'])}"
            + (f" · {fmt_money(row['cost'], currency)}" if row["cost"] else "")
            for row in home["maintenance"]
        ])
    elif home["expiries"]:
        _note(pdf, "Sin mantenimiento registrado; vencimientos del mes:")
    if home["expiries"]:
        _note(pdf, "Vencimientos del mes:")
        _table(
            pdf,
            ["Fecha", "Elemento", "Tipo", "Detalle"],
            [
                [
                    fmt_date(row["day"]),
                    row["title"],
                    row["category"],
                    row["detail"] or "—",
                ]
                for row in home["expiries"]
            ],
            [24, 68, 36, 50],
            ["L", "L", "L", "L"],
        )
    if home["appointments"]:
        _note(pdf, "Citas médicas:")
        _table(
            pdf,
            ["Fecha", "Miembro", "Motivo", "Lugar"],
            [
                [
                    f"{row['at']:%d/%m %H:%M}",
                    row["member_name"],
                    row["title"],
                    row["place"] or "—",
                ]
                for row in home["appointments"]
            ],
            [28, 44, 62, 44],
            ["L", "L", "L", "L"],
        )
    if home["debt_payments"]:
        _note(
            pdf,
            f"Abonos a deudas: {len(home['debt_payments'])} · "
            f"{fmt_money(home['debt_paid_total'], currency)}",
        )
        _bullets(pdf, [
            f"{row['title']} — {fmt_date(row['day'])} · "
            f"{fmt_money(row['amount'], currency)}"
            for row in home["debt_payments"]
        ])
    if home["followups_done"]:
        _note(pdf, f"Seguimientos médicos completados: {home['followups_done']}")
    if not (
        home["maintenance"]
        or home["expiries"]
        or home["appointments"]
        or home["debt_payments"]
        or home["followups_done"]
    ):
        _note(pdf, "Sin movimientos del hogar ni citas médicas este mes.")

    return bytes(pdf.output())


def build_monthly_report(session, viewer: Member, year: int, month: int) -> bytes:
    data = monthly_summary(session, viewer, year, month)
    return render_monthly_report(data)
