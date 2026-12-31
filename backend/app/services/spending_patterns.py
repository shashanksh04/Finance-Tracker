"""What changed in regular spending: a monthly charge that went up, one that just
started, and a category that keeps climbing. Each rule would rather miss
something than raise a false alarm."""
import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bill import Bill
from app.models.category import Category
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction
from app.services.analysis_service import AnalysisService
from app.services.budget_service import budget_window

LOOK_BACK = 400  # days before the period, so a charge from a year ago isn't called new
MONTH_GAP = range(25, 37)  # days between two monthly charges, with room for weekends
SAME = 0.01  # amounts this close are the same price
MIN_RISE = 0.02
MAX_RISE = 1.0  # more than double is a different purchase, not a price rise
CLIMB_MONTHS = 4  # three rises in a row
MIN_CLIMB = 0.2  # over all of them
MOST = 2


def name_key(name: str | None) -> str:
    """Banks add changing numbers to a name: "NETFLIX.COM 8841" is "netflix com"."""
    return re.sub(r"[\W\d_]+", " ", (name or "").casefold()).strip()


def _monthly(charges: list) -> bool:
    return all((b.day - a.day).days in MONTH_GAP for a, b in zip(charges, charges[1:]))


def _same(charges: list) -> bool:
    return all(abs(c.amount - charges[0].amount) <= charges[0].amount * SAME for c in charges)


class Charge:
    def __init__(self, row):
        self.day = row.date.date()
        self.amount = float(row.amount)
        self.name = (row.merchant or "").strip() or (row.description or "").strip()
        self.icon, self.color = row.icon, row.color
        self.expected = bool(row.recurring_id or row.bill_id)


def price_rise(charges: list[Charge], start: date, until: date) -> dict | None:
    """The latest rise in a charge that was the same at least twice before, a month apart."""
    if (until - charges[-1].day).days > MONTH_GAP[-1]:
        return None  # it has stopped
    for i in range(len(charges) - 1, 1, -1):
        before, now = charges[i - 1], charges[i]
        if now.day < start:
            return None
        rise = now.amount / before.amount - 1
        if MIN_RISE <= rise <= MAX_RISE and _same(charges[i - 2:i]) and _same(charges[i:]) and _monthly(charges[i - 2:]):
            return {"name": now.name, "icon": now.icon, "color": now.color, "amount": now.amount, "before": before.amount, "date": now.day}
    return None


def new_charge(charges: list[Charge], start: date, until: date) -> dict | None:
    """A charge seen for the first time, then again a month later for exactly the same amount."""
    if len(charges) < 2 or not start <= charges[1].day < until or (until - charges[-1].day).days > MONTH_GAP[-1]:
        return None
    if any(c.expected or c.amount != charges[0].amount for c in charges) or not _monthly(charges):
        return None
    last = charges[-1]
    return {"name": last.name, "icon": last.icon, "color": last.color, "amount": last.amount, "since": charges[0].day}


class SpendingPatterns:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def find(self, user_id: str, account_ids: list[str], start: date, until: date) -> dict:
        """Changes that showed in [start, until)."""
        first = await self.db.scalar(select(func.min(Transaction.date)).where(
            Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.account_id.in_(account_ids)))
        if not first:
            return {"price_rises": [], "new_charges": [], "climbing": []}
        first = first.date()
        rises, new = [], []
        planned = await self._planned_names(user_id)
        for key, charges in (await self._charges(user_id, account_ids, start, until)).items():
            if found := price_rise(charges, start, until):
                rises.append(found)
            # Everything is "new" in the first weeks of keeping records.
            elif key not in planned and (charges[0].day - first).days > MONTH_GAP[-1] and (found := new_charge(charges, start, until)):
                new.append(found)
        return {
            "price_rises": sorted(rises, key=lambda c: c["before"] - c["amount"])[:MOST],
            "new_charges": sorted(new, key=lambda c: -c["amount"])[:MOST],
            "climbing": await self._climbing(user_id, account_ids, first, until),
        }

    async def _planned_names(self, user_id: str) -> set[str]:
        """What the user already told the app about can't be news to them."""
        names = (await self.db.execute(select(RecurringTransaction.description, RecurringTransaction.merchant).where(
            RecurringTransaction.user_id == user_id, RecurringTransaction.deleted_at.is_(None)))).all()
        bills = (await self.db.execute(select(Bill.name).where(Bill.user_id == user_id, Bill.deleted_at.is_(None)))).all()
        return {name_key(n) for row in (*names, *bills) for n in row}

    async def _charges(self, user_id: str, account_ids: list[str], start: date, until: date) -> dict[str, list[Charge]]:
        rows = await self.db.execute(
            select(
                Transaction.date, Transaction.amount, Transaction.merchant, Transaction.description,
                Transaction.recurring_id, Transaction.bill_id, Category.icon, Category.color,
            ).outerjoin(Category, Category.id == Transaction.category_id).where(
                Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.type == "expense", Transaction.amount > 0,
                Transaction.account_id.in_(account_ids), Transaction.date >= start - timedelta(days=LOOK_BACK), Transaction.date < until,
            ).order_by(Transaction.date)
        )
        groups = defaultdict(list)
        for row in rows.all():
            charge = Charge(row)
            if key := name_key(charge.name):
                groups[key].append(charge)
        return groups

    async def _climbing(self, user_id: str, account_ids: list[str], first: date, until: date) -> list[dict]:
        """Categories that rose in each of the last three finished months."""
        month, end = budget_window("monthly", until - timedelta(days=1))
        if end > until:
            month = budget_window("monthly", month - timedelta(days=1))[0]
        starts = [month]
        while len(starts) < CLIMB_MONTHS:
            starts.insert(0, budget_window("monthly", starts[0] - timedelta(days=1))[0])
        # A month that was only partly recorded would look like a low one.
        if first > starts[0] + timedelta(days=5):
            return []
        totals = defaultdict(list)
        about = {}
        analysis = AnalysisService(self.db)
        for i, s in enumerate(starts):
            for c in await analysis._category_breakdown(user_id, *budget_window("monthly", s), account_ids=account_ids):
                if c["category_id"] and len(totals[c["category_id"]]) == i:
                    totals[c["category_id"]].append(c["amount"])
                    about[c["category_id"]] = c
        spent = sum(t[-1] for t in totals.values() if len(t) == CLIMB_MONTHS)
        found = []
        for cid, t in totals.items():
            if len(t) < CLIMB_MONTHS or t[0] <= 0 or any(b <= a for a, b in zip(t, t[1:])):
                continue
            rise = t[-1] - t[0]
            if rise < t[0] * MIN_CLIMB or rise < max(5, spent * 0.01):
                continue
            c = about[cid]
            found.append({
                "category_id": cid, "name": c["category_name"], "icon": c["category_icon"], "color": c["category_color"],
                "first_month": starts[0], "first_amount": t[0], "last_month": starts[-1], "last_amount": t[-1],
            })
        return sorted(found, key=lambda c: c["first_amount"] - c["last_amount"])[:MOST]
