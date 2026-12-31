"""Every alert switch in Settings does what it says, and Copilot fails politely."""
import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.copilot import copilot_service
from app.copilot.copilot_service import UNAVAILABLE, CopilotService, StreamingCallbackHandler
from app.copilot.nodes.context_builder import make_context_builder
from app.copilot.tools.action_tools import make_action_tools
from app.copilot.tools.finance_tools import get_recent_transactions, get_spending_by_category
from app.models import Account, Alert, AlertPreference, Category, Goal, RecurringTransaction, User
from app.schemas.bill import BillPay
from app.schemas.category import CategoryMonthTotals
from app.schemas.copilot import CopilotRequest, ProposedAction
from app.services import alert_service
from app.services.alert_service import AlertService
from app.services.bill_service import BillService
from app.services.category_service import CategoryService
from app.services.recurring_service import RecurringService
from tests.test_home import TODAY, YESTERDAY, _bill, _put, _txn, db  # noqa: F401

pytestmark = pytest.mark.asyncio

LONG_AGO = TODAY - timedelta(days=30)


async def _alerts(db, atype):
    return [a for a in await AlertService(db).generate_alerts("me") if a.type == atype]


class TestLowBalance:
    async def test_only_checking_and_once(self, db):
        await _put(db, Account(id="cash", user_id="me", name="Cash", type="cash", balance=0))
        assert await _alerts(db, "account_low") == []
        (await db.get(Account, "mine")).balance = 99
        (alert,) = await _alerts(db, "account_low")
        assert (alert.title, alert.message, alert.severity) == ("Checking is running low", "It has $99.00 left.", "warning")
        assert await _alerts(db, "account_low") == []

    async def test_uses_the_chosen_amount(self, db):
        svc = AlertService(db)
        await svc.update_preference("me", "account_low", True, 1500)
        assert len(await _alerts(db, "account_low")) == 1

    async def test_zero_means_only_below_zero(self, db):
        await AlertService(db).update_preference("me", "account_low", True, 0)
        (await db.get(Account, "mine")).balance = 5
        assert await _alerts(db, "account_low") == []


class TestUnusualSpending:
    async def _usual(self, db, times=5):
        for i in range(times):
            await _txn(db, 20, LONG_AGO - timedelta(days=i))

    async def test_needs_history_and_a_big_difference(self, db):
        await self._usual(db, 4)
        await _txn(db, 200, YESTERDAY, merchant="Bistro")
        assert await _alerts(db, "unusual_spending") == []
        await _txn(db, 20, LONG_AGO - timedelta(days=9))
        await _txn(db, 59, YESTERDAY, merchant="Deli")
        (alert,) = await _alerts(db, "unusual_spending")
        assert alert.title == "Bistro: $200.00" and "$20.00 is typical" in alert.message
        assert await _alerts(db, "unusual_spending") == []

    async def test_ignores_planned_and_old_purchases(self, db):
        await self._usual(db)
        await _txn(db, 500, TODAY + timedelta(days=2))
        await _txn(db, 500, TODAY - timedelta(days=10))
        assert await _alerts(db, "unusual_spending") == []


class TestMonthlySummary:
    @pytest.mark.parametrize("day,expected", [(3, 1), (20, 0)])
    async def test_early_in_the_next_month(self, db, monkeypatch, day, expected):
        now = date(TODAY.year - 1, 5, day)
        monkeypatch.setattr(alert_service, "date", SimpleNamespace(today=lambda: now, fromisoformat=date.fromisoformat))
        await _txn(db, 40, date(TODAY.year - 1, 4, 10))
        await _txn(db, 100, date(TODAY.year - 1, 4, 11), type="income", category_id=None)
        found = await _alerts(db, "monthly_summary")
        assert len(found) == expected
        if found:
            assert (found[0].title, found[0].message) == ("Your April summary", "$100.00 came in and $40.00 went out. You kept $60.00.")
            assert await _alerts(db, "monthly_summary") == []


