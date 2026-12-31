from collections import defaultdict
from datetime import date, timedelta
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from app.models.transaction import Transaction
from app.models.category import Category
from app.models.bill import Bill
from app.models.goal import Goal
from app.models.account import Account
from app.services.analysis_service import AnalysisService
from app.services.splits import LINE_AMOUNT, LINE_CATEGORY, by_category, in_category, load_shares
from app.services.one_currency import accounts_in_one_currency
from app.core.currency import currency_symbol


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _find_by_name(db: AsyncSession, model, user_id: str, name: str):
    """The user's live category or account that best matches part of a name.

    Several can match ("food" in "Food" and "Seafood"). The shortest wins, which
    is always the exact name when there is one.
    """
    result = await db.execute(
        select(model).where(
            model.user_id == user_id,
            model.deleted_at.is_(None),
            func.lower(model.name).like(f"%{_escape_like(name.lower())}%", escape="\\"),
        ).order_by(func.length(model.name), model.name).limit(1)
    )
    return result.scalar_one_or_none()


async def get_spending_by_category(
    db: AsyncSession,
    user_id: str,
    user,
    category_name: Optional[str] = None,
    period: str = "this_month",
    type: str = "expense",
) -> dict:
    today = date.today()
    if period == "this_month":
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    elif period == "last_month":
        end = today.replace(day=1)
        start = (end - timedelta(days=1)).replace(day=1)
    elif period == "this_year":
        start = today.replace(month=1, day=1)
        end = today.replace(year=today.year + 1, month=1, day=1)
    elif period == "last_3_months":
        end = today.replace(day=1)
        start = (end - timedelta(days=90)).replace(day=1)
    else:
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)

    currency, accounts, others = await accounts_in_one_currency(db, user_id)
    where = [
        Transaction.user_id == user_id,
        Transaction.deleted_at.is_(None),
        Transaction.account_id.in_([a.id for a in accounts]),
        Transaction.date >= start,
        Transaction.date < end,
        Transaction.type == type,
    ]
    if category_name:
        cat = await _find_by_name(db, Category, user_id, category_name)
        if cat:
            where.append(LINE_CATEGORY == cat.id)
        else:
            return {"error": f"Category '{category_name}' not found", "items": []}

    query = by_category(select(
        LINE_CATEGORY.label("category_id"),
        func.coalesce(func.sum(LINE_AMOUNT), 0).label("total"),
        func.count(Transaction.id.distinct()).label("count"),
    )).where(and_(*where)).group_by(LINE_CATEGORY)
    result = await db.execute(query)
    rows = result.all()

    cat_ids = [r.category_id for r in rows if r.category_id]
    cat_map = {}
    if cat_ids:
        cats = await db.execute(select(Category).where(Category.id.in_(cat_ids)))
        for c in cats.scalars().all():
            cat_map[c.id] = c

    sym = currency_symbol(currency)
    items = []
    total_spent = 0
    for r in rows:
        name = "Uncategorized"
        if r.category_id and r.category_id in cat_map:
            name = cat_map[r.category_id].name
        items.append({
            "category": name,
            "amount": float(r.total),
            "count": r.count,
            "formatted": f"{sym}{float(r.total):.2f}",
        })
        total_spent += float(r.total)

    return {
        "period": period,
        "type": type,
        "currency": currency,
        "currencies_left_out": others,
        "total": round(total_spent, 2),
        "formatted_total": f"{sym}{total_spent:.2f}",
        "items": items,
    }


async def get_budget_health(
    db: AsyncSession,
    user_id: str,
    user,
) -> dict:
    from app.services.budget_service import BudgetService
    budgets = await BudgetService(db).get_active_with_spending(user_id)
    if not budgets:
        return {"budgets": [], "message": "No active budgets found"}

    currency, _, others = await accounts_in_one_currency(db, user_id)
    sym = currency_symbol(currency)
    results = []
    for b in budgets:
        pct = b["percentage"]
        results.append({
            "category": b["category_name"] or "Overall",
            "period": b["period"],
            "budgeted": b["available"],
            "carried_over": b["carried_over"],
            "spent": b["spent"],
            "remaining": b["remaining"],
            "percentage": pct,
            "formatted_budgeted": f"{sym}{b['available']:.2f}",
            "formatted_spent": f"{sym}{b['spent']:.2f}",
            "formatted_remaining": f"{sym}{b['remaining']:.2f}",
            "status": "over" if pct > 100 else "warning" if pct > 80 else "on_track",
        })

    return {"budgets": results, "currency": currency, "currencies_left_out": others}


