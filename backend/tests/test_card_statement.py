"""Credit card statements: dates, amounts, the bank's own figures and alerts."""
from datetime import date, datetime, timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Account, User
from app.schemas.account import AccountCreate, AccountResponse, AccountUpdate, StatementUpdate
from app.schemas.transaction import TransactionCreate
from app.services import card_statement as module
from app.services.account_service import AccountService
from app.services.alert_service import ALERT_TYPES, AlertService
from app.services.card_statement import card_statement, last_closing_date
from app.services.transaction_service import TransactionService

TODAY = date.today()
CLOSED = TODAY - timedelta(days=10)


@pytest.mark.parametrize("day,today,expected", [
    (5, date(2026, 12, 29), date(2026, 12, 5)),
    (29, date(2026, 12, 29), date(2026, 11, 29)),  # the closing day is not over yet
    (28, date(2026, 12, 29), date(2026, 12, 28)),
    (30, date(2026, 1, 2), date(2025, 12, 30)),
    (31, date(2026, 3, 1), date(2026, 2, 28)),
    (31, date(2028, 3, 31), date(2028, 2, 29)),
])
def test_closing_date(day, today, expected):
    assert last_closing_date(day, today) == expected


def test_a_payment_is_always_due_before_the_next_statement_replaces_it():
    for day in range(1, 32):
        for n in range(800):
            today = date(2027, 1, 1) + timedelta(days=n)
            due = last_closing_date(day, today) + timedelta(days=28)
            assert due < today or last_closing_date(day, due) == last_closing_date(day, today)


@pytest_asyncio.fixture
async def db(monkeypatch):
    monkeypatch.setattr(module, "last_closing_date", lambda day, today: CLOSED)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        for uid in ("me", "other"):
            session.add(User(id=uid, email=f"{uid}@example.com", password_hash="x", full_name=uid))
        await session.flush()
        old = datetime(2025, 1, 1)
        session.add_all([
            Account(id="bank", user_id="me", name="Checking", type="checking", balance=5000, created_at=old),
            Account(id="card", user_id="me", name="Visa", type="credit", balance=0, credit_limit=10000, statement_day=5, created_at=old),
        ])
        await session.flush()
        yield session
    await engine.dispose()


async def _add(db, amount, day, type="expense", account="card", to=None):
    return await TransactionService(db).create("me", TransactionCreate(
        account_id=account, to_account_id=to, amount=amount, type=type, description="x", date=day.isoformat()))


async def _statement(db):
    return (await AccountService(db).get_by_id("me", "card")).statement


