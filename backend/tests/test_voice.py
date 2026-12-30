"""Speech: audio -> text -> a transaction the user confirms."""
import asyncio
import json
import threading
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from app.api.deps import get_current_user
from app.api.routes import voice
from app.api.routes.auth import limiter
from app.core.config import settings
from app.core.database import get_db
from app.services import voice_service, whisper_service
from app.services.voice_service import VoiceService, _clean_llm, parse_locally, parse_with_llm
from app.services.whisper_service import SAMPLE_RATE, WhisperService

TODAY = date(2026, 12, 29)  # a Tuesday


@pytest.mark.parametrize("text,amount,kind,description,merchant", [
    ("I spent $10 on coffee.", 10, "expense", "Coffee", None),
    ("Spent 15.50 at Blue Cafe for lunch yesterday", 15.5, "expense", "Lunch", "Blue Cafe"),
    ("On the 5th I spent 20 dollars on lunch", 20, "expense", "Lunch", None),
    ("Paid 12 dollars at 7 Eleven", 12, "expense", None, None),
    ("I bought 3 coffees for $14", 14, "expense", None, None),
    ("Bought groceries for ₹1,20,500", 120500, "expense", None, None),
    ("Paid 1.5 lakh rupees for rent", 150000, "expense", "Rent", None),
    ("Spent 2k on flights", 2000, "expense", "Flights", None),
    ("Spent twenty five dollars on books", 25, "expense", "Books", None),
    ("Spent two hundred and fifty rupees at Big Bazaar", 250, "expense", "Big Bazaar", "Big Bazaar"),
    ("At 5 pm I spent 30 at Shell", 30, "expense", "Shell", "Shell"),
    ("I made a purchase of 40 dollars", 40, "expense", None, None),
    ("Received 500 from John", 500, "income", "John", "John"),
    ("I got paid 3000 dollars today", 3000, "income", None, None),
    ("My salary of 5,000 came in", 5000, "income", None, None),
])
def test_local_parser(text, amount, kind, description, merchant):
    out = parse_locally(text, TODAY)
    assert (out["amount"], out["type"]) == (amount, kind)
    if description:
        assert (out["description"], out["merchant"]) == (description, merchant)


@pytest.mark.parametrize("text", ["", "hello there", "I spent nothing", "zero dollars", "it was the 5th"])
def test_local_parser_needs_an_amount(text):
    assert parse_locally(text, TODAY) is None


@pytest.mark.parametrize("text,expected", [
    ("spent 5 today", TODAY), ("spent 5", TODAY),
    ("spent 5 yesterday", date(2026, 12, 28)), ("spent 5 the day before yesterday", date(2026, 12, 27)),
    ("3 days ago I spent 5 dollars", date(2026, 12, 26)),
    ("spent 5 on Friday", date(2026, 12, 25)), ("spent 5 last Tuesday", date(2026, 12, 22)),
])
def test_spoken_dates_use_the_users_day(text, expected):
    out = parse_locally(text, TODAY)
    assert (out["amount"], out["date"]) == (5, expected)


@pytest.mark.parametrize("amount", [None, "", "abc", "NaN", "Infinity", 0, 1e15, [1]])
def test_unusable_ai_amount_is_dropped(amount):
    assert _clean_llm({"amount": amount, "type": "expense"}, "spent 5", TODAY) is None


def test_unusable_ai_fields_do_not_break_the_entry():
    out = _clean_llm({"amount": "-12", "type": "weird", "description": 5, "merchant": " ", "date": "last week"},
                     "spent 12 yesterday", TODAY)
    assert out == {"amount": 12, "type": "expense", "description": "spent 12 yesterday", "merchant": None,
                   "date": date(2026, 12, 28)}
    assert _clean_llm({"amount": 1, "date": "2030-01-01"}, "x", TODAY)["date"] == TODAY
    assert _clean_llm("not an object", "x", TODAY) is None


@pytest.mark.asyncio
async def test_ai_request_is_authenticated(monkeypatch):
    seen = {}

    def reply(request):
        seen.update(url=str(request.url), auth=request.headers.get("authorization"), body=json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": '{"amount": 9, "type": "expense", "description": "Tea"}'}})

    client = httpx.AsyncClient
    monkeypatch.setattr(voice_service.httpx, "AsyncClient",
                        lambda **kw: client(transport=httpx.MockTransport(reply), **kw))
    monkeypatch.setattr(settings, "OLLAMA_API_KEY", "test-key")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "https://ai.test")
    assert (await parse_with_llm("nine for tea", TODAY))["amount"] == 9
    assert (seen["url"], seen["auth"]) == ("https://ai.test/api/chat", "Bearer test-key")
    assert "2026-12-29" in seen["body"]["messages"][0]["content"]


def test_copilot_model_is_authenticated(monkeypatch):
    from app.copilot.agents.base import create_llm
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    monkeypatch.setattr(settings, "OLLAMA_API_KEY", "test-key")
    assert create_llm()._async_client._client.headers["authorization"] == "Bearer test-key"


class FakeDB:
    def __init__(self):
        self.calls = []

    async def commit(self):
        self.calls.append("commit")

    async def rollback(self):
        self.calls.append("rollback")


