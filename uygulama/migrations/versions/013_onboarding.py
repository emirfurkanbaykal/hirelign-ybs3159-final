"""onboarding: when a person finished the introduction of the panel

* ``users.onboarding_done_at``: the first time it was finished (UTC), empty if it never was. The
  introduction is shown while it is empty, so everyone (old accounts too) sees it once.

Revision ID: 013
Revises: 012
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "013"
down_revision: str | None = "012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("onboarding_done_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("onboarding_done_at")
