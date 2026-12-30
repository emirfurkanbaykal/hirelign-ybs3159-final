"""accounts that sign in with an e-mail address (or Google): a lookup hash and a verified time

The address itself is **not** a column: it is kept sealed in the vault (kind ``contact``), like
what the person chose to keep. The table gets only:

* ``login_hash``: an HMAC of the normalized address (the key derives from the vault key), so an
  account can be found at sign-in without the address being readable. Unique.
* ``identity_verified_at``: when the person proved the address (a link in an e-mail, or Google).

Accounts that already exist keep working as they are (user name and password): both are empty.
The vault learns one more kind, ``contact``.

Revision ID: 006
Revises: 005
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "006"
down_revision: str | None = "005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS_BEFORE = ("profile", "alert")
KINDS_NOW = ("profile", "alert", "contact")
CONSTRAINT = "ck_vault_items_kind_is_known"


def _rule(kinds: Sequence[str]) -> str:
    return "kind IN (" + ", ".join(f"'{kind}'" for kind in kinds) + ")"


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("login_hash", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column("identity_verified_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch.create_unique_constraint(op.f("uq_users_login_hash"), ["login_hash"])
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(CONSTRAINT), _rule(KINDS_NOW))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM vault_items WHERE kind = 'contact'"))
    with op.batch_alter_table("vault_items") as batch:
        batch.drop_constraint(op.f(CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(CONSTRAINT), _rule(KINDS_BEFORE))
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("uq_users_login_hash"), type_="unique")
        batch.drop_column("identity_verified_at")
        batch.drop_column("login_hash")
