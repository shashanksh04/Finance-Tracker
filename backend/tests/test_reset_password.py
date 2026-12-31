"""A forgotten password is reset with a link that works once and signs out every device."""
import pytest
import pytest_asyncio
import smtplib
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from jose import jwt
from sqlalchemy import select, update

from app import reset_password as command
from app.api.routes import admin
from app.core import security
from app.core.config import settings
from app.models import User
from app.services import reset_email
from tests.test_sign_ups import PASSWORD, client, db, person  # noqa: F401

pytestmark = pytest.mark.asyncio
NEW = "Another-pass-2"


@pytest_asyncio.fixture
async def people(client, db, monkeypatch):  # noqa: F811
    """An admin called boss and someone called sam, with the tokens each got by signing up."""
    revoked = set()

    async def is_revoked(jti):
        return jti in revoked

    async def revoke(jti, ttl):
        revoked.add(jti)
    monkeypatch.setattr(security, "is_token_blacklisted", is_revoked)
    monkeypatch.setattr(security, "blacklist_token", revoke)
    monkeypatch.setattr("app.api.deps.is_token_blacklisted", is_revoked)
    monkeypatch.setattr(settings, "ALLOW_SIGN_UPS", True)
    client._transport.app.include_router(admin.router)
    tokens = {n: (await client.post("/register", json=person(n))).json() for n in ("boss", "sam")}
    await db.execute(update(User).where(User.email == "boss@example.com").values(is_admin=True))
    db.expire_all()
    ids = {u.full_name: u.id for u in (await db.execute(select(User))).scalars()}
    return tokens, ids


