"""Split transactions: one purchase counted under several categories.

A split purchase is still a single transaction, so balances and totals read it
as usual. Only its category is replaced, by shares that add up to its amount.
Anything that totals by category must go through `by_category`, summing
LINE_AMOUNT and grouping by LINE_CATEGORY.
"""
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import Select, and_, case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.transaction import Transaction
from app.models.transaction_split import TransactionSplit
from app.services.ownership import require_owned_category

# A split transaction gives one row per share; any other gives itself.
LINE_AMOUNT = func.coalesce(TransactionSplit.amount, Transaction.amount)
LINE_CATEGORY = case((TransactionSplit.id.is_not(None), TransactionSplit.category_id), else_=Transaction.category_id)


def by_category(query: Select) -> Select:
    return query.select_from(Transaction).outerjoin(TransactionSplit, TransactionSplit.transaction_id == Transaction.id)


def in_category(category):
    """Matches transactions that are wholly or partly in a category, given its id or a query for several."""
    same = (lambda column: column == category) if isinstance(category, str) else (lambda column: column.in_(category))
    return or_(
        same(Transaction.category_id),
        Transaction.id.in_(select(TransactionSplit.transaction_id).where(same(TransactionSplit.category_id))),
    )


def needs_category():
    """Matches income and spending nobody has put in a category yet."""
    return and_(Transaction.type != "transfer", Transaction.category_id.is_(None), Transaction.is_split.is_(False))


def check_shares(shares: list[tuple[str | None, float]], total) -> list[tuple[str | None, Decimal]]:
    """Shares rounded to cents, or a 422 when they don't make up the total."""
    cent = Decimal("0.01")
    rounded = [(category_id, Decimal(str(amount)).quantize(cent)) for category_id, amount in shares]
    if len(rounded) < 2:
        raise HTTPException(status_code=422, detail="A split needs at least two categories")
    if any(amount <= 0 for _, amount in rounded):
        raise HTTPException(status_code=422, detail="Each part of a split must be greater than 0")
    total = Decimal(str(total)).quantize(cent)
    if (added := sum(amount for _, amount in rounded)) != total:
        raise HTTPException(status_code=422, detail=f"The split adds up to {added}, but the amount is {total}")
    return rounded


async def owned_shares(db: AsyncSession, user_id: str, shares, total, known=()) -> list[tuple[str | None, Decimal]]:
    """The shares a client sent, checked. `known` categories are already stored and may since be deleted."""
    checked = check_shares([(s.category_id, s.amount) for s in shares], total)
    for category_id, _ in checked:
        if category_id not in known:
            await require_owned_category(db, user_id, category_id)
    return checked


async def replace_shares(db: AsyncSession, transaction_id: str, shares: list[tuple[str | None, Decimal]]) -> None:
    await db.execute(delete(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id))
    db.add_all(
        TransactionSplit(transaction_id=transaction_id, category_id=category_id, amount=amount, position=i)
        for i, (category_id, amount) in enumerate(shares)
    )


async def load_shares(db: AsyncSession, transaction_ids: list[str]) -> dict[str, list[dict]]:
    """Shares with their category's name, icon and color, by transaction id."""
    found: dict[str, list[dict]] = {}
    if not transaction_ids:
        return found
    rows = await db.execute(
        select(TransactionSplit, Category.name, Category.icon, Category.color)
        .outerjoin(Category, Category.id == TransactionSplit.category_id)
        .where(TransactionSplit.transaction_id.in_(transaction_ids))
        .order_by(TransactionSplit.position)
    )
    for split, name, icon, color in rows.all():
        found.setdefault(split.transaction_id, []).append({
            "category_id": split.category_id, "category_name": name, "category_icon": icon,
            "category_color": color, "amount": float(split.amount),
        })
    return found
