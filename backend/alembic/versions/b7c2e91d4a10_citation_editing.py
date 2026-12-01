"""citation editing: keep the model's citation and when a reviewer changed it

Revision ID: b7c2e91d4a10
Revises: f48cd04bb6f4
Create Date: 2026-12-01 12:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7c2e91d4a10"
down_revision: str | Sequence[str] | None = "f48cd04bb6f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("kpi_values") as batch:
        batch.add_column(sa.Column("extracted_source_page", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("extracted_source_quote", sa.Text(), nullable=True))
        batch.add_column(sa.Column("citation_edited_at", sa.DateTime(timezone=True),
                                   nullable=True))
    # Existing rows: the current citation is the model's.
    op.execute("UPDATE kpi_values SET extracted_source_page = source_page, "
               "extracted_source_quote = source_quote")


def downgrade() -> None:
    with op.batch_alter_table("kpi_values") as batch:
        batch.drop_column("citation_edited_at")
        batch.drop_column("extracted_source_quote")
        batch.drop_column("extracted_source_page")
