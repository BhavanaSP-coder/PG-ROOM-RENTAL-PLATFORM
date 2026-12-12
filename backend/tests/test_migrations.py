"""Creating the tables, and bringing a database made by an older version up to date."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import Base, engine
from app.main import app
from app.migrations import LATEST, STEPS, MigrationError, init_db, schema_version

from .conftest import schema_objects

NEW_IN_STEP_2 = ["trg_resident_stay_no_overlap_ins", "trg_resident_stay_no_overlap_upd"]


def triggers() -> set[str]:
    return schema_objects("trigger")


def indexes(table: str) -> set[str]:
    return schema_objects("index", table)


def make_it_look_like_version_1() -> None:
    """Remove what step 2 adds, as in a database made before it existed."""
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX uq_one_open_booking_per_resident"))
        for name in NEW_IN_STEP_2:
            conn.execute(text(f"DROP TRIGGER {name}"))
        conn.execute(text("DROP TABLE schema_version"))


def test_fresh_database_has_every_rule_and_the_latest_version():
    assert schema_version() == LATEST
    assert "uq_one_open_booking_per_resident" in indexes("bookings")
    assert {"trg_booking_no_overlap_ins", "trg_stay_no_overlap_ins", *NEW_IN_STEP_2} <= triggers()


def test_running_it_again_changes_nothing():
    assert init_db() == []
    assert schema_version() == LATEST


def test_old_database_is_brought_up_to_date_and_keeps_its_data(owner):
    before = owner.get("/api/branches").json()
    make_it_look_like_version_1()
    assert "uq_one_open_booking_per_resident" not in indexes("bookings")

    applied = init_db()
    # A database without a version marker replays each idempotent migration step.
    assert applied == [f"{number}: {description}" for number, description, _step in STEPS]
    assert schema_version() == LATEST
    assert "uq_one_open_booking_per_resident" in indexes("bookings")
    assert set(NEW_IN_STEP_2) <= triggers()
    assert owner.get("/api/branches").json() == before


def test_upgrade_stops_with_a_clear_message_when_data_breaks_a_new_rule(db):
    make_it_look_like_version_1()
    user_id = db.execute(text("SELECT id FROM users WHERE email = 'resident3@sgl.example'")).scalar_one()
    for day in ("2099-01-01", "2099-02-01"):
        db.execute(
            text("INSERT INTO bookings (user_id, branch_id, move_in, status, note, decision_note, created_at) "
                 "VALUES (:u, 1, :d, 'requested', '', '', CURRENT_TIMESTAMP)"),
            {"u": user_id, "d": day},
        )
    db.commit()
    with pytest.raises(MigrationError, match="more than one waiting or approved booking"):
        init_db()
    # Nothing was half-done: the whole upgrade was rolled back, so the version table is still missing.
    assert "schema_version" not in schema_objects("table")
    assert "uq_one_open_booking_per_resident" not in indexes("bookings")


def test_database_from_newer_code_is_refused():
    with engine.begin() as conn:
        conn.execute(text("UPDATE schema_version SET version = :v"), {"v": LATEST + 1})
    with pytest.raises(MigrationError, match="newer"):
        init_db()


def test_server_start_creates_the_tables():
    Base.metadata.drop_all(engine)
    with TestClient(app) as client:  # "with" runs the start-up code, as uvicorn does
        assert client.get("/api/branches").json() == []
    assert schema_version() == LATEST