class TestOthers:
    async def test_bill_is_due_then_overdue(self, db):
        bill = await _bill(db, 60, TODAY + timedelta(days=1))
        bill.name = "Internet"
        assert [a.title for a in await _alerts(db, "bill_due")] == ["Internet is due"]
        bill.due_date = YESTERDAY
        (late,) = await _alerts(db, "bill_due")
        assert late.title == "Internet is overdue" and late.message.startswith("$60.00 was due ")

    async def test_paying_a_bill_clears_its_alert(self, db):
        bill = await _bill(db, 60, YESTERDAY)
        svc = AlertService(db)
        assert len(await _alerts(db, "bill_due")) == 1
        await BillService(db).pay("me", bill.id, BillPay(paid_date=TODAY))
        assert await svc.get_alerts("me") == []
        await BillService(db).unpay("me", bill.id)
        assert [a.title for a in await _alerts(db, "bill_due")] == ["Power is overdue"]

    async def test_goal_reached(self, db):
        await _put(db, Goal(user_id="me", name="Trip", target_amount=10, current_amount=10))
        assert [a.title for a in await _alerts(db, "goal_milestone")] == ["Goal reached: Trip"]
        assert await _alerts(db, "goal_milestone") == []

    @pytest.mark.parametrize("on", [True, False])
    async def test_paused_repeating_payment(self, db, on):
        await AlertService(db).update_preference("me", "recurring_failed", on)
        item = await _put(db, RecurringTransaction(user_id="me", account_id="theirs", amount=5, type="expense", description="Gym", frequency="monthly", interval_value=1, next_date=TODAY))
        svc = RecurringService(db)
        assert await svc.process_due() == [] and not item.is_active
        assert [a.title for a in svc.alerts] == (["Gym was paused"] if on else [])

    async def test_switches(self, db):
        await _put(db, User(id="new", email="n@example.com", password_hash="x", full_name="n"))
        svc = AlertService(db)
        await db.flush()
        assert [p.alert_type for p in await svc.get_preferences("new")] == alert_service.ALERT_TYPES
        with pytest.raises(HTTPException):
            await svc.update_preference("new", "spending_limit", True)

    async def test_a_type_saved_twice_shows_once_and_switches_off(self, db):
        db.add_all([AlertPreference(user_id="me", alert_type="bill_due", enabled=True) for _ in range(2)])
        await _bill(db, 60, TODAY)
        svc = AlertService(db)
        await svc.update_preference("me", "bill_due", False)
        prefs = [p for p in await svc.get_preferences("me") if p.alert_type == "bill_due"]
        assert [p.enabled for p in prefs] == [False]
        assert await svc.generate_alerts("me") == []

    async def test_mark_all_read_is_only_mine(self, db):
        for uid in ("me", "me", "other"):
            db.add(Alert(user_id=uid, type="bill_due", title="t", message="m", severity="info"))
        await db.flush()
        svc = AlertService(db)
        assert await svc.mark_all_read("me") == 2
        db.expire_all()
        assert await svc.get_alerts("me", unread_only=True) == []
        assert len(await svc.get_alerts("other", unread_only=True)) == 1


async def test_category_month_totals(db):
    await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=0, currency="EUR"))
    await _put(db, Category(id="pay", user_id="me", name="Pay", type="income"))
    await _txn(db, 10)
    await _txn(db, 5)
    await _txn(db, 70, account_id="euro")
    await _txn(db, 70, TODAY + timedelta(days=1))
    await _txn(db, 900, type="income", category_id="pay")
    got = CategoryMonthTotals.model_validate(await CategoryService(db).month_totals("me", "USD")).model_dump()
    assert got == {"currency": "USD", "totals": {"food": {"amount": 15, "count": 2}, "pay": {"amount": 900, "count": 1}}}


