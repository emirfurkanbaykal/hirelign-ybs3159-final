"""crm outbox: the events waiting to be sent to the CRM (v1.0, F5)

* ``crm_outbox``: one row per event, the body sealed in the one binary column (Fernet, VAULT_KEY),
  the rest only ids, a short action word, counters and times. No foreign key on ``user_id``: the
  ``erase`` row must outlive the account.
* ``users.crm_ref``: the id the CRM gave the account (empty until the CRM answers).

Revision ID: 011
Revises: 010
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "011"
down_revision: str | None = "010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_outbox",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column("event_id", sa.String(80), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_error", sa.String(32), nullable=True),
        sa.CheckConstraint(
            "action IN ('activity', 'consent', 'career', 'erase')",
            name=op.f("ck_crm_outbox_action_is_known"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_crm_outbox_attempts_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crm_outbox")),
        sa.UniqueConstraint("event_id", name=op.f("uq_crm_outbox_event_id")),
    )
    op.create_index(op.f("ix_crm_outbox_user_id"), "crm_outbox", ["user_id"])
    op.create_index(op.f("ix_crm_outbox_next_attempt_at"), "crm_outbox", ["next_attempt_at"])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("crm_ref", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("crm_ref")
    op.drop_index(op.f("ix_crm_outbox_next_attempt_at"), table_name="crm_outbox")
    op.drop_index(op.f("ix_crm_outbox_user_id"), table_name="crm_outbox")
    op.drop_table("crm_outbox")