async def get_recent_transactions(
    db: AsyncSession,
    user_id: str,
    user,
    limit: int = 10,
    category: Optional[str] = None,
    merchant: Optional[str] = None,
) -> dict:
    where = [Transaction.user_id == user_id, Transaction.deleted_at.is_(None)]
    if category:
        cat = await _find_by_name(db, Category, user_id, category)
        if cat:
            where.append(in_category(cat.id))
    if merchant:
        esc_m = _escape_like(merchant.lower())
        where.append(func.lower(Transaction.merchant).ilike(f"%{esc_m}%", escape="\\"))

    query = select(Transaction).where(and_(*where)).order_by(Transaction.date.desc()).limit(limit)
    result = await db.execute(query)
    txns = result.scalars().all()
    shares = await load_shares(db, [t.id for t in txns if t.is_split])
    accounts = {a.id: a for a in (await db.execute(select(Account).where(Account.user_id == user_id))).scalars()}

    items = []
    for t in txns:
        account = accounts[t.account_id]
        items.append({
            "id": t.id,
            "description": t.description,
            "amount": float(t.amount),
            "formatted": f"{currency_symbol(account.currency)}{float(t.amount):.2f}",
            "currency": account.currency,
            "account": account.name,
            "type": t.type,
            "merchant": t.merchant,
            "date": t.date.isoformat() if t.date else None,
            "category_id": t.category_id,
            "split": [{"category": x["category_name"] or "Uncategorized", "amount": x["amount"]} for x in shares.get(t.id, [])],
        })

    return {"transactions": items, "count": len(items)}


async def get_upcoming_bills(
    db: AsyncSession,
    user_id: str,
    user,
    days: int = 7,
) -> dict:
    today = date.today()
    cutoff = today + timedelta(days=days)
    result = await db.execute(
        select(Bill).where(
            Bill.user_id == user_id,
            Bill.deleted_at.is_(None),
            Bill.is_paid == False,
            Bill.due_date >= today,
            Bill.due_date <= cutoff,
        ).order_by(Bill.due_date)
    )
    bills = result.scalars().all()
    currency, _, _ = await accounts_in_one_currency(db, user_id)
    sym = currency_symbol(currency)

    items = []
    for b in bills:
        items.append({
            "id": b.id,
            "name": b.name,
            "amount": float(b.amount),
            "formatted": f"{sym}{float(b.amount):.2f}",
            "due_date": b.due_date.isoformat(),
            "days_until": (b.due_date - today).days,
        })

    return {
        "bills": items,
        "count": len(items),
        "currency": currency,
        "total_due": round(sum(float(b.amount) for b in bills), 2),
        "formatted_total": f"{sym}{sum(float(b.amount) for b in bills):.2f}",
    }


