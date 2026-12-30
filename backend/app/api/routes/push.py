from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.routes.auth import limiter
from app.core import webpush
from app.core.database import get_db
from app.models.user import User
from app.services.push_service import PushService, is_push_service

router = APIRouter(prefix="/api/push", tags=["Notifications"])


class Device(BaseModel):
    endpoint: str = Field(..., max_length=2000)


class Subscription(Device):
    p256dh: str = Field(..., max_length=100)
    auth: str = Field(..., max_length=50)

    @field_validator("endpoint")
    @classmethod
    def _known_service(cls, value):
        if not is_push_service(value):
            raise ValueError("Not a supported notification service")
        return value

    @field_validator("p256dh")
    @classmethod
    def _valid_key(cls, value):
        webpush.device_key(value)
        return value

    @field_validator("auth")
    @classmethod
    def _valid_auth(cls, value):
        if len(webpush.unb64(value)) != 16:
            raise ValueError("Invalid notification secret")
        return value


@router.get("/key")
async def public_key(user: User = Depends(get_current_user)):
    return {"key": webpush.server_public_key()}


@router.post("/subscribe")
async def subscribe(body: Subscription, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await PushService(db).subscribe(user.id, body.endpoint, body.p256dh, body.auth)
    return {"message": "Notifications on"}


@router.post("/unsubscribe")
async def unsubscribe(body: Device, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # The endpoint is an unguessable address known only to the device itself.
    await PushService(db).unsubscribe(body.endpoint)
    return {"message": "Notifications off"}


@router.post("/test")
@limiter.limit("5/minute")
async def send_test(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    sent = await PushService(db).send(user.id, [
        {"title": "Finance Tracker", "body": "Notifications are working.", "url": "/alerts", "tag": "test"}])
    if not sent:
        raise HTTPException(status_code=502, detail="The notification could not be delivered")
    return {"sent": sent}
