import uuid
from sqlalchemy import Column, String, Boolean, DateTime, Numeric, ForeignKey, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class Account(Base):
    __tablename__ = "accounts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)
    balance = Column(Numeric(14, 2), default=0, server_default=text("0"), nullable=False)
    currency = Column(String, default="USD", server_default=text("'USD'"), nullable=False)
    icon = Column(String, nullable=True)
    color = Column(String, nullable=True)
    is_archived = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="accounts")
    transactions = relationship("Transaction", back_populates="account", foreign_keys="Transaction.account_id")
    recurring_transactions = relationship("RecurringTransaction", back_populates="account")
