import json
import logging
from datetime import date, datetime, timezone
from sqlalchemy import select, update, func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.transaction import Transaction
from app.models.goal import Goal
from app.models.memory import FinancialMemory
from app.embeddings.embedding_service import EmbeddingService
from app.core.config import settings
from app.core.currency import currency_symbol
from app.services.one_currency import accounts_in_one_currency

logger = logging.getLogger(__name__)


def _parse_insights(reply: str) -> list[str]:
    """The model's insights: a JSON array, perhaps with words or a code fence around it, or else plain sentences."""
    try:
        found = json.loads(reply[reply.index("["):reply.rindex("]") + 1])
    except ValueError:
        found = [line.strip() for line in reply.split("\n") if line.strip().endswith(".")]
    return [i.strip() for i in found if isinstance(i, str) and i.strip()][:2]


async def run_insights(db: AsyncSession, user_id: str, user, messages: list):
    try:
        r = await db.execute(
            select(sa_func.count(Transaction.id)).where(Transaction.user_id == user_id, Transaction.deleted_at.is_(None))
        )
        if not r.scalar():
            return

        today = date.today()
        month_start = today.replace(day=1)
        currency, accounts, _ = await accounts_in_one_currency(db, user_id)
        mine = Transaction.account_id.in_([a.id for a in accounts])

        income_r = await db.execute(
            select(sa_func.coalesce(sa_func.sum(Transaction.amount), 0))
            .where(mine, Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.date >= month_start, Transaction.type == "income")
        )
        expense_r = await db.execute(
            select(sa_func.coalesce(sa_func.sum(Transaction.amount), 0))
            .where(mine, Transaction.user_id == user_id, Transaction.deleted_at.is_(None), Transaction.date >= month_start, Transaction.type == "expense")
        )
        income = float(income_r.scalar() or 0)
        expense = float(expense_r.scalar() or 0)
        surplus = income - expense
        sym = currency_symbol(currency)

        goal_r = await db.execute(
            select(Goal).where(Goal.user_id == user_id, Goal.deleted_at.is_(None), Goal.status == "active")
        )
        goals = goal_r.scalars().all()
        goal_lines = []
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
            line = f"{g.name}: {sym}{current:.0f}/{sym}{target:.0f}"
            if suggested:
                line += f" need {sym}{suggested:.0f}/mo"
            goal_lines.append(line)

        context = f"This month: income {sym}{income:.2f}, expenses {sym}{expense:.2f}"
        if goal_lines:
            context += "\nGoals: " + "; ".join(goal_lines)
        context += f"\nMonthly surplus: {sym}{surplus:.2f}"

        # The model can take a while. Nothing is left open in the database meanwhile.
        await db.commit()

        import httpx
        async with httpx.AsyncClient(timeout=30) as client:
            headers = {}
            if settings.OLLAMA_API_KEY:
                headers["Authorization"] = f"Bearer {settings.OLLAMA_API_KEY}"
            payload = {
                "model": settings.OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": (
                        "Generate 1-2 very short proactive financial insights (1 sentence each). "
                        "Only if you have actual data to base them on. Format as a JSON array of strings."
                    )},
                    {"role": "user", "content": context},
                ],
                "stream": False,
                "options": {"num_predict": 256},
            }
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/chat",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            reply = response.json().get("message", {}).get("content", "")
        insights = _parse_insights(reply)
        if not insights:
            return

        key = f"insight_{today.isoformat()}"
        memories = []
        for insight in insights:
            memory = FinancialMemory(user_id=user_id, key=key, value=insight, memory_type="insight", importance=0.4)
            try:
                emb = await EmbeddingService.embed(insight)
            except Exception:
                emb = None
            if emb:  # Without one it is still saved, and the hourly indexing tries again.
                memory.embedding = memory.embedding_vector = emb
            memories.append(memory)

        # The day's latest insights replace the earlier ones, whose figures are out of date.
        await db.execute(update(FinancialMemory).where(
            FinancialMemory.user_id == user_id, FinancialMemory.memory_type == "insight",
            FinancialMemory.key == key, FinancialMemory.deleted_at.is_(None),
        ).values(deleted_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.add_all(memories)
        await db.commit()

    except Exception:
        logger.warning("Copilot insights were not saved", exc_info=True)
