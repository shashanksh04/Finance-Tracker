"""What a credit card's latest statement asks for, worked out from its transactions.

Nothing is saved when a statement closes: the balance on the closing day is the
current balance with everything dated after it taken back out. So a purchase
entered late still lands on the right statement. Figures typed in from the
bank's own statement replace the calculated ones until the next one closes.
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.transaction import Transaction
from app.services.ledger import balance_effects

ZERO = Decimal("0")
CENT = Decimal("0.01")


def last_closing_date(statement_day: int, today: date) -> date:
    """The latest closing day that is over. Short months close on their last day."""
    def in_month(year: int, month: int) -> date:
        return date(year, month, min(statement_day, monthrange(year, month)[1]))

    closing = in_month(today.year, today.month)
    if closing < today:
        return closing
    before = today.replace(day=1) - timedelta(days=1)
    return in_month(before.year, before.month)


def has_statement(account: Account) -> bool:
    return account.type == "credit" and bool(account.statement_day)


async def card_statement(db: AsyncSession, account: Account, today: Optional[date] = None) -> Optional[dict]:
    if not has_statement(account):
        return None
    closing = last_closing_date(account.statement_day, today or date.today())
    entered = account.statement_date == closing
    due_date = (account.statement_due_date if entered else None) or closing + timedelta(days=account.due_days)
    if not entered and account.created_at and account.created_at.date() > due_date:
        return None  # already over when the card was added here, so nothing is known about it

    rows = (await db.execute(
        select(Transaction.type, Transaction.amount, Transaction.account_id, Transaction.to_account_id).where(
            or_(Transaction.account_id == account.id, Transaction.to_account_id == account.id),
            Transaction.deleted_at.is_(None),
            Transaction.date >= datetime.combine(closing + timedelta(days=1), time()),
        )
    )).all()
    since = [balance_effects(row).get(account.id, ZERO) for row in rows]
    paid = sum((e for e in since if e > 0), ZERO)

    balance = account.statement_balance if entered else None
    if balance is None:
        balance = max(ZERO, sum(since, ZERO) - Decimal(str(account.balance or 0)))
    minimum = account.statement_min_payment if entered else None
    if minimum is None:
        minimum = (balance * account.min_payment_percent / 100).quantize(CENT)
    minimum = min(minimum, balance)
    return {
        "date": closing.isoformat(),
        "due_date": due_date.isoformat(),
        "balance": float(balance),
        "min_payment": float(minimum),
        "paid": float(paid),
        "amount_due": float(max(ZERO, balance - paid)),
        "min_due": float(max(ZERO, minimum - paid)),
        "is_entered": entered,
    }
