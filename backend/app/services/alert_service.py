from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.models.account import Account
from app.models.alert import Alert, AlertPreference
from app.models.bill import Bill
from app.models.goal import Goal
from app.models.transaction import Transaction
from app.schemas.alert import AlertCreate
from app.services.budget_service import BudgetService, budget_window
from app.services.card_statement import card_statement
from app.services.ownership import require_owned_category
from app.services.one_currency import accounts_in_one_currency, is_open
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
from fastapi import HTTPException
from app.core.currency import CURRENCY_SYMBOLS

ALERT_TYPES = [
    "bill_due", "card_due", "account_low", "budget_exceeded", "unusual_spending", "goal_milestone",
    "recurring_failed", "monthly_summary",
]
# The balance a checking account counts as low under, until the user picks their own.
LOW_BALANCE = {"INR": 5000, "JPY": 10000, "CNY": 700}
# A purchase stands out when it is this many times the usual one in its category.
UNUSUAL_TIMES = 3
UNUSUAL_MIN_HISTORY = 5


def _day(day: date) -> str:
    return f"{day:%a, %b} {day.day}"


def _amount(amount, currency: str) -> str:
    return f"{'-' if amount < 0 else ''}{CURRENCY_SYMBOLS.get(currency, f'{currency} ')}{abs(float(amount)):,.2f}"


