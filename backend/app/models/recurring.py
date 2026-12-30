import uuid
from datetime import date
from sqlalchemy import Column, String, Boolean, DateTime, Numeric, Integer, Text, Date, JSON, ForeignKey, Index, text
from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func
from app.core.database import Base


class RecurringTransaction(Base):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        Index("ix_recurring_next_active_deleted", "next_date", "is_active", "deleted_at"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    account_id = Column(String(36), ForeignKey("accounts.id"), nullable=False)
    # Where a transfer's money goes; account_id is where it comes from.
    to_account_id = Column(String(36), ForeignKey("accounts.id"), nullable=True)
    category_id = Column(String(36), ForeignKey("categories.id"), nullable=True)
    # [{category_id, amount}] when split; category_id above is then empty.
    splits = Column(JSON(none_as_null=True), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)
    # A card payment for whatever its statement asks for; amount is then 0.
    pays_amount_due = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    type = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    merchant = Column(String, nullable=True)
    frequency = Column(String, nullable=False)
    interval_value = Column(Integer, default=1, server_default=text("1"), nullable=False)
    next_date = Column(Date, nullable=False)
    # Day of month the schedule is meant for, so the 31st survives a short
    # month. NULL (rows older than this column) means next_date's own day.
    anchor_day = Column(Integer, nullable=True)
    end_date = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="recurring_transactions")
    account = relationship("Account", back_populates="recurring_transactions", foreign_keys=[account_id])
    to_account = relationship("Account", foreign_keys=[to_account_id])
    category = relationship("Category", back_populates="recurring_transactions")
    transactions = relationship("Transaction", back_populates="recurring")
    bills = relationship("Bill", back_populates="recurring")

    @validates("next_date")
    def _reset_anchor_day(self, _key, value):
        """Picking a new date picks a new day; re-saving the same date does not."""
        if value != self.next_date:
            self.anchor_day = value.day if isinstance(value, date) else None
        return value
