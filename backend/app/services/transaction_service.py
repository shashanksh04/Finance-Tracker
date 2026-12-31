import logging
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, desc, asc
from sqlalchemy.orm import joinedload
from app.models.transaction import Transaction
from app.models.account import Account
from app.models.category import Category
from app.services.ledger import balance_effects
from app.services.ownership import require_owned_category
from app.services.splits import in_category, needs_category, load_shares, owned_shares, replace_shares
from app.schemas.transaction import TransactionCreate, TransactionUpdate, TransactionFilterParams
from fastapi import HTTPException, status
import math
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# Optional fields where an explicit null in an update means "clear this".
CLEARABLE_FIELDS = {"to_account_id", "category_id", "merchant", "notes", "tags"}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _to_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


class TransactionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, user_id: str, data: TransactionCreate) -> Transaction:
        is_transfer = data.type == "transfer"
        accounts = await self._lock_accounts(user_id, data.account_id, data.to_account_id if is_transfer else None)
        self._require_live(accounts, data.account_id)
        if is_transfer:
            self._check_transfer(accounts, data.account_id, data.to_account_id)
        shares = []
        if data.splits and not is_transfer:
            shares = await owned_shares(self.db, user_id, data.splits, data.amount)
        category_id = None if is_transfer or shares else data.category_id or None
        await require_owned_category(self.db, user_id, category_id)
        auto_rule_id = None
        if not category_id and not is_transfer and not shares:
            # 1. Try rule-based matching first (precise)
            from app.services.category_rule_service import CategoryRuleService
            rule_service = CategoryRuleService(self.db)
            matched_category_id, matched_rule_id = await rule_service.match_transaction(
                user_id,
                data.description,
                data.merchant,
                float(data.amount) if data.amount is not None else None,
            )
            if matched_category_id:
                category_id = matched_category_id
                auto_rule_id = matched_rule_id
            else:
                # 2. Fallback to AI semantic suggest (fuzzy). Never let a
                #    categorization hiccup block creating the transaction.
                try:
                    from app.services.categorization_service import CategorizationService
                    cat_service = CategorizationService(self.db)
                    suggestion = await cat_service.suggest_category(
                        user_id,
                        f"{data.merchant or ''} {data.description or ''}".strip()
                    )
                    if suggestion:
                        category_id = suggestion.id
                except Exception:
                    logger.exception("Auto-categorization failed; creating transaction uncategorized")
        txn_data = data.model_dump(exclude={"splits"})
        txn_data["category_id"] = category_id
        txn_data["is_split"] = bool(shares)
        if is_transfer:
            txn_data["merchant"] = None
            txn_data["description"] = data.description.strip() or "Transfer"
        else:
            txn_data["to_account_id"] = None
        txn = Transaction(user_id=user_id, auto_rule_id=auto_rule_id, **txn_data)
        self.db.add(txn)
        self._apply(accounts, balance_effects(txn))
        if auto_rule_id:
            from app.services.category_rule_service import CategoryRuleService
            await CategoryRuleService(self.db).record_hit(auto_rule_id)
        await self.db.flush()
        if shares:
            await replace_shares(self.db, txn.id, shares)
            await self.db.flush()
        await self.db.refresh(txn)
        return await self._enrich(txn)

    async def _lock_accounts(self, user_id: str, *account_ids: str | None) -> dict[str, Account]:
        """Load the user's accounts for a balance change, keyed by id.

        Scoped to the user so a change can never touch someone else's balance;
        locked in id order so opposite moves cannot deadlock.
        """
        result = await self.db.execute(
            select(Account)
            .where(Account.id.in_({a for a in account_ids if a}), Account.user_id == user_id)
            .order_by(Account.id)
            .with_for_update()
        )
        return {a.id: a for a in result.scalars().all()}

    @staticmethod
    def _require_live(accounts: dict[str, Account], account_id: str) -> None:
        account = accounts.get(account_id)
        if account is None or account.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Account not found")

    def _check_transfer(self, accounts: dict[str, Account], from_id: str, to_id: str | None, unchanged: bool = False) -> None:
        """Validate a transfer's two sides. `unchanged` accounts may since have been deleted."""
        if not to_id:
            raise HTTPException(status_code=422, detail="Choose the account the money goes to")
        if from_id == to_id:
            raise HTTPException(status_code=422, detail="Choose two different accounts for a transfer")
        if unchanged:
            return
        self._require_live(accounts, to_id)
        source, target = accounts[from_id], accounts[to_id]
        if source.currency != target.currency:
            raise HTTPException(
                status_code=422,
                detail=f"{source.name} is in {source.currency} and {target.name} is in {target.currency}. "
                "Transfers need the same currency; if one is wrong, edit that account.",
            )

    async def require_transfer_accounts(self, user_id: str, from_id: str, to_id: str | None) -> None:
        accounts = await self._lock_accounts(user_id, from_id, to_id)
        self._require_live(accounts, from_id)
        self._check_transfer(accounts, from_id, to_id)

    @staticmethod
    def _apply(accounts: dict[str, Account], effects: dict[str, Decimal], sign: int = 1) -> None:
        for account_id, change in effects.items():
            if account := accounts.get(account_id):
                account.balance = _to_decimal(account.balance) + sign * change

    async def get_filtered(self, user_id: str, filters: TransactionFilterParams) -> dict:
        query = select(Transaction).options(joinedload(Transaction.account), joinedload(Transaction.to_account), joinedload(Transaction.category)).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None))
        if filters.account_id:
            query = query.where(or_(Transaction.account_id == filters.account_id, Transaction.to_account_id == filters.account_id))
        if filters.category_id:
            query = query.where(in_category(filters.category_id))
        if filters.uncategorized:
            query = query.where(needs_category())
        if filters.type:
            query = query.where(Transaction.type == filters.type)
        if filters.start_date:
            query = query.where(Transaction.date >= filters.start_date)
        if filters.end_date:
            query = query.where(Transaction.date < filters.end_date + timedelta(days=1))
        if filters.min_amount is not None:
            query = query.where(Transaction.amount >= filters.min_amount)
        if filters.max_amount is not None:
            query = query.where(Transaction.amount <= filters.max_amount)
        if filters.merchant:
            esc = _escape_like(filters.merchant)
            query = query.where(Transaction.merchant.ilike(f"%{esc}%", escape="\\"))
        if filters.search:
            esc = _escape_like(filters.search)
            pattern = f"%{esc}%"
            query = query.where(
                or_(
                    *(column.ilike(pattern, escape="\\") for column in (Transaction.description, Transaction.merchant, Transaction.notes)),
                    in_category(select(Category.id).where(Category.user_id == user_id, Category.name.ilike(pattern, escape="\\"))),
                    *(column.in_(select(Account.id).where(Account.user_id == user_id, Account.name.ilike(pattern, escape="\\")))
                      for column in (Transaction.account_id, Transaction.to_account_id)),
                )
            )
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.db.execute(count_query)).scalar() or 0
        VALID_SORT_COLUMNS = {"date", "amount", "created_at", "updated_at", "description", "merchant"}
        sort_by = filters.sort_by if filters.sort_by in VALID_SORT_COLUMNS else "date"
        sort_col = getattr(Transaction, sort_by, Transaction.date)
        order_fn = desc if filters.sort_order == "desc" else asc
        # Days hold many transactions, so break ties the same way on every page.
        query = query.order_by(order_fn(sort_col), order_fn(Transaction.created_at), Transaction.id)
        offset = (filters.page - 1) * filters.page_size
        query = query.offset(offset).limit(filters.page_size)
        result = await self.db.execute(query)
        items = list(result.unique().scalars().all())
        shares = await load_shares(self.db, [t.id for t in items if t.is_split])
        enriched = []
        for t in items:
            try:
                enriched.append(await self._enrich(t, shares.get(t.id, [])))
            except Exception as e:
                enriched.append(self._enrich_fallback(t, str(e)))
        return {
            "items": enriched,
            "total": total,
            "page": filters.page,
            "page_size": filters.page_size,
            "total_pages": math.ceil(total / filters.page_size) if total > 0 else 0,
        }

    def _enrich_fallback(self, txn: Transaction, error: str = "") -> dict:
        return {
            "id": txn.id,
            "account_id": txn.account_id,
            "account_name": getattr(txn, 'account', None) and getattr(txn.account, 'name', '') or '',
            "currency": getattr(getattr(txn, 'account', None), 'currency', None),
            "to_account_id": txn.to_account_id,
            "to_account_name": getattr(getattr(txn, 'to_account', None), 'name', None),
            "user_id": txn.user_id,
            "category_id": txn.category_id,
            "category_name": getattr(getattr(txn, 'category', None), 'name', None),
            "category_icon": getattr(getattr(txn, 'category', None), 'icon', None),
            "category_color": getattr(getattr(txn, 'category', None), 'color', None),
            "amount": float(txn.amount),
            "type": txn.type,
            "description": txn.description,
            "merchant": txn.merchant,
            "date": txn.date.isoformat() if txn.date else None,
            "is_recurring": txn.is_recurring,
            "notes": txn.notes,
            "tags": txn.tags,
            "created_at": txn.created_at.isoformat() if txn.created_at else None,
            "updated_at": txn.updated_at.isoformat() if txn.updated_at else None,
        }

    async def get_by_id(self, user_id: str, txn_id: str) -> Transaction:
        result = await self.db.execute(
            select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id, Transaction.deleted_at.is_(None))
        )
        txn = result.scalar_one_or_none()
        if not txn:
            raise HTTPException(status_code=404, detail="Transaction not found")
        return await self._enrich(txn)

    async def update(self, user_id: str, txn_id: str, data: TransactionUpdate) -> Transaction:
        result = await self.db.execute(
            select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id, Transaction.deleted_at.is_(None)).with_for_update()
        )
        txn = result.scalar_one_or_none()
        if not txn:
            raise HTTPException(status_code=404, detail="Transaction not found")
        old_effects = balance_effects(txn)
        old_type = txn.type
        old_account_id = txn.account_id
        old_to_account_id = txn.to_account_id
        old_category_id = txn.category_id
        is_transfer = (data.type or old_type) == "transfer"
        new_account_id = data.account_id or old_account_id
        new_to_account_id = (data.to_account_id or old_to_account_id) if is_transfer else None
        accounts = await self._lock_accounts(
            user_id, old_account_id, new_account_id, old_to_account_id, new_to_account_id
        )
        if new_account_id != old_account_id:
            self._require_live(accounts, new_account_id)
        if is_transfer:
            same = (new_account_id, new_to_account_id) == (old_account_id, old_to_account_id)
            self._check_transfer(accounts, new_account_id, new_to_account_id, unchanged=same)
        shares = None  # None leaves the split as it is
        if is_transfer:
            shares = []
        elif "splits" in data.model_fields_set:
            shares = data.splits or []
            if shares:
                known = {old_category_id, *(s["category_id"] for s in (await load_shares(self.db, [txn.id])).get(txn.id, []))}
                shares = await owned_shares(self.db, user_id, shares, data.amount or txn.amount, known)
        elif txn.is_split and (
            data.category_id or (data.type or old_type) != old_type
            or (data.amount is not None and round(_to_decimal(data.amount), 2) != txn.amount)
        ):
            raise HTTPException(status_code=422, detail="This transaction is split between categories. Change the split along with its amount, type or category.")
        if not shares:
            await require_owned_category(self.db, user_id, data.category_id, current=old_category_id)
        for field, value in data.model_dump(exclude_unset=True, exclude={"splits"}).items():
            if value is not None or field in CLEARABLE_FIELDS:
                setattr(txn, field, value)
        txn.to_account_id = new_to_account_id
        if shares is not None:
            if txn.is_split or shares:
                await replace_shares(self.db, txn.id, shares)
                txn.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
            txn.is_split = bool(shares)
        if is_transfer:
            # Not income or spending, so it has no category or merchant.
            txn.category_id = txn.auto_rule_id = txn.merchant = None
        elif shares:
            txn.category_id = txn.auto_rule_id = None
        elif data.category_id is not None and data.category_id != old_category_id:
            from app.services.category_rule_service import CategoryRuleService
            await CategoryRuleService(self.db).learn_from_correction(user_id, txn, old_category_id, data.category_id)
            # AI Learning Loop: Associate this merchant with this category.
            # Best-effort — a learning failure must not block the update.
            try:
                from app.services.categorization_service import CategorizationService
                await CategorizationService(self.db).learn_from_correction(user_id, txn.merchant, data.category_id)
            except Exception:
                logger.exception("Categorization learning failed; update proceeding")
        self._apply(accounts, old_effects, sign=-1)
        self._apply(accounts, balance_effects(txn))
        await self.db.flush()
        await self.db.refresh(txn)
        return await self._enrich(txn)

    async def delete(self, user_id: str, txn_id: str) -> bool:
        result = await self.db.execute(
            select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id, Transaction.deleted_at.is_(None)).with_for_update()
        )
        txn = result.scalar_one_or_none()
        if not txn:
            raise HTTPException(status_code=404, detail="Transaction not found")
        txn.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        accounts = await self._lock_accounts(user_id, txn.account_id, txn.to_account_id)
        self._apply(accounts, balance_effects(txn), sign=-1)
        await self.db.flush()
        return True

    async def _load_relations(self, txn: Transaction) -> Transaction:
        await self.db.refresh(txn, ["account", "category"])
        return txn

    async def _enrich(self, txn: Transaction, shares: list[dict] | None = None) -> dict:
        if shares is None:
            shares = (await load_shares(self.db, [txn.id])).get(txn.id, []) if txn.is_split else []
        account_name = ""
        currency = None
        to_account_name = None
        category_name = None
        category_icon = None
        category_color = None
        if txn.account_id:
            # Use identity-mapped instances where possible; never trigger a
            # lazy relationship load, which would raise MissingGreenlet under
            # the async engine.
            acct = self.db.identity_map.get((Account, txn.account_id)) or await self.db.get(Account, txn.account_id)
            if acct is not None:
                account_name = acct.name or ""
                currency = acct.currency
        if txn.to_account_id:
            to_acct = self.db.identity_map.get((Account, txn.to_account_id)) or await self.db.get(Account, txn.to_account_id)
            if to_acct is not None:
                to_account_name = to_acct.name
        if txn.category_id:
            cat = self.db.identity_map.get((Category, txn.category_id)) or await self.db.get(Category, txn.category_id)
            if cat is not None:
                category_name = cat.name
                category_icon = cat.icon
                category_color = cat.color
        return {
            "id": txn.id,
            "account_id": txn.account_id,
            "account_name": account_name,
            "currency": currency,
            "to_account_id": txn.to_account_id,
            "to_account_name": to_account_name,
            "user_id": txn.user_id,
            "category_id": txn.category_id,
            "auto_rule_id": txn.auto_rule_id,
            "category_name": category_name,
            "category_icon": category_icon,
            "category_color": category_color,
            "amount": float(txn.amount),
            "type": txn.type,
            "description": txn.description,
            "merchant": txn.merchant,
            "date": txn.date.isoformat() if txn.date else None,
            "is_recurring": txn.is_recurring,
            "splits": shares,
            "notes": txn.notes,
            "tags": txn.tags,
            "created_at": txn.created_at.isoformat() if txn.created_at else None,
            "updated_at": txn.updated_at.isoformat() if txn.updated_at else None,
        }