@pytest.mark.asyncio
class TestStatement:
    async def test_only_purchases_up_to_the_closing_day_count(self, db):
        await _add(db, 1000, CLOSED)
        await _add(db, 300, CLOSED + timedelta(days=1))
        s = await _statement(db)
        assert (s["balance"], s["min_payment"], s["amount_due"], s["min_due"]) == (1000, 50, 1000, 50)
        assert s["due_date"] == (CLOSED + timedelta(days=21)).isoformat()

    async def test_payment_reduces_what_is_due_but_not_the_statement(self, db):
        await _add(db, 1000, CLOSED)
        await _add(db, 300, TODAY)
        payment = await _add(db, 30, TODAY, "transfer", "bank", "card")
        s = await _statement(db)
        assert (s["balance"], s["paid"], s["amount_due"], s["min_due"]) == (1000, 30, 970, 20)
        await _add(db, 2000, TODAY, "transfer", "bank", "card")
        s = await _statement(db)
        assert (s["balance"], s["amount_due"], s["min_due"]) == (1000, 0, 0)
        await TransactionService(db).delete("me", payment["id"] if isinstance(payment, dict) else payment.id)
        assert (await _statement(db))["balance"] == 1000

    async def test_late_entry_lands_on_the_right_statement(self, db):
        await _add(db, 1000, CLOSED)
        await _add(db, 200, CLOSED - timedelta(days=3))
        assert (await _statement(db))["balance"] == 1200

    async def test_overpaid_card_owes_nothing(self, db):
        await _add(db, 50, CLOSED, "income")
        s = await _statement(db)
        assert (s["balance"], s["amount_due"], s["min_due"]) == (0, 0, 0)

    async def test_no_statement_without_a_day_or_on_other_accounts(self, db):
        svc = AccountService(db)
        assert (await svc.get_by_id("me", "bank")).statement is None
        account = await svc.update("me", "card", AccountUpdate(statement_day=None, credit_limit=None, due_days=None))
        assert (account.statement, account.credit_limit, account.due_days) == (None, None, 21)

    async def test_card_added_after_its_due_date_is_not_overdue(self, db):
        account = await AccountService(db).create("me", AccountCreate(name="New", type="credit", balance=-500, statement_day=5, due_days=2))
        assert account.statement is None
        account = await AccountService(db).create("me", AccountCreate(name="New", type="credit", balance=-500, statement_day=5))
        assert AccountResponse.model_validate(account).statement.amount_due == 500

    async def test_bank_figures_replace_calculated_ones_until_the_next_statement(self, db, monkeypatch):
        svc = AccountService(db)
        await _add(db, 1000, CLOSED)
        await _add(db, 100, TODAY, "transfer", "bank", "card")
        due = CLOSED + timedelta(days=15)
        s = (await svc.update_statement("me", "card", StatementUpdate(
            statement_date=CLOSED, balance=1040.5, min_payment=200, due_date=due))).statement
        assert (s["balance"], s["amount_due"], s["min_due"], s["due_date"], s["is_entered"]) == (1040.5, 940.5, 100, due.isoformat(), True)
        assert (await svc.update_statement("me", "card", StatementUpdate(statement_date=CLOSED))).statement["balance"] == 1000
        await svc.update_statement("me", "card", StatementUpdate(statement_date=CLOSED, balance=1))
        monkeypatch.setattr(module, "last_closing_date", lambda day, today: TODAY - timedelta(days=1))
        s = await _statement(db)
        assert (s["balance"], s["is_entered"]) == (1000, False)
        with pytest.raises(HTTPException) as e:
            await svc.update_statement("me", "card", StatementUpdate(statement_date=CLOSED, balance=1))
        assert e.value.status_code == 409

    async def test_other_people_and_bad_dates_are_refused(self, db):
        svc = AccountService(db)
        for user, account, due, code in [("other", "card", None, 404), ("me", "bank", None, 422), ("me", "card", CLOSED - timedelta(days=1), 422), ("me", "card", CLOSED + timedelta(days=61), 422)]:
            with pytest.raises(HTTPException) as e:
                await svc.update_statement(user, account, StatementUpdate(statement_date=CLOSED, balance=1, due_date=due))
            assert e.value.status_code == code


@pytest.mark.asyncio
class TestCardAlerts:
    async def _alerts(self, db):
        return [a for a in await AlertService(db).generate_alerts("me") if a.type == "card_due"]

    async def test_alert_once_when_due_soon_and_unpaid(self, db):
        await _add(db, 1000, CLOSED)
        assert await self._alerts(db) == []  # due in 11 days
        await AccountService(db).update("me", "card", AccountUpdate(due_days=12))
        (alert,) = await self._alerts(db)
        assert alert.message.startswith("$1,000.00, at least $50.00, is due ") and alert.severity == "warning"
        assert await self._alerts(db) == []

    async def test_overdue_is_critical_and_paid_is_silent(self, db):
        await _add(db, 1000, CLOSED)
        await AccountService(db).update("me", "card", AccountUpdate(due_days=9))
        await _add(db, 1000, TODAY, "transfer", "bank", "card")
        assert await self._alerts(db) == []
        await _add(db, 1, CLOSED)
        (alert,) = await self._alerts(db)
        assert alert.severity == "critical" and "was due" in alert.message

    async def test_new_alert_type_reaches_people_with_saved_preferences(self, db):
        svc = AlertService(db)
        await svc.update_preference("me", "bill_due", False)
        prefs = {p.alert_type: p.enabled for p in await svc.get_preferences("me")}
        assert set(prefs) == set(ALERT_TYPES) and prefs["bill_due"] is False
        assert len(await svc.get_preferences("me")) == len(ALERT_TYPES)
