import uuid
from sqlalchemy import Column, String, Boolean, Date, DateTime, Integer, Numeric, ForeignKey, text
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
    # Credit cards only; see services/card_statement.py.
    credit_limit = Column(Numeric(14, 2), nullable=True)
    statement_day = Column(Integer, nullable=True)
    due_days = Column(Integer, default=21, server_default=text("21"), nullable=False)
    min_payment_percent = Column(Numeric(5, 2), default=5, server_default=text("5"), nullable=False)
    # Figures typed in from the bank, for the statement that closed on statement_date.
    statement_date = Column(Date, nullable=True)
    statement_balance = Column(Numeric(14, 2), nullable=True)
    statement_min_payment = Column(Numeric(14, 2), nullable=True)
    statement_due_date = Column(Date, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="accounts")
    transactions = relationship("Transaction", back_populates="account", foreign_keys="Transaction.account_id")
    recurring_transactions = relationship("RecurringTransaction", back_populates="account", foreign_keys="RecurringTransaction.account_id")
