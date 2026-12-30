from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Boolean, Date, DateTime, Float, Integer, Numeric, String, func, or_, select, update
from fastapi import HTTPException
from app.models.account import Account
from app.models.category import Category
from app.models.category_rule import CategoryRule
from app.models.transaction import Transaction
from app.models.budget import Budget
from app.models.recurring import RecurringTransaction
from app.models.goal import Goal
from app.models.alert import Alert, AlertPreference
from app.models.bill import Bill
from app.models.memory import FinancialMemory
from app.services.ledger import balance_effects
from app.services.splits import replace_shares

SYNC_TABLES = [
    "accounts",
    "categories",
    "category_rules",
    "transactions",
    "budgets",
    "recurring_transactions",
    "goals",
    "alerts",
    "alert_preferences",
    "bills",
    "financial_memories",
]

MODEL_MAP = {
    "accounts": Account,
    "categories": Category,
    "category_rules": CategoryRule,
    "transactions": Transaction,
    "budgets": Budget,
    "recurring_transactions": RecurringTransaction,
    "goals": Goal,
    "alerts": Alert,
    "alert_preferences": AlertPreference,
    "bills": Bill,
    "financial_memories": FinancialMemory,
}

EPOCH = datetime(1970, 1, 1)


EXCLUDED_COLUMNS = {"embedding_vector"}

SYNC_WRITABLE_FIELDS: dict[str, set[str]] = {
    "accounts": {"name", "type", "icon", "color", "currency", "is_archived"},
    "categories": {"name", "icon", "color", "type", "parent_id", "sort_order"},
    "category_rules": {"category_id", "contains_keyword", "merchant_name", "min_amount", "max_amount", "priority", "is_active"},
    "transactions": {"account_id", "to_account_id", "category_id", "amount", "type", "description", "merchant", "date", "is_recurring", "recurring_id", "bill_id", "notes", "tags", "parent_split_id"},
    "budgets": {"category_id", "amount", "period", "start_date", "end_date", "is_active", "rollover"},
    "recurring_transactions": {"account_id", "to_account_id", "category_id", "amount", "type", "description", "merchant", "frequency", "interval_value", "next_date", "end_date", "is_active"},
    "goals": {"name", "target_amount", "current_amount", "deadline", "category_id", "icon", "color", "status", "monthly_contribution", "notes"},
    "alerts": {"type", "title", "message", "severity", "category_id", "related_amount", "is_read", "is_dismissed"},
    "alert_preferences": {"alert_type", "enabled", "threshold"},
    "bills": {"name", "amount", "due_date", "is_paid", "paid_date", "category_id", "recurring_id", "notes"},
    "financial_memories": {"key", "value", "context", "embedding", "memory_type", "importance"},
}

# Client-writable columns that point at another of the user's records.
REFERENCES = {
    "account_id": (Account, "Account"),
    "to_account_id": (Account, "Account"),
    "category_id": (Category, "Category"),
    "parent_id": (Category, "Parent category"),
    "recurring_id": (RecurringTransaction, "Recurring transaction"),
    "bill_id": (Bill, "Bill"),
    "parent_split_id": (Transaction, "Parent transaction"),
}

# Text columns where any other value breaks the calculations that use them.
ALLOWED_VALUES = {
    ("categories", "type"): ("income", "expense"),
    ("budgets", "period"): ("weekly", "monthly", "quarterly", "yearly"),
    ("recurring_transactions", "type"): ("income", "expense", "transfer"),
    ("recurring_transactions", "frequency"): ("daily", "weekly", "biweekly", "monthly", "quarterly", "yearly"),
}

PROTECTED_FIELDS = {"user_id", "created_at", "updated_at", "deleted_at", "embedding_vector", "balance"}

def _model_to_dict(obj: Any) -> dict:
    d = {}
    for col in obj.__table__.columns:
        if col.name in EXCLUDED_COLUMNS:
            continue
        val = getattr(obj, col.name)
        if isinstance(val, datetime):
            val = val.isoformat()
        d[col.name] = val
    return d


def _parse_timestamp(ts: Optional[str]) -> datetime:
    if not ts:
        return EPOCH
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        # DB stores naive timestamps; strip tzinfo so Python comparisons stay
        # naive-vs-naive (avoiding "can't compare offset-naive and offset-aware").
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        return dt
    except (ValueError, TypeError):
        return EPOCH


def _check_value(table: str, name: str, column_type: Any, value: Any) -> None:
    """Reject a value the record could be saved with but not read back or used."""
    def invalid(expected: str) -> HTTPException:
        return HTTPException(status_code=422, detail=f"{table}.{name} must be {expected}")

    if (table, name) in ALLOWED_VALUES and value not in ALLOWED_VALUES[table, name]:
        raise invalid("one of " + ", ".join(ALLOWED_VALUES[table, name]))
    if name == "interval_value" and not (type(value) is int and 1 <= value <= 365):
        raise invalid("a whole number from 1 to 365")
    if name == "tags" and not (isinstance(value, list) and all(isinstance(tag, str) for tag in value)):
        raise invalid("a list of text")
    if isinstance(column_type, Boolean):
        if value not in (True, False):  # also 1 and 0, which SQLite clients send
            raise invalid("true or false")
    elif isinstance(column_type, Integer):
        if type(value) is not int:
            raise invalid("a whole number")
    elif isinstance(column_type, (Numeric, Float)):
        try:
            finite = not isinstance(value, bool) and Decimal(str(value)).is_finite()
        except InvalidOperation:
            finite = False
        if not finite:
            raise invalid("a number")
    elif isinstance(column_type, String) and not isinstance(value, str):
        raise invalid("text")


