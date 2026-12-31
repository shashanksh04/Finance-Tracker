"""Where the money went in a month, quarter or year, next to the one before."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.transaction import Transaction
from app.services.analysis_service import AnalysisService
from app.services.budget_service import budget_window
from app.services.one_currency import accounts_in_one_currency
from app.services.spending_patterns import SpendingPatterns

BARS = 5


class InsightsService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.analysis = AnalysisService(db)

    async def get_insights(self, user_id: str, preferred: str | None, period: str, day: date) -> dict:
        """The period containing `day`. What is only planned for later in it is left out."""
        today = date.today()
        currency, accounts, others = await accounts_in_one_currency(self.db, user_id, preferred)
        ids = [a.id for a in accounts]
        start, end = budget_window(period, min(day, today))
        until = min(end, today + timedelta(days=1))
        last_start, _ = budget_window(period, start - timedelta(days=1))
        # Part of a period is compared with the same part of the last one.
        same_point = min(last_start + (until - start), start) if until < end else start
        return {
            "currency": currency,
            "other_currencies": others,
            "period": period,
            "start": start,
            "end": end - timedelta(days=1),
            "is_current": end > today,
            "last_start": last_start,
            "bars": await self._bars(user_id, period, start, until, ids),
            "categories": await self._categories(user_id, (start, until), (last_start, start), (last_start, same_point), ids),
            "merchants": await self.analysis._top_merchants(user_id, start, until, ids, purchases_only=True),
            "patterns": await SpendingPatterns(self.db).find(user_id, ids, start, until),
        }

    async def _bars(self, user_id: str, period: str, start: date, until: date, account_ids: list[str]) -> list[dict]:
        starts = [start]
        while len(starts) < BARS:
            starts.insert(0, budget_window(period, starts[0] - timedelta(days=1))[0])
        rows = await self.db.execute(
            select(Transaction.date, Transaction.type, func.sum(Transaction.amount).label("total")).where(
                Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.type.in_(("income", "expense")),
                Transaction.date >= starts[0], Transaction.date < until, Transaction.account_id.in_(account_ids),
            ).group_by(Transaction.date, Transaction.type)
        )
        totals = defaultdict(float)
        for row in rows.all():
            totals[budget_window(period, row.date)[0], row.type] += float(row.total)
        return [{"start": s, "money_in": round(totals[s, "income"], 2), "money_out": round(totals[s, "expense"], 2)} for s in starts]

    async def _categories(self, user_id: str, now: tuple, before: tuple, before_by_now: tuple, account_ids: list[str]) -> list[dict]:
        found: dict[str | None, dict] = {}
        for field, (start, end) in (("amount", now), ("last_total", before), ("last_by_now", before_by_now)):
            for c in await self.analysis._category_breakdown(user_id, start, end, account_ids=account_ids):
                row = found.setdefault(c["category_id"], {
                    "category_id": c["category_id"], "name": c["category_name"], "icon": c["category_icon"], "color": c["category_color"],
                    "amount": 0, "last_total": 0, "last_by_now": 0,
                })
                row[field] = c["amount"]
        return sorted(found.values(), key=lambda c: (-c["amount"], -c["last_total"]))
