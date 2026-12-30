"""add push_subscriptions, for phone notifications

Revision ID: d0f1a2b3c4d5
Revises: c9e0f1a2b3c4
"""
from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd0f1a2b3c4d5'
down_revision: Union[str, None] = 'c9e0f1a2b3c4'
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'push_subscriptions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('endpoint', sa.Text(), nullable=False, unique=True),
        sa.Column('p256dh', sa.String(100), nullable=False),
        sa.Column('auth', sa.String(50), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_push_subscriptions_user_id', 'push_subscriptions', ['user_id'])


def downgrade() -> None:
    op.drop_table('push_subscriptions')