@pytest.fixture
def parsing(monkeypatch):
    """VoiceService with the database lookups replaced; edit `env` to change what they return."""
    env = SimpleNamespace(rule=None, suggestion=None, delay=0, db=FakeDB(), accounts=[
        SimpleNamespace(id="cash", type="cash", is_archived=False),
        SimpleNamespace(id="old", type="checking", is_archived=True),
        SimpleNamespace(id="bank", type="checking", is_archived=False)])

    async def no_llm(*_):
        return None

    async def accounts(self, user_id):
        return env.accounts

    async def rule(self, *_):
        return env.rule, None

    async def suggest(self, *_):
        await asyncio.sleep(env.delay)
        return env.suggestion

    monkeypatch.setattr(voice_service, "parse_with_llm", no_llm)
    monkeypatch.setattr(voice_service.AccountService, "get_all", accounts)
    monkeypatch.setattr(voice_service.CategoryRuleService, "match_transaction", rule)
    monkeypatch.setattr(voice_service.CategorizationService, "suggest_category", suggest)
    return env


@pytest.mark.asyncio
async def test_parse_picks_account_and_category(parsing):
    async def run(text="spent 10 on tea"):
        return (await VoiceService(parsing.db).parse("me", text, TODAY))[0]

    parsing.suggestion = SimpleNamespace(id="food", type="expense")
    txn = await run()
    assert (txn.account_id, txn.category_id) == ("bank", "food")  # not the first account, not the archived one
    assert (await run("received 10 from Sam")).category_id is None  # an expense category does not fit income
    parsing.rule = "ruled"
    assert (await run()).category_id == "ruled"  # the user's own rule wins
    parsing.accounts = []
    assert (await run()).account_id == ""


@pytest.mark.asyncio
async def test_slow_category_suggestion_is_abandoned(parsing, monkeypatch):
    monkeypatch.setattr(voice_service, "CATEGORY_TIMEOUT", 0.01)
    parsing.delay = 5
    txn, source = await VoiceService(parsing.db).parse("me", "spent 10 on tea", TODAY)
    assert (txn.amount, txn.category_id, source) == (10, None, "local")
    assert parsing.db.calls == ["commit", "rollback"]


@pytest.fixture
def model(monkeypatch):
    fake = SimpleNamespace(text=" Spent 10 on coffee. ", audio=[0.0] * SAMPLE_RATE, threads=[], fail=None)

    def load():
        fake.threads.append(threading.current_thread())
        if fake.fail == "load":
            raise RuntimeError("no model")
        return SimpleNamespace(transcribe=lambda audio, **kw: (iter([SimpleNamespace(text=fake.text)]), None))

    def decode(data):
        if data == b"junk":
            raise ValueError("bad audio")
        if fake.fail == "decoder":
            raise TypeError("incompatible library")
        return fake.audio

    monkeypatch.setattr(WhisperService, "get_model", staticmethod(load))
    monkeypatch.setattr(whisper_service, "_decode", decode)
    return fake


@pytest_asyncio.fixture
async def client():
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(voice.router)
    db = FakeDB()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="me")
    app.dependency_overrides[get_db] = lambda: db
    limiter.enabled = False
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.db = db
        yield c
    limiter.enabled = True


async def _send(client, data=b"audio"):
    r = await client.post("/api/voice/transcribe", files={"file": ("voice.webm", data)})
    return r.status_code, r.json()


@pytest.mark.asyncio
async def test_transcribe(client, model):
    assert await _send(client) == (200, {"text": "Spent 10 on coffee."})
    assert model.threads[0] is not threading.main_thread()  # loading never freezes the server
    assert client.db.calls == ["commit"]


@pytest.mark.asyncio
async def test_transcribe_failures_are_told_apart(client, model, monkeypatch):
    assert (await _send(client, b""))[0] == 400
    assert (await _send(client, b"junk")) == (400, {"detail": "That recording could not be read"})
    model.text = " "
    assert (await _send(client))[0] == 422
    model.audio = [0.0] * (SAMPLE_RATE * 121)
    assert (await _send(client))[0] == 400
    for fault in ("load", "decoder"):  # our fault, not the recording's
        model.fail = fault
        assert (await _send(client))[0] == 503
    monkeypatch.setattr(voice, "MAX_AUDIO_BYTES", 3)
    assert (await _send(client))[0] == 413


@pytest.mark.asyncio
async def test_parse_route(client, parsing):
    async def post(text, today="2026-12-29"):
        return await client.post("/api/voice/parse", json={"text": text, "today": today})

    r = await post("Spent 10 on tea yesterday")
    assert r.status_code == 200 and r.json()["source"] == "local"
    assert (r.json()["transaction"]["date"], r.json()["transaction"]["amount"]) == ("2026-12-28", 10)
    for text in ("hello", "   ", "", "x" * 1001):
        assert (await post(text)).status_code == 422


def test_paddle_is_never_tried_on_a_raspberry_pi(monkeypatch):
    from app.services import ocr_service
    monkeypatch.setattr(ocr_service.sys, "platform", "linux")
    monkeypatch.setattr(ocr_service.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(ocr_service.OCRService, "_paddle_ok", None)
    monkeypatch.setattr(ocr_service.subprocess, "run", lambda *a, **k: pytest.fail("probed PaddleOCR"))
    assert ocr_service.OCRService.engine_name() == "easyocr"
