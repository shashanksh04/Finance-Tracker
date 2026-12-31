"""Password reset links, and emailing them."""
import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from html import escape

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session_factory
from app.core.redis import get_redis
from app.core.security import RESET_LINK_MINUTES, create_reset_token
from app.models.user import User

logger = logging.getLogger(__name__)
EMAILS_PER_HOUR = 3  # to one person, whoever asks


async def people_with_email(db: AsyncSession, email: str) -> list[User]:
    """Usually one, but older accounts can differ only in capital letters."""
    return list((await db.execute(select(User).where(
        func.lower(User.email) == email.strip().lower(), User.deleted_at.is_(None), User.is_active.is_(True)))).scalars())


def reset_url(user: User) -> str:
    # From the settings and never from the request, which could name someone else's site.
    # After the # so that it never reaches the server's logs.
    site = (settings.cors_origins_list or ["http://localhost"])[0]
    return f"{site}/reset-password#{create_reset_token(user)}"


def _message(user: User) -> EmailMessage:
    url = reset_url(user)
    note = f"The link works once, for {RESET_LINK_MINUTES} minutes. If you didn't ask for it, ignore this email and your password stays the same."
    message = EmailMessage()
    message["Subject"] = "Reset your Finance password"
    message["From"] = settings.MAIL_FROM or settings.SMTP_USER
    message["To"] = user.email
    message.set_content(f"Choose a new password for your Finance account:\n\n{url}\n\n{note}\n")
    # As a proper link too: mail apps can cut a long address short when they turn plain text into one.
    message.add_alternative(
        f'<p>Choose a new password for your Finance account:</p><p><a href="{escape(url)}">Choose a new password</a></p><p>{escape(note)}</p>',
        subtype="html")
    return message


def _deliver(message: EmailMessage) -> None:
    secure = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20, context=secure)
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20)
    with server:
        if settings.SMTP_PORT != 465:
            server.starttls(context=secure)  # stops here rather than send the password unprotected
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(message)


async def send_reset_email(user: User) -> None:
    await asyncio.to_thread(_deliver, _message(user))


async def _may_send(user: User) -> bool:
    redis = await get_redis()
    key = f"reset_emails:{user.id}"
    sent = await redis.incr(key)
    if sent == 1:
        await redis.expire(key, 3600)
    return sent <= EMAILS_PER_HOUR


async def email_reset_link(email: str) -> None:
    """Runs after the reply, so neither its words nor its speed say whether the account exists."""
    try:
        async with async_session_factory() as db:
            people = await people_with_email(db, email)
        for user in people:
            if await _may_send(user):
                await send_reset_email(user)
    except Exception:
        logger.exception("A password reset email could not be sent")