def _writable_values(model: Any, record: dict, writable: set[str], creating: bool) -> dict:
    """The client-writable part of a pushed record, checked and with dates parsed.

    JSON carries dates as strings, which Postgres refuses for date columns.
    """
    columns = model.__table__.columns
    table = model.__tablename__
    values = {k: v for k, v in record.items() if k in writable}
    for name in writable:
        column = columns[name]
        if column.nullable or values.get(name) is not None or (name not in values and not creating):
            continue
        if creating and column.default is not None:
            values.pop(name, None)  # a new record gets the default
            continue
        raise HTTPException(status_code=422, detail=f"{table}.{name} is required")
    for name, value in values.items():
        column_type = columns[name].type
        if value is None:
            continue
        if not isinstance(column_type, (Date, DateTime)):
            _check_value(table, name, column_type, value)
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except (AttributeError, ValueError):
            raise HTTPException(status_code=422, detail=f"{name} must be an ISO date")
        values[name] = parsed if isinstance(column_type, DateTime) else parsed.date()
    return values


def _check_transaction(values: dict, current: Optional[Transaction] = None) -> None:
    """Reject transaction values that would leave an account balance wrong."""
    for name in ("account_id", "amount", "type", "date"):
        if values.get(name) is None and (current is None or name in values):
            raise HTTPException(status_code=422, detail=f"Transaction {name} is required")
    if "amount" in values:
        try:
            # Rounded like the column, so the balance moves by what is stored.
            amount = Decimal(str(values["amount"])).quantize(Decimal("0.01"))
        except InvalidOperation:
            amount = Decimal(0)
        if not amount.is_finite() or amount <= 0:
            raise HTTPException(status_code=422, detail="Transaction amount must be greater than 0")
        values["amount"] = amount
    if "type" in values and values["type"] not in ("income", "expense", "transfer"):
        raise HTTPException(status_code=422, detail="Transaction type must be income, expense or transfer")
    _check_transfer_sides(values, current)


def _check_transfer_sides(values: dict, current: Optional[Transaction | RecurringTransaction] = None) -> None:
    """A transfer needs two accounts and has no category; anything else has one account."""
    def merged(name: str) -> Any:
        return values[name] if name in values else getattr(current, name, None)

    if merged("type") != "transfer":
        values["to_account_id"] = None
        return
    values["category_id"] = None
    to_account_id = merged("to_account_id")
    if to_account_id is None and current is not None and current.type == "transfer" and current.to_account_id is None:
        return  # an old row from before transfers had a destination
    if to_account_id is None or to_account_id == merged("account_id"):
        raise HTTPException(status_code=422, detail="A transfer needs two different accounts")


def _count_effects(balance_changes: dict[str, Decimal], txn: Transaction, sign: int = 1) -> None:
    """Add what a live transaction contributes to each account's balance."""
    if txn.deleted_at:
        return
    for account_id, change in balance_effects(txn).items():
        balance_changes[account_id] += sign * change


