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
    calendar_token: str = Field(default="", index=True)  # suscripción ICS estable
    is_admin: bool = False
    birthday: Optional[date] = None  # ISO date; powers birthday reminders
    created_at: datetime = Field(default_factory=utcnow)


def full_name(member: "Member") -> str:
    # last_name puede ser None en miembros antiguos: no debe imprimirse "None"
    return f"{member.name or ''} {member.last_name or ''}".strip()

class AuthSession(SQLModel, table=True):
    """Sesión iniciada (JWT con jti) para listar y cerrar dispositivos."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    jti: str = Field(unique=True, index=True)
    device: str = ""
    user_agent: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    revoked_at: Optional[datetime] = None


class PushSubscription(SQLModel, table=True):
    """Web Push subscription per browser/device."""

    id: Optional[int] = Field(default=None, primary_key=True)
    endpoint: str = Field(unique=True)
    p256dh: str
    auth: str
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class NotifyMute(SQLModel, table=True):
    """Tipo de aviso silenciado por un miembro (ausencia de fila = activo)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    area: str = Field(index=True)


class FcmToken(SQLModel, table=True):
    """Token de Firebase Cloud Messaging (app Android nativa)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    token: str = Field(unique=True, index=True)
    created_at: datetime = Field(default_factory=utcnow)


class PantryItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    location: str = "Despensa"  # "Despensa" | "Nevera" | "Congelador"
    quantity: str = ""
    expires: Optional[date] = None
    image: str = ""  # filename under data/media/pantry
    member_id: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class PantryConsumption(SQLModel, table=True):
    """Histórico de la despensa: quién se comió qué y cuándo."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    location: str = "Despensa"
    quantity: str = ""
    image: str = ""  # foto que tenía el producto al consumirse
    member_id: int = Field(foreign_key="member.id")
    consumed_at: datetime = Field(default_factory=utcnow)


class DebtPerson(SQLModel, table=True):
    """Persona fuera de la app (banco, tarjeta, amigo…) que presta o debe."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class Debt(SQLModel, table=True):
    """IOUs between members or external people (banco, tarjeta, amistad).
    Supports partial payments, due dates, installments (meses sin intereses)
    and kinds (familiar, prestamo, tarjeta, meses, servicio)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    lender_id: Optional[int] = Field(default=None, foreign_key="member.id")
    debtor_id: Optional[int] = Field(default=None, foreign_key="member.id")
    lender_person_id: Optional[int] = Field(default=None, foreign_key="debtperson.id")
    debtor_person_id: Optional[int] = Field(default=None, foreign_key="debtperson.id")
    amount: float
    description: str = ""
    kind: str = "familiar"  # familiar | prestamo | tarjeta | meses | servicio
    installments: int = 0  # compras a meses sin intereses (0 = no aplica)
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


class BoardGame(SQLModel, table=True):
    """Juego de mesa del inventario familiar (datos de BGG o añadido a mano)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    bgg_id: Optional[int] = Field(default=None, index=True)
    year: Optional[int] = None
    image: str = ""  # URL de BGG o /api/media/games/<fichero>
    thumbnail: str = ""
    min_players: int = 0
    max_players: int = 0
    playing_time: int = 0  # minutos aproximados
    collection: str = "owned"  # owned | other | wishlist
    score_sheet: str = ""  # hoja de puntos (vacío = detectar por título/BGG)
    cost: Optional[float] = None  # cuánto me costó
    new_value: Optional[float] = None  # en cuánto está nuevo
    notes: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class GamePlayer(SQLModel, table=True):
    """Jugador de juegos de mesa: miembro de la familia o invitado externo."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    name: str
    created_at: datetime = Field(default_factory=utcnow)


class GameSession(SQLModel, table=True):
    """Partida de un juego de mesa con sus jugadores y puntuaciones."""

    id: Optional[int] = Field(default=None, primary_key=True)
    game_id: int = Field(foreign_key="boardgame.id", index=True)
    played_at: datetime = Field(default_factory=utcnow, index=True)
    location: str = ""
    duration_minutes: int = 0
    notes: str = ""
    image: str = ""  # foto de la partida en /api/media/games/<fichero>
    winner_rule: str = "highest"  # highest | lowest
    sheet: str = ""  # hoja de puntos usada (p. ej. seven-wonders-duel)
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class GameScore(SQLModel, table=True):
    """Puntuación de un jugador en una partida."""

    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="gamesession.id", index=True)
    player_id: int = Field(foreign_key="gameplayer.id", index=True)
    score: float = 0.0
    details: str = "{}"  # JSON: desglose de la hoja de puntos / victoria instantánea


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
    private: bool = False  # solo lo ve quien lo creó
    show_on_wall: bool = False  # publicar en el muro de Inicio
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class AppointmentPhoto(SQLModel, table=True):
    """Foto de una cita médica (receta, indicaciones, comprobante…)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    appointment_id: int = Field(foreign_key="appointment.id", index=True)
    filename: str
    caption: str = ""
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
    private: bool = False  # solo lo ve quien lo creó
    show_on_wall: bool = False  # publicar en el muro de Inicio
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
    private: bool = False  # solo lo ve quien lo creó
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
    private: bool = False  # solo lo ve quien lo creó
    show_on_wall: bool = False  # publicar en el muro de Inicio
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)



class MedicalDiet(SQLModel, table=True):
    """Dieta elegida para un miembro: tipo (catálogo) y notas/restricciones."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True, unique=True)
    diet_type: str = "omnivora"
    notes: str = ""
    updated_by: int = Field(foreign_key="member.id")
    updated_at: datetime = Field(default_factory=utcnow)


