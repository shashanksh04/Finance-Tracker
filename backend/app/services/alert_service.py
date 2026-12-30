from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.account import Account
from app.models.alert import Alert, AlertPreference
from app.models.bill import Bill
from app.models.goal import Goal
from app.schemas.alert import AlertCreate
from app.services.budget_service import BudgetService, budget_window
from app.services.card_statement import card_statement
from app.services.ownership import require_owned_category
from datetime import date, timedelta
from app.core.currency import CURRENCY_SYMBOLS

ALERT_TYPES = [
    "spending_limit", "budget_exceeded", "goal_milestone", "unusual_spending", "bill_due", "card_due",
    "account_low", "recurring_failed", "monthly_summary",
]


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

    async def dismiss(self, user_id: str, alert_id: str) -> Alert:
        result = await self.db.execute(
            select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id, Alert.deleted_at.is_(None))
        )
        alert = result.scalar_one_or_none()
        if alert:
            alert.is_dismissed = True
            await self.db.flush()
        return alert

    async def get_preferences(self, user_id: str) -> list[AlertPreference]:
        result = await self.db.execute(
            select(AlertPreference).where(AlertPreference.user_id == user_id, AlertPreference.deleted_at.is_(None))
        )
        prefs = list(result.scalars().all())
        # Also fills in types added since the user's preferences were first saved.
        have = {p.alert_type for p in prefs}
        missing = [AlertPreference(user_id=user_id, alert_type=t) for t in ALERT_TYPES if t not in have]
        if missing:
            self.db.add_all(missing)
            await self.db.flush()
        return prefs + missing

    async def update_preference(self, user_id: str, alert_type: str, enabled: bool, threshold: float = None) -> AlertPreference:
        result = await self.db.execute(
            select(AlertPreference).where(AlertPreference.user_id == user_id, AlertPreference.alert_type == alert_type, AlertPreference.deleted_at.is_(None))
        )
        pref = result.scalar_one_or_none()
        if not pref:
            pref = AlertPreference(user_id=user_id, alert_type=alert_type)
            self.db.add(pref)
        pref.enabled = enabled
        if threshold is not None:
            pref.threshold = threshold
        await self.db.flush()
        return pref

    async def _already_active(self, user_id: str, atype: str, category_id: str = None, title: str = None, since: date = None) -> bool:
        q = select(Alert.id).where(
            Alert.user_id == user_id,
            Alert.type == atype,
            # Dismissed ones count too: dismissing must not bring the alert straight back.
            Alert.deleted_at.is_(None),
        )
        if category_id:
            q = q.where(Alert.category_id == category_id)
        elif title:
            q = q.where(Alert.title == title)
        else:
            q = q.where(Alert.category_id.is_(None))
        if since:
            q = q.where(Alert.created_at >= since)
        # Several matching alerts can exist, so only ask whether there is one.
        result = await self.db.execute(q.limit(1))
        return result.scalar_one_or_none() is not None

    async def generate_alerts(self, user_id: str) -> list[Alert]:
        alerts = []
        today = date.today()

        # Budget exceeded alerts
        for budget in await BudgetService(self.db).get_active_with_spending(user_id):
            if budget["percentage"] <= 90:
                continue
            # An alert left over from an earlier period must not silence this one.
            period_start, _ = budget_window(budget["period"], today)
            if await self._already_active(user_id, "budget_exceeded", category_id=budget["category_id"], since=period_start):
                continue
            alerts.append(Alert(
                user_id=user_id, type="budget_exceeded",
                title="Budget Nearly Exceeded",
                message=f"You've used {round(budget['percentage'])}% of your {budget['category_name'] or 'overall'} budget",
                severity="warning", category_id=budget["category_id"], related_amount=budget["spent"]
            ))

        from app.models.user import User
        user_result = await self.db.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        currency = (user.settings or {}).get("currency", "USD") if user else "USD"
        sym = CURRENCY_SYMBOLS.get(currency, "$")

        # Bill due alerts
        bill_result = await self.db.execute(
            select(Bill).where(Bill.user_id == user_id, Bill.is_paid == False, Bill.deleted_at.is_(None), Bill.due_date <= today + timedelta(days=7))
        )
        for bill in bill_result.scalars().all():
            severity = "critical" if bill.due_date <= today else "warning"
            title = f"Bill Due: {bill.name}"
            if not await self._already_active(user_id, "bill_due", title=title, since=bill.due_date - timedelta(days=7)):
                alerts.append(Alert(
                    user_id=user_id, type="bill_due",
                    title=title,
                    message=f"{bill.name} of {sym}{float(bill.amount):.2f} is due on {bill.due_date}",
                    severity=severity, related_amount=float(bill.amount)
                ))

        # Card payment alerts
        cards = await self.db.execute(select(Account).where(
            Account.user_id == user_id, Account.type == "credit", Account.statement_day.is_not(None),
            Account.is_archived == False, Account.deleted_at.is_(None),
        ))
        for card in cards.scalars().all():
            statement = await card_statement(self.db, card, today)
            if not statement or statement["amount_due"] <= 0:
                continue
            due = date.fromisoformat(statement["due_date"])
            title = f"Card Payment Due: {card.name}"
            if due > today + timedelta(days=7) or await self._already_active(user_id, "card_due", title=title, since=due - timedelta(days=7)):
                continue
            card_sym = CURRENCY_SYMBOLS.get(card.currency, f"{card.currency} ")
            minimum = f" (minimum {card_sym}{statement['min_due']:.2f})" if statement["min_due"] else ""
            alerts.append(Alert(
                user_id=user_id, type="card_due", title=title,
                message=f"{card_sym}{statement['amount_due']:.2f}{minimum} {'was' if due < today else 'is'} due on {due}",
                severity="critical" if due <= today else "warning", related_amount=statement["amount_due"],
            ))

        # Goal milestone alerts
        goal_result = await self.db.execute(
            select(Goal).where(Goal.user_id == user_id, Goal.status == "active", Goal.deleted_at.is_(None))
        )
        for goal in goal_result.scalars().all():
            if float(goal.target_amount) > 0:
                pct = float(goal.current_amount) / float(goal.target_amount) * 100
                if pct >= 100:
                    title = f"Goal Completed: {goal.name}"
                    if not await self._already_active(user_id, "goal_milestone", title=title):
                        alerts.append(Alert(
                            user_id=user_id, type="goal_milestone",
                            title=title,
                            message=f"You've reached your goal: {goal.name}",
                            severity="info"
                        ))

        disabled = set((await self.db.execute(
            select(AlertPreference.alert_type).where(
                AlertPreference.user_id == user_id,
                AlertPreference.enabled == False,
                AlertPreference.deleted_at.is_(None),
            )
        )).scalars())
        alerts = [a for a in alerts if a.type not in disabled]

        # Add to DB
        for alert in alerts:
            self.db.add(alert)
        await self.db.flush()
        return alerts
