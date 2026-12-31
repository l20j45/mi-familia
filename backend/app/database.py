from pathlib import Path
import os

from sqlmodel import Session, SQLModel, create_engine

DATA_DIR = Path(os.environ.get("FAMILYWALL_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("FAMILYWALL_DB", f"sqlite:///{DATA_DIR / 'app.db'}")

_IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 15} if _IS_SQLITE else {},
)

if _IS_SQLITE:
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _connection_record):
        """WAL permite leer mientras otro escribe; busy_timeout evita bloqueos."""
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()


def init_db() -> None:
    from app import models  # noqa: F401  (ensure tables are registered)

    SQLModel.metadata.create_all(engine)
    _migrate()


def _migrate() -> None:
    """Lightweight column additions for tables created by older versions."""
    added = {
        "event": {
            "recurrence": "VARCHAR",
            "source_type": "VARCHAR NOT NULL DEFAULT ''",
            "source_id": "INTEGER",
        },
        "tasklist": {
            "rotates": "BOOLEAN",
            "rotation_index": "INTEGER",
            "position": "INTEGER NOT NULL DEFAULT 0",
            "updated_at": "DATETIME",
            "private": "BOOLEAN NOT NULL DEFAULT 0",
            "points_enabled": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "photo": {"thumb": "VARCHAR"},
        "memberlocation": {"place": "VARCHAR NOT NULL DEFAULT ''"},
        "appointment": {"show_on_wall": "BOOLEAN NOT NULL DEFAULT 0"},
        "medicalentry": {"show_on_wall": "BOOLEAN NOT NULL DEFAULT 0"},
        "medicalstudy": {"show_on_wall": "BOOLEAN NOT NULL DEFAULT 0"},
        "followup": {
            "show_on_wall": "BOOLEAN NOT NULL DEFAULT 0",
            "status": "VARCHAR NOT NULL DEFAULT 'pending'",
        },
        "boardpin": {"ref_key": "VARCHAR NOT NULL DEFAULT ''"},
    }
    fresh_cols: set[tuple[str, str]] = set()
    with engine.connect() as conn:
        for table, cols in added.items():
            present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if not present:
                continue  # fresh DB: create_all already has the full schema
            for col, sqltype in cols.items():
                if col not in present:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {sqltype}")
                    fresh_cols.add((table, col))
        if ("tasklist", "points_enabled") in fresh_cols:
            # Las listas de tareas existentes empiezan dando puntos; compras no.
            conn.exec_driver_sql(
                "UPDATE tasklist SET points_enabled = 1 WHERE kind = 'todo'"
            )
        # listitem.status (kanban): pendientes / haciendo / hechos
        item_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(listitem)")}
        if item_cols:
            if "status" not in item_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE listitem ADD COLUMN status VARCHAR NOT NULL DEFAULT 'todo'"
                )
            if "done_at" not in item_cols:
                conn.exec_driver_sql("ALTER TABLE listitem ADD COLUMN done_at DATETIME")
            if "deleted_at" not in item_cols:
                conn.exec_driver_sql("ALTER TABLE listitem ADD COLUMN deleted_at DATETIME")
            if "archived_at" not in item_cols:
                conn.exec_driver_sql("ALTER TABLE listitem ADD COLUMN archived_at DATETIME")
            if "due_date" not in item_cols:
                conn.exec_driver_sql("ALTER TABLE listitem ADD COLUMN due_date DATE")
            # Fase 1 de puntos: valor de la tarea, lo abonado y quién la hizo.
            for col, sqltype in {
                "points": "INTEGER NOT NULL DEFAULT 0",
                "awarded_points": "INTEGER NOT NULL DEFAULT 0",
                "awarded_to": "INTEGER",
                "done_by": "INTEGER",
            }.items():
                if col not in item_cols:
                    conn.exec_driver_sql(f"ALTER TABLE listitem ADD COLUMN {col} {sqltype}")
            # los hechos de antes del tablero pasan a 'done'
            conn.exec_driver_sql(
                "UPDATE listitem SET status = 'done' WHERE done = 1 AND status = 'todo'"
            )
            # un hecho antiguo sin fecha de finalización toma la de creación
            conn.exec_driver_sql(
                "UPDATE listitem SET done_at = created_at WHERE done = 1 AND done_at IS NULL"
            )
        # tasklist.updated_at en instalaciones viejas: arrancar desde created_at
        tasklist_cols = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(tasklist)")
        }
        if "updated_at" in tasklist_cols:
            conn.exec_driver_sql(
                "UPDATE tasklist SET updated_at = created_at WHERE updated_at IS NULL"
            )
        # member.birthday / last_name / avatar (older installs)
        member_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(member)")}
        if member_cols:
            if "birthday" not in member_cols:
                conn.exec_driver_sql("ALTER TABLE member ADD COLUMN birthday DATE")
            if "last_name" not in member_cols:
                conn.exec_driver_sql("ALTER TABLE member ADD COLUMN last_name VARCHAR")
            if "avatar" not in member_cols:
                conn.exec_driver_sql("ALTER TABLE member ADD COLUMN avatar VARCHAR")
            if "calendar_token" not in member_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE member ADD COLUMN calendar_token VARCHAR NOT NULL DEFAULT ''"
                )
        # message.to_id (chat directo)
        message_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(message)")}
        if message_cols and "to_id" not in message_cols:
            conn.exec_driver_sql("ALTER TABLE message ADD COLUMN to_id INTEGER")
        # setting.allow_registration (registro abierto a decisión del admin)
        setting_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(setting)")}
        if setting_cols and "reminder_days" not in setting_cols:
            conn.exec_driver_sql(
                "ALTER TABLE setting ADD COLUMN reminder_days INTEGER NOT NULL DEFAULT 7"
            )
        if setting_cols and "allow_registration" not in setting_cols:
            conn.exec_driver_sql(
                "ALTER TABLE setting ADD COLUMN allow_registration BOOLEAN NOT NULL DEFAULT 0"
            )
        if setting_cols and "list_reminder_day" not in setting_cols:
            conn.exec_driver_sql(
                "ALTER TABLE setting ADD COLUMN list_reminder_day VARCHAR NOT NULL DEFAULT ''"
            )
        if setting_cols and "list_archive_days" not in setting_cols:
            conn.exec_driver_sql(
                "ALTER TABLE setting ADD COLUMN list_archive_days INTEGER NOT NULL DEFAULT 7"
            )
        # home_item: campos detallados por categoría (foto, préstamos, servicio,
        # garantía, ciclo de suscripción…)
        home_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(homeitem)")}
        if home_cols:
            for col, sqltype in {
                "image": "VARCHAR",
                "location": "VARCHAR",
                "loaned_to": "VARCHAR",
                "loaned_at": "DATE",
                "last_service_at": "DATE",
                "last_service_note": "VARCHAR",
                "warranty_months": "INTEGER NOT NULL DEFAULT 0",
                "cycle": "VARCHAR",
            }.items():
                if col not in home_cols:
                    conn.exec_driver_sql(f"ALTER TABLE homeitem ADD COLUMN {col} {sqltype}")
        # deuda: tipo, notas y vencimiento (instalaciones existentes)
        debt_cols_info = list(conn.exec_driver_sql("PRAGMA table_info(debt)"))
        if debt_cols_info:
            debt_cols = {row[1] for row in debt_cols_info}
            for col, sqltype in {
                "kind": "VARCHAR DEFAULT 'familiar'",
                "notes": "VARCHAR DEFAULT ''",
                "due_date": "DATE",
            }.items():
                if col not in debt_cols:
                    conn.exec_driver_sql(f"ALTER TABLE debt ADD COLUMN {col} {sqltype}")
            # Personas externas (fuera de la app) y compras a meses sin
            # intereses. lender_id/debtor_id pasan a ser opcionales; SQLite no
            # deja quitar NOT NULL con ALTER, así que se reconstruye la tabla
            # conservando deudas y abonos.
            info = {row[1]: row for row in conn.exec_driver_sql("PRAGMA table_info(debt)")}
            needs_rebuild = (
                "lender_person_id" not in info
                or "debtor_person_id" not in info
                or "installments" not in info
                or info["lender_id"][3] == 1
                or info["debtor_id"][3] == 1
            )
            if needs_rebuild:
                conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
                conn.exec_driver_sql("DROP TABLE IF EXISTS debt_new")
                conn.exec_driver_sql(
                    """
                    CREATE TABLE debt_new (
                        id INTEGER PRIMARY KEY,
                        lender_id INTEGER,
                        debtor_id INTEGER,
                        lender_person_id INTEGER,
                        debtor_person_id INTEGER,
                        amount FLOAT NOT NULL,
                        description VARCHAR NOT NULL DEFAULT '',
                        kind VARCHAR NOT NULL DEFAULT 'familiar',
                        installments INTEGER NOT NULL DEFAULT 0,
                        notes VARCHAR NOT NULL DEFAULT '',
                        due_date DATE,
                        settled BOOLEAN NOT NULL DEFAULT 0,
                        day DATE,
                        created_by INTEGER,
                        created_at DATETIME,
                        FOREIGN KEY(lender_id) REFERENCES member(id),
                        FOREIGN KEY(debtor_id) REFERENCES member(id),
                        FOREIGN KEY(lender_person_id) REFERENCES debtperson(id),
                        FOREIGN KEY(debtor_person_id) REFERENCES debtperson(id)
                    )
                    """
                )
                conn.exec_driver_sql(
                    """
                    INSERT INTO debt_new (
                        id, lender_id, debtor_id, lender_person_id, debtor_person_id,
                        amount, description, kind, installments, notes, due_date,
                        settled, day, created_by, created_at
                    )
                    SELECT id, lender_id, debtor_id, NULL, NULL, amount,
                           COALESCE(description, ''), COALESCE(kind, 'familiar'), 0,
                           COALESCE(notes, ''), due_date, COALESCE(settled, 0),
                           COALESCE(day, CURRENT_DATE),
                           COALESCE(created_by, (SELECT id FROM member ORDER BY id LIMIT 1)),
                           COALESCE(created_at, CURRENT_TIMESTAMP)
                    FROM debt
                    """
                )
                conn.exec_driver_sql("DROP TABLE debt")
                conn.exec_driver_sql("ALTER TABLE debt_new RENAME TO debt")
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        # mantenimiento: categoria, proveedor, coste, responsable y foto
        maint_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(maintenanceitem)")}
        if maint_cols:
            for col, sqltype in {
                "category": "VARCHAR DEFAULT 'casa'",
                "provider": "VARCHAR DEFAULT ''",
                "cost": "FLOAT",
                "member_id": "INTEGER",
                "image": "VARCHAR DEFAULT ''",
            }.items():
                if col not in maint_cols:
                    conn.exec_driver_sql(f"ALTER TABLE maintenanceitem ADD COLUMN {col} {sqltype}")
        # despensa: foto del producto (instalaciones existentes)
        pantry_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(pantryitem)")}
        if pantry_cols and "image" not in pantry_cols:
            conn.exec_driver_sql("ALTER TABLE pantryitem ADD COLUMN image VARCHAR DEFAULT ''")
        # expediente: dosis, pauta y fin de tratamiento
        entry_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(medicalentry)")}
        if entry_cols:
            for col, sqltype in {
                "dose": "VARCHAR DEFAULT ''",
                "frequency": "VARCHAR DEFAULT ''",
                "end_date": "DATE",
                "private": "BOOLEAN NOT NULL DEFAULT 0",
            }.items():
                if col not in entry_cols:
                    conn.exec_driver_sql(f"ALTER TABLE medicalentry ADD COLUMN {col} {sqltype}")
        # privacidad en salud (citas, mediciones y estudios)
        for table in ("appointment", "medicalvital", "medicalstudy"):
            cols = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if cols and "private" not in cols:
                conn.exec_driver_sql(
                    f"ALTER TABLE {table} ADD COLUMN private BOOLEAN NOT NULL DEFAULT 0"
                )
        # juegos de mesa: hoja de puntos por juego y desglose por partida
        game_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(boardgame)")}
        if game_cols:
            if "score_sheet" not in game_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE boardgame ADD COLUMN score_sheet VARCHAR NOT NULL DEFAULT ''"
                )
            if "cost" not in game_cols:
                conn.exec_driver_sql("ALTER TABLE boardgame ADD COLUMN cost FLOAT")
            if "new_value" not in game_cols:
                conn.exec_driver_sql("ALTER TABLE boardgame ADD COLUMN new_value FLOAT")
        session_cols = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(gamesession)")
        }
        if session_cols and "sheet" not in session_cols:
            conn.exec_driver_sql(
                "ALTER TABLE gamesession ADD COLUMN sheet VARCHAR NOT NULL DEFAULT ''"
            )
        score_cols = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(gamescore)")
        }
        if score_cols and "details" not in score_cols:
            conn.exec_driver_sql(
                "ALTER TABLE gamescore ADD COLUMN details VARCHAR NOT NULL DEFAULT '{}'"
            )
        conn.commit()


def get_session():
    with Session(engine) as session:
        yield session
