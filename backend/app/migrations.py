"""
migrations.py - create the tables and keep an existing database up to date.

init_db() runs when the server starts (main.py) and in `python -m app.seed`.
It can also be run on its own (no demo data is added):

    python -m app.migrations

What it does, inside one transaction:
1. Base.metadata.create_all() creates every missing table, with its indexes
   and the SQLite double-booking triggers. It never changes a table that
   already exists.
2. The numbered STEPS below bring a database made by an older version of
   this code up to date. Each step runs once; the newest step number is kept
   in the schema_version table. Steps are written so that running one again
   does no harm.

To change the schema later: change the model in models/, then add a step
here that makes the same change to an existing database (for example
ALTER TABLE ... ADD COLUMN), and bump nothing else: LATEST follows STEPS.
"""
from collections.abc import Callable

from sqlalchemy import DDL, select, text
from sqlalchemy.engine import Connection, Engine

from .database import Base, engine
from .models import Branch, BranchFoodMenuDay, FoodMenuDay, MaintenanceRequest, OPEN_BOOKING_CONDITION, TRIGGERS, SchemaVersion, SupportRequest, utcnow


class MigrationError(RuntimeError):
    pass


def _baseline(_conn: Connection) -> None:
    """Tables as created by the first backend version. Nothing to change."""


def _one_open_booking_and_one_stay_per_resident(conn: Connection) -> None:
    """Database rules: one waiting/approved booking per resident; no overlapping stays per resident."""
    rows = conn.execute(
        text(f"SELECT id, user_id FROM bookings WHERE {OPEN_BOOKING_CONDITION} ORDER BY user_id, id")
    ).all()
    seen: set[int] = set()
    extra = []
    for booking_id, user_id in rows:
        if user_id in seen:
            extra.append(str(booking_id))
        seen.add(user_id)
    if extra:
        ids = ", ".join(extra)
        raise MigrationError(
            "Some residents have more than one waiting or approved booking, so the one-open-booking rule "
            f"cannot be added. Cancel the extra bookings (ids {ids}), for example with:\n"
            f"    sqlite3 sgl.db \"UPDATE bookings SET status = 'cancelled' WHERE id IN ({ids})\"\n"
            "then start again."
        )
    conn.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_one_open_booking_per_resident "
            f"ON bookings (user_id) WHERE {OPEN_BOOKING_CONDITION}"
        )
    )
    if conn.dialect.name == "sqlite":
        for sql in TRIGGERS:  # all use IF NOT EXISTS
            conn.execute(DDL(sql))


def _weekly_food_menu(conn: Connection) -> None:
    """Add the initial weekly meal schedule once; later edits stay in the database."""
    if conn.execute(select(FoodMenuDay.id).limit(1)).first() is not None:
        return
    rows = [
        (0, "Monday", "Idli, sambar & coconut chutney", "Steamed rice, dal, aloo gobi & curd", "Chapati with paneer butter masala", False),
        (1, "Tuesday", "Vegetable poha with fruit", "Rice, rajma masala & cucumber salad", "Dosa with mixed vegetable kurma", False),
        (2, "Wednesday", "Upma, chutney & seasonal fruit", "Rice, chicken curry & vegetable poriyal", "Chapati, egg curry & salad", True),
        (3, "Thursday", "Masala dosa with sambar", "Lemon rice, dal & carrot beans poriyal", "Vegetable pulao with raita", False),
        (4, "Friday", "Aloo paratha with curd", "Rice, sambar, cabbage poriyal & papad", "Chapati with chana masala", False),
        (5, "Saturday", "Pongal with coconut chutney", "Rice, dal tadka & mixed vegetables", "Vegetable fried rice with raita", False),
        (6, "Sunday", "Poori with potato masala", "Rice, chicken curry & seasonal vegetables", "Chapati, egg bhurji & salad", True),
    ]
    conn.execute(FoodMenuDay.__table__.insert(), [
        {"day_index": i, "day_name": name, "breakfast": breakfast, "lunch": lunch, "dinner": dinner, "has_non_veg": non_veg}
        for i, name, breakfast, lunch, dinner, non_veg in rows
    ])


def _branch_workflows(conn: Connection) -> None:
    """Create branch-specific food menus and supporting operational tables."""
    base_days = conn.execute(
        select(FoodMenuDay.day_index, FoodMenuDay.day_name, FoodMenuDay.breakfast, FoodMenuDay.lunch,
               FoodMenuDay.dinner, FoodMenuDay.has_non_veg).order_by(FoodMenuDay.day_index)
    ).mappings().all()
    for branch_id in conn.execute(select(Branch.id).order_by(Branch.number)).scalars():
        already = conn.execute(
            select(BranchFoodMenuDay.id).where(BranchFoodMenuDay.branch_id == branch_id).limit(1)
        ).first()
        if already is None and base_days:
            conn.execute(BranchFoodMenuDay.__table__.insert(), [
                {**dict(day), "branch_id": branch_id} for day in base_days
            ])


