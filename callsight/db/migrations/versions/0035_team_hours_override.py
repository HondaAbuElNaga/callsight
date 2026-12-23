"""team_extension: a row without a team = only new work hours for an extension of config/teams.yaml (104, 114, 119;
spec 2026-12-23-team-editor, part 2). Rolling the code back: keep this file and delete the rows without a team.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-23
"""
from alembic import op

revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("team_extension", "team", nullable=True)
    op.alter_column("team_extension", "joined", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM team_extension WHERE team IS NULL OR joined IS NULL")
    op.alter_column("team_extension", "joined", nullable=False)
    op.alter_column("team_extension", "team", nullable=False)
