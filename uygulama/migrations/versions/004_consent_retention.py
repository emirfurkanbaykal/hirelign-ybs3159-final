"""consent and retention: the policy a user accepted, and an index for the retention job

Card S5-7. A user's consent is two columns, ``consent_policy_version`` (which text they accepted)
and ``consent_timestamp`` (when, UTC). Both are empty for an account that never consented, and the
database refuses one without the other. Neither is personal data: a label and a moment.

``usage_logs`` gets an index on ``created_at`` alone, because the retention job deletes by age
across every account (the existing index starts with the account).

SQLite cannot add a constraint to a table, so ``batch_alter_table`` rebuilds it (with foreign keys
off: see ``create_engine``); on PostgreSQL it is plain ALTER TABLE.

Revision ID: 004
Revises: 003
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TOGETHER_RULE = (
    "(consent_policy_version IS NULL AND consent_timestamp IS NULL) OR "
    "(consent_policy_version IS NOT NULL AND consent_timestamp IS NOT NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("consent_policy_version", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("consent_timestamp", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(op.f("ck_users_consent_comes_together"), TOGETHER_RULE)
    op.create_index(op.f("ix_usage_logs_created_at"), "usage_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_usage_logs_created_at"), table_name="usage_logs")
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("ck_users_consent_comes_together"), type_="check")
        batch.drop_column("consent_timestamp")
        batch.drop_column("consent_policy_version")
