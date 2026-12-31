"""Upcoming: the same forecast as Home, and bills that take money out when paid."""
from datetime import timedelta
from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile

from app.core.config import settings
from app.models import Account
from app.schemas.analysis import UpcomingItem, UpcomingResponse
from app.schemas.bill import BillPay, BillResponse, BillUploadResponse
from app.services.analysis_service import AnalysisService
from app.services.bill_service import BillService
from app.services.home_service import DAYS_AHEAD
from app.services.ocr_service import OCRService
from app.services.upcoming_service import UpcomingService
from tests.test_home import SOON, TODAY, YESTERDAY, _bill, _home, _put, _recurring, _txn, db  # noqa: F401

pytestmark = pytest.mark.asyncio


async def _upcoming(db, days=DAYS_AHEAD, account_id=None, currency="USD"):
    return UpcomingResponse.model_validate(await UpcomingService(db).get_upcoming("me", currency, days, account_id)).model_dump()


async def _planned(db, start, end):
    return [UpcomingItem.model_validate(i) for i in await UpcomingService(db).get_planned("me", start, end)]


async def _balance(db, account_id="mine"):
    account = await db.get(Account, account_id)
    await db.refresh(account)
    return float(account.balance)


class TestTimeline:
    async def test_same_figures_as_home(self, db):
        visa = await db.get(Account, "visa")
        visa.statement_day, visa.due_days = YESTERDAY.day, 11
        late = await _bill(db, 60, YESTERDAY)
        await _bill(db, 100)
        await _recurring(db, 500, SOON, type="income", description="Paycheck")
        covered, timeline = (await _home(db))["covered"], await _upcoming(db)
        for field in ("balance_now", "lowest", "points", "account_names", "until"):
            assert timeline[field] == covered[field]
        assert (timeline["coming_in"], timeline["going_out"]) == (500, 460)
        assert [(i["name"], i["date"], i["balance"]) for i in timeline["items"]] == [
            ("Power", YESTERDAY, 940), ("Paycheck", SOON, 1440), ("Power", SOON, 1340),
            ("Visa payment", TODAY + timedelta(days=10), 1040),
        ]
        first, paycheck, _, card = timeline["items"]
        assert (first["bill_id"], card["kind"], card["card_id"]) == (late.id, "card", "visa")
        assert (paycheck["frequency"], paycheck["account_name"], paycheck["currency"]) == ("monthly", "Checking", "USD")

    async def test_one_account_shows_only_its_own_plans(self, db):
        await _bill(db, 100)
        await _recurring(db, 200, type="transfer", to_account_id="saved")
        saved = await _upcoming(db, account_id="saved")
        assert [i["amount"] for i in saved["items"]] == [200] and saved["points"][-1]["balance"] == 700
        for account_id in ("visa", "theirs", "gone"):
            with pytest.raises(HTTPException):
                await _upcoming(db, account_id=account_id)

    async def test_bills_show_without_a_cash_account(self, db):
        for account_id in ("mine", "saved"):
            (await db.get(Account, account_id)).is_archived = True
        await _bill(db, 100)
        timeline = await _upcoming(db)
        assert (timeline["balance_now"], timeline["going_out"], timeline["items"][0]["balance"]) == (None, 100, None)

    async def test_payment_scheduled_for_a_bill_still_counts(self, db):
        bill = await _bill(db, 100)
        await _txn(db, 90, SOON, bill_id=bill.id)
        (await db.get(Account, "mine")).balance = 910  # a balance includes what is scheduled
        timeline = await _upcoming(db)
        assert (timeline["balance_now"], timeline["lowest"]["balance"]) == (1000, 910)
        assert (await AnalysisService(db).get_cashflow_projection("me", 14))["total_outflow"] == 90


class TestCalendar:
    async def test_everything_planned_in_any_currency(self, db):
        await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=0, currency="EUR"))
        await _bill(db, 60, YESTERDAY)
        await _recurring(db, 40, account_id="euro")
        await _recurring(db, 200, type="transfer", account_id="saved", to_account_id="mine", description="Move")
        await _txn(db, 9, SOON)
        items = await _planned(db, YESTERDAY, SOON)
        assert [(i.name, i.date, i.amount, i.currency) for i in items] == [
            ("Power", YESTERDAY, -60, None), ("Rent", SOON, -40, "EUR"), ("Move", SOON, -200, "USD")]
        assert await _planned(db, YESTERDAY - timedelta(days=9), YESTERDAY - timedelta(days=5)) == []

    async def test_card_payment_shows_once(self, db):
        visa = await db.get(Account, "visa")
        visa.statement_day, visa.due_days = YESTERDAY.day, 11
        due = TODAY + timedelta(days=10)
        assert [(i.kind, i.amount) for i in await _planned(db, TODAY, due)] == [("card", -300)]
        await _recurring(db, 0, SOON, type="transfer", to_account_id="visa", pays_amount_due=True)
        assert [(i.kind, i.amount, i.pays_amount_due) for i in await _planned(db, TODAY, due)] == [("transfer", -300, True)]


class TestPayingBills:
    async def test_pay_and_undo(self, db):
        bill = await _bill(db, 100, category_id="food")
        service = BillService(db)
        paid = BillResponse.model_validate(await service.pay("me", bill.id, BillPay(account_id="mine", paid_date=TODAY, amount=110)))
        assert (paid.is_paid, paid.paid_date, paid.paid_from, await _balance(db)) == (True, TODAY, "Checking", 890)
        assert (await service.get_all("me"))[0]["paid_from"] == "Checking"
        with pytest.raises(HTTPException) as twice:
            await service.pay("me", bill.id, BillPay(account_id="mine", paid_date=TODAY))
        assert twice.value.status_code == 409 and await _balance(db) == 890
        undone = await service.unpay("me", bill.id)
        assert (undone["is_paid"], undone["paid_date"], undone["paid_from"], await _balance(db)) == (False, None, None, 1000)

    async def test_already_in_transactions(self, db):
        bill = await _bill(db, 100)
        paid = await BillService(db).pay("me", bill.id, BillPay(paid_date=TODAY))
        assert (paid["is_paid"], paid["paid_from"], await _balance(db)) == (True, None, 1000)

    async def test_only_with_your_own_bill_and_account(self, db):
        bill = await _bill(db, 100)
        for user_id, account_id in (("me", "theirs"), ("other", "theirs")):
            with pytest.raises(HTTPException) as error:
                await BillService(db).pay(user_id, bill.id, BillPay(account_id=account_id, paid_date=TODAY))
            assert error.value.status_code == 404
        assert (bill.is_paid, await _balance(db, "theirs")) == (False, 9)

    async def test_attaching_a_file(self, db, monkeypatch, tmp_path):
        async def read(_path):
            return "Total due $25.00"
        monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
        monkeypatch.setattr(OCRService, "extract_text", read)
        bill = await _bill(db, 100)
        saved = await BillService(db).upload_file("me", bill.id, UploadFile(BytesIO(b"photo"), filename="bill.png"))
        assert BillUploadResponse.model_validate(saved).file_path.endswith(f"{bill.id}.png")