class MedicalDietFile(SQLModel, table=True):
    """Dieta del bariatra subida por la familia (PDF o foto)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    title: str = ""
    original_name: str = ""
    filename: str = Field(index=True)
    mime: str = ""
    size: int = 0
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class MedicalPending(SQLModel, table=True):
    """Cita pendiente sin fecha o tema médico por resolver (para preguntar/buscar)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    kind: str = "tema"  # cita | tema
    title: str
    doctor: str = ""
    place: str = ""
    notes: str = ""
    done: bool = False
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    done_at: Optional[datetime] = None


class FollowUp(SQLModel, table=True):
    """Seguimiento médico: consulta, receta, tratamiento o control."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)  # the patient
    kind: str = "consulta"  # consulta | receta | tratamiento | control | otro
    title: str
    doctor: str = ""
    place: str = ""
    day: date = Field(default_factory=date.today)
    notes: str = ""
    next_date: Optional[date] = None  # siguiente cita / control
    status: str = "pending"  # pending | done | cancelled
    private: bool = False
    show_on_wall: bool = False  # publicar en el muro de Inicio
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class FollowUpPhoto(SQLModel, table=True):
    """Foto de un seguimiento (receta, indicaciones, resultados…)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    followup_id: int = Field(foreign_key="followup.id", index=True)
    filename: str
    caption: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class FirstAidItem(SQLModel, table=True):
    """Elemento del botiquín de casa (medicamento, material, instrumental…)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    category: str = "medicamento"  # medicamento | material | instrumental | otro
    uses: str = ""  # para qué sirve
    quantity: str = ""
    location: str = ""
    expires_at: Optional[date] = None
    notes: str = ""
    image: str = ""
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
    source_type: str = ""  # "" | "appointment" | "followup" (evento generado desde Salud)
    source_id: Optional[int] = None
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class TaskList(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    kind: str = "todo"  # "shopping" | "todo"
    rotates: bool = False  # chore rotation: "rotate shift" assigns pending to next member
    rotation_index: int = 0
    position: int = 0  # orden manual en el menú de listas
    private: bool = False  # solo la ve quien la creó
    points_enabled: bool = False  # las tareas completadas dan puntos
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)  # última actividad (recordatorio)


class ListItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    list_id: int = Field(foreign_key="tasklist.id", index=True)
    text: str
    done: bool = False
    status: str = "todo"  # kanban: "todo" | "doing" | "done"
    member_id: Optional[int] = Field(default=None, foreign_key="member.id")
    position: int = 0
    points: int = 0  # puntos que otorga al completarse
    awarded_points: int = 0  # puntos ya abonados (para revertir al reabrir)
    awarded_to: Optional[int] = Field(default=None, foreign_key="member.id")
    done_by: Optional[int] = Field(default=None, foreign_key="member.id")  # quién lo completó
    done_at: Optional[datetime] = None  # cuándo se marcó como hecho
    due_date: Optional[date] = None  # fecha límite opcional (tareas)
    deleted_at: Optional[datetime] = None  # borrado suave (se archiva tras N días)
    archived_at: Optional[datetime] = None  # ya está en el archivo de la lista
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class PointEntry(SQLModel, table=True):
    """Movimiento del libro de puntos (saldo = suma de movimientos)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    delta: int
    reason: str = ""
    kind: str = "task"  # task_done | task_reopen | adjustment | coupon…
    ref_type: str = ""  # list_item | coupon…
    ref_id: Optional[int] = None
    created_by: Optional[int] = Field(default=None, foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow, index=True)


class CouponTemplate(SQLModel, table=True):
    """Cupón del catálogo familiar gestionado por el administrador."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    description: str = ""
    kind: str = "reward"  # reward (recompensa personal) | favor
    cost: int = 10
    image: str = ""  # ruta relativa dentro de data/media (p. ej. coupons/x.jpg)
    fulfiller_id: Optional[int] = Field(default=None, foreign_key="member.id")
    active: bool = True
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Coupon(SQLModel, table=True):
    """Cupón emitido: comprado del catálogo o solicitado a medida."""

    id: Optional[int] = Field(default=None, primary_key=True)
    template_id: Optional[int] = Field(default=None, foreign_key="coupontemplate.id")
    title: str
    description: str = ""
    kind: str = "reward"  # reward | favor
    cost: int = 0
    image: str = ""
    member_id: int = Field(foreign_key="member.id", index=True)  # dueño / beneficiario
    created_by: int = Field(foreign_key="member.id")  # quien lo compró o solicitó
    fulfiller_id: Optional[int] = Field(default=None, foreign_key="member.id", index=True)
    status: str = "pending"  # pending | active | fulfilled | completed | rejected | cancelled | expired
    is_custom: bool = False
    resolution_note: str = ""
    resolved_by: Optional[int] = Field(default=None, foreign_key="member.id")
    accepted_at: Optional[datetime] = None
    fulfilled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    completed_by: Optional[int] = Field(default=None, foreign_key="member.id")
    cancelled_at: Optional[datetime] = None
    refunded_at: Optional[datetime] = None
    refunded_points: int = 0
    created_at: datetime = Field(default_factory=utcnow, index=True)


class AchievementUnlock(SQLModel, table=True):
    """Logro automático desbloqueado por un miembro (una sola vez)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    key: str = Field(index=True)  # clave del catálogo ACHIEVEMENTS
    awarded_points: int = 0
    unlocked_at: datetime = Field(default_factory=utcnow, index=True)


