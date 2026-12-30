"""New accounts are blocked by default, without affecting existing ones."""
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.auth import limiter, router
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.models import User

PASSWORD = "Example-pass-1"


def person(name):
    return {"email": f"{name}@example.com", "password": PASSWORD, "full_name": name}


@pytest_asyncio.fixture
async def db(monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "test-secret")
    monkeypatch.setattr(settings, "ALLOW_SIGN_UPS", False)
    monkeypatch.setattr(limiter, "enabled", False)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db):
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/auth") as c:
        yield c


def test_closed_by_default(monkeypatch):
    monkeypatch.delenv("ALLOW_SIGN_UPS", raising=False)
    assert Settings(_env_file=None).ALLOW_SIGN_UPS is False


@pytest.mark.asyncio
async def test_first_account_then_closed(client, db):
    assert (await client.get("/sign-ups")).json() == {"open": True}
    assert (await client.post("/register", json=person("first"))).status_code == 200
    assert (await client.get("/sign-ups")).json() == {"open": False}

    new, taken = [await client.post("/register", json=person(n)) for n in ("second", "first")]
    assert new.status_code == taken.status_code == 403
    assert new.json() == taken.json()  # does not reveal which emails have an account
    assert (await db.execute(select(func.count(User.id)))).scalar() == 1

    login = await client.post("/login", json={"email": "first@example.com", "password": PASSWORD})
    assert login.status_code == 200


@pytest.mark.asyncio
async def test_setting_opens_sign_ups(client, monkeypatch):
    await client.post("/register", json=person("first"))
    monkeypatch.setattr(settings, "ALLOW_SIGN_UPS", True)
    assert (await client.get("/sign-ups")).json() == {"open": True}
    assert (await client.post("/register", json=person("second"))).status_code == 200


@pytest.mark.asyncio
async def test_deleted_accounts_do_not_reopen_sign_ups(client, db):
    await client.post("/register", json=person("first"))
    user = (await db.execute(select(User))).scalar_one()
    user.deleted_at = func.now()
    await db.flush()
    assert (await client.post("/register", json=person("second"))).status_code == 403