class SyncService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def pull_changes(
        self, user_id: str, last_pulled_at: Optional[str] = None
    ) -> dict:
        last_pulled_dt = _parse_timestamp(last_pulled_at)
        is_initial = last_pulled_dt == EPOCH
        server_timestamp = datetime.now().isoformat()
        changes: dict[str, dict[str, list]] = {}

        for table_name in SYNC_TABLES:
            model = MODEL_MAP[table_name]
            created: list[dict] = []
            updated: list[dict] = []
            deleted: list[dict] = []

            if is_initial:
                query = select(model).where(model.user_id == user_id, model.deleted_at.is_(None))
            else:
                query = select(model).where(
                    model.user_id == user_id,
                    model.updated_at >= last_pulled_dt,
                )
                if model.__tablename__ in ("alerts", "alert_preferences", "financial_memories"):
                    pass

            records = await self.db.execute(query)
            for row in records.scalars().all():
                record_dict = _model_to_dict(row)
                if row.deleted_at and row.deleted_at >= last_pulled_dt:
                    deleted.append(record_dict)
                    continue
                if row.deleted_at:
                    continue
                if (
                    row.created_at
                    and row.created_at >= last_pulled_dt
                ):
                    created.append(record_dict)
                else:
                    updated.append(record_dict)

            changes[table_name] = {
                "created": created,
                "updated": updated,
                "deleted": deleted,
            }

        return {"changes": changes, "timestamp": server_timestamp}

    async def _require_own_references(self, user_id: str, model: Any, record: dict) -> None:
        """Reject records that point at another user's data.

        Soft-deleted targets are allowed: an offline client may still push
        edits made before it learned of the deletion.
        """
        for name, (target, label) in REFERENCES.items():
            if name not in record or name not in model.__table__.columns:
                continue
            if record[name] is None and model.__table__.columns[name].nullable:
                continue
            result = await self.db.execute(
                select(target.id).where(target.id == record[name], target.user_id == user_id)
            )
            if result.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail=f"{label} not found")

    async def _keep_split_valid(self, item: Transaction | RecurringTransaction, values: dict) -> None:
        """Sync carries no shares, so a new amount or type ends a split; otherwise it stays."""
        recurring = isinstance(item, RecurringTransaction)
        if not (item.splits if recurring else item.is_split):
            return
        if values.get("amount", item.amount) != item.amount or values.get("type", item.type) != item.type:
            if recurring:
                item.splits = None
            else:
                await replace_shares(self.db, item.id, [])
                item.is_split = False
        else:
            values.pop("category_id", None)

    async def push_changes(self, user_id: str, changes: dict[str, Any]) -> dict:
        results: dict[str, dict[str, int]] = {}
        # account_id -> net change from every transaction in this push
        balance_changes: dict[str, Decimal] = defaultdict(Decimal)

        for table_name, operations in changes.items():
            model = MODEL_MAP.get(table_name)
            if not model:
                results[table_name] = {"created": 0, "updated": 0, "deleted": 0}
                continue

            created_count = 0
            updated_count = 0
            deleted_count = 0

            writable = SYNC_WRITABLE_FIELDS.get(table_name, set())
            for record_data in operations.get("created", []):
                rid = record_data.get("id")
                if not rid:
                    continue
                existing = await self.db.execute(
                    select(model).where(model.id == rid)
                )
                if existing.scalar_one_or_none():
                    continue
                await self._require_own_references(user_id, model, record_data)
                filtered = _writable_values(model, record_data, writable, creating=True)
                if model is Transaction:
                    _check_transaction(filtered)
                elif model is RecurringTransaction:
                    _check_transfer_sides(filtered)
                filtered["id"] = rid
                filtered["user_id"] = user_id
                filtered["deleted_at"] = None
                obj = model(**filtered)
                self.db.add(obj)
                if model is Transaction:
                    _count_effects(balance_changes, obj)
                created_count += 1

            for record_data in operations.get("updated", []):
                rid = record_data.get("id")
                if not rid:
                    continue
                existing = await self.db.execute(
                    select(model).where(
                        model.id == rid,
                        model.user_id == user_id,
                    ).with_for_update()
                )
                obj = existing.scalar_one_or_none()
                if not obj:
                    await self._require_own_references(user_id, model, record_data)
                    filtered = _writable_values(model, record_data, writable, creating=True)
                    if model is Transaction:
                        _check_transaction(filtered)
                    elif model is RecurringTransaction:
                        _check_transfer_sides(filtered)
                    filtered["id"] = rid
                    filtered["user_id"] = user_id
                    filtered["deleted_at"] = None
                    obj = model(**filtered)
                    self.db.add(obj)
                    if model is Transaction:
                        _count_effects(balance_changes, obj)
                    created_count += 1
                else:
                    client_updated = record_data.get("updated_at")
                    client_dt = _parse_timestamp(client_updated)
                    server_updated = obj.updated_at
                    if server_updated and client_dt > server_updated:
                        await self._require_own_references(user_id, model, record_data)
                        values = _writable_values(model, record_data, writable, creating=False)
                        if model is Transaction:
                            _check_transaction(values, obj)
                        elif model is RecurringTransaction:
                            _check_transfer_sides(values, obj)
                            if values.get("type", obj.type) != "transfer":
                                obj.pays_amount_due = False
                            elif obj.pays_amount_due:
                                values.pop("amount", None)
                        if model in (Transaction, RecurringTransaction):
                            await self._keep_split_valid(obj, values)
                        if model is Transaction:
                            _count_effects(balance_changes, obj, sign=-1)
                        for field, value in values.items():
                            setattr(obj, field, value)
                        if model is Transaction:
                            _count_effects(balance_changes, obj)
                        obj.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                        updated_count += 1

            for record_data in operations.get("deleted", []):
                existing = await self.db.execute(
                    select(model).where(
                        model.id == record_data["id"],
                        model.user_id == user_id,
                    ).with_for_update()
                )
                obj = existing.scalar_one_or_none()
                if obj and not obj.deleted_at:
                    if model is Transaction:
                        _count_effects(balance_changes, obj, sign=-1)
                    obj.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
                    deleted_count += 1

            await self.db.flush()

            results[table_name] = {
                "created": created_count,
                "updated": updated_count,
                "deleted": deleted_count,
            }

        # Changed in the database rather than on a loaded object, so a balance
        # written by another request meanwhile is not lost. Sorted so that two
        # pushes lock accounts in the same order.
        for account_id, change in sorted(balance_changes.items()):
            if change:
                await self.db.execute(
                    update(Account)
                    .where(Account.id == account_id, Account.user_id == user_id)
                    .values(balance=func.coalesce(Account.balance, 0) + change)
                )

        return results
