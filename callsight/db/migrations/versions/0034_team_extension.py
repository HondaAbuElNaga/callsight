"""team_extension: employee extensions the admin adds on the web page (spec 2026-12-23-team-editor). A new table only;
config/teams.yaml + shifts.yaml stay the base. Rolling the code back: keep this file, the table is harmless.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "team_extension",
        sa.Column("ext", sa.String(16), primary_key=True),
        sa.Column("team", sa.String(50), nullable=False),
        sa.Column("joined", sa.Date(), nullable=False),
        sa.Column("hours", JSONB(), nullable=True),
        sa.Column("added_by", sa.Integer(), sa.ForeignKey("app_user.id"), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("team_extension")