async def compare_periods(
    db: AsyncSession,
    user_id: str,
    user,
    period_a: str = "last_month",
    period_b: str = "this_month",
    category: Optional[str] = None,
) -> dict:
    analysis = AnalysisService(db)
    cat = None
    if category:
        cat = await _find_by_name(db, Category, user_id, category)
        if not cat:
            return {"error": f"Category '{category}' not found"}

    async def get_period_data(period_label):
        today = date.today()
        if period_label == "this_month":
            start = today.replace(day=1)
            end = (start + timedelta(days=32)).replace(day=1)
        elif period_label == "last_month":
            end = today.replace(day=1)
            start = (end - timedelta(days=1)).replace(day=1)
        elif period_label == "this_year":
            start = today.replace(month=1, day=1)
            end = today.replace(year=today.year + 1, month=1, day=1)
        elif period_label == "last_year":
            start = today.replace(year=today.year - 1, month=1, day=1)
            end = today.replace(year=today.year, month=1, day=1)
        else:
            start = today.replace(day=1)
            end = (start + timedelta(days=32)).replace(day=1)
        return await analysis._analyze_period(user_id, start, end, category_id=cat.id if cat else None)

    data_a = await get_period_data(period_a)
    data_b = await get_period_data(period_b)
    currency, _, others = await accounts_in_one_currency(db, user_id)
    sym = currency_symbol(currency)

    return {
        "category": cat.name if cat else "all",
        "currency": currency,
        "currencies_left_out": others,
        "period_a": {"label": period_a, "income": data_a["total_income"], "expenses": data_a["total_expenses"]},
        "period_b": {"label": period_b, "income": data_b["total_income"], "expenses": data_b["total_expenses"]},
        "change": {
            "income": round(data_b["total_income"] - data_a["total_income"], 2),
            "expenses": round(data_b["total_expenses"] - data_a["total_expenses"], 2),
            "formatted_income": f"{sym}{data_b['total_income'] - data_a['total_income']:+.2f}",
            "formatted_expenses": f"{sym}{data_b['total_expenses'] - data_a['total_expenses']:+.2f}",
        },
    }


async def get_goal_progress(
    db: AsyncSession,
    user_id: str,
    user,
    status: str = "all",
) -> dict:
    """Goals that are active, completed or all, sorted the way the Plan page does:
    one that has reached its target is completed, and cancelled ones are left out."""
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.deleted_at.is_(None), Goal.status != "cancelled")
    )
    state = {g: "completed" if g.status == "completed" or g.current_amount >= g.target_amount else "active" for g in result.scalars()}
    goals = [g for g in state if status not in ("active", "completed") or state[g] == status]
    currency, _, _ = await accounts_in_one_currency(db, user_id)
    sym = currency_symbol(currency)

    items = []
    for g in goals:
        progress = round(float(g.current_amount) / float(g.target_amount) * 100, 1) if float(g.target_amount) > 0 else 0
        remaining = float(g.target_amount) - float(g.current_amount)
        items.append({
            "id": g.id,
            "name": g.name,
            "status": state[g],
            "target": float(g.target_amount),
            "current": float(g.current_amount),
            "remaining": round(remaining, 2),
            "progress_percentage": progress,
            "deadline": g.deadline.isoformat() if g.deadline else None,
            "formatted_target": f"{sym}{float(g.target_amount):.2f}",
            "formatted_current": f"{sym}{float(g.current_amount):.2f}",
            "formatted_remaining": f"{sym}{remaining:.2f}",
        })

    return {"goals": items, "count": len(items), "currency": currency}


async def get_goal_spending_impact(
    db: AsyncSession,
    user_id: str,
    user,
) -> dict:
    today = date.today()
    month_start = today.replace(day=1)
    month_end = (month_start + timedelta(days=32)).replace(day=1)

    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.deleted_at.is_(None))
    )
    goals = result.scalars().all()

    currency, accounts, others = await accounts_in_one_currency(db, user_id)
    mine = Transaction.account_id.in_([a.id for a in accounts])
    expense_r = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .where(mine, Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.date >= month_start, Transaction.date < month_end, Transaction.type == "expense")
    )
    income_r = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .where(mine, Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.date >= month_start, Transaction.date < month_end, Transaction.type == "income")
    )
    monthly_expense = float(expense_r.scalar() or 0)
    monthly_income = float(income_r.scalar() or 0)
    surplus = monthly_income - monthly_expense

    items = []
    for g in goals:
        target = float(g.target_amount)
        current = float(g.current_amount)
        remaining = target - current
        suggested_monthly = None
        if g.deadline:
            delta = (g.deadline - today).days
            days = max(0, delta)
            if days > 0 and remaining > 0:
                suggested_monthly = round(remaining / days * 30, 2)
        impact = "neutral"
        if suggested_monthly and surplus > 0:
            if suggested_monthly > surplus:
                impact = "at_risk"
            elif surplus >= suggested_monthly:
                impact = "on_track"
        elif suggested_monthly and surplus <= 0:
            impact = "at_risk"

        items.append({
            "goal_name": g.name,
            "target": target,
            "current": current,
            "remaining": round(remaining, 2),
            "progress_percentage": round(current / target * 100, 1) if target > 0 else 0,
            "suggested_monthly": suggested_monthly,
            "monthly_surplus": round(surplus, 2),
            "impact": impact,
        })

    return {
        "goals": items,
        "currency": currency,
        "currencies_left_out": others,
        "monthly_income": round(monthly_income, 2),
        "monthly_expenses": round(monthly_expense, 2),
        "monthly_surplus": round(surplus, 2),
        "count": len(items),
    }


