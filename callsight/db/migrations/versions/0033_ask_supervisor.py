"""Ask the supervisor (user 2026-11-28): an agent asks the supervisor on ext 114 how to fill a call's ticket. It is a
chat like a shared call, started by the agent: call_share.kind = 'ask' (from_user_id = the supervisor asked,
to_user_id = the agent). 'share' = the old supervisor -> agent share. Add-only.

Revision ID: 0033
Revises: 0032
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("call_share", sa.Column("kind", sa.String(10), nullable=False, server_default="share"))


def downgrade() -> None:
    op.execute("DELETE FROM call_share WHERE kind = 'ask'")
    op.drop_column("call_share", "kind")
