"""Print a link for someone who forgot their password, admins included.

    docker compose exec app python -m app.reset_password you@example.com

With --email it is emailed instead, which also checks the email settings.
"""
import asyncio
import smtplib
import sys

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session_factory
from app.core.security import RESET_LINK_MINUTES
from app.services.reset_email import people_with_email, reset_url, send_reset_email


async def reset_link(db: AsyncSession, email: str, by_email: bool = False) -> str:
    found = await people_with_email(db, email)
    if len(found) != 1:
        raise SystemExit(f"{len(found) or 'No'} accounts use {email}.")
    user = found[0]
    if by_email:
        if not settings.can_email:
            raise SystemExit("Email isn't set up. Add SMTP_USER and SMTP_PASSWORD to .env, then restart the app.")
        try:
            await send_reset_email(user)
        except smtplib.SMTPAuthenticationError:
            raise SystemExit("The email account refused SMTP_USER or SMTP_PASSWORD. Gmail needs an app password, not your usual one.")
        except (OSError, smtplib.SMTPException) as e:
            raise SystemExit(f"The email could not be sent: {e}")
        return f"Sent a reset link to {user.email}. If it doesn't arrive, check spam."
    return (
        f"Open this to choose a new password for {user.email}:\n\n{reset_url(user)}\n\n"
        f"It works once, for {RESET_LINK_MINUTES} minutes. Anyone with it can get into the account, so keep it private."
    )


async def _main(email: str, by_email: bool) -> None:
    async with async_session_factory() as db:
        print(await reset_link(db, email, by_email))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--email"]
    if len(args) != 1:
        raise SystemExit("Usage: python -m app.reset_password <email> [--email]")
    asyncio.run(_main(args[0], "--email" in sys.argv))
