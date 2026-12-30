"""roles (user, admin) and the saved jobs of the jobs page

* ``users.role``: ``user`` (everyone) or ``admin`` (the people who run the service). An admin sees
  the list of accounts and totals, changes a plan, a role or whether an account is active. An
  admin never sees a CV, an address or anything sealed: no admin route reads the vault.
* The vault learns one more kind, ``jobs``: the postings a person liked, applied to or hid on the
  jobs page, sealed like everything else they chose to keep.

Revision ID: 007
Revises: 006
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "007"
down_revision: str | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS_BEFORE = ("profile", "alert", "contact")
KINDS_NOW = ("profile", "alert", "contact", "jobs")
KIND_CONSTRAINT = "ck_vault_items_kind_is_known"
ROLE_CONSTRAINT = "ck_users_role_is_known"


def _rule(kinds: Sequence[str]) -> str:
    return "kind IN (" + ", ".join(f"'{kind}'" for kind in kinds) + ")"


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column("role", sa.String(length=16), nullable=False, server_default="user")
        )
        batch.create_check_constraint(op.f(ROLE_CONSTRAINT), "role IN ('user', 'admin')")
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(KIND_CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(KIND_CONSTRAINT), _rule(KINDS_NOW))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM vault_items WHERE kind = 'jobs'"))
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(KIND_CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(KIND_CONSTRAINT), _rule(KINDS_BEFORE))
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f(ROLE_CONSTRAINT), type_="check")
        batch.drop_column("role")
