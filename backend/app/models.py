from datetime import date, datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Member(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    last_name: str = ""
    username: str = Field(unique=True, index=True)
    password_hash: str
    color: str  # hex color used across the calendar / lists
    avatar: str = ""  # filename under data/media; shown instead of the initial
    is_admin: bool = False
    birthday: Optional[date] = None  # ISO date; powers birthday reminders
    created_at: datetime = Field(default_factory=utcnow)


def full_name(member: "Member") -> str:
    # last_name puede ser None en miembros antiguos: no debe imprimirse "None"
    return f"{member.name or ''} {member.last_name or ''}".strip()


class PushSubscription(SQLModel, table=True):
    """Web Push subscription per browser/device."""

    id: Optional[int] = Field(default=None, primary_key=True)
    endpoint: str = Field(unique=True)
    p256dh: str
    auth: str
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class PantryItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    location: str = "Despensa"  # "Despensa" | "Nevera" | "Congelador"
    quantity: str = ""
    expires: Optional[date] = None
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Debt(SQLModel, table=True):
    """IOUs between members: lender paid, debtor owes. Supports partial
    payments, due dates and a kind (family, loan, card, service)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    lender_id: int = Field(foreign_key="member.id")
    debtor_id: int = Field(foreign_key="member.id")
    amount: float
    description: str = ""
    kind: str = "familiar"  # familiar | prestamo | tarjeta | servicio
    notes: str = ""
    due_date: Optional[date] = None
    settled: bool = False
    day: date = Field(default_factory=date.today)
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class DebtPayment(SQLModel, table=True):
    """Partial payment (abono) against a debt."""

    id: Optional[int] = Field(default=None, primary_key=True)
    debt_id: int = Field(index=True, foreign_key="debt.id")
    amount: float
    day: date = Field(default_factory=date.today)
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MaintenanceItem(SQLModel, table=True):
    """Recurring house/car upkeep: next due = last_done + interval_days."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    category: str = "casa"  # casa | coche | jardin | clima | otro
    interval_days: int = 30
    last_done: Optional[date] = None
    notes: str = ""
    provider: str = ""  # técnico / empresa
    cost: Optional[float] = None  # último coste
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    image: str = ""  # foto del recibo / trabajo
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MaintenanceLog(SQLModel, table=True):
    """One completed maintenance job (historial)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    item_id: int = Field(index=True, foreign_key="maintenanceitem.id")
    day: date = Field(default_factory=date.today)
    cost: Optional[float] = None
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Appointment(SQLModel, table=True):
    """Medical appointment for a family member."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id")  # the patient
    title: str  # specialty or reason (Ej. Pediatría, Analítica)
    doctor: str = ""
    place: str = ""
    at: datetime = Field(index=True)
    status: str = "scheduled"  # "scheduled" | "done" | "cancelled"
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MedicalEntry(SQLModel, table=True):
    """One entry of the medical record (expediente) of a member."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    kind: str = "nota"  # "alergia" | "condicion" | "medicacion" | "vacuna" | "nota"
    title: str
    detail: str = ""
    day: Optional[date] = None  # when it was diagnosed / started / applied
    dose: str = ""  # medicación: dosis (Ej. 500 mg)
    frequency: str = ""  # medicación: pauta (Ej. cada 8 h)
    end_date: Optional[date] = None  # fin del tratamiento / próxima dosis
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MedicalVital(SQLModel, table=True):
    """Health measurement (signos vitales) for a member."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    kind: str = "peso"  # peso | talla | presion | glucosa | temperatura | pulso | saturacion
    value: float
    value2: Optional[float] = None  # presión diastólica
    day: date = Field(default_factory=date.today)
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MedicalStudy(SQLModel, table=True):
    """Medical study (análisis, radiografía, ecografía…) scanned into Papra.

    The file lives in Papra (OCR + full-text); this row keeps the metadata and
    links it to the member so the app can list and download it.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    kind: str = "analisis"  # analisis | radiografia | ecografia | resonancia | tomografia | otro
    title: str
    day: Optional[date] = None
    provider: str = ""  # laboratorio / clínica
    notes: str = ""
    papra_id: str = ""  # id del documento en Papra
    filename: str = ""  # nombre original del archivo
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


HOME_CATEGORIES = (
    "vehiculo",        # 🚗 day_expires = vencimiento del seguro
    "electrodomestico",# 🔌 day_expires = fin de garantía
    "mueble",          # 🛋️
    "suscripcion",     # 💳 day_expires = próxima renovación
    "poliza",          # 🛡️ day_expires = vencimiento de la póliza
    "mascota",         # 🐾
)


class HomeItem(SQLModel, table=True):
    """Generic home registry: vehicles, assets, subscriptions, policies, pets."""

    id: Optional[int] = Field(default=None, primary_key=True)
    category: str = Field(index=True)
    title: str
    provider: str = ""  # aseguradora / proveedor / veterinario
    detail: str = ""
    cost: Optional[float] = None
    day_start: Optional[date] = None    # compra / alta / nacimiento (mascota)
    day_expires: Optional[date] = None  # vencimiento (seguro, garantía, renovación…)
    image: str = ""                     # foto (inventario, póliza, mascota…)
    location: str = ""                  # inventario: dónde se guarda
    loaned_to: str = ""                 # inventario: prestado a
    loaned_at: Optional[date] = None    # inventario: desde cuándo está prestado
    last_service_at: Optional[date] = None  # vehículo: último servicio
    last_service_note: str = ""             # vehículo: notas del servicio
    warranty_months: int = 0            # póliza/garantía: fin = compra + N meses
    cycle: str = ""                     # suscripción: "" | mensual | trimestral | anual
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class HomeRecord(SQLModel, table=True):
    """Sub-records of a home item: vehicle services/fines/payments, pet
    vaccinations and follow-ups."""

    id: Optional[int] = Field(default=None, primary_key=True)
    home_item_id: int = Field(index=True, foreign_key="homeitem.id")
    kind: str  # servicio | multa | pago | vacuna | seguimiento | otro
    title: str
    day: Optional[date] = None
    amount: Optional[float] = None
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Event(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    notes: str = ""
    start_at: datetime  # stored as naive local datetime (family-friendly)
    end_at: datetime
    all_day: bool = False
    # null member_id = the whole family
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    recurrence: str = ""  # "" | "daily" | "weekly" | "biweekly" | "monthly" | "yearly"
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class TaskList(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    kind: str = "todo"  # "shopping" | "todo"
    rotates: bool = False  # chore rotation: "rotate shift" assigns pending to next member
    rotation_index: int = 0
    position: int = 0  # orden manual en el menú de listas
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)  # última actividad (recordatorio)


class ListItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    list_id: int = Field(foreign_key="tasklist.id", index=True)
    text: str
    done: bool = False
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    position: int = 0
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Recipe(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    ingredients: str = ""  # one ingredient per line
    steps: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MealEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    day: date = Field(index=True)  # ISO date of the planned meal
    slot: str = "lunch"  # "breakfast" | "lunch" | "dinner"
    recipe_id: Optional[int] = Field(default=None, foreign_key="recipe.id")
    note: str = ""  # free text when no recipe is chosen
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    text: str
    member_id: int = Field(foreign_key="member.id")
    to_id: Optional[int] = Field(default=None, foreign_key="member.id")  # None = familia
    created_at: datetime = Field(default_factory=utcnow)


class Photo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str = Field(unique=True)  # stored name under data/media
    thumb: str = ""  # generated thumbnail filename (images only)
    caption: str = ""
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Expense(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    amount: float
    category: str = "General"
    day: date = Field(index=True)
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")  # who paid
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Income(SQLModel, table=True):
    """Family income: salaries, extras, refunds…"""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    amount: float
    day: date = Field(index=True)
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class BudgetLimit(SQLModel, table=True):
    """Monthly spending limit per category (presupuesto)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    category: str = Field(unique=True)
    monthly_amount: float


