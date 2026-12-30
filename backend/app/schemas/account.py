from pydantic import BaseModel, Field, FiniteFloat
from typing import Optional
from datetime import datetime

class AccountCreate(BaseModel):
    name: str = Field(..., max_length=100)
    type: str = Field(default="checking", pattern="^(checking|savings|credit|investment|cash|loan|other)$")
    balance: FiniteFloat = 0
    currency: str = "USD"
    icon: Optional[str] = None
    color: Optional[str] = None

class AccountUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=100)
    type: Optional[str] = Field(default=None, pattern="^(checking|savings|credit|investment|cash|loan|other)$")
    currency: Optional[str] = Field(default=None, max_length=8)
    icon: Optional[str] = Field(default=None, max_length=32)
    color: Optional[str] = Field(default=None, max_length=16)
    is_archived: Optional[bool] = None
    # A new balance must come with the one it replaces, so a form opened before
    # a transaction was posted cannot overwrite that transaction's effect.
    balance: Optional[FiniteFloat] = Field(default=None, gt=-1e12, lt=1e12)
    expected_balance: Optional[FiniteFloat] = Field(default=None, gt=-1e12, lt=1e12)

class AccountResponse(BaseModel):
    id: str
    name: str
    type: str
    balance: float
    currency: str
    icon: Optional[str] = None
    color: Optional[str] = None
    is_archived: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class AccountSummary(AccountResponse):
    transaction_count: int = 0
    total_income: float = 0
    total_expenses: float = 0
