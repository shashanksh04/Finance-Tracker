from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, Integer
from app.models.transaction import Transaction
from app.models.category import Category
from app.models.account import Account
from app.models.bill import Bill
from app.services.ledger import balance_effects
from app.services.splits import LINE_AMOUNT, LINE_CATEGORY, by_category
from app.services.card_statement import card_statement, has_statement, last_closing_date
from app.services.recurring_service import RecurringService
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict
from typing import Optional, List, Dict, Any
import math
from app.core.currency import CURRENCY_SYMBOLS

# Accounts whose balance is spendable cash. Credit/loan/investment balances are
# reported as liabilities rather than counted toward projected liquidity.
LIQUID_ACCOUNT_TYPES = ("checking", "savings", "cash")
LIABILITY_ACCOUNT_TYPES = ("credit", "loan")


def split_balance(account_type: str, balance: float) -> tuple[float, float]:
    """Split a signed balance into (assets, liabilities).

    Every account uses the same sign rule (income adds, expense subtracts), so
    money owed on a credit or loan account is a negative balance. An overpaid
    card is money in hand and counts as an asset. assets - liabilities always
    equals the signed balance, which keeps net worth and the dashboard total
    in agreement.
    """
    if account_type in LIABILITY_ACCOUNT_TYPES and balance < 0:
        return 0.0, -balance
    return balance, 0.0