def _maintenance_fields(conn: Connection) -> None:
    """Add assignment and attachment metadata to existing maintenance records."""
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(conn).get_columns("maintenance_requests")}
    additions = {
        "assigned_to": "VARCHAR(120) NOT NULL DEFAULT ''",
        "photo_data": "TEXT",
        "photo_media_type": "VARCHAR(40) NOT NULL DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE maintenance_requests ADD COLUMN {name} {definition}"))


def _payment_method(conn: Connection) -> None:
    """Store the resident's selected checkout method without saving payment credentials."""
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(conn).get_columns("payments")}
    if "payment_method" not in columns:
        conn.execute(text("ALTER TABLE payments ADD COLUMN payment_method VARCHAR(20) NOT NULL DEFAULT ''"))


def _support_tracking_fields(conn: Connection) -> None:
    """Add category, urgency, assignment and photo support to existing help requests."""
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(conn).get_columns("support_requests")}
    additions = {
        "category": "VARCHAR(40) NOT NULL DEFAULT 'general'",
        "priority": "VARCHAR(12) NOT NULL DEFAULT 'normal'",
        "assigned_to": "VARCHAR(120) NOT NULL DEFAULT ''",
        "photo_data": "TEXT",
        "photo_media_type": "VARCHAR(40) NOT NULL DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE support_requests ADD COLUMN {name} {definition}"))


def _resident_emergency_contact(conn: Connection) -> None:
    """Add resident contact fields while keeping existing accounts intact."""
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(conn).get_columns("users")}
    for name, definition in {
        "emergency_contact_name": "VARCHAR(100) NOT NULL DEFAULT ''",
        "emergency_contact_phone": "VARCHAR(20) NOT NULL DEFAULT ''",
    }.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE users ADD COLUMN {name} {definition}"))


def _account_features(conn: Connection) -> None:
    """Add staff scopes and resident delivery preferences without changing existing account roles."""
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(conn).get_columns("users")}
    additions = {
        "is_staff": "BOOLEAN NOT NULL DEFAULT 0",
        "staff_permissions": "JSON NOT NULL DEFAULT '[]'",
        "is_active": "BOOLEAN NOT NULL DEFAULT 1",
        "email_notifications": "BOOLEAN NOT NULL DEFAULT 1",
        "sms_notifications": "BOOLEAN NOT NULL DEFAULT 0",
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE users ADD COLUMN {name} {definition}"))


def _photo_paths(conn: Connection) -> None:
    """Store new maintenance and support photo uploads outside the relational database."""
    inspector = __import__("sqlalchemy").inspect(conn)
    for table in ("maintenance_requests", "support_requests"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        if "photo_path" not in columns:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN photo_path VARCHAR(300)"))


# (number, what it changes, function). Add new steps at the end; never renumber.
STEPS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "first backend version", _baseline),
    (2, "one open booking per resident; no overlapping stays per resident", _one_open_booking_and_one_stay_per_resident),
    (3, "weekly food menu", _weekly_food_menu),
    (4, "branch menus and resident workflows", _branch_workflows),
    (5, "maintenance assignments and photos", _maintenance_fields),
    (6, "resident payment method selection", _payment_method),
    (7, "resident emergency contact fields", _resident_emergency_contact),
    (8, "move-in handover checklist", lambda _conn: None),
    (9, "complaint categories, urgency, assignment and photos", _support_tracking_fields),
    (10, "staff accounts and notification preferences", _account_features),
    (11, "private photo storage paths", _photo_paths),
]
LATEST = STEPS[-1][0]


def init_db(bind: Engine = engine) -> list[str]:
    """Create missing tables and apply pending steps. Returns the descriptions of the steps applied."""
    applied = []
    # BEGIN IMMEDIATE on SQLite, so two servers starting at once do not both migrate.
    with bind.execution_options(sqlite_immediate=True).begin() as conn:
        Base.metadata.create_all(conn)
        stored = conn.execute(select(SchemaVersion.version).where(SchemaVersion.id == 1)).scalar_one_or_none()
        current = stored or 0
        if current > LATEST:
            raise MigrationError(
                f"The database is at schema version {current}, but this code only knows up to {LATEST}. "
                "Use the newer code, or start a fresh database."
            )
        for number, description, step in STEPS:
            if number > current:
                step(conn)
                applied.append(f"{number}: {description}")
        if stored is None:
            conn.execute(SchemaVersion.__table__.insert().values(id=1, version=LATEST))
        elif current < LATEST:
            conn.execute(
                SchemaVersion.__table__.update().where(SchemaVersion.id == 1).values(version=LATEST, updated_at=utcnow())
            )
    return applied


def schema_version(bind: Engine = engine) -> int:
    with bind.connect() as conn:
        value = conn.execute(select(SchemaVersion.version).where(SchemaVersion.id == 1)).scalar_one_or_none()
    return value or 0


def main() -> None:
    applied = init_db()
    print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    print(f"Schema version: {LATEST}")
    print("Applied: " + ("; ".join(applied) if applied else "nothing (already up to date)"))


if __name__ == "__main__":
    main()
