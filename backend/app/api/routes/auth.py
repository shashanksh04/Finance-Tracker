from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from slowapi import Limiter
from slowapi.util import get_remote_address
from app.core.database import get_db
from app.api.deps import get_current_user, security_scheme
from app.models.user import User
from app.schemas.auth import UserCreate, UserLogin, TokenResponse, TokenRefresh, SignUpStatus, UserResponse, ChangePassword, ForgotPassword, ResetOptions, ResetPassword, UpdateProfile
from app.services.auth_service import AuthService
from app.services.reset_email import email_reset_link
from app.core.security import decode_token, blacklist_token
from app.core.config import settings

limiter = Limiter(key_func=get_remote_address, default_limits=["1000/minute"])

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.get("/sign-ups", response_model=SignUpStatus)
async def sign_ups(db: AsyncSession = Depends(get_db)):
    return {"open": await AuthService(db).sign_ups_open()}


@router.post("/register", response_model=TokenResponse)
@limiter.limit("5/minute")
async def register(request: Request, data: UserCreate, db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.register(data)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
async def login(request: Request, data: UserLogin, db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.login(data)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: TokenRefresh, db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.refresh_token(data.refresh_token)


@router.post("/logout")
async def logout(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security_scheme)):
    payload = decode_token(credentials.credentials)
    if payload:
        await blacklist_token(payload.jti, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    try:
        body = await request.json()
        refresh_token = body.get("refresh_token") if isinstance(body, dict) else None
        if refresh_token:
            r_payload = decode_token(refresh_token)
            if r_payload and r_payload.type == "refresh":
                await blacklist_token(r_payload.jti, settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400)
    except Exception:
        pass
    return {"message": "Logged out successfully"}


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(get_current_user)):
    return user


@router.put("/profile", response_model=UserResponse)
async def update_profile(data: UpdateProfile, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.update_profile(user.id, data)


@router.post("/change-password", response_model=TokenResponse)
@limiter.limit("5/minute")
async def change_password(request: Request, data: ChangePassword, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.change_password(user.id, data.current_password, data.new_password)


@router.get("/reset-options", response_model=ResetOptions)
async def reset_options():
    """Whether this site can email reset links."""
    return {"email": settings.can_email}


@router.post("/forgot-password")
@limiter.limit("5/minute")
async def forgot_password(request: Request, data: ForgotPassword, background: BackgroundTasks):
    if not settings.can_email:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="This site can't send email. Ask the person who runs it for a reset link.")
    background.add_task(email_reset_link, data.email)
    return {"message": "If that email has an account, a link is on its way."}


@router.post("/reset-password")
@limiter.limit("5/minute")
async def reset_password(request: Request, data: ResetPassword, db: AsyncSession = Depends(get_db)):
    await AuthService(db).reset_password(data.token, data.new_password)
    return {"message": "Password changed"}


@router.patch("/onboarding", response_model=UserResponse)
async def complete_onboarding(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = AuthService(db)
    return await service.complete_onboarding(user.id)