class AnalysisService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def _balance_as_of(account, transactions: list, as_of: date) -> float:
        """Balance of `account` as it stood on `as_of`.

        Account.balance is maintained on write and therefore already includes
        every future-dated transaction. To recover the true balance at a past
        (or current) point in time we reverse everything dated after `as_of`.
        """
        bal = float(account.balance or 0)
        for t in transactions:
            if t.date.date() > as_of:
                bal -= float(balance_effects(t).get(account.id, 0))
        return bal

    async def get_period_analysis(self, user_id: str, period: str, year: int, month: int = None, quarter: int = None, account_id: str = None, category_id: str = None, currency: str = "USD") -> dict:
        if period == "monthly" and month:
            start = date(year, month, 1)
            if month == 12:
                end = date(year + 1, 1, 1)
            else:
                end = date(year, month + 1, 1)
        elif period == "quarterly" and quarter:
            start = date(year, quarter * 3 - 2, 1)
            if quarter == 4:
                end = date(year + 1, 1, 1)
            else:
                end = date(year, quarter * 3 + 1, 1)
        elif period == "yearly":
            start = date(year, 1, 1)
            end = date(year + 1, 1, 1)
        else:
            now = date.today()
            start = now.replace(day=1)
            if now.month == 12:
                end = now.replace(year=now.year + 1, month=1, day=1)
            else:
                end = now.replace(month=now.month + 1, day=1)

        return await self._analyze_period(user_id, start, end, account_id, category_id, currency)

    async def _analyze_period(self, user_id: str, start: date, end: date, account_id: str = None, category_id: str = None, currency: str = "USD") -> dict:
        base_where = [Transaction.user_id == user_id, Transaction.date >= start, Transaction.date < end]
        if account_id:
            base_where.append(Transaction.account_id == account_id)
        if category_id:
            base_where.append(LINE_CATEGORY == category_id)

        income = await self._sum_with_filter(base_where + [Transaction.type == "income"])
        expenses = await self._sum_with_filter(base_where + [Transaction.type == "expense"])
        count = await self._count_with_filter(base_where + [Transaction.type != "transfer"])

        cat_breakdown = await self._category_breakdown(user_id, start, end, account_id)
        trends = await self._trends(user_id, start, end, account_id)
        merchants = await self._top_merchants(user_id, start, end)

        net = float(income) - float(expenses)
        savings_rate = round((net / float(income) * 100), 1) if float(income) > 0 else 0

        return {
            "period": "custom",
            "label": f"{start} - {end}",
            "total_income": round(float(income), 2),
            "total_expenses": round(float(expenses), 2),
            "net_savings": round(net, 2),
            "savings_rate": savings_rate,
            "transaction_count": count,
            "category_breakdown": cat_breakdown,
            "trends": trends,
            "top_merchants": merchants[:10],
            "insights": self._generate_insights(float(income), float(expenses), net, cat_breakdown, currency),
        }

    async def _sum_with_filter(self, where_clauses) -> float:
        query = by_category(select(func.coalesce(func.sum(LINE_AMOUNT), 0))).where(and_(*where_clauses), Transaction.deleted_at.is_(None))
        result = await self.db.execute(query)
        return float(result.scalar() or 0)

    async def _count_with_filter(self, where_clauses) -> int:
        query = by_category(select(func.count(Transaction.id.distinct()))).where(and_(*where_clauses), Transaction.deleted_at.is_(None))
        result = await self.db.execute(query)
        return result.scalar() or 0

    async def _category_breakdown(self, user_id: str, start: date, end: date, account_id: str = None) -> list:
        where = [Transaction.user_id == user_id, Transaction.date >= start, Transaction.date < end, Transaction.type == "expense", Transaction.deleted_at.is_(None)]
        if account_id:
            where.append(Transaction.account_id == account_id)
        query = by_category(select(
            LINE_CATEGORY.label("category_id"),
            func.coalesce(func.sum(LINE_AMOUNT), 0).label("amount"),
            func.count(Transaction.id.distinct()).label("count"),
        )).where(and_(*where)).group_by(LINE_CATEGORY)
        result = await self.db.execute(query)
        rows = result.all()
        total = sum(float(r.amount) for r in rows) if rows else 0
        cat_ids = [r.category_id for r in rows if r.category_id]
        cat_map = {}
        if cat_ids:
            cat_result = await self.db.execute(
                select(Category).where(Category.id.in_(cat_ids))
            )
            for cat in cat_result.scalars().all():
                cat_map[cat.id] = cat
        breakdown = []
        for r in rows:
            cat_name = "Uncategorized"
            cat_icon = None
            cat_color = None
            if r.category_id and r.category_id in cat_map:
                cat = cat_map[r.category_id]
                cat_name = cat.name
                cat_icon = cat.icon
                cat_color = cat.color
            breakdown.append({
                "category_id": r.category_id,
                "category_name": cat_name,
                "category_icon": cat_icon,
                "category_color": cat_color,
                "amount": round(float(r.amount), 2),
                "percentage": round(float(r.amount) / total * 100, 1) if total > 0 else 0,
                "transaction_count": r.count,
            })
        return sorted(breakdown, key=lambda x: x["amount"], reverse=True)

    async def _trends(self, user_id: str, start: date, end: date, account_id: str = None) -> list:
        import asyncio
        intervals = []
        current = start
        while current < end:
            if (end - start).days <= 35:
                next_d = current + timedelta(days=7)
                label = f"Week of {current}"
            elif (end - start).days <= 185:
                next_d = current + timedelta(days=30)
                label = current.strftime("%b %Y")
            else:
                next_d = current + timedelta(days=90)
                label = f"Q{(current.month - 1) // 3 + 1} {current.year}"
            if next_d > end:
                next_d = end
            intervals.append((current, next_d, label))
            current = next_d

        async def _fetch_interval(cur: date, nxt: date):
            inc = await self._sum_with_filter([Transaction.user_id == user_id, Transaction.date >= cur, Transaction.date < nxt, Transaction.type == "income"])
            exp = await self._sum_with_filter([Transaction.user_id == user_id, Transaction.date >= cur, Transaction.date < nxt, Transaction.type == "expense"])
            cnt = await self._count_with_filter([Transaction.user_id == user_id, Transaction.date >= cur, Transaction.date < nxt, Transaction.type != "transfer"])
            return cur, inc, exp, cnt

        results = await asyncio.gather(*[_fetch_interval(s, e) for s, e, _ in intervals])
        lookup = {r[0]: r for r in results}
        trends = []
        for cur, nxt, label in intervals:
            _, inc, exp, cnt = lookup[cur]
            trends.append({
                "period_label": label,
                "income": round(float(inc), 2),
                "expenses": round(float(exp), 2),
                "net": round(float(inc) - float(exp), 2),
                "transaction_count": cnt,
            })
        return trends

    async def _top_merchants(self, user_id: str, start: date, end: date) -> list:
        query = select(
            Transaction.merchant,
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
            func.count(Transaction.id).label("count"),
        ).where(
            Transaction.user_id == user_id,
            Transaction.date >= start,
            Transaction.date < end,
            Transaction.merchant.isnot(None),
            Transaction.merchant != "",
            Transaction.deleted_at.is_(None),
        ).group_by(Transaction.merchant).order_by(func.sum(Transaction.amount).desc()).limit(10)
        result = await self.db.execute(query)
        return [{"merchant": r.merchant, "total": round(float(r.total), 2), "count": r.count} for r in result.all()]

    def _generate_insights(self, income: float, expenses: float, net: float, breakdown: list, currency: str = "USD") -> list:
        insights = []
        sym = CURRENCY_SYMBOLS.get(currency, "$")
        if net > 0:
            insights.append(f"You saved {sym}{net:.2f} this period ({round(net/income*100,1)}% savings rate)")
        else:
            insights.append("Your expenses exceeded your income this period")
        if breakdown:
            top_cat = breakdown[0]
            insights.append(f"Top spending category: {top_cat['category_name']} ({sym}{top_cat['amount']:.2f})")
            if len(breakdown) > 1:
                insights.append(f"Top 3 categories account for {round(sum(b['percentage'] for b in breakdown[:3]),1)}% of spending")
        return insights

    async def get_dashboard_summary(self, user_id: str) -> dict:
        import asyncio
        today = date.today()
        month_start = today.replace(day=1)
        if today.month == 12:
            month_end = today.replace(year=today.year + 1, month=1, day=1)
        else:
            month_end = today.replace(month=today.month + 1, day=1)

        monthly_income_coro = self._sum_with_filter([Transaction.user_id == user_id, Transaction.date >= month_start, Transaction.date < month_end, Transaction.type == "income"])
        monthly_expenses_coro = self._sum_with_filter([Transaction.user_id == user_id, Transaction.date >= month_start, Transaction.date < month_end, Transaction.type == "expense"])
        cat_breakdown_coro = self._category_breakdown(user_id, month_start, month_end, None)
        from app.models.account import Account
        from app.services.account_service import AccountService
        acct_service = AccountService(self.db)

        monthly_income, monthly_expenses, cat_breakdown, accounts_raw = await asyncio.gather(
            monthly_income_coro, monthly_expenses_coro, cat_breakdown_coro, acct_service.get_all(user_id)
        )
        total_balance = sum(float(a.balance) for a in (accounts_raw["items"] if isinstance(accounts_raw, dict) else accounts_raw))

        from app.services.budget_service import BudgetService
        budget_health = [
            {"category": b["category_name"] or "Overall", "budgeted": b["available"], "spent": b["spent"], "percentage": b["percentage"]}
            for b in await BudgetService(self.db).get_active_with_spending(user_id)
        ]

        txn_result = await self.db.execute(
            select(Transaction).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None)).order_by(Transaction.date.desc()).limit(10)
        )
        recent = [{"id": t.id, "description": t.description, "amount": float(t.amount), "type": t.type, "date": t.date.isoformat()} for t in txn_result.scalars().all()]

        from app.models.bill import Bill
        bill_result = await self.db.execute(
            select(Bill).where(Bill.user_id == user_id, Bill.is_paid == False, Bill.deleted_at.is_(None)).order_by(Bill.due_date).limit(10)
        )
        upcoming = [{"id": b.id, "name": b.name, "amount": float(b.amount), "due_date": b.due_date.isoformat()} for b in bill_result.scalars().all()]

        from app.models.alert import Alert
        alert_result = await self.db.execute(
            select(Alert).where(Alert.user_id == user_id, Alert.is_dismissed == False, Alert.is_read == False, Alert.deleted_at.is_(None)).order_by(Alert.created_at.desc()).limit(10)
        )
        alerts_list = [{"id": a.id, "type": a.type, "title": a.title, "severity": a.severity, "message": a.message, "created_at": a.created_at.isoformat()} for a in alert_result.scalars().all()]

        from app.models.goal import Goal
        goal_result = await self.db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active", Goal.deleted_at.is_(None)))
        goals = [{"id": g.id, "name": g.name, "progress": round(float(g.current_amount)/float(g.target_amount)*100, 1) if float(g.target_amount) > 0 else 0} for g in goal_result.scalars().all()]

        return {
            "total_balance": round(total_balance, 2),
            "monthly_income": round(float(monthly_income), 2),
            "monthly_expenses": round(float(monthly_expenses), 2),
            "net_worth_change": round(float(monthly_income) - float(monthly_expenses), 2),
            "budget_health": budget_health,
            "recent_transactions": recent,
            "upcoming_bills": upcoming,
            "alerts": alerts_list,
            "goal_progress": goals,
            "spending_by_category": cat_breakdown,
        }

    async def get_net_worth_trend(self, user_id: str, months: int = 12) -> dict:
        today = date.today()
        ends = []
        y, m = today.year, today.month
        for _ in range(max(1, months)):
            nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
            ends.append(nxt - timedelta(days=1))
            m -= 1
            if m == 0:
                m = 12
                y -= 1
        ends.sort()

        acct_result = await self.db.execute(
            select(Account).where(Account.user_id == user_id, Account.deleted_at.is_(None))
        )
        accounts = list(acct_result.scalars().all())
        txn_result = await self.db.execute(
            select(Transaction).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None))
        )
        by_acct = defaultdict(list)
        for t in txn_result.scalars().all():
            for affected_id in balance_effects(t):
                by_acct[affected_id].append(t)

        series = []
        for end in ends:
            assets = 0.0
            liabilities = 0.0
            for a in accounts:
                b = self._balance_as_of(a, by_acct.get(a.id, []), end)
                owned, owed = split_balance(a.type, b)
                assets += owned
                liabilities += owed
            series.append({
                "month": end.strftime("%Y-%m"),
                "label": end.strftime("%b %Y"),
                "net_worth": round(assets - liabilities, 2),
                "assets": round(assets, 2),
                "liabilities": round(liabilities, 2),
            })
        return {"months": months, "series": series}

    async def get_calendar(self, user_id: str, year: int, month: int) -> dict:
        import calendar as cal
        from app.models.bill import Bill

        start = date(year, month, 1)
        end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

        result = await self.db.execute(
            select(
                func.cast(func.extract('day', Transaction.date), Integer).label('day'),
                Transaction.type,
                func.coalesce(func.sum(Transaction.amount), 0).label('total'),
                func.count(Transaction.id).label('cnt'),
            ).where(
                Transaction.user_id == user_id,
                Transaction.date >= start, Transaction.date < end,
                Transaction.deleted_at.is_(None),
            ).group_by(func.cast(func.extract('day', Transaction.date), Integer), Transaction.type)
        )
        days = {}
        for r in result.all():
            d = int(r.day)
            entry = days.setdefault(d, {"day": d, "income": 0.0, "expense": 0.0, "count": 0})
            if r.type == "income":
                entry["income"] += float(r.total)
            elif r.type == "expense":
                entry["expense"] += float(r.total)
            entry["count"] += int(r.cnt)

        bill_result = await self.db.execute(
            select(Bill).where(Bill.user_id == user_id, Bill.deleted_at.is_(None), Bill.due_date >= start, Bill.due_date < end)
        )
        bills = [
            {"id": b.id, "name": b.name, "amount": float(b.amount), "due_date": b.due_date.isoformat(), "is_paid": b.is_paid}
            for b in bill_result.scalars().all()
        ]

        num_days = cal.monthrange(year, month)[1]
        day_list = [days.get(d, {"day": d, "income": 0.0, "expense": 0.0, "count": 0}) for d in range(1, num_days + 1)]
        return {"year": year, "month": month, "days": day_list, "bills": bills}

    async def get_cashflow_projection(
        self,
        user_id: str,
        days: int = 90,
        account_id: str = None,
        currency: str = "USD",
    ) -> dict:
        """Project spendable cash forward over `days` days.

        Three sources of known future movement are combined:

        1. Recurring transactions, expanded from ``next_date``. That field is
           always the next *un-materialised* occurrence, so expanding it cannot
           double-count the transactions the Celery job has already written
           (those are dated today or earlier and stay in the opening balance).
        2. Unpaid bills due inside the window, minus any bill already covered
           by a future-dated transaction or by a recurring item.
        3. Future-dated transactions that are neither recurring nor bill
           linked -- i.e. things the user has scheduled by hand.

        Spending on a card is left out while a payment to that card is planned:
        the payment is what takes the cash. Without one it counts when it
        happens, since it has to be paid for at some point.

        Balances exclude future-dated transactions via ``_balance_as_of``,
        because ``Account.balance`` already includes them.
        """
        days = max(7, min(int(days or 90), 365))
        today = date.today()
        horizon_end = today + timedelta(days=days)

        acct_stmt = select(Account).where(Account.user_id == user_id, Account.deleted_at.is_(None))
        all_accounts = list((await self.db.execute(acct_stmt)).scalars().all())
        accounts = [a for a in all_accounts if not account_id or a.id == account_id]

        txn_result = await self.db.execute(
            select(Transaction).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None))
        )
        transactions = list(txn_result.scalars().all())
        by_acct = defaultdict(list)
        for t in transactions:
            for affected_id in balance_effects(t):
                by_acct[affected_id].append(t)

        opening_balance = 0.0
        liabilities = 0.0
        liquid_ids = set()
        for a in accounts:
            bal = self._balance_as_of(a, by_acct.get(a.id, []), today)
            if a.type in LIQUID_ACCOUNT_TYPES:
                liquid_ids.add(a.id)
                opening_balance += bal
            else:
                liabilities += split_balance(a.type, bal)[1]

        from app.models.recurring import RecurringTransaction

        rec_result = await self.db.execute(
            select(RecurringTransaction).where(
                RecurringTransaction.user_id == user_id,
                RecurringTransaction.deleted_at.is_(None),
                RecurringTransaction.is_active.is_(True),
            )
        )
        recurring = list(rec_result.scalars().all())

        # The last day each card's spending is covered by a planned payment.
        card_ids = {a.id for a in accounts if a.type in LIABILITY_ACCOUNT_TYPES}
        planned = [(r, r.end_date or date.max) for r in recurring] + [(t, t.date.date()) for t in transactions]
        paid_until: Dict[str, date] = {}
        for payment, until in planned:
            if payment.type == "transfer" and payment.to_account_id in card_ids:
                paid_until[payment.to_account_id] = max(until, paid_until.get(payment.to_account_id, date.min))

        def cash_change(item, day: date) -> float:
            if item.type == "transfer":
                # Only what enters or leaves spendable cash: moving money from
                # checking to savings changes nothing, paying a card does.
                return float(sum(v for k, v in balance_effects(item).items() if k in liquid_ids))
            if account_id and item.account_id != account_id:
                return 0.0
            if day <= paid_until.get(item.account_id, date.min):
                return 0.0
            amount = float(item.amount or 0)
            return amount if item.type == "income" else -amount

        # (date, signed amount, label, kind)
        events: List[tuple] = []

        # 1. Recurring. next_date is the next occurrence not yet written as a
        #    transaction, so there is no overlap with materialised rows.
        occurrences = [(day, item) for item in recurring for day in self._occurrences(item, today, horizon_end)]
        for day, item in occurrences:
            if signed := cash_change(item, day):
                events.append((day, signed, item.description or "Recurring", "recurring"))
        cards = {a.id: (a, self._balance_as_of(a, by_acct.get(a.id, []), today)) for a in all_accounts if has_statement(a)}
        for day, item, amount in await self._amount_due_payments(occurrences, transactions, cards, today):
            if item.account_id in liquid_ids:
                events.append((day, -amount, item.description or "Card payment", "recurring"))

        # Bills already represented by a future-dated transaction.
        bills_covered = {t.bill_id for t in transactions if t.bill_id and t.date.date() > today}

        # 2. Unpaid bills in the window.
        bill_result = await self.db.execute(
            select(Bill).where(
                Bill.user_id == user_id,
                Bill.deleted_at.is_(None),
                Bill.is_paid.is_(False),
                Bill.due_date >= today,
                Bill.due_date <= horizon_end,
            )
        )
        for b in bill_result.scalars().all():
            if b.recurring_id:
                continue  # already covered by the recurring expansion
            if b.id in bills_covered:
                continue  # a scheduled transaction already pays this bill
            events.append((b.due_date, -float(b.amount or 0), b.name, "bill"))

        # 3. Hand-scheduled future transactions. Recurring-linked rows are
        #    excluded because item 1 already projects them.
        for t in transactions:
            tdate = t.date.date()
            if tdate <= today or tdate > horizon_end:
                continue
            if t.recurring_id or t.bill_id:
                continue
            if signed := cash_change(t, tdate):
                events.append((tdate, signed, t.description or t.merchant or "Scheduled", "scheduled"))

        # Bucket into daily or weekly steps.
        by_day = defaultdict(float)
        for d, signed, _label, _kind in events:
            by_day[d] += signed

        buckets, running, lowest = self._build_buckets(by_day, opening_balance, today, days, horizon_end)

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "start_date": today.isoformat(),
            "end_date": horizon_end.isoformat(),
            "days": days,
            "granularity": "daily" if days <= 31 else "weekly",
            "currency": currency,
            "opening_balance": round(opening_balance, 2),
            "liabilities": round(liabilities, 2),
            "projected_closing_balance": round(running, 2),
            "total_inflow": round(sum(b["inflow"] for b in buckets), 2),
            "total_outflow": round(sum(b["outflow"] for b in buckets), 2),
            "lowest_point": lowest,
            "is_overdrawn": lowest["balance"] < 0,
            "buckets": buckets,
        }

    def _occurrences(self, item, today: date, horizon_end: date) -> List[date]:
        if item.end_date and item.next_date < today:
            return []
        rec_service = RecurringService(self.db)
        found = []
        day = item.next_date
        while day <= min(horizon_end, item.end_date or date.max) and len(found) < 400:
            found.append(day)
            day = rec_service.calculate_next_date(day, item.frequency, item.interval_value or 1, item.anchor_day)
        return found

    async def _amount_due_payments(self, occurrences, transactions, cards: dict, today: date) -> List[tuple]:
        """(day, item, amount) for recurring payments of a card's amount due.

        A statement that has closed gives the amount. A later one is worked out
        from what the card owes today and everything planned on it by then.
        """
        planned = defaultdict(list)  # card id -> (day, change to its balance)
        for day, item in [(t.date.date(), t) for t in transactions if t.date.date() > today] + occurrences:
            for card_id, change in balance_effects(item).items():
                if change and card_id in cards:
                    planned[card_id].append((day, float(change), isinstance(item, Transaction)))

        payments = []
        for day, item in sorted(((d, i) for d, i in occurrences if i.pays_amount_due), key=lambda x: x[0]):
            if item.to_account_id not in cards:
                continue
            card, balance = cards[item.to_account_id]
            changes = planned[card.id]
            closing = last_closing_date(card.statement_day, day)
            if closing < today:
                statement = await card_statement(self.db, card, day)
                amount = statement["amount_due"] if statement else 0.0
                # Saved transactions are already in the statement.
                amount -= sum(c for d, c, saved in changes if c > 0 and not saved and d <= day)
            else:
                amount = -balance - sum(c for d, c, _ in changes if d <= closing)
                amount = max(amount, 0) - sum(c for d, c, _ in changes if c > 0 and closing < d <= day)
            if amount >= 0.01:
                changes.append((day, amount, False))
                payments.append((day, item, round(amount, 2)))
        return payments

    @staticmethod
    def _build_buckets(
        by_day: dict,
        opening_balance: float,
        today: date,
        days: int,
        horizon_end: date,
    ):
        """Fold per-day net movement into a running balance.

        Windows of 31 days or fewer are bucketed daily; longer ones weekly, so
        a 12-month projection does not return 365 points.
        """
        granularity = "daily" if days <= 31 else "weekly"
        step = 1 if days <= 31 else 7

        buckets = []
        running = opening_balance
        lowest = {"balance": round(opening_balance, 2), "label": None, "in_days": 0}
        cursor = today
        while cursor <= horizon_end:
            b_end = min(cursor + timedelta(days=step - 1), horizon_end)
            inflow = 0.0
            outflow = 0.0
            d = cursor
            while d <= b_end:
                net = by_day.get(d, 0.0)
                if net > 0:
                    inflow += net
                else:
                    outflow += -net
                d += timedelta(days=1)
            running += inflow - outflow
            label = (
                cursor.isoformat()
                if granularity == "daily"
                else f"{cursor.strftime('%b %d')} - {b_end.strftime('%b %d')}"
            )
            buckets.append({
                "label": label,
                "start_date": cursor.isoformat(),
                "end_date": b_end.isoformat(),
                "inflow": round(inflow, 2),
                "outflow": round(outflow, 2),
                "net": round(inflow - outflow, 2),
                "closing_balance": round(running, 2),
            })
            if running < lowest["balance"]:
                lowest = {
                    "balance": round(running, 2),
                    "label": label,
                    "in_days": (b_end - today).days,
                }
            cursor = b_end + timedelta(days=1)

        return buckets, round(running, 2), lowest
