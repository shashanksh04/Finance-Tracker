"""add recurring transfers

Revision ID: b4d5e6f7a8c9
Revises: a3c4d5e6f7b8
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b4d5e6f7a8c9'
down_revision: Union[str, None] = 'a3c4d5e6f7b8'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('recurring_transactions', sa.Column('to_account_id', sa.String(36), nullable=True))
    op.create_foreign_key(
        'fk_recurring_transactions_to_account_id', 'recurring_transactions', 'accounts', ['to_account_id'], ['id'],
    )


def downgrade() -> None:
    # Older versions would post these as spending, so they are removed.
    op.execute("""
        UPDATE recurring_transactions SET is_active = false, deleted_at = COALESCE(deleted_at, now())
        WHERE type = 'transfer'
    """)
    op.drop_constraint('fk_recurring_transactions_to_account_id', 'recurring_transactions', type_='foreignkey')
    op.drop_column('recurring_transactions', 'to_account_id')
