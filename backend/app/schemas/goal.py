from pydantic import BaseModel, Field, FiniteFloat
from typing import Optional, List
from datetime import datetime, date

class GoalCreate(BaseModel):
    name: str = Field(..., max_length=200)
    target_amount: FiniteFloat = Field(..., gt=0)
    current_amount: FiniteFloat = 0
    deadline: Optional[date] = None
    category_id: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    monthly_contribution: Optional[FiniteFloat] = None
    notes: Optional[str] = None

class GoalUpdate(BaseModel):
    name: Optional[str] = None
    target_amount: Optional[FiniteFloat] = None
    current_amount: Optional[FiniteFloat] = None
    deadline: Optional[date] = None
    category_id: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    monthly_contribution: Optional[FiniteFloat] = None
    status: Optional[str] = None
    notes: Optional[str] = None

class GoalResponse(BaseModel):
    id: str
    name: str
    target_amount: float
    current_amount: float
    deadline: Optional[date] = None
    category_id: Optional[str] = None
    category_name: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    status: str
    monthly_contribution: Optional[float] = None
    notes: Optional[str] = None
    progress_percentage: float = 0
    days_remaining: Optional[int] = None
    suggested_monthly: Optional[float] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
