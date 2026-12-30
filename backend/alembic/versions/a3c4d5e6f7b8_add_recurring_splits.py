"""add splits to recurring transactions

Revision ID: a3c4d5e6f7b8
Revises: f2b3c4d5e6a7
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a3c4d5e6f7b8'
down_revision: Union[str, None] = 'f2b3c4d5e6a7'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('recurring_transactions', sa.Column('splits', sa.JSON(), nullable=True))


def downgrade() -> None:
    # Keep the category with the largest share.
    op.execute("""
        UPDATE recurring_transactions SET category_id = (
            SELECT share->>'category_id' FROM json_array_elements(splits) share
            ORDER BY (share->>'amount')::numeric DESC LIMIT 1
        ) WHERE splits IS NOT NULL
    """)
    op.drop_column('recurring_transactions', 'splits')
