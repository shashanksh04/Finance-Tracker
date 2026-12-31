"""Home: one currency at a time, and an honest answer to "are we covered?"."""
from datetime import date, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Account, Bill, Budget, Category, RecurringTransaction, Transaction, TransactionSplit, User
from app.schemas.analysis import DashboardSummary, HomeResponse, MonthSummary
from app.schemas.transaction import TransactionFilterParams, TransactionResponse
from app.services.analysis_service import AnalysisService
from app.services.home_service import DAYS_AHEAD, HomeService, month_window
from app.services.transaction_service import TransactionService

TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)
SOON = TODAY + timedelta(days=5)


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
            Account(id="saved", user_id="me", name="Savings", type="savings", balance=500),
            Account(id="visa", user_id="me", name="Visa", type="credit", balance=-300, created_at=datetime(2025, 1, 1)),
            Account(id="theirs", user_id="other", name="Checking", type="checking", balance=9),
            Category(id="food", user_id="me", name="Food", type="expense"),
        ])
        await session.flush()
        yield session
    await engine.dispose()


async def _home(db, currency="USD"):
    home = await HomeService(db).get_home("me", currency)
    return HomeResponse.model_validate(home).model_dump()


async def _txn(db, amount, day=TODAY, **kw):
    fields = {"account_id": "mine", "category_id": "food", "description": "Lunch", "type": "expense", "user_id": "me", **kw}
    txn = Transaction(amount=amount, date=datetime(day.year, day.month, day.day), **fields)
    db.add(txn)
    await db.flush()
    return txn


async def _put(db, row):
    db.add(row)
    await db.flush()
    return row


async def _bill(db, amount, day=SOON, **kw):
    return await _put(db, Bill(user_id="me", name="Power", amount=amount, due_date=day, **kw))


async def _recurring(db, amount, day=SOON, **kw):
    fields = {"account_id": "mine", "type": "expense", "description": "Rent", "frequency": "monthly", **kw}
    return await _put(db, RecurringTransaction(user_id="me", amount=amount, next_date=day, **fields))


@pytest.mark.asyncio
class TestCovered:
    async def test_nothing_planned_is_not_called_covered(self, db):
        covered = (await _home(db))["covered"]
        assert (covered["has_plans"], covered["balance_now"]) == (False, 1000)
        assert len(covered["points"]) == DAYS_AHEAD + 1

    async def test_lowest_day_after_bills_and_income(self, db):
        await _bill(db, 700)
        await _recurring(db, 500, SOON + timedelta(days=2))
        await _recurring(db, 2000, SOON + timedelta(days=4), type="income", description="Paycheck")
        home = await _home(db)
        assert home["covered"]["lowest"] == {"date": SOON + timedelta(days=2), "balance": -200}
        assert home["covered"]["account_names"] == ["Checking"]
        assert [(e["name"], e["amount"]) for e in home["upcoming"][:3]] == [("Power", -700), ("Rent", -500), ("Paycheck", 2000)]

    async def test_overdue_bills_still_count(self, db):
        bill = await _bill(db, 100, YESTERDAY)
        home = await _home(db)
        assert home["covered"]["lowest"] == {"date": TODAY, "balance": 900}
        assert [b["id"] for b in home["review"]["bills"]] == [bill.id] and home["upcoming"] == []
        bill.is_paid = True
        assert (await _home(db))["covered"]["lowest"]["balance"] == 1000

    async def test_moving_money_to_savings_leaves_checking(self, db):
        await _recurring(db, 200, type="transfer", to_account_id="saved")
        assert (await _home(db))["covered"]["lowest"]["balance"] == 800

    async def test_savings_are_used_only_without_checking(self, db):
        (await db.get(Account, "mine")).deleted_at = datetime(2026, 1, 1)
        covered = (await _home(db))["covered"]
        assert (covered["account_names"], covered["balance_now"]) == (["Savings"], 500)

    async def test_no_cash_account(self, db):
        for account_id in ("mine", "saved"):
            (await db.get(Account, account_id)).is_archived = True
        assert (await _home(db))["covered"] is None


