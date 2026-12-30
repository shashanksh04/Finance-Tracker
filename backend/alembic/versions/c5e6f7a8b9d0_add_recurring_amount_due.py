"""let a recurring card payment follow the statement

Revision ID: c5e6f7a8b9d0
Revises: b4d5e6f7a8c9
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c5e6f7a8b9d0'
down_revision: Union[str, None] = 'b4d5e6f7a8c9'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('recurring_transactions', sa.Column('pays_amount_due', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    # These have no amount of their own to fall back on.
    op.execute("""
        UPDATE recurring_transactions SET is_active = false, deleted_at = COALESCE(deleted_at, now())
        WHERE pays_amount_due
    """)
    op.drop_column('recurring_transactions', 'pays_amount_due')
