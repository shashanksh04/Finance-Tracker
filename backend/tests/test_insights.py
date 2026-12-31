"""Budgets, Insights and net worth: one currency at a time, and only real purchases under merchants."""
from datetime import date, datetime, timedelta

import pytest

from app.models import Account, Budget, Goal, RecurringTransaction, User
from app.schemas.analysis import InsightsResponse
from app.schemas.budget import BudgetResponse
from app.services.analysis_service import AnalysisService
from app.services.budget_service import BudgetService, budget_window
from app.services.goal_service import GoalService
from app.services.home_service import HomeService
from app.services.insights_service import InsightsService
from tests.test_home import TODAY, _bill, _put, _txn, db  # noqa: F401

pytestmark = pytest.mark.asyncio

MONTH = TODAY.replace(day=1)
LAST_MONTH = (MONTH - timedelta(days=1)).replace(day=1)
OLDER = date(TODAY.year - 1, 5, 10)


async def _insights(db, period="monthly", day=TODAY, currency="USD"):
    return InsightsResponse.model_validate(await InsightsService(db).get_insights("me", currency, period, day)).model_dump()


async def _euro(db, balance=0):
    return await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=balance, currency="EUR"))


class TestBudgets:
    async def test_only_accounts_in_the_users_currency_count(self, db):
        await _euro(db)
        await _txn(db, 30)
        await _txn(db, 500, account_id="euro")
        await _txn(db, 15, LAST_MONTH)
        await _txn(db, 400, LAST_MONTH, account_id="euro")
        for category in ("food", None):
            await _put(db, Budget(user_id="me", category_id=category, amount=100, period="monthly", start_date=LAST_MONTH, rollover=True))
        for b in (await BudgetService(db).get_all("me"))["items"]:
            assert (b["currency"], b["spent"], b["carried_over"], b["remaining"]) == ("USD", 30, 85, 155)
            assert (BudgetResponse.model_validate(b).period_start, b["period_end"]) == (MONTH, (budget_window("monthly", TODAY)[1] - timedelta(days=1)).isoformat())
        assert {b["left"] for b in (await HomeService(db).get_home("me", "USD"))["budgets"]} == {155}
        (await db.get(User, "me")).settings = {"currency": "EUR"}
        await db.flush()
        assert {(b["currency"], b["spent"]) for b in (await BudgetService(db).get_all("me"))["items"]} == {("EUR", 500)}


class TestGoals:
    @pytest.mark.parametrize("days,monthly", [(10, 300), (30, 300), (60, 150)])
    async def test_monthly_amount_is_never_more_than_what_is_left(self, db, days, monthly):
        goal = await _put(db, Goal(user_id="me", name="Trip", target_amount=500, current_amount=200, deadline=TODAY + timedelta(days=days)))
        assert (await GoalService(db).get_by_id("me", goal.id))["suggested_monthly"] == monthly


class TestInsights:
    async def test_compares_with_the_same_day_last_month(self, db):
        await _txn(db, 40)
        await _txn(db, 25, LAST_MONTH)
        await _txn(db, 60, MONTH - timedelta(days=1), category_id=None)
        await _txn(db, 900, type="income", category_id=None)
        got = await _insights(db)
        assert (got["start"], got["last_start"], got["is_current"]) == (MONTH, LAST_MONTH, True)
        food, rest = got["categories"]
        assert (food["amount"], food["last_total"], food["last_by_now"]) == (40, 25, 25)
        assert (rest["name"], rest["amount"], rest["last_total"]) == ("Uncategorized", 0, 60)
        assert [(b["money_in"], b["money_out"]) for b in got["bars"]] == [(0, 0)] * 3 + [(0, 85), (900, 40)]

    async def test_finished_period_is_compared_whole(self, db):
        await _txn(db, 70, OLDER)
        await _txn(db, 20, OLDER.replace(month=4, day=30))
        got = await _insights(db, day=OLDER)
        assert (got["end"], got["is_current"], got["categories"][0]["last_by_now"]) == (OLDER.replace(day=31), False, 20)
        quarter = await _insights(db, "quarterly", OLDER)
        assert (quarter["start"], quarter["categories"][0]["amount"], len(quarter["bars"])) == (OLDER.replace(month=4, day=1), 90, 5)
        assert (await _insights(db, "yearly", OLDER))["last_start"] == date(OLDER.year - 1, 1, 1)

    async def test_planned_and_other_currencies_are_left_out(self, db):
        await _euro(db)
        await _txn(db, 10)
        await _txn(db, 500, account_id="euro")
        await _txn(db, 80, TODAY + timedelta(days=1))
        got = await _insights(db, "yearly")
        assert (got["bars"][-1]["money_out"], got["other_currencies"], got["merchants"][0]["total"]) == (10, ["EUR"], 10)

    async def test_merchants_are_purchases_only(self, db):
        bill = await _bill(db, 300)
        await _txn(db, 10, merchant="Target ")
        await _txn(db, 15, merchant="target", category_id=None)
        await _txn(db, 5, merchant="", description="Lunch")
        await _txn(db, 900, type="income", merchant="Payroll", category_id=None)
        await _txn(db, 700, type="transfer", to_account_id="saved", merchant="Bank", category_id=None)
        await _txn(db, 300, merchant="Power", bill_id=bill.id)
        await _put(db, RecurringTransaction(user_id="me", account_id="mine", amount=800, type="expense", description="Rent", frequency="monthly", interval_value=1, next_date=TODAY))
        await _txn(db, 800, merchant="RENT")
        got = [(m["merchant"].lower(), m["total"], m["count"]) for m in (await _insights(db))["merchants"]]
        assert got == [("target", 25, 2), ("lunch", 5, 1)]
        report = await AnalysisService(db).get_period_analysis("me", "monthly", TODAY.year, TODAY.month)
        assert [m["merchant"].lower() for m in report["top_merchants"]] == ["rent", "power", "target", "lunch"]
        savings = await AnalysisService(db).get_period_analysis("me", "monthly", TODAY.year, TODAY.month, account_id="saved")
        assert (savings["top_merchants"], sum(t["expenses"] for t in savings["trends"])) == ([], 0)


class TestNetWorth:
    async def test_one_currency_and_a_change_for_every_month(self, db):
        await _euro(db, 999)
        await _txn(db, 100, LAST_MONTH)
        await _txn(db, 40)
        await _txn(db, 70, TODAY + timedelta(days=1))
        got = await AnalysisService(db).get_net_worth_trend("me", 12, "USD")
        for account_id in ("mine", "saved", "visa"):
            assert (await db.get(Account, account_id)).created_at
        assert (got["currency"], got["other_currencies"]) == ("USD", ["EUR"])
        assert got["series"][-1]["net_worth"] == sum(a["balance"] for a in got["accounts"]) == 1270  # 1200, plus the 70 not spent yet
        assert [s["change"] for s in got["series"][-2:]] == [-100, -40]
        assert [s["change"] for s in (await AnalysisService(db).get_net_worth_trend("me", 1, "USD"))["series"]] == [-40]

    async def test_starts_where_the_records_start(self, db):
        for account_id in ("mine", "saved", "visa"):
            (await db.get(Account, account_id)).created_at = datetime(TODAY.year, TODAY.month, 1)
        await _txn(db, 100)
        series = (await AnalysisService(db).get_net_worth_trend("me", 12, "USD"))["series"]
        assert [(s["net_worth"], s["change"]) for s in series] == [(1300, None), (1200, -100)]
        assert (await AnalysisService(db).get_net_worth_trend("other", 12, "USD"))["series"][-1]["net_worth"] == 9
