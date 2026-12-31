import json
import logging
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import webpush
from app.models.alert import Alert
from app.models.push_subscription import PushSubscription

logger = logging.getLogger(__name__)

# The server posts to the address a browser hands it, so only real push services are allowed.
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")
PAGES = {
    "budget_exceeded": "/budgets", "bill_due": "/bills", "card_due": "/accounts", "goal_milestone": "/budgets", "account_low": "/bills",
    "unusual_spending": "/transactions", "recurring_failed": "/recurring", "monthly_summary": "/analysis",
}
MAX_SEPARATE = 3


def is_push_service(endpoint: str) -> bool:
    try:
        url = urlsplit(endpoint)
        return (url.scheme == "https" and url.port in (None, 443) and not url.username
                and any(url.hostname == h or (url.hostname or "").endswith("." + h) for h in PUSH_HOSTS))
    except ValueError:
        return False


def messages_for(alerts: list[Alert]) -> list[dict]:
    """One notification per alert, or a single summary when there are many."""
    if len(alerts) > MAX_SEPARATE:
        return [{"title": f"{len(alerts)} new alerts", "body": "; ".join(a.title for a in alerts)[:200], "url": "/alerts"}]
    return [{"title": a.title, "body": a.message[:300], "url": PAGES.get(a.type, "/alerts"), "tag": a.id} for a in alerts]


class PushService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def subscribe(self, user_id: str, endpoint: str, p256dh: str, auth: str) -> None:
        # A device belongs to whoever signed in on it last.
        await self.unsubscribe(endpoint)
        self.db.add(PushSubscription(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth))
        await self.db.flush()

    async def unsubscribe(self, endpoint: str) -> None:
        await self.db.execute(delete(PushSubscription).where(PushSubscription.endpoint == endpoint))

    async def send(self, user_id: str, messages: list[dict]) -> int:
        """Deliver to every device of the user; returns how many deliveries were accepted.

        Devices that no longer exist are forgotten. Other failures are only logged:
        the alert itself is still in the app.
        """
        if not messages:
            return 0
        devices = (await self.db.execute(
            select(PushSubscription).where(PushSubscription.user_id == user_id))).scalars().all()
        sent = 0
        async with httpx.AsyncClient(timeout=10) as client:
            for device in devices:
                for message in messages:
                    try:
                        response = await client.post(
                            device.endpoint, headers=webpush.headers(device.endpoint),
                            content=webpush.encrypt(json.dumps(message).encode(), device.p256dh, device.auth))
                    except Exception as exc:
                        logger.warning("Notification not sent: %s", type(exc).__name__)
                        break
                    if response.status_code in (404, 410):
                        await self.unsubscribe(device.endpoint)
                        break
                    if response.is_success:
                        sent += 1
                    else:
                        logger.warning("Notification refused with %s: %s", response.status_code, response.text[:200])
        return sent
