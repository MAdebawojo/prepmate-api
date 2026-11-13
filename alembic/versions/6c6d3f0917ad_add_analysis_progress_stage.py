"""add analysis progress stage

Revision ID: 6c6d3f0917ad
Revises: 335179159997
Create Date: 2026-11-13 16:22:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6c6d3f0917ad"
down_revision: Union[str, Sequence[str], None] = "335179159997"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analysis_runs",
        sa.Column("progress_stage", sa.String(length=100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_runs", "progress_stage")
