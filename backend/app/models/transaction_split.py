import uuid
from sqlalchemy import Column, ForeignKey, Integer, Numeric, String
from app.core.database import Base


class TransactionSplit(Base):
    """One category's share of a split transaction. The shares add up to its amount."""
    __tablename__ = "transaction_splits"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    transaction_id = Column(String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = Column(String(36), ForeignKey("categories.id"), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)
    position = Column(Integer, nullable=False)