class Contact(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    relation: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class FamilyFile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str = Field(unique=True)  # stored name under data/files
    original_name: str
    folder: str = Field(default="General", index=True)
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Setting(SQLModel, table=True):
    """Singleton row (id=1) with family-wide configuration."""

    id: Optional[int] = Field(default=None, primary_key=True)
    family_name: str = "Mi Familia"
    currency: str = "$"  # symbol used everywhere amounts are shown
    theme: str = "dark"  # "dark" | "light"
    allow_registration: bool = False  # admin can open self-registration for members
    reminder_days: int = 7  # avisar de vencimientos con esta antelacion
    list_reminder_day: str = ""  # YYYY-MM-DD del último aviso de lista parada




class ScheduleEntry(SQLModel, table=True):
    """Weekly schedule block (horario). week "all" applies to A and B."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    week: str = "all"  # all | A | B
    weekday: int = Field(index=True)  # 0 = lunes … 6 = domingo
    start_time: str = "08:00"
    end_time: str = ""
    title: str
    place: str = ""
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MemberLocation(SQLModel, table=True):
    """Last shared location of a member (mapa)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", unique=True, index=True)
    lat: float
    lng: float
    label: str = ""
    updated_at: datetime = Field(default_factory=utcnow)


class NotificationLog(SQLModel, table=True):
    """Marca de un recordatorio ya enviado (evita repetirlo)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(unique=True, index=True)
    sent_at: datetime = Field(default_factory=utcnow)
