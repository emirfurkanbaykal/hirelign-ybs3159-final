"""evidence bank and marketing consent: the vault learns ``evidence``, users a marketing choice

* The vault learns one more kind, ``evidence``: the rows of a CV a person approved, one line at a
  time, with every personal detail taken out (v1.0, F1). Sealed like everything else they keep.
* ``users.marketing_opt_in``: whether the person agreed to marketing messages. Off by default and
  apart from the consent to process a CV (E7).
* ``users.marketing_changed_at``: when that choice last changed (UTC), empty if it never did.

Revision ID: 009
Revises: 008
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "009"
down_revision: str | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS_BEFORE = ("profile", "alert", "contact", "jobs")
KINDS_NOW = ("profile", "alert", "contact", "jobs", "evidence")
KIND_CONSTRAINT = "ck_vault_items_kind_is_known"


def _rule(kinds: Sequence[str]) -> str:
    return "kind IN (" + ", ".join(f"'{kind}'" for kind in kinds) + ")"


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column(
                "marketing_opt_in", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        batch.add_column(
            sa.Column("marketing_changed_at", sa.DateTime(timezone=True), nullable=True)
        )
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(KIND_CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(KIND_CONSTRAINT), _rule(KINDS_NOW))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM vault_items WHERE kind = 'evidence'"))
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(KIND_CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(KIND_CONSTRAINT), _rule(KINDS_BEFORE))
    with op.batch_alter_table("users") as batch:
        batch.drop_column("marketing_changed_at")
        batch.drop_column("marketing_opt_in")
