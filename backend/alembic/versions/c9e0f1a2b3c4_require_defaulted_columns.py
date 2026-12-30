"""fill in and require columns the API always returns

Every column here has a default, but the database allowed NULL. One NULL made
the whole response fail, so the record (and any list containing it) could no
longer be read. This repairs existing rows and stops it happening again.

Revision ID: c9e0f1a2b3c4
Revises: b8d9e0f1a2b3
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c9e0f1a2b3c4'
down_revision: Union[str, None] = 'b8d9e0f1a2b3'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

# table -> column -> default, as SQL
DEFAULTS = {
    'users': {'is_active': 'true', 'is_verified': 'false', 'onboarding_completed': 'false'},
    'accounts': {'balance': '0', 'currency': "'USD'", 'is_archived': 'false'},
    'alert_preferences': {'enabled': 'true'},
    'categories': {'sort_order': '0'},
    'financial_memories': {'importance': '0.5'},
    'alerts': {'is_read': 'false', 'is_dismissed': 'false'},
    'budgets': {'is_active': 'true', 'rollover': 'false'},
    'category_rules': {'priority': '0', 'is_active': 'true'},
    'goals': {'current_amount': '0', 'status': "'active'"},
    'recurring_transactions': {'interval_value': '1', 'is_active': 'true'},
    'bills': {'is_paid': 'false'},
    'transactions': {'is_recurring': 'false', 'is_split': 'false'},
}
# Already had its server default before this migration.
HAD_DEFAULT = {('users', 'onboarding_completed')}


def upgrade() -> None:
    op.execute(
        "UPDATE accounts SET currency = users.settings->>'currency' "
        "FROM users WHERE users.id = accounts.user_id AND accounts.currency IS NULL"
    )
    for table, columns in DEFAULTS.items():
        for column, default in columns.items():
            op.execute(f'UPDATE {table} SET {column} = {default} WHERE {column} IS NULL')
            op.alter_column(table, column, nullable=False, server_default=sa.text(default))
        op.execute(f'UPDATE {table} SET created_at = COALESCE(updated_at, now()) WHERE created_at IS NULL')
        op.alter_column(table, 'created_at', nullable=False)


def downgrade() -> None:
    # The repaired values stay; only the rules are removed.
    for table, columns in DEFAULTS.items():
        for column in columns:
            if (table, column) in HAD_DEFAULT:
                op.alter_column(table, column, nullable=True)
            else:
                op.alter_column(table, column, nullable=True, server_default=None)
        op.alter_column(table, 'created_at', nullable=True)
