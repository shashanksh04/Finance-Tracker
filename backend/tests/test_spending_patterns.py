"""Worth knowing: price rises, new monthly charges and climbing categories, without false alarms."""
from datetime import date, datetime

import pytest

from app.models import Account
from app.schemas.analysis import SpendingPatternsResponse
from app.services.spending_patterns import SpendingPatterns, name_key
from tests.test_home import _put, _recurring, _txn, db  # noqa: F401

pytestmark = pytest.mark.asyncio

START, UNTIL = date(2026, 6, 1), date(2026, 6, 21)


def _day(month, day=10):
    return date(2026, month, day)


async def _find(db, start=START, until=UNTIL, accounts=("mine",)):
    found = await SpendingPatterns(db).find("me", list(accounts), start, until)
    return SpendingPatternsResponse.model_validate(found).model_dump()


async def _charges(db, amounts, last=6, name="Netflix", **kw):
    """One charge a month, the last of them in `last`."""
    for i, amount in enumerate(reversed(amounts)):
        await _txn(db, amount, _day(last - i), description=name, **kw)


async def _history(db):
    await _txn(db, 1, date(2025, 6, 1), description="First ever", category_id=None)


class TestPriceRises:
    async def test_a_steady_charge_that_went_up(self, db):
        await _charges(db, [15.49, 15.49, 15.49, 17.99])
        got = await _find(db)
        assert [(r["name"], r["before"], r["amount"], r["date"]) for r in got["price_rises"]] == [("Netflix", 15.49, 17.99, _day(6))]
        assert got["new_charges"] == []

    async def test_only_in_the_period_it_happened(self, db):
        await _charges(db, [10, 10, 12, 12])
        assert (await _find(db))["price_rises"] == []
        assert (await _find(db, date(2026, 5, 1), date(2026, 6, 1)))["price_rises"][0]["amount"] == 12
        assert (await _find(db, date(2026, 4, 1)))["price_rises"][0]["before"] == 10

    @pytest.mark.parametrize("amounts", [
        [40, 52, 47, 61],    # a bill that is never the same
        [10, 10, 10, 9],     # down
        [10, 10, 10, 10.1],  # a rounding difference
        [10, 10, 10, 35],    # another kind of purchase
        [10, 12],            # not enough to call it steady
    ])
    async def test_no_false_alarm(self, db, amounts):
        await _charges(db, amounts)
        assert (await _find(db))["price_rises"] == []

    async def test_same_amounts_on_irregular_days_are_not_a_subscription(self, db):
        for day, amount in ((1, 5), (3, 5), (12, 6)):
            await _txn(db, amount, _day(6, day), description="Coffee")
        assert (await _find(db))["price_rises"] == []

    async def test_a_cancelled_one_is_left_out(self, db):
        await _charges(db, [10, 10, 12], last=4)
        assert (await _find(db, date(2026, 4, 1)))["price_rises"] == []

    async def test_bank_names_with_changing_numbers_are_one_charge(self, db):
        assert name_key("NETFLIX.COM 8841") == name_key("Netflix.com #12") == "netflix com"
        for i, amount in enumerate((10, 10, 12)):
            await _txn(db, amount, _day(4 + i), description=f"NETFLIX.COM {i}77")
        assert len((await _find(db))["price_rises"]) == 1


class TestNewCharges:
    async def test_second_charge_a_month_later(self, db):
        await _history(db)
        await _charges(db, [12.99, 12.99], name="Hulu")
        got = (await _find(db))["new_charges"]
        assert [(c["name"], c["amount"], c["since"]) for c in got] == [("Hulu", 12.99, _day(5))]

    async def test_not_in_the_first_weeks_of_records(self, db):
        await _charges(db, [12.99, 12.99], name="Hulu")
        assert (await _find(db))["new_charges"] == []

    async def test_not_what_the_user_set_up(self, db):
        await _history(db)
        await _recurring(db, 12.99, description="HULU")
        await _charges(db, [12.99, 12.99], name="Hulu")
        assert (await _find(db))["new_charges"] == []

    @pytest.mark.parametrize("amounts", [[12.99], [12.99, 13.5], [9, 9, 9, 9]])
    async def test_no_false_alarm(self, db, amounts):
        """Once only, not the same amount, or already going for months."""
        await _history(db)
        await _charges(db, amounts, name="Shop")
        assert (await _find(db))["new_charges"] == []

    async def test_deleted_and_other_currencies_are_left_out(self, db):
        await _history(db)
        await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=0, currency="EUR"))
        await _charges(db, [5, 5], name="Ici", account_id="euro")
        await _charges(db, [6, 6], name="Gone", deleted_at=datetime(2026, 6, 15))
        assert (await _find(db))["new_charges"] == []


class TestClimbing:
    async def test_three_rises_in_a_row(self, db):
        for month, amount in ((2, 100), (3, 130), (4, 150), (5, 190), (6, 5)):
            await _txn(db, amount, _day(month, 3))
        got = (await _find(db))["climbing"]
        assert [(c["name"], c["first_month"], c["first_amount"], c["last_month"], c["last_amount"]) for c in got] == [
            ("Food", date(2026, 2, 1), 100, date(2026, 5, 1), 190)]
        # Looking back at May, May itself is the last finished month.
        assert (await _find(db, date(2026, 5, 1), date(2026, 6, 1)))["climbing"][0]["last_month"] == date(2026, 5, 1)

    @pytest.mark.parametrize("amounts", [(100, 130, 120, 190), (100, 101, 102, 103), (0, 130, 150, 190)])
    async def test_no_false_alarm(self, db, amounts):
        await _history(db)
        for month, amount in enumerate(amounts, 2):
            if amount:
                await _txn(db, amount, _day(month, 3))
        assert (await _find(db))["climbing"] == []

    async def test_a_partly_recorded_first_month_is_not_a_low_one(self, db):
        for month, amount in ((2, 20), (3, 130), (4, 150), (5, 190)):
            await _txn(db, amount, _day(month, 25))
        assert (await _find(db))["climbing"] == []

    async def test_nothing_recorded(self, db):
        assert await _find(db) == {"price_rises": [], "new_charges": [], "climbing": []}
