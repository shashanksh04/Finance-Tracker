"""Phone notifications: encryption, delivery and which alerts are sent."""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.push import Subscription
from app.core import webpush
from app.core.config import settings
from app.core.database import Base
from app.models import Alert, Bill, PushSubscription, User
from app.services import push_service
from app.services.alert_service import AlertService
from app.services.push_service import PushService, is_push_service, messages_for

# The worked example in RFC 8291, appendix A.
DEVICE = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
APPLE = "https://web.push.apple.com/abc"


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "test-secret")


def test_encryption_matches_the_standard():
    key = ec.derive_private_key(int.from_bytes(webpush.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    out = webpush.encrypt(b"When I grow up, I want to be a watermelon", DEVICE, AUTH, key=key,
                          salt=webpush.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert webpush.b64(out) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A"
        "_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_server_identity(monkeypatch):
    key = webpush.server_public_key()
    scheme, rest = webpush.headers(APPLE)["Authorization"].split(" ", 1)
    parts = dict(p.strip().split("=", 1) for p in rest.split(","))
    point = webpush.unb64(key)
    jwk = {"kty": "EC", "crv": "P-256", "x": webpush.b64(point[1:33]), "y": webpush.b64(point[33:])}
    claims = jwt.decode(parts["t"], jwk, algorithms=["ES256"], audience="https://web.push.apple.com")
    assert (scheme, parts["k"]) == ("vapid", key)
    assert claims["sub"].startswith(("https://", "mailto:"))
    monkeypatch.setattr(settings, "SECRET_KEY", "another")
    assert webpush.server_public_key() != key


@pytest.mark.parametrize("url,ok", [
    (APPLE, True), ("https://fcm.googleapis.com/fcm/send/x", True), ("https://db5p.notify.windows.com/x", True),
    ("http://web.push.apple.com/x", False), ("https://evil.test/push.apple.com", False),
    ("https://evilpush.apple.com.evil.test/", False), ("https://notpush.apple.com/", False),
    ("https://web.push.apple.com:8000/", False), ("https://a@web.push.apple.com/", False),
    ("http://169.254.169.254/", False), ("https://[bad", False)])
def test_only_real_push_services_are_contacted(url, ok):
    assert is_push_service(url) is ok


def test_subscription_is_checked():
    good = {"endpoint": APPLE, "p256dh": DEVICE, "auth": AUTH}
    Subscription(**good)
    for bad in ({"endpoint": "https://evil.test/"}, {"p256dh": "AAAA"}, {"p256dh": "!"}, {"auth": "AAAA"}):
        with pytest.raises(ValidationError):
            Subscription(**{**good, **bad})


def test_many_alerts_become_one_notification():
    alerts = [SimpleNamespace(id=str(i), type="bill_due", title=f"Bill {i}", message="m") for i in range(4)]
    assert [m["url"] for m in messages_for(alerts[:3])] == ["/bills"] * 3
    (only,) = messages_for(alerts)
    assert only["title"] == "4 new alerts" and "Bill 3" in only["body"]
    assert messages_for([]) == []


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        for uid in ("me", "other"):
            session.add(User(id=uid, email=f"{uid}@x.test", password_hash="x", full_name=uid))
        await session.flush()
        yield session
    await engine.dispose()


@pytest.fixture
def apple(monkeypatch):
    fake = SimpleNamespace(status=201, sent=[])

    def reply(request):
        fake.sent.append(str(request.url))
        return httpx.Response(fake.status)

    real = httpx.AsyncClient
    monkeypatch.setattr(push_service.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    return fake


MESSAGE = [{"title": "t", "body": "b"}]


@pytest.mark.asyncio
class TestDelivery:
    async def _devices(self, db):
        return (await db.execute(select(PushSubscription.user_id, PushSubscription.endpoint))).all()

    async def test_goes_only_to_the_users_own_devices(self, db, apple):
        svc = PushService(db)
        await svc.subscribe("me", APPLE + "1", DEVICE, AUTH)
        await svc.subscribe("me", APPLE + "2", DEVICE, AUTH)
        await svc.subscribe("other", APPLE + "3", DEVICE, AUTH)
        assert await svc.send("me", MESSAGE) == 2
        assert sorted(apple.sent) == [APPLE + "1", APPLE + "2"]

    async def test_device_moves_to_the_last_person_signed_in(self, db, apple):
        svc = PushService(db)
        await svc.subscribe("me", APPLE, DEVICE, AUTH)
        await svc.subscribe("other", APPLE, DEVICE, AUTH)
        assert await self._devices(db) == [("other", APPLE)]
        assert await svc.send("me", MESSAGE) == 0
        await svc.unsubscribe(APPLE)
        assert await self._devices(db) == []

    @pytest.mark.parametrize("status,kept", [(410, 0), (404, 0), (403, 1), (500, 1)])
    async def test_removed_devices_are_forgotten(self, db, apple, status, kept):
        svc = PushService(db)
        await svc.subscribe("me", APPLE, DEVICE, AUTH)
        apple.status = status
        assert await svc.send("me", MESSAGE) == 0
        assert len(await self._devices(db)) == kept


@pytest.mark.asyncio
class TestAlertsWorthSending:
    async def _bill(self, db, due):
        db.add(Bill(user_id="me", name="Power", amount=20, due_date=due))
        await db.flush()

    async def test_dismissed_alert_does_not_come_back(self, db):
        await self._bill(db, date.today() + timedelta(days=1))
        svc = AlertService(db)
        (alert,) = await svc.generate_alerts("me")
        await svc.dismiss("me", alert.id)
        assert await svc.generate_alerts("me") == []

    async def test_an_old_alert_does_not_silence_the_next_bill(self, db):
        old = date.today() - timedelta(days=20)
        db.add(Alert(user_id="me", type="bill_due", title="Bill Due: Power", message="m", severity="warning", created_at=datetime.combine(old, time())))
        await self._bill(db, date.today() + timedelta(days=1))
        assert len(await AlertService(db).generate_alerts("me")) == 1

    async def test_switched_off_types_are_not_created(self, db):
        await self._bill(db, date.today())
        svc = AlertService(db)
        await svc.update_preference("me", "bill_due", False)
        assert await svc.generate_alerts("me") == []
