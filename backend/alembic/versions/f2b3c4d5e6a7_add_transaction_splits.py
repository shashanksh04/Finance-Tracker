"""add transaction_splits, for purchases across several categories

Revision ID: f2b3c4d5e6a7
Revises: e1a2b3c4d5f6
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2b3c4d5e6a7'
down_revision: Union[str, None] = 'e1a2b3c4d5f6'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'transaction_splits',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('transaction_id', sa.String(36), sa.ForeignKey('transactions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('category_id', sa.String(36), sa.ForeignKey('categories.id'), nullable=True),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
    )
    op.create_index('ix_transaction_splits_transaction_id', 'transaction_splits', ['transaction_id'])
    # The marker had no meaning before, so any set value is stray.
    op.execute("UPDATE transactions SET is_split = false WHERE is_split")


def downgrade() -> None:
    # Without splits a transaction has one category: keep the one with the largest share.
    op.execute("""
        UPDATE transactions SET is_split = false, category_id = (
            SELECT s.category_id FROM transaction_splits s
            WHERE s.transaction_id = transactions.id ORDER BY s.amount DESC, s.position LIMIT 1
        ) WHERE is_split
    """)
    op.drop_table('transaction_splits')