def signed(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _signs_in(client, name, password):  # noqa: F811
    return (await client.post("/login", json={"email": f"{name}@example.com", "password": password})).status_code == 200


async def _link(client, tokens, user_id):  # noqa: F811
    return await client.post(f"http://test/api/admin/users/{user_id}/reset-link", headers=signed(tokens))


async def test_reset_with_a_link(client, people):  # noqa: F811
    tokens, ids = people
    link = (await _link(client, tokens["boss"], ids["sam"])).json()
    assert link["minutes"] == 60 and await _signs_in(client, "sam", PASSWORD)  # nothing changes until it is used

    weak = await client.post("/reset-password", json={"token": link["token"], "new_password": "short"})
    assert weak.status_code == 422
    assert (await client.post("/reset-password", json={"token": link["token"], "new_password": NEW})).status_code == 200
    assert await _signs_in(client, "sam", NEW) and not await _signs_in(client, "sam", PASSWORD)

    again = await client.post("/reset-password", json={"token": link["token"], "new_password": PASSWORD})
    assert again.status_code == 400 and "already used" in again.json()["detail"]
    assert (await client.get("/me", headers=signed(tokens["sam"]))).status_code == 401
    assert (await client.post("/refresh", json={"refresh_token": tokens["sam"]["refresh_token"]})).status_code == 401
    assert (await client.get("/me", headers=signed(tokens["boss"]))).status_code == 200


async def test_only_admins_make_links_and_not_for_themselves(client, people):  # noqa: F811
    tokens, ids = people
    assert (await _link(client, tokens["sam"], ids["boss"])).status_code == 403
    assert (await client.get("http://test/api/admin/users", headers=signed(tokens["sam"]))).status_code == 403
    assert (await _link(client, tokens["boss"], ids["boss"])).status_code == 400
    assert (await _link(client, tokens["boss"], "nobody")).status_code == 404
    listed = (await client.get("http://test/api/admin/users", headers=signed(tokens["boss"]))).json()
    assert [set(p) for p in listed] == [{"id", "full_name", "email"}] * 2


async def test_other_tokens_cannot_reset_or_sign_in(client, db, people, monkeypatch):  # noqa: F811
    tokens, ids = people
    sam = await db.get(User, ids["sam"])
    reset = security.create_reset_token(sam)
    assert (await client.get("/me", headers=signed({"access_token": reset}))).status_code == 401
    assert (await client.post("/refresh", json={"refresh_token": reset})).status_code == 401

    claims = {"jti": "x", "sub": sam.id, "type": "reset", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    unmarked = jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    monkeypatch.setattr(security, "RESET_LINK_MINUTES", -1)
    expired = security.create_reset_token(sam)
    for token in (*tokens["sam"].values(), unmarked, expired, "nonsense"):
        assert (await client.post("/reset-password", json={"token": token, "new_password": NEW})).status_code == 400
    sam.is_active = False
    await db.flush()
    assert (await client.post("/reset-password", json={"token": reset, "new_password": NEW})).status_code == 400


async def test_changing_it_keeps_only_this_device(client, people):  # noqa: F811
    tokens, _ = people
    changed = await client.post("/change-password", headers=signed(tokens["sam"]), json={"current_password": PASSWORD, "new_password": NEW})
    assert (await client.get("/me", headers=signed(changed.json()))).status_code == 200
    assert (await client.get("/me", headers=signed(tokens["sam"]))).status_code == 401


async def test_sign_ins_from_before_the_update_still_work(client, people):  # noqa: F811
    """They carry no password mark until renewed."""
    _, ids = people
    claims = {"jti": "old", "sub": ids["sam"], "type": "refresh", "exp": datetime.now(timezone.utc) + timedelta(days=1)}
    old = jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    renewed = (await client.post("/refresh", json={"refresh_token": old})).json()
    assert security.decode_token(renewed["refresh_token"]).pwd


async def test_command_on_the_server(client, db, people, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://money.example,http://localhost:5173")
    text = await command.reset_link(db, " Boss@Example.com ")
    token = text.split("https://money.example/reset-password#")[1].split()[0]
    assert (await client.post("/reset-password", json={"token": token, "new_password": NEW})).status_code == 200
    assert await _signs_in(client, "boss", NEW)
    with pytest.raises(SystemExit, match="Email isn't set up"):
        await command.reset_link(db, "boss@example.com", by_email=True)
    with pytest.raises(SystemExit, match="No accounts use"):
        await command.reset_link(db, "nobody@example.com")


@pytest.fixture
def mailbox(db, monkeypatch):  # noqa: F811
    """A stand-in for Gmail. Its `sent` is what arrived, and `error` makes it fail."""
    class Mailbox(smtplib.SMTP):
        sent, steps, error = [], [], None

        def __init__(self, host, port, timeout, context=None):
            Mailbox.steps.append((host, port, bool(context)))

        def starttls(self, context):
            assert context.check_hostname
            Mailbox.steps.append("secure")

        def login(self, user, password):
            Mailbox.steps.append((user, password))
            if Mailbox.error:
                raise Mailbox.error

        def send_message(self, message):
            Mailbox.sent.append(message)

        def __exit__(self, *args):
            pass

    class Redis:
        counts, expires = {}, {}

        async def incr(self, key):
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]

        async def expire(self, key, seconds):
            self.expires[key] = seconds

    @asynccontextmanager
    async def session():
        yield db

    async def redis(store=Redis()):
        return store
    monkeypatch.setattr(smtplib, "SMTP", Mailbox)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Mailbox)
    monkeypatch.setattr(reset_email, "get_redis", redis)
    monkeypatch.setattr(reset_email, "async_session_factory", session)
    for name, value in {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": 587, "SMTP_USER": "site@gmail.com", "SMTP_PASSWORD": "app-password",
                        "MAIL_FROM": "", "CORS_ORIGINS": "https://money.example"}.items():
        monkeypatch.setattr(settings, name, value)
    return Mailbox


async def _forgot(client, email):  # noqa: F811
    return await client.post("/forgot-password", json={"email": email}, headers={"Host": "evil.example"})


async def test_emailed_link_works(client, people, mailbox):  # noqa: F811
    assert (await client.get("/reset-options")).json() == {"email": True}
    assert (await _forgot(client, "Sam@Example.com")).status_code == 200
    (message,) = mailbox.sent
    assert mailbox.steps == [("smtp.gmail.com", 587, False), "secure", ("site@gmail.com", "app-password")]
    assert (message["To"], message["From"]) == ("sam@example.com", "site@gmail.com")
    text, page = (message.get_body((kind,)).get_content() for kind in ("plain", "html"))
    token = text.split("https://money.example/reset-password#")[1].split()[0]
    assert f'href="https://money.example/reset-password#{token}"' in page and "evil" not in text + page
    assert (await client.post("/reset-password", json={"token": token, "new_password": NEW})).status_code == 200
    assert await _signs_in(client, "sam", NEW)


async def test_the_reply_never_says_who_has_an_account(client, people, mailbox):  # noqa: F811
    known, unknown = await _forgot(client, "sam@example.com"), await _forgot(client, "stranger@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(mailbox.sent) == 1
    mailbox.error = smtplib.SMTPAuthenticationError(535, b"no")
    failed = await _forgot(client, "sam@example.com")
    assert (failed.status_code, failed.json()) == (known.status_code, known.json())


async def test_one_person_gets_only_a_few_emails(client, people, mailbox):  # noqa: F811
    for _ in range(5):
        await _forgot(client, "sam@example.com")
    await _forgot(client, "boss@example.com")
    assert [m["To"] for m in mailbox.sent] == ["sam@example.com"] * 3 + ["boss@example.com"]


async def test_closed_accounts_get_nothing(client, db, people, mailbox):  # noqa: F811
    _, ids = people
    (await db.get(User, ids["sam"])).is_active = False
    await db.flush()
    await _forgot(client, "sam@example.com")
    assert mailbox.sent == []


async def test_without_an_email_account(client, people, mailbox, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert (await client.get("/reset-options")).json() == {"email": False}
    assert (await _forgot(client, "sam@example.com")).status_code == 503


async def test_command_can_send_it_and_explains_problems(db, people, mailbox, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "MAIL_FROM", "hello@money.example")
    assert "Sent a reset link to boss@example.com" in await command.reset_link(db, "boss@example.com", by_email=True)
    assert mailbox.steps[0] == ("smtp.gmail.com", 465, True) and mailbox.sent[0]["From"] == "hello@money.example"
    for error, words in ((smtplib.SMTPAuthenticationError(535, b"no"), "app password"), (TimeoutError("timed out"), "timed out")):
        mailbox.error = error
        with pytest.raises(SystemExit, match=words):
            await command.reset_link(db, "boss@example.com", by_email=True)
