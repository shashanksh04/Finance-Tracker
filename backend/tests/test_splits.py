"""Split transactions: valid shares, unchanged balances, and correct totals by category."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.copilot.tools.finance_tools import get_recent_transactions, get_spending_by_category
from app.core.database import Base
from app.models import Account, Budget, Category, Transaction, TransactionSplit, User
from app.schemas.recurring import RecurringCreate, RecurringUpdate
from app.schemas.transaction import TransactionCreate, TransactionFilterParams, TransactionUpdate
from app.services.analysis_service import AnalysisService
from app.services.budget_advisor_service import BudgetAdvisorService
from app.services.budget_service import BudgetService
from app.services.recurring_service import RecurringService
from app.services.sync_service import SyncService
from app.services.transaction_service import TransactionService

TODAY = date.today()
LAST_MONTH = TODAY.replace(day=1) - timedelta(days=1)
USER = SimpleNamespace(settings={})


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        for uid in ("me", "other"):
            session.add(User(id=uid, email=f"{uid}@example.com", password_hash="x", full_name=uid))
        await session.flush()
        session.add_all([
            Account(id="mine", user_id="me", name="Checking", type="checking", balance=1000),
            Account(id="mine2", user_id="me", name="Savings", type="savings", balance=0),
            Category(id="food", user_id="me", name="Food", type="expense"),
            Category(id="home", user_id="me", name="Home", type="expense"),
            Category(id="theirs", user_id="other", name="Private", type="expense"),
        ])
        await session.flush()
        yield session
    await engine.dispose()


def _shares(*pairs):
    return [{"category_id": c, "amount": a} for c, a in pairs]


async def _add(db, amount=100, splits=(("food", 60), ("home", 40)), day=TODAY, **kw):
    fields = {"account_id": "mine", "type": "expense", "description": "Shop", **kw}
    return await TransactionService(db).create("me", TransactionCreate(
        amount=amount, date=day, splits=_shares(*splits) if splits else None, **fields))


async def _update(db, txn, **kw):
    return await TransactionService(db).update("me", txn["id"], TransactionUpdate(**kw))


async def _balance(db, account="mine"):
    return float((await db.execute(select(Account.balance).where(Account.id == account))).scalar_one())


def _amounts(txn):
    return [(s["category_id"], s["amount"]) for s in txn["splits"]]


@pytest.mark.asyncio
class TestEditing:
    async def test_split_is_one_transaction_with_one_balance_change(self, db):
        txn = await _add(db, category_id="food")
        assert _amounts(txn) == [("food", 60), ("home", 40)] and txn["category_id"] is None
        assert await _balance(db) == 900
        page = await TransactionService(db).get_filtered("me", TransactionFilterParams())
        assert page["total"] == 1 and _amounts(page["items"][0]) == [("food", 60), ("home", 40)]
        await TransactionService(db).delete("me", txn["id"])
        assert await _balance(db) == 1000

    @pytest.mark.parametrize("splits,code", [
        ((("food", 100),), 422), ((("food", 60), ("home", 30)), 422), ((("food", 60), ("home", 50)), 422),
        ((("food", 99.999), ("home", 0.001)), 422), ((("food", 60), ("theirs", 40)), 404), ((("food", 60), ("nope", 40)), 404)])
    async def test_bad_splits_are_refused(self, db, splits, code):
        with pytest.raises(HTTPException) as e:
            await _add(db, splits=splits)
        assert e.value.status_code == code
        txn = await _add(db)
        with pytest.raises(HTTPException) as e:
            await _update(db, txn, splits=_shares(*splits))
        assert e.value.status_code == code
        assert _amounts(await TransactionService(db).get_by_id("me", txn["id"])) == [("food", 60), ("home", 40)]

    async def test_cents_add_up(self, db):
        assert len(_amounts(await _add(db, amount=0.3, splits=(("food", 0.1), ("home", 0.2))))) == 2
        assert len(_amounts(await _add(db, amount=100, splits=(("food", 33.33), ("home", 33.33), (None, 33.34))))) == 3

    async def test_amount_cannot_change_without_the_split(self, db):
        txn = await _add(db)
        for change in ({"amount": 90}, {"type": "income"}, {"category_id": "food"}):
            with pytest.raises(HTTPException) as e:
                await _update(db, txn, **change)
            assert e.value.status_code == 422
        same = await _update(db, txn, amount=100, type="expense", description="New", category_id="")
        assert same["description"] == "New" and len(same["splits"]) == 2
        changed = await _update(db, txn, amount=90, splits=_shares(("home", 50), ("food", 40)))
        assert _amounts(changed) == [("home", 50), ("food", 40)]
        assert await _balance(db) == 910

    async def test_split_and_unsplit(self, db):
        txn = await _add(db, splits=None, category_id="food")
        assert txn["splits"] == []
        assert (await _update(db, txn, splits=_shares(("food", 1), ("home", 99))))["category_id"] is None
        back = await _update(db, txn, splits=[], category_id="home")
        assert (back["category_id"], back["splits"]) == ("home", [])
        assert (await db.execute(select(TransactionSplit))).first() is None

    async def test_transfer_drops_the_split(self, db):
        txn = await _update(db, await _add(db), type="transfer", to_account_id="mine2")
        assert txn["splits"] == [] and await _balance(db, "mine2") == 100
        assert (await db.execute(select(TransactionSplit))).first() is None

    async def test_deleted_category_can_stay_but_not_be_added(self, db):
        txn, other = await _add(db), await _add(db, splits=None)
        (await db.get(Category, "home")).deleted_at = datetime(2026, 1, 1)
        await db.flush()
        assert len((await _update(db, txn, splits=_shares(("food", 70), ("home", 30))))["splits"]) == 2
        with pytest.raises(HTTPException):
            await _update(db, other, splits=_shares(("food", 70), ("home", 30)))


@pytest.mark.asyncio
class TestCounting:
    async def _setup(self, db):
        await _add(db)
        await _add(db, amount=10, splits=None, category_id="food")
        await _add(db, amount=5, splits=((None, 2), ("food", 3)))

    async def test_filter_finds_partly_matching_transactions(self, db):
        await self._setup(db)
        found = lambda c: TransactionService(db).get_filtered("me", TransactionFilterParams(category_id=c))
        assert ((await found("food"))["total"], (await found("home"))["total"]) == (3, 1)

    async def test_analysis(self, db):
        await self._setup(db)
        svc = AnalysisService(db)
        end = TODAY + timedelta(days=1)
        everything = await svc._analyze_period("me", TODAY, end)
        assert (everything["total_expenses"], everything["transaction_count"]) == (115, 3)
        assert {c["category_name"]: c["amount"] for c in everything["category_breakdown"]} == {"Food": 73, "Home": 40, "Uncategorized": 2}
        food = await svc._analyze_period("me", TODAY, end, category_id="food")
        assert (food["total_expenses"], food["transaction_count"]) == (73, 3)

    async def test_budgets_and_rollover(self, db):
        await self._setup(db)
        await _add(db, day=LAST_MONTH)
        start = LAST_MONTH.replace(day=1)
        db.add_all([Budget(user_id="me", category_id=c, amount=100, period="monthly", start_date=start, rollover=True) for c in ("food", "home", None)])
        await db.flush()
        got = {b["category_name"]: (b["spent"], b["carried_over"]) for b in await BudgetService(db).get_active_with_spending("me")}
        assert got == {"Food": (73, 40), "Home": (40, 60), None: (115, 0)}

    async def test_copilot_and_advisor(self, db, monkeypatch):
        await self._setup(db)
        spending = await get_spending_by_category(db, "me", USER, period="this_month")
        assert {i["category"]: i["amount"] for i in spending["items"]} == {"Food": 73, "Home": 40, "Uncategorized": 2}
        assert spending["total"] == 115
        assert (await get_spending_by_category(db, "me", USER, period="this_month", category_name="Home"))["total"] == 40
        (item,) = (await get_recent_transactions(db, "me", USER, category="Home"))["transactions"]
        assert item["split"] == [{"category": "Food", "amount": 60}, {"category": "Home", "amount": 40}]
        seen = {}

        async def polish(self, recommendations, spending, income):
            seen.update({s["category"]: s["spent"] for s in spending})
        monkeypatch.setattr(BudgetAdvisorService, "_polish", polish)
        await BudgetAdvisorService(db).get_recommendations("me")
        assert seen == {"Food": 73, "Home": 40}


@pytest.mark.asyncio
class TestSync:
    async def _push(self, db, txn, **values):
        row = {"id": txn["id"], "updated_at": "2100-01-01T00:00:00", **values}
        await SyncService(db).push_changes("me", {"transactions": {"updated": [row]}})
        return await TransactionService(db).get_by_id("me", txn["id"])

    async def test_split_survives_other_edits_and_ends_with_a_new_amount(self, db):
        txn = await _add(db)
        kept = await self._push(db, txn, description="Renamed", category_id="food", amount=100, is_split=False)
        assert kept["description"] == "Renamed" and kept["category_id"] is None and len(kept["splits"]) == 2
        ended = await self._push(db, txn, amount=80, category_id="food")
        assert (ended["category_id"], ended["splits"]) == ("food", [])
        assert await _balance(db) == 920


@pytest.mark.asyncio
class TestRecurring:
    async def _add(self, db, splits=(("food", 60), ("home", 40)), **kw):
        fields = {"account_id": "mine", "type": "expense", "description": "Box", "frequency": "monthly", "amount": 100, "next_date": TODAY, **kw}
        return await RecurringService(db).create("me", RecurringCreate(splits=_shares(*splits) if splits else None, **fields))

    async def _change(self, db, item, **kw):
        return await RecurringService(db).update("me", item["id"], RecurringUpdate(**kw))

    async def test_posts_split_transactions(self, db):
        item = await self._add(db, category_id="food")
        assert item["category_id"] is None and [s["category_name"] for s in item["splits"]] == ["Food", "Home"]
        await self._add(db, splits=None, category_id="food", amount=5)
        assert len(await RecurringService(db).process_due()) == 2
        page = await TransactionService(db).get_filtered("me", TransactionFilterParams())
        assert sorted(_amounts(t) for t in page["items"]) == [[], [("food", 60), ("home", 40)]]
        assert await _balance(db) == 895
        spending = await get_spending_by_category(db, "me", USER, period="this_month")
        assert {i["category"]: i["amount"] for i in spending["items"]} == {"Food": 65, "Home": 40}

    async def test_bad_splits_are_refused(self, db):
        item = await self._add(db)
        for splits, code in (((("food", 100),), 422), ((("food", 60), ("home", 30)), 422), ((("food", 60), ("theirs", 40)), 404)):
            for attempt in (self._add(db, splits=splits), self._change(db, item, splits=_shares(*splits))):
                with pytest.raises(HTTPException) as e:
                    await attempt
                assert e.value.status_code == code

    async def test_edits(self, db):
        item = await self._add(db)
        for change in ({"amount": 90}, {"category_id": "food"}):
            with pytest.raises(HTTPException) as e:
                await self._change(db, item, **change)
            assert e.value.status_code == 422
        assert len((await self._change(db, item, is_active=False, amount=100))["splits"]) == 2
        (await db.get(Category, "home")).deleted_at = datetime(2026, 1, 1)
        await db.flush()
        assert _amounts(await self._change(db, item, amount=90, splits=_shares(("home", 50), ("food", 40)))) == [("home", 50), ("food", 40)]
        single = await self._change(db, item, splits=[], category_id="food", amount=70)
        assert (single["category_id"], single["splits"], single["amount"]) == ("food", [], 70)

    async def test_sync(self, db):
        item = await self._add(db)

        async def push(**values):
            row = {"id": item["id"], "updated_at": "2100-01-01T00:00:00", **values}
            await SyncService(db).push_changes("me", {"recurring_transactions": {"updated": [row]}})
            return await RecurringService(db).get_by_id("me", item["id"])
        kept = await push(description="New", category_id="food", amount=100)
        assert kept["description"] == "New" and kept["category_id"] is None and len(kept["splits"]) == 2
        ended = await push(amount=80, category_id="food")
        assert (ended["category_id"], ended["splits"]) == ("food", [])
