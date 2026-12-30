"""career status: a person's own statement of where they are in the search (v1.0, F3)

* ``users.career_status``: one of seeking, applied, interviewing, hired, paused; empty when the
  person said nothing. No new table: a column, like the marketing choice (the audit is unchanged).
* ``users.career_changed_at``: when the statement last changed (UTC), empty if it never did.

Revision ID: 010
Revises: 009
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "010"
down_revision: str | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_users_career_status_is_known"
RULE = (
    "career_status IS NULL OR career_status IN "
    "('seeking', 'applied', 'interviewing', 'hired', 'paused')"
)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("career_status", sa.String(16), nullable=True))
        batch.add_column(sa.Column("career_changed_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(op.f(CONSTRAINT), RULE)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f(CONSTRAINT), type_="check")
        batch.drop_column("career_changed_at")
        batch.drop_column("career_status")
