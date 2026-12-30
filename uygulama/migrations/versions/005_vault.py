"""the vault: what a person chose to keep in their account, sealed

A CV (kind ``profile``) and one job alert (kind ``alert``), each as one sealed blob (Fernet; the key
is in the settings, never in the database), one row per account and kind. ``due_at`` is the moment
an alert is next searched, the only readable column. The rows go with the account (ON DELETE
CASCADE, and the erasure deletes them explicitly as well).

Revision ID: 005
Revises: 004
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vault_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('profile', 'alert')", name=op.f("ck_vault_items_kind_is_known")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_vault_items_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_items")),
        sa.UniqueConstraint("user_id", "kind", name=op.f("uq_vault_items_one_item_per_kind")),
    )
    op.create_index(op.f("ix_vault_items_user_id"), "vault_items", ["user_id"])
    op.create_index("ix_vault_items_kind_due_at", "vault_items", ["kind", "due_at"])


def downgrade() -> None:
    op.drop_index("ix_vault_items_kind_due_at", table_name="vault_items")
    op.drop_index(op.f("ix_vault_items_user_id"), table_name="vault_items")
    op.drop_table("vault_items")
