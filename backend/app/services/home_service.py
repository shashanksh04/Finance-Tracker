"""The numbers on Home and at the top of Transactions.

Money in different currencies is never added together. Everything here is about
one currency, the one the user chose, or the one most of their accounts use
when none of them is in the chosen one.
"""
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.transaction import Transaction
from app.schemas.transaction import TransactionFilterParams
from app.services.analysis_service import AnalysisService, Plan
from app.services.budget_service import BudgetService, budget_window
from app.services.one_currency import accounts_in_one_currency, is_open
from app.services.splits import needs_category
from app.services.transaction_service import TransactionService
from app.services.upcoming_service import UpcomingService

DAYS_AHEAD = 30
MONTHS_BACK = 5
NEARLY_USED = 90  # percent of a budget
CARD_REMINDER_DAYS = 3


def month_window(day: date) -> tuple[date, date]:
    """The calendar month containing `day`, as [start, end)."""
    return budget_window("monthly", day)


class HomeService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.analysis = AnalysisService(db)

    async def _total(self, user_id: str, kind: str, start: date, end: date, account_ids: list[str]) -> float:
        total = await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.user_id == user_id, Transaction.type == kind, Transaction.deleted_at.is_(None),
                Transaction.date >= start, Transaction.date < end, Transaction.account_id.in_(account_ids),
            )
        )
        return round(float(total.scalar() or 0), 2)

    async def _to_review(self, user_id: str) -> int:
        return (await self.db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == user_id, Transaction.deleted_at.is_(None), needs_category())
        )).scalar() or 0

    async def month_summary(self, user_id: str, preferred: str | None) -> dict:
        """This month so far. What is only planned for later in the month is left out."""
        today = date.today()
        currency, accounts, others = await accounts_in_one_currency(self.db, user_id, preferred)
        start, until, ids = today.replace(day=1), today + timedelta(days=1), [a.id for a in accounts]
        money_in = await self._total(user_id, "income", start, until, ids)
        money_out = await self._total(user_id, "expense", start, until, ids)
        return {
            "currency": currency,
            "other_currencies": others,
            "money_in": money_in,
            "money_out": money_out,
            "kept": round(money_in - money_out, 2),
            "to_review": await self._to_review(user_id),
        }

    async def get_home(self, user_id: str, preferred: str | None) -> dict:
        today = date.today()
        currency, accounts, others = await accounts_in_one_currency(self.db, user_id, preferred)
        ids = [a.id for a in accounts]
        next_month, month_after = month_window(month_window(today)[1])
        until = today + timedelta(days=DAYS_AHEAD)
        plan = await self.analysis.load_plan(user_id, today, max(until, month_after - timedelta(days=1)))

        open_accounts = [a for a in accounts if is_open(a)]
        upcoming = UpcomingService(self.db)
        cards = await upcoming.cards_due(plan, open_accounts)
        overdue = [b for b in plan.bills_left() if b.due_date < today]
        forecast = await upcoming.forecast(plan, open_accounts, cards, until)

        budgets = sorted(await BudgetService(self.db).get_active_with_spending(user_id), key=lambda b: -b["percentage"])
        recent = await TransactionService(self.db).get_filtered(
            user_id, TransactionFilterParams(end_date=today, page_size=5))

        return {
            "currency": currency,
            "other_currencies": others,
            "covered": forecast and {
                "account_names": [a.name for a in forecast.everyday],
                "balance_now": forecast.balance_now,
                "until": until,
                "lowest": forecast.lowest(),
                "has_plans": bool(forecast.events),
                "points": forecast.points,
            },
            "review": {
                "bills": [{"id": b.id, "name": b.name, "amount": float(b.amount), "due_date": b.due_date} for b in overdue],
                "cards": [c for c in cards if c["due_date"] <= today + timedelta(days=CARD_REMINDER_DAYS)],
                "budgets": [_budget(b) for b in budgets if b["percentage"] >= NEARLY_USED],
                "uncategorized": await self._to_review(user_id),
            },
            "spending": await self._spending(user_id, today, ids),
            "months": await self._months(user_id, today, ids),
            "next_month": {"month": next_month, "planned": self._planned_spending(plan, set(ids), next_month, month_after)},
            "budgets": [_budget(b) for b in budgets[:4]],
            "upcoming": [
                {"date": e.day, "name": e.label, "amount": round(e.amount, 2), "kind": e.kind}
                for e in (forecast.events if forecast else []) if e.kind != "overdue"
            ][:5],
            "recent": recent["items"],
        }

    async def _spending(self, user_id: str, today: date, account_ids: list[str]) -> dict:
        start = today.replace(day=1)
        categories = await self.analysis._category_breakdown(user_id, start, today + timedelta(days=1), account_ids=account_ids)
        last_start, last_end = month_window(start - timedelta(days=1))
        # On the 31st, compare with all of a shorter month.
        same_day = min(last_start + timedelta(days=today.day), last_end)
        return {
            "total": round(sum(c["amount"] for c in categories), 2),
            "last_month_by_now": await self._total(user_id, "expense", last_start, same_day, account_ids),
            "categories": [
                {"name": c["category_name"], "color": c["category_color"], "amount": c["amount"]} for c in categories
            ],
        }

    async def _months(self, user_id: str, today: date, account_ids: list[str]) -> list[dict]:
        months, day = [], today
        for _ in range(MONTHS_BACK):
            start, end = month_window(day)
            total = await self._total(user_id, "expense", start, min(end, today + timedelta(days=1)), account_ids)
            months.insert(0, {"month": start, "total": total})
            day = start - timedelta(days=1)
        return months

    @staticmethod
    def _planned_spending(plan: Plan, account_ids: set[str], start: date, end: date) -> float:
        """Bills and expenses already set up for a month, whichever account or card pays them."""
        planned = [(b.due_date, b.amount) for b in plan.bills_left()]
        planned += [(t.date.date(), t.amount) for t in plan.scheduled() if t.type == "expense" and t.account_id in account_ids]
        planned += [(day, item.amount) for day, item in plan.occurrences if item.type == "expense" and item.account_id in account_ids]
        return round(sum(float(amount or 0) for day, amount in planned if start <= day < end), 2)


def _budget(b: dict) -> dict:
    return {
        "id": b["id"],
        "name": b["category_name"] or "All spending",
        "icon": b["category_icon"],
        "color": b["category_color"],
        "limit": b["available"],
        "left": round(b["remaining"], 2),
        "percentage": b["percentage"],
    }