@pytest.mark.asyncio
class TestCardPayments:
    """The card's statement closed yesterday and asks for 300."""

    @pytest_asyncio.fixture
    async def visa(self, db):
        card = await db.get(Account, "visa")
        card.statement_day, card.due_days = YESTERDAY.day, 11
        await db.flush()
        return card

    async def test_statement_counts_on_its_due_date(self, db, visa):
        home = await _home(db)
        assert home["covered"]["lowest"] == {"date": TODAY + timedelta(days=10), "balance": 700}
        assert (home["upcoming"][0]["name"], home["review"]["cards"]) == ("Visa payment", [])
        visa.due_days = 2
        assert [c["amount"] for c in (await _home(db))["review"]["cards"]] == [300]

    async def test_planned_payments_are_not_counted_twice(self, db, visa):
        fixed = await _recurring(db, 100, type="transfer", to_account_id="visa")
        assert (await _home(db))["covered"]["lowest"]["balance"] == 700
        fixed.amount, fixed.pays_amount_due = 0, True
        assert (await _home(db))["covered"]["lowest"]["balance"] == 700

    async def test_scheduled_payment_is_not_counted_twice(self, db, visa):
        # Saved with a future date, so both balances already include it.
        await _txn(db, 300, SOON, type="transfer", to_account_id="visa", category_id=None)
        (await db.get(Account, "mine")).balance, visa.balance = 700, 0
        covered = (await _home(db))["covered"]
        assert (covered["balance_now"], covered["lowest"]["balance"]) == (1000, 700)


@pytest.mark.asyncio
class TestCurrencies:
    async def test_totals_stay_in_one_currency(self, db):
        db.add(Account(id="euro", user_id="me", name="Euro", type="checking", balance=5000, currency="EUR"))
        await db.flush()
        await _txn(db, 10)
        await _txn(db, 99, account_id="euro")
        await _recurring(db, 400, account_id="euro")
        home = await _home(db)
        assert (home["currency"], home["other_currencies"]) == ("USD", ["EUR"])
        assert home["spending"]["total"] == home["months"][-1]["total"] == 10
        assert (home["covered"]["balance_now"], home["upcoming"]) == (1000, [])
        assert {t["currency"] for t in home["recent"]} == {"USD", "EUR"}
        euro = await _home(db, "EUR")
        assert (euro["spending"]["total"], euro["covered"]["lowest"]["balance"]) == (99, 4600)

    async def test_uses_the_accounts_currency_when_none_match(self, db):
        assert (await _home(db, "INR"))["currency"] == "USD"

    async def test_without_accounts(self, db):
        home = HomeResponse.model_validate(await HomeService(db).get_home("nobody", "INR"))
        assert (home.currency, home.covered, home.recent, home.spending.total) == ("INR", None, [], 0)


@pytest.mark.asyncio
class TestMonths:
    async def test_this_month_so_far(self, db):
        await _txn(db, 40)
        await _txn(db, 100, type="income", category_id=None)
        await _txn(db, 200, type="transfer", to_account_id="saved", category_id=None)
        await _txn(db, 25, TODAY + timedelta(days=1))  # not spent yet
        await _txn(db, 7, user_id="other", account_id="theirs")
        summary = MonthSummary.model_validate(await HomeService(db).month_summary("me", "USD"))
        assert (summary.money_in, summary.money_out, summary.kept, summary.to_review) == (100, 40, 60, 1)
        home = await _home(db)
        assert home["spending"]["total"] == 40 and len(home["recent"]) == 3
        assert home["spending"]["categories"] == [{"name": "Food", "color": None, "amount": 40}]

    async def test_next_month_counts_bills_and_card_spending_once(self, db):
        start, end = month_window(month_window(TODAY)[1])
        await _bill(db, 30, start)
        await _bill(db, 1000, end)
        await _recurring(db, 15, start, account_id="visa")
        await _recurring(db, 500, start, type="transfer", to_account_id="visa")
        assert (await _home(db))["next_month"] == {"month": start, "planned": 45}


@pytest.mark.asyncio
async def test_budgets_nearly_used(db):
    for limit in (50, 1000):
        db.add(Budget(user_id="me", category_id="food", amount=limit, period="monthly", start_date=TODAY.replace(day=1)))
    await _txn(db, 60)
    home = await _home(db)
    assert [(b["name"], b["left"]) for b in home["review"]["budgets"]] == [("Food", -10)]
    assert [b["left"] for b in home["budgets"]] == [-10, 940]


