"""add to_account_id to transactions, for transfers

Revision ID: b8d9e0f1a2b3
Revises: a7c8d9e0f1a2
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b8d9e0f1a2b3'
down_revision: Union[str, None] = 'a7c8d9e0f1a2'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

FK = 'fk_transactions_to_account_id_accounts'


def upgrade() -> None:
    op.add_column('transactions', sa.Column('to_account_id', sa.String(36), nullable=True))
    op.create_foreign_key(FK, 'transactions', 'accounts', ['to_account_id'], ['id'])


def downgrade() -> None:
    # Transfers become rows without a destination, which older code cannot edit
    # or delete. Account balances keep the money where the transfers put it.
    op.drop_constraint(FK, 'transactions', type_='foreignkey')
    op.drop_column('transactions', 'to_account_id')
