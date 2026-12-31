"""Totals are always about one currency: amounts in different ones are never added together."""
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.user import User


async def accounts_in_one_currency(db: AsyncSession, user_id: str, preferred: str | None = None) -> tuple[str, list[Account], list[str]]:
    """The currency to show, every account in it, and the other currencies in use.

    That is the currency the user chose, or the one most of their accounts use
    when none of them is in the chosen one.
    """
    if preferred is None:
        settings = (await db.execute(select(User.settings).where(User.id == user_id))).scalar()
        preferred = (settings or {}).get("currency")
    accounts = list((await db.execute(
        select(Account).where(Account.user_id == user_id).order_by(Account.created_at)
    )).scalars().all())
    in_use = Counter(a.currency for a in accounts if is_open(a))
    currency = preferred
    if in_use and preferred not in in_use:
        currency = in_use.most_common(1)[0][0]
    # Archived and deleted accounts still have a past.
    return currency or "USD", [a for a in accounts if a.currency == currency], sorted(set(in_use) - {currency})


def is_open(account: Account) -> bool:
    return account.deleted_at is None and not account.is_archived
