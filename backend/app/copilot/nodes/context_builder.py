import asyncio
from datetime import date, timedelta
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.account import Account
from app.models.transaction import Transaction
from app.models.category import Category
from app.services.budget_service import BudgetService
from app.services.splits import LINE_AMOUNT, LINE_CATEGORY, by_category
from app.models.goal import Goal
from app.models.bill import Bill
from app.copilot.state import CopilotState
from app.core.currency import currency_symbol
from app.services.one_currency import accounts_in_one_currency


def make_context_builder(db: AsyncSession, user):
    async def context_builder(state: CopilotState) -> dict:
        user_id = state["user_id"]
        name = user.full_name if user and user.full_name else "there"
        # Only one currency is added up, the same one the pages show.
        currency, in_currency, others = await accounts_in_one_currency(db, user_id)
        account_ids = [a.id for a in in_currency]
        sym = currency_symbol(currency)
        today = date.today()
        month_start = today.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1)
        last_month_end = month_start
        last_month_start = (last_month_end - timedelta(days=1)).replace(day=1)

        async def _accounts():
            r = await db.execute(select(Account).where(Account.user_id == user_id, Account.deleted_at.is_(None), Account.is_archived == False))
            accts = r.scalars().all()
            if not accts:
                return "No accounts set up yet."
            lines = ["Accounts:"]
            for a in accts:
                lines.append(f"  - {a.name} ({a.type}): balance {float(a.balance or 0):.2f} {a.currency}")
            return "\n".join(lines)

        async def _income_period(s, e):
            r = await db.execute(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.account_id.in_(account_ids), Transaction.date >= s, Transaction.date < e, Transaction.type == "income"))
            return float(r.scalar() or 0)

        async def _expense_period(s, e):
            r = await db.execute(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.account_id.in_(account_ids), Transaction.date >= s, Transaction.date < e, Transaction.type == "expense"))
            return float(r.scalar() or 0)

        async def _top_categories(s, e):
            r = await db.execute(
                by_category(select(LINE_CATEGORY.label("category_id"), func.coalesce(func.sum(LINE_AMOUNT), 0).label("total")))
                .where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.account_id.in_(account_ids), Transaction.date >= s, Transaction.date < e, Transaction.type == "expense")
                .group_by(LINE_CATEGORY).order_by(func.sum(LINE_AMOUNT).desc()).limit(5))
            rows = r.all()
            if not rows:
                return "None"
            cat_ids = [row.category_id for row in rows if row.category_id]
            cat_map = {}
            if cat_ids:
                cr = await db.execute(select(Category).where(Category.id.in_(cat_ids)))
                for c in cr.scalars():
                    cat_map[c.id] = c.name
            return ", ".join(f"{cat_map.get(rid.category_id, 'Uncategorized')}: {float(rid.total):.2f}" for rid in rows)

        async def _budgets():
            budgets = await BudgetService(db).get_active_with_spending(user_id)
            if not budgets:
                return "No active budgets."
            lines = ["Active budgets:"]
            for b in budgets:
                carried = f" (includes {b['carried_over']:.2f} carried over)" if b["carried_over"] else ""
                lines.append(f"  - {b['category_name'] or 'Overall'}: limit {b['available']:.2f}{carried}")
            return "\n".join(lines)

        async def _goals():
            r = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.deleted_at.is_(None)))
            goals = r.scalars().all()
            if not goals:
                return "No goals."
            lines = ["Goals:"]
            for g in goals:
                target = float(g.target_amount)
                current = float(g.current_amount)
                remaining = target - current
                suggested = None
                if g.deadline:
                    delta = (g.deadline - today).days
                    days = max(0, delta)
                    if days > 0 and remaining > 0:
                        suggested = round(remaining / days * 30, 2)
                line = f"  - {g.name}: {current:.2f} / {target:.2f} ({g.status})"
                if suggested:
                    line += f" [need {sym}{suggested:.2f}/month to meet deadline]"
                lines.append(line)
            return "\n".join(lines)

        async def _bills():
            r = await db.execute(select(Bill).where(Bill.user_id == user_id, Bill.is_paid == False, Bill.deleted_at.is_(None)).order_by(Bill.due_date).limit(10))
            bills = r.scalars().all()
            if not bills:
                return "No upcoming bills."
            return "\n".join(f"  - {b.name}: {float(b.amount):.2f} due {b.due_date}" for b in bills)

        async def _memories():
            try:
                from app.copilot.rag_engine import RAGEngine
                engine = RAGEngine(db)
                # In its own savepoint, so a failed search can't break the queries after it.
                async with db.begin_nested():
                    results = await engine.hybrid_search(state["message"], user_id, top_k=4)
                return engine.format_context(results)
            except Exception:
                return ""

        cm_income, cm_expense, lm_income, lm_expense, accts, budgets, goals, bills, cm_cats, lm_cats = await asyncio.gather(
            _income_period(month_start, month_end), _expense_period(month_start, month_end),
            _income_period(last_month_start, last_month_end), _expense_period(last_month_start, last_month_end),
            _accounts(), _budgets(), _goals(), _bills(),
            _top_categories(month_start, month_end), _top_categories(last_month_start, last_month_end),
        )
        memories = await _memories()

        parts = [
            f"User: {name}",
            accts,
            f"Totals are for accounts in {currency} only, and budgets, goals and bills are in {currency}."
            + (f" There are also accounts in {', '.join(others)}. Never add amounts in different currencies together." if others else ""),
            f"This month ({month_start} to {today}): income {sym}{cm_income:.2f}, expenses {sym}{cm_expense:.2f}",
            f"Last month ({last_month_start} to {last_month_end}): income {sym}{lm_income:.2f}, expenses {sym}{lm_expense:.2f}",
            f"Top categories this month: {cm_cats}",
            f"Top categories last month: {lm_cats}",
            budgets,
            goals,
            bills,
        ]
        if memories:
            parts.append(memories)
        return {"financial_context": "\n".join(parts)}
    return context_builder
