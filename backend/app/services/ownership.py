"""Checks that ids sent by a client belong to that client's user."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.category import Category


async def _require_owned(db: AsyncSession, model, label: str, user_id: str, record_id: str | None) -> None:
    result = await db.execute(
        select(model.id).where(
            model.id == record_id,
            model.user_id == user_id,
            model.deleted_at.is_(None),
        )
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found")


async def require_owned_account(db: AsyncSession, user_id: str, account_id: str | None) -> None:
    """Raise 404 unless `account_id` is a live account belonging to `user_id`."""
    await _require_owned(db, Account, "Account", user_id, account_id)


async def require_owned_category(
    db: AsyncSession, user_id: str, category_id: str | None, current: str | None = None
) -> None:
    """Raise 404 unless `category_id` is a live category belonging to `user_id`.

    None (uncategorized) is allowed. So is `current`, the value already stored:
    forms send it back unchanged, and it may have been deleted since.
    """
    if category_id is None or category_id == current:
        return
    await _require_owned(db, Category, "Category", user_id, category_id)
