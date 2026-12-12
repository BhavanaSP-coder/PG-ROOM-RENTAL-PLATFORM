"""
Test setup. Every test gets a fresh SQLite database file with the demo data.

Settings are put in the environment *before* the app is imported, so the
tests never touch backend/sgl.db or backend/.env values.
"""
import os
import tempfile
import threading
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="sgl-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["APP_ENV"] = "test"
os.environ["ALLOWED_HOSTS"] = "localhost,127.0.0.1,testserver"
os.environ["SECRET_KEY"] = "test-only-secret-key-not-used-anywhere-else"
os.environ["PAYMENT_MODE"] = "mock"
os.environ["BCRYPT_ROUNDS"] = "4"  # fast hashing for tests only
os.environ["COOKIE_SECURE"] = "false"
os.environ["SESSION_DAYS"] = "7"
os.environ["RENT_DUE_DAY"] = "5"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.migrations import init_db  # noqa: E402
from app.security import login_throttle  # noqa: E402
from app.seed import seed  # noqa: E402

OWNER_PASSWORD = "owner-test-password"
RESIDENT_PASSWORD = "resident-test-password"
OWNER = "owner@sgl.example"
RESIDENT1 = "resident1@sgl.example"  # lives in Branch 1, room 104, Bed A
RESIDENT2 = "resident2@sgl.example"  # lives in Branch 2, room 102, Bed A
RESIDENT3 = "resident3@sgl.example"  # has no room yet


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    # New connections after the tables are rebuilt, like a server that has just started.
    # (A pooled SQLite connection can keep an old copy of the schema for PRAGMA answers.)
    engine.dispose()
    init_db(engine)  # the same start-up code the server runs
    with SessionLocal() as db:
        seed(db, OWNER_PASSWORD, RESIDENT_PASSWORD)
    login_throttle.reset()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def make_client(email: str | None = None, password: str | None = None) -> TestClient:
    client = TestClient(app)
    if email:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
    return client


@pytest.fixture
def anon():
    return make_client()


@pytest.fixture
def owner():
    return make_client(OWNER, OWNER_PASSWORD)


@pytest.fixture
def resident1():
    return make_client(RESIDENT1, RESIDENT_PASSWORD)


@pytest.fixture
def resident2():
    return make_client(RESIDENT2, RESIDENT_PASSWORD)


@pytest.fixture
def resident3():
    return make_client(RESIDENT3, RESIDENT_PASSWORD)


def branch_ids(client: TestClient) -> tuple[int, int]:
    branches = client.get("/api/branches").json()
    return branches[0]["id"], branches[1]["id"]


def table_columns(table: str) -> set[str]:
    with engine.connect() as conn:
        return set(conn.exec_driver_sql(f'SELECT * FROM "{table}" LIMIT 0').keys())


def schema_objects(kind: str, table: str | None = None) -> set[str]:
    """Names of indexes or triggers ("index" / "trigger"), read straight from sqlite_master."""
    sql = "SELECT name FROM sqlite_master WHERE type = :kind" + (" AND tbl_name = :table" if table else "")
    with engine.connect() as conn:
        return set(conn.execute(text(sql), {"kind": kind, "table": table}).scalars())


def find_bed(client: TestClient, branch_number: int, room_number: str, label: str) -> dict:
    branch = client.get("/api/branches").json()[branch_number - 1]
    room = next(r for r in branch["rooms"] if r["number"] == room_number)
    bed = next(b for b in room["beds"] if b["label"] == label)
    return {**bed, "room": room, "branch_id": branch["id"]}


def at_the_same_time(*calls):
    """Run each call (a function with no arguments) in its own thread, all released at once.

    Returns their results in the same order. Used to send requests simultaneously.
    """
    barrier = threading.Barrier(len(calls))
    results: list = [None] * len(calls)
    errors: list = []

    def run(index, call):
        barrier.wait()
        try:
            results[index] = call()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise errors[0]
    return results


def register(email: str, password: str = RESIDENT_PASSWORD) -> TestClient:
    """A new resident account, signed in."""
    client = make_client()
    response = client.post("/api/auth/register", json={"name": email.split("@")[0], "email": email, "password": password})
    assert response.status_code == 201, response.text
    return client
