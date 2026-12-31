import uuid
from datetime import date
from typing import List, Optional

from langchain_core.tools import tool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.currency import CURRENCY_SYMBOLS, get_currency_code
from app.models.account import Account
from app.models.bill import Bill
from app.models.category import Category
from app.models.transaction import Transaction

ALLOWED_TX_TYPES = ("income", "expense", "transfer")
ALLOWED_ACCOUNT_TYPES = ("checking", "savings", "credit", "investment", "cash", "loan", "other")
ALLOWED_BUDGET_PERIODS = ("weekly", "monthly", "quarterly", "yearly")
ALLOWED_CATEGORY_TYPES = ("income", "expense")

MAX_MATCHES = 5


def _money(currency: str, amount) -> str:
    return f"{'-' if amount < 0 else ''}{CURRENCY_SYMBOLS.get(currency, f'{currency} ')}{abs(float(amount)):,.2f}"


def _parse_date(value) -> Optional[date]:
    """Today when none was given; None when it can't be read, so no date is ever guessed."""
    if not value:
        return date.today()
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _day(value) -> str:
    return f"{value:%a, %b} {value.day}, {value.year}"


BAD_DATE = "Error: the date must be written as YYYY-MM-DD."


def _escape_like(v: str) -> str:
    return v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _append_action(
    proposed_actions: List[dict], action_type: str, summary: str, payload: dict,
    title: str, amount: Optional[str] = None, details: Optional[list] = None, category: Optional[Category] = None,
) -> None:
    """The title, amount and details are what the user reads before saying yes."""
    proposed_actions.append({
        "id": f"act_{uuid.uuid4().hex[:10]}",
        "action_type": action_type,
        "summary": summary,
        "payload": payload,
        "title": title,
        "amount": amount,
        "details": [{"label": label, "value": value} for label, value in details or [] if value],
        "icon": category.icon if category else None,
        "color": category.color if category else None,
    })


async def _resolve_category_id(db: AsyncSession, user_id: str, name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    esc = _escape_like(name.lower())
    result = await db.execute(
        select(Category).where(
            Category.user_id == user_id,
            func.lower(Category.name) == name.lower(),
            Category.deleted_at.is_(None),
        ).order_by(Category.sort_order).limit(1)
    )
    cat = result.scalar_one_or_none()
    if cat:
        return str(cat.id)
    return None


async def _resolve_account_id(db: AsyncSession, user_id: str, name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    result = await db.execute(
        select(Account).where(
            Account.user_id == user_id,
            func.lower(Account.name) == name.lower(),
            Account.deleted_at.is_(None),
        ).order_by(Account.created_at).limit(1)
    )
    acct = result.scalar_one_or_none()
    return str(acct.id) if acct else None


async def _default_account(db: AsyncSession, user_id: str) -> Optional[Account]:
    from app.models.transaction import Transaction
    result = await db.execute(
        select(Account, func.count(Transaction.id).label("cnt"))
        .outerjoin(Transaction, (Transaction.account_id == Account.id) & (Transaction.deleted_at.is_(None)))
        .where(Account.user_id == user_id, Account.is_archived == False, Account.deleted_at.is_(None))  # noqa: E712
        .group_by(Account.id)
        .order_by(func.count(Transaction.id).desc(), Account.created_at)
        .limit(1)
    )
    row = result.first()
    if row:
        return row[0]
    result2 = await db.execute(
        select(Account).where(Account.user_id == user_id, Account.is_archived == False, Account.deleted_at.is_(None)).order_by(Account.created_at).limit(1)
    )
    return result2.scalar_one_or_none()


async def _find_transactions(db: AsyncSession, user_id: str, id: Optional[str] = None, search: Optional[str] = None):
    if id:
        result = await db.execute(
            select(Transaction).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.id == id).limit(1)
        )
        return result.scalars().all()
    if search:
        result = await db.execute(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.deleted_at.is_(None),
                func.lower(func.coalesce(Transaction.description, "")).contains(search.lower()),
            ).order_by(Transaction.date.desc()).limit(MAX_MATCHES)
        )
        return result.scalars().all()
    return []


async def _find_bill(db: AsyncSession, user_id: str, id: Optional[str] = None, name: Optional[str] = None) -> Optional[Bill]:
    if id:
        result = await db.execute(select(Bill).where(Bill.user_id == user_id, Bill.deleted_at.is_(None), Bill.id == id).limit(1))
        return result.scalar_one_or_none()
    if name:
        result = await db.execute(
            select(Bill).where(
                Bill.user_id == user_id,
                Bill.deleted_at.is_(None),
                func.lower(Bill.name).contains(name.lower()),
            ).order_by(Bill.due_date).limit(1)
        )
        return result.scalar_one_or_none()
    return None


