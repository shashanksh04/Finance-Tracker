from pydantic import BaseModel, Field, FiniteFloat
from typing import Optional
from datetime import datetime, date

class BillCreate(BaseModel):
    name: str
    amount: FiniteFloat = Field(..., gt=0)
    due_date: date
    category_id: Optional[str] = None
    notes: Optional[str] = None

class BillUpdate(BaseModel):
    name: Optional[str] = None
    amount: Optional[FiniteFloat] = None
    due_date: Optional[date] = None
    is_paid: Optional[bool] = None
    paid_date: Optional[date] = None
    category_id: Optional[str] = None
    notes: Optional[str] = None

class BillPay(BaseModel):
    paid_date: date
    # Left out when the payment is already in Transactions.
    account_id: Optional[str] = None
    # The bill's own amount unless a different one was paid.
    amount: Optional[FiniteFloat] = Field(default=None, gt=0, lt=1e12)

class BillResponse(BaseModel):
    id: str
    name: str
    amount: float
    due_date: date
    file_path: Optional[str] = None
    ocr_text: Optional[str] = None
    is_paid: bool
    paid_date: Optional[date] = None
    paid_from: Optional[str] = None  # the account, when paying it was recorded
    category_id: Optional[str] = None
    category_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class BillUploadResponse(BillResponse):
    extracted_amount: Optional[float] = None
    extracted_due_date: Optional[str] = None
    extracted_merchant: Optional[str] = None
    confidence: float = 0
