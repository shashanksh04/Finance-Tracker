"""add credit limit and statement fields to accounts

Revision ID: e1a2b3c4d5f6
Revises: d0f1a2b3c4d5
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e1a2b3c4d5f6'
down_revision: Union[str, None] = 'd0f1a2b3c4d5'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

COLUMNS = [
    sa.Column('credit_limit', sa.Numeric(14, 2), nullable=True),
    sa.Column('statement_day', sa.Integer(), nullable=True),
    sa.Column('due_days', sa.Integer(), server_default='21', nullable=False),
    sa.Column('min_payment_percent', sa.Numeric(5, 2), server_default='5', nullable=False),
    sa.Column('statement_date', sa.Date(), nullable=True),
    sa.Column('statement_balance', sa.Numeric(14, 2), nullable=True),
    sa.Column('statement_min_payment', sa.Numeric(14, 2), nullable=True),
    sa.Column('statement_due_date', sa.Date(), nullable=True),
]


def upgrade() -> None:
    for column in COLUMNS:
        op.add_column('accounts', column._copy())


def downgrade() -> None:
    for column in reversed(COLUMNS):
        op.drop_column('accounts', column.name)
