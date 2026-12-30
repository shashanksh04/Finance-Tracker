from pydantic import BaseModel, Field, FiniteFloat, model_validator
from typing import List, Optional
from datetime import datetime, date
from app.schemas.transaction import SplitShare, SplitShareResponse

class RecurringCreate(BaseModel):
    account_id: str
    to_account_id: Optional[str] = None  # transfers only
    category_id: Optional[str] = None
    amount: Optional[FiniteFloat] = Field(default=None, gt=0)
    pays_amount_due: bool = False  # a transfer to a card, for its amount due
    type: str = Field(..., pattern="^(income|expense|transfer)$")
    description: str = ""
    merchant: Optional[str] = None
    frequency: str = Field(..., pattern="^(daily|weekly|biweekly|monthly|quarterly|yearly)$")
    interval_value: int = Field(default=1, ge=1, le=365)
    next_date: date
    end_date: Optional[date] = None
    # Shares by category, adding up to amount; category_id is then ignored.
    splits: Optional[List[SplitShare]] = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _amount_or_amount_due(self):
        if self.pays_amount_due:
            if self.type != "transfer":
                raise ValueError("Only a transfer can pay a card's amount due")
            self.amount = 0
        elif self.amount is None:
            raise ValueError("Enter an amount")
        return self

class RecurringUpdate(BaseModel):
    account_id: Optional[str] = None
    to_account_id: Optional[str] = None
    category_id: Optional[str] = None
    amount: Optional[FiniteFloat] = Field(default=None, gt=0)
    pays_amount_due: Optional[bool] = None
    description: Optional[str] = Field(default=None, max_length=500)
    merchant: Optional[str] = Field(default=None, max_length=120)
    frequency: Optional[str] = Field(default=None, pattern="^(daily|weekly|biweekly|monthly|quarterly|yearly)$")
    interval_value: Optional[int] = Field(default=None, ge=1, le=365)
    next_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: Optional[bool] = None
    # Left out: unchanged. Empty: no longer split.
    splits: Optional[List[SplitShare]] = Field(default=None, max_length=20)

class RecurringResponse(BaseModel):
    id: str
    account_id: str
    account_name: str = ""
    to_account_id: Optional[str] = None
    to_account_name: Optional[str] = None
    category_id: Optional[str] = None
    category_name: Optional[str] = None
    amount: float  # what is due now, when pays_amount_due
    pays_amount_due: bool = False
    type: str
    description: str
    merchant: Optional[str] = None
    frequency: str
    interval_value: int
    next_date: date
    end_date: Optional[date] = None
    is_active: bool
    splits: List[SplitShareResponse] = []
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