class TestCopilot:
    async def _events(self, db, monkeypatch, run):
        monkeypatch.setattr(copilot_service, "create_llm", lambda callbacks=None: callbacks[0])
        monkeypatch.setattr(copilot_service, "build_copilot_graph", lambda _db, user, handler: SimpleNamespace(ainvoke=lambda state: run(handler, state)))
        monkeypatch.setattr(copilot_service, "run_insights", lambda *a: asyncio.sleep(0))
        svc = CopilotService(db, user=await db.get(User, "me"))
        return [json.loads(e[6:]) for e in [e async for e in svc.chat_stream("me", CopilotRequest(message="hi"))]]

    async def test_errors_are_not_shown_raw(self, db, monkeypatch):
        async def run(handler, state):
            raise RuntimeError("secret table name")
        events = await self._events(db, monkeypatch, run)
        assert events[-1] == {"type": "error", "content": UNAVAILABLE}
        assert "secret" not in json.dumps(events)

    async def test_only_the_answer_is_shown(self, db, monkeypatch):
        async def run(handler, state):
            await handler.on_chat_model_start({}, [], run_id=1, metadata={"langgraph_node": "supervisor"})
            await handler.on_llm_new_token('{"next_node"', run_id=1)
            await handler.on_chat_model_start({}, [], run_id=2, metadata={"langgraph_node": "advisor"})
            await handler.on_llm_new_token("Hello", run_id=2)
            return {**state, "final_response": "Hello there"}
        events = await self._events(db, monkeypatch, run)
        assert [e["content"] for e in events if e["type"] == "token"] == ["Hello"]
        assert [e["content"] for e in events if e["type"] == "reply"] == ["Hello there"]
        assert events[-1]["type"] == "done"

    async def test_figures_are_in_one_currency(self, db):
        await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=7, currency="EUR"))
        await _txn(db, 10)
        await _txn(db, 500, account_id="euro")
        user = await db.get(User, "me")
        got = await get_spending_by_category(db, "me", user)
        assert (got["total"], got["currency"], got["currencies_left_out"]) == (10, "USD", ["EUR"])
        assert {t["formatted"] for t in (await get_recent_transactions(db, "me", user))["transactions"]} == {"$10.00", "€500.00"}
        context = (await make_context_builder(db, user)({"user_id": "me", "message": "hi"}))["financial_context"]
        assert "expenses $10.00" in context and "Euro (checking): balance 7.00 EUR" in context

    async def test_unknown_names_are_not_guessed(self, db):
        proposed = []
        create = {t.name: t for t in make_action_tools(db, "me", await db.get(User, "me"), proposed)}["create_transaction"]
        for wrong in ({"account_name": "Amex"}, {"category_name": "Golf"}):
            assert (await create.ainvoke({"description": "x", "amount": 5, **wrong})).startswith("Error: no ")
        assert proposed == []
        await create.ainvoke({"description": "Lunch", "amount": 5, "account_name": "visa", "category_name": "food"})
        assert (proposed[0]["payload"]["account_id"], proposed[0]["payload"]["category_id"]) == ("visa", "food")

    async def test_confirm_card_says_what_will_happen(self, db):
        await _put(db, Account(id="euro", user_id="me", name="Euro", type="checking", balance=7, currency="EUR"))
        txn = await _txn(db, 12, description="Tea", account_id="euro")
        bill = await _bill(db, 60, TODAY)
        proposed = []
        tools = {t.name: t for t in make_action_tools(db, "me", await db.get(User, "me"), proposed)}
        for name, args in (
            ("create_transaction", {"description": "Lunch", "amount": 5, "account_name": "Euro", "date": "2026-03-04"}),
            ("create_transaction", {"description": "Move", "amount": 5, "type": "transfer", "account_name": "Checking", "to_account_name": "Visa"}),
            ("update_transaction", {"id": txn.id, "amount": 9, "category_name": "Food"}),
            ("delete_transaction", {"id": txn.id}),
            ("create_budget", {"amount": 50, "period": "weekly", "category_name": "Food"}),
            ("create_goal", {"name": "Trip", "target_amount": 900, "deadline": "2030-05-01"}),
            ("create_category", {"name": "Pets"}),
            ("create_account", {"name": "Loan", "type": "loan", "balance": -5, "currency": "gbp"}),
            ("mark_bill_paid", {"name": "power"}),
        ):
            assert (await tools[name].ainvoke(args)).startswith("Proposed"), name
        cards = [ProposedAction.model_validate(a) for a in proposed]
        shown = [(c.title, c.amount, {d["label"]: d["value"] for d in c.details}) for c in cards]
        assert shown[0] == ("Lunch", "-€5.00", {"Category": "None yet", "Paid with": "Euro", "Date": "Wed, Mar 4, 2026"})
        assert shown[1][1] == "$5.00" and (shown[1][2]["From"], shown[1][2]["To"]) == ("Checking", "Visa")
        assert shown[2] == ("Tea", "€12.00", {"New amount": "€9.00", "New category": "Food"})
        assert shown[3][:2] == ("Tea", "€12.00")
        assert shown[4] == ("Food budget", "$50.00", {"Repeats": "Every week"})
        assert shown[5] == ("Trip", "$900.00", {"Save it by": "Wed, May 1, 2030"})
        assert shown[7][1] == "-£5.00" and cards[8].payload == {"id": bill.id}

    async def test_a_date_that_cannot_be_read_is_not_guessed(self, db):
        proposed = []
        tools = {t.name: t for t in make_action_tools(db, "me", await db.get(User, "me"), proposed)}
        assert "YYYY-MM-DD" in await tools["create_transaction"].ainvoke({"description": "x", "amount": 5, "date": "yesterday"})
        assert proposed == []


async def test_handler_without_metadata_still_streams():
    queue = asyncio.Queue()
    await StreamingCallbackHandler(queue).on_llm_new_token("x")
    assert queue.get_nowait() == ("token", "x")