async def get_accounts(
    db: AsyncSession,
    user_id: str,
    user,
) -> dict:
    result = await db.execute(
        select(Account).where(
            Account.user_id == user_id,
            Account.is_archived == False,
            Account.deleted_at.is_(None),
        ).order_by(Account.name)
    )
    accounts = result.scalars().all()

    items = []
    totals = defaultdict(float)
    for a in accounts:
        balance = float(a.balance or 0)
        totals[a.currency] += balance
        items.append({
            "id": a.id,
            "name": a.name,
            "type": a.type,
            "balance": balance,
            "formatted_balance": f"{currency_symbol(a.currency)}{balance:.2f}",
            "currency": a.currency,
        })

    return {
        "accounts": items,
        "count": len(items),
        "total_in_each_currency": {code: f"{currency_symbol(code)}{total:.2f}" for code, total in totals.items()},
    }


async def get_income_summary(
    db: AsyncSession,
    user_id: str,
    user,
    period: str = "this_month",
    account_name: Optional[str] = None,
) -> dict:
    today = date.today()
    if period == "this_month":
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    elif period == "last_month":
        end = today.replace(day=1)
        start = (end - timedelta(days=1)).replace(day=1)
    elif period == "this_year":
        start = today.replace(month=1, day=1)
        end = today.replace(year=today.year + 1, month=1, day=1)
    elif period == "last_3_months":
        end = today.replace(day=1)
        start = (end - timedelta(days=90)).replace(day=1)
    elif period == "all":
        start = date(2000, 1, 1)
        end = today + timedelta(days=1)
    else:
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)

    where = [
        Transaction.user_id == user_id,
        Transaction.deleted_at.is_(None),
        Transaction.date >= start,
        Transaction.date < end,
        Transaction.type == "income",
    ]

    if account_name:
        acct = await _find_by_name(db, Account, user_id, account_name)
        if not acct:
            return {"error": f"Account '{account_name}' not found", "items": []}
        currency, others, account_ids = acct.currency, [], [acct.id]
    else:
        currency, accounts, others = await accounts_in_one_currency(db, user_id)
        account_ids = [a.id for a in accounts]
    where.append(Transaction.account_id.in_(account_ids))

    query = select(
        func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        func.count(Transaction.id).label("count"),
    ).where(and_(*where))
    result = await db.execute(query)
    row = result.one()

    cat_query = by_category(select(
        LINE_CATEGORY.label("category_id"),
        func.coalesce(func.sum(LINE_AMOUNT), 0).label("total"),
        func.count(Transaction.id.distinct()).label("count"),
    )).where(and_(*where)).group_by(LINE_CATEGORY)
    cat_result = await db.execute(cat_query)
    cat_rows = cat_result.all()

    cat_ids = [r.category_id for r in cat_rows if r.category_id]
    cat_map = {}
    if cat_ids:
        cats = await db.execute(select(Category).where(Category.id.in_(cat_ids)))
        for c in cats.scalars().all():
            cat_map[c.id] = c

    sym = currency_symbol(currency)
    sources = []
    for r in cat_rows:
        name = "Uncategorized"
        if r.category_id and r.category_id in cat_map:
            name = cat_map[r.category_id].name
        sources.append({
            "source": name,
            "amount": float(r.total),
            "formatted": f"{sym}{float(r.total):.2f}",
            "count": r.count,
        })

    return {
        "period": period,
        "currency": currency,
        "currencies_left_out": others,
        "total_income": float(row.total),
        "formatted_total": f"{sym}{float(row.total):.2f}",
        "transaction_count": row.count,
        "sources": sources,
    }
