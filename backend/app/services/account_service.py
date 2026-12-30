from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, func, or_, select
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.models.account import Account
from app.models.transaction import Transaction
from app.schemas.account import AccountCreate, AccountUpdate, StatementUpdate
from app.services.card_statement import card_statement
from app.services.updates import apply_changes
from fastapi import HTTPException, status


def _to_cents(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


class AccountService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, user_id: str, data: AccountCreate) -> Account:
        account = Account(user_id=user_id, **data.model_dump())
        self.db.add(account)
        await self.db.flush()
        await self.db.refresh(account)
        return (await self._enrich_batch([account]))[0]

    async def get_all(self, user_id: str, include_archived: bool = False, page: int = 0, page_size: int = 0) -> list[Account] | dict:
        query = select(Account).where(Account.user_id == user_id, Account.deleted_at.is_(None))
        if not include_archived:
            query = query.where(Account.is_archived == False)
        query = query.order_by(Account.created_at)
        total = None
        if page > 0 and page_size > 0:
            count_query = select(func.count()).select_from(query.subquery())
            total = (await self.db.execute(count_query)).scalar() or 0
            query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        accounts = list(result.scalars().all())
        enriched = await self._enrich_batch(accounts)
        if page > 0 and page_size > 0:
            return {
                "items": enriched,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": max(1, (total + page_size - 1) // page_size) if total else 1,
            }
        return {
            "items": enriched,
            "total": total if total is not None else len(enriched),
            "page": 1,
            "page_size": len(enriched) if enriched else 1,
            "total_pages": 1,
        }

    async def get_by_id(self, user_id: str, account_id: str) -> Account:
        result = await self.db.execute(
            select(Account).where(Account.id == account_id, Account.user_id == user_id, Account.deleted_at.is_(None))
        )
        account = result.scalar_one_or_none()
        if not account:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
        enriched = await self._enrich_batch([account])
        return enriched[0]

    async def update(self, user_id: str, account_id: str, data: AccountUpdate) -> Account:
        account = await self.db.execute(
            select(Account).where(Account.id == account_id, Account.user_id == user_id, Account.deleted_at.is_(None)).with_for_update()
        )
        account = account.scalar_one_or_none()
        if not account:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
        changes = data.model_dump(exclude_unset=True)
        new_balance = changes.pop("balance", None)
        expected = changes.pop("expected_balance", None)
        if new_balance is not None:
            if expected is None:
                raise HTTPException(status_code=422, detail="expected_balance is required to change the balance")
            if _to_cents(expected) != _to_cents(account.balance):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The balance changed since you opened this account. Check the new balance and try again.",
                )
            account.balance = _to_cents(new_balance)
        apply_changes(account, changes)
        await self.db.flush()
        await self.db.refresh(account)
        enriched = await self._enrich_batch([account])
        return enriched[0]

    async def update_statement(self, user_id: str, account_id: str, data: StatementUpdate) -> Account:
        account = await self.get_by_id(user_id, account_id)
        if account.statement is None:
            raise HTTPException(status_code=422, detail="This account has no statement yet")
        if account.statement["date"] != data.statement_date.isoformat():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A newer statement has closed since you opened this one. Check it and try again.",
            )
        if data.due_date and not timedelta(0) <= data.due_date - data.statement_date <= timedelta(days=60):
            raise HTTPException(status_code=422, detail="The due date must be within 60 days after the statement closes")
        figures = (data.balance, data.min_payment, data.due_date)
        account.statement_date = data.statement_date if any(f is not None for f in figures) else None
        account.statement_balance, account.statement_min_payment, account.statement_due_date = figures
        await self.db.flush()
        await self.db.refresh(account)
        return (await self._enrich_batch([account]))[0]

    async def delete(self, user_id: str, account_id: str) -> bool:
        account = await self.db.execute(
            select(Account).where(Account.id == account_id, Account.user_id == user_id, Account.deleted_at.is_(None))
        )
        account = account.scalar_one_or_none()
        if not account:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
        from app.models.transaction import Transaction
        from app.models.recurring import RecurringTransaction
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        # A transfer stays while its other account does: that account's balance
        # still includes the money, so its history must too.
        live = select(Account.id).where(
            Account.user_id == user_id, Account.id != account_id, Account.deleted_at.is_(None)
        )
        other_side_live = and_(
            Transaction.to_account_id.is_not(None),
            or_(Transaction.account_id.in_(live), Transaction.to_account_id.in_(live)),
        )
        await self.db.execute(
            Transaction.__table__.update().where(
                or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id),
                ~other_side_live,
                Transaction.deleted_at.is_(None),
            ).values(deleted_at=now, updated_at=now)
        )
        await self.db.execute(
            RecurringTransaction.__table__.update().where(
                or_(RecurringTransaction.account_id == account_id, RecurringTransaction.to_account_id == account_id),
                RecurringTransaction.deleted_at.is_(None),
            ).values(deleted_at=now, updated_at=now)
        )
        account.deleted_at = now
        await self.db.flush()
        from app.ws.events import notify_dashboard_updated, notify_alerts_updated
        await notify_dashboard_updated(user_id)
        await notify_alerts_updated(user_id)
        return True

    async def get_summary(self, user_id: str, account_id: str) -> dict:
        result = await self.db.execute(
            select(Account).where(Account.id == account_id, Account.user_id == user_id)
        )
        account = result.scalar_one_or_none()
        if not account:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
        income_result = await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0))
            .where(Transaction.account_id == account_id, Transaction.type == "income", Transaction.deleted_at.is_(None))
        )
        expense_result = await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0))
            .where(Transaction.account_id == account_id, Transaction.type == "expense", Transaction.deleted_at.is_(None))
        )
        count_result = await self.db.execute(
            select(func.count(Transaction.id))
            .where(or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id), Transaction.deleted_at.is_(None))
        )
        total_income = income_result.scalar() or 0
        total_expenses = expense_result.scalar() or 0
        transaction_count = count_result.scalar() or 0
        balance = float(account.balance or 0)
        return {
            **{c.name: getattr(account, c.name) for c in account.__table__.columns},
            "balance": round(balance, 2),
            "total_income": float(total_income),
            "total_expenses": float(total_expenses),
            "transaction_count": transaction_count,
            "statement": await card_statement(self.db, account),
        }

    async def _enrich_batch(self, accounts: list[Account]) -> list[Account]:
        # IMPORTANT: never mutate the persistent `balance` column here.
        # `balance` is a maintained running total (see transaction_service),
        # so only add the statement, which is not a stored column.
        for account in accounts:
            account.statement = await card_statement(self.db, account)
        return accounts