class AlertService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_alert(self, user_id: str, data: AlertCreate) -> Alert:
        await require_owned_category(self.db, user_id, data.category_id)
        alert = Alert(user_id=user_id, **data.model_dump())
        self.db.add(alert)
        await self.db.flush()
        return alert

    async def get_alerts(self, user_id: str, unread_only: bool = False, limit: int = 50) -> list[Alert]:
        query = select(Alert).where(Alert.user_id == user_id, Alert.is_dismissed == False, Alert.deleted_at.is_(None))
        if unread_only:
            query = query.where(Alert.is_read == False)
        query = query.order_by(Alert.created_at.desc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def mark_read(self, user_id: str, alert_id: str) -> Alert:
        result = await self.db.execute(
            select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id, Alert.deleted_at.is_(None))
        )
        alert = result.scalar_one_or_none()
        if alert:
            alert.is_read = True
            await self.db.flush()
        return alert

    async def mark_all_read(self, user_id: str) -> int:
        result = await self.db.execute(
            update(Alert).where(Alert.user_id == user_id, Alert.is_read == False, Alert.deleted_at.is_(None)).values(is_read=True)
        )
        return result.rowcount

    async def dismiss(self, user_id: str, alert_id: str) -> Alert:
        result = await self.db.execute(
            select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id, Alert.deleted_at.is_(None))
        )
        alert = result.scalar_one_or_none()
        if alert:
            alert.is_dismissed = True
            await self.db.flush()
        return alert

    async def _saved_preferences(self, user_id: str) -> list[AlertPreference]:
        """Switched-off ones first. Older versions could save the same type twice."""
        result = await self.db.execute(
            select(AlertPreference).where(AlertPreference.user_id == user_id, AlertPreference.deleted_at.is_(None))
            .order_by(AlertPreference.enabled, AlertPreference.created_at)
        )
        return list(result.scalars().all())

    async def get_preferences(self, user_id: str) -> list[AlertPreference]:
        """One for every type. Types the user never changed are on, and not saved."""
        saved: dict[str, AlertPreference] = {}
        for pref in await self._saved_preferences(user_id):
            saved.setdefault(pref.alert_type, pref)
        return [saved.get(t) or AlertPreference(id=t, user_id=user_id, alert_type=t, enabled=True) for t in ALERT_TYPES]

    @staticmethod
    def low_balance(currency: str) -> float:
        return LOW_BALANCE.get(currency, 100)

    async def update_preference(self, user_id: str, alert_type: str, enabled: bool, threshold: float = None) -> AlertPreference:
        if alert_type not in ALERT_TYPES:
            raise HTTPException(status_code=404, detail="There is no such alert")
        prefs = [p for p in await self._saved_preferences(user_id) if p.alert_type == alert_type]
        if not prefs:
            prefs = [AlertPreference(user_id=user_id, alert_type=alert_type)]
            self.db.add(prefs[0])
        for pref in prefs:
            pref.enabled = enabled
            if threshold is not None:
                pref.threshold = threshold
        await self.db.flush()
        return prefs[0]

    async def _already_active(self, user_id: str, atype: str, title: str, since: date = None) -> bool:
        q = select(Alert.id).where(
            Alert.user_id == user_id,
            Alert.type == atype,
            Alert.title == title,
            # Dismissed ones count too: dismissing must not bring the alert straight back.
            Alert.deleted_at.is_(None),
        )
        if since:
            q = q.where(Alert.created_at >= since)
        # Several matching alerts can exist, so only ask whether there is one.
        result = await self.db.execute(q.limit(1))
        return result.scalar_one_or_none() is not None

    async def _switched_off(self, user_id: str) -> set[str]:
        return set((await self.db.execute(
            select(AlertPreference.alert_type).where(
                AlertPreference.user_id == user_id,
                AlertPreference.enabled == False,
                AlertPreference.deleted_at.is_(None),
            )
        )).scalars())

    async def notice(self, user_id: str, atype: str, title: str, message: str, severity: str = "info") -> Alert | None:
        """Add one alert, unless the user switched that kind off."""
        if atype in await self._switched_off(user_id):
            return None
        alert = Alert(user_id=user_id, type=atype, title=title, message=message, severity=severity)
        self.db.add(alert)
        await self.db.flush()
        return alert

    async def generate_alerts(self, user_id: str) -> list[Alert]:
        today = date.today()
        off = await self._switched_off(user_id)
        currency, accounts, _ = await accounts_in_one_currency(self.db, user_id)
        sources = {
            "budget_exceeded": lambda: self._budgets(user_id, currency, today),
            "bill_due": lambda: self._bills(user_id, currency, today),
            "card_due": lambda: self._cards(user_id, today),
            "goal_milestone": lambda: self._goals(user_id),
            "account_low": lambda: self._low_balances(user_id, today),
            "unusual_spending": lambda: self._unusual(user_id, currency, [a.id for a in accounts], today),
            "monthly_summary": lambda: self._last_month(user_id, currency, today),
        }
        alerts = []
        for atype, find in sources.items():
            if atype in off:
                continue
            seen = set()
            for since, title, details in await find():
                if title in seen or await self._already_active(user_id, atype, title, since):
                    continue
                seen.add(title)
                alerts.append(Alert(user_id=user_id, type=atype, title=title, **details))
        self.db.add_all(alerts)
        await self.db.flush()
        return alerts

    # Each of these returns (since, title, details): no alert is made when one with
    # the same title was already created since then.

    async def _budgets(self, user_id: str, currency: str, today: date) -> list[tuple]:
        found = []
        for budget in await BudgetService(self.db).get_active_with_spending(user_id):
            if budget["percentage"] <= 90:
                continue
            name = budget["category_name"] or "All spending"
            limit, over = _amount(budget["available"], currency), budget["percentage"] > 100
            # An alert left over from an earlier period must not silence this one.
            found.append((budget_window(budget["period"], today)[0], f"{name} is over budget" if over else f"{name} budget is nearly used", {
                "message": f"You've spent {_amount(budget['spent'], currency)} of {limit}." if over else f"You've used {int(budget['percentage'])}% of {limit}.",
                "severity": "critical" if over else "warning", "category_id": budget["category_id"], "related_amount": budget["spent"],
            }))
        return found

    async def _bills(self, user_id: str, currency: str, today: date) -> list[tuple]:
        bills = await self.db.execute(
            select(Bill).where(Bill.user_id == user_id, Bill.is_paid == False, Bill.deleted_at.is_(None), Bill.due_date <= today + timedelta(days=7))
        )
        found = []
        for bill in bills.scalars().all():
            late = bill.due_date < today
            found.append((bill.due_date - timedelta(days=7), f"{bill.name} is {'overdue' if late else 'due'}", {
                "message": f"{_amount(bill.amount, currency)} {'was due' if late else 'is due'} {_day(bill.due_date)}.",
                "severity": "critical" if bill.due_date <= today else "warning", "related_amount": float(bill.amount),
            }))
        return found

    async def _cards(self, user_id: str, today: date) -> list[tuple]:
        cards = await self.db.execute(select(Account).where(
            Account.user_id == user_id, Account.type == "credit", Account.statement_day.is_not(None),
            Account.is_archived == False, Account.deleted_at.is_(None),
        ))
        found = []
        for card in cards.scalars().all():
            statement = await card_statement(self.db, card, today)
            if not statement or statement["amount_due"] <= 0:
                continue
            due = date.fromisoformat(statement["due_date"])
            if due > today + timedelta(days=7):
                continue
            minimum = f", at least {_amount(statement['min_due'], card.currency)}," if statement["min_due"] else ""
            late = due < today
            found.append((due - timedelta(days=7), f"{card.name} payment is {'overdue' if late else 'due'}", {
                "message": f"{_amount(statement['amount_due'], card.currency)}{minimum} {'was' if late else 'is'} due {_day(due)}.",
                "severity": "critical" if due <= today else "warning", "related_amount": statement["amount_due"],
            }))
        return found

    async def _goals(self, user_id: str) -> list[tuple]:
        goals = await self.db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active", Goal.deleted_at.is_(None)))
        return [
            (None, f"Goal reached: {goal.name}", {"message": "You've saved the full amount.", "severity": "info"})
            for goal in goals.scalars().all() if 0 < float(goal.target_amount) <= float(goal.current_amount)
        ]

    async def _low_balances(self, user_id: str, today: date) -> list[tuple]:
        """Checking accounts only: savings and cash are often meant to sit near zero."""
        limit = (await self.db.execute(select(AlertPreference.threshold).where(
            AlertPreference.user_id == user_id, AlertPreference.alert_type == "account_low", AlertPreference.deleted_at.is_(None),
        ).limit(1))).scalar()
        accounts = await self.db.execute(select(Account).where(
            Account.user_id == user_id, Account.type == "checking", Account.is_archived == False, Account.deleted_at.is_(None),
        ))
        return [
            (today - timedelta(days=14), f"{a.name} is running low", {
                "message": f"It has {_amount(a.balance, a.currency)} left.", "severity": "critical" if a.balance < 0 else "warning", "related_amount": float(a.balance),
            })
            for a in accounts.scalars().all()
            if float(a.balance or 0) < float(limit if limit is not None else self.low_balance(a.currency))
        ]

    async def _unusual(self, user_id: str, currency: str, account_ids: list[str], today: date) -> list[tuple]:
        """Purchases from the last few days that are far above the usual one in their category."""
        rows = (await self.db.execute(
            select(Transaction).where(
                Transaction.user_id == user_id, Transaction.type == "expense", Transaction.deleted_at.is_(None),
                Transaction.recurring_id.is_(None), Transaction.bill_id.is_(None), Transaction.category_id.is_not(None),
                Transaction.account_id.in_(account_ids), Transaction.date >= today - timedelta(days=120), Transaction.date < today + timedelta(days=1),
            )
        )).scalars().all()
        recent_from = today - timedelta(days=3)
        usual = defaultdict(list)
        for t in rows:
            if t.date.date() < recent_from:
                usual[t.category_id].append(float(t.amount))
        found = []
        for t in rows:
            past = usual[t.category_id]
            if t.date.date() < recent_from or len(past) < UNUSUAL_MIN_HISTORY or float(t.amount) < UNUSUAL_TIMES * median(past):
                continue
            name = (t.merchant or t.description or "").strip() or "A purchase"
            found.append((recent_from, f"{name}: {_amount(t.amount, currency)}"[:200], {
                "message": f"That's more than you usually spend at once in this category. {_amount(median(past), currency)} is typical.",
                "severity": "info", "category_id": t.category_id, "related_amount": float(t.amount),
            }))
        return found

    async def _last_month(self, user_id: str, currency: str, today: date) -> list[tuple]:
        if today.day > 7:
            return []
        from app.services.insights_service import InsightsService
        start = today.replace(day=1)
        last = start - timedelta(days=1)
        month = (await InsightsService(self.db).get_insights(user_id, None, "monthly", last))["bars"][-1]
        if not month["money_in"] and not month["money_out"]:
            return []
        kept = month["money_in"] - month["money_out"]
        return [(start, f"Your {last:%B} summary", {
            "message": f"{_amount(month['money_in'], currency)} came in and {_amount(month['money_out'], currency)} went out. "
                       + (f"You kept {_amount(kept, currency)}." if kept >= 0 else f"You spent {_amount(-kept, currency)} more than came in."),
            "severity": "info",
        })]
