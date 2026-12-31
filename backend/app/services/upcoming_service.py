"""What is coming up, and how low it takes the everyday money.

Home and Upcoming both use this, so they always show the same figures.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.bill import Bill
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction
from app.services.analysis_service import LIABILITY_ACCOUNT_TYPES, LIQUID_ACCOUNT_TYPES, AnalysisService, CashEvent, Plan
from app.services.card_statement import card_statement
from app.services.one_currency import accounts_in_one_currency, is_open


@dataclass
class Forecast:
    everyday: list[Account]  # the accounts it is about
    balance_now: float
    until: date
    events: list[CashEvent]  # by day, what is late counted today
    points: list[dict]  # the balance at the end of each day

    def lowest(self) -> dict:
        return min(self.points, key=lambda p: p["balance"])


class UpcomingService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.analysis = AnalysisService(db)

    async def get_upcoming(self, user_id: str, preferred: str | None, days: int, account_id: str | None = None) -> dict:
        today = date.today()
        until = today + timedelta(days=days)
        currency, accounts, others = await accounts_in_one_currency(self.db, user_id, preferred)
        plan = await self.analysis.load_plan(user_id, today, until)
        if account_id:
            account = next((a for a in plan.accounts if a.id == account_id), None)
            if account is None or account.type not in LIQUID_ACCOUNT_TYPES:
                raise HTTPException(status_code=404, detail="Account not found")
            currency, others = account.currency, []
            # A bill does not say which account pays it, so it belongs to none in particular.
            plan.bills = []
            forecast = await self.forecast(plan, [account], [], until)
        else:
            accounts = [a for a in accounts if is_open(a)]
            forecast = await self.forecast(plan, accounts, await self.cards_due(plan, accounts), until)

        result = {"currency": currency, "other_currencies": others, "account_names": [], "until": until}
        if forecast is None:
            # Without a cash account there is no balance to follow, but bills are still due.
            events = self._bill_events(plan)
            return {**result, "balance_now": None, "lowest": None, "points": [], "coming_in": 0,
                    "going_out": round(-sum(e.amount for e in events), 2), "items": self._items(plan, events, None)}
        return {
            **result,
            "account_names": [a.name for a in forecast.everyday],
            "balance_now": forecast.balance_now,
            "lowest": forecast.lowest(),
            "points": forecast.points,
            "coming_in": round(sum(e.amount for e in forecast.events if e.amount > 0), 2),
            "going_out": round(-sum(e.amount for e in forecast.events if e.amount < 0), 2),
            "items": self._items(plan, forecast.events, forecast.balance_now),
        }

    async def get_planned(self, user_id: str, start: date, end: date) -> list[dict]:
        """Everything unpaid or repeating between two days, whichever account it is for.

        Transactions saved with a future date are left out: they are in Transactions.
        """
        today = date.today()
        plan = await self.analysis.load_plan(user_id, today, max(end, today))
        events = [CashEvent(max(day, today), float(item.amount or 0) * (1 if item.type == "income" else -1),
                            item.description, item.type, item)
                  for day, item in plan.occurrences if not item.pays_amount_due]
        events += [CashEvent(max(day, today), -amount, item.description, "transfer", item)
                   for day, item, amount in await self.analysis.amount_due_payments(plan)]
        events += [CashEvent(b.due_date, -float(b.amount), b.name, "bill", b) for b in plan.bills_left()]
        events += [CashEvent(c["due_date"], -c["amount"], f"{c['name']} payment", "transfer", c)
                   for c in await self.cards_due(plan, [a for a in plan.accounts if not a.is_archived])]
        return self._items(plan, sorted((e for e in events if start <= e.day <= end), key=lambda e: e.day), None)

    async def cards_due(self, plan: Plan, accounts: list[Account]) -> list[dict]:
        """What each card's last statement still asks for, after the payments already planned."""
        due = []
        for card in accounts:
            statement = await card_statement(self.db, card)
            if not statement or statement["amount_due"] < 0.01:
                continue
            due_date = date.fromisoformat(statement["due_date"])
            payments = [item for day, item in plan.occurrences
                        if item.type == "transfer" and item.to_account_id == card.id and day <= max(due_date, plan.today)]
            if any(p.pays_amount_due for p in payments):
                continue
            # A payment already saved as a transaction is in the statement's own figure.
            left = round(statement["amount_due"] - sum(float(p.amount or 0) for p in payments), 2)
            if left >= 0.01:
                due.append({"account_id": card.id, "name": card.name, "amount": left, "due_date": due_date})
        return sorted(due, key=lambda c: c["due_date"])

    @staticmethod
    def _bill_events(plan: Plan) -> list[CashEvent]:
        """Late or not, these still have to be paid."""
        return [CashEvent(max(b.due_date, plan.today), -float(b.amount), b.name, "overdue" if b.due_date < plan.today else "bill", b)
                for b in plan.bills_left()]

    async def forecast(self, plan: Plan, accounts: list[Account], cards: list[dict], until: date) -> Forecast | None:
        """Follow the everyday money (checking, or any cash without it) day by day."""
        everyday = [a for a in accounts if a.type == "checking"] or [a for a in accounts if a.type in LIQUID_ACCOUNT_TYPES]
        if not everyday:
            return None
        cash = await self.analysis.cash_plan(plan, everyday + [a for a in accounts if a.type in LIABILITY_ACCOUNT_TYPES])
        events = [CashEvent(max(e.day, plan.today), e.amount, e.label, e.kind, e.item) for e in cash.events if e.kind != "bill"]
        events += self._bill_events(plan)
        events += [CashEvent(max(c["due_date"], plan.today), -c["amount"], f"{c['name']} payment", "transfer", c) for c in cards]
        # Money coming in first, so a balance shown within a day is never below that day's own.
        events = sorted((e for e in events if e.day <= until), key=lambda e: (e.day, e.amount < 0, e.kind != "overdue"))

        change = defaultdict(float)
        for e in events:
            change[e.day] += e.amount
        balance, points = cash.opening_balance, []
        for offset in range((until - plan.today).days + 1):
            day = plan.today + timedelta(days=offset)
            balance = round(balance + change[day], 2)
            points.append({"date": day, "balance": balance})
        return Forecast(everyday, round(cash.opening_balance, 2), until, events, points)

    @staticmethod
    def _items(plan: Plan, events: list[CashEvent], balance: float | None) -> list[dict]:
        accounts = {a.id: a for a in plan.accounts}
        items = []
        for e in events:
            if balance is not None:
                balance = round(balance + e.amount, 2)
            source = e.item
            item = {"date": e.day, "name": e.label, "amount": round(e.amount, 2), "kind": e.kind, "balance": balance}
            if isinstance(source, dict):
                account = accounts.get(source["account_id"])
                item.update(kind="card", date=source["due_date"], card_id=source["account_id"], currency=account and account.currency)
            elif isinstance(source, Bill):
                item.update(kind="bill", date=source.due_date, bill_id=source.id)
            else:
                account, target = accounts.get(source.account_id), accounts.get(source.to_account_id)
                item.update(account_name=account and account.name, to_account_id=source.to_account_id,
                            to_account_name=target and target.name, currency=account and account.currency)
                if isinstance(source, RecurringTransaction):
                    item.update(recurring_id=source.id, frequency=source.frequency, interval_value=source.interval_value or 1,
                                pays_amount_due=bool(source.pays_amount_due))
                elif isinstance(source, Transaction):
                    item["transaction_id"] = source.id
            items.append(item)
        return items