@pytest.mark.asyncio
class TestFindingTransactions:
    async def _found(self, db, **kw):
        page = await TransactionService(db).get_filtered("me", TransactionFilterParams(**kw))
        return {TransactionResponse.model_validate(t).description for t in page["items"]}

    async def test_search_and_review(self, db):
        db.add(Category(id="fun", user_id="me", name="Fun", type="expense"))
        await _txn(db, 1, description="Taco")
        await _txn(db, 2, description="Bus", category_id=None, account_id="saved")
        await _txn(db, 3, description="To savings", type="transfer", to_account_id="saved", category_id=None)
        split = await _txn(db, 4, description="Shop", category_id=None, is_split=True)
        db.add_all(TransactionSplit(transaction_id=split.id, category_id=c, amount=2, position=i) for i, c in enumerate(("food", "fun")))
        await db.flush()
        assert await self._found(db, search="food") == {"Taco", "Shop"}
        assert await self._found(db, search="saving") == {"Bus", "To savings"}
        assert await self._found(db, search="%") == set()
        assert await self._found(db, uncategorized=True) == {"Bus"}

    async def test_pages_never_repeat_a_transaction(self, db):
        for i in range(6):
            await _txn(db, i + 1, description=str(i), created_at=datetime(2026, 1, 1))
        pages = [await self._found(db, page=p, page_size=2) for p in (1, 2, 3)]
        assert set().union(*pages) == set("012345")


@pytest.mark.asyncio
async def test_forecast_ignores_overdue_bills_as_before(db):
    await _bill(db, 100, YESTERDAY)
    await _bill(db, 20)
    assert (await AnalysisService(db).get_cashflow_projection("me", 14))["total_outflow"] == 20


@pytest.mark.asyncio
class TestIPhoneHome:
    async def _summary(self, db, currency="USD"):
        summary = await AnalysisService(db).get_dashboard_summary("me", currency)
        return DashboardSummary.model_validate(summary).model_dump()

    async def test_currencies_are_never_added_together(self, db):
        await _put(db, Account(id="trip", user_id="me", name="Trip", type="checking", balance=600, currency="EUR"))
        await _put(db, Budget(user_id="me", category_id="food", amount=300, period="monthly", start_date=TODAY.replace(day=1)))
        await _txn(db, 10)
        await _txn(db, 42.5, account_id="trip")
        await _txn(db, 5, account_id="trip", type="income", category_id=None)

        dollars = await self._summary(db)
        assert (dollars["currency"], dollars["other_currencies"]) == ("USD", ["EUR"])
        assert (dollars["total_balance"], dollars["monthly_income"], dollars["monthly_expenses"]) == (1200, 0, 10)
        assert [c["amount"] for c in dollars["spending_by_category"]] == [10]
        assert dollars["budget_health"][0]["spent"] == 10
        assert {(t["amount"], t["currency"]) for t in dollars["recent_transactions"]} == {(10, "USD"), (42.5, "EUR"), (5, "EUR")}

        euros = await self._summary(db, "EUR")
        assert (euros["total_balance"], euros["monthly_income"], euros["monthly_expenses"]) == (600, 5, 42.5)

    async def test_uses_the_accounts_currency_when_none_is_in_the_chosen_one(self, db):
        summary = await self._summary(db, "INR")
        assert (summary["currency"], summary["other_currencies"], summary["total_balance"]) == ("USD", [], 1200)

    async def test_closed_accounts_leave_the_total_but_keep_their_spending(self, db):
        await _put(db, Account(id="old", user_id="me", name="Old", type="checking", balance=70, is_archived=True))
        await _txn(db, 20, account_id="old")
        summary = await self._summary(db)
        assert (summary["total_balance"], summary["monthly_expenses"]) == (1200, 20)

    async def test_budgets_say_which_period_they_cover(self, db):
        for period in ("monthly", "yearly"):
            await _put(db, Budget(user_id="me", category_id="food", amount=300, period=period, start_date=TODAY.replace(month=1, day=1)))
        assert {b["period"] for b in (await self._summary(db))["budget_health"]} == {"monthly", "yearly"}