def make_action_tools(db: AsyncSession, user_id: str, user, proposed_actions: List[dict]) -> list:
    home_currency = get_currency_code(user)

    async def _currency_of(txn) -> str:
        account = await db.get(Account, txn.account_id)
        return account.currency if account else home_currency

    async def _too_many(txns) -> str:
        names = "; ".join([f"'{t.description}' {_money(await _currency_of(t), t.amount)} on {t.date:%Y-%m-%d}" for t in txns])
        return f"Error: found {len(txns)} matching transactions. Please be more specific. Matches: {names}"

    @tool
    async def create_transaction(
        description: str,
        amount: float,
        type: str = "expense",
        category_name: Optional[str] = None,
        account_name: Optional[str] = None,
        merchant: Optional[str] = None,
        date: Optional[str] = None,
        to_account_name: Optional[str] = None,
    ) -> str:
        """Propose adding a new transaction (expense, income, or transfer). Does NOT record it — the user must confirm first.

        Use type 'transfer' to move money between the user's own accounts, including paying a credit card
        or loan: account_name is where the money comes from, to_account_name is where it goes."""
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            return "Error: amount must be a number."
        if amount <= 0:
            return "Error: amount must be greater than zero."
        if type not in ALLOWED_TX_TYPES:
            return f"Error: type must be one of {', '.join(ALLOWED_TX_TYPES)}."
        if not description or not description.strip():
            return "Error: a description is required."

        to_account_id = None
        if type == "transfer":
            # Both sides must be named: a guessed account would move money wrongly.
            if not account_name or not to_account_name:
                return "Error: a transfer needs both account_name (from) and to_account_name (to)."
            for name in (account_name, to_account_name):
                if not await _resolve_account_id(db, user_id, name):
                    return f"Error: no account named '{name}'."
            to_account_id = await _resolve_account_id(db, user_id, to_account_name)
            category_name = merchant = None

        category_id = None
        if category_name:
            category_id = await _resolve_category_id(db, user_id, category_name)
            if not category_id:
                return f"Error: no category named '{category_name}'."

        account_id = await _resolve_account_id(db, user_id, account_name)
        if account_name and not account_id:
            return f"Error: no account named '{account_name}'."
        if not account_id:
            acct = await _default_account(db, user_id)
            if not acct:
                return "Error: no account found. Please create an account first."
            account_id = str(acct.id)
        day = _parse_date(date)
        if not day:
            return BAD_DATE
        account = await db.get(Account, account_id)
        to_account = await db.get(Account, to_account_id) if to_account_id else None
        if to_account and to_account.currency != account.currency:
            return "Error: a transfer needs two accounts in the same currency."
        category = await db.get(Category, category_id) if category_id else None

        payload = {
            "account_id": account_id,
            "amount": amount,
            "type": type,
            "description": description.strip(),
            "date": day.isoformat(),
        }
        if to_account_id:
            payload["to_account_id"] = to_account_id
        if category_id:
            payload["category_id"] = category_id
        if merchant:
            payload["merchant"] = merchant

        summary = f"Add {type} of {_money(account.currency, amount)} for '{description.strip()}'"
        if category_name:
            summary += f" in category '{category_name}'"
        if to_account_id:
            summary += f" from '{account_name}' to '{to_account_name}'"
        else:
            summary += f" in account '{account.name}'"
        summary += f" on {day.isoformat()}"

        sign = {"expense": "-", "income": "+"}.get(type, "")
        _append_action(
            proposed_actions, "create_transaction", summary, payload, title=description.strip(),
            amount=f"{sign}{_money(account.currency, amount)}", category=category,
            details=[
                ("Category", None if type == "transfer" else category.name if category else "None yet"),
                ({"expense": "Paid with", "income": "Paid into"}.get(type, "From"), account.name),
                ("To", to_account.name if to_account else None),
                ("Paid to" if type == "expense" else "Paid by", merchant),
                ("Date", _day(day)),
            ],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def update_transaction(
        id: Optional[str] = None,
        search: Optional[str] = None,
        amount: Optional[float] = None,
        description: Optional[str] = None,
        type: Optional[str] = None,
        category_name: Optional[str] = None,
        merchant: Optional[str] = None,
        date: Optional[str] = None,
    ) -> str:
        """Propose editing an existing transaction found by id or by a search term. Does NOT edit it — the user must confirm first."""
        if not id and not search:
            return "Error: provide either 'id' or 'search' to identify the transaction."
        txns = await _find_transactions(db, user_id, id=id, search=search)
        if not txns:
            return "Error: no matching transaction found."
        if len(txns) > 1:
            return await _too_many(txns)
        txn = txns[0]

        changes: dict = {}
        if amount is not None:
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                return "Error: amount must be a number."
            if amount <= 0:
                return "Error: amount must be greater than zero."
            changes["amount"] = amount
        if description and description.strip():
            changes["description"] = description.strip()
        if type:
            if type not in ("income", "expense"):
                return "Error: type can only be changed to income or expense here. Turn it into a transfer on the Transactions page."
            changes["type"] = type
        if category_name:
            cat_id = await _resolve_category_id(db, user_id, category_name)
            if not cat_id:
                return f"Error: no category named '{category_name}'."
            changes["category_id"] = cat_id
        if txn.is_split and changes.keys() & {"amount", "type", "category_id"}:
            return "Error: this transaction is split between categories. Its amount, type and categories can only be changed on the Transactions page."
        if merchant:
            changes["merchant"] = merchant
        if date:
            day = _parse_date(date)
            if not day:
                return BAD_DATE
            changes["date"] = day.isoformat()

        if not changes:
            return "Error: nothing to update. Provide at least one field to change."

        currency = await _currency_of(txn)
        summary = f"Update transaction '{txn.description}' ({_money(currency, txn.amount)} on {txn.date:%Y-%m-%d})"
        if amount is not None:
            summary += f" — new amount {_money(currency, amount)}"
        if description and description.strip():
            summary += f" — description '{description.strip()}'"
        if category_name:
            summary += f" — category '{category_name}'"
        if date:
            summary += f" — date {changes['date']}"

        _append_action(
            proposed_actions, "update_transaction", summary, {"id": str(txn.id), "data": changes},
            title=txn.description or txn.merchant or "Transaction", amount=_money(currency, txn.amount),
            details=[
                ("New amount", _money(currency, amount) if amount is not None else None),
                ("New name", changes.get("description")),
                ("New type", {"income": "Income", "expense": "Spending"}.get(changes.get("type"))),
                ("New category", (await db.get(Category, changes["category_id"])).name if "category_id" in changes else None),
                ("New shop or payee", merchant),
                ("New date", _day(day) if date else None),
            ],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def delete_transaction(
        id: Optional[str] = None,
        search: Optional[str] = None,
    ) -> str:
        """Propose deleting a transaction found by id or search term. Does NOT delete it — the user must confirm first."""
        if not id and not search:
            return "Error: provide either 'id' or 'search' to identify the transaction."
        txns = await _find_transactions(db, user_id, id=id, search=search)
        if not txns:
            return "Error: no matching transaction found."
        if len(txns) > 1:
            return await _too_many(txns)
        txn = txns[0]

        account = await db.get(Account, txn.account_id)
        currency = await _currency_of(txn)
        summary = f"Delete transaction '{txn.description}' ({_money(currency, txn.amount)} on {txn.date:%Y-%m-%d})"
        _append_action(
            proposed_actions, "delete_transaction", summary, {"id": str(txn.id)},
            title=txn.description or txn.merchant or "Transaction", amount=_money(currency, txn.amount),
            details=[("Account", account.name if account else None), ("Date", _day(txn.date))],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def create_budget(
        amount: float,
        period: str = "monthly",
        category_name: Optional[str] = None,
        start_date: Optional[str] = None,
    ) -> str:
        """Propose creating a budget (overall or per category) for a period. Does NOT create it — the user must confirm first."""
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            return "Error: amount must be a number."
        if amount <= 0:
            return "Error: amount must be greater than zero."
        if period not in ALLOWED_BUDGET_PERIODS:
            return f"Error: period must be one of {', '.join(ALLOWED_BUDGET_PERIODS)}."

        category_id = None
        if category_name:
            category_id = await _resolve_category_id(db, user_id, category_name)
            if not category_id:
                return f"Error: no category named '{category_name}'."

        first = _parse_date(start_date)
        if not first:
            return BAD_DATE
        start = first.isoformat()
        category = await db.get(Category, category_id) if category_id else None
        payload = {"amount": amount, "period": period, "start_date": start}
        if category_id:
            payload["category_id"] = category_id

        target = f"category '{category_name}'" if category_name else "overall"
        summary = f"Create a {period} budget of {_money(home_currency, amount)} for {target} starting {start}"
        _append_action(
            proposed_actions, "create_budget", summary, payload, title=f"{category.name if category else 'All spending'} budget",
            amount=_money(home_currency, amount), category=category, details=[("Repeats", {"weekly": "Every week", "monthly": "Every month", "quarterly": "Every three months", "yearly": "Every year"}[period])],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def create_goal(
        name: str,
        target_amount: float,
        deadline: Optional[str] = None,
        category_name: Optional[str] = None,
        monthly_contribution: Optional[float] = None,
    ) -> str:
        """Propose creating a savings goal. Does NOT create it — the user must confirm first."""
        if not name or not name.strip():
            return "Error: a goal name is required."
        try:
            target_amount = float(target_amount)
        except (TypeError, ValueError):
            return "Error: target amount must be a number."
        if target_amount <= 0:
            return "Error: target amount must be greater than zero."

        category_id = None
        if category_name:
            category_id = await _resolve_category_id(db, user_id, category_name)
            if not category_id:
                return f"Error: no category named '{category_name}'."

        payload = {"name": name.strip(), "target_amount": target_amount}
        by = _parse_date(deadline) if deadline else None
        if deadline and not by:
            return BAD_DATE
        if by:
            payload["deadline"] = by.isoformat()
        if category_id:
            payload["category_id"] = category_id
        if monthly_contribution is not None:
            payload["monthly_contribution"] = float(monthly_contribution)

        summary = f"Create goal '{name.strip()}' with target {_money(home_currency, target_amount)}"
        if by:
            summary += f" by {by.isoformat()}"
        _append_action(
            proposed_actions, "create_goal", summary, payload, title=name.strip(), amount=_money(home_currency, target_amount),
            details=[("Save it by", _day(by) if by else None), ("Each month", _money(home_currency, monthly_contribution) if monthly_contribution is not None else None)],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def create_category(
        name: str,
        type: str = "expense",
        icon: Optional[str] = None,
        color: Optional[str] = None,
    ) -> str:
        """Propose creating a spending category. Does NOT create it — the user must confirm first."""
        if not name or not name.strip():
            return "Error: a category name is required."
        if type not in ALLOWED_CATEGORY_TYPES:
            return f"Error: type must be one of {', '.join(ALLOWED_CATEGORY_TYPES)}."

        payload = {"name": name.strip(), "type": type}
        if icon:
            payload["icon"] = icon
        if color:
            payload["color"] = color

        summary = f"Create {type} category '{name.strip()}'"
        _append_action(
            proposed_actions, "create_category", summary, payload, title=name.strip(),
            details=[("Used for", "Spending" if type == "expense" else "Income")],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def create_account(
        name: str,
        type: str = "checking",
        balance: float = 0.0,
        currency: Optional[str] = None,
    ) -> str:
        """Propose creating a financial account. Does NOT create it — the user must confirm first."""
        if not name or not name.strip():
            return "Error: an account name is required."
        if type not in ALLOWED_ACCOUNT_TYPES:
            return f"Error: type must be one of {', '.join(ALLOWED_ACCOUNT_TYPES)}."
        try:
            balance = float(balance)
        except (TypeError, ValueError):
            return "Error: the balance must be a number."

        cur = (currency or home_currency).strip().upper()
        if cur not in CURRENCY_SYMBOLS:
            return f"Error: currency must be one of {', '.join(CURRENCY_SYMBOLS)}."
        payload = {"name": name.strip(), "type": type, "balance": balance, "currency": cur}
        summary = f"Create {type} account '{name.strip()}' with opening balance {_money(cur, balance)} in {cur}"
        kind = {"credit": "Credit card"}.get(type, type.capitalize())
        _append_action(
            proposed_actions, "create_account", summary, payload, title=name.strip(), amount=_money(cur, balance),
            details=[("Type", kind), ("Currency", cur)],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    @tool
    async def mark_bill_paid(
        name: str | None = None,
        id: Optional[str] = None,
    ) -> str:
        """Propose marking a bill as paid. Does NOT update it — the user must confirm first."""
        bill = await _find_bill(db, user_id, id=id, name=name)
        if not bill:
            return "Error: no matching bill found."
        if bill.is_paid:
            return f"Bill '{bill.name}' is already marked as paid."

        summary = f"Mark bill '{bill.name}' ({_money(home_currency, bill.amount)} due {bill.due_date}) as paid"
        # Which account paid it is asked when the user confirms.
        _append_action(
            proposed_actions, "mark_bill_paid", summary, {"id": str(bill.id)}, title=bill.name,
            amount=_money(home_currency, bill.amount), details=[("Due", _day(bill.due_date))],
        )
        return f"Proposed but NOT executed: {summary}. Waiting for the user to confirm."

    return [
        create_transaction,
        update_transaction,
        delete_transaction,
        create_budget,
        create_goal,
        create_category,
        create_account,
        mark_bill_paid,
    ]
