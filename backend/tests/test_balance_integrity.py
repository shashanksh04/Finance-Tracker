"""Balance, budget and net-worth behaviour against a real (in-memory) database.

These run the actual services and queries rather than mocks, because the bugs
they guard against lived in the queries: missing ownership filters, the wrong
date window, and sign handling.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401  (registers every table)
from app.copilot.tools.action_tools import make_action_tools
from app.copilot.copilot_service import CopilotService
from app.copilot.nodes.context_builder import make_context_builder
from app.copilot.nodes.insight_generator import run_insights
from app.copilot.rag_engine import RAGEngine
from app.copilot.tools import finance_tools
from app.copilot.tools.finance_tools import get_budget_health
from app.core.database import Base
from app.models.account import Account
from app.models.alert import Alert
from app.models.bill import Bill
from app.models.budget import Budget
from app.models.category import Category
from app.models.category_rule import CategoryRule
from app.models.goal import Goal
from app.models.memory import FinancialMemory
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.account import AccountCreate, AccountResponse, AccountUpdate
from app.schemas.alert import AlertCreate
from app.schemas.bill import BillCreate, BillUpdate
from app.schemas.budget import BudgetCreate, BudgetResponse, BudgetUpdate
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.schemas.category_rule import CategoryRuleCreate, CategoryRuleUpdate
from app.schemas.goal import GoalCreate, GoalResponse, GoalUpdate
from app.schemas.import_schema import ImportOptions
from app.schemas.memory import MemoryUpdate
from app.schemas.recurring import RecurringCreate, RecurringUpdate
from app.schemas.transaction import TransactionCreate, TransactionFilterParams, TransactionUpdate
from app.services.account_service import AccountService
from app.services.alert_service import AlertService
from app.services.analysis_service import AnalysisService, split_balance
from app.services.bill_service import BillService
from app.services.budget_advisor_service import BudgetAdvisorService
from app.services.budget_service import BudgetService, budget_window, current_budget_window, unspent_carry
from app.services.categorization_service import CategorizationService
from app.services.category_rule_service import CategoryRuleService
from app.services.category_service import CategoryService
from app.services.goal_service import GoalService
from app.services.import_service import ImportService
from app.services.memory_service import MemoryService
from app.services.recurring_service import RecurringService
from app.services.sync_service import SYNC_WRITABLE_FIELDS, SyncService
from app.services.transaction_service import TransactionService

TODAY = date.today()
MONTH_START = TODAY.replace(day=1)
LAST_MONTH = MONTH_START - timedelta(days=1)
LONG_AGO = date(TODAY.year - 1, 1, 1)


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
            Account(id="mine2", user_id="me", name="Savings", type="savings", balance=500),
            Account(id="theirs", user_id="other", name="Checking", type="checking", balance=1000),
            Category(id="food", user_id="me", name="Food", type="expense"),
            Category(id="their_cat", user_id="other", name="Private", type="expense"),
            Category(id="old_cat", user_id="me", name="Old", type="expense", deleted_at=datetime(2026, 1, 1)),
        ])
        await session.flush()
        yield session
    await engine.dispose()


async def _balance(db, account_id):
    return (await db.execute(select(Account.balance).where(Account.id == account_id))).scalar_one()


async def _expense(db, amount, day=TODAY, **kw):
    fields = {"account_id": "mine", "category_id": "food", "description": "Lunch", "type": "expense", **kw}
    txn = Transaction(user_id="me", amount=amount, date=datetime(day.year, day.month, day.day), **fields)
    db.add(txn)
    await db.flush()
    return txn


async def _budget(db, **kw):
    fields = {"category_id": "food", "amount": 100, "period": "monthly", "start_date": LONG_AGO, **kw}
    budget = Budget(user_id="me", **fields)
    db.add(budget)
    await db.flush()
    return budget


def _recurring(**kw):
    fields = {"account_id": "mine", "amount": 50, "type": "expense", "description": "Gym",
              "frequency": "monthly", "next_date": TODAY, **kw}
    return fields


@pytest.mark.asyncio
class TestAccountOwnership:
    async def test_transaction_cannot_move_to_another_users_account(self, db):
        txn = await _expense(db, 100)
        with pytest.raises(HTTPException) as exc:
            await TransactionService(db).update("me", txn.id, TransactionUpdate(account_id="theirs"))
        assert exc.value.status_code == 404
        assert txn.account_id == "mine"
        assert await _balance(db, "mine") == 1000
        assert await _balance(db, "theirs") == 1000

    async def test_transaction_moves_between_own_accounts(self, db):
        txn = await _expense(db, 100)
        await TransactionService(db).update("me", txn.id, TransactionUpdate(account_id="mine2", amount=150))
        assert await _balance(db, "mine") == 1100
        assert await _balance(db, "mine2") == 350

    async def test_edit_in_place_reverses_then_applies(self, db):
        txn = await _expense(db, 100)
        await TransactionService(db).update("me", txn.id, TransactionUpdate(amount=30, type="income"))
        assert await _balance(db, "mine") == 1130

    async def test_recurring_create_and_update_reject_foreign_account(self, db):
        svc = RecurringService(db)
        with pytest.raises(HTTPException):
            await svc.create("me", RecurringCreate(**_recurring(account_id="theirs")))
        item = await svc.create("me", RecurringCreate(**_recurring()))
        with pytest.raises(HTTPException):
            await svc.update("me", item["id"], RecurringUpdate(account_id="theirs"))
        updated = await svc.update("me", item["id"], RecurringUpdate(account_id="mine2"))
        assert updated["account_id"] == "mine2"

    async def test_due_recurring_never_posts_to_a_foreign_account(self, db):
        bad = RecurringTransaction(user_id="me", **_recurring(account_id="theirs"))
        good = RecurringTransaction(user_id="me", **_recurring())
        db.add_all([bad, good])
        await db.flush()
        await RecurringService(db).process_due()
        assert await _balance(db, "theirs") == 1000
        assert await _balance(db, "mine") == 950
        assert bad.is_active is False
        rows = (await db.execute(select(Transaction.account_id))).scalars().all()
        assert rows == ["mine"]

    async def test_import_rejects_foreign_default_account(self, db, tmp_path):
        csv = tmp_path / "rows.csv"
        csv.write_text("Date,Amount,Description\n2026-01-05,10,Tea\n")
        with pytest.raises(HTTPException):
            await ImportService(db).execute("me", str(csv), ImportOptions(default_account_id="theirs"))
        assert await _balance(db, "theirs") == 1000

    @pytest.mark.parametrize("table", ["transactions", "recurring_transactions"])
    async def test_sync_push_rejects_foreign_account(self, db, table):
        record = {"id": "r1", **_recurring(account_id="theirs")}
        for operation in ("created", "updated"):
            with pytest.raises(HTTPException):
                await SyncService(db).push_changes("me", {table: {operation: [record]}})


@pytest.mark.asyncio
class TestClearingFields:
    async def test_blank_optional_fields_are_cleared(self, db):
        txn = await _expense(db, 10, merchant="Cafe", notes="with Sam")
        await TransactionService(db).update("me", txn.id, TransactionUpdate(category_id="", merchant="", notes=""))
        assert (txn.category_id, txn.merchant, txn.notes) == (None, None, None)

    async def test_transaction_without_a_description_can_be_edited(self, db):
        txn = await _expense(db, 10, description="")
        await TransactionService(db).update("me", txn.id, TransactionUpdate(description="", amount=20))
        assert (txn.description, txn.amount) == ("", Decimal("20"))

    async def test_omitted_and_required_fields_are_kept(self, db):
        txn = await _expense(db, 10, merchant="Cafe")
        await TransactionService(db).update("me", txn.id, TransactionUpdate(account_id="", amount=None))
        assert (txn.account_id, txn.merchant, txn.amount) == ("mine", "Cafe", Decimal("10"))


class TestBudgetWindow:
    @pytest.mark.parametrize("period, start, end", [
        ("weekly", date(2026, 12, 28), date(2027, 1, 4)),
        ("monthly", date(2026, 12, 1), date(2027, 1, 1)),
        ("quarterly", date(2026, 10, 1), date(2027, 1, 1)),
        ("yearly", date(2026, 1, 1), date(2027, 1, 1)),
    ])
    def test_period_containing_the_day(self, period, start, end):
        assert budget_window(period, date(2026, 12, 29)) == (start, end)

    @pytest.mark.parametrize("start, end, expected", [
        (date(2026, 1, 15), None, date(2026, 6, 1)),               # running: this month
        (date(2026, 8, 1), None, date(2026, 8, 1)),                # not started: first period
        (date(2026, 1, 1), date(2026, 3, 31), date(2026, 3, 1)),   # ended: last period
    ])
    def test_window_is_clamped_to_the_budget(self, start, end, expected):
        budget = SimpleNamespace(period="monthly", start_date=start, end_date=end)
        assert current_budget_window(budget, date(2026, 6, 10))[0] == expected


@pytest.mark.asyncio
class TestBudgetSpending:
    async def test_monthly_budget_counts_only_this_month(self, db):
        await _budget(db)
        await _expense(db, 80, LAST_MONTH)
        await _expense(db, 30)
        item = (await BudgetService(db).get_all("me"))["items"][0]
        assert (item["spent"], item["remaining"]) == (30, 70)

    async def test_every_budget_view_uses_the_budgets_own_period(self, db, monkeypatch):
        async def no_polish(*args):
            return None
        monkeypatch.setattr(BudgetAdvisorService, "_polish", no_polish)
        await _budget(db, period="yearly", amount=1000)
        await _expense(db, 200, date(TODAY.year, 1, 1))
        await _expense(db, 30)
        await _expense(db, 500, date(TODAY.year - 1, 12, 31))

        dashboard = await AnalysisService(db).get_dashboard_summary("me")
        assert dashboard["budget_health"][0]["spent"] == 230
        copilot = await get_budget_health(db, "me", None)
        assert copilot["budgets"][0]["spent"] == 230
        advice = await BudgetAdvisorService(db).get_recommendations("me")
        assert advice[0]["current"] == 230

    async def test_budgets_not_in_force_are_left_out(self, db):
        await _budget(db, end_date=TODAY - timedelta(days=1))
        await _budget(db, start_date=TODAY + timedelta(days=1))
        assert await BudgetService(db).get_active_with_spending("me") == []


class TestUnspentCarry:
    @pytest.mark.parametrize("spent, expected", [
        ({}, 300),                                                       # leftovers build up
        ({date(2026, 1, 1): 60}, 240),
        ({date(2026, 3, 1): 250}, 50),                                   # uses up what was carried in
        ({date(2026, 1, 1): 500}, 200),                                  # overspending is forgiven
        ({date(2026, 1, 1): 500, date(2026, 3, 1): 500}, 0),
    ])
    def test_months(self, spent, expected):
        budget = SimpleNamespace(period="monthly", amount=100, start_date=date(2026, 1, 15))
        assert unspent_carry(budget, date(2026, 4, 1), spent) == expected

    @pytest.mark.parametrize("period, before, periods", [
        ("weekly", date(2026, 12, 28), 2), ("quarterly", date(2027, 4, 1), 2), ("yearly", date(2028, 1, 1), 2)])
    def test_every_period_across_a_new_year(self, period, before, periods):
        budget = SimpleNamespace(period=period, amount=0.1, start_date=date(2026, 12, 16))
        assert unspent_carry(budget, before, {}) == round(0.1 * periods, 2)


@pytest.mark.asyncio
class TestBudgetRollover:
    async def test_unspent_money_raises_the_limit(self, db):
        await _budget(db, start_date=LAST_MONTH, rollover=True)
        await _expense(db, 30, LAST_MONTH)
        await _expense(db, 85)
        item = (await BudgetService(db).get_all("me"))["items"][0]
        assert (item["amount"], item["carried_over"], item["available"]) == (100, 70, 170)
        assert (item["spent"], item["remaining"], item["percentage"]) == (85, 85, 50)
        assert BudgetResponse.model_validate(item).available == 170

    async def test_only_when_switched_on_and_after_the_first_period(self, db):
        svc = BudgetService(db)
        off = await _budget(db, start_date=LAST_MONTH)
        new = await _budget(db, start_date=TODAY, rollover=True)
        for budget in (off, new):
            item = await svc.get_by_id("me", budget.id)
            assert (item["carried_over"], item["available"]) == (0, 100)
        assert (await svc.update("me", off.id, BudgetUpdate(rollover=True)))["carried_over"] == 100

    async def test_each_budget_counts_its_own_spending(self, db):
        category = await _budget(db, start_date=LAST_MONTH, rollover=True)
        overall = await _budget(db, category_id=None, amount=500, start_date=LAST_MONTH, rollover=True)
        await _expense(db, 30, LAST_MONTH)
        await _expense(db, 50, LAST_MONTH, category_id=None)
        await _expense(db, 999, LAST_MONTH - timedelta(days=40))
        svc = BudgetService(db)
        assert (await svc.get_by_id("me", category.id))["carried_over"] == 70
        assert (await svc.get_by_id("me", overall.id))["carried_over"] == 420
        both = {i["id"]: i["carried_over"] for i in (await svc.get_all("me"))["items"]}
        assert both == {category.id: 70, overall.id: 420}

    async def test_every_view_uses_the_larger_limit(self, db, monkeypatch):
        async def no_polish(*args):
            return None
        monkeypatch.setattr(BudgetAdvisorService, "_polish", no_polish)
        await _budget(db, start_date=LAST_MONTH, rollover=True)
        await _expense(db, 120)
        assert await AlertService(db).generate_alerts("me") == []
        assert (await AnalysisService(db).get_dashboard_summary("me"))["budget_health"][0]["budgeted"] == 200
        copilot = (await get_budget_health(db, "me", None))["budgets"][0]
        assert (copilot["budgeted"], copilot["carried_over"], copilot["status"]) == (200, 100, "on_track")
        advice = (await BudgetAdvisorService(db).get_recommendations("me"))[0]
        assert (advice["type"], advice["suggested"]) == ("on_track", 100)


@pytest.mark.asyncio
class TestBudgetAlerts:
    async def test_past_spending_does_not_trigger_an_alert(self, db):
        await _budget(db)
        await _expense(db, 95, LAST_MONTH)
        assert await AlertService(db).generate_alerts("me") == []

    async def test_overall_budget_counts_categorised_spending(self, db):
        await _budget(db, category_id=None)
        await _expense(db, 95)
        alerts = await AlertService(db).generate_alerts("me")
        assert [float(a.related_amount) for a in alerts] == [95]

    async def test_one_alert_per_period(self, db):
        await _budget(db)
        await _expense(db, 95)
        # Two leftovers from last period: neither may crash or suppress.
        for _ in range(2):
            db.add(Alert(user_id="me", type="budget_exceeded", title="Food budget is nearly used", message="m", severity="warning",
                         category_id="food", created_at=datetime(LAST_MONTH.year, LAST_MONTH.month, 1)))
        await db.flush()
        svc = AlertService(db)
        assert len(await svc.generate_alerts("me")) == 1
        assert await svc.generate_alerts("me") == []


@pytest.mark.parametrize("kind, balance, expected", [
    ("checking", 100, (100, 0)),
    ("checking", -40, (-40, 0)),
    ("credit", -300, (0, 300)),
    ("credit", 25, (25, 0)),
    ("loan", -5000, (0, 5000)),
])
def test_split_balance(kind, balance, expected):
    assert split_balance(kind, balance) == expected


@pytest.mark.asyncio
class TestNetWorth:
    async def test_debt_lowers_net_worth_and_matches_dashboard(self, db):
        db.add_all([
            Account(id="card", user_id="me", name="Card", type="credit", balance=-300),
            Account(id="loan", user_id="me", name="Loan", type="loan", balance=-700),
        ])
        await db.flush()
        svc = AnalysisService(db)
        latest = (await svc.get_net_worth_trend("me", 1))["series"][-1]
        assert (latest["assets"], latest["liabilities"], latest["net_worth"]) == (1500, 1000, 500)
        assert (await svc.get_dashboard_summary("me"))["total_balance"] == 500
        assert (await svc.get_cashflow_projection("me"))["liabilities"] == 1000

    async def test_card_spending_shows_up_as_debt_over_time(self, db):
        db.add(Account(id="card", user_id="me", name="Card", type="credit", balance=-300))
        await db.flush()
        await _expense(db, 300, account_id="card")
        before, after = (await AnalysisService(db).get_net_worth_trend("me", 2))["series"]
        assert (before["liabilities"], after["liabilities"]) == (0, 300)
        assert after["net_worth"] == before["net_worth"] - 300


@pytest.mark.asyncio
class TestRecurringDates:
    async def _item(self, db, **kw):
        item = RecurringTransaction(user_id="me", **_recurring(**kw))
        db.add(item)
        await db.flush()
        return item

    async def _run(self, db, times=1):
        for _ in range(times):
            await RecurringService(db).process_due()
        rows = await db.execute(select(Transaction.date).order_by(Transaction.date))
        return [d.date() for d in rows.scalars()]

    async def test_late_items_are_dated_when_they_were_due(self, db):
        await self._item(db, frequency="daily", next_date=TODAY - timedelta(days=2))
        # Three are due; the fourth run has nothing left to post.
        assert await self._run(db, 4) == [TODAY - timedelta(days=n) for n in (2, 1, 0)]
        assert await _balance(db, "mine") == 850

    async def test_month_end_returns_after_a_short_month(self, db):
        item = await self._item(db, next_date=date(2025, 1, 31))
        assert await self._run(db, 4) == [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31), date(2025, 4, 30)]
        assert item.next_date == date(2025, 5, 31)

    async def test_leap_day_returns_every_four_years(self, db):
        item = await self._item(db, frequency="yearly", next_date=date(2020, 2, 29))
        await self._run(db, 4)
        assert item.next_date == date(2024, 2, 29)

    async def test_editing_keeps_the_day_until_a_new_date_is_picked(self, db):
        item = await self._item(db, next_date=date(2025, 1, 31))
        await self._run(db)
        svc = RecurringService(db)
        # The edit form always sends the date, changed or not.
        await svc.update("me", item.id, RecurringUpdate(amount=60, next_date=date(2025, 2, 28)))
        assert item.anchor_day == 31
        await svc.update("me", item.id, RecurringUpdate(next_date=date(2025, 2, 27)))
        await self._run(db)
        assert item.next_date == date(2025, 3, 27)

    async def test_switching_from_weekly_uses_the_current_day(self, db):
        item = await self._item(db, frequency="weekly", next_date=date(2025, 1, 31))
        await self._run(db)
        await RecurringService(db).update("me", item.id, RecurringUpdate(frequency="monthly"))
        await self._run(db)
        assert item.next_date == date(2025, 3, 7)

    async def test_rows_without_an_anchor_still_advance(self, db):
        item = await self._item(db, next_date=date(2025, 1, 30))
        item.anchor_day = None
        await db.flush()
        await self._run(db, 2)
        assert item.next_date == date(2025, 3, 30)

    async def test_projection_follows_the_same_dates(self, db, monkeypatch):
        def month_end(d):
            return budget_window("monthly", d)[1] - timedelta(days=1)

        item = await self._item(db, next_date=month_end(TODAY))
        item.anchor_day = 31
        await db.flush()
        seen = []
        real = AnalysisService._build_buckets

        def spy(by_day, *args):
            seen.extend(by_day)
            return real(by_day, *args)

        monkeypatch.setattr(AnalysisService, "_build_buckets", staticmethod(spy))
        await AnalysisService(db).get_cashflow_projection("me", 365)
        # A year always includes February, so any drift would show.
        assert len(seen) >= 12
        assert all(d == month_end(d) for d in seen)

    async def test_interval_must_move_the_date(self, db):
        with pytest.raises(ValueError):
            RecurringCreate(**_recurring(interval_value=0))


def _pushed(id="t1", **kw):
    return {"id": id, "account_id": "mine", "amount": 100, "type": "expense", "description": "Lunch",
            "date": "2026-12-01T00:00:00", **kw}


@pytest.mark.asyncio
class TestSyncBalances:
    LATER = "2999-01-01T00:00:00Z"

    async def _push(self, db, table="transactions", **operations):
        return await SyncService(db).push_changes("me", {table: operations})

    async def test_created_transactions_move_balances(self, db):
        await self._push(db, created=[_pushed(), _pushed("t2", type="income", amount="30.50")])
        assert await _balance(db, "mine") == Decimal("930.50")
        # A client retrying the same push must not count it twice.
        await self._push(db, created=[_pushed()])
        assert await _balance(db, "mine") == Decimal("930.50")

    async def test_unknown_record_in_updated_counts_as_created(self, db):
        await self._push(db, updated=[_pushed()])
        assert await _balance(db, "mine") == 900

    async def test_edit_moves_only_the_difference(self, db):
        await self._push(db, created=[_pushed()])
        await self._push(db, updated=[{"id": "t1", "amount": 40, "updated_at": self.LATER}])
        assert await _balance(db, "mine") == 960
        await self._push(db, updated=[{"id": "t1", "type": "income", "updated_at": self.LATER}])
        assert await _balance(db, "mine") == 1040

    async def test_moving_between_accounts(self, db):
        await self._push(db, created=[_pushed()])
        await self._push(db, updated=[_pushed(account_id="mine2", updated_at=self.LATER)])
        assert (await _balance(db, "mine"), await _balance(db, "mine2")) == (1000, 400)

    async def test_stale_edit_changes_nothing(self, db):
        await self._push(db, created=[_pushed()])
        await self._push(db, updated=[_pushed(amount=5, updated_at="2000-01-01T00:00:00Z")])
        assert await _balance(db, "mine") == 900

    async def test_delete_reverses_once(self, db):
        await self._push(db, created=[_pushed()])
        await self._push(db, deleted=[{"id": "t1"}])
        await self._push(db, deleted=[{"id": "t1"}])
        assert await _balance(db, "mine") == 1000
        # Editing a deleted transaction must not bring its amount back.
        await self._push(db, updated=[_pushed(amount=70, updated_at=self.LATER)])
        assert await _balance(db, "mine") == 1000

    async def test_create_and_delete_in_one_push(self, db):
        await self._push(db, created=[_pushed()], deleted=[{"id": "t1"}])
        assert await _balance(db, "mine") == 1000

    async def test_client_cannot_set_the_balance_itself(self, db):
        account = {"id": "mine", "name": "Renamed", "balance": 9999, "updated_at": self.LATER}
        await SyncService(db).push_changes("me", {
            "accounts": {"updated": [account]}, "transactions": {"created": [_pushed()]},
        })
        assert await _balance(db, "mine") == 900

    @pytest.mark.parametrize("bad", [
        {"amount": None}, {"amount": 0}, {"amount": -5}, {"amount": "abc"}, {"amount": "NaN"},
        {"type": "transfer"}, {"type": None}, {"date": "yesterday"}, {"date": None},
    ])
    async def test_invalid_transactions_are_rejected(self, db, bad):
        with pytest.raises(HTTPException) as exc:
            await self._push(db, created=[_pushed(**bad)])
        assert exc.value.status_code == 422
        assert await _balance(db, "mine") == 1000

    async def test_pulled_dates_can_be_pushed_back(self, db):
        await self._push(db, "recurring_transactions", created=[
            {"id": "r1", **_recurring(next_date="2026-01-31")},
        ])
        item = await db.get(RecurringTransaction, "r1")
        assert (item.next_date, item.anchor_day) == (date(2026, 1, 31), 31)


@pytest.mark.asyncio
class TestEditingAccountBalance:
    async def _update(self, db, **kw):
        return await AccountService(db).update("me", "mine", AccountUpdate(**kw))

    async def test_balance_is_saved_without_recording_a_transaction(self, db):
        result = await self._update(db, balance=-250.5, expected_balance=1000)
        assert float(result.balance) == -250.5
        assert await _balance(db, "mine") == Decimal("-250.50")
        assert (await db.execute(select(Transaction.id))).all() == []

    async def test_balance_can_be_set_to_zero(self, db):
        await self._update(db, balance=0, expected_balance=1000)
        assert await _balance(db, "mine") == 0

    async def test_other_edits_leave_the_balance_alone(self, db):
        await self._update(db, name="Main", balance=None)
        assert await _balance(db, "mine") == 1000

    async def test_stale_edit_cannot_undo_a_newer_transaction(self, db):
        await SyncService(db).push_changes("me", {"transactions": {"created": [_pushed()]}})
        with pytest.raises(HTTPException) as exc:
            await self._update(db, balance=1200, expected_balance=1000)
        assert exc.value.status_code == 409
        assert await _balance(db, "mine") == 900

    async def test_balance_needs_the_value_it_replaces(self, db):
        with pytest.raises(HTTPException) as exc:
            await self._update(db, balance=1200)
        assert exc.value.status_code == 422
        assert await _balance(db, "mine") == 1000


@pytest.fixture
def no_embeddings(monkeypatch):
    """Keep category tests away from the embedding server."""
    async def nothing(*args, **kwargs):
        return []
    monkeypatch.setattr(CategorizationService, "_safe_embed", nothing)
    monkeypatch.setattr(CategorizationService, "update_category_embedding", nothing)


# service, create schema, create fields, update schema, field holding the category
CATEGORY_USERS = {
    "transaction": (TransactionService, TransactionCreate,
                    {"account_id": "mine", "amount": 5, "type": "expense", "date": TODAY},
                    TransactionUpdate, "category_id"),
    "recurring": (RecurringService, RecurringCreate, _recurring(), RecurringUpdate, "category_id"),
    "budget": (BudgetService, BudgetCreate, {"amount": 5, "period": "monthly", "start_date": TODAY}, BudgetUpdate, "category_id"),
    "goal": (GoalService, GoalCreate, {"name": "Trip", "target_amount": 5}, GoalUpdate, "category_id"),
    "bill": (BillService, BillCreate, {"name": "Rent", "amount": 5, "due_date": TODAY}, BillUpdate, "category_id"),
    "rule": (CategoryRuleService, CategoryRuleCreate, {"contains_keyword": "x"}, CategoryRuleUpdate, "category_id"),
    "category": (CategoryService, CategoryCreate, {"name": "Snacks", "type": "expense"}, CategoryUpdate, "parent_id"),
}


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_embeddings")
class TestCategoryOwnership:
    @pytest.mark.parametrize("kind", CATEGORY_USERS)
    @pytest.mark.parametrize("bad", ["their_cat", "old_cat", "missing"])
    async def test_create_rejects_unusable_category(self, db, kind, bad):
        service, schema, fields, _, field = CATEGORY_USERS[kind]
        with pytest.raises(HTTPException) as exc:
            await service(db).create("me", schema(**fields, **{field: bad}))
        assert exc.value.status_code == 404
        assert await _balance(db, "mine") == 1000

    @pytest.mark.parametrize("kind", CATEGORY_USERS)
    async def test_update_rejects_foreign_but_keeps_a_deleted_one(self, db, kind):
        service, schema, fields, update_schema, field = CATEGORY_USERS[kind]
        svc = service(db)
        item = await svc.create("me", schema(**fields, **{field: "food"}))
        item_id = item["id"] if isinstance(item, dict) else item.id
        with pytest.raises(HTTPException) as exc:
            await svc.update("me", item_id, update_schema(**{field: "their_cat"}))
        assert exc.value.status_code == 404
        # Forms send the stored category back even after it was deleted.
        (await db.get(Category, "food")).deleted_at = datetime(2026, 1, 1)
        await db.flush()
        await svc.update("me", item_id, update_schema(**{field: "food"}))

    async def test_alert_rejects_foreign_category(self, db):
        data = AlertCreate(type="custom", title="t", message="m", category_id="their_cat")
        with pytest.raises(HTTPException):
            await AlertService(db).create_alert("me", data)

    @pytest.mark.parametrize("category", ["their_cat", "old_cat"])
    async def test_automatic_categorization_skips_unusable_categories(self, db, category):
        db.add_all([
            CategoryRule(user_id="me", category_id=category, contains_keyword="tea", is_active=True),
            FinancialMemory(user_id="me", memory_type="merchant_category", key="cafe", value=category),
        ])
        await db.flush()
        data = TransactionCreate(account_id="mine", amount=5, type="expense", date=TODAY, description="tea", merchant="cafe")
        assert (await TransactionService(db).create("me", data))["category_id"] is None
        assert await CategorizationService(db).suggest_category("me", "cafe") is None

    async def test_automatic_categorization_still_uses_own_rules(self, db):
        db.add(CategoryRule(user_id="me", category_id="food", contains_keyword="tea", is_active=True))
        await db.flush()
        data = TransactionCreate(account_id="mine", amount=5, type="expense", date=TODAY, description="tea")
        assert (await TransactionService(db).create("me", data))["category_id"] == "food"

    @pytest.mark.parametrize("table, record", [
        ("transactions", _pushed(category_id="their_cat")),
        ("transactions", _pushed(recurring_id="their_rec")),
        ("categories", {"id": "c1", "name": "Sub", "type": "expense", "parent_id": "their_cat"}),
        ("budgets", {"id": "b1", "amount": 5, "period": "monthly", "start_date": "2026-01-01", "category_id": "their_cat"}),
    ])
    async def test_sync_push_rejects_foreign_references(self, db, table, record):
        db.add(RecurringTransaction(id="their_rec", user_id="other", **_recurring(account_id="theirs")))
        await db.flush()
        for operation in ("created", "updated"):
            with pytest.raises(HTTPException) as exc:
                await SyncService(db).push_changes("me", {table: {operation: [record]}})
            assert exc.value.status_code == 404

    async def test_sync_push_accepts_own_and_empty_references(self, db):
        records = [_pushed(category_id="food", bill_id=None), _pushed("t2", category_id=None)]
        result = await SyncService(db).push_changes("me", {"transactions": {"created": records}})
        assert result["transactions"]["created"] == 2


@pytest.mark.asyncio
class TestEditingBudgets:
    async def test_category_and_start_date_are_saved(self, db):
        db.add(Category(id="fun", user_id="me", name="Fun", type="expense"))
        budget = await _budget(db)
        await _expense(db, 30)
        await _expense(db, 12, category_id="fun")
        svc = BudgetService(db)
        assert (await svc.get_by_id("me", budget.id))["spent"] == 30
        result = await svc.update("me", budget.id, BudgetUpdate(category_id="fun", start_date=MONTH_START))
        assert (result["category_name"], result["spent"]) == ("Fun", 12)
        assert result["start_date"] == MONTH_START.isoformat()

    async def test_null_category_makes_it_an_overall_budget(self, db):
        budget = await _budget(db, end_date=TODAY)
        await _expense(db, 30)
        await _expense(db, 12, category_id=None)
        result = await BudgetService(db).update("me", budget.id, BudgetUpdate(category_id=None, end_date=None))
        assert (result["category_id"], result["category_name"], result["end_date"]) == (None, None, None)
        assert result["spent"] == 42

    async def test_omitted_and_required_fields_are_kept(self, db):
        budget = await _budget(db)
        result = await BudgetService(db).update("me", budget.id, BudgetUpdate(amount=50, start_date=None, period=None))
        assert (result["category_id"], result["amount"]) == ("food", 50)
        assert (result["start_date"], result["period"]) == (LONG_AGO.isoformat(), "monthly")


@pytest_asyncio.fixture
async def card(db):
    account = Account(id="card", user_id="me", name="Visa", type="credit", balance=-300)
    db.add(account)
    await db.flush()
    return account


def _transfer(**kw):
    fields = {"type": "transfer", "account_id": "mine", "to_account_id": "card", "amount": 200, "date": TODAY, **kw}
    return TransactionCreate(**fields)


async def _balances(db):
    return tuple([float(await _balance(db, a)) for a in ("mine", "mine2", "card")])


@pytest.mark.asyncio
class TestTransfers:
    async def test_paying_a_card_moves_money_and_is_not_spending(self, db, card):
        budget = await _budget(db, category_id=None)
        analysis = AnalysisService(db)
        before = await analysis.get_dashboard_summary("me")
        txn = await TransactionService(db).create("me", _transfer(category_id="food", merchant="Bank"))
        assert await _balances(db) == (800, 500, -100)
        assert (txn["account_name"], txn["to_account_name"]) == ("Checking", "Visa")
        assert (txn["category_id"], txn["merchant"], txn["description"]) == (None, None, "Transfer")

        after = await analysis.get_dashboard_summary("me")
        for key in ("total_balance", "monthly_income", "monthly_expenses", "spending_by_category"):
            assert after[key] == before[key]
        assert (await BudgetService(db).get_by_id("me", budget.id))["spent"] == 0
        report = await analysis.get_period_analysis("me", "monthly", TODAY.year, TODAY.month)
        assert (report["total_income"], report["total_expenses"], report["transaction_count"]) == (0, 0, 0)
        assert report["top_merchants"] == []

    async def test_calendar_does_not_count_a_transfer_as_spending(self, db, card):
        await TransactionService(db).create("me", _transfer())
        await _expense(db, 30)
        day = (await AnalysisService(db).get_calendar("me", TODAY.year, TODAY.month))["days"][TODAY.day - 1]
        assert (day["income"], day["expense"], day["count"]) == (0, 30, 2)

    @pytest.mark.parametrize("bad,code", [
        ({"to_account_id": None}, 422), ({"to_account_id": ""}, 422), ({"to_account_id": "mine"}, 422),
        ({"to_account_id": "theirs"}, 404), ({"account_id": "theirs"}, 404), ({"to_account_id": "nope"}, 404),
    ])
    async def test_invalid_transfers_change_nothing(self, db, card, bad, code):
        with pytest.raises(HTTPException) as exc:
            await TransactionService(db).create("me", _transfer(**bad))
        assert exc.value.status_code == code
        assert await _balances(db) == (1000, 500, -300)
        assert await _balance(db, "theirs") == 1000

    async def test_different_currencies_are_refused(self, db, card):
        card.currency = "EUR"
        with pytest.raises(HTTPException) as exc:
            await TransactionService(db).create("me", _transfer())
        assert exc.value.status_code == 422
        assert await _balances(db) == (1000, 500, -300)

    async def test_destination_is_ignored_unless_it_is_a_transfer(self, db, card):
        txn = await TransactionService(db).create("me", _transfer(type="expense", category_id="food"))
        assert txn["to_account_id"] is None
        assert await _balances(db) == (800, 500, -300)

    async def test_edits_and_delete_undo_the_old_effect(self, db, card):
        svc = TransactionService(db)
        txn_id = (await svc.create("me", _transfer()))["id"]
        await svc.update("me", txn_id, TransactionUpdate(amount=50))
        assert await _balances(db) == (950, 500, -250)
        await svc.update("me", txn_id, TransactionUpdate(account_id="mine2"))
        assert await _balances(db) == (1000, 450, -250)
        await svc.update("me", txn_id, TransactionUpdate(account_id="card", to_account_id="mine"))
        assert await _balances(db) == (1050, 500, -350)
        for bad in ({"to_account_id": "card"}, {"to_account_id": "theirs"}, {"account_id": "theirs"}):
            with pytest.raises(HTTPException):
                await svc.update("me", txn_id, TransactionUpdate(**bad))
            assert await _balances(db) == (1050, 500, -350)
        await svc.delete("me", txn_id)
        assert await _balances(db) == (1000, 500, -300)

    async def test_expense_becomes_a_transfer_and_back(self, db, card):
        svc = TransactionService(db)
        txn = await _expense(db, 100, merchant="Bank")  # balance of 1000 already includes it
        out = await svc.update("me", txn.id, TransactionUpdate(type="transfer", to_account_id="card", category_id="food"))
        assert (out["category_id"], out["merchant"]) == (None, None)
        assert await _balances(db) == (1000, 500, -200)
        out = await svc.update("me", txn.id, TransactionUpdate(type="expense", to_account_id="card"))
        assert out["to_account_id"] is None
        assert await _balances(db) == (1000, 500, -300)
        with pytest.raises(HTTPException) as exc:
            await svc.update("me", txn.id, TransactionUpdate(type="transfer"))
        assert exc.value.status_code == 422

    async def test_account_filter_shows_both_directions(self, db, card):
        svc = TransactionService(db)
        await svc.create("me", _transfer())
        for account_id, total in (("mine", 1), ("card", 1), ("mine2", 0)):
            page = await svc.get_filtered("me", TransactionFilterParams(account_id=account_id))
            assert page["total"] == total
        assert page["items"] == []
        assert (await AccountService(db).get_summary("me", "card"))["transaction_count"] == 1

    async def test_transfer_outlives_one_deleted_account(self, db, card):
        svc, accounts = TransactionService(db), AccountService(db)
        first, second = [(await svc.create("me", _transfer()))["id"] for _ in range(2)]
        await _expense(db, 10)
        await accounts.delete("me", "mine")
        page = await svc.get_filtered("me", TransactionFilterParams())
        assert {t["id"] for t in page["items"]} == {first, second}
        assert page["items"][0]["account_name"] == "Checking"
        # The form sends the deleted account back unchanged.
        await svc.update("me", first, TransactionUpdate(account_id="mine", to_account_id="card", amount=100))
        assert await _balance(db, "card") == 0
        await svc.delete("me", second)
        assert await _balance(db, "card") == -200
        await accounts.delete("me", "card")
        assert (await svc.get_filtered("me", TransactionFilterParams()))["total"] == 0

    async def test_net_worth_history_moves_both_accounts(self, db, card):
        await TransactionService(db).create("me", _transfer())
        series = (await AnalysisService(db).get_net_worth_trend("me", 2))["series"]
        assert [(s["assets"], s["liabilities"], s["net_worth"]) for s in series] == [(1500, 300, 1200), (1300, 100, 1200)]

    async def test_cashflow_counts_only_what_leaves_cash(self, db, card):
        svc, soon = TransactionService(db), TODAY + timedelta(days=3)
        await svc.create("me", _transfer(date=soon))
        await svc.create("me", _transfer(date=soon + timedelta(days=1), to_account_id="mine2", amount=70))
        projection = AnalysisService(db).get_cashflow_projection
        everything = await projection("me", 14)
        assert (everything["opening_balance"], everything["liabilities"]) == (1500, 300)
        assert (everything["total_inflow"], everything["total_outflow"]) == (0, 200)
        savings = await projection("me", 14, account_id="mine2")
        assert (savings["opening_balance"], savings["total_inflow"], savings["total_outflow"]) == (500, 70, 0)

    async def test_sync_push_applies_and_undoes_transfers(self, db, card):
        push = SyncService(db).push_changes
        row = _pushed(type="transfer", to_account_id="card", amount=100, category_id="food")
        await push("me", {"transactions": {"created": [row]}})
        assert await _balances(db) == (900, 500, -200)
        assert (await db.get(Transaction, row["id"])).category_id is None
        later = {"id": row["id"], "to_account_id": "mine2", "updated_at": "2999-01-01T00:00:00"}
        await push("me", {"transactions": {"updated": [later]}})
        assert await _balances(db) == (900, 600, -300)
        await push("me", {"transactions": {"deleted": [{"id": row["id"]}]}})
        assert await _balances(db) == (1000, 500, -300)

    @pytest.mark.parametrize("to,code", [("mine", 422), ("theirs", 404), (None, 422)])
    async def test_sync_rejects_bad_destinations(self, db, card, to, code):
        with pytest.raises(HTTPException) as exc:
            await SyncService(db).push_changes("me", {"transactions": {"created": [_pushed(type="transfer", to_account_id=to)]}})
        assert exc.value.status_code == code

    async def test_old_transfer_without_destination(self, db, card):
        svc = TransactionService(db)
        old = await _expense(db, 40, type="transfer", category_id=None)
        kept = await _expense(db, 40, type="transfer", category_id=None)
        await svc.delete("me", old.id)
        assert await _balances(db) == (1000, 500, -300)
        await svc.update("me", kept.id, TransactionUpdate(to_account_id="card"))
        assert await _balances(db) == (960, 500, -260)

    async def test_copilot_transfer_needs_both_accounts(self, db, card):
        actions = []
        create = make_action_tools(db, "me", None, actions)[0]
        args = {"description": "Card payment", "amount": 25, "type": "transfer", "account_name": "Checking"}
        assert (await create.ainvoke(args)).startswith("Error")
        assert (await create.ainvoke({**args, "to_account_name": "Nope"})).startswith("Error")
        assert actions == []
        await create.ainvoke({**args, "to_account_name": "visa"})
        assert "from 'Checking' to 'visa'" in actions[0]["summary"]
        await TransactionService(db).create("me", TransactionCreate(**actions[0]["payload"]))
        assert await _balances(db) == (975, 500, -275)


GONE = datetime(2026, 1, 1)


@pytest_asyncio.fixture
async def deleted_records(db):
    """One live and one deleted record of each kind; every deleted one is named Ghost."""
    db.add_all([
        Account(id="ghost_acct", user_id="me", name="Ghost account", type="cash", balance=9999, deleted_at=GONE),
        Category(id="ghost_cat", user_id="me", name="Ghost food", type="expense", deleted_at=GONE),
        FinancialMemory(user_id="me", key="note", value="Likes tea", memory_type="note", importance=0.5, embedding=[1.0, 0.0]),
        FinancialMemory(user_id="me", key="note", value="Ghost likes tea", memory_type="note", importance=0.9, embedding=[1.0, 0.0], deleted_at=GONE),
    ])
    for name, gone in (("Live", None), ("Ghost", GONE)):
        db.add_all([
            Bill(user_id="me", name=f"{name} bill", amount=20, due_date=TODAY, is_paid=False, deleted_at=gone),
            Goal(user_id="me", name=f"{name} goal", target_amount=1000, current_amount=10, status="active",
                 deadline=TODAY + timedelta(days=90), deleted_at=gone),
        ])
        await _budget(db, amount=100 if gone is None else 7777, deleted_at=gone)
        scale = 1 if gone is None else 100
        await _expense(db, 30 * scale, description=f"{name} lunch", merchant="Cafe", deleted_at=gone)
        await _expense(db, 50 * scale, type="income", category_id=None, description=f"{name} pay", deleted_at=gone)
    await db.flush()


@pytest.mark.asyncio
class TestCopilotIgnoresDeletedRecords:
    async def test_lookup_tools(self, db, deleted_records):
        t, me = finance_tools, ("me", None)
        spending = await t.get_spending_by_category(db, *me)
        assert (spending["total"], spending["items"][0]["count"]) == (30, 1)
        assert (await t.get_income_summary(db, *me))["total_income"] == 50
        recent = await t.get_recent_transactions(db, *me, merchant="cafe")
        assert [i["description"] for i in recent["transactions"]] == ["Live lunch"]
        assert (await t.get_recent_transactions(db, *me))["count"] == 2
        bills = await t.get_upcoming_bills(db, *me)
        assert (bills["count"], bills["total_due"]) == (1, 20)
        assert [g["name"] for g in (await t.get_goal_progress(db, *me))["goals"]] == ["Live goal"]
        impact = await t.get_goal_spending_impact(db, *me)
        assert (impact["count"], impact["monthly_income"], impact["monthly_expenses"]) == (1, 50, 30)
        assert {a["name"] for a in (await t.get_accounts(db, *me))["accounts"]} == {"Checking", "Savings"}
        assert "error" in await t.get_spending_by_category(db, *me, category_name="ghost")
        assert "error" in await t.get_income_summary(db, *me, account_name="ghost")

    async def test_ambiguous_names_pick_the_closest(self, db, deleted_records):
        db.add_all([
            Category(id="sea", user_id="me", name="Seafood", type="expense"),
            Account(id="joint", user_id="me", name="Joint checking", type="checking", balance=0),
        ])
        await db.flush()
        assert (await finance_tools.get_spending_by_category(db, "me", None, category_name="food"))["total"] == 30
        assert (await finance_tools.get_income_summary(db, "me", None, account_name="checking"))["total_income"] == 50

    async def test_summary_sent_with_every_message(self, db, deleted_records):
        build = make_context_builder(db, None)
        text = (await build({"user_id": "me", "message": "tea"}))["financial_context"]
        assert "Ghost" not in text and "7777" not in text and "9999" not in text
        for expected in ("income $50.00, expenses $30.00", "Food: 30.00", "limit 100.00", "Live goal", "Live bill", "Likes tea"):
            assert expected in text

    async def test_memory_search(self, db, deleted_records):
        engine = RAGEngine(db)
        assert [m["value"] for m in await engine._in_memory_search([1.0, 0.0], "me", 5, 0.1)] == ["Likes tea"]

    async def test_deleted_items_cannot_be_acted_on(self, db, deleted_records):
        actions = []
        tools = {t.name: t for t in make_action_tools(db, "me", None, actions)}
        ghost = (await db.execute(select(Transaction.id).where(Transaction.description == "Ghost lunch"))).scalar_one()
        for args in ({"search": "ghost"}, {"id": ghost}):
            assert "no matching" in await tools["delete_transaction"].ainvoke(args)
            assert "no matching" in await tools["update_transaction"].ainvoke({**args, "amount": 5})
        assert "no matching" in await tools["mark_bill_paid"].ainvoke({"name": "ghost"})
        assert actions == []
        await tools["delete_transaction"].ainvoke({"search": "lunch"})
        assert "Live lunch" in actions[0]["summary"]

    async def test_figures_sent_to_the_model(self, db, deleted_records, monkeypatch):
        sent = []

        async def capture(self, url, json=None, **kwargs):
            sent.append(json["messages"][-1]["content"])
            raise RuntimeError("no model in tests")

        monkeypatch.setattr("httpx.AsyncClient.post", capture)
        await run_insights(db, "me", None, [])
        request = SimpleNamespace(amount=10, scenario="Bike", category=None, timeframe="now")
        await CopilotService(db, SimpleNamespace(settings={})).simulate_decision("me", request)
        assert "income $50.00, expenses $30.00" in sent[0] and "Ghost" not in sent[0]
        assert "expenses: $30.00" in sent[1]

    async def test_goal_conflict_warnings(self, db, deleted_records, monkeypatch):
        if db.bind.dialect.name == "sqlite":
            pytest.skip("uses date_trunc, which only Postgres has")

        async def embed(text):
            return None

        monkeypatch.setattr("app.services.goal_spending_service.EmbeddingService.embed", embed)
        from app.services.goal_spending_service import detect_goal_spending_conflicts
        assert [(a["goal_name"], a["available_surplus"]) for a in await detect_goal_spending_conflicts(db, "me")] == [("Live goal", 20)]


# table -> (model, a valid pushed record)
SYNCED = {
    "accounts": (Account, {"name": "Wallet", "type": "cash"}),
    "categories": (Category, {"name": "Fun", "type": "expense"}),
    "category_rules": (CategoryRule, {"category_id": "food", "contains_keyword": "cafe"}),
    "transactions": (Transaction, {"account_id": "mine", "amount": 5, "type": "expense", "description": "Tea", "date": "2026-12-01"}),
    "budgets": (Budget, {"category_id": "food", "amount": 100, "period": "monthly", "start_date": "2026-12-01"}),
    "recurring_transactions": (RecurringTransaction, {
        "account_id": "mine", "amount": 5, "type": "expense", "description": "Gym", "frequency": "monthly", "next_date": "2026-12-01"}),
    "goals": (Goal, {"name": "Trip", "target_amount": 100}),
    "alerts": (Alert, {"type": "custom", "title": "Hi", "message": "There", "severity": "info"}),
    "bills": (Bill, {"name": "Power", "amount": 20, "due_date": "2026-12-01"}),
    "financial_memories": (FinancialMemory, {"key": "k", "value": "v", "memory_type": "note"}),
}


@pytest.mark.asyncio
class TestRecordsStayReadable:
    @pytest.mark.parametrize("table", SYNCED)
    async def test_sync_push_cannot_blank_a_required_field(self, db, table):
        model, record = SYNCED[table]
        service = SyncService(db)
        await service.push_changes("me", {table: {"created": [{"id": "new", **record}]}})
        required = [f for f in SYNC_WRITABLE_FIELDS[table] if not model.__table__.columns[f].nullable]
        assert required
        for field in required:
            edit = {"id": "new", field: None, "updated_at": "2999-01-01T00:00:00"}
            with pytest.raises(HTTPException) as exc:
                await service.push_changes("me", {table: {"updated": [edit]}})
            assert exc.value.status_code in (404, 422), (table, field)
            if field not in record:  # has a default, which a new record gets
                blank = {"id": f"blank_{field}", **record, field: None}
                await service.push_changes("me", {table: {"created": [blank]}})
                assert getattr(await db.get(model, blank["id"]), field) is not None
        for field in record:
            if field in required:
                incomplete = {k: v for k, v in record.items() if k != field}
                with pytest.raises(HTTPException) as exc:
                    await service.push_changes("me", {table: {"created": [{"id": "short", **incomplete}]}})
                assert exc.value.status_code == 422, (table, field)
                with pytest.raises(HTTPException):
                    await service.push_changes("me", {table: {"created": [{"id": "short", **record, field: None}]}})

    @pytest.mark.parametrize("table,bad", [
        ("goals", {"current_amount": "NaN"}), ("goals", {"current_amount": True}), ("goals", {"name": 5}),
        ("budgets", {"amount": "Infinity"}), ("budgets", {"is_active": "yes"}), ("budgets", {"period": "hourly"}),
        ("categories", {"sort_order": "first"}), ("categories", {"type": "other"}),
        ("recurring_transactions", {"interval_value": 0}), ("recurring_transactions", {"frequency": "never"}),
        ("transactions", {"tags": {"a": 1}}), ("financial_memories", {"importance": "high"}),
    ])
    async def test_sync_push_rejects_unusable_values(self, db, table, bad):
        with pytest.raises(HTTPException) as exc:
            await SyncService(db).push_changes("me", {table: {"created": [{"id": "new", **SYNCED[table][1], **bad}]}})
        assert exc.value.status_code == 422

    async def test_sync_push_still_accepts_sqlite_booleans_and_empty_optionals(self, db):
        record = {"id": "new", **SYNCED["budgets"][1], "is_active": 0, "end_date": None, "category_id": None}
        await SyncService(db).push_changes("me", {"budgets": {"created": [record]}})
        assert (await db.get(Budget, "new")).is_active is False

    async def test_null_in_an_edit_keeps_required_fields(self, db):
        goal = Goal(user_id="me", name="Trip", target_amount=100, current_amount=40, deadline=TODAY)
        rule = CategoryRule(user_id="me", category_id="food", priority=3)
        bill = Bill(user_id="me", name="Power", amount=20, due_date=TODAY, notes="x")
        memory = FinancialMemory(user_id="me", key="k", value="v", memory_type="note", importance=0.7)
        item = RecurringTransaction(user_id="me", **_recurring())
        db.add_all([goal, rule, bill, memory, item])
        await db.flush()
        out = await GoalService(db).update("me", goal.id, GoalUpdate(current_amount=None, status=None, name=None, deadline=None))
        GoalResponse.model_validate(out)
        assert (goal.current_amount, goal.status, goal.name, goal.deadline) == (40, "active", "Trip", None)
        await CategoryRuleService(db).update("me", rule.id, CategoryRuleUpdate(priority=None, is_active=None, category_id=None))
        assert (rule.priority, rule.is_active, rule.category_id) == (3, True, "food")
        await BillService(db).update("me", bill.id, BillUpdate(is_paid=None, amount=None, notes=None))
        assert (bill.is_paid, bill.amount, bill.notes) == (False, 20, None)
        await MemoryService(db).update("me", memory.id, MemoryUpdate(importance=None, value=None))
        assert (memory.importance, memory.value) == (0.7, "v")
        await RecurringService(db).update("me", item.id, RecurringUpdate(account_id=None, interval_value=None, is_active=None))
        assert (item.account_id, item.interval_value, item.is_active) == ("mine", 1, True)
        await CategoryService(db).update("me", "food", CategoryUpdate(name=None, sort_order=None))
        assert (await db.get(Category, "food")).name == "Food"
        out = await AccountService(db).update("me", "mine", AccountUpdate(name=None, currency=None, is_archived=None))
        AccountResponse.model_validate(out, from_attributes=True)
        assert (out.name, out.currency, out.is_archived) == ("Checking", "USD", False)

    async def test_database_refuses_what_the_api_cannot_return(self, db):
        goal = Goal(user_id="me", name="Trip", target_amount=100)
        db.add(goal)
        await db.flush()
        goal.current_amount = None
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()

    @pytest.mark.parametrize("build", [
        lambda v: AccountCreate(name="A", type="cash", balance=v), lambda v: GoalUpdate(current_amount=v),
        lambda v: BillUpdate(amount=v), lambda v: CategoryRuleUpdate(min_amount=v),
    ])
    async def test_not_a_number_is_refused(self, build):
        for value in (float("nan"), float("inf")):
            with pytest.raises(ValidationError):
                build(value)


@pytest.mark.asyncio
class TestRecurringTransfers:
    async def _add(self, db, **kw):
        return await RecurringService(db).create("me", RecurringCreate(**_recurring(type="transfer", to_account_id="card", amount=200, **kw)))

    async def _change(self, db, item, **kw):
        return await RecurringService(db).update("me", item["id"], RecurringUpdate(**kw))

    async def test_posts_one_transfer_that_is_not_spending(self, db, card):
        budget = await _budget(db, category_id=None)
        item = await self._add(db, category_id="food", merchant="Bank")
        assert (item["to_account_name"], item["category_id"], item["merchant"]) == ("Visa", None, None)
        (txn,) = await RecurringService(db).process_due()
        assert (txn.type, txn.account_id, txn.to_account_id, txn.category_id) == ("transfer", "mine", "card", None)
        assert await _balances(db) == (800, 500, -100)
        assert (await AnalysisService(db).get_dashboard_summary("me"))["monthly_expenses"] == 0
        assert (await BudgetService(db).with_spending([budget]))[0]["spent"] == 0
        await TransactionService(db).delete("me", txn.id)
        assert await _balances(db) == (1000, 500, -300)

    async def test_several_due_items_share_an_account(self, db, card):
        await self._add(db)
        await self._add(db)
        await RecurringService(db).create("me", RecurringCreate(**_recurring()))
        await RecurringService(db).process_due()
        assert await _balances(db) == (550, 500, 100)

    async def test_accounts_are_checked(self, db, card):
        item = await self._add(db)
        card.currency = "EUR"
        await db.flush()
        for bad, code in (({"to_account_id": "mine"}, 422), ({"to_account_id": "theirs"}, 404), ({"account_id": "theirs"}, 404)):
            with pytest.raises(HTTPException) as e:
                await self._change(db, item, **bad)
            assert e.value.status_code == code
        for bad, code in (({"to_account_id": None}, 422), ({}, 422)):  # none, then another currency
            with pytest.raises(HTTPException) as e:
                await RecurringService(db).create("me", RecurringCreate(**{**_recurring(type="transfer", to_account_id="card"), **bad}))
            assert e.value.status_code == code
        changed = await self._change(db, item, to_account_id="mine2", amount=70, category_id="food")
        assert (changed["to_account_id"], changed["amount"], changed["category_id"]) == ("mine2", 70, None)
        assert (await self._change(db, item, to_account_id=None))["to_account_id"] == "mine2"

    async def test_pauses_instead_of_posting_when_an_account_is_unusable(self, db, card):
        await self._add(db)
        card.currency = "EUR"
        db.add(RecurringTransaction(id="bad", user_id="me", **_recurring(type="transfer", to_account_id="theirs")))
        await db.flush()
        assert await RecurringService(db).process_due() == []
        assert await _balances(db) == (1000, 500, -300) and await _balance(db, "theirs") == 1000
        assert not any(i["is_active"] for i in await RecurringService(db).get_all("me"))

    async def test_deleting_either_account_removes_it(self, db, card):
        await self._add(db)
        await AccountService(db).delete("me", "card")
        assert await RecurringService(db).get_all("me") == []

    async def test_destination_is_ignored_for_other_types(self, db, card):
        item = await RecurringService(db).create("me", RecurringCreate(**_recurring(to_account_id="card")))
        assert item["to_account_id"] is None
        assert (await self._change(db, item, to_account_id="card"))["to_account_id"] is None

    async def test_cashflow_counts_only_what_leaves_cash(self, db, card):
        soon = TODAY + timedelta(days=3)
        await self._add(db, next_date=soon)
        await RecurringService(db).create("me", RecurringCreate(**_recurring(type="transfer", to_account_id="mine2", next_date=soon)))
        projection = AnalysisService(db).get_cashflow_projection
        everything = await projection("me", 14)
        assert (everything["total_inflow"], everything["total_outflow"]) == (0, 200)
        savings = await projection("me", 14, account_id="mine2")
        assert (savings["total_inflow"], savings["total_outflow"]) == (50, 0)

    async def test_cashflow_counts_card_spending_once(self, db, card):
        soon = TODAY + timedelta(days=3)

        async def out(account_id=None):
            return (await AnalysisService(db).get_cashflow_projection("me", 14, account_id=account_id))["total_outflow"]
        await RecurringService(db).create("me", RecurringCreate(**_recurring(next_date=soon)))
        await RecurringService(db).create("me", RecurringCreate(**_recurring(account_id="card", amount=30, next_date=soon)))
        await _expense(db, 7, account_id="card", day=soon)
        assert await out() == 87  # no payment planned
        once = await TransactionService(db).create("me", _transfer(date=soon - timedelta(days=1), amount=5))
        assert await out() == 92  # paid before the spending, so that is still to come
        await TransactionService(db).update("me", once["id"], TransactionUpdate(date=soon))
        assert await out() == 55
        await TransactionService(db).delete("me", once["id"])
        payment = await self._add(db, next_date=soon)
        assert await out() == 250
        assert (await out("mine"), await out("mine2")) == (250, 0)
        await self._change(db, payment, next_date=TODAY + timedelta(days=30))
        assert await out() == 50  # the next payment is after the forecast ends
        await self._change(db, payment, is_active=False)
        assert await out() == 87

    async def test_sync(self, db, card):
        async def push(kind, **values):
            row = {"id": "r1", "updated_at": "2100-01-01T00:00:00", **values}
            await SyncService(db).push_changes("me", {"recurring_transactions": {kind: [row]}})
            return await RecurringService(db).get_by_id("me", "r1")
        base = {**_recurring(type="transfer", amount=200), "next_date": TODAY.isoformat()}
        for to in (None, "mine"):
            with pytest.raises(HTTPException):
                await push("created", **base, to_account_id=to)
        item = await push("created", **base, to_account_id="card", category_id="food")
        assert (item["to_account_id"], item["category_id"]) == ("card", None)
        assert (await push("updated", type="expense"))["to_account_id"] is None
        with pytest.raises(HTTPException):
            await push("updated", type="transfer")


@pytest.mark.asyncio
class TestPayingTheAmountDue:
    """The card owes 300, all of it on the statement that closed yesterday."""

    @pytest_asyncio.fixture
    async def visa(self, db, card):
        card.statement_day, card.created_at = (TODAY - timedelta(days=1)).day, datetime(2025, 1, 1)
        await db.flush()
        return card

    async def _add(self, db, **kw):
        fields = {**_recurring(type="transfer", to_account_id="card", pays_amount_due=True), "amount": None, **kw}
        return await RecurringService(db).create("me", RecurringCreate(**fields))

    async def _run(self, db):
        return [(float(t.amount), t.date.date()) for t in await RecurringService(db).process_due()]

    async def test_pays_what_the_statement_asks_for(self, db, visa):
        assert (await self._add(db))["amount"] == 300
        await _expense(db, 50, account_id="card")  # on the next statement
        visa.balance -= 50
        assert await self._run(db) == [(300, TODAY)]
        assert await _balances(db) == (700, 500, -50)
        assert await self._run(db) == []

    async def test_takes_off_earlier_payments(self, db, visa):
        await self._add(db)
        await self._add(db)  # set up twice: the second finds nothing left
        await TransactionService(db).create("me", _transfer(amount=100))
        assert await self._run(db) == [(200, TODAY)]
        assert await _balances(db) == (700, 500, 0)

    async def test_nothing_due_is_skipped_until_next_time(self, db, visa):
        await self._add(db)
        await TransactionService(db).create("me", _transfer(amount=300))
        assert await self._run(db) == []
        (item,) = await RecurringService(db).get_all("me")
        assert item["is_active"] and item["next_date"] > TODAY.isoformat() and item["amount"] == 0

    async def test_catches_up_in_order(self, db, visa):
        await self._add(db)
        await RecurringService(db).create("me", RecurringCreate(**_recurring(account_id="card", amount=10, frequency="daily", next_date=TODAY - timedelta(days=2))))
        assert [await self._run(db) for _ in range(3)] == [
            [(10, TODAY - timedelta(days=2))], [(10, TODAY - timedelta(days=1)), (320, TODAY)], [(10, TODAY)]]

    async def test_needs_a_card_with_a_statement(self, db, visa):
        for bad in ({"type": "expense"}, {"pays_amount_due": False}):
            with pytest.raises(ValueError):
                await self._add(db, **bad)
        with pytest.raises(HTTPException) as e:
            await self._add(db, to_account_id="mine2")
        assert e.value.status_code == 422
        item = await self._add(db)
        with pytest.raises(HTTPException):
            await RecurringService(db).update("me", item["id"], RecurringUpdate(to_account_id="mine2"))
        visa.statement_day = None
        assert await self._run(db) == []
        assert (await RecurringService(db).get_by_id("me", item["id"]))["is_active"] is False

    async def test_switching_to_and_from_a_fixed_amount(self, db, visa):
        svc = RecurringService(db)
        item = await self._add(db)
        assert (await svc.update("me", item["id"], RecurringUpdate(description="Visa", amount=5)))["amount"] == 300
        with pytest.raises(HTTPException) as e:
            await svc.update("me", item["id"], RecurringUpdate(pays_amount_due=False))
        assert e.value.status_code == 422
        fixed = await svc.update("me", item["id"], RecurringUpdate(pays_amount_due=False, amount=50))
        assert (fixed["pays_amount_due"], fixed["amount"]) == (False, 50)
        assert (await svc.update("me", item["id"], RecurringUpdate(pays_amount_due=True)))["amount"] == 300

    async def test_forecast_estimates_later_statements(self, db, visa):
        async def out(days, account_id=None):
            return (await AnalysisService(db).get_cashflow_projection("me", days, account_id=account_id))["total_outflow"]
        await self._add(db, next_date=TODAY + timedelta(days=5))
        await RecurringService(db).create("me", RecurringCreate(**_recurring(account_id="card", amount=40, next_date=TODAY + timedelta(days=2))))
        assert (await out(14), await out(40), await out(40, "mine"), await out(40, "mine2")) == (300, 340, 340, 0)
        await TransactionService(db).create("me", _transfer(amount=100, date=TODAY + timedelta(days=1)))
        assert await out(14) == 300  # 100, then the remaining 200

    async def test_sync(self, db, visa):
        item = await self._add(db)

        async def push(**values):
            row = {"id": item["id"], "updated_at": "2100-01-01T00:00:00", **values}
            await SyncService(db).push_changes("me", {"recurring_transactions": {"updated": [row]}})
            return await RecurringService(db).get_by_id("me", item["id"])
        kept = await push(amount=7, description="Visa")
        assert (kept["pays_amount_due"], kept["amount"]) == (True, 300)
        ended = await push(type="expense", amount=7)
        assert (ended["pays_amount_due"], ended["amount"]) == (False, 7)
