import re
from pydantic import AfterValidator, BaseModel, EmailStr, Field
from typing import Annotated, Optional
from datetime import datetime


def _strong_password(v: str) -> str:
    if not re.search(r"[A-Z]", v):
        raise ValueError("Password must contain at least one uppercase letter")
    if not re.search(r"[a-z]", v):
        raise ValueError("Password must contain at least one lowercase letter")
    if not re.search(r"\d", v):
        raise ValueError("Password must contain at least one digit")
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>~`_\-=+\[\];'\\|]", v):
        raise ValueError("Password must contain at least one special character")
    return v


NewPassword = Annotated[str, Field(min_length=8), AfterValidator(_strong_password)]


class UserCreate(BaseModel):
    email: EmailStr
    password: NewPassword
    full_name: str = Field(..., min_length=1, max_length=100)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class SignUpStatus(BaseModel):
    open: bool


class TokenRefresh(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool
    is_admin: bool = False
    is_verified: bool
    onboarding_completed: Optional[bool] = False
    created_at: datetime
    settings: Optional[dict] = None

    class Config:
        from_attributes = True


class ChangePassword(BaseModel):
    current_password: str
    new_password: NewPassword


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetOptions(BaseModel):
    email: bool


class ResetPassword(BaseModel):
    token: str
    new_password: NewPassword


class UpdateProfile(BaseModel):
    full_name: Optional[str] = None
    settings: Optional[dict] = None
