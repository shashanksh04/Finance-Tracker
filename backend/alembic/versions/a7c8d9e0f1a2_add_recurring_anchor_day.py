"""add anchor_day to recurring_transactions

Revision ID: a7c8d9e0f1a2
Revises: f1a2b3c4d5e6
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a7c8d9e0f1a2'
down_revision: Union[str, None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # No backfill: NULL means "use next_date's own day".
    op.add_column('recurring_transactions', sa.Column('anchor_day', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('recurring_transactions', 'anchor_day')
