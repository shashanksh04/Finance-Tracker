import uuid
from sqlalchemy import Column, String, Boolean, DateTime, Numeric, Text, ForeignKey, JSON, Index, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_user_deleted_date", "user_id", "deleted_at", "date"),
        Index("ix_transactions_merchant_trgm", "merchant"),
        Index("ix_transactions_user_type", "user_id", "type"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_id = Column(String(36), ForeignKey("accounts.id"), nullable=False)
    # Where a transfer's money went; account_id is where it came from.
    to_account_id = Column(String(36), ForeignKey("accounts.id"), nullable=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    category_id = Column(String(36), ForeignKey("categories.id"), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)
    type = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    merchant = Column(String, nullable=True)
    date = Column(DateTime, nullable=False)
    is_recurring = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    recurring_id = Column(String(36), ForeignKey("recurring_transactions.id"), nullable=True)
    bill_id = Column(String(36), ForeignKey("bills.id"), nullable=True)
    auto_rule_id = Column(String(36), ForeignKey("category_rules.id"), nullable=True)
    notes = Column(Text, nullable=True)
    tags = Column(JSON, nullable=True)
    # Set when transaction_splits holds the categories; category_id is then empty.
    is_split = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    parent_split_id = Column(String(36), ForeignKey("transactions.id"), nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    account = relationship("Account", back_populates="transactions", foreign_keys=[account_id])
    to_account = relationship("Account", foreign_keys=[to_account_id])
    user = relationship("User", back_populates="transactions")
    category = relationship("Category", back_populates="transactions")
    recurring = relationship("RecurringTransaction", back_populates="transactions")
    bill = relationship("Bill", back_populates="transactions")
    parent_split = relationship("Transaction", back_populates="child_splits", remote_side="Transaction.id")
    child_splits = relationship("Transaction", back_populates="parent_split")
