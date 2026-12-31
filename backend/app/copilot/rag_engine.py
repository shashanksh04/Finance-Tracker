from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from app.models.memory import FinancialMemory
from app.models.transaction import Transaction
from app.models.bill import Bill
from app.embeddings.embedding_service import EmbeddingService


class RAGEngine:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def retrieve(
        self,
        query: str,
        user_id: str,
        top_k: int = 5,
        min_score: float = 0.3,
    ) -> List[dict]:
        try:
            query_vec = await EmbeddingService.embed(query)
        except Exception:
            query_vec = []
        if not query_vec:
            return []

        results = await self._pgvector_search(query_vec, user_id, top_k, min_score)
        if results:
            return results

        return await self._in_memory_search(query_vec, user_id, top_k, min_score)

    async def _pgvector_search(
        self,
        query_vec: List[float],
        user_id: str,
        top_k: int,
        min_score: float,
    ) -> List[dict]:
        try:
            similarity = 1 - FinancialMemory.embedding_vector.cosine_distance(query_vec)
            # In its own savepoint, so that if it fails the other searches still work.
            async with self.db.begin_nested():
                result = await self.db.execute(
                    select(
                        FinancialMemory.id, FinancialMemory.key, FinancialMemory.value, FinancialMemory.context,
                        FinancialMemory.memory_type, FinancialMemory.importance, similarity.label("similarity"),
                    ).where(
                        FinancialMemory.user_id == user_id,
                        FinancialMemory.deleted_at.is_(None),
                        FinancialMemory.embedding_vector.is_not(None),
                        similarity >= min_score,
                    ).order_by(similarity.desc()).limit(top_k)
                )
                rows = result.all()
            return [
                {
                    "id": r.id,
                    "key": r.key,
                    "value": r.value,
                    "context": r.context,
                    "memory_type": r.memory_type,
                    "importance": r.importance,
                    "score": float(r.similarity),
                }
                for r in rows
            ]
        except Exception:
            return []

    async def _in_memory_search(
        self,
        query_vec: List[float],
        user_id: str,
        top_k: int,
        min_score: float,
    ) -> List[dict]:
        result = await self.db.execute(
            select(FinancialMemory).where(
                FinancialMemory.user_id == user_id,
                FinancialMemory.deleted_at.is_(None),
                FinancialMemory.embedding.isnot(None),
            )
        )
        memories = result.scalars().all()

        scored = []
        for mem in memories:
            if not mem.embedding:
                continue
            score = EmbeddingService.cosine_similarity(query_vec, mem.embedding)
            if score >= min_score:
                scored.append({
                    "id": mem.id,
                    "key": mem.key,
                    "value": mem.value,
                    "context": mem.context,
                    "memory_type": mem.memory_type,
                    "importance": mem.importance,
                    "score": score,
                })

        scored.sort(key=lambda x: (x["score"], x["importance"]), reverse=True)
        return scored[:top_k]

    async def hybrid_search(
        self,
        query: str,
        user_id: str,
        top_k: int = 5,
    ) -> List[dict]:
        semantic = await self.retrieve(query, user_id, top_k, min_score=0.0)
        seen_ids = {r["id"] for r in semantic}

        keyword_result = await self.db.execute(
            select(FinancialMemory).where(
                FinancialMemory.user_id == user_id,
                FinancialMemory.deleted_at.is_(None),
                or_(
                    FinancialMemory.value.ilike(f"%{query}%"),
                    FinancialMemory.context.ilike(f"%{query}%"),
                ),
            ).order_by(FinancialMemory.importance.desc()).limit(top_k)
        )
        keyword_rows = keyword_result.scalars().all()

        for mem in keyword_rows:
            if mem.id not in seen_ids:
                semantic.append({
                    "id": mem.id,
                    "key": mem.key,
                    "value": mem.value,
                    "context": mem.context,
                    "memory_type": mem.memory_type,
                    "importance": mem.importance,
                    "score": 0.5,
                })

        semantic.sort(key=lambda x: (x["score"], x["importance"]), reverse=True)
        return semantic[:top_k]

    def format_context(self, results: List[dict]) -> str:
        if not results:
            return ""
        parts = ["Relevant information from your financial history:"]
        for r in results:
            label = r.get("key", r.get("memory_type", "note"))
            val = r.get("value", "")
            if len(val) > 500:
                val = val[:500] + "..."
            parts.append(f"- [{label}]: {val}")
        return "\n".join(parts)
