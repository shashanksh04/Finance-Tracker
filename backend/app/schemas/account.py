from pydantic import BaseModel, Field, FiniteFloat
from typing import Optional
from datetime import date, datetime

class AccountCreate(BaseModel):
    name: str = Field(..., max_length=100)
    type: str = Field(default="checking", pattern="^(checking|savings|credit|investment|cash|loan|other)$")
    balance: FiniteFloat = 0
    currency: str = "USD"
    icon: Optional[str] = None
    color: Optional[str] = None
    credit_limit: Optional[FiniteFloat] = Field(default=None, gt=0, lt=1e12)
    statement_day: Optional[int] = Field(default=None, ge=1, le=31)
    # At most 28, so a payment is always due before the next statement replaces it.
    due_days: int = Field(default=21, ge=1, le=28)
    min_payment_percent: FiniteFloat = Field(default=5, gt=0, le=100)

class AccountUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=100)
    type: Optional[str] = Field(default=None, pattern="^(checking|savings|credit|investment|cash|loan|other)$")
    currency: Optional[str] = Field(default=None, max_length=8)
    icon: Optional[str] = Field(default=None, max_length=32)
    color: Optional[str] = Field(default=None, max_length=16)
    is_archived: Optional[bool] = None
    credit_limit: Optional[FiniteFloat] = Field(default=None, gt=0, lt=1e12)
    statement_day: Optional[int] = Field(default=None, ge=1, le=31)
    due_days: Optional[int] = Field(default=None, ge=1, le=28)
    min_payment_percent: Optional[FiniteFloat] = Field(default=None, gt=0, le=100)
    # A new balance must come with the one it replaces, so a form opened before
    # a transaction was posted cannot overwrite that transaction's effect.
    balance: Optional[FiniteFloat] = Field(default=None, gt=-1e12, lt=1e12)
    expected_balance: Optional[FiniteFloat] = Field(default=None, gt=-1e12, lt=1e12)

class StatementUpdate(BaseModel):
    """The bank's figures for one statement. Leave one out to have it calculated."""
    statement_date: date
    balance: Optional[FiniteFloat] = Field(default=None, ge=0, lt=1e12)
    min_payment: Optional[FiniteFloat] = Field(default=None, ge=0, lt=1e12)
    due_date: Optional[date] = None

class CardStatement(BaseModel):
    date: date
    due_date: date
    balance: float
    min_payment: float
    paid: float
    amount_due: float
    min_due: float
    is_entered: bool

class AccountResponse(BaseModel):
    id: str
    name: str
    type: str
    balance: float
    currency: str
    icon: Optional[str] = None
    color: Optional[str] = None
    is_archived: bool
    credit_limit: Optional[float] = None
    statement_day: Optional[int] = None
    due_days: int = 21
    min_payment_percent: float = 5
    statement: Optional[CardStatement] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class AccountSummary(AccountResponse):
    transaction_count: int = 0
    total_income: float = 0
    total_expenses: float = 0
