from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from datetime import date, datetime, time, timezone, timedelta
from decimal import Decimal
import calendar
from app.models.recurring import RecurringTransaction
from app.models.account import Account
from app.models.category import Category
from app.schemas.recurring import RecurringCreate, RecurringUpdate
from app.services.card_statement import card_statement, has_statement
from app.services.ledger import balance_effects
from app.services.ownership import require_owned_account, require_owned_category
from app.services.splits import owned_shares, replace_shares
from app.services.transaction_service import TransactionService
from app.services.updates import apply_changes
from fastapi import HTTPException, status
import logging

logger = logging.getLogger(__name__)

MONTH_BASED_FREQUENCIES = ("monthly", "quarterly", "yearly")



def _stored(shares: list[tuple[str | None, Decimal]]) -> list[dict]:
    return [{"category_id": category_id, "amount": str(amount)} for category_id, amount in shares]


class RecurringService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.alerts = []  # about payments that process_due had to pause

    async def create(self, user_id: str, data: RecurringCreate) -> dict:
        if data.type == "transfer":
            # Not income or spending, so it has no category or merchant.
            await TransactionService(self.db).require_transfer_accounts(user_id, data.account_id, data.to_account_id)
            if data.pays_amount_due:
                await self._require_statement(data.to_account_id)
            data = data.model_copy(update={"category_id": None, "merchant": None, "splits": None})
        else:
            await require_owned_account(self.db, user_id, data.account_id)
            data = data.model_copy(update={"to_account_id": None})
        shares = await owned_shares(self.db, user_id, data.splits, data.amount) if data.splits else []
        if not shares:
            await require_owned_category(self.db, user_id, data.category_id)
        kwargs = data.model_dump(exclude={"splits"})
        if shares:
            kwargs.update(category_id=None, splits=_stored(shares))
        kwargs.pop('type', None)
        recurring = RecurringTransaction(user_id=user_id, type=data.type, **kwargs)
        self.db.add(recurring)
        await self.db.flush()
        await self.db.refresh(recurring)
        return await self._enrich(recurring)

    async def get_all(self, user_id: str, active_only: bool = False) -> list[dict]:
        query = select(RecurringTransaction).options(
            joinedload(RecurringTransaction.account),
            joinedload(RecurringTransaction.category),
        ).where(RecurringTransaction.user_id == user_id, RecurringTransaction.deleted_at.is_(None))
        if active_only:
            query = query.where(RecurringTransaction.is_active == True)
        result = await self.db.execute(query.order_by(RecurringTransaction.next_date))
        items = list(result.unique().scalars().all())
        return [await self._enrich(i) for i in items]

    async def get_by_id(self, user_id: str, recurring_id: str) -> dict:
        result = await self.db.execute(
            select(RecurringTransaction).where(RecurringTransaction.id == recurring_id, RecurringTransaction.user_id == user_id, RecurringTransaction.deleted_at.is_(None))
        )
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="Recurring transaction not found")
        return await self._enrich(item)

    async def update(self, user_id: str, recurring_id: str, data: RecurringUpdate) -> dict:
        result = await self.db.execute(
            select(RecurringTransaction).options(
                joinedload(RecurringTransaction.account),
                joinedload(RecurringTransaction.category),
            ).where(RecurringTransaction.id == recurring_id, RecurringTransaction.user_id == user_id, RecurringTransaction.deleted_at.is_(None))
        )
        item = result.unique().scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="Recurring transaction not found")
        changes = data.model_dump(exclude_unset=True, exclude={"splits"})
        if item.type == "transfer":
            for field in ("category_id", "merchant"):
                changes.pop(field, None)
            accounts = (changes.get("account_id") or item.account_id, changes.get("to_account_id") or item.to_account_id)
            if accounts != (item.account_id, item.to_account_id):
                await TransactionService(self.db).require_transfer_accounts(user_id, *accounts)
            changes["to_account_id"] = accounts[1]
            pays_due = item.pays_amount_due if data.pays_amount_due is None else data.pays_amount_due
            if pays_due:
                changes["amount"] = 0
                if not item.pays_amount_due or accounts[1] != item.to_account_id:
                    await self._require_statement(accounts[1])
            elif not (data.amount or item.amount):
                raise HTTPException(status_code=422, detail="Enter an amount")
        else:
            changes.pop("to_account_id", None)
            changes.pop("pays_amount_due", None)
            if changes.get("account_id") and changes["account_id"] != item.account_id:
                await require_owned_account(self.db, user_id, changes["account_id"])
            if data.splits:
                known = {item.category_id, *(s["category_id"] for s in item.splits or [])}
                shares = await owned_shares(self.db, user_id, data.splits, data.amount or item.amount, known)
                changes.update(category_id=None, splits=_stored(shares))
            else:
                if "splits" in data.model_fields_set:
                    changes["splits"] = None
                elif item.splits and (
                    data.category_id or (data.amount is not None and round(Decimal(str(data.amount)), 2) != item.amount)
                ):
                    raise HTTPException(status_code=422, detail="This is split between categories. Change the split along with its amount or category.")
                await require_owned_category(self.db, user_id, data.category_id, current=item.category_id)
        apply_changes(item, changes)
        await self.db.flush()
        await self.db.refresh(item)
        return await self._enrich(item)

    async def delete(self, user_id: str, recurring_id: str) -> bool:
        result = await self.db.execute(
            select(RecurringTransaction).where(RecurringTransaction.id == recurring_id, RecurringTransaction.user_id == user_id, RecurringTransaction.deleted_at.is_(None))
        )
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="Recurring transaction not found")
        item.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await self.db.flush()
        return True

    async def process_due(self) -> list:
        """Post one occurrence of every due item and return the transactions.

        Each is dated the day it was due, not the day this ran. An item several
        occurrences behind catches up over successive runs. A card payment with
        nothing due is skipped until its next date.
        """
        today = date.today()
        result = await self.db.execute(
            select(RecurringTransaction).where(
                RecurringTransaction.is_active == True,
                RecurringTransaction.next_date <= today,
                RecurringTransaction.deleted_at.is_(None),
            ).order_by(RecurringTransaction.next_date).with_for_update(skip_locked=True)
        )
        items = list(result.scalars().all())
        # All at once and in id order, so this cannot deadlock with a user's transfer.
        account_rows = await self.db.execute(
            select(Account)
            .where(Account.id.in_({i for item in items for i in (item.account_id, item.to_account_id) if i}))
            .order_by(Account.id)
            .with_for_update()
        )
        all_accounts = {a.id: a for a in account_rows.scalars().all()}
        created = []
        split = []
        for item in items:
            from app.models.transaction import Transaction
            if problem := self._cannot_post(item, all_accounts):
                logger.warning("Pausing recurring %s: %s", item.id, problem)
                item.is_active = False
                from app.services.alert_service import AlertService
                alert = await AlertService(self.db).notice(
                    item.user_id, "recurring_failed", f"{item.description} was paused",
                    f"It couldn't be added because {problem}. Fix it on the Repeating page, then turn it back on.", "warning",
                )
                if alert:
                    self.alerts.append(alert)
                continue
            amount = item.amount
            if item.pays_amount_due:
                card_id = item.to_account_id
                if any(o.is_active and card_id in (o.account_id, o.to_account_id) and o.next_date < item.next_date for o in items):
                    continue  # older items on this card are still catching up, and change what is due
                await self.db.flush()
                statement = await card_statement(self.db, all_accounts[card_id], item.next_date)
                amount = Decimal(str(statement["amount_due"])) if statement else Decimal(0)
            due_on = item.next_date
            self._advance(item)
            if not amount:
                continue
            txn = Transaction(
                user_id=item.user_id,
                account_id=item.account_id,
                to_account_id=item.to_account_id,
                category_id=item.category_id,
                amount=amount,
                type=item.type,
                description=f"[Recurring] {item.description}",
                merchant=item.merchant,
                date=datetime.combine(due_on, time.min),
                is_recurring=True,
                recurring_id=item.id,
                is_split=bool(item.splits),
            )
            if item.splits:
                split.append((txn, [(s["category_id"], Decimal(s["amount"])) for s in item.splits]))
            self.db.add(txn)
            for account_id, change in balance_effects(txn).items():
                all_accounts[account_id].balance = Decimal(str(all_accounts[account_id].balance or 0)) + change
            created.append(txn)
        await self.db.flush()
        for txn, shares in split:
            await replace_shares(self.db, txn.id, shares)
        await self.db.flush()
        return created

    def _advance(self, item: RecurringTransaction) -> None:
        anchor_day = item.anchor_day or item.next_date.day
        item.next_date = self.calculate_next_date(item.next_date, item.frequency, item.interval_value, anchor_day)
        if item.frequency in MONTH_BASED_FREQUENCIES:
            # Assigning next_date reset this to the possibly shortened day.
            item.anchor_day = anchor_day
        if item.end_date and item.next_date > item.end_date:
            item.is_active = False

    async def _require_statement(self, card_id: str) -> None:
        card = await self.db.get(Account, card_id)
        if not has_statement(card):
            raise HTTPException(status_code=422, detail=f"{card.name} has no statement day. Set one on the Accounts page to pay its amount due.")

    @staticmethod
    def _cannot_post(item: RecurringTransaction, accounts: dict[str, Account]) -> str | None:
        """Why an item must not change any balance, if there is a reason."""
        used = [accounts.get(item.account_id)]
        if item.type == "transfer":
            used.append(accounts.get(item.to_account_id))
        if any(a is None or a.user_id != item.user_id or a.deleted_at for a in used):
            return "its account is missing"
        if len({a.currency for a in used}) > 1:
            return "its accounts no longer share a currency"
        if item.pays_amount_due and not has_statement(accounts[item.to_account_id]):
            return "its card has no statement day"
        return None

    def calculate_next_date(self, from_date: date, frequency: str, interval: int, anchor_day: int | None = None) -> date:
        """The occurrence after `from_date`.

        Month-based schedules land on `anchor_day` (default: from_date's day),
        or on the last day of months too short to have it.
        """
        if frequency == "daily":
            return from_date + timedelta(days=interval)
        elif frequency == "weekly":
            return from_date + timedelta(weeks=interval)
        elif frequency == "biweekly":
            return from_date + timedelta(weeks=2 * interval)
        elif frequency == "monthly":
            month = from_date.month - 1 + interval
            year = from_date.year + month // 12
            month = month % 12 + 1
            last_day = calendar.monthrange(year, month)[1]
            day = min(anchor_day or from_date.day, last_day)
            return date(year, month, day)
        elif frequency == "quarterly":
            return self.calculate_next_date(from_date, "monthly", 3 * interval, anchor_day)
        elif frequency == "yearly":
            return self.calculate_next_date(from_date, "monthly", 12 * interval, anchor_day)
        return from_date

    async def _enrich(self, item: RecurringTransaction) -> dict:
        account_name = ""
        category_name = None
        to_account = await self.db.get(Account, item.to_account_id) if item.to_account_id else None
        if item.account_id:
            acc = await self.db.get(Account, item.account_id)
            if acc:
                account_name = acc.name
        if item.category_id:
            cat = await self.db.get(Category, item.category_id)
            if cat:
                category_name = cat.name
        amount = item.amount
        if item.pays_amount_due:
            statement = await card_statement(self.db, to_account) if to_account else None
            amount = statement["amount_due"] if statement else 0
        splits = []
        for share in item.splits or []:
            cat = await self.db.get(Category, share["category_id"]) if share["category_id"] else None
            splits.append({
                "category_id": share["category_id"], "category_name": cat.name if cat else None,
                "category_icon": cat.icon if cat else None, "category_color": cat.color if cat else None,
                "amount": float(share["amount"]),
            })
        return {
            "id": item.id,
            "user_id": item.user_id,
            "account_id": item.account_id,
            "account_name": account_name,
            "to_account_id": item.to_account_id,
            "to_account_name": to_account.name if to_account else None,
            "category_id": item.category_id,
            "category_name": category_name,
            "splits": splits,
            "amount": float(amount),
            "pays_amount_due": item.pays_amount_due,
            "type": item.type,
            "description": item.description,
            "merchant": item.merchant,
            "frequency": item.frequency,
            "interval_value": item.interval_value,
            "next_date": item.next_date.isoformat() if item.next_date else None,
            "end_date": item.end_date.isoformat() if item.end_date else None,
            "is_active": item.is_active,
            "created_at": item.created_at.isoformat() if item.created_at else None,
            "updated_at": item.updated_at.isoformat() if item.updated_at else None,
        }