class Challenge(SQLModel, table=True):
    """Reto familiar temporal con meta y recompensa en puntos."""

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    description: str = ""
    metric: str = "tasks"  # tasks | task_points | coupons | gift_points
    target: int = 5
    reward_points: int = 10
    starts_at: date = Field(default_factory=date.today)
    ends_at: date = Field(default_factory=date.today)
    active: bool = True
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ChallengeAward(SQLModel, table=True):
    """Recompensa entregada a un miembro por superar un reto."""

    id: Optional[int] = Field(default=None, primary_key=True)
    challenge_id: int = Field(foreign_key="challenge.id", index=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    points: int = 0
    awarded_at: datetime = Field(default_factory=utcnow, index=True)


class Gift(SQLModel, table=True):
    """Regalo de puntos entre miembros de la familia, con mensaje opcional."""

    id: Optional[int] = Field(default=None, primary_key=True)
    sender_id: int = Field(foreign_key="member.id", index=True)
    recipient_id: int = Field(foreign_key="member.id", index=True)
    amount: int = 0
    message: str = ""
    created_at: datetime = Field(default_factory=utcnow, index=True)


class ListItemNote(SQLModel, table=True):
    """Seguimiento de un elemento de lista (nota con autor y fecha)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    item_id: int = Field(foreign_key="listitem.id", index=True)
    member_id: int = Field(foreign_key="member.id")
    text: str
    created_at: datetime = Field(default_factory=utcnow)


class ActivityComment(SQLModel, table=True):
    """Comentario en una actividad del muro de Inicio."""

    id: Optional[int] = Field(default=None, primary_key=True)
    activity_key: str = Field(index=True)
    member_id: int = Field(foreign_key="member.id")
    text: str
    created_at: datetime = Field(default_factory=utcnow)

class ActivityReaction(SQLModel, table=True):
    """Reacción (emoji) de un miembro a una actividad del muro."""

    id: Optional[int] = Field(default=None, primary_key=True)
    activity_key: str = Field(index=True)
    member_id: int = Field(foreign_key="member.id")
    emoji: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Recipe(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    ingredients: str = ""  # one ingredient per line
    steps: str = ""
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)


class RecipePhoto(SQLModel, table=True):
    """Foto de una receta (resultado final o detalle importante)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    recipe_id: int = Field(foreign_key="recipe.id", index=True)
    filename: str
    caption: str = ""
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


class ExpenseCategory(SQLModel, table=True):
    """Categorías de gasto definidas por la familia."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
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
    list_archive_days: int = 7  # días antes de archivar hechos/eliminados de listas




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
    place: str = ""  # nombre del sitio (geocodificación inversa, solo servidor)
    updated_at: datetime = Field(default_factory=utcnow)


class NotificationLog(SQLModel, table=True):
    """Marca de un recordatorio ya enviado (evita repetirlo)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(unique=True, index=True)
    sent_at: datetime = Field(default_factory=utcnow)


class Board(SQLModel, table=True):
    """Tablero de foco personal: varios por miembro, opcionalmente compartidos."""

    id: Optional[int] = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="member.id", index=True)
    name: str
    position: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class BoardShare(SQLModel, table=True):
    """Miembro que puede ver (solo lectura) un tablero ajeno."""

    id: Optional[int] = Field(default=None, primary_key=True)
    board_id: int = Field(foreign_key="board.id", index=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    created_at: datetime = Field(default_factory=utcnow)


class BoardPin(SQLModel, table=True):
    """Elemento fijado en un tablero: nota, lista, receta, salud o dieta."""

    id: Optional[int] = Field(default=None, primary_key=True)
    board_id: int = Field(foreign_key="board.id", index=True)
    kind: str = "note"  # note | list | recipe | medical_pending | diet | followup | appointment | medical_study | document | medication | contact | first_aid | event | birthday | link | photo | task
    ref_id: Optional[int] = None
    ref_key: str = ""  # id externo (documentos de Papra)
    title: str = ""
    body: str = ""
    position: int = 0
    created_by: int = Field(foreign_key="member.id")
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class HiddenView(SQLModel, table=True):
    """Sección del menú oculta para un miembro (ausencia de fila = visible)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    member_id: int = Field(foreign_key="member.id", index=True)
    view: str = Field(index=True)
