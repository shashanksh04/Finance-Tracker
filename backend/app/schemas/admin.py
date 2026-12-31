from pydantic import BaseModel
from typing import List
from datetime import datetime


class DailyLoginCount(BaseModel):
    date: str
    count: int


class AdminUser(BaseModel):
    id: str
    full_name: str
    email: str

    class Config:
        from_attributes = True


class ResetLink(BaseModel):
    token: str
    minutes: int


class AdminStatsResponse(BaseModel):
    total_users: int
    today_logins: int
    daily_logins: List[DailyLoginCount]
