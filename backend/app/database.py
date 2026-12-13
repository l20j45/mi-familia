from pathlib import Path
import os

from sqlmodel import Session, SQLModel, create_engine

DATA_DIR = Path(os.environ.get("FAMILYWALL_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("FAMILYWALL_DB", f"sqlite:///{DATA_DIR / 'app.db'}")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)


def init_db() -> None:
    from app import models  # noqa: F401  (ensure tables are registered)

    SQLModel.metadata.create_all(engine)
    _migrate()


def _migrate() -> None:
    """Lightweight column additions for tables created by older versions."""
    added = {
        "event": {"recurrence": "VARCHAR"},
        "tasklist": {
            "rotates": "BOOLEAN",
            "rotation_index": "INTEGER",
            "position": "INTEGER NOT NULL DEFAULT 0",
            "updated_at": "DATETIME",
        },
        "photo": {"thumb": "VARCHAR"},
    }
    with engine.connect() as conn:
        for table, cols in added.items():
            present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if not present:
                continue  # fresh DB: create_all already has the full schema
            for col, sqltype in cols.items():
                if col not in present:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {sqltype}")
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
        debt_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(debt)")}
        if debt_cols:
            for col, sqltype in {
                "kind": "VARCHAR DEFAULT 'familiar'",
                "notes": "VARCHAR DEFAULT ''",
                "due_date": "DATE",
            }.items():
                if col not in debt_cols:
                    conn.exec_driver_sql(f"ALTER TABLE debt ADD COLUMN {col} {sqltype}")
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
        # expediente: dosis, pauta y fin de tratamiento
        entry_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(medicalentry)")}
        if entry_cols:
            for col, sqltype in {
                "dose": "VARCHAR DEFAULT ''",
                "frequency": "VARCHAR DEFAULT ''",
                "end_date": "DATE",
            }.items():
                if col not in entry_cols:
                    conn.exec_driver_sql(f"ALTER TABLE medicalentry ADD COLUMN {col} {sqltype}")
        conn.commit()


def get_session():
    with Session(engine) as session:
        yield session
