"""How a transaction moves account balances, shared by edits, sync and reports."""
from decimal import Decimal

from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction


def balance_effects(txn: Transaction | RecurringTransaction) -> dict[str, Decimal]:
    """Signed change `txn` makes to each account it touches.

    Income adds, expense subtracts, and a transfer moves money from
    `account_id` to `to_account_id`. The same rule holds for every account
    type: paying a card adds to its negative balance, bringing it toward zero.

    A transfer without a destination can only be an old synced row, from before
    transfers existed. Those never changed a balance, so they have no effect.
    """
    amount = Decimal(str(txn.amount or 0))
    if txn.type == "income":
        return {txn.account_id: amount}
    if txn.type == "expense":
        return {txn.account_id: -amount}
    if txn.type == "transfer" and txn.to_account_id:
        return {txn.account_id: -amount, txn.to_account_id: amount}
    return {}
